/* 统一配置工作台 · 内核
   取代此前 reply / expression / semantic / config-editor 各自实现的保存生命周期。
   各页只声明「字段 + 作用范围 + 接口」，草稿、脏状态、幂等重试、版本冲突、
   层轨与范围来源提示由本文件统一负责。

   设计要点：
   - 声明式字段：kind/minimum/maximum 全部来自后端下发的 `fields` 契约，
     页面不再硬编码一份可能与校验器漂移的范围。
   - 层轨：按后端 layers 与 provenance 展示继承链及当前生效层，悬停可查看层级。
   - 范围：按后端 write_layer 与 provenance 展示保存目标和当前来源，详细信息按需展开。
   - 幂等：保存沿用 operation_key + edit_token，结果未确认时锁编辑并只重试原请求。
   - 草稿：sessionStorage 按 installation + operator + 当前对象/角色 + group 隔离，切页不丢。 */
"use strict";
/* 三段式参数微词典（这是什么 / 推荐默认值 / 什么时候需要改）。
   不承载界面精简开关，避免与三档配置视图（CompanionConfigTiers）产生多套互不连通的开关。 */
window.CompanionGlossary = (() => {
  const GLOSSARY = Object.freeze({
    proactive_intensity_preset: {
      what: "控制她平时主动找你说话的整体积极度与大致字数节奏。",
      rec: "推荐「均衡」：既能自然寒暄，又不会频繁刷屏。",
      when: "觉得太安静时可切到「偏活跃」，想极省流量时改「安静」或关闭主动总开关。",
    },
    max_contacts_24h: {
      what: "限制 24 小时内她最多主动发起几次联系，不含你先发消息时的正常回复。",
      rec: "默认 4–6 次最接近真人朋友的日常频率。",
      when: "如果你希望她一天多惦记几次，或者想严控模型费用时调整。",
    },
    silence_min_confidence: {
      what: "主动草稿写完后的「开口把握门槛」（0–1），把握不足就安静不发。",
      rec: "默认值已经过日常对话校准，一般保持不变即可。",
      when: "若觉得她经常欲言又止可略微调低；若觉得有些主动消息太生硬可略微调高。",
    },
    dedup_min_overlap_ratio: {
      what: "检测新草稿与最近消息的文字重合度，避免反复说同一句话。",
      rec: "默认阈值能拦住明显复读，同时不误伤正常问候。",
      when: "仅当你发现她偶尔重复类似表达，或误杀太多正常消息时再微调。",
    },
    group_nsfw_image_review_enabled: {
      what: "在群聊里发图前，先让视觉审核模型检查一次图片是否适合公开群聊。",
      rec: "公共群聊强烈建议开启；纯私人测试群可按需关闭。",
      when: "需要防止群聊误发擦边图、降低封群风险时开启。",
    },
    group_nsfw_image_review_mode: {
      what: "审核发现敏感画面时的处理动作：拦截不发、仅记日志提醒等。",
      rec: "推荐拦截不发，保护群聊安全。",
      when: "仅调试审核灵敏度时才临时切到仅记录模式。",
    },
    group_nsfw_image_review_sensitivity: {
      what: "判定敏感画面的松紧尺度：越严格越不容易漏过，但也可能多拦普通泳装/立绘。",
      rec: "推荐「标准」档位。",
      when: "群规很严时选「严格」，二次元画风误拦偏多时改「宽松」。",
    },
    max_calls_per_turn: {
      what: "同一轮对话里，允许她最多连续生成几张图片。",
      rec: "推荐 1–3 次（或选「不限」），防止单轮意外连发多图。",
      when: "画图费用偏高或群里有人频繁刷图时调小即可。",
    },
    enable_daily_token_soft_limit: {
      what: "每日 Token 软预算闸门：超过预算后优先暂停后台反思、整理等非核心消耗。",
      rec: "按量付费 API 建议开启，正常聊天不受影响。",
      when: "想控制每日账单上限时开启。",
    },
    part_gap_ms: {
      what: "一条长回复拆成多句发出时，两句之间的自然打字停顿（毫秒）。",
      rec: "默认 1200–1800ms 接近真人打字节奏。",
      when: "希望回复更干脆可调小，喜欢慢节奏打字感可略调大。",
    },
    rest_reply_mode: {
      what: "当角色处于「睡觉 / 休息」时段，你发消息时的回应策略。",
      rec: "默认智能判断：普通闲聊会轻声迷糊回应，急事仍能叫醒。",
      when: "希望她作息更严格或永远秒回时调整。",
    },
    quiet_enabled: {
      what: "在设定的深夜/忙碌时段暂停主动联系，不会半夜把你吵醒。",
      rec: "建议开启并设为 23:00–08:00。",
      when: "作息昼夜颠倒或希望全天随时可主动找你时修改时段或关闭。",
    },
    followup_confidence_threshold: {
      what: "群聊没人点名时，Laya 判断继续接话所需的最低置信度（0 表示关闭）。",
      rec: "推荐 40%–55%：自然接住话题又不爱抢话。",
      when: "觉得她在群里太爱插话就调高，觉得太安静就调低。",
    },
  });
  const glossaryOf = name => (Object.prototype.hasOwnProperty.call(GLOSSARY, name) ? GLOSSARY[name] : null);
  return {
    GLOSSARY,
    glossaryOf,
    get: glossaryOf,
    has: name => glossaryOf(name) !== null,
  };
})();

window.CompanionWorkbench = (() => {
  const PREFIX = "/astrbot_plugin_private_companion/";
  const STORE = "companion-workbench.v1:";
  /* 跳转到出错字段时跟随系统的减少动态偏好：平滑滚动对前庭敏感的用户不友好。 */
  const REDUCED = () => window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches === true
    || ["low", "off"].includes(document.documentElement.dataset.motion || "");

  /* 生效范围的四档用**自解释的长句**：四个词单独摆出来（安装/角色/关系/窗口）
     是"按实现分的类"，读的人还得先学会这套分类；写成一句话就不用解释了。
     「继承自…」那句仍用短名词，否则会读成「继承自只对这个角色生效」。 */
  const LAYER_LABELS = {
    installation: "所有角色共用", role: "只对这个角色生效",
    relationship: "只对这个人生效", window: "只在这个对话生效", scope: "生效范围",
  };
  const LAYER_SHORT_LABELS = {
    installation: "安装", role: "角色", relationship: "关系", window: "窗口",
  };
  const LAYER_ORIGINS = {
    installation: "全局默认", role: "角色默认", relationship: "用户关系设置", window: "会话设置",
  };
  const KIND = {
    boolean: "bool", integer: "int", text: "text", probability: "float", weight: "float",
  };

  /* 活着的工作台实例。宿主要判断「离开这一页会不会丢掉没保存的改动」，
     而实例是由各页面各自 create 出来的，内核是唯一知道它们的地方。 */
  const LIVE = new Set();
  const registerInstance = api => LIVE.add(api);
  const forgetInstance = api => LIVE.delete(api);

  /* 取值为枚举的文本字段：注册表里它们仍是 TEXT（约束在各自领域的
     ``review_settings`` 一类校验器里），所以选项由页面声明、后端校验。
     声明缺失时退回普通文本输入，不会渲染一个空的下拉。 */
  const CHOICES = new Map();

  const errors = {
    configuration_window_selection_required: "此设置包含按窗口或用户关系生效的内容。请先在上方选择窗口，再查看和保存。",
    configuration_window_selection_mismatch: "此设置对应的私聊与所选窗口不同。请在上方选择需要配置的私聊窗口后编辑。",
    configuration_revision_conflict: "配置已经更新。草稿已保留，读取新版本后再核对。",
    configuration_payload_too_large: "提交内容过大（角色档案上限 96 KB、头像上限 24 KB，其他分区上限 32 KB）。草稿已保留，请精简内容或重新选择头像后再重试。",
    configuration_request_invalid: "配置请求未通过校验，已有草稿会保留。请重新读取后重试。",
    configuration_target_unavailable: "所选会话当前不可用，请在账号与会话中重新选择。",
    configuration_target_inactive: "所选私聊与当前配置上下文不一致，请重新选择账号与会话。",
    configuration_target_changed: "所选会话或角色已经变化，请重新读取后再操作。",
    invalid_configuration_value: "请核对数值类型与范围。",
    invalid_probability: "请填写 0 到 1 之间的小数。",
    invalid_precision: "数值精度超出允许范围。",
    invalid_weight: "该权重需为正数。",
    /* 角色稳定档案的域内码：头像格式/大小与整份档案字数上限由
       RoleProfileConfigurationOwner 校验。不映射的话，服务端的明确回绝
       会被说成「连接没有返回保存确认」，进而把编辑器锁在待核对状态。 */
    role_profile_configuration_invalid: "角色档案没有通过校验：头像需为 24 KB 以内的 JPEG，单个字段与整份档案都有字数上限。草稿已保留，请调整后再保存。",
    role_profile_target_changed: "当前对象或角色绑定已变化，请重新读取后再保存。",
    role_profile_scope_invalid: "这份角色档案只能在角色层保存，请重新选择角色后再试。",
    relationship_profile_scope_invalid: "当前关系资料只能在私聊对象与角色绑定后保存，请选择对应私聊对象后再试。",
    relationship_profile_target_changed: "当前私聊对象或角色绑定已变化，请重新读取后再保存。",
    relationship_profile_configuration_invalid: "关系资料未通过校验，请核对字段格式与字数上限。",
    relationship_profile_snapshot_invalid: "关系资料数据异常，请刷新页面后重试。",
    system_prompt_scope_invalid: "系统提示词只能在角色层保存，请重新选择角色后再试。",
    system_prompt_target_changed: "当前对象或角色绑定已变化，请重新读取后再保存。",
    system_prompt_configuration_invalid: "系统提示词未通过校验，请核对内容与字数上限。",
    /* 配置总线的存储/协议回绝：都是「没有写入」的明确答复。 */
    configuration_storage_unavailable: "配置存储暂时不可用，这次没有写入；请稍后重新保存。",
    configuration_operation_incomplete: "上次保存的操作回执还没写完整，请重新读取后再保存。",
    configuration_scope_not_supported: "这一项不能保存在当前作用范围，请切换窗口或角色后再试。",
    configuration_scope_invalid: "当前作用范围不支持这项配置，请切换窗口或角色后再试。",
    configuration_configuration_invalid: "请提供明确且有效的配置变更。",
    configuration_section_read_failed: "该配置分区读取失败，请稍后重试或检查插件日志。",
    configuration_subject_mismatch: "当前配置目标与所选对象不一致，请重新选择后再试。",
    configuration_restart_required: "该项变更需要重载或重启插件后生效。",
    unknown_configuration_field: "这次提交包含当前分区不认识的字段，请刷新页面后再保存。",
    unknown_configuration_group: "未知的配置分区，请刷新页面后重试。",
    invalid_configuration_patch: "这次提交的字段有重复或冲突，请刷新页面后再保存。",
    operation_scope_mismatch: "操作与当前作用范围不一致，请重新读取后再试。",
    scope_installation_mismatch: "当前页面对应的安装实例已变化，请刷新页面后重试。",
    role_binding_changed: "当前角色绑定已变化，请重新读取后再保存。",
    supervisor_fenced: "插件已重载，请读取最新设置后再保存。",
    dashboard_identity_required: "请从已登录的 AstrBot 管理界面打开陪伴小屋。",
    core_access_required: "当前账号没有管理权限。",
    staging_not_initialized: "角色数据尚未加载，请重新读取。",
    staging_host_terminated: "插件已停止，请重新进入插件。",
    host_context_unavailable: "这个角色还没有可读取的私聊上下文；请先在该窗口收到一条消息，或在「账号与会话」中启用它。",
    host_target_mismatch: "当前窗口与角色映射不一致，请刷新「账号与会话」后重试。",
    host_binding_changed: "当前角色绑定已变化，请重新读取角色状态。",
    host_persona_changed: "角色人格已变化，请重新读取角色状态。",
    bridge_timeout: "连接超时，请核对连接后重试。",
    bridge_unavailable: "页面还没有接上 AstrBot 管理界面；请刷新页面后再试，草稿会保留。",
    invalid_response: "返回数据不完整，请刷新核对。",
    plugin_web_internal_error: "插件内部处理失败，这次可能没有写入；请稍后重试并核对。草稿会保留。",
    /* 宿主对未注册路由的拒绝：通常是插件更新后还没重载，或新角色路由尚未挂上。 */
    plugin_route_missing: "这个页面的接口还没挂上：插件可能刚更新但未重载，或角色路由还没生效。先刷新本页再试；仍失败就在 AstrBot 插件页重载插件。",
    route_not_found: "当前页面请求的功能路由未注册；请把插件升级到最新版并重启 AstrBot 后重新打开。",
    "未找到该路由": "当前页面请求的功能路由未注册；请把插件升级到最新版并重启 AstrBot 后重新打开。",
    /* 表达学习分区（expression-page.js）走这个内核渲染，它的域内码放在这里，
       避免分区再自带一张会与内核漂移的第二份表。 */
    expression_settings_invalid: "组合不合法：单批取样条数不能小于最低样本数，候选池不能小于每轮注入规则数；也请核对各项数值范围。",
    expression_settings_scope_invalid: "表达学习设置不能保存在当前作用范围，请切换角色或会话后再试。",
    expression_configuration_invalid: "请提供明确的配置变更。",
    expression_learning_scope_invalid: "表达学习策略按角色生效，请先选择已初始化的私聊角色。",
    expression_learning_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    expression_learning_configuration_invalid: "请核对表达学习策略的数值范围与选项。",
    expression_learning_private_scope_invalid: "私聊表达学习开关只能在已绑定的私聊对象下保存。",
    expression_learning_private_target_changed: "当前私聊对象或角色绑定已变化，请重新读取。",
    expression_learning_private_configuration_invalid: "请核对私聊表达学习开关配置。",
    expression_private_audience_required: "表达学习只适用于私聊对象。",
    expression_group_audience_required: "这一项只适用于群聊对象。",
    expression_owner_unavailable: "表达学习的工作区当前不可用，请重新选择对象。",
    expression_binding_changed: "当前角色绑定已变化，请重新选择后再操作。",
    /* 生图额度 / 群图审核 / 生图偏好 / 表情检索 / 繁忙闸门 / 预算 / 网页理解 / 递话 / 空间 / 原生创作 / 私聊准入 */
    image_quota_scope_invalid: "生图额度按安装与角色生效，请选择一个已初始化的私聊对象。",
    image_quota_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    image_quota_configuration_invalid: "请核对生图每日额度的数值范围（-1 表示不限，0 表示禁止）。",
    image_review_scope_invalid: "群图审核按会话生效，请选择一个已初始化的私聊对象。",
    image_review_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    image_review_configuration_invalid: "请核对群图审核方式、尺度、置信度与超时等设置。",
    image_review_configuration: "群图审核设置未通过校验，请核对审核方式、尺度与模型选项。",
    image_output_scope_invalid: "生图偏好按角色生效，请选择一个已初始化的私聊对象。",
    image_output_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    image_output_configuration_invalid: "生图偏好未通过校验，请核对触发方式、风格选项、提示词长度（不超过 4000 字）及场景预设 JSON。",
    reaction_configuration_scope_invalid: "表情检索配置按插件安装全局生效，请使用管理员账号。",
    reaction_configuration_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    reaction_configuration_configuration_invalid: "请核对表情检索参数与视觉复核方式。",
    reaction_settings_invalid: "表情检索参数未通过校验，请核对候选数量、权重与门槛范围。",
    busy_gate_scope_invalid: "繁忙闸门按会话生效，请选择一个已初始化的私聊对象。",
    busy_gate_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    busy_gate_configuration_invalid: "请核对忙碌顺延时长与关键词配置。",
    busy_gate_settings_invalid: "繁忙闸门的关键词需要是短词，且每一项不超过 64 个。",
    model_budget_scope_invalid: "每日 Token 软限额按安装生效，请使用管理员账号。",
    model_budget_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    model_budget_configuration_invalid: "请核对每日 Token 软限额开关与上限数值。",
    model_budget_configuration: "每日 Token 软限额设置未通过校验，请核对开关与上限数值。",
    web_understanding_scope_invalid: "网页理解按会话生效，请选择一个已初始化的私聊对象。",
    web_understanding_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    web_understanding_configuration_invalid: "请核对网页理解开关、条数、字数与超时范围。",
    web_understanding_invalid: "网页理解参数未通过校验，请核对条数、字数与超时范围。",
    relay_scope_invalid: "跨窗口与跨群递话按会话生效，请选择一个已初始化的私聊对象。",
    relay_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    relay_configuration_invalid: "请核对递话开关、字数上限、目标列表与默认转述风格。",
    qzone_scope_invalid: "QQ 空间设置按角色生效，请选择一个已初始化的私聊对象。",
    qzone_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    qzone_configuration_invalid: "请核对 QQ 空间开关、节流参数、置信度与各主题场景配置。",
    qzone_scene_list_invalid: "QQ 空间主题的场景清单只能用半角逗号分隔、不能重复，且只能填该主题自己的场景；请对照该主题段落说明里的可选值。",
    qzone_owner_uin_invalid: "主人 QQ 号只能填写不超过 20 位的纯数字，或留空。",
    content_authoring_scope_invalid: "原生创作按角色生效，请选择一个已初始化的私聊对象。",
    content_authoring_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    content_authoring_configuration_invalid: "请核对原生创作开关、方向说明与封面上限设置。",
    content_authoring_invalid: "原生创作设置未通过校验，请核对创作方向与封面参数。",
    content_cover_invalid: "作品封面设置未通过校验，请核对开关与同一版本封面上限（1 到 8）。",
    private_access_scope_invalid: "私聊准入设置不能保存在当前作用范围，请切换对应角色或使用管理员账号。",
    private_access_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    private_access_configuration_invalid: "请核对私聊默认权限、冷却时间与拒绝回复文案。",
    group_access_scope_invalid: "非白名单群规则为插件安装全局设置，请使用管理员账号保存。",
    group_access_target_changed: "当前配置状态已变化，请重新读取后再保存。",
    group_access_configuration_invalid: "请核对非白名单群触发策略、管理员范围与记忆写入方式。",
    /* 撤回 / 屏幕 / 熟人卡 / 成长四个分区也走这个内核渲染，域内码同样放在这里。 */
    recall_scope_invalid: "撤回原文转写按会话生效，请选择一个已初始化的私聊对象。",
    recall_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    recall_configuration_invalid: "请核对转写条数、字数与时间窗的取值范围。",
    screen_scope_invalid: "屏幕解读按会话生效，请选择一个已初始化的私聊对象。",
    screen_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    screen_configuration_invalid: "请核对屏幕开关、字数上限以及轮询与冷却时长范围。",
    device_phone_scope_invalid: "手机感知设置按会话生效，请选择一个已初始化的私聊对象。",
    device_phone_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    device_phone_configuration_invalid: "请核对手机感知开关与隐私配置参数。",
    person_scope_invalid: "熟人卡按对象生效，请选择一个已初始化的私聊对象。",
    person_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    person_configuration_invalid: "请核对熟人卡开关、回看时长与字数上限。",
    role_growth_scope_invalid: "成长与技能按会话生效，请选择一个已初始化的私聊对象。",
    role_growth_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    role_growth_configuration_invalid: "请核对成长与技能配置参数。",
    role_growth_skills_scope_invalid: "技能领域只能在角色层保存，请重新选择角色后再试。",
    role_growth_skills_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    role_growth_skills_configuration_invalid: "请核对技能成长开关、日程影响强度与自定义技能领域（最多 8 项，每项不超过 24 字）。",
    growth_target_changed: "当前对象或角色绑定已变化，请重新读取后再保存。",
    /* 知识库与日记/梦境两个分区同样走这个内核渲染。 */
    knowledge_scope_invalid: "知识库按会话生效，请选择一个已初始化的私聊对象。",
    knowledge_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    knowledge_configuration_invalid: "请核对知识库开关、来源与字数上限。",
    knowledge_settings_invalid: "知识库设置不合法：单轮的引用字符上限不能小于单条素材的字数上限。",
    role_life_scope_invalid: "日记与梦境按会话生效，请选择一个已初始化的私聊对象。",
    role_life_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    role_life_configuration_invalid: "请核对日记、睡眠作息与休息判定的配置范围。",
    rest_gate_settings_invalid: "休息判定设置不合法：判定方式只能选概率或模型，时段格式形如 23:00-08:30。",
    life_timezone_invalid: "请填写有效的 IANA 时区，例如 Asia/Shanghai。",
    life_clock_invalid: "请填写二十四小时制的时刻，形如 23:50 或 00:30。",
    life_sleep_variation_invalid: "入睡浮动需为 0 到 120 分钟之间的整数。",
    life_sleep_window_invalid: "入睡窗口需为 0 到 360 分钟之间的整数。",
    life_timezone_mode_invalid: "时区模式只能选择跟随用户或按角色所在城市。",
    life_sleep_rhythm_invalid: "睡前过渡与苏醒缓神时长需为允许范围内的整数分钟。",
    life_homeostasis_burst_window_invalid: "连发消息归并窗口需为 15 到 300 秒之间的整数。",
    life_homeostasis_coreg_cap_invalid: "安抚减压每小时上限需为 5 到 35 之间的整数百分比。",
    /* 书架与群聊参与同样经内核渲染。 */
    library_scope_invalid: "书架按角色生效，请选择一个已初始化的私聊对象。",
    library_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    library_configuration_invalid: "请核对开关与两项数量上限的取值范围。",
    group_participation_scope_invalid: "群聊参与按会话生效，请选择一个已初始化的私聊对象。",
    group_participation_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    group_participation_configuration_invalid: "请核对群聊参与设置：概率需在 0 到 1 之间，数字项需在各自范围内；打断语支持 1–20 句、单句不超过 80 字（总长不超过 1600 字）。",
    group_participation_configuration: "群聊参与设置未通过校验，请核对概率、时间窗与打断语格式。",
    group_participation_settings: "群聊参与设置未通过校验，请核对各项开关与数值范围。",
    group_behavior_command_invalid: "群聊互动习惯操作参数无效，请刷新列表后重试。",
    /* 参考图与衣柜（生图分区 C1）同样经内核渲染。参考图的字段校验码来自
       分组验证器（photo_reference_*），与编辑器的 reference_* 前缀不同名。 */
    reference_scope_invalid: "参考图按角色生效，请选择一个已初始化的私聊对象。",
    reference_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    reference_configuration_invalid: "请提供明确的配置变更。",
    photo_reference_configuration_invalid: "请核对三个开关与轮换天数（1 到 365）的取值范围。",
    photo_reference_group_disabled: "这个角色尚未允许在群聊使用已登记参考图。",
    wardrobe_scope_invalid: "衣柜按角色生效，请选择一个已初始化的私聊对象。",
    wardrobe_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    wardrobe_configuration_invalid: "请核对开关、两处文字（各不超过 800 字）与两项数量上限的取值范围。",
    /* 主动联系偏好（proactive.contact）经内核渲染。它有两层域内码：
       编辑器自己的 proactive_contact_*，以及所有者与分组校验器的 contact_* /
       invalid_contact_preference——后者是后端唯一的取值校验码，而页面能先拦的形状
       由 contactAudit 兜住，所以这里要把两张表的码都写上。 */
    proactive_contact_scope_invalid: "当前对象的联系状态不可用，请选择已建立私聊的用户。",
    proactive_contact_target_changed: "当前对象或角色绑定已变化，请重新读取。",
    proactive_contact_configuration_invalid: "请核对主动联系设置：数值需在各自范围内，枚举项需在下拉选项内。",
    configuration_relationship_required: "主动联系偏好需要一个已绑定的角色和这个会话的真人关系；请先完成对象与角色的绑定。",
    invalid_contact_preference: "主动联系设置有字段不合法：时刻用 HH:MM，问候窗口用 HH:MM-HH:MM，时区用 IANA 名称，暂停时间点用带时区的 ISO 时间，活跃曲线写满 24 个数字，清单只能填允许的名字，重要日期要是 JSON 数组。",
    proactive_contact_clock_invalid: "请填写二十四小时制的时刻，形如 23:00 或 07:45。",
    proactive_contact_window_invalid: "问候窗口形如 07:45-10:20，且必须当天内结束，不能跨午夜。",
    proactive_contact_timezone_invalid: "请填写有效的 IANA 时区，例如 Asia/Shanghai。",
    proactive_contact_pause_invalid: "暂停时间点要带时区，形如 2026-09-28T12:00:00+00:00；留空表示本层不设暂停。",
    proactive_contact_curve_invalid: "活跃曲线必须写满 24 个 0.05 到 2.00 之间的数字，用逗号分隔。",
    proactive_contact_list_invalid: "清单里只能填允许的名字，用逗号分隔且不能重复；热榜来源只接受 weibo 与 hackernews。",
    proactive_contact_dates_invalid: "重要日期要写成 JSON 数组，最多 32 项。",
    proactive_contact_source_invalid: "资讯来源类型与 UID / 地址不匹配：B 站动态要十进制 UID，RSS 与 HTTPS JSON 要 https 地址。",
  };

  const e = value => String(value ?? "").replace(/[&<>"']/g, c =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const error = (code, confirmed = false, reason = "") => Object.assign(new Error(code), {
    code, confirmed, reason: typeof reason === "string" ? reason : "",
  });
  const REQUEST_INVALID_REASONS = {
    "configuration request is too large": "单次提交的配置内容超出上限（角色档案 96 KB，其他分区 32 KB）。草稿已保留，请精简长文本或重新选择头像后再重试。",
    "configuration request exceeds 96 KB limit": "角色档案单次提交超过 96 KB 上限。草稿已保留，请精简长文本或重新选择头像后再重试。",
    "configuration request exceeds 32 KB limit": "单次提交的配置内容超过 32 KB 上限。草稿已保留，请精简内容后再重试。",
    "unexpected configuration query": "配置查询参数格式有误，请刷新页面后重试。",
    "unknown configuration section": "当前接口不支持该配置分组，请刷新页面后重试。",
    "setup uses the confirmed administrator window": "引导向导固定编辑已确认的核心管理员窗口，请刷新向导后重试。",
    "unexpected or missing configuration fields": "配置请求缺少必要字段，请刷新页面后再保存。",
    "provide a stable operation key, edit token and explicit changes": "配置版本令牌或变更内容无效，请重新读取配置后再保存。",
    "duplicate field": "配置请求中存在重复字段，请刷新页面后重试。",
    "nonfinite value": "配置数值包含非法非有限值，请核对数字输入后再保存。",
  };
  function relative(path) {
    if (typeof path !== "string" || !path.startsWith(PREFIX)) throw error("invalid_response");
    const route = path.slice(PREFIX.length);
    if (!route || /[?#%\\:]/.test(route) || route.split("/").some(part => !part || part === "." || part === "..")) {
      throw error("invalid_response");
    }
    return route;
  }
  /* 后端把机器码放在信封的 message 上（页面桥只转发 message、丢掉其余字段），
     所以取码要同时看 data.code 与 message；reason 里可能是可直接展示的原因句，
     那种情况要原样保留，不能替换成泛化文案。 */
  const isCode = value => typeof value === "string" && /^[a-z][a-z0-9_]{2,60}$/.test(value);
  const codeOf = wrapped => wrapped?.data?.code
    || (isCode(wrapped?.message) ? wrapped.message : "") || "";
  const ENVELOPE_KEYS = new Set(["status", "message", "reason", "data", "error", "code"]);
  const hasOwn = (value, name) => !!value && typeof value === "object"
    && Object.prototype.hasOwnProperty.call(value, name);
  const isEnvelope = value => !!value && typeof value === "object" && !Array.isArray(value)
    && ["ok", "error"].includes(value.status)
    && Object.keys(value).every(name => ENVELOPE_KEYS.has(name))
    && (value.status === "error" || hasOwn(value, "data"));
  const localized = (problem, fallback) => {
    const code = problem?.code || (isCode(problem?.message) ? problem.message : "");
    if (code === "configuration_request_invalid") {
      const reason = typeof problem?.reason === "string" ? problem.reason.trim() : "";
      if (reason && REQUEST_INVALID_REASONS[reason]) return REQUEST_INVALID_REASONS[reason];
    }
    return errors[problem?.code]
      || (isCode(problem?.message) ? errors[problem.message] : problem?.message)
      || fallback;
  };
  /* 服务端的明确回绝与「结果未知」必须分开处理：
     - 明确回绝：待核对请求必须结束，否则一次校验失败就把编辑器永久锁死；
     - 结果未知：请求可能已落库，继续沿用同一个操作标识核对，不能重发新请求。

     AstrBot 的页面桥把 `{status:"error", message:<机器码>}` 压成
     `new Error(<机器码>)`，`code` 与 `confirmed` 都会丢。所以 `message`
     是映射表里的机器码时，仍按「服务端已明确回绝」处理。
     连接层与宿主内部错误不在其列：那两种情况下写入可能已经发生。 */
  const UNCERTAIN_CODES = new Set(["bridge_timeout", "bridge_unavailable",
    "invalid_response", "plugin_web_internal_error", "dashboard_bridge_not_ready",
    "timeout", "request_timeout", "network_error", "canceled", "cancelled", "aborted"]);
  const isUncertainCode = code => typeof code !== "string" || !code
    || UNCERTAIN_CODES.has(code) || code.startsWith("bridge_")
    || code.startsWith("dashboard_bridge_");
  /* 回绝原因：优先用映射表；未映射的机器码原样带上，方便对照插件日志，
     不再落进「连接没有返回保存确认」这种误导性的兜底。 */
  const refusalNotice = (problem, code) => localized(problem, "")
    || (code ? `保存没有通过（错误码：${code}），草稿已保留，请按提示调整后再试。`
      : "保存没有通过，草稿已保留，请按提示调整后再试。");
  const icon = name => `<i data-lucide="${name}" aria-hidden="true"></i>`;
  const hydrateLucide = scope => {
    if (typeof window.lucide?.createIcons !== "function" || !scope?.querySelectorAll) return;
    const nodes = [...scope.querySelectorAll("[data-lucide]:not(svg)")];
    if (!nodes.length) return;
    window.lucide.createIcons({
      nodes,
      root: { querySelectorAll: sel => (sel === "[data-lucide]" ? nodes : []) },
      attrs: { "aria-hidden": "true" },
    });
  };
  let instanceSequence = 0;
  /* Short-lived stale-while-revalidate cache for workbench reads.  Page
     navigation often remounts the same configuration section; painting the
     last successful snapshot immediately makes tab switches feel instant while
     the background refresh still reconciles the edit token. */
  const READ_CACHE = new Map();
  const READ_CACHE_MS = 15000;
  const IN_FLIGHT_GETS = new Map();
  let getCacheEpoch = 0;
  const stableQueryKey = value => {
    if (value == null) return "";
    if (typeof value !== "object") return String(value);
    if (Array.isArray(value)) return "[" + value.map(stableQueryKey).join(",") + "]";
    const keys = Object.keys(value).filter(k => value[k] !== undefined).sort();
    return "{" + keys.map(k => JSON.stringify(k) + ":" + stableQueryKey(value[k])).join(",") + "}";
  };
  const clonePayload = payload => {
    if (payload == null || typeof payload !== "object") return payload;
    try { return JSON.parse(JSON.stringify(payload)); } catch (_) { return payload; }
  };
  const currentProductEpoch = () => Number(window.CompanionProduct?.getMutationEpoch?.() || 0);
  const readCache = key => {
    const item = READ_CACHE.get(key);
    if (!item || Date.now() - item.at > READ_CACHE_MS || item.epoch !== currentProductEpoch()) {
      READ_CACHE.delete(key);
      return null;
    }
    return clonePayload(item.payload);
  };
  const writeCache = (key, payload) => {
    if (READ_CACHE.size > 256) READ_CACHE.clear();
    try {
      READ_CACHE.set(key, {at: Date.now(), epoch: currentProductEpoch(), payload: clonePayload(payload)});
    } catch {}
  };
  const clearReadCache = (groupFilter = "") => {
    getCacheEpoch += 1;
    const filter = String(groupFilter || "").trim();
    if (!filter) {
      READ_CACHE.clear();
      IN_FLIGHT_GETS.clear();
      return;
    }
    const token = JSON.stringify(filter);
    for (const k of [...READ_CACHE.keys()]) {
      if (k.includes(token) || k.includes(filter)) READ_CACHE.delete(k);
    }
    for (const k of [...IN_FLIGHT_GETS.keys()]) {
      if (k.includes(token) || k.includes(filter)) IN_FLIGHT_GETS.delete(k);
    }
  };
  const localDedupGet = (cacheKey, fetcher, {bypassCache = false, dedupOnly = false} = {}) => {
    if (bypassCache) {
      try { return Promise.resolve(fetcher()); } catch (err) { return Promise.reject(err); }
    }
    if (!dedupOnly) {
      const cached = readCache(cacheKey);
      if (cached) return Promise.resolve(cached);
    }
    if (IN_FLIGHT_GETS.has(cacheKey)) return IN_FLIGHT_GETS.get(cacheKey).then(clonePayload);
    const epochAtStart = getCacheEpoch;
    let raw;
    try { raw = Promise.resolve(fetcher()); } catch (err) { return Promise.reject(err); }
    const shared = raw.then(value => {
      if (IN_FLIGHT_GETS.get(cacheKey) === shared) IN_FLIGHT_GETS.delete(cacheKey);
      if (epochAtStart === getCacheEpoch) writeCache(cacheKey, value);
      return value;
    }, err => {
      if (IN_FLIGHT_GETS.get(cacheKey) === shared) IN_FLIGHT_GETS.delete(cacheKey);
      throw err;
    });
    IN_FLIGHT_GETS.set(cacheKey, shared);
    return shared.then(clonePayload);
  };

  /* === 字段契约：把后端 FieldDefinition 收敛成渲染所需的最小形状 === */
  function contract(name, definition, choices = null) {
    const kind = KIND[definition?.kind] || "text";
    return {
      name,
      kind,
      /* 枚举对文本与数字字段都生效：注册表把「有固定档位」的值注册成 INTEGER
         （如成长对日程的影响强度 0–3），只认文本会让这类字段渲染成数字框、
         丢掉档位文案。布尔字段不接受枚举——它的控件就是开关。
         缺省时保持普通输入。 */
      choices: kind !== "bool" && choices ? {...choices} : null,
      minimum: definition?.minimum ?? null,
      maximum: definition?.maximum ?? null,
      maximumChars: definition?.maximum_chars ?? null,
      decimals: definition?.decimal_places ?? (kind === "float" ? 2 : 0),
      editable: definition?.editable_layers || [],
      hasBounds: definition?.minimum != null && definition?.maximum != null,
    };
  }

  const choiceText = (item, value) => (item.choices && item.choices[value]) || value;
  /* 词条/顺序列表在网线上有两种历史写法：编辑器写出的 JSON 数组串，以及后端
     注册默认值那种用换行、中英文逗号或分号分隔的纯文本。只认 JSON 会把默认值
     读成 0 个词条、让整张卡判为非法；非 JSON 文本按同一组分隔符回退。 */
  const WORD_LIST_SPLIT = /[\r\n,，;；]+/;
  const parseStringList = value => {
    const text = String(value ?? "").trim();
    if (!text) return [];
    if (text.startsWith("[")) {
      try {
        const parsed = JSON.parse(text);
        return Array.isArray(parsed) && parsed.every(item => typeof item === "string") ? parsed : null;
      } catch {}
    }
    return text.split(WORD_LIST_SPLIT).map(item => item.trim()).filter(Boolean);
  };
  const parseLineList = value => String(value ?? "").split(/\r\n|\n|\r/)
    .map(line => line.trim()).filter(Boolean).map(line => {
      const token = line.toLocaleLowerCase();
      if (["<newline>", "{newline}", "[newline]", "\\n"].includes(token)) return "\n";
      if (["<space>", "{space}", "[space]"].includes(token)) return " ";
      if (["<tab>", "{tab}", "[tab]"].includes(token)) return "\t";
      return line;
    });
  const lineListText = words => words.map(word => word === "\n" ? "<newline>"
    : word === "\t" ? "<tab>" : word === " " ? "<space>" : word).join("\n");
  const parseReplacementList = value => {
    try {
      const parsed = JSON.parse(String(value ?? ""));
      if (!Array.isArray(parsed)) return null;
      const pairs = parsed.map(item => {
        if (item && typeof item === "object" && !Array.isArray(item)
            && typeof item.from === "string" && typeof item.to === "string") return {from: item.from, to: item.to};
        if (typeof item === "string" && item.includes("=>")) {
          const [from, ...rest] = item.split("=>");
          return {from: from.trim(), to: rest.join("=>").trim()};
        }
        return null;
      });
      return pairs.every(Boolean) ? pairs : null;
    } catch { return null; }
  };
  const parseRepeatImageGallery = value => {
    if (Array.isArray(value)) {
      return value.filter(item => item && typeof item === "object" && typeof item.path === "string" && item.path.trim())
        .map((item, idx) => ({
          id: String(item.id || `img-${idx}`).trim(),
          path: String(item.path).trim(),
          source: ["upload", "sticker", "manual"].includes(item.source) ? item.source : "upload",
          label: typeof item.label === "string" ? item.label.slice(0, 60) : "",
        }));
    }
    const text = String(value ?? "").trim();
    if (!text || text === "[]") return [];
    try {
      const parsed = JSON.parse(text);
      return Array.isArray(parsed) ? parseRepeatImageGallery(parsed) : [];
    } catch {
      return [];
    }
  };
  const serializeRepeatImageGallery = items => JSON.stringify(
    (Array.isArray(items) ? items : []).map(item => ({
      id: String(item.id || "").trim(),
      path: String(item.path || "").trim(),
      source: ["upload", "sticker", "manual"].includes(item.source) ? item.source : "upload",
      label: typeof item.label === "string" ? item.label.trim().slice(0, 60) : "",
    })).filter(item => item.id && item.path)
  );
  const matchesVisibleWhenRule = (visibleWhen, draft) => {
    if (!visibleWhen) return true;
    if (typeof visibleWhen === "function") {
      try { return Boolean(visibleWhen(draft)); } catch { return true; }
    }
    return Object.entries(visibleWhen).every(([field, expected]) => {
      if (expected === "__has_repeat_interrupt_image__") {
        return parseRepeatImageGallery(draft?.group_repeat_interrupt_images).length > 0
          || (typeof draft?.group_repeat_interrupt_image_path === "string"
              && draft.group_repeat_interrupt_image_path.trim().length > 0);
      }
      return Array.isArray(expected)
        ? expected.includes(draft?.[field])
        : draft?.[field] === expected;
    });
  };
  const COMPONENT_ORDER = ["voice", "at", "text", "face", "image"];
  const COMPONENT_LABELS = {voice: "语音", at: "@ 提及", text: "文字", face: "平台表情", image: "图片"};
  /* 有序 TTS 备用链：与后端 voice_reply.parse_tts_provider_chain 共用同一分隔符集，
     保持原始纯文本字符串存储（空串或逗号分隔 ID），向后 100% 兼容。 */
  const TTS_FALLBACK_SPLIT = /[,，;；\r\n]+/;
  const parseTtsFallbackList = (value, maxItems = null) => {
    const rawItems = Array.isArray(value)
      ? value.filter(item => typeof item === "string")
      : String(value ?? "").split(TTS_FALLBACK_SPLIT);
    const seen = new Set();
    const ordered = [];
    for (const item of rawItems) {
      const id = item.trim();
      if (!id || seen.has(id)) continue;
      seen.add(id);
      ordered.push(id);
      if (maxItems != null && ordered.length >= maxItems) break;
    }
    return ordered;
  };
  const formatTtsFallbackList = ids => (Array.isArray(ids) && ids.length ? ids.join(", ") : "");
  const ttsFallbackCatalog = (item, status) => {
    const raw = typeof item?.catalog === "function" ? (item.catalog(status) || {}) : {};
    const entries = {};
    for (const [key, label] of Object.entries(raw)) {
      if (!key) continue;
      entries[key] = typeof label === "string" && label.trim() ? label.trim() : key;
    }
    return entries;
  };
  const visibleToken = value => value === "\n" ? "换行" : value === "\t" ? "制表符"
    : value === " " ? "空格" : value;
  const wordLabel = value => {
    const folded = value.toLocaleLowerCase();
    if (value === "\n" || folded === "<newline>") return "换行";
    if (value === "\t" || folded === "<tab>") return "制表符";
    if (value === " " || folded === "<space>") return "空格";
    return value;
  };
  /* 世界知识来源令牌：`kb:<kbId>` 是整库引用，`doc:<kbId>:<docId>` 是逐篇引用。
     后端对同一个库只认一种：kb: 在就忽略同库的 doc:。所以页面写值时两者必须互斥，
     否则会出现「界面上库已取消，运行时仍在按 doc: 读这个库」的错觉。
     逐篇选满也不折叠成 kb:——折叠会把以后新增的文档一并纳入，改变覆盖率。 */
  const SOURCE_TOKEN_SPLIT = /[\r\n,;，；]+/;
  const parseSourceTokens = value => String(value ?? "").split(SOURCE_TOKEN_SPLIT)
    .map(token => token.trim()).filter(Boolean);
  const sourceTokenKbId = token => {
    const text = String(token ?? "");
    return text.startsWith("kb:") ? text.slice(3)
      : text.startsWith("doc:") ? text.slice(4).split(":")[0] : "";
  };
  const sourceDocToken = (kbId, docId) => {
    const text = String(docId ?? "");
    return text.startsWith("doc:") ? text : `doc:${String(kbId ?? "")}:${text}`;
  };
  /* 一个库在清单里的四种状态：整库引用、逐篇选满、逐篇选了一部分、没选。
     `docIds` 传目录里的文档令牌（或裸 docId），两种写法都能识别。 */
  const sourceGroupState = (rawValue, {kbId, docIds = []} = {}) => {
    const key = String(kbId ?? "");
    const tokens = new Set(parseSourceTokens(rawValue));
    if (tokens.has(`kb:${key}`)) return "whole";
    const docs = (Array.isArray(docIds) ? docIds : []).map(id => sourceDocToken(key, id));
    if (!docs.length) return "none";
    const chosen = docs.filter(token => tokens.has(token)).length;
    return chosen === 0 ? "none" : chosen === docs.length ? "full" : "partial";
  };
  /* 半选（indeterminate）只有 JS 属性表达得了，HTML 属性做不到。
     重绘后与就地更新后都要调用一次，否则用户会看到「部分选中」被画成未选中。 */
  const syncSourceIndeterminate = root => {
    const inputs = root?.querySelectorAll?.('input[data-wb-source-state="partial"]') || [];
    for (const input of inputs) input.indeterminate = true;
  };
  /* 把一次复选框点击换算成新的 source_ids 文本。纯函数：不读 DOM、不改状态，
     事件处理器与测试共用同一份裁决，避免界面显示与写回值各算一套。
     返回 accepted=false 时 value 原样返回，调用方据此回滚这一次勾选。 */
  function resolveSourceToggle(rawValue, {kbId, docId, checked, docIds = [], limit = 16} = {}) {
    const key = String(kbId ?? "");
    const original = String(rawValue ?? "");
    const tokens = parseSourceTokens(original);
    const docTokens = new Set((Array.isArray(docIds) ? docIds : [])
      .map(id => sourceDocToken(key, id)).filter(Boolean));
    /* 目录里已消失的旧文档令牌也算这个库的逐篇引用，取消时要一并清掉。 */
    const sameKbDoc = token => docTokens.has(token)
      || (token.startsWith("doc:") && sourceTokenKbId(token) === key);
    const wholeToken = `kb:${key}`;
    let next;
    if (docId) {
      const token = sourceDocToken(key, docId);
      next = tokens.filter(item => item !== token && item !== wholeToken);
      if (checked) next.push(token);
    } else if (checked) {
      /* 勾父级 = 整库引用：同库逐篇换成一条 kb:，避免后端忽略它们却仍留在值里。 */
      next = tokens.filter(item => item !== wholeToken && !sameKbDoc(item));
      next.push(wholeToken);
    } else {
      /* 取消父级 = 这个库彻底不引用：整库与同库逐篇都要删。
         只删 kb: 会让「界面已取消、运行时仍按 doc: 读」的问题复现。 */
      next = tokens.filter(item => item !== wholeToken && !sameKbDoc(item));
    }
    /* 重复令牌不增加含义，后端也按首次出现去重；写回时收敛。 */
    next = [...new Set(next)];
    const maximum = Number(limit || 16);
    if (next.length > maximum) {
      return {value: original, accepted: false, notice: `最多读取 ${maximum} 个来源。`};
    }
    return {value: next.join("\n"), accepted: true, notice: ""};
  }
  /* 自我页的三种「轻结构」文本：生日（年份可省、可标农历）、口吻示例（一句一行）
     与词条（顿号分隔的自由文本）。它们在注册表里仍是 TEXT，值按原样保存；
     控件只负责把结构化编辑翻译回字符串，真源始终是 data-wb-field 那一个控件。 */
  const TAG_SPLIT = /[、,，;；\n]+/;
  const parseTagList = value => String(value ?? "").split(TAG_SPLIT)
    .map(part => part.trim()).filter(Boolean);
  const parseQuoteLines = value => String(value ?? "").split(/\r\n|\n|\r/);
  const CHINESE_DIGITS = {零: 0, 〇: 0, 一: 1, 二: 2, 两: 2, 三: 3, 四: 4, 五: 5,
    六: 6, 七: 7, 八: 8, 九: 9};
  const LUNAR_MONTHS = ["", "正", "二", "三", "四", "五", "六", "七", "八", "九", "十", "冬", "腊"];
  const LUNAR_DAYS = ["", "初一", "初二", "初三", "初四", "初五", "初六", "初七", "初八", "初九",
    "初十", "十一", "十二", "十三", "十四", "十五", "十六", "十七", "十八", "十九", "二十",
    "廿一", "廿二", "廿三", "廿四", "廿五", "廿六", "廿七", "廿八", "廿九", "三十"];
  const lunarFormatter = (() => {
    try { return new Intl.DateTimeFormat("en-u-ca-chinese", {
      year: "numeric", month: "long", day: "numeric", timeZone: "UTC",
    }); } catch { return null; }
  })();
  const lunarYearCache = new Map();
  const utcTime = (year, month, day) => {
    const date = new Date(0);
    date.setUTCHours(0, 0, 0, 0);
    date.setUTCFullYear(year, month, day);
    return date.getTime();
  };
  function chineseNumber(text) {
    if (text.startsWith("初")) text = text.slice(1);
    if (/^\d+$/.test(text)) return Number(text);
    if (/^[零〇一二两三四五六七八九]+$/.test(text)) {
      return Number([...text].map(digit => CHINESE_DIGITS[digit]).join(""));
    }
    if (text === "廿") return 20;
    if (text === "卅") return 30;
    if (text.startsWith("廿")) return 20 + (CHINESE_DIGITS[text.slice(1)] || 0);
    if (text.startsWith("卅")) return 30 + (CHINESE_DIGITS[text.slice(1)] || 0);
    if (text === "十") return 10;
    if (text.startsWith("十")) return 10 + (CHINESE_DIGITS[text.slice(1)] || 0);
    if (text.endsWith("十")) return (CHINESE_DIGITS[text[0]] || 0) * 10;
    if (text.includes("十")) {
      const [tens, ones] = text.split("十");
      return (CHINESE_DIGITS[tens] || 1) * 10 + (CHINESE_DIGITS[ones] || 0);
    }
    return CHINESE_DIGITS[text] || 0;
  }
  function parseBirthday(value) {
    const text = String(value ?? "").normalize("NFKC").trim();
    const lunarMarked = /农历|阴历|舊曆|旧历|農曆|陰曆/.test(text);
    const solarMarked = /公历|阳历|新历|陽曆|公曆/.test(text);
    const normalized = text.replace(/[\s·，,]/g, "")
      .replace(/农历|阴历|舊曆|旧历|農曆|陰曆|公历|阳历|新历|陽曆|公曆/g, "")
      .replace(/[()\[\]【】（）]/g, "")
      .replace(/^[:：]/, "")
      .replace(/^(?:每年)?(?:出生年月日|出生日期|生日|出生于|出生|日期)(?:是|为)?[:：]?/, "")
      .replace(/(?:生日|纪念日)$/, "");
    const iso = /^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/.exec(normalized);
    if (iso) return {year: iso[1], month: iso[2], day: iso[3], lunar: lunarMarked, leap: false};
    const monthFirst = /^(\d{1,2})[-/.](\d{1,2})(?:[-/.](\d{4}))?$/.exec(normalized);
    if (monthFirst) return {year: monthFirst[3] || "", month: monthFirst[1], day: monthFirst[2],
      lunar: lunarMarked, leap: false};
    const chinese = /^(?:(\d{4}|[零〇一二两三四五六七八九]{4})年?)?(闰|閏)?(正|冬|腊|[零〇一二两三四五六七八九十\d]{1,3})月((?:初|廿|卅)?[零〇一二两三四五六七八九十\d]{1,3})[日号號]?$/.exec(normalized);
    if (chinese) {
      const month = chinese[3] === "正" ? 1 : chinese[3] === "冬" ? 11
        : chinese[3] === "腊" ? 12 : chineseNumber(chinese[3]);
      const day = chineseNumber(chinese[4]);
      const year = chinese[1] ? (/^\d+$/.test(chinese[1]) ? chinese[1]
        : String(chineseNumber(chinese[1]))) : "";
      const inferredLunar = Boolean(chinese[2] || /^(?:正|冬|腊)/.test(chinese[3])
        || /^(?:初|廿|卅)/.test(chinese[4]));
      const lunar = lunarMarked || (!solarMarked && inferredLunar);
      return {year, month: String(month), day: String(day), lunar, leap: Boolean(chinese[2])};
    }
    return null;
  }
  function birthdayPartsError(parts) {
    const year = parts.year ? Number(parts.year) : null;
    const month = Number(parts.month);
    const day = Number(parts.day);
    if (year != null && (!Number.isInteger(year) || year < 1 || year > 9999)) return "年份需在 1 至 9999 年之间。";
    if (!Number.isInteger(month) || month < 1 || month > 12 || !Number.isInteger(day) || day < 1 || day > 31) {
      return "请核对生日的月份和日期。";
    }
    if (parts.lunar) {
      if (day > 30) return "农历日期最多为三十。";
      if (year != null) {
        const index = lunarDateIndex(year);
        if (!index) return "当前浏览器无法校验这个农历年份，请核对年份或更换浏览器。";
        if (!index.has(month + ":" + (parts.leap ? "1" : "0") + ":" + day)) {
          return "这个年份没有对应的农历日期，请核对月份、日期和闰月。";
        }
      }
    } else {
      const checkYear = year == null ? 2000 : year;
      const daysInMonth = new Date(utcTime(checkYear, month, 0)).getUTCDate();
      if (day > daysInMonth) return "这个公历日期不存在，请核对月份和日期。";
    }
    return "";
  }
  const birthdayText = (parts, lunar, noYear) => {
    const year = !noYear && parts.year ? String(Number(parts.year)) + "年" : "";
    if (lunar) return year + "农历" + (parts.leap ? "闰" : "")
      + LUNAR_MONTHS[Number(parts.month)] + "月" + LUNAR_DAYS[Number(parts.day)];
    return year + Number(parts.month) + "月" + Number(parts.day) + "日";
  };
  function lunarDateIndex(year) {
    if (!lunarFormatter || !Number.isInteger(year) || year < 1 || year > 9999) return null;
    if (lunarYearCache.has(year)) return lunarYearCache.get(year);
    const months = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh",
      "Eighth", "Ninth", "Tenth", "Eleventh", "Twelfth"];
    const found = new Set();
    const start = utcTime(year, 0, 1);
    const stop = utcTime(year + 1, 3, 1);
    try {
      for (let time = start; time < stop; time += 86400000) {
        const parts = Object.fromEntries(lunarFormatter.formatToParts(new Date(time))
          .map(part => [part.type, part.value]));
        if (Number(parts.relatedYear) !== year) continue;
        const match = /^(First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth|Eleventh|Twelfth) Month(bis)?$/i
          .exec(parts.month || "");
        if (!match) continue;
        const month = months.findIndex(name => name.toLowerCase() === match[1].toLowerCase()) + 1;
        found.add(String(month) + ":" + (match[2] ? "1" : "0") + ":" + Number(parts.day));
      }
    } catch { return null; }
    lunarYearCache.set(year, found.size ? found : null);
    return found.size ? found : null;
  }
  const fireInput = el => el.dispatchEvent(new Event("input", {bubbles: true}));
  const displayValue = (item, value) => item.input === "line-list"
    ? (parseStringList(value) || []).map(word => word === "\n" ? "<newline>" : word).join(" · ") || "（空）"
    : item.input === "word-list"
    ? (parseStringList(value) || []).map(wordLabel).join("、") || "（空）"
    : item.input === "replacement-list"
      ? (parseReplacementList(value) || []).map(pair => `${visibleToken(pair.from)} → ${visibleToken(pair.to) || "删除"}`).join("、") || "（空）"
      : item.input === "order-list"
        ? (parseStringList(value) || []).map(kind => COMPONENT_LABELS[kind] || kind).join(" → ") || "自然顺序"
        : item.input === "tts-fallback-list"
          ? (parseTtsFallbackList(value).join(" → ") || "未设置")
          : item.choices ? choiceText(item, value) : value;

  /* 下拉的选项键是字符串，而字段本身可能是整数；比较与写回都要先归一。 */
  const choiceKey = (item, value) => (item.choices ? String(value) : value);
  const coerceChoice = (item, value) => (item.kind === "int" ? Number(value)
    : item.kind === "float" ? Number(value) : value);

  function valid(item, value) {
    /* 快照可能带出本页面不编辑的字段（如群唤醒、风控开关）。
       那些字段没有控件、也没有契约，就不在这里判——
       它们既不会被改动，也不会进入 changes。 */
    if (!item) return true;
    if (item.kind === "bool") return typeof value === "boolean";
    if (item.input === "word-list" || item.input === "line-list") {
      const words = parseStringList(value);
      const policy = item.listPolicy || {};
      if (!words || words.length < (policy.minItems || 0) || words.length > (policy.maxItems || 80)
          || words.some(word => !word.length || word.length > (policy.maxLength || 200))) return false;
      if (policy.unique === "exact" && new Set(words).size !== words.length) return false;
      if (policy.unique === "casefold"
          && new Set(words.map(word => word.toLocaleLowerCase())).size !== words.length) return false;
      if (policy.numericIds && words.some(word => !/^[0-9]+$/.test(word) || word.startsWith("0"))) return false;
      return true;
    }
    if (item.input === "chips" && item.chipOptions?.mode === "multi") {
      const options = item.chipOptions.options || [];
      const parts = parseTagList(value);
      return parts.length > 0 && parts.every(part => options.includes(part))
        && new Set(parts).size === parts.length;
    }
    if (item.input === "replacement-list") {
      const pairs = parseReplacementList(value);
      const policy = item.listPolicy || {};
      return Boolean(pairs && pairs.length <= (policy.maxItems || 80)
        && pairs.every(pair => pair.from.trim().length > 0
          && pair.from.length <= (policy.fromMaxLength || 200)
          && pair.to.length <= (policy.toMaxLength || 500)));
    }
    if (item.input === "order-list") {
      const order = parseStringList(value);
      return Boolean(order && order.length <= COMPONENT_ORDER.length
        && order.every(kind => COMPONENT_ORDER.includes(kind))
        && new Set(order).size === order.length);
    }
    if (item.input === "tts-fallback-list") {
      if (typeof value !== "string") return false;
      const policy = item.listPolicy || {};
      const maxItems = policy.maxItems || 5;
      const maxChars = item.maximumChars ?? policy.maxChars ?? 512;
      if (Array.from(value).length > maxChars) return false;
      const rawParts = value.split(TTS_FALLBACK_SPLIT).map(part => part.trim()).filter(Boolean);
      return rawParts.length <= maxItems && new Set(rawParts).size === rawParts.length;
    }
    if (item.input === "quotes" && item.listPolicy) {
      if (typeof value !== "string") return false;
      const policy = item.listPolicy;
      const lines = parseQuoteLines(value).map(line => line.trim()).filter(Boolean);
      if (policy.minItems != null && lines.length < policy.minItems) return false;
      if (policy.maxItems != null && lines.length > policy.maxItems) return false;
      if (policy.lineMaxChars != null && lines.some(line => Array.from(line).length > policy.lineMaxChars)) return false;
    }
    if (item.input === "repeat-image-gallery") {
      if (typeof value !== "string") return false;
      const policy = item.listPolicy || {};
      const maxItems = policy.maxItems ?? 10;
      const labelMax = policy.labelMaxChars ?? 60;
      const trimmed = value.trim();
      if (!trimmed || trimmed === "[]") return true;
      try {
        const parsed = JSON.parse(trimmed);
        if (!Array.isArray(parsed) || parsed.length > maxItems) return false;
        const ids = new Set();
        for (const entry of parsed) {
          if (!entry || typeof entry !== "object" || typeof entry.id !== "string" || !entry.id.trim()) return false;
          if (ids.has(entry.id)) return false;
          ids.add(entry.id);
          if (typeof entry.path !== "string" || !entry.path.trim()) return false;
          if (entry.label != null && (typeof entry.label !== "string" || Array.from(entry.label).length > labelMax)) return false;
        }
        return true;
      } catch {
        return false;
      }
    }
    /* 有档位的字段只接受档位内的值；数字字段的草稿已是数字，比较前先归一成字符串。 */
    if (item.choices) return Object.hasOwn(item.choices, String(value));
    if (item.kind === "int") {
      return Number.isInteger(value)
        && (item.minimum == null || value >= item.minimum)
        && (item.maximum == null || value <= item.maximum);
    }
    if (item.kind === "float") {
      return typeof value === "number" && Number.isFinite(value)
        && (item.minimum == null || value >= item.minimum)
        && (item.maximum == null || value <= item.maximum);
    }
    if (item.maximumChars != null && Array.from(String(value ?? "")).length > item.maximumChars) return false;
    return typeof value === "string";
  }

  /* 概率字段在界面按百分比编辑，契约里仍是 0–1 的小数。 */
  const toDisplay = (item, value) => item.kind === "float" && item.maximum === 1 && item.minimum === 0
    ? Number((value * 100).toFixed(Math.max(0, item.decimals + 2))) : value;
  const fromDisplay = (item, value) => item.kind === "float" && item.maximum === 1 && item.minimum === 0
    ? Number((value / 100).toFixed(Math.max(0, item.decimals + 2))) : value;

  /* === 渲染 === */
  function railMarkup(state, name, item, provenance, container) {
    const source = provenance?.[name]?.layer ?? null;
    const writeLayer = item.writeLayer || container.writeLayer;
    const nodes = container.layers.map(layer => {
      const sourceClass = layer === source ? " is-source" : "";
      const editable = item.editable.length && !item.editable.includes(layer) ? " is-locked" : " is-editable";
      const label = LAYER_LABELS[layer] || layer;
      const shortLabel = LAYER_SHORT_LABELS[layer] || layer;
      const inherits = (!item.editable.length || item.editable.includes(layer))
        ? (layer === writeLayer ? "本次保存写入这一层" : `${label}层可写`)
        : `${shortLabel}层不适用于这一字段`;
      return `<span class="wb-node${sourceClass}${editable}" data-layer="${e(layer)}"`
        + ` title="${e(label)}层 · ${e(layer === source ? "当前生效值来自这里" : inherits)}"></span>`;
    }).join("");
    return `<div class="wb-rail${container.drawRails ? "" : " is-drawn"}" data-rail="${e(name)}"`
      + ` aria-hidden="true">${nodes}</div>`;
  }

  let hintSequence = 0;
  function scopeHintMarkup(text, label = "查看保存范围与来源") {
    const id = `wb-context-${++hintSequence}`;
    return `<span class="wb-context"><button type="button" class="wb-context-toggle" data-scope-hint`
      + ` aria-label="${e(label)}" aria-expanded="false" aria-controls="${id}" aria-describedby="${id}">ⓘ</button>`
      + `<span class="wb-context-tip" id="${id}" role="tooltip" popover="manual">${e(text)}</span></span>`;
  }
  function hintContext(target) {
    return target.closest?.(".wb-context") || target.closest?.(".wb-save-context")?.querySelector(".wb-context");
  }
  function showScopeHint(context) {
    const tip = context?.querySelector(".wb-context-tip");
    if (!tip) return;
    tip.showPopover();
    const trigger = context.querySelector("[data-scope-hint]").getBoundingClientRect();
    const bounds = tip.getBoundingClientRect(), gap = 8;
    const width = document.documentElement.clientWidth, height = document.documentElement.clientHeight;
    tip.style.left = `${Math.max(gap, Math.min(trigger.left, width - bounds.width - gap))}px`;
    tip.style.top = `${Math.max(gap, trigger.bottom + gap + bounds.height <= height
      ? trigger.bottom + gap : trigger.top - bounds.height - gap)}px`;
  }
  function hideScopeHint(context) {
    context?.querySelector(".wb-context-tip")?.hidePopover();
  }
  function dismissScopeHints(root) {
    root?.querySelectorAll(".wb-context").forEach(context => {
      context.classList.remove("is-open");
      context.querySelector("[data-scope-hint]")?.setAttribute("aria-expanded", "false");
      hideScopeHint(context);
    });
  }
  function scopeHintClick(event) {
    const button = event.target.closest?.("[data-scope-hint]");
    if (!button) return false;
    event.stopPropagation?.();
    const context = button.closest(".wb-context");
    const open = button.getAttribute("aria-expanded") !== "true";
    button.setAttribute("aria-expanded", String(open));
    context.classList.toggle("is-open", open);
    context.classList.toggle("is-dismissed", !open);
    if (open) showScopeHint(context); else hideScopeHint(context);
    return true;
  }
  function scopeHintKeydown(event) {
    if (event.key !== "Escape") return false;
    const context = hintContext(event.target);
    if (!context) return false;
    context.classList.remove("is-open");
    context.classList.add("is-dismissed");
    context.querySelector("[data-scope-hint]")?.setAttribute("aria-expanded", "false");
    hideScopeHint(context);
    event.preventDefault();
    event.stopPropagation?.();
    return true;
  }
  function scopeHintReset(event) {
    const context = hintContext(event.target);
    if (!context) return;
    if (["pointerout", "focusout"].includes(event.type)) {
      const wrapper = context.closest(".wb-save-context") || context;
      if (wrapper.contains(event.relatedTarget)) return;
      if (!context.classList.contains("is-open")) hideScopeHint(context);
      return;
    }
    context.classList.remove("is-dismissed");
    if (event.type === "pointerover" && event.pointerType === "touch") return;
    if (event.type === "focusin" && !event.target.matches(":focus-visible")) return;
    showScopeHint(context);
  }
  function scopeObjectForEndpoint(endpoint) {
    const product = window.CompanionProduct;
    const match = String(endpoint || "").match(/\/targets\/([^/]+)\/roles\/([^/]+)(?:\/|$)/);
    const target = match && product?.targets?.().find(item => item.target_id === match[1]);
    const role = target?.roles?.find(item => item.role_id === match[2]);
    return {role: role ? product.roleLabel?.(role) || role.role_name || "当前角色" : "",
      target: target ? product.targetLabel?.(target) || target.display_name || "所选会话" : "",
      account: target ? product.accountLabel?.(target) || target.account_name || "" : ""};
  }
  function saveScopeLabel(layer, object = {}) {
    const label = {installation: "全局默认设置", role: object.role ? `${object.role}的角色默认` : "当前角色默认",
      relationship: `${object.role || "当前角色"}与${object.target || "所选用户"}的关系设置`,
      window: object.target ? `${object.target}的覆盖设置` : "当前窗口覆盖"}[layer] || "当前配置";
    const details = [layer === "window" && object.role ? `角色：${object.role}` : "",
      layer !== "installation" && object.account ? `Bot：${object.account}` : ""].filter(Boolean);
    return label + (details.length ? `（${details.join(" · ")}）` : "");
  }
  function fieldScopeMarkup(state, name, item, provenance, container) {
    const source = provenance?.[name]?.layer;
    const lines = [`保存到：${saveScopeLabel(item.writeLayer || container.writeLayer, container.scopeObject)}`];
    if (source) lines.push(`${provenance[name].explicit === false ? "继承自" : "当前值来自"}：${LAYER_ORIGINS[source] || source}`);
    if (provenance?.[name]?.explicit === false && state.draft[name] !== state.base?.[name]) {
      lines.push(`覆盖前的继承值：${displayValue(item, state.base?.[name])}`);
    }
    return scopeHintMarkup(lines.join("\n"), `${item.label || name}的保存范围与来源`);
  }

  function controlMarkup(item, value, locked, state, container = null) {
    const dis = locked ? " disabled" : "";
    if (item.kind === "bool") {
      return `<label class="wb-switch"><input type="checkbox" data-wb-field="${e(item.name)}" ${value ? "checked" : ""}${dis}>`
        + `<span class="wb-switch-track" aria-hidden="true"></span>`
        + `<span class="wb-switch-state">${value ? "已开启" : "已关闭"}</span></label>`;
    }
    if (item.segmented) {
      const selected = choiceKey(item, value);
      const choices = Object.entries(item.choices || {}).map(([key, text]) =>
        "<label class=\"wb-segmented-option\"><input type=\"radio\" data-wb-field=\"" + e(item.name) + "\""
        + " name=\"wb-" + e(item.name) + "\" value=\"" + e(key) + "\""
        + (selected === key ? " checked" : "") + dis + "><span>" + e(text)
        + "</span></label>").join("");
      return "<div class=\"wb-segmented\" role=\"radiogroup\" aria-label=\""
        + e(item.label || item.name) + "\">" + choices + "</div>";
    }
    if (item.choices && item.input !== "chips") {
      /* 枚举：空值是合法的「跟随上级」，所以不自动补一个选中项。
         草稿可能是数字（整数档位字段），选项键一定是字符串，比较前先归一。 */
      const selected = choiceKey(item, value);
      const options = Object.entries(item.choices).map(([key, text]) =>
        `<option value="${e(key)}" ${selected === key ? "selected" : ""}>${e(text)}</option>`).join("");
      return `<select data-wb-field="${e(item.name)}"${dis}>${options}</select>`;
    }
    if (item.kind === "text" && item.input === "source-checklist") {
      const selected = new Set(parseSourceTokens(value));
      const sources = item.catalog?.(state.status) || [];
      const selectedLimit = Number(state.draft?.source_limit || 16);
      const option = (id, label, detail, attributes = "", {checked = selected.has(id), muted = false} = {}) =>
        `<label class="wb-source-option${muted ? " is-disabled" : ""}"><input type="checkbox" data-wb-field="${e(item.name)}"`
        + ` data-wb-source-id="${e(id)}"${attributes} ${checked ? "checked" : ""}${muted || locked ? " disabled" : ""}>`
        + `<span><b>${e(label)}</b>${detail ? `<small>${e(detail)}</small>` : ""}</span></label>`;
      const rows = sources.map(source => {
        if (source.type === "missing") {
          return `<div class="wb-source-missing">${option(source.id, source.name || source.id,
            "AstrBot 中已不可用", " data-wb-source-missing")}</div>`;
        }
        const kbId = String(source.kb_id || "");
        const docs = Array.isArray(source.documents) ? source.documents : [];
        const docIds = docs.map(doc => doc.id);
        /* 父级代表整库：整库令牌在、或逐篇已选满，才显示为已勾选；
           只选了一部分时父级不勾选，改用半选表达「本库只引用一部分」。 */
        const groupState = sourceGroupState(value, {kbId, docIds});
        const chosenDocs = docIds.filter(id => selected.has(id)).length;
        const plainDetail = `${Number(source.doc_count || docs.length)} 篇文档 · ${Number(source.chunk_count || 0)} 段`;
        const detail = groupState === "full" || groupState === "partial"
          ? `逐篇引用 · 已选 ${chosenDocs}/${docs.length} 篇` : plainDetail;
        const base = option(source.id, `${source.emoji ? source.emoji + " " : ""}${source.name || kbId}`,
          detail,
          ` data-wb-source-base="${e(kbId)}" data-wb-source-detail="${e(plainDetail)}"`
          + (groupState === "partial" ? ` aria-checked="mixed" data-wb-source-state="partial"` : ""),
          {checked: groupState === "whole" || groupState === "full"});
        const docRows = docs.map(doc => option(doc.id, doc.name || doc.doc_id,
          `${doc.file_type || "文档"} · ${Number(doc.chunk_count || 0)} 段`,
          ` data-wb-source-document="${e(kbId)}"`,
          /* 整库引用时逐篇令牌即便残留在值里也不生效，界面不再同时显示勾选。 */
          {muted: groupState === "whole",
            checked: groupState === "whole" ? false : selected.has(doc.id)})).join("");
        /* 整库模式下单篇选择不生效，先说明再置灰，否则用户会以为勾不动是坏了。 */
        const hint = groupState === "whole" && docs.length
          ? `<p class="wb-source-whole-hint">整库引用中：本库 ${docs.length} 篇文档整体参与引用。需要逐篇选择时，请先取消整库。</p>`
          : "";
        return `<section class="wb-source-group" data-wb-source-state="${groupState}">${base}${hint}`
          + `${source.description ? `<p>${e(source.description)}</p>` : ""}`
          + `${docRows ? `<div class="wb-source-documents">${docRows}</div>` : ""}</section>`;
      }).join("");
      const empty = state.status?.knowledge_sources_available === false
        ? "AstrBot 知识库暂不可用" : "暂无 AstrBot 知识库";
      const count = selected.size;
      return `<div class="wb-source-picker" data-wb-source-limit="${e(selectedLimit)}">`
        + (rows || `<div class="wb-empty-list">${e(empty)}</div>`)
        + `<span class="wb-source-count">已选 ${count} / ${selectedLimit} 项</span></div>`;
    }
    if (item.kind === "text" && item.input === "identity-checklist") {
      let selected = [];
      try {
        const parsed = JSON.parse(String(value || "[]"));
        if (Array.isArray(parsed)) selected = parsed.filter(id => typeof id === "string");
      } catch {}
      const selectedSet = new Set(selected);
      const entries = item.catalog?.(state.status) || {};
      const option = (id, label, missing = false) => `<label class="wb-source-option">`
        + `<input type="checkbox" data-wb-field="${e(item.name)}" data-wb-identity-id="${e(id)}"`
        + `${selectedSet.has(id) ? " checked" : ""}${dis}>`
        + `<span><b>${e(label)}</b>${missing ? "<small>当前角色目录中暂不可用</small>" : ""}</span></label>`;
      const rows = Object.entries(entries).filter(([id]) => id).map(([id, label]) => option(id, label));
      selected.filter(id => !Object.hasOwn(entries, id)).forEach((id, index) =>
        rows.push(option(id, `已选身份 ${index + 1}`, true)));
      return `<div class="wb-source-picker wb-identity-picker">`
        + (rows.join("") || `<div class="wb-empty-list">暂无当前角色已绑定的私聊对象</div>`)
        + `<span class="wb-source-count">已选 ${selectedSet.size} 项</span></div>`;
    }
    if (item.kind === "text" && item.input === "tts-fallback-list") {
      const policy = item.listPolicy || {};
      const maxItems = policy.maxItems || 5;
      const ids = parseTtsFallbackList(value, maxItems);
      const catalog = ttsFallbackCatalog(item, state.status);
      const catalogEntries = Object.entries(catalog);
      const selectedSet = new Set(ids);
      const atLimit = ids.length >= maxItems;
      const manualOpen = Boolean(state.ttsManualOpen?.has?.(item.name));
      const feedback = typeof state.ttsFeedback?.[item.name] === "string" ? state.ttsFeedback[item.name] : "";
      const emptyText = policy.emptyText || "暂未配置备用模型，主引擎失败时将直接退回文字";
      const rows = ids.map((id, index) => {
        const known = Object.hasOwn(catalog, id);
        const displayLabel = known ? catalog[id] : id;
        const showSubtitle = known && displayLabel !== id;
        const canDrag = !locked && ids.length > 1;
        return `<li class="wb-tts-fb-row${known ? "" : " is-missing"}" data-wb-tts-fb-item="${e(item.name)}"`
          + ` data-wb-tts-fb-index="${index}" data-wb-tts-fb-id="${e(id)}" draggable="${canDrag ? "true" : "false"}">`
          + `<span class="wb-tts-fb-handle${canDrag ? "" : " is-static"}" aria-hidden="true" title="${canDrag ? "拖拽调整顺序" : ""}">${icon("grip-vertical")}</span>`
          + `<span class="wb-tts-fb-rank" aria-hidden="true">${index + 1}</span>`
          + `<span class="wb-tts-fb-copy"><span class="wb-tts-fb-title-row">`
          + `<strong class="wb-tts-fb-name" title="${e(displayLabel)}">${e(displayLabel)}</strong>`
          + (known ? "" : `<span class="wb-tts-fb-badge is-missing">未在当前 TTS 列表</span>`)
          + `</span>`
          + (showSubtitle ? `<code class="wb-tts-fb-id" title="${e(id)}">${e(id)}</code>` : "")
          + `</span>`
          + `<span class="wb-tts-fb-ops">`
          + `<button type="button" class="wb-tts-fb-op" data-wb-tts-fb-move="up" data-wb-tts-fb-field="${e(item.name)}"`
          + ` data-wb-tts-fb-index="${index}" aria-label="上移 ${e(displayLabel)}" title="上移"${locked || index === 0 ? " disabled" : ""}>${icon("chevron-up")}</button>`
          + `<button type="button" class="wb-tts-fb-op" data-wb-tts-fb-move="down" data-wb-tts-fb-field="${e(item.name)}"`
          + ` data-wb-tts-fb-index="${index}" aria-label="下移 ${e(displayLabel)}" title="下移"${locked || index === ids.length - 1 ? " disabled" : ""}>${icon("chevron-down")}</button>`
          + `<button type="button" class="wb-tts-fb-op is-remove" data-wb-tts-fb-remove="${e(item.name)}"`
          + ` data-wb-tts-fb-index="${index}" aria-label="移除 ${e(displayLabel)}" title="移除"${dis}>${icon("x")}</button>`
          + `</span></li>`;
      }).join("");
      const selectPlaceholder = atLimit
        ? `已达上限（${maxItems} / ${maxItems}）`
        : catalogEntries.length ? "＋ 添加备用 TTS 扩展…" : "当前暂无可选 TTS 扩展";
      const selectOptions = catalogEntries.map(([pid, label]) => {
        const added = selectedSet.has(pid);
        return `<option value="${e(pid)}"${added ? " disabled" : ""}>${e(added ? `${label}（已添加）` : label)}</option>`;
      }).join("");
      const selectDisabled = locked || atLimit || !catalogEntries.length ? " disabled" : "";
      const listMarkup = ids.length
        ? `<ol class="wb-tts-fb-list" data-wb-tts-fb-list="${e(item.name)}" aria-label="${e(item.label || item.name)}优先级顺序">${rows}</ol>`
        : `<div class="wb-tts-fb-empty" data-wb-tts-fb-empty="${e(item.name)}">${e(emptyText)}</div>`;
      return `<div class="wb-tts-fallback" data-wb-tts-fallback="${e(item.name)}" data-wb-max="${maxItems}">`
        + `<input type="hidden" data-wb-field="${e(item.name)}" value="${e(value)}">`
        + listMarkup
        + `<div class="wb-tts-fb-bar">`
        + `<select class="wb-tts-fb-select" data-wb-tts-fb-select="${e(item.name)}" aria-label="添加${e(item.label || "备用 TTS 扩展")}"${selectDisabled}>`
        + `<option value="">${e(selectPlaceholder)}</option>${selectOptions}</select>`
        + `<span class="wb-tts-fb-count${atLimit ? " is-full" : ""}" data-wb-tts-fb-count="${e(item.name)}">${ids.length} / ${maxItems}</span>`
        + `<button type="button" class="wb-tts-fb-manual-toggle${manualOpen ? " is-open" : ""}" data-wb-tts-fb-manual-toggle="${e(item.name)}" aria-expanded="${manualOpen}"${dis}>`
        + `${icon("pencil-line")}<span>手动输入 ID</span></button>`
        + `</div>`
        + `<div class="wb-tts-fb-manual" data-wb-tts-fb-manual="${e(item.name)}"${manualOpen ? "" : " hidden"}>`
        + `<input type="text" class="wb-tts-fb-manual-input" data-wb-tts-fb-manual-input="${e(item.name)}"`
        + ` placeholder="输入或粘贴 TTS 扩展 ID（支持逗号 / 换行分隔）" aria-label="手动输入${e(item.label || "备用 TTS 扩展")} ID"${locked || atLimit ? " disabled" : ""}>`
        + `<button type="button" class="wb-keyword-add wb-tts-fb-manual-add" data-wb-tts-fb-manual-add="${e(item.name)}"${locked || atLimit ? " disabled" : ""}>`
        + `${icon("plus")}<span>添加</span></button>`
        + `</div>`
        + (feedback ? `<p class="wb-tts-fb-feedback" data-wb-tts-fb-feedback="${e(item.name)}" role="status" aria-live="polite">${e(feedback)}</p>` : "")
        + `</div>`;
    }
    if (item.catalog) {
      /* 选项在读取之后才知道（如 TTS 扩展目录），所以由分区声明一个
         取选项的函数；当前值不在目录里时补一条标注，避免选择被静默改写。 */
      const entries = item.catalog(state.status) || {};
      if (value !== undefined && value !== null && !Object.hasOwn(entries, value)) {
        entries[value] = `${value}（暂不可用）`;
      }
      const options = Object.entries(entries).map(([key, text]) =>
        `<option value="${e(key)}" ${value === key ? "selected" : ""}>${e(text)}</option>`).join("");
      return `<select data-wb-field="${e(item.name)}"${dis}>${options}</select>`;
    }
    if (item.kind === "text" && item.input === "line-list") {
      const words = parseStringList(value) || [];
      const policy = item.listPolicy || {};
      const limit = policy.maxItems || 80;
      const rows = Math.max(4, Math.min(8, words.length + 1));
      return `<div class="wb-line-list-editor"><textarea class="wb-line-list" data-wb-field="${e(item.name)}"`
        + ` data-wb-line-list="${e(item.name)}" rows="${rows}" aria-label="${e(item.label || item.name)}"${dis}>`
        + `${e(lineListText(words))}</textarea><div class="wb-word-tools"><span class="wb-line-list-count">${words.length} / ${limit} 项 · 每行一个，<newline> 表示换行</span></div></div>`;
    }
    if (item.kind === "text" && item.input === "word-list") {
      const words = parseStringList(value) || [];
      const policy = item.listPolicy || {};
      const limit = policy.maxItems || 80;
      const chips = words.map((word, index) =>
        "<span class=\"wb-keyword\"><span>" + e(wordLabel(word)) + "</span>"
        + "<button type=\"button\" data-wb-word-remove=\"" + e(item.name) + "\""
        + " data-wb-word-index=\"" + index + "\" aria-label=\"删除 "
        + e(wordLabel(word)) + "\" title=\"删除\""
        + (words.length <= (policy.minItems || 0) ? " disabled" : "")
        + ">" + icon("x") + "</button></span>").join("");
      const specialLabels = {newline: "换行", space: "空格", tab: "制表符"};
      const specialWords = {newline: "\n", space: " ", tab: "\t"};
      const specials = (policy.specials || []).map(special => {
        const present = words.includes(specialWords[special]);
        const glyph = special === "newline" ? icon("corner-down-left") : "";
        return "<button type=\"button\" class=\"wb-word-special\" data-wb-word-special=\""
          + e(special) + "\" data-wb-word-field=\"" + e(item.name) + "\""
          + (locked || present || words.length >= limit ? " disabled" : "") + ">"
          + glyph + "<span>" + e(specialLabels[special] || special) + "</span></button>";
      }).join("");
      const quickWords = (policy.quickAdd || []).map(option => {
        const entry = typeof option === "string" ? {value: option, label: option}
          : option && typeof option === "object" ? option : null;
        if (!entry) return "";
        const special = Object.hasOwn(specialWords, entry.special) ? entry.special : "";
        const word = special ? specialWords[special] : String(entry.value ?? "");
        if (!word) return "";
        const label = String(entry.label ?? (special ? specialLabels[special] : word));
        const present = words.includes(word);
        const valueAttribute = special
          ? `data-wb-word-special=\"${e(special)}\"` : `data-wb-word-value=\"${e(word)}\"`;
        const glyph = special === "newline" ? icon("corner-down-left") : "";
        return `<button type=\"button\" class=\"wb-word-special\" ${valueAttribute}`
          + ` data-wb-word-field=\"${e(item.name)}\"`
          + (locked || present || words.length >= limit ? " disabled" : "") + ">"
          + glyph + `<span>${e(label)}</span></button>`;
      }).join("");
      return "<div class=\"wb-word-editor\" data-wb-word-list=\"" + e(item.name) + "\">"
        + "<div class=\"wb-keywords\" role=\"group\" aria-label=\"" + e(item.label || item.name) + "\">"
        + chips + "<input class=\"wb-keyword-input\" type=\"text\" data-wb-word-input=\""
        + e(item.name) + "\" maxlength=\"" + e(policy.maxLength || 200)
        + "\" aria-label=\"添加" + e(item.label || "词条") + "\" placeholder=\"" + e(policy.placeholder || "添加词条") + "\""
        + " title=\"按 Enter 添加\"" + (locked || words.length >= limit ? " disabled" : "") + ">"
        + "<button type=\"button\" class=\"wb-keyword-add\" data-wb-word-add=\"" + e(item.name) + "\""
        + (locked || words.length >= limit ? " disabled" : "") + ">"
        + icon("plus") + "<span>添加</span></button></div>"
        + "<div class=\"wb-word-tools\">" + specials
        + (quickWords ? "<span class=\"wb-word-tools-label\">" + e(policy.quickAddLabel || "常用分段词")
          + "</span>" + quickWords : "")
        + "<span>" + words.length + " / " + limit
        + "</span></div></div>";
    }
    if (item.kind === "text" && item.input === "replacement-list") {
      const pairs = parseReplacementList(value) || [];
      const policy = item.listPolicy || {};
      const limit = policy.maxItems || 80;
      const entries = pairs.map((pair, index) =>
        "<div class=\"wb-replacement-chip\"><span>" + e(visibleToken(pair.from)) + "</span>"
        + "<span class=\"wb-replacement-arrow\" aria-hidden=\"true\">→</span><span>"
        + e(visibleToken(pair.to) || "删除") + "</span><button type=\"button\" data-wb-replacement-remove=\""
        + e(item.name) + "\" data-wb-replacement-index=\"" + index
        + "\" aria-label=\"删除替换规则\" title=\"删除\"" + dis + ">" + icon("x") + "</button></div>").join("");
      return "<div class=\"wb-replacement-editor\" data-wb-replacement-list=\"" + e(item.name) + "\">"
        + "<div class=\"wb-replacement-list\" role=\"list\" aria-label=\"" + e(item.label || item.name) + "\">"
        + entries + (pairs.length ? "" : "<span class=\"wb-empty-list\">尚未添加规则</span>") + "</div>"
        + "<div class=\"wb-replacement-form\" data-wb-replacement-form=\"" + e(item.name) + "\">"
        + "<input type=\"text\" data-wb-replacement-from=\"" + e(item.name) + "\" maxlength=\""
        + e(policy.fromMaxLength || 200) + "\" aria-label=\"匹配原词\" placeholder=\"匹配原词\"" + (locked || pairs.length >= limit ? " disabled" : "") + ">"
        + "<span class=\"wb-replacement-arrow\" aria-hidden=\"true\">→</span>"
        + "<input type=\"text\" data-wb-replacement-to=\"" + e(item.name) + "\" maxlength=\""
        + e(policy.toMaxLength || 500) + "\" aria-label=\"替换文本\" placeholder=\"替换文本（留空表示删除）\"" + (locked || pairs.length >= limit ? " disabled" : "") + ">"
        + "<button type=\"button\" class=\"wb-keyword-add\" data-wb-replacement-add=\"" + e(item.name) + "\""
        + (locked || pairs.length >= limit ? " disabled" : "") + ">" + icon("plus") + "<span>添加</span></button></div>"
        + "<div class=\"wb-word-tools\"><span>" + pairs.length + " / " + limit + " 条</span></div></div>";
    }
    if (item.kind === "text" && item.input === "order-list") {
      const order = parseStringList(value) || [];
      if (!order.length) {
        return "<div class=\"wb-order-editor\"><div class=\"wb-order-natural\">"
          + icon("shuffle") + "<span>跟随自然顺序</span></div><button type=\"button\" class=\"wb-keyword-add\""
          + " data-wb-order-start=\"" + e(item.name) + "\"" + dis + ">" + icon("list-ordered")
          + "<span>自定义顺序</span></button></div>";
      }
      const rows = order.map((kind, index) =>
        "<li class=\"wb-order-item\"><span class=\"wb-order-index\">" + (index + 1) + "</span><strong>"
        + e(COMPONENT_LABELS[kind] || kind) + "</strong><button type=\"button\" data-wb-order-move=\"up\""
        + " data-wb-order-index=\"" + index + "\" aria-label=\"上移" + e(COMPONENT_LABELS[kind] || kind)
        + "\" title=\"上移\"" + (locked || index === 0 ? " disabled" : "") + ">" + icon("chevron-up")
        + "</button><button type=\"button\" data-wb-order-move=\"down\" data-wb-order-index=\"" + index
        + "\" aria-label=\"下移" + e(COMPONENT_LABELS[kind] || kind) + "\" title=\"下移\""
        + (locked || index === order.length - 1 ? " disabled" : "") + ">" + icon("chevron-down")
        + "</button><button type=\"button\" data-wb-order-remove=\"" + e(item.name) + "\" data-wb-order-index=\""
        + index + "\" aria-label=\"移除" + e(COMPONENT_LABELS[kind] || kind) + "\" title=\"移除\""
        + dis + ">" + icon("x") + "</button></li>").join("");
      const available = COMPONENT_ORDER.filter(kind => !order.includes(kind));
      const options = available.map(kind => "<option value=\"" + e(kind) + "\">"
        + e(COMPONENT_LABELS[kind]) + "</option>").join("");
      return "<div class=\"wb-order-editor\"><ol class=\"wb-order-list\" aria-label=\"自定义发送顺序\">"
        + rows + "</ol><div class=\"wb-order-tools\"><select data-wb-order-add-select=\"" + e(item.name)
        + "\" aria-label=\"添加组件\"" + (locked || !available.length ? " disabled" : "") + ">"
        + "<option value=\"\">添加组件…</option>" + options + "</select><button type=\"button\""
        + " class=\"wb-word-special\" data-wb-order-add=\"" + e(item.name) + "\"" + (locked || !available.length ? " disabled" : "")
        + ">" + icon("plus") + "<span>添加</span></button><button type=\"button\" class=\"wb-word-special\""
        + " data-wb-order-natural=\"" + e(item.name) + "\"" + dis + ">" + icon("rotate-ccw") + "<span>恢复自然顺序</span></button></div></div>";
    }
    /* 文字字段是保存真源；识别到日期后，历法选择器可继续细调。 */
    if (item.kind === "text" && item.input === "date") {
      const parts = parseBirthday(value);
      const dateError = parts ? birthdayPartsError(parts) : "";
      const lunar = parts?.lunar || false;
      const noYear = parts ? !parts.year : false;
      const picker = parts && !parts.lunar
        ? `${noYear ? "2000" : parts.year.padStart(4, "0")}-${parts.month.padStart(2, "0")}-${parts.day.padStart(2, "0")}` : "";
      const selectedMonth = parts ? Number(parts.month) : "";
      const selectedDay = parts ? Number(parts.day) : "";
      const year = noYear ? "" : parts?.year || "";
      const monthOptions = Array.from({length: 12}, (_, index) => index + 1).map(month =>
        `<option value="${month}"${selectedMonth === month ? " selected" : ""}>${LUNAR_MONTHS[month]}月</option>`).join("");
      const dayOptions = Array.from({length: 30}, (_, index) => index + 1).map(day =>
        `<option value="${day}"${selectedDay === day ? " selected" : ""}>${LUNAR_DAYS[day]}</option>`).join("");
      return `<div class="wb-date" data-wb-date-group="${e(item.name)}" data-wb-date-invalid="${String(Boolean(dateError))}">`
        + `<input type="text" class="wb-date-text" data-wb-field="${e(item.name)}"`
        + ` data-wb-date-text="${e(item.name)}" value="${e(value)}"`
        + ` aria-label="${e(item.label || item.name)}文字输入"`
        + ` placeholder="如：农历五月初八 / 2000-05-08 / 每年冬至"${dis}>`
        + `<div class="wb-date-solar"${lunar ? " hidden" : ""}>`
        + `<input type="date" data-wb-date="${e(item.name)}" data-wb-date-role="picker" value="${e(picker)}"`
        + ` aria-label="${e(item.label || item.name)}公历日期"${dis}></div>`
        + `<div class="wb-date-lunar"${lunar ? "" : " hidden"}>`
        + `<label class="wb-date-year"><span>农历年份</span><input type="number" min="1" max="9999" step="1"`
        + ` data-wb-date="${e(item.name)}" data-wb-date-role="year" value="${e(year)}"`
        + ` aria-label="${e(item.label || item.name)}农历年份"${noYear ? " disabled" : ""}${dis}></label>`
        + `<label class="wb-date-select"><span>月份</span><select data-wb-date="${e(item.name)}"`
        + ` data-wb-date-role="month" aria-label="农历月份"${dis}><option value="">选择月</option>${monthOptions}</select></label>`
        + `<label class="wb-date-select"><span>日期</span><select data-wb-date="${e(item.name)}"`
        + ` data-wb-date-role="day" aria-label="农历日期"${dis}><option value="">选择日</option>${dayOptions}</select></label>`
        + `<label class="wb-date-flag"><input type="checkbox" data-wb-date="${e(item.name)}"`
        + ` data-wb-date-role="leap"${parts?.leap ? " checked" : ""}${dis}><span>闰月</span></label></div>`
        + `<label class="wb-date-flag"><input type="checkbox" data-wb-date="${e(item.name)}"`
        + ` data-wb-date-role="lunar"${lunar ? " checked" : ""}${dis}><span>农历</span></label>`
        + `<label class="wb-date-flag"><input type="checkbox" data-wb-date="${e(item.name)}"`
        + ` data-wb-date-role="noyear"${noYear ? " checked" : ""}${dis}><span>不确定年份</span></label>`
        + `<button type="button" class="wb-date-clear" data-wb-date-clear="${e(item.name)}" aria-label="清除${e(item.label || "生日")}日期"`
        + ` title="清除日期"${dis}>${icon("x")}</button>`
        + `<span class="wb-date-error" data-wb-date-error role="status" aria-live="polite">${e(dateError)}</span></div>`;
    }
    /* 词条快选：固定候选 + 自定义输入。可见的文本框就是 data-wb-field，
       候选只是往里填写；单击选中、再击清空（multi 模式为顿号清单的加入与移除）。 */
    if (item.kind === "text" && item.input === "chips") {
      const options = item.chipOptions?.options || [];
      const multi = item.chipOptions?.mode === "multi";
      const labels = item.chipOptions?.labels || {};
      const current = String(value ?? "").trim();
      const parts = parseTagList(current);
      const chips = options.map(option => {
        const on = multi ? parts.includes(option) : current === option;
        return `<button type="button" class="wb-chip-opt${on ? " is-on" : ""}"`
          + ` data-wb-chip="${e(item.name)}" data-wb-chip-value="${e(option)}"${dis}>${e(labels[option] || option)}</button>`;
      }).join("");
      const field = item.chipOptions?.hideInput
        ? `<input type="hidden" data-wb-field="${e(item.name)}" value="${e(value)}">`
        : `<input type="text" data-wb-field="${e(item.name)}" value="${e(value)}"`
          + ` aria-label="${e(item.label || item.name)}" placeholder="${e(item.chipOptions?.placeholder || "自定义…")}"${dis}>`;
      return `<div class="wb-chipset" data-wb-chipset="${e(item.name)}">`
        + (chips ? `<div class="wb-chip-opts">${chips}</div>` : "") + field + `</div>`;
    }
    /* 词条小片：从顿号清单里逐项增删（爱好、标志性表达这类自由清单）。 */
    if (item.kind === "text" && item.input === "tags") {
      const tags = parseTagList(value);
      const max = item.chipOptions?.maxTags || 24;
      const slips = tags.map((tag, index) =>
        `<span class="wb-tag"><span>${e(tag)}</span>`
        + `<button type="button" data-wb-tag-remove="${e(item.name)}" data-wb-tag-index="${index}"`
        + ` aria-label="删除 ${e(tag)}" title="删除"${dis}>${icon("x")}</button></span>`).join("");
      const count = Array.from(String(value ?? "")).length;
      return `<div class="wb-tagset" data-wb-tagset="${e(item.name)}">`
        + `<input type="hidden" data-wb-field="${e(item.name)}" value="${e(value)}">`
        + `<div class="wb-tag-slips" role="list" aria-label="${e(item.label || item.name)}">`
        + (slips || `<span class="wb-empty-list">尚未添加</span>`) + `</div>`
        + `<div class="wb-tag-form"><input type="text" data-wb-tag-input="${e(item.name)}"`
        + ` maxlength="${e(Math.min(item.maximumChars || 40, 40))}" aria-label="添加${e(item.label || "词条")}"`
        + ` placeholder="输入后按 Enter"${dis || tags.length >= max ? " disabled" : ""}>`
        + `<button type="button" class="wb-keyword-add" data-wb-tag-add="${e(item.name)}"`
        + (dis || tags.length >= max ? " disabled" : "") + ">" + icon("plus") + "<span>添加</span></button></div>"
        + (item.maximumChars != null
          ? `<span class="wb-text-length${count > item.maximumChars ? " is-over-limit" : ""}" data-wb-counter="${e(item.name)}">${count} / ${e(item.maximumChars)} 字</span>` : "")
        + `</div>`;
    }
    /* 台词气泡：口吻示例一句一行；每一句都是发给模型的样本。 */
    if (item.kind === "text" && item.input === "quotes") {
      const policy = item.listPolicy || {};
      const maxItems = policy.maxItems ?? null;
      const lineMaxChars = policy.lineMaxChars ?? null;
      const lineMaxAttr = lineMaxChars != null ? ` maxlength="${e(lineMaxChars)}"` : "";
      const lines = parseQuoteLines(value).map(line => line.trim()).filter(Boolean);
      const count = Array.from(String(value ?? "")).length;
      const atMax = maxItems != null && lines.length >= maxItems;
      const bubbles = lines.map((line, index) =>
        `<div class="wb-quote" data-wb-quote><span class="wb-quote-no" aria-hidden="true">${index + 1}</span>`
        + `<textarea data-wb-quote-line="${e(item.name)}" rows="1"${lineMaxAttr} aria-label="${e(item.label || item.name)} 第 ${index + 1} 句"${dis}>${e(line)}</textarea>`
        + `<button type="button" class="wb-quote-remove" data-wb-quote-remove="${e(item.name)}"`
        + ` data-wb-quote-index="${index}" aria-label="删除第 ${index + 1} 句" title="删除这句"${dis}>${icon("x")}</button></div>`).join("");
      return `<div class="wb-quotes" data-wb-quotes="${e(item.name)}">`
        + `<input type="hidden" data-wb-field="${e(item.name)}" value="${e(value)}">`
        + `<div class="wb-quote-list">${bubbles || `<span class="wb-empty-list">还没有句子；新增一句试试。</span>`}</div>`
        + `<div class="wb-quote-tools"><button type="button" class="wb-keyword-add" data-wb-quote-add="${e(item.name)}"${dis || atMax ? " disabled" : ""}>`
        + icon("plus") + "<span>新增一句</span></button>"
        + (maxItems != null || item.maximumChars != null
          ? `<span class="wb-quote-meta">`
            + (maxItems != null
              ? `<span class="wb-text-length${lines.length > maxItems ? " is-over-limit" : ""}" data-wb-quote-count="${e(item.name)}">${lines.length} / ${e(maxItems)} 句</span>` : "")
            + (item.maximumChars != null
              ? `<span class="wb-text-length${count > item.maximumChars ? " is-over-limit" : ""}" data-wb-counter="${e(item.name)}">${count} / ${e(item.maximumChars)} 字</span>` : "")
            + `</span>` : "")
        + `</div></div>`;
    }
    if (item.kind === "text" && item.input === "repeat-image-gallery") {
      const policy = item.listPolicy || {};
      const maxItems = policy.maxItems ?? 10;
      const labelMax = policy.labelMaxChars ?? 60;
      const entries = parseRepeatImageGallery(value);
      const previews = state.repeatGalleryPreviews || {};
      const atMax = entries.length >= maxItems;
      const busy = Boolean(state.repeatGalleryBusy);
      const pickerOpen = Boolean(state.repeatStickerPickerOpen?.[item.name]);
      const stickerState = state.repeatStickerState?.[item.name] || {loading: false, loaded: false, items: [], error: ""};
      const statusMsg = state.repeatGalleryMessage?.[item.name] || "";
      const statusErr = Boolean(state.repeatGalleryError?.[item.name]);
      const sourceLabels = {upload: "上传", sticker: "表情库", manual: "本机"};
      const cards = entries.map((entry, index) => {
        const preview = previews[entry.id] || previews[entry.path] || "";
        const srcTag = sourceLabels[entry.source] || "图片";
        const thumb = preview
          ? `<img src="${e(preview)}" alt="${e(entry.label || `打断图 ${index + 1}`)}" loading="lazy">`
          : `<span class="wb-gallery-placeholder" aria-hidden="true">${icon("image")}<span>已配置</span></span>`;
        return `<div class="wb-gallery-card" data-wb-gallery-item="${e(entry.id)}">`
          + `<div class="wb-gallery-thumb">${thumb}`
          + `<span class="wb-gallery-source-pill">${e(srcTag)}</span>`
          + `<button type="button" class="wb-gallery-remove" data-wb-gallery-remove="${e(item.name)}"`
          + ` data-wb-gallery-index="${index}" aria-label="移除第 ${index + 1} 张打断图" title="移除"${dis || busy ? " disabled" : ""}>${icon("x")}</button></div>`
          + `<input type="text" class="wb-gallery-label" maxlength="${e(labelMax)}" value="${e(entry.label || "")}"`
          + ` placeholder="备注标签" aria-label="第 ${index + 1} 张打断图适用备注"`
          + ` data-wb-gallery-label="${e(item.name)}" data-wb-gallery-index="${index}"${dis ? " disabled" : ""}>`
          + `</div>`;
      }).join("");
      const existingIds = new Set(entries.map(entry => entry.id));
      const existingPaths = new Set(entries.map(entry => entry.path));
      let pickerBody = "";
      if (pickerOpen) {
        if (stickerState.loading) {
          pickerBody = `<p class="wb-sticker-empty">正在读取当前角色表情包库…</p>`;
        } else if (stickerState.error) {
          pickerBody = `<p class="wb-sticker-empty is-error">${e(stickerState.error)}</p>`;
        } else if (!stickerState.items.length) {
          pickerBody = `<p class="wb-sticker-empty">当前角色表情包库暂无可用表情，可先直接点击「上传图片」。</p>`;
        } else {
          pickerBody = `<div class="wb-sticker-grid">${stickerState.items.map((st, idx) => {
            const added = existingIds.has(st.id) || existingPaths.has(st.path);
            const stThumb = st.preview_url
              ? `<img src="${e(st.preview_url)}" alt="${e(st.label || `表情 ${idx + 1}`)}" loading="lazy">`
              : `<span class="wb-gallery-placeholder" aria-hidden="true">${icon("smile")}</span>`;
            return `<button type="button" class="wb-sticker-tile${added ? " is-selected" : ""}"`
              + ` data-wb-gallery-sticker-pick="${e(item.name)}" data-wb-sticker-index="${idx}"`
              + ` aria-pressed="${added ? "true" : "false"}"${dis || added || atMax ? " disabled" : ""}>`
              + `<span class="wb-sticker-thumb">${stThumb}${added ? `<span class="wb-sticker-check">${icon("check")}已选</span>` : ""}</span>`
              + `<span class="wb-sticker-caption">${e(st.label || "未命名表情")}</span></button>`;
          }).join("")}</div>`;
        }
      }
      return `<div class="wb-gallery" data-wb-gallery="${e(item.name)}">`
        + `<input type="hidden" data-wb-field="${e(item.name)}" value="${e(value)}">`
        + `<input type="file" accept="image/png,image/jpeg,image/webp,image/gif" hidden data-wb-gallery-file="${e(item.name)}"${dis || busy || atMax ? " disabled" : ""}>`
        + `<div class="wb-gallery-bar">`
        + `<div class="wb-gallery-actions">`
        + `<button type="button" class="wb-gallery-btn is-primary" data-wb-gallery-upload="${e(item.name)}"${dis || busy || atMax ? " disabled" : ""}>`
        + `${icon("upload")}<span>${busy ? "上传中…" : "上传图片"}</span></button>`
        + `<button type="button" class="wb-gallery-btn${pickerOpen ? " is-active" : ""}" data-wb-gallery-sticker-toggle="${e(item.name)}"`
        + ` aria-expanded="${pickerOpen ? "true" : "false"}"${dis ? " disabled" : ""}>`
        + `${icon("smile-plus")}<span>从表情包库挑选</span></button>`
        + `</div>`
        + `<span class="wb-text-length${entries.length > maxItems ? " is-over-limit" : ""}" data-wb-gallery-count="${e(item.name)}">${entries.length} / ${e(maxItems)} 张</span>`
        + `</div>`
        + (statusMsg ? `<p class="wb-gallery-status${statusErr ? " is-error" : ""}" role="status">${e(statusMsg)}</p>` : "")
        + (entries.length
          ? `<div class="wb-gallery-grid" role="list" aria-label="已配置的打断复读图片">${cards}</div>`
          : `<div class="wb-gallery-empty">${icon("images")}<span>暂未添加打断图；点击「上传图片」或「从表情包库挑选」（最多 ${e(maxItems)} 张）。</span></div>`)
        + `<div class="wb-sticker-picker" data-wb-sticker-picker="${e(item.name)}"${pickerOpen ? "" : " hidden"}>`
        + `<div class="wb-sticker-picker-head"><strong>角色表情包库（点击一键加入，不重复上传）</strong>`
        + `<button type="button" class="wb-sticker-close" data-wb-gallery-sticker-toggle="${e(item.name)}" aria-label="收起表情包库">${icon("x")}<span>收起</span></button></div>`
        + pickerBody
        + `</div>`
        + `</div>`;
    }
    if (item.kind === "text" && item.input === "legacy-path-fold") {
      const hasLegacy = typeof value === "string" && value.trim().length > 0;
      const isOpen = hasLegacy || Boolean(state.collapsibleOpen?.[`legacy_${item.name}`]);
      return `<details class="wb-legacy-path-fold" data-wb-legacy-fold="${e(item.name)}"${isOpen ? " open" : ""}>`
        + `<summary>${icon("folder-open")}<span>手动填写本机路径（兼容旧配置）</span>${hasLegacy ? `<span class="wb-legacy-badge">已填写</span>` : ""}</summary>`
        + `<div class="wb-legacy-path-body">`
        + `<input type="text" data-wb-field="${e(item.name)}" value="${e(value)}" placeholder="留空即可；或填写 AstrBot 本机图片完整路径"${dis}>`
        + `</div></details>`;
    }
    if (item.kind === "text") {
      /* 记忆分区的整理时刻与时区是两个「文本」字段，但 textarea 既难读也难填：
         它们其实是 time 输入与 IANA 时区名。`inputs` 声明控件类型，
         `suggestions` 给 datalist 候选项（时区名写错要到后端校验才报错）。 */
      if (item.input === "time") {
        return `<input type="time" data-wb-field="${e(item.name)}" value="${e(value)}"${dis}>`;
      }
      if (item.input === "line") {
        if (container?.presentation === "journal" && !item.suggestions && item.name !== "avatar_data_url" && item.name !== "name") {
          return `<textarea class="wb-line-grow" data-wb-field="${e(item.name)}" data-wb-autogrow="line" rows="1"${dis}>${e(value)}</textarea>`;
        }
        const list = item.suggestions ? ` list="wb-list-${e(item.name)}"` : "";
        const options = item.suggestions
          ? `<datalist id="wb-list-${e(item.name)}">${item.suggestions.map(option =>
              `<option value="${e(option)}"></option>`).join("")}</datalist>` : "";
        return `<input type="text" data-wb-field="${e(item.name)}" value="${e(value)}"${list}${dis}>${options}`;
      }
      const rows = item.rows || 3;
      const autogrow = container?.presentation === "journal" ? ` data-wb-autogrow="area"` : "";
      const placeholder = item.placeholder ? ` placeholder="${e(item.placeholder)}"` : "";
      const textarea = `<textarea data-wb-field="${e(item.name)}"${autogrow}${placeholder} rows="${rows}"${dis}>${e(value)}</textarea>`;
      const counterLimit = item.maximumChars ?? item.softMaxChars;
      if (counterLimit == null) return textarea;
      const count = Array.from(String(value ?? "")).length;
      return `<div class="wb-textarea-wrap">${textarea}<span class="wb-text-length${count > counterLimit ? " is-over-limit" : ""}" data-wb-counter="${e(item.name)}">${count} / ${e(counterLimit)} 字</span></div>`;
    }
    const formatBoundDisplay = bound => {
      if (typeof bound !== "number" || !Number.isFinite(bound)) return String(bound ?? "");
      const abs = Math.abs(bound);
      if (abs < 1e6) return String(bound);
      const sign = bound < 0 ? "-" : "";
      for (const [unit, suffix] of [[1e12, "万亿"], [1e8, "亿"], [1e4, "万"]]) {
        if (abs >= unit) {
          const scaled = abs / unit;
          const text = Number.isInteger(scaled) ? String(scaled) : scaled.toFixed(2).replace(/\.?0+$/, "");
          return `${sign}${text} ${suffix}`;
        }
      }
      return String(bound);
    };
    const shown = e(toDisplay(item, value));
    /* 0–1 的概率在界面上按百分数编辑：步长与上下界也必须换算，
       否则输入框写着 100%，下面却提示 0–1、每次只能加减 0.01。 */
    const percent = item.kind === "float" && item.maximum === 1 && item.minimum === 0;
    const step = item.step != null ? String(item.step)
      : percent ? "1" : item.kind === "int" ? "1" : String(1 / Math.pow(10, item.decimals));
    const minRaw = toDisplay(item, item.minimum);
    const maxRaw = toDisplay(item, item.maximum);
    const minShown = percent ? minRaw : formatBoundDisplay(item.minimum);
    const maxShown = percent ? maxRaw : formatBoundDisplay(item.maximum);
    const exactRange = `${Number.isFinite(item.minimum) && !percent ? item.minimum.toLocaleString("en-US") : minRaw} – ${Number.isFinite(item.maximum) && !percent ? item.maximum.toLocaleString("en-US") : maxRaw}${percent ? "%" : ""}`;
    const rangeTitle = String(minShown) !== String(minRaw) || String(maxShown) !== String(maxRaw)
      ? ` title="允许范围：${e(exactRange)}"` : "";
    const bounds = item.hasBounds
      ? `<span class="wb-range"${rangeTitle}>${e(minShown)} – ${e(maxShown)}${percent ? "%" : ""}</span>` : "";
    const unit = percent ? "%" : (item.unit || "");
    if (item.kind === "int" && item.minimum === -1 && !item.choices && item.quotaChips !== false) {
      const numericVal = Number(value);
      const isUnlimited = numericVal === -1;
      const allowZero = item.quotaAllowZero !== false;
      const isDisabledVal = allowZero && numericVal === 0;
      const isCustom = !isUnlimited && !isDisabledVal;
      return `<div class="wb-quota-control" data-wb-quota-control="${e(item.name)}">`
        + `<div class="wb-quota-chips" role="group" aria-label="${e(item.label || item.name)}快捷预设">`
        + `<button type="button" class="wb-quota-chip${isUnlimited ? " is-active" : ""}" data-wb-quota-preset="-1" data-wb-quota-field="${e(item.name)}" aria-pressed="${isUnlimited}"${dis}>∞ 不限</button>`
        + (allowZero ? `<button type="button" class="wb-quota-chip${isDisabledVal ? " is-active" : ""}" data-wb-quota-preset="0" data-wb-quota-field="${e(item.name)}" aria-pressed="${isDisabledVal}"${dis}>禁止</button>` : "")
        + `<button type="button" class="wb-quota-chip${isCustom ? " is-active" : ""}" data-wb-quota-preset="custom" data-wb-quota-field="${e(item.name)}" aria-pressed="${isCustom}"${dis}>自定义</button>`
        + `</div>`
        + `<span class="wb-number wb-quota-input${isCustom ? " is-custom" : " is-preset"}">`
        + `<input type="number" data-wb-field="${e(item.name)}" min="${e(minRaw)}" max="${e(maxRaw)}" step="${e(step)}" value="${shown}"${isCustom ? "" : ' tabindex="-1" aria-hidden="true"'} aria-label="${e(item.label || item.name)}自定义数值"${dis}>`
        + (unit && isCustom ? `<span class="wb-unit">${e(unit)}</span>` : "")
        + `${isCustom ? bounds : ""}</span></div>`;
    }
    return `<span class="wb-number"><input type="number" data-wb-field="${e(item.name)}"`
      + ` min="${e(minRaw)}" max="${e(maxRaw)}"`
      + ` step="${e(step)}" value="${shown}"${dis}>${unit ? `<span class="wb-unit">${e(unit)}</span>` : ""}${bounds}</span>`;
  }

  function isWideFieldItem(item) {
    if (!item || item.kind === "bool" || item.segmented) return false;
    if (item.choices && item.input !== "chips") return false;
    if (item.catalog && !["source-checklist", "identity-checklist", "tts-fallback-list"].includes(item.input)) return false;
    if (item.kind !== "text") return false;
    if (item.input === "time" || item.input === "line") return false;
    if (item.input === "chips" && item.chipOptions?.mode !== "multi") return false;
    return true;
  }

  function computeGroupSpans(visibleNames, fields) {
    const spans = new Map();
    if (!visibleNames.length) return {spans, gridMode: ""};
    if (visibleNames.length === 1) {
      spans.set(visibleNames[0], " is-span-full");
      return {spans, gridMode: "single"};
    }
    if (visibleNames.length === 3 && visibleNames.every(name => fields[name]?.kind === "bool")) {
      return {spans, gridMode: "trio"};
    }
    let index = 0;
    while (index < visibleNames.length) {
      if (isWideFieldItem(fields[visibleNames[index]])) {
        spans.set(visibleNames[index], " is-span-full");
        index += 1;
        continue;
      }
      const start = index;
      while (index < visibleNames.length && !isWideFieldItem(fields[visibleNames[index]])) index += 1;
      const run = visibleNames.slice(start, index);
      if (run.length === 1) {
        const first = run[0];
        const isMaster = start === 0 && fields[first]?.kind === "bool" && visibleNames.length > 1;
        spans.set(first, isMaster ? " is-span-full is-master-field" : " is-span-full");
      } else if (run.length % 2 === 1) {
        const first = run[0];
        const isMaster = start === 0 && fields[first]?.kind === "bool"
          && (run.length >= 5 || run.slice(1).some(name => fields[name]?.kind !== "bool"));
        if (isMaster) spans.set(first, " is-span-full is-master-field");
        else spans.set(run[run.length - 1], " is-span-full");
      }
    }
    return {spans, gridMode: ""};
  }

  function provenanceBadgeMarkup(state, name, item, provenance, container) {
    if (container.presentation === "journal") return "";
    const entry = provenance?.[name];
    const writeLayer = item.writeLayer || container.writeLayer;
    if (writeLayer === "window" && container.layers.length > 1 && entry) {
      if (entry.explicit === true && entry.layer === "window") {
        return `<span class="wb-prov-badge is-override" data-wb-provenance="override">本会话覆盖</span>`;
      }
      if (entry.explicit === false && entry.layer === "role") {
        return `<span class="wb-prov-badge is-inherit" data-wb-provenance="role">跟随角色</span>`;
      }
    }
    if (writeLayer === "role" && Array.isArray(state.status?.shadowed_window_fields)
        && state.status.shadowed_window_fields.includes(name)) {
      return `<span class="wb-prov-badge is-shadowed" data-wb-provenance="shadowed"`
        + ` title="已有具体会话单独覆盖了此项，角色默认值在该会话不生效">已被会话覆盖</span>`;
    }
    return "";
  }

  function layerBannerMarkup(state, container) {
    if (!state.status || container.presentation === "journal") return "";
    if (container.writeLayer === "role") {
      const shadowed = Array.isArray(state.status.shadowed_window_fields)
        ? state.status.shadowed_window_fields : [];
      if (!shadowed.length) return "";
      const windows = Array.isArray(state.status.shadowed_windows) ? state.status.shadowed_windows : [];
      const preview = shadowed.slice(0, 3)
        .map(name => container.fields[name]?.label || name).join("、");
      const more = shadowed.length > 3 ? ` 等 ${shadowed.length} 项` : "";
      const winLabel = windows.length ? `有 ${windows.length} 个具体会话` : "有具体会话";
      const canResetCurrent = Boolean(container.resetWindowPath)
        && windows.some(item => item && item.is_current_window);
      return `<div class="wb-layer-banner is-shadowed" role="status" data-wb-layer-banner="shadowed">`
        + `${icon("layers")}<span>${e(winLabel)}覆盖了 ${e(preview)}${e(more)}；这些会话运行时会优先使用会话覆盖值。</span>`
        + (canResetCurrent
          ? `<button type="button" class="button small" data-wb-action="reset-window-all"${state.locked() ? " disabled" : ""}>清除当前会话覆盖</button>`
          : "")
        + `</div>`;
    }
    if (container.writeLayer === "window" && container.resetWindowPath) {
      const overrides = Array.isArray(state.status.window_override_fields)
        ? state.status.window_override_fields
        : Object.entries(state.status.provenance || {})
            .filter(([, prov]) => prov?.explicit === true && prov.layer === "window")
            .map(([name]) => name);
      if (!overrides.length) return "";
      return `<div class="wb-layer-banner is-window" role="status" data-wb-layer-banner="window">`
        + `${icon("layers")}<span>当前会话已单独覆盖 ${overrides.length} 项设置，其余项跟随角色通用默认。</span>`
        + `<button type="button" class="button small" data-wb-action="reset-window-all"${state.locked() ? " disabled" : ""}>全部恢复跟随角色</button>`
        + `</div>`;
    }
    return "";
  }

  function glossaryMarkup(state, name) {
    const entry = window.CompanionGlossary?.glossaryOf?.(name);
    if (!entry) return "";
    const open = Boolean(state.openGlossaries?.has?.(name));
    const popId = `${state.instanceId}-gloss-${name}`;
    return `<button type="button" class="wb-glossary-btn${open ? " is-open" : ""}" data-wb-glossary-btn="${e(name)}" aria-expanded="${open}" aria-controls="${e(popId)}" title="查看通俗说明">?</button>`
      + (open
        ? `<div class="wb-glossary-card" id="${e(popId)}" role="region" aria-label="参数通俗说明">`
          + `<div><strong>这是什么：</strong><span>${e(entry.what)}</span></div>`
          + `<div><strong>推荐默认值：</strong><span>${e(entry.rec)}</span></div>`
          + `<div><strong>什么时候需要改：</strong><span>${e(entry.when)}</span></div>`
          + `</div>`
        : "");
  }

  function resolvePausedMeta(item, draft) {
    const rule = item?.pausedWhen;
    if (!rule || typeof rule !== "object") return null;
    const matches = Object.entries(rule)
      .filter(([key]) => key !== "note" && key !== "badge")
      .every(([field, expected]) => draft?.[field] === expected);
    if (!matches) return null;
    return {
      badge: rule.badge || "同频暂停生效",
      note: rule.note || "",
    };
  }

  function fieldMarkup(state, container, name, spanClass = "", tierBadge = "") {
    const item = container.fields[name];
    if (!item) return "";
    const value = state.draft[name];
    const provenance = state.status?.provenance?.[name] || {};
    const inherited = provenance.explicit === false && provenance.layer !== null;
    const writeLayer = item.writeLayer || container.writeLayer;
    const windowOverridden = provenance.explicit === true && provenance.layer === "window"
      && writeLayer === "window" && container.layers.length > 1;
    const layerOverridden = provenance.explicit === true && provenance.layer === writeLayer
      && container.layers.length > 1;
    const layerEditable = !item.editable.length || item.editable.includes(writeLayer);
    const pausedMeta = resolvePausedMeta(item, state.draft);
    const locked = state.locked() || !layerEditable || Boolean(pausedMeta);
    const label = e(item.label || name);
    const provBadge = provenanceBadgeMarkup(state, name, item, state.status?.provenance, container);
    const pausedBadge = pausedMeta
      ? `<span class="wb-prov-badge is-paused" data-wb-policy-paused-badge>${e(pausedMeta.badge)}</span>` : "";
    const glossary = glossaryMarkup(state, name);
    const reset = windowOverridden && !locked && container.resetWindowPath
      ? `<button type="button" class="wb-reset wb-reset-window" data-wb-reset-window="${e(name)}"`
        + ` title="清除本会话覆盖，立即恢复跟随角色默认">${icon("undo-2")}恢复跟随角色</button>`
      : windowOverridden && !locked && container.resettable
        ? `<button type="button" class="wb-reset" data-wb-reset="${e(name)}">${icon("undo-2")}恢复跟随角色</button>`
        : layerOverridden && !locked && container.resettable
          ? `<button type="button" class="wb-reset" data-wb-reset="${e(name)}">${icon("undo-2")}恢复继承</button>` : "";
    const dirty = state.base && value !== state.base[name] ? " is-dirty" : "";
    const inheritClass = inherited && !dirty ? " is-inherited" : "";
    const overrideClass = windowOverridden ? " is-window-override" : "";
    const pausedClass = pausedMeta ? " is-policy-paused" : "";
    const pausedAttr = pausedMeta ? ' data-wb-policy-paused="true"' : "";
    const visible = matchesVisibleWhenRule(item.visibleWhen, state.draft);
    /* 说明与错误各自有个 id：控件的 aria-describedby 在 paint() 之后统一挂
       （见 wireFieldDescriptions）。只写 aria-invalid 不告诉读屏「为什么无效」。 */
    const helpId = `${state.instanceId}-help-${name}`;
    const errorId = `${state.instanceId}-error-${name}`;
    const fieldNoteMarkup = (item, value, state) => {
      if (typeof item.note !== "function") return "";
      const html = item.note(value, state) || "";
      return `<div class="wb-field-note" data-wb-field-note="${e(item.name)}">${html}</div>`;
    };
    const pausedNoteMarkup = pausedMeta?.note
      ? `<p class="wb-paused-note" data-wb-paused-note="${e(name)}">${e(pausedMeta.note)}</p>` : "";
    const fieldErr = typeof state.fieldErrors?.[name] === "string" ? state.fieldErrors[name] : "";
    const invalidClass = fieldErr ? " is-invalid" : "";
    if (container.presentation === "policy") {
      const overridden = provenance.explicit === true && provenance.layer === writeLayer
        && container.layers.length > 1;
      const pendingReset = Array.isArray(state.resetFields) && state.resetFields.includes(name);
      const policyReset = !locked && container.resettable && (overridden || pendingReset)
        ? `<button type="button" class="wb-reset wb-policy-reset${pendingReset ? " is-pending" : ""}" data-wb-reset="${e(name)}">${icon("undo-2")}<span>${pendingReset ? "已标记恢复继承" : "恢复继承"}</span></button>` : "";
      return `<div class="wb-field${dirty}${inheritClass}${overridden ? " is-overridden" : ""}${pendingReset ? " is-reset-pending" : ""}${layerEditable ? "" : " is-layer-locked"}${pausedClass}${invalidClass}" data-wb-row="${e(name)}"${pausedAttr}${visible ? "" : " hidden"}>`
        + `<div class="wb-field-main"><div class="wb-field-head"><span class="wb-label">${label}${tierBadge}${provBadge}${pausedBadge}${fieldScopeMarkup(state, name, item, state.status?.provenance, container)}${glossary}</span>${policyReset}</div>`
        + (item.help ? `<p class="wb-help" id="${e(helpId)}" title="${e(item.help)}">${e(item.help)}</p>` : "")
        + `<div class="wb-control">${controlMarkup(item, value, locked, state, container)}</div>`
        + pausedNoteMarkup
        + fieldNoteMarkup(item, value, state)
        + `<p class="wb-field-error" id="${e(errorId)}" data-wb-field-error>${e(fieldErr)}</p></div></div>`;
    }
    return `<div class="wb-field${dirty}${inheritClass}${overrideClass}${layerEditable ? "" : " is-layer-locked"}${pausedClass}${spanClass}${invalidClass}" data-wb-row="${e(name)}"${pausedAttr}${visible ? "" : " hidden"}>`
      + (container.presentation === "journal" ? "" : railMarkup(state, name, item, state.status?.provenance, container))
      + `<div class="wb-field-main"><span class="wb-label">${label}${tierBadge}${provBadge}${pausedBadge}${fieldScopeMarkup(state, name, item, state.status?.provenance, container)}${glossary}</span>`
      + (item.help && container.presentation !== "journal" ? `<p class="wb-help" id="${e(helpId)}" title="${e(item.help)}">${e(item.help)}</p>` : "")
      + `<div class="wb-control">${controlMarkup(item, value, locked, state, container)}</div>`
      + pausedNoteMarkup
      + fieldNoteMarkup(item, value, state)
      + `<p class="wb-field-error" id="${e(errorId)}" data-wb-field-error>${e(fieldErr)}</p></div>`
      + `<div class="wb-field-side">${reset}</div></div>`;
  }

  function cardMarkup(state, container, titleAbove = "") {
    const s = state;
    /* 分区可以把自己的字段分成若干逻辑段落（如「分段」「拟人」「语音」）。
       分组只是阅读顺序，不改变作用范围：整张卡仍然共用一个编辑令牌与一次保存。 */
    const rawGroups = state.visibleGroupIds
      ? container.groups.filter(group => state.visibleGroupIds.has(group.id))
      : container.groups;
    const journal = container.presentation === "journal";
    const policy = container.presentation === "policy";
    const tiersApi = !journal ? window.CompanionConfigTiers : null;
    const activeTier = tiersApi?.getTier?.() || "expert";
    const tierFiltering = Boolean(tiersApi && activeTier !== "expert" && s.status);
    const groupExpanded = tierFiltering && Boolean(tiersApi.isGroupExpanded?.(container.group));
    const dirtyFieldSet = tierFiltering
      ? new Set(Object.keys(container.fields).filter(name =>
          (s.base && s.draft?.[name] !== s.base[name])
          || Object.hasOwn(s.conflicts || {}, name)
          || (Array.isArray(s.resetFields) && s.resetFields.includes(name))))
      : null;
    const groupTierResults = new Map();
    let hiddenByTierTotal = 0;
    const groups = tierFiltering
      ? rawGroups.filter(group => {
          const existing = group.fields.filter(name => container.fields[name]);
          const filtered = tiersApi.filterFields({
            tier: activeTier,
            group: container.group,
            section: group.id || "",
            fields: existing,
            dirtySet: dirtyFieldSet,
            expandedGroup: groupExpanded,
          });
          groupTierResults.set(group, filtered);
          hiddenByTierTotal += filtered.hiddenCount;
          return filtered.visibleFields.length > 0;
        })
      : rawGroups;
    const grouped = groups.length > 1;
    const groupMarkup = (group, index) => {
      const tierResult = groupTierResults.get(group) || null;
      const names = tierResult ? tierResult.visibleFields : group.fields.filter(name => container.fields[name]);
      if (!names.length) return "";
      const visibleNames = names.filter(name => {
        const item = container.fields[name];
        return matchesVisibleWhenRule(item?.visibleWhen, s.draft);
      });
      const {spans, gridMode} = !journal && !policy
        ? computeGroupSpans(visibleNames, container.fields)
        : {spans: new Map(), gridMode: ""};
      let rows = names.map(name => {
        const detail = tierResult?.details?.get?.(name);
        const badge = detail && (detail.pinnedByDirty || detail.penetratedBySearch)
          ? tiersApi.renderTierBadge(detail.fieldTier, {
              dirtyPinned: detail.pinnedByDirty,
              penetrated: detail.penetratedBySearch,
              compact: true,
            })
          : "";
        return fieldMarkup(s, container, name, spans.get(name) || "", badge);
      }).join("");
      if (journal && container.group === "role_profile" && group.id === "identity") {
        /* 原来这里左侧还有一块 3:4 的虚线「像位」，只画姓名首字：
           它不读头像、不可点击、对屏幕阅读器隐藏，纯粹占掉 96px 宽。
           删掉这一格，六项基础身份按同一套紧凑两列排下去。 */
        const identityFields = ["name", "gender", "birthday", "age", "occupation", "species"];
        rows = `<div class="wb-identity-card"><div class="wb-identity-rows">${identityFields.filter(name => names.includes(name))
            .map(name => fieldMarkup(s, container, name)).join("")}</div></div>`
          + names.filter(name => !identityFields.includes(name)).map(name => fieldMarkup(s, container, name)).join("");
      }
      const showHeader = Boolean(group.title && (grouped || (!journal && !policy && group.title !== container.title)));
      const heading = showHeader
        ? `<h4 class="wb-group-head">${e(group.title)}</h4>` : "";
      /* 段落级的依赖说明必须渲染出来。它说的是「总闸关着时下面几项为什么没反应」——
         不显示的话，用户看到一排不起作用的开关却找不到原因。数据一直传到了这里
         （spec.sections 的 help 经 group.help 进来），只是渲染时被漏掉了。
         用与字段说明同一个 .wb-help 类，保持同一套排版。 */
      const groupHelp = !journal && (grouped || showHeader) && group.help
        ? `<p class="wb-help">${e(group.help)}</p>` : "";
      const headerMarkup = !journal && !policy && (heading || groupHelp)
        ? `<header class="wb-group-header"><div class="wb-group-copy">${heading}${groupHelp}</div>`
          + `<span class="wb-group-count">${visibleNames.length} 项</span></header>`
        : `${heading}${groupHelp}`;
      const gridAttr = gridMode ? ` data-wb-grid="${e(gridMode)}"` : "";
      const singleClass = !journal && !policy && visibleNames.length === 1 ? " is-single-field" : "";
      if (group.collapsible && !journal && !policy) {
        const groupId = String(group.id || index);
        const hasDirty = names.some(name => (s.base && s.draft?.[name] !== s.base[name])
          || (Array.isArray(s.resetFields) && s.resetFields.includes(name)));
        const hasPenetration = names.some(name => {
          const d = tierResult?.details?.get?.(name);
          return Boolean(d && (d.pinnedByDirty || d.penetratedBySearch));
        });
        const enabledOpen = Boolean(group.openWhenField && s.draft?.[group.openWhenField] === true);
        const remembered = state.collapsibleOpen && Object.prototype.hasOwnProperty.call(state.collapsibleOpen, groupId)
          ? Boolean(state.collapsibleOpen[groupId])
          : null;
        const isOpen = remembered !== null ? remembered : Boolean(group.defaultOpen || enabledOpen || hasDirty || hasPenetration);
        const statePill = group.openWhenField
          ? `<span class="wb-group-state ${enabledOpen ? "is-on" : "is-off"}">${enabledOpen ? "已启用" : "未启用"}</span>`
          : "";
        return `<details class="wb-group wb-group-collapsible${singleClass}" data-wb-group="${e(groupId)}"${isOpen ? " open" : ""}>`
          + `<summary class="wb-group-summary" data-wb-collapsible-toggle="${e(groupId)}">`
          + `<div class="wb-group-copy">${heading}${groupHelp}</div>`
          + `<span class="wb-group-summary-meta">${statePill}<span class="wb-group-count">${visibleNames.length} 项</span>`
          + `<span class="wb-group-chevron" aria-hidden="true">›</span></span></summary>`
          + `<div class="wb-fields"${gridAttr} data-wb-field-count="${visibleNames.length}">${rows}</div></details>`;
      }
      return `<section class="wb-group${singleClass}" data-wb-group="${e(group.id || index)}">${headerMarkup}`
        + `<div class="wb-fields"${gridAttr} data-wb-field-count="${visibleNames.length}">${rows}</div></section>`;
    };
    const useSectionNavigation = grouped && groups.length <= container.navigationLimit;
    const activeGroup = groups.find(group => group.id === state.activeGroupId)
      || groups[0];
    const blocks = useSectionNavigation
      ? journal
        ? `<div class="wb-section-panels">${groups.map((group, index) => {
            const id = group.id || String(index);
            return `<div class="wb-section-panel" id="${e(container.sectionTabPrefix)}panel-${e(id)}"
                role="tabpanel" aria-labelledby="${e(container.sectionTabPrefix)}tab-${e(id)}"
                data-wb-section-panel="${e(id)}"${id === activeGroup?.id ? "" : " hidden"}>
              ${groupMarkup(group, index)}</div>`;
          }).join("")}</div>`
        : `<div class="wb-section-layout">
          <aside class="wb-section-sidebar">
            <div class="wb-section-nav-head"><span class="wb-section-nav-title">配置模块</span>
              <p class="wb-section-nav-note">保存会提交全部模块的改动</p></div>
            <nav class="wb-section-nav" role="tablist" aria-orientation="vertical" aria-label="${e(container.title)} 配置模块">
            ${groups.map((group, index) => {
              const id = group.id || String(index);
              const active = id === activeGroup?.id;
              const changed = group.fields.filter(name => s.draft?.[name] !== s.base?.[name]
                || state.resetFields.includes(name)).length;
              const count = group.fields.filter(name => container.fields[name]).length;
              return `<button type="button" class="wb-section-tab${changed ? " has-changes" : ""}"
                  id="${state.instanceId}-tab-${e(id)}" role="tab" aria-controls="${state.instanceId}-panel-${e(id)}"
                  aria-selected="${active}" tabindex="${active ? "0" : "-1"}" data-wb-section="${e(id)}">
                <span class="wb-section-index">${String(index + 1).padStart(2, "0")}</span>
                <span class="wb-section-tab-copy"><strong>${e(group.title || "配置模块")}</strong>
                  <small data-wb-section-count="${e(id)}">${changed ? `${changed} 项已改` : `${count} 项`}</small></span>
                ${icon("chevron-right")}
              </button>`;
            }).join("")}
            </nav>
          </aside>
          <div class="wb-section-panels">
            ${groups.map((group, index) => {
              const id = group.id || String(index);
              const active = id === activeGroup?.id;
              return `<div class="wb-section-panel" id="${state.instanceId}-panel-${e(id)}"
                  role="tabpanel" aria-labelledby="${state.instanceId}-tab-${e(id)}" tabindex="0"
                  data-wb-section-panel="${e(id)}"${active ? "" : " hidden"}>
                ${groupMarkup(group, index)}
              </div>`;
            }).join("")}
          </div>
        </div>`
      : groups.map(groupMarkup).join("");
    const body = s.status ? blocks
      : `<div class="wb-skeleton" role="status" aria-label="正在读取设置">`
        + `<div class="wb-skeleton-row"></div><div class="wb-skeleton-row"></div><div class="wb-skeleton-row"></div></div>`;
    const legend = !journal && !policy && s.status && container.layers.length > 1
      ? `<div class="wb-rail-legend"><span class="wb-rail-legend-label">层级</span>${container.layers.map(layer =>
          `<b>${e(LAYER_SHORT_LABELS[layer] || layer)}</b>`).join("<span>·</span>")}`
        + `</div>` : "";
     const pendingText = s.pending
       ? (s.pendingReason
         ? `保存结果尚未确认（${s.pendingReason}）。可能已经写入；核对会沿用同一个操作标识，不会重复保存。`
         : "保存结果尚未确认。可能已经写入；核对会沿用同一个操作标识，不会重复保存。")
       : "";
    const writeLayers = s.status ? [...new Set(Object.values(container.fields)
      .filter(item => !item.editable.length || item.editable.includes(item.writeLayer || container.writeLayer))
      .map(item => item.writeLayer || container.writeLayer))] : [];
    const scopeLabel = s.status ? (writeLayers.length ? writeLayers : [container.writeLayer])
      .map(layer => saveScopeLabel(layer, container.scopeObject)).join("、")
      + (container.scopeNote ? " · " + container.scopeNote : "") : "";
    const apply = s.status?.apply_mode === "next_task" ? "下一个任务生效" : "立即生效";
    const hasOverridden = policy && s.status && container.layers.length > 1
      && Object.entries(container.fields).some(([name, item]) => {
        const prov = s.status?.provenance?.[name];
        return prov?.explicit === true && prov.layer === (item.writeLayer || container.writeLayer);
      });
    const policyMeta = policy && s.status
      ? `<div class="wb-card-meta">${scopeLabel ? `<span class="wb-policy-scope">${e(scopeLabel)}</span>` : ""}`
        + `<span class="wb-policy-apply">${e(apply)}</span>`
        + (container.resettable && hasOverridden
          ? `<button type="button" class="wb-policy-inherit-all" data-wb-action="inherit"${s.locked() ? " disabled" : ""}>${icon("undo-2")}<span>全部恢复继承</span></button>`
          : "")
        + `</div>`
      : "";
    const titleRow = container.scopeBadge
      ? `<div class="wb-card-title-row">${titleAbove === container.title ? "" : `<h3>${e(container.title)}</h3>`}<span class="wb-scope-pill">${e(container.scopeBadge)}</span></div>`
      : (titleAbove === container.title ? "" : `<h3>${e(container.title)}</h3>`);
    const heading = journal ? "" : `<header class="wb-card-head"><div class="wb-card-copy">`
      + `${titleRow}${container.note ? `<p>${e(container.note)}</p>` : ""}</div>`
      + `${policyMeta}</header>`;
    const actionsDirty = s.dirty() || s.stale || Object.keys(s.conflicts).length > 0 || s.busy;
    const reviewCollapsed = container.group === "image_review" && s.draft?.enable_group_nsfw_private_fallback === false;
    const reviewHint = reviewCollapsed
      ? `<p class="wb-review-collapsed-hint" role="status">已关闭：群聊生成图片将直接发送，不经视觉模型审核。</p>` : "";
    const tierFoldBar = tierFiltering && (hiddenByTierTotal > 0 || groupExpanded)
      ? `<div class="wb-tier-fold-bar" data-wb-tier-fold="${e(container.group)}" role="status">`
        + `<span>${hiddenByTierTotal > 0
          ? `当前为「${e(tiersApi.tierMeta(activeTier).label)}」视图，已收起 ${hiddenByTierTotal} 项高阶设置（有未保存改动时自动保留显示）。`
          : `已临时展开本区全部高阶设置。`}</span>`
        + `<div class="wb-tier-fold-actions">`
        + `<button type="button" class="button small" data-cfg-expand-group="${e(container.group)}">${groupExpanded ? "恢复按层级收起" : "展开本区全部"}</button>`
        + (hiddenByTierTotal > 0 ? `<button type="button" class="button small" data-cfg-tier="expert">切到专家实验室</button>` : "")
        + `</div></div>`
      : "";
    return `<section class="wb-card${container.embedded ? " wb-card--embedded" : ""}${journal ? " wb-journal" : policy ? " wb-policy" : ""}" data-wb-card="${e(container.group)}"${reviewCollapsed ? ' data-review-collapsed="true"' : ""}>`
      + heading + `<div class="wb-card-body">`
       + (s.pending ? `<div class="wb-pending"><p>${e(pendingText)}</p>`
           + `<div class="wb-pending-actions">`
           + `<button type="button" class="button small" data-wb-action="retry"${s.busy ? " disabled" : ""}>核对原保存结果</button>`
           + `<button type="button" class="button small" data-wb-action="abandon"${s.busy ? " disabled" : ""}`
           + ` title="不再核对这次请求，读取服务端当前值；草稿会保留">放弃核对并重新读取</button>`
           + `</div></div>` : "")
      + layerBannerMarkup(s, container)
      + legend + body + reviewHint + tierFoldBar
      + `<div class="wb-actions${actionsDirty ? " is-dirty" : ""}">`
      + `<span class="wb-save-context"><button type="button" class="wb-save${s.busy ? " is-busy" : ""}${s.savedState || ""}"`
      + ` data-wb-action="save"${s.locked() || Object.keys(s.conflicts).length ? " disabled" : ""}>`
      + `<span class="wb-save-label">${e(s.busy ? "保存中…" : s.stale ? "核对最新配置" : "保存")}</span>`
      + `<svg class="wb-ring" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7"></circle></svg>`
      + `<svg class="wb-check" viewBox="0 0 19 19" aria-hidden="true"><path d="M4 10l4 4 7-9"></path></svg>`
      + `</button></span>`
      + `<button type="button" class="button" data-wb-action="reset"${s.locked() || !s.dirty() ? " disabled" : ""}>使用已保存配置</button>`
      + (container.resettable && !policy
        ? `<button type="button" class="button" data-wb-action="inherit"${s.locked() ? " disabled" : ""}>全部恢复继承</button>`
        : "")
      + `<span class="wb-actions-status"><span class="wb-actions-note">${e(Object.keys(s.conflicts).length ? `${Object.keys(s.conflicts).length} 项修改待核对` : s.stale ? "改动已保留，待核对当前配置" : s.dirty() ? "有未保存的改动" : "与已保存一致")}</span>${scopeLabel ? scopeHintMarkup(`保存到：${scopeLabel}\n${apply}`) : ""}</span>`
      + `</div></div></section>`;
  }

   function noticeMarkup(state, restrictionAction = null) {
     /* 未确认保存已经有一个带操作按钮的待核对块；顶部再画同一句失败提示，
        用户会误以为发生了两次保存问题。真正的原因放进待核对块，保留一个入口。 */
     if (!state.notice || state.pending) return "";
    const tone = state.bad ? " is-error" : state.partial ? " is-partial" : state.ok ? " is-ok" : "";
    const extraAction = typeof restrictionAction === "function"
      ? restrictionAction(state.restrictionCode, state)
      : (restrictionAction && (!restrictionAction.code || restrictionAction.code === state.restrictionCode)
        ? restrictionAction : null);
    return `<div class="wb-notice${tone}" role="status" aria-live="polite">`
      + `${icon(state.bad ? "alert-circle" : state.partial ? "alert-triangle" : state.ok ? "check-circle-2" : "info")}`
      + `<span>${e(state.notice)}</span>`
      + (state.restrictionCode?.startsWith("configuration_window_selection_")
        ? `<button type="button" class="button small primary" data-wb-action="pick-window">选择窗口</button>` : "")
      + (extraAction?.label
        ? `<button type="button" class="button small" data-wb-action="restriction-secondary">${e(extraAction.label)}</button>` : "")
      + (state.stale ? `<button type="button" class="button small" data-wb-action="reconcile"${state.busy || state.loading || state.pending ? " disabled" : ""}>核对最新配置</button>` : "")
      + ((!state.status || state.bad) && !state.stale ? `<button type="button" class="button small" data-wb-action="reload"${state.busy || state.loading ? " disabled" : ""}>重新读取</button>` : "")
      + `</div>`;
  }

  /* === 实例 === */
  function create(spec) {
    const {
      group, title, note = "", labels = {}, helps = {}, choices = {}, sections = null,
      catalogs = {}, fieldNotes = {}, rows = {}, placeholders = {}, softMaxChars = {}, inputs = {}, suggestions = {}, segmentedChoices = [],
      visibility = {}, pausedWhen = {}, listFields = {}, chipOptions = {}, steps = {}, navigationLimit = 8,
      presentation = "", embedded = false, sectionTabPrefix = "", initialSection = null,
      quotaNoZero = [], quotaUnits = {},
      mount: mountPoint, endpoint, order = null, pollMs = 0, query = null,
      prefetch = null, unavailable = "", statusRestriction = null, restrictionAction = null,
      audit = null, onStatus = null, scopeKey: scopeKeyOverride = null,
      /* 可选补充说明；保存范围始终由后端 scope 和字段 write_layer 确定。 */
      scopeNote = "", scopeBadge = "", scopeObject = null,
      /* 有分区的读取键不是 `settings`、保存端点不是 `/configure`、
         令牌字段与重置字段也各有叫法。这些在 spec 里声明，不一处分叉一份内核。
         `resetKey` 默认不发送：只有真的支持恢复继承的分区才声明它，
         否则多带一个字段会被严格校验的分区直接拒掉。 */
      valuesKey = "settings", savePath = "/configure", requestSection = null,
      tokenKey = "edit_token", sendTokenKey = null, resetKey = null,
      resetWindowPath = "", saveLayer = null,
      /* 字段名在读取侧与写入侧可以不同：记忆分区读短名 `enabled`、
         写长名 `memory.enabled`（后端 `_normalize_patch` 按 field_id 查表，
         而它自己的测试就断言长名）。声明的函数把草稿名翻成网线上的名字。 */
      outbound = null,
      /* 旧枚举值在进入表单前归一到当前选项，避免已保存的数据被误判为非法。 */
      normalizeDraft = null,
      /* 档案等长表单支持后端容错局部保存：合法字段照常落盘，不合法字段标红保留草稿。 */
      allowPartial = false,
    } = spec;
    const wireName = outbound || (name => name);
    /* 读取快照时先把词条字段收敛成编辑器写出的 JSON 数组串，draft 与 base 都从
       这份值派生。只归一草稿会让默认的换行串永远显示成「有改动」，保存时还会
       把默认值当成新值重发；只归一默认值又会让快捷添加拿到空列表（5 类变 1 类）。 */
    const normalizeWordLists = (values, fields = state.container?.fields || {}) => {
      for (const [name, item] of Object.entries(fields)) {
        if (item?.input === "word-list" && typeof values?.[name] === "string") {
          values[name] = JSON.stringify(parseStringList(values[name]));
        }
      }
      return values;
    };
    const draftFrom = (settings, status) => {
      const draft = {...settings};
      if (normalizeDraft) normalizeDraft(draft, status);
      return draft;
    };
    /* 读取侧与发送侧的令牌字段名可以不同：配置分区是 `edit_token` 收发同名，
       记忆分区读 `edit_token`、发 `expected_edit_token`。只声明一个的话，
       总有一侧拼错——读取静默落空（invalid_response），或保存被后端拒掉。 */
    const writeTokenKey = sendTokenKey || tokenKey;
    const state = {
       status: null, draft: null, base: null, pending: null, pendingReason: "",
      busy: false, loading: false, denied: false, stale: false, conflicts: {},
      notice: "", bad: false, ok: false, partial: false, fieldErrors: {}, savedState: "", ticket: 0,
      drawRails: true, container: null, timer: null, restrictionCode: "",
      instanceId: `wb-${++instanceSequence}`, activeGroupId: initialSection, resetFields: [],
      visibleGroupIds: null, navigationLimit, collapsibleOpen: {},
      ttsManualOpen: new Set(), ttsFeedback: {},
      repeatGalleryPreviews: {}, repeatGalleryBusy: false,
      repeatStickerPickerOpen: {}, repeatStickerState: {},
      repeatGalleryMessage: {}, repeatGalleryError: {},
    };
    const ttsDrag = {field: "", fromIndex: -1, position: "before"};
    /* 被显式「恢复继承」的字段：保存时要作为 reset_to_inherit 发出去，
       而不是留一份与继承值相同的显式副本。 */
    let resets_ = [];
    let autoRecoveryKey = "";
    let autoRecoveryTimer = null;

    const locked = () => state.busy || state.loading || !!state.pending || !state.status || state.denied;
    const dirty = () => !!state.draft && !!state.base
      && (resets_.length > 0 || Object.keys(state.conflicts).length > 0
        || Object.keys(state.draft).some(name => state.draft[name] !== state.base[name]));
    state.locked = locked;
    state.dirty = dirty;
    const emitState = () => {
      if (typeof window === "undefined" || typeof window.dispatchEvent !== "function") return;
      try {
        if (typeof CustomEvent === "function") {
          window.dispatchEvent(new CustomEvent("companion:workbench-state", {detail: {group}}));
        } else if (typeof Event === "function") {
          window.dispatchEvent(new Event("companion:workbench-state"));
        }
      } catch {}
    };

     const storageKey = () => {
     const identity = window.CompanionProduct?.identity?.() || {};
      let scope = "";
      try {
        scope = state.status?.scope === "installation" ? "installation"
          : typeof scopeKeyOverride === "string" && scopeKeyOverride
            ? scopeKeyOverride : typeof window.CompanionProduct?.scopeKey === "function"
              ? String(window.CompanionProduct.scopeKey() || "") : "";
       } catch (_) {}
       return STORE + JSON.stringify([identity.installation_id, identity.operator_id, scope, group]);
     };
    const savePending = () => {
      try {
        if (state.pending) sessionStorage.setItem(storageKey(), JSON.stringify(state.pending));
        else sessionStorage.removeItem(storageKey());
      } catch {}
    };
    const restorePending = () => {
      try {
        const value = JSON.parse(sessionStorage.getItem(storageKey()));
        if (value && typeof value.operation_key === "string" && value.operation_key
            && typeof value.edit_token === "string" && value.edit_token.length === 64
            && value.changes && Object.keys(value.changes).length) {
          const restored = requestSection ? {...value, section: group} : {...value};
          if (typeof restored.pending_reason === "string") {
            restored.pending_reason = restored.pending_reason.slice(0, 512);
          } else {
            delete restored.pending_reason;
          }
          if (typeof restored.pending_reason_code !== "string"
              || !/^[a-z][a-z0-9_]{2,79}$/.test(restored.pending_reason_code)) {
            delete restored.pending_reason_code;
          }
          return restored;
        }
      } catch {}
      return null;
    };

    function recoverConfirmedConflict(pending) {
      const confirmedConflict = pending?.pending_reason_code === "configuration_revision_conflict"
        || pending?.pending_reason === errors.configuration_revision_conflict;
      if (!confirmedConflict) return false;
      const changes = pending.changes || {};
      const resets = Array.isArray(pending.reset_to_inherit) ? pending.reset_to_inherit : [];
      const names = [...Object.keys(changes), ...resets];
      if (!names.every(name => Object.hasOwn(state.draft || {}, name))) return false;
      for (const [name, value] of Object.entries(changes)) state.draft[name] = value;
      for (const name of resets) {
        state.draft[name] = state.base[name];
        if (!resets_.includes(name)) resets_.push(name);
      }
      state.pending = null;
      state.pendingReason = "";
      savePending();
      clearAutoRecovery(pending.operation_key);
      state.stale = false;
      state.ok = false;
      return true;
    }

    function scheduleAutoRecovery(operationKey, ticket = state.ticket) {
      if (!operationKey || state.pending?.operation_key !== operationKey || autoRecoveryKey === operationKey) return;
      if (autoRecoveryTimer !== null) clearTimeout(autoRecoveryTimer);
      autoRecoveryKey = operationKey;
      autoRecoveryTimer = setTimeout(() => {
        autoRecoveryTimer = null;
        if (ticket !== state.ticket || state.pending?.operation_key !== operationKey
            || state.busy || state.loading || state.denied) return;
        void save(true);
      }, 400);
    }

    function clearAutoRecovery(operationKey) {
      if (autoRecoveryKey !== operationKey) return;
      if (autoRecoveryTimer !== null) clearTimeout(autoRecoveryTimer);
      autoRecoveryTimer = null;
      autoRecoveryKey = "";
    }

    /* 容器形状：字段顺序、契约、继承链、本次写入层 */
    function buildContainer(status) {
      const definitions = status.fields || {};
      const names = order && order.length ? order.filter(name => definitions[name])
        : Object.keys(definitions);
      const fields = {};
      for (const name of names) {
        fields[name] = contract(name, definitions[name], choices[name] || null);
        fields[name].label = labels[name] || name;
        fields[name].help = helps[name] || "";
        fields[name].writeLayer = definitions[name].write_layer || "";
        if (definitions[name].default !== undefined) fields[name].default = definitions[name].default;
        if (definitions[name].tier) fields[name].tier = definitions[name].tier;
        /* 目录型控件（选项来自读取结果，如 TTS 扩展）与多行文本框行数。 */
        if (typeof catalogs[name] === "function") fields[name].catalog = catalogs[name];
        if (typeof fieldNotes[name] === "function") fields[name].note = fieldNotes[name];
        if (rows[name]) fields[name].rows = rows[name];
        if (placeholders[name]) fields[name].placeholder = placeholders[name];
        if (softMaxChars[name] != null) fields[name].softMaxChars = softMaxChars[name];
        /* 控件类型：默认按 kind 决定，`inputs` 覆盖成 time / line。
           time 值仍是字符串（'23:50'），所以 kind 保持 text，只换控件。 */
       if (inputs[name]) fields[name].input = inputs[name];
       if (Array.isArray(suggestions[name])) fields[name].suggestions = suggestions[name];
        if (segmentedChoices.includes(name)) fields[name].segmented = true;
        if (visibility[name]) {
          fields[name].visibleWhen = typeof visibility[name] === "function"
            ? visibility[name]
            : {...visibility[name]};
        }
        if (pausedWhen[name]) fields[name].pausedWhen = {...pausedWhen[name]};
        if (listFields[name]) fields[name].listPolicy = {...listFields[name]};
        if (steps[name] != null) fields[name].step = steps[name];
        /* 词条快选的候选与模式（single/multi）：候选只是往 data-wb-field 里填值。 */
        if (chipOptions[name]) fields[name].chipOptions = {...chipOptions[name]};
        if (Array.isArray(quotaNoZero) && quotaNoZero.includes(name)) fields[name].quotaAllowZero = false;
        if (quotaUnits && quotaUnits[name]) fields[name].unit = quotaUnits[name];
      }
      /* 段落：spec.sections 声明 [{id, title, help, fields}]。
         没声明时退化成一段，标题留空——单段不强加小标题。
         段落之外的字段（若 order 里有而 sections 没提）附到最后一段，
         免得声明漏一个字段就把它从界面上弄丢。 */
      const declared = new Set();
      const groups = [];
      for (const [index, group] of (Array.isArray(sections) ? sections : []).entries()) {
        const members = (group.fields || []).filter(name => fields[name]);
        members.forEach(name => declared.add(name));
        if (members.length) {
          groups.push({id: group.id || `g${index}`, title: group.title || "", help: group.help || "",
                       fields: members, collapsible: Boolean(group.collapsible),
                       defaultOpen: Boolean(group.defaultOpen), openWhenField: group.openWhenField || ""});
        }
      }
      const rest = names.filter(name => !declared.has(name));
      if (rest.length) {
        if (groups.length) groups[groups.length - 1].fields.push(...rest);
        else groups.push({id: "all", title: "", help: "", fields: rest});
      }
      const layers = Array.isArray(status.layers) && status.layers.length
        ? status.layers : ["installation", "role", "window"];
      return {
        group, title, note, order: names, fields, layers, groups, scopeNote, scopeBadge,
        navigationLimit: state.navigationLimit,
        scopeObject: typeof scopeObject === "function" ? scopeObject() : scopeObject || scopeObjectForEndpoint(endpoint),
        presentation, embedded: Boolean(embedded), sectionTabPrefix,
        writeLayer: status.scope || layers[layers.length - 1],
        /* 只有声明了 resetKey 的分区才提供「全部恢复继承」：
           没有这条协议的分区点了会写出错误请求。 */
        resettable: Boolean(resetKey),
        resetWindowPath: resetWindowPath || "",
        drawRails: state.drawRails,
      };
    }

    function refreshCatalogs() {
      if (!state.status || !state.container) return;
      state.container = buildContainer(state.status);
      paint();
    }

    function api(method, path, body, query, options = {}) {
      const verb = String(method || "GET").toUpperCase();
      const execute = async () => {
        let timer;
        try {
          /* 等桥注进来，别一眼看空就报「未连接」：桥的注入晚于脚本执行是正常时序。
             写法必须是 `bridgeNow() || await bridgeFor()`，不能是对 `whenBridgeReady`
             用 `??`——`??` 的右半边会立刻求值，product 没提供等待器时捕到的是
             undefined，接着 bridge?.apiGet 判空就报「没接上」，而真正该发生的
             「去等」根本没发生。 */
          const product = window.CompanionProduct;
          const bridge = product?.bridgeNow?.() || (product?.bridgeFor
            ? await product.bridgeFor() : window.AstrBotPluginPage);
          if (!bridge?.apiGet) throw error("bridge_unavailable");
          const route = relative(path);
          /* 发给桥的必须是**插件相对**路径：桥的 endpoint 不带前导斜杠、也不带插件
             目录名，宿主自己拿插件名与它拼成真实路由。这里原来发的是拼回全路径的
             `path`（`route` 算完就被丢掉），于是宿主再拼一次插件名 →
             「未找到该路由」+「Plugin bridge endpoint is invalid.」。
             同一约定见 product-page.js 的 relative() 注释。 */
          const response = await Promise.race([
            verb === "GET" ? bridge.apiGet(route, query || body) : bridge.apiPost(route, body),
            new Promise((_, reject) => {timer = setTimeout(() => reject(error("bridge_timeout")), 15000);}),
          ]);
          const wrapped = isEnvelope(response) ? response : isEnvelope(response?.data) ? response.data : null;
          if (wrapped?.status === "error") {
            throw error(codeOf(wrapped) || "invalid_response", true, typeof wrapped.reason === "string" ? wrapped.reason : "");
          }
          let value = wrapped ? wrapped.data : response;
          /* Some Dashboard bridge versions leave one anonymous {data: ...} wrapper. */
          if (!wrapped && response && typeof response === "object" && !Array.isArray(response)
              && !hasOwn(response, "status") && hasOwn(response, "data")
              && response.data && typeof response.data === "object" && !Array.isArray(response.data)) {
            value = response.data;
          }
          if (!value || typeof value !== "object" || Array.isArray(value)) throw error("invalid_response");
          if (verb !== "GET") {
            clearReadCache();
            product?.invalidateGetCache?.();
          }
          return value;
        } catch (problem) {
          /* 未注册的路由会被宿主直接拒绝，消息就是「未找到该路由」，没有机器码。
             常见于插件刚更新但没重载，或角色路由还没挂上；换成可操作的提示，
             别把宿主原文同时摊到四张卡上。 */
          if (typeof problem?.message === "string" && /未找到该路由|route not found/i.test(problem.message)) {
            throw error("plugin_route_missing");
          }
          /* 页面桥只把信封里的 message 转发过来：机器码落在 Error.message 上，
             code 与 confirmed 都没有。认识的域内码说明服务端确实回过话，补上
             confirmed，保存循环才会按「明确回绝」结束，而不是无限核对。 */
          const httpStatus = Number(problem?.status || problem?.statusCode || problem?.response?.status || 0);
          const isClient4xx = httpStatus >= 400 && httpStatus < 500;
          const routed = !problem?.code && isCode(problem?.message) ? problem.message : "";
          if (routed && !isUncertainCode(routed)) throw error(routed, true);
          if (isClient4xx && !isUncertainCode(problem?.code || routed)) {
            throw error(
              problem?.code || (httpStatus === 413 ? "configuration_payload_too_large" : "configuration_request_invalid"),
              true,
              typeof problem?.reason === "string" ? problem.reason : "",
            );
          }
          throw problem;
        } finally { clearTimeout(timer); }
      };
      if (verb !== "GET") {
        clearReadCache();
        window.CompanionProduct?.invalidateGetCache?.();
        return execute();
      }
      const product = window.CompanionProduct;
      const scopePart = scopeKeyOverride || product?.scopeKey?.() || "";
      const route = relative(path);
      const dedupKey = `wb|${scopePart}|GET|${route}|${stableQueryKey(query || body)}`;
      const bypassCache = options?.bypassCache === true;
      const dedupOnly = options?.dedupOnly === true;
      if (typeof product?.dedupGet === "function") {
        return product.dedupGet(dedupKey, execute, {ttlMs: READ_CACHE_MS, bypassCache, dedupOnly});
      }
      return localDedupGet(dedupKey, execute, {bypassCache, dedupOnly});
    }

    /* 说明与错误接到控件上。屏幕阅读器停在某个输入框时，
       现在能一起读出「这一项是什么、为什么无效」。
       放在 paint 之后统一做，是因为控件由七八个分支生成（数字 / 文本 / 多行 /
       枚举 / 开关 / 日期 / 词条），逐分支插属性迟早漏一个。 */    function wireFieldDescriptions(root) {
      for (const row of root.querySelectorAll(".wb-field")) {
        const control = row.querySelector("[data-wb-field]")
          || row.querySelector(".wb-control :is(input,textarea,select,button)");
        if (!control) continue;
        const ids = [row.querySelector(".wb-help[id]"), row.querySelector("[data-wb-field-error][id]")]
          .filter(Boolean).map(node => node.id);
        if (ids.length) control.setAttribute("aria-describedby", ids.join(" "));
        /* 重绘会抹掉输入时写上的 aria-invalid，这里按当前草稿重新判定。 */
        const name = row.dataset.wbRow;
        const item = state.container?.fields[name];
        if (item && row.classList.contains("is-invalid")) control.setAttribute("aria-invalid", "true");
      }
    }

    function fieldRow(name) {
      const rows = mountPoint()?.querySelectorAll?.("[data-wb-row]") || [];
      return [...rows].find(row => row.dataset.wbRow === name) || null;
    }

    /* 把「不合法」翻译成人话。原来所有情况共用一句「请核对数值类型与范围。」：
       超字数的字段是文本、跟数值范围无关，开关填错类型也跟范围无关，
       用户照那句话核对不出来。按字段类型分情形说，并带上标签与具体边界。 */
    function explainInvalid(item, value) {
      const label = item?.label || item?.name || "这一项";
      const count = Array.from(String(value ?? "")).length;
      if (item?.maximumChars != null && count > item.maximumChars) {
        return `${label}已超过 ${item.maximumChars} 字上限（当前 ${count} 字）。`;
      }
      if (item?.kind === "bool") {
        return `${label}只能是开或关。`;
      }
      if (item?.kind === "int" || item?.kind === "float") {
        if (typeof value !== "number" || !Number.isFinite(value)) {
          return `${label}要填数字（当前填的不是数字）。`;
        }
        if (item?.hasBounds) {
          return `${label}要填 ${toDisplay(item, item.minimum)} 到 ${toDisplay(item, item.maximum)} 之间的数。`;
        }
        return `${label}要填数字${item?.decimals ? `，最多 ${item.decimals} 位小数` : "，不能带小数"}。`;
      }
      if (item?.hasBounds) {
        return `${label}的取值要在 ${toDisplay(item, item.minimum)} 到 ${toDisplay(item, item.maximum)} 之间。`;
      }
      if (typeof value !== "string") {
        return `${label}要填文本（当前填的不是文本）。`;
      }
      return `${label}的取值不合法，请核对。`;
    }

    function formatBackendFieldError(item) {
      if (!item || typeof item !== "object") return "该项取值未通过校验，请核对。";
      const name = String(item.field || "");
      const label = state.container?.fields?.[name]?.label || labels[name] || name || "该项";
      if (item.code === "max_length_exceeded" && item.limit != null) {
        const actual = item.actual != null ? `（当前 ${item.actual} 字）` : "";
        return `${label}超过了 ${item.limit} 字上限${actual}，请精简后再保存。`;
      }
      if (typeof item.message === "string" && item.message.trim()) {
        return `${label}：${item.message.trim()}`;
      }
      const fieldMeta = state.container?.fields?.[name];
      if (fieldMeta && state.draft && Object.hasOwn(state.draft, name)) {
        return explainInvalid(fieldMeta, state.draft[name]);
      }
      return `${label}的取值未通过校验，请核对。`;
    }

    function applyFieldErrorsMap(errorMap, {jumpFirst = true} = {}) {
      const entries = Object.entries(errorMap || {}).filter(([name]) => Boolean(name));
      entries.forEach(([name, message], index) => {
        markInvalid(name, message, {jump: jumpFirst && index === 0});
      });
    }

    function markInvalid(name, message, {jump = false} = {}) {
      const row = fieldRow(name);
      if (!row) return;
      row.classList.add("is-invalid");
      const slot = row.querySelector("[data-wb-field-error]");
      if (slot) slot.textContent = message;
      const control = row.querySelector("[data-wb-field]");
      control?.setAttribute?.("aria-invalid", "true");
      if (!jump) return;
      const details = row.closest?.("details");
      if (details) {
        if (details.dataset?.wbGroup) openCollapsibleGroup(details.dataset.wbGroup);
        details.open = true;
      }
      /* 保存按钮在表单底部，出错的字段可能在顶部：不跳过去的话，
         用户按完保存看到的只是「什么都没发生」。 */
      row.scrollIntoView?.({block: "center", behavior: REDUCED() ? "auto" : "smooth"});
      control?.focus?.({preventScroll: true});
    }

    function clearInvalid(name) {
      if (state.fieldErrors && Object.hasOwn(state.fieldErrors, name)) delete state.fieldErrors[name];
      const row = fieldRow(name);
      if (!row || !row.classList.contains("is-invalid")) return;
      row.classList.remove("is-invalid");
      const slot = row.querySelector("[data-wb-field-error]");
      if (slot) slot.textContent = "";
      row.querySelector("[data-wb-field]")?.setAttribute?.("aria-invalid", "false");
    }

    function paint() {
      const root = mountPoint();
      if (!root) return;
      if (!state.status && !state.loading) {
        root.innerHTML = noticeMarkup(state, restrictionAction);
        return;
      }
      if (!state.container) {
        root.innerHTML = `<div class="wb">${noticeMarkup(state, restrictionAction)}`
          + `<p class="wb-notice">${icon("info")}<span>正在读取设置…</span></p></div>`;
        return;
      }
      const wasDrawing = state.drawRails;
      state.resetFields = resets_;
      root.innerHTML = `<div class="wb">${noticeMarkup(state, restrictionAction)}${conflictMarkup()}${cardMarkup(state, state.container, root.closest?.(".console-section, .decision-stage")?.querySelector?.(":scope > header h2")?.textContent?.trim())}</div>`;
      /* 层轨绘制只做一次：重绘之后不再重播。 */
      if (wasDrawing && state.status) {
        state.drawRails = false;
        const rails = root.querySelectorAll(".wb-rail");
        rails.forEach((node, index) => {
          node.classList.add("is-drawing");
          node.style.animationDelay = `${Math.min(index, 8) * 22}ms`;
        });
        setTimeout(() => rails.forEach(node => node.classList.remove("is-drawing")), 900);
      }
      hydrateLucide(root);
      wireFieldDescriptions(root);
      /* 台词气泡与手帐长描述字段按内容自动长高；重绘后统一量一次。 */
      growQuotes(root);
      growAutoFields(root);
      /* 半选只能靠 DOM 属性设置，刚插入的元素要补一次。 */
      syncSourceIndeterminate(root);
      emitState();
    }

    function conflictMarkup() {
      const names = Object.keys(state.conflicts);
      if (!names.length) return "";
      const text = (name, value) => {
        const item = state.container?.fields[name];
        if (value === undefined) return "此项已移除";
        if (typeof value === "boolean") return value ? "已开启" : "已关闭";
        if (value === "") return "未填写";
        return String(item?.choices?.[value] ?? value);
      };
      return `<section class="wb-conflicts" aria-label="核对同时修改的配置">`
        + `<p>这些设置也在其他页面改过，请逐项选择要保留的值。</p>`
        + names.map(name => `<div class="wb-conflict"><strong>${e(labels[name] || name)}</strong>`
          + `<div class="wb-conflict-values"><span>当前已保存：${e(text(name, state.base[name]))}</span>`
          + `<span>我的修改：${e(resets_.includes(name) ? "恢复继承" : text(name, state.draft[name]))}</span></div>`
          + `<div class="wb-conflict-actions"><button type="button" class="button small" data-wb-conflict="${e(name)}" data-wb-choice="current"${locked() ? " disabled" : ""}>使用当前值</button>`
          + (state.container?.fields[name] ? `<button type="button" class="button small" data-wb-conflict="${e(name)}" data-wb-choice="draft"${locked() ? " disabled" : ""}>保留我的修改</button>` : "")
          + `</div></div>`).join("") + `</section>`;
    }

    function resolveConflict(name, choice) {
      if (locked() || !Object.hasOwn(state.conflicts, name)) return;
      if (choice === "current") {
        if (Object.hasOwn(state.base, name)) state.draft[name] = state.base[name];
        else delete state.draft[name];
        resets_ = resets_.filter(field => field !== name);
      } else if (choice !== "draft" || !state.container?.fields[name]) return;
      delete state.conflicts[name];
      state.bad = Object.keys(state.conflicts).length > 0;
      state.notice = state.bad ? "还有同时修改的设置需要核对。"
        : dirty() ? "核对完成，保存后应用你的修改。" : "核对完成，已使用当前保存的配置。";
      paint();
    }

    function focusSection(id) {
      const tabs = mountPoint()?.querySelectorAll?.("[data-wb-section]") || [];
      [...tabs].find(tab => tab.dataset.wbSection === id)?.focus?.({preventScroll: true});
    }

    function selectSection(id, focus = false) {
      const groups = state.container?.groups || [];
      if (!state.container) {
        if (!state.visibleGroupIds || state.visibleGroupIds.has(id)) state.activeGroupId = id;
        return;
      }
      if (!groups.some(group => group.id === id)
          || (state.visibleGroupIds && !state.visibleGroupIds.has(id))
          || state.activeGroupId === id) return;
      state.activeGroupId = id;
      if (presentation === "journal") {
        const panels = mountPoint()?.querySelectorAll?.("[data-wb-section-panel]") || [];
        let activePanel = null;
        for (const panel of panels) {
          const isCurrent = panel.dataset.wbSectionPanel === id;
          panel.hidden = !isCurrent;
          if (isCurrent) activePanel = panel;
        }
        growQuotes(activePanel);
        growAutoFields(activePanel);
        window.CompanionPageMotion?.reveal(activePanel);
        return;
      }
      paint();
      window.CompanionPageMotion?.reveal(mountPoint()?.querySelector?.('[data-wb-section-panel]:not([hidden])'));
      if (focus) focusSection(id);
    }

    function setVisibleGroups(ids, preferredId = "", options = {}) {
      const requested = Array.isArray(ids) ? new Set(ids.map(String)) : null;
      state.visibleGroupIds = requested?.size ? requested : null;
      if (options && typeof options.navigationLimit === "number" && Number.isFinite(options.navigationLimit)) {
        state.navigationLimit = options.navigationLimit;
        if (state.container) state.container.navigationLimit = options.navigationLimit;
      }
      const groups = state.container?.groups || [];
      const visible = state.visibleGroupIds
        ? groups.filter(group => state.visibleGroupIds.has(group.id)) : groups;
      if (visible.length) {
        if (!visible.some(group => group.id === state.activeGroupId)) {
          state.activeGroupId = visible.some(group => group.id === preferredId)
            ? preferredId : visible[0].id;
        }
      } else if (!groups.length && preferredId) {
        state.activeGroupId = preferredId;
      }
      if (state.container) paint();
      return true;
    }

    function onSectionKeydown(event) {
      if (scopeHintKeydown(event)) return;
      /* Ctrl/Command+S 保存当前分区。
       * 表单有二十多个字段时，键盘用户改完一项要一路 Tab 到按钮；
       * 而浏览器自己的「保存网页」对话框会在这个习惯动作里弹出来。
       * 并进同一个 keydown 监听器，而不是再挂一个：同一个根元素上挂两个
       * keydown，宿主与测试里的监听器表都只能存住后一个（真实的浏览器不会，
       * 但两种环境行为不一致本身就是隐患）。 */
      if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey
          && String(event.key).toLowerCase() === "s") {
        event.preventDefault();
        if (!locked()) void save();
        return;
      }
      const wordInput = event.target.closest?.("[data-wb-word-input]");
      if (wordInput && event.key === "Enter" && !event.isComposing) {
        event.preventDefault();
        addWord(wordInput.dataset.wbWordInput, wordInput.value);
        return;
      }
      const tagInput = event.target.closest?.("[data-wb-tag-input]");
      if (tagInput && event.key === "Enter" && !event.isComposing) {
        event.preventDefault();
        addTag(tagInput.dataset.wbTagInput, tagInput.value);
        return;
      }
      const ttsManualInput = event.target.closest?.("[data-wb-tts-fb-manual-input]");
      if (ttsManualInput && !event.isComposing) {
        if (event.key === "Enter") {
          event.preventDefault();
          addTtsFallback(ttsManualInput.dataset.wbTtsFbManualInput, ttsManualInput.value, {focusManual: true});
          return;
        }
        if (event.key === "Escape") {
          event.preventDefault();
          const name = ttsManualInput.dataset.wbTtsFbManualInput;
          state.ttsManualOpen.delete(name);
          delete state.ttsFeedback[name];
          paint();
          mountPoint()?.querySelector?.(`[data-wb-tts-fb-manual-toggle="${name}"]`)?.focus?.();
          return;
        }
      }
      const replacementFrom = event.target.closest?.("[data-wb-replacement-from]");
      const replacementTo = event.target.closest?.("[data-wb-replacement-to]");
      if (event.key === "Enter" && !event.isComposing && (replacementFrom || replacementTo)) {
        event.preventDefault();
        if (replacementFrom) {
          const to = replacementFrom.closest(".wb-replacement-form")?.querySelector("[data-wb-replacement-to]");
          to?.focus?.();
        } else {
          addReplacement(replacementTo.dataset.wbReplacementTo);
        }
        return;
      }
      const tab = event.target.closest?.("[data-wb-section]");
      if (!tab) return;
      const groups = state.container?.groups || [];
      const index = groups.findIndex(group => group.id === tab.dataset.wbSection);
      if (index < 0) return;
      let next = index;
      if (event.key === "ArrowDown" || event.key === "ArrowRight") next = (index + 1) % groups.length;
      else if (event.key === "ArrowUp" || event.key === "ArrowLeft") next = (index + groups.length - 1) % groups.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = groups.length - 1;
      else return;
      event.preventDefault();
      selectSection(groups[next].id, true);
    }

    function updateSectionCounts() {
      const root = mountPoint();
      if (!root || !state.container) return;
      root.querySelectorAll("[data-wb-section-count]").forEach(node => {
        const group = state.container.groups.find(item => item.id === node.dataset.wbSectionCount);
        if (!group) return;
        const changed = group.fields.filter(name => state.draft?.[name] !== state.base?.[name]
          || resets_.includes(name)).length;
        const count = group.fields.filter(name => state.container.fields[name]).length;
        node.textContent = changed ? `${changed} 项已改` : `${count} 项`;
        node.closest("[data-wb-section]")?.classList.toggle("has-changes", changed > 0);
      });
    }

    /* 悬停：亮起该层，其余退后。用 data 属性驱动，交给 CSS。
       具名函数，这样 unmount 能真的把它们摘掉——匿名闭包摘不掉，
       宿主换绑到同一个元素上时就会越叠越多份。 */
    function onHover(event) {
      const node = event.target.closest?.(".wb-node");
      if (!node) return;
      const row = node.closest(".wb-field");
      if (!row) return;
      row.dataset.focusLayer = node.dataset.layer || "";
      row.querySelectorAll(".wb-node").forEach(item =>
        item.classList.toggle("is-focus", item === node));
    }

    function onUnhover(event) {
      const node = event.target.closest?.(".wb-node");
      if (!node) return;
      const row = node.closest(".wb-field");
      if (!row) return;
      delete row.dataset.focusLayer;
      row.querySelectorAll(".wb-node").forEach(item => item.classList.remove("is-focus"));
    }

    /* 已绑定的宿主元素。用实例级的 WeakSet 而不是元素上的 data 属性：
       data 标记在「同一个元素、内容被重写」时会把重新绑定误判成重复绑定，
       而 WeakSet 既不泄漏，也跟元素一起消失。 */
    const bound = new WeakSet();

    function clearTtsDragIndicators(root = mountPoint()) {
      root?.querySelectorAll?.(".wb-tts-fb-row.is-dragging, .wb-tts-fb-row.is-drop-before, .wb-tts-fb-row.is-drop-after")
        ?.forEach?.(node => node.classList.remove("is-dragging", "is-drop-before", "is-drop-after"));
    }

    function onTtsDragStart(event) {
      if (locked()) return;
      const row = event.target?.closest?.("[data-wb-tts-fb-item]");
      if (!row || row.getAttribute?.("draggable") === "false") return;
      if (event.target?.closest?.("button, input, select")) {
        event.preventDefault?.();
        return;
      }
      const field = row.dataset?.wbTtsFbItem || "";
      const fromIndex = Number(row.dataset?.wbTtsFbIndex);
      if (!field || !Number.isInteger(fromIndex) || fromIndex < 0) return;
      ttsDrag.field = field;
      ttsDrag.fromIndex = fromIndex;
      ttsDrag.position = "before";
      row.classList?.add?.("is-dragging");
      try {
        if (event.dataTransfer) {
          event.dataTransfer.effectAllowed = "move";
          event.dataTransfer.setData("text/plain", `${field}:${fromIndex}`);
        }
      } catch {}
    }

    function onTtsDragOver(event) {
      if (!ttsDrag.field || ttsDrag.fromIndex < 0) return;
      const row = event.target?.closest?.("[data-wb-tts-fb-item]");
      if (!row || row.dataset?.wbTtsFbItem !== ttsDrag.field) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "move";
      const overIndex = Number(row.dataset?.wbTtsFbIndex);
      if (!Number.isInteger(overIndex) || overIndex < 0) return;
      const rect = typeof row.getBoundingClientRect === "function" ? row.getBoundingClientRect() : null;
      const position = rect && rect.height > 0 && Number.isFinite(event.clientY)
        ? ((event.clientY - rect.top) < rect.height / 2 ? "before" : "after")
        : (overIndex > ttsDrag.fromIndex ? "after" : "before");
      ttsDrag.position = position;
      const list = row.closest?.("[data-wb-tts-fb-list]") || mountPoint();
      list?.querySelectorAll?.(".wb-tts-fb-row.is-drop-before, .wb-tts-fb-row.is-drop-after")
        ?.forEach?.(node => node.classList.remove("is-drop-before", "is-drop-after"));
      if (overIndex !== ttsDrag.fromIndex) {
        row.classList?.add?.(position === "after" ? "is-drop-after" : "is-drop-before");
      }
    }

    function onTtsDragLeave(event) {
      const row = event.target?.closest?.("[data-wb-tts-fb-item]");
      if (!row) return;
      if (event.relatedTarget && row.contains?.(event.relatedTarget)) return;
      row.classList?.remove?.("is-drop-before", "is-drop-after");
    }

    function onTtsDrop(event) {
      const row = event.target?.closest?.("[data-wb-tts-fb-item]");
      const {field, fromIndex} = ttsDrag;
      if (!field || row?.dataset?.wbTtsFbItem !== field) return;
      event.preventDefault();
      const overIndex = Number(row.dataset.wbTtsFbIndex);
      const rect = row.getBoundingClientRect?.();
      const position = row && rect && rect.height > 0 && Number.isFinite(event.clientY)
        ? ((event.clientY - rect.top) < rect.height / 2 ? "before" : "after")
        : ttsDrag.position;
      onTtsDragEnd();
      if (!Number.isInteger(overIndex) || overIndex < 0 || overIndex === fromIndex) return;
      let targetIndex = position === "after" ? overIndex + 1 : overIndex;
      if (fromIndex < targetIndex) targetIndex -= 1;
      if (targetIndex !== fromIndex) reorderTtsFallback(field, fromIndex, targetIndex);
    }

    function onTtsDragEnd() {
      clearTtsDragIndicators();
      ttsDrag.field = "";
      ttsDrag.fromIndex = -1;
      ttsDrag.position = "before";
    }

    function onTtsPaste(event) {
      const input = event.target?.closest?.("[data-wb-tts-fb-manual-input]");
      if (!input || locked()) return;
      const text = event.clipboardData?.getData?.("text/plain") ?? event.clipboardData?.getData?.("text") ?? "";
      if (!/[\r\n]/.test(text)) return;
      event.preventDefault();
      const normalized = text.replace(/\r\n|\r|\n/g, ", ");
      const start = Number.isInteger(input.selectionStart) ? input.selectionStart : input.value.length;
      const end = Number.isInteger(input.selectionEnd) ? input.selectionEnd : input.value.length;
      input.value = input.value.slice(0, start) + normalized + input.value.slice(end);
      try {
        const cursor = start + normalized.length;
        input.setSelectionRange?.(cursor, cursor);
      } catch {}
    }

    function bind() {
      const root = mountPoint();
      if (!root || bound.has(root)) return;
      bound.add(root);
      root.addEventListener("input", onInput);
      root.addEventListener("change", onInput);
      root.addEventListener("click", onClick);
      root.addEventListener("keydown", onSectionKeydown);
      root.addEventListener("paste", onTtsPaste);
      root.addEventListener("mouseover", onHover);
      root.addEventListener("mouseout", onUnhover);
      root.addEventListener("focusin", scopeHintReset);
      root.addEventListener("pointerover", scopeHintReset);
      root.addEventListener("pointerout", scopeHintReset);
      root.addEventListener("focusout", scopeHintReset);
      root.addEventListener("dragstart", onTtsDragStart);
      root.addEventListener("dragover", onTtsDragOver);
      root.addEventListener("dragleave", onTtsDragLeave);
      root.addEventListener("drop", onTtsDrop);
      root.addEventListener("dragend", onTtsDragEnd);
    }

    function unbind() {
      const root = mountPoint();
      if (!root || !bound.has(root)) return;
      dismissScopeHints(root);
      bound.delete(root);
      root.removeEventListener("input", onInput);
      root.removeEventListener("change", onInput);
      root.removeEventListener("click", onClick);
      root.removeEventListener("keydown", onSectionKeydown);
      root.removeEventListener("paste", onTtsPaste);
      root.removeEventListener("mouseover", onHover);
      root.removeEventListener("mouseout", onUnhover);
      root.removeEventListener("focusin", scopeHintReset);
      root.removeEventListener("pointerover", scopeHintReset);
      root.removeEventListener("pointerout", scopeHintReset);
      root.removeEventListener("focusout", scopeHintReset);
      root.removeEventListener("dragstart", onTtsDragStart);
      root.removeEventListener("dragover", onTtsDragOver);
      root.removeEventListener("dragleave", onTtsDragLeave);
      root.removeEventListener("drop", onTtsDrop);
      root.removeEventListener("dragend", onTtsDragEnd);
    }

    /* 勾选后只更新这一个来源清单：整卡重绘会夺走刚点过的复选框焦点。
       父级半选与置灰都按「库状态」重算，保证就地更新与整页重绘结果一致。 */
    function applySourceValue(control, raw) {
      if (!control) return;
      const selected = new Set(parseSourceTokens(raw));
      for (const base of [...(control.querySelectorAll("[data-wb-source-base]") || [])]) {
        const section = base.closest(".wb-source-group");
        if (!section) continue;
        const kbId = base.dataset.wbSourceBase || "";
        const docs = [...(section.querySelectorAll("[data-wb-source-document]") || [])];
        const docIds = docs.map(input => input.dataset.wbSourceId);
        const groupState = sourceGroupState(raw, {kbId, docIds});
        section.dataset.wbSourceState = groupState;
        base.checked = groupState === "whole" || groupState === "full";
        base.indeterminate = groupState === "partial";
        if (groupState === "partial") {
          base.setAttribute("aria-checked", "mixed");
          base.dataset.wbSourceState = "partial";
        } else {
          base.removeAttribute("aria-checked");
          delete base.dataset.wbSourceState;
        }
        const baseLabel = base.closest(".wb-source-option");
        const detail = baseLabel?.querySelector("small");
        if (detail) {
          const chosen = docIds.filter(id => selected.has(id)).length;
          detail.textContent = groupState === "full" || groupState === "partial"
            ? `逐篇引用 · 已选 ${chosen}/${docIds.length} 篇`
            : base.dataset.wbSourceDetail || "";
        }
        for (const input of docs) {
          input.checked = groupState === "whole" ? false : selected.has(input.dataset.wbSourceId);
          input.disabled = groupState === "whole" || locked();
          input.closest(".wb-source-option")?.classList.toggle("is-disabled", groupState === "whole");
        }
        let hint = section.querySelector(".wb-source-whole-hint");
        if (groupState === "whole" && docs.length) {
          if (!hint) {
            hint = document.createElement("p");
            hint.className = "wb-source-whole-hint";
            baseLabel?.after?.(hint);
          }
          hint.textContent = `整库引用中：本库 ${docs.length} 篇文档整体参与引用。需要逐篇选择时，请先取消整库。`;
        } else if (hint) {
          hint.remove();
        }
      }
      const maximum = Number(state.draft?.source_limit || 16);
      const count = control.querySelector(".wb-source-count");
      if (count) count.textContent = `已选 ${new Set(parseSourceTokens(raw)).size} / ${maximum} 项`;
      syncSourceIndeterminate(control);
    }

    function syncActionsBar() {
      const actions = mountPoint()?.querySelector(".wb-actions");
      if (actions) {
        const note = actions.querySelector(".wb-actions-note");
        if (note) note.textContent = dirty() ? "有未保存的改动" : "与已保存一致";
        const reset = actions.querySelector('[data-wb-action="reset"]');
        if (reset) reset.disabled = !dirty();
        actions.classList?.toggle?.("is-dirty", dirty() || state.stale || Object.keys(state.conflicts).length > 0 || state.busy);
      }
      updateSectionCounts();
      emitState();
    }

    function onInput(event) {
      const el = event.target;
      /* Native choice controls emit `input` before `change`. Repainting here
         removes the active radio before its change event reaches this owner. */
      if (event.type === "input" && (el?.type === "radio" || el?.type === "checkbox")) return;
      /* 生日与台词气泡的辅助控件：先把它们的改动翻译回 data-wb-field 的字符串，
         再走下面同一条通用路径（草稿、脏标记、计数全部复用）。 */
      if (el.dataset?.wbDate) { composeDateField(el.dataset.wbDate); return; }
      if (el.dataset?.wbDateText) {
        const group = el.closest("[data-wb-date-group]");
        const parsed = parseBirthday(el.value);
        if (parsed) {
          syncDateControlsFromText(group, parsed);
          setDateGroupError(group, birthdayPartsError(parsed));
        } else {
          clearDateControls(group);
          setDateGroupError(group, "");
        }
      }
      if (el.dataset?.wbQuoteLine !== undefined) {
        el.style.height = "auto";
        el.style.height = `${el.scrollHeight}px`;
        composeQuotes(el.dataset.wbQuoteLine);
        return;
      }
      if (el.dataset?.wbGalleryLabel !== undefined) {
        updateRepeatGalleryLabel(el.dataset.wbGalleryLabel, Number(el.dataset.wbGalleryIndex), el.value);
        return;
      }
      if (el.dataset?.wbGalleryFile !== undefined) {
        if (event.type === "change") {
          const files = el.files ? Array.from(el.files) : [];
          el.value = "";
          if (files.length) void uploadRepeatGalleryFile(el.dataset.wbGalleryFile, files[0]);
        }
        return;
      }
      if (el.dataset?.wbTtsFbSelect) {
        if (event.type === "change" && el.value) {
          addTtsFallback(el.dataset.wbTtsFbSelect, el.value, {fromSelect: true});
        }
        return;
      }
      const name = el.dataset?.wbField;
      if (!name || !state.draft || !state.container?.fields[name]) return;
      const item = state.container.fields[name];
      if (item.input === "source-checklist" && el.type === "checkbox") {
        const control = el.closest(".wb-source-picker");
        const kbId = el.dataset.wbSourceBase || el.dataset.wbSourceDocument || "";
        const maximum = Number(state.draft.source_limit || 16);
        /* 文档级复选框带 data-wb-source-document；父级带 data-wb-source-base。 */
        const docIds = [...(control?.querySelectorAll("[data-wb-source-document]") || [])]
          .filter(input => input.dataset.wbSourceDocument === kbId)
          .map(input => input.dataset.wbSourceId);
        const result = resolveSourceToggle(state.draft[name], {
          kbId,
          docId: el.dataset.wbSourceDocument ? el.dataset.wbSourceId : undefined,
          checked: el.checked, docIds, limit: maximum,
        });
        if (!result.accepted) {
          /* 回滚这一次勾选：草稿没动，重绘会按原值恢复勾选态。 */
          el.checked = !el.checked;
          state.notice = result.notice;
          state.bad = true; state.ok = false;
          paint();
          return;
        }
        state.draft[name] = result.value;
        state.savedState = ""; state.ok = false;
        const row = el.closest(".wb-field");
        if (row) row.classList.toggle("is-dirty", state.base && result.value !== state.base[name]);
        applySourceValue(control, result.value);
        syncActionsBar();
        return;
      }
      if (item.input === "identity-checklist" && el.type === "checkbox") {
        const control = el.closest(".wb-identity-picker");
        const selected = [...(control?.querySelectorAll("[data-wb-identity-id]:checked") || [])]
          .map(input => input.dataset.wbIdentityId);
        const raw = JSON.stringify(selected);
        state.draft[name] = raw;
        state.savedState = ""; state.ok = false;
        const row = el.closest(".wb-field");
        if (row) row.classList.toggle("is-dirty", state.base && raw !== state.base[name]);
        const count = control?.querySelector(".wb-source-count");
        if (count) count.textContent = `已选 ${selected.length} 项`;
        syncActionsBar();
        return;
      }
      const raw = item.kind === "bool" ? el.checked
        : el.tagName === "SELECT" ? coerceChoice(item, el.value)
          : item.kind === "text" && item.input === "line-list" ? JSON.stringify(parseLineList(el.value))
            : item.kind === "text" ? el.value
            : fromDisplay(item, el.valueAsNumber);
      state.draft[name] = raw;
      state.savedState = "";
      state.ok = false;
      const affectsVisibility = Object.values(state.container.fields)
        .some(field => (field.visibleWhen && (
            typeof field.visibleWhen === "function"
            || Object.hasOwn(field.visibleWhen, name)
            || (name === "group_repeat_interrupt_image_path"
                && field.visibleWhen.group_repeat_interrupt_images === "__has_repeat_interrupt_image__")
          ))
          || (field.pausedWhen && Object.hasOwn(field.pausedWhen, name)));
      if (affectsVisibility) {
        const restoreChoiceFocus = el.type === "radio" || el.type === "checkbox" || el.tagName === "SELECT";
        paint();
        if (restoreChoiceFocus) {
          const next = [...(mountPoint()?.querySelectorAll?.("[data-wb-field]") || [])]
            .find(control => control.dataset.wbField === name
              && (el.type !== "radio" || String(control.value) === String(raw)));
          next?.focus?.({preventScroll: true});
        }
        return;
      }
      /* 局部更新：不重绘整卡，避免输入框失去焦点。 */
      const row = el.closest(".wb-field");
      const isFieldDirty = Boolean(state.base && raw !== state.base[name]);
      const prov = state.status?.provenance?.[name] || {};
      const isInherited = prov.explicit === false && prov.layer !== null;
      if (row) {
        row.classList.toggle("is-dirty", isFieldDirty);
        row.classList.toggle("is-inherited", isInherited && !isFieldDirty);
      }
      if (item.input === "chips") refreshChipset(name);
      if (el.dataset?.wbAutogrow) growAutoField(el);
      if (row && item.input === "line-list") {
        const words = parseStringList(raw) || [];
        const policy = item.listPolicy || {};
        const count = row.querySelector(".wb-line-list-count");
        if (count) count.textContent = `${words.length} / ${policy.maxItems || 80} 项 · 每行一个，<newline> 表示换行`;
        el.setAttribute("aria-invalid", String(!valid(item, raw)));
      }
      const counterLimit = item.maximumChars ?? item.softMaxChars;
      if (row && counterLimit != null) {
        const count = Array.from(String(raw ?? "")).length;
        const counter = row.querySelector("[data-wb-counter]");
        if (counter) {
          counter.textContent = `${count} / ${counterLimit} 字`;
          counter.classList.toggle("is-over-limit", count > counterLimit);
        }
        if (item.maximumChars != null) el.setAttribute("aria-invalid", String(count > item.maximumChars));
      }
      const toggle = el.closest(".wb-switch")?.querySelector(".wb-switch-state");
      if (toggle) toggle.textContent = raw ? "已开启" : "已关闭";
      if (group === "image_review" && name === "enable_group_nsfw_private_fallback") {
        paint();
        return;
      }
      if (item.kind === "int" && item.minimum === -1 && !item.choices && item.quotaChips !== false && row) {
        const ctrl = row.querySelector("[data-wb-quota-control]");
        if (ctrl) {
          const n = Number(raw);
          const isUnl = n === -1;
          const isDis = item.quotaAllowZero !== false && n === 0;
          const isCust = !isUnl && !isDis;
          ctrl.querySelectorAll("[data-wb-quota-preset]").forEach(btn => {
            const mode = btn.dataset.wbQuotaPreset;
            const active = (mode === "-1" && isUnl) || (mode === "0" && isDis) || (mode === "custom" && isCust);
            btn.classList.toggle("is-active", active);
            btn.setAttribute("aria-pressed", String(active));
          });
          const numWrap = ctrl.querySelector(".wb-quota-input");
          if (numWrap) {
            numWrap.classList.toggle("is-custom", isCust);
            numWrap.classList.toggle("is-preset", !isCust);
          }
        }
      }
      if (row && typeof item.note === "function") {
        const noteSlot = row.querySelector?.("[data-wb-field-note]");
        if (noteSlot) {
          noteSlot.innerHTML = item.note(raw, state) || "";
          hydrateLucide(noteSlot);
        }
      }
      /* 已经被标红的字段：改对了就立刻撤掉标记，改得还不合法就把提示换成
         当前这句（例如字数从 340 降到 330，提示要跟着变），
         没标红的字段不在输入过程中突然变红——边打字边报错很吵。 */
      if (row?.classList.contains("is-invalid")) {
        if (valid(item, raw)) clearInvalid(name);
        else {
          const message = explainInvalid(item, raw);
          const slot = row.querySelector("[data-wb-field-error]");
          if (slot) slot.textContent = message;
          state.notice = `${message}改动还在，改好这一项就能保存。`;
          const noticeNode = mountPoint()?.querySelector?.(".wb-notice span");
          if (noticeNode) noticeNode.textContent = state.notice;
        }
      }
      syncActionsBar();
    }

    function onClick(event) {
      if (scopeHintClick(event)) return;
      const conflict = event.target.closest("[data-wb-conflict]");
      if (conflict) { resolveConflict(conflict.dataset.wbConflict, conflict.dataset.wbChoice); return; }
      const clearDate = event.target.closest("[data-wb-date-clear]");
      if (clearDate) { composeDateField(clearDate.dataset.wbDateClear, true); return; }
      const collapsibleSummary = event.target.closest("[data-wb-collapsible-toggle]");
      if (collapsibleSummary) {
        const gId = collapsibleSummary.dataset.wbCollapsibleToggle;
        const detailsEl = collapsibleSummary.closest("details");
        if (gId && detailsEl) {
          state.collapsibleOpen ||= {};
          // Click fires before native <details> toggles its open attribute.
          state.collapsibleOpen[gId] = !detailsEl.open;
        }
        return;
      }
      const section = event.target.closest("[data-wb-section]");
      if (section) { selectSection(section.dataset.wbSection, true); return; }
      const removeWord = event.target.closest("[data-wb-word-remove]");
      if (removeWord) {
        removeWordAt(removeWord.dataset.wbWordRemove, Number(removeWord.dataset.wbWordIndex));
        return;
      }
      const addWordButton = event.target.closest("[data-wb-word-add]");
      if (addWordButton) {
        const input = addWordButton.closest(".wb-field")?.querySelector("[data-wb-word-input]");
        if (input) addWord(addWordButton.dataset.wbWordAdd, input.value);
        return;
      }
      const specialWord = event.target.closest("[data-wb-word-special]");
      if (specialWord) {
        const value = {newline: "\n", space: " ", tab: "\t"}[specialWord.dataset.wbWordSpecial];
        if (value !== undefined) addWord(specialWord.dataset.wbWordField, value, true);
        return;
      }
      const quickWord = event.target.closest("[data-wb-word-value]");
      if (quickWord) {
        addWord(quickWord.dataset.wbWordField, quickWord.dataset.wbWordValue);
        return;
      }
      const addReplacementButton = event.target.closest("[data-wb-replacement-add]");
      if (addReplacementButton) { addReplacement(addReplacementButton.dataset.wbReplacementAdd); return; }
      const removeReplacementButton = event.target.closest("[data-wb-replacement-remove]");
      if (removeReplacementButton) {
        removeReplacementAt(removeReplacementButton.dataset.wbReplacementRemove,
          Number(removeReplacementButton.dataset.wbReplacementIndex));
        return;
      }
      const glossaryBtn = event.target.closest("[data-wb-glossary-btn]");
      if (glossaryBtn) {
        const gName = glossaryBtn.dataset.wbGlossaryBtn;
        state.openGlossaries ||= new Set();
        if (state.openGlossaries.has(gName)) state.openGlossaries.delete(gName);
        else state.openGlossaries.add(gName);
        paint();
        return;
      }
      const chipOption = event.target.closest("[data-wb-chip]");
      if (chipOption) { applyChipOption(chipOption.dataset.wbChip, chipOption.dataset.wbChipValue); return; }
      const quotaPreset = event.target.closest("[data-wb-quota-preset]");
      if (quotaPreset && state.draft && !locked()) {
        const fieldName = quotaPreset.dataset.wbQuotaField;
        const preset = quotaPreset.dataset.wbQuotaPreset;
        const item = state.container?.fields?.[fieldName];
        if (item) {
          let nextVal;
          if (preset === "-1") nextVal = -1;
          else if (preset === "0") nextVal = 0;
          else {
            const currentVal = Number(state.draft[fieldName]);
            const fallbackDefault = fieldName === "max_calls_per_turn" ? 3 : 10;
            nextVal = currentVal > 0 ? currentVal : Math.min(item.maximum ?? fallbackDefault, Math.max(1, fallbackDefault));
          }
          state.draft[fieldName] = nextVal;
          resets_ = resets_.filter(f => f !== fieldName);
          state.bad = false; state.ok = false; state.savedState = "";
          paint();
          if (preset === "custom") {
            const inp = mountPoint()?.querySelector?.(`[data-wb-field="${fieldName}"]`);
            inp?.focus?.();
            inp?.select?.();
          }
        }
        return;
      }
      const tagAdd = event.target.closest("[data-wb-tag-add]");
      if (tagAdd) {
        const input = tagAdd.closest(".wb-tag-form")?.querySelector("[data-wb-tag-input]");
        if (input) addTag(tagAdd.dataset.wbTagAdd, input.value);
        return;
      }
      const tagRemove = event.target.closest("[data-wb-tag-remove]");
      if (tagRemove) {
        removeTagAt(tagRemove.dataset.wbTagRemove, Number(tagRemove.dataset.wbTagIndex));
        return;
      }
      const quoteAdd = event.target.closest("[data-wb-quote-add]");
      if (quoteAdd) { addQuote(quoteAdd.dataset.wbQuoteAdd); return; }
      const quoteRemove = event.target.closest("[data-wb-quote-remove]");
      if (quoteRemove) {
        removeQuote(quoteRemove.dataset.wbQuoteRemove, Number(quoteRemove.dataset.wbQuoteIndex));
        return;
      }
      const galleryUpload = event.target.closest("[data-wb-gallery-upload]");
      if (galleryUpload) {
        const fieldName = galleryUpload.dataset.wbGalleryUpload;
        const fileInput = mountPoint()?.querySelector?.(`[data-wb-gallery-file="${fieldName}"]`);
        fileInput?.click?.();
        return;
      }
      const galleryStickerToggle = event.target.closest("[data-wb-gallery-sticker-toggle]");
      if (galleryStickerToggle) {
        void toggleRepeatStickerPicker(galleryStickerToggle.dataset.wbGalleryStickerToggle);
        return;
      }
      const galleryStickerPick = event.target.closest("[data-wb-gallery-sticker-pick]");
      if (galleryStickerPick) {
        pickRepeatStickerCandidate(
          galleryStickerPick.dataset.wbGalleryStickerPick,
          Number(galleryStickerPick.dataset.wbStickerIndex),
        );
        return;
      }
      const galleryRemove = event.target.closest("[data-wb-gallery-remove]");
      if (galleryRemove) {
        void removeRepeatGalleryItem(
          galleryRemove.dataset.wbGalleryRemove,
          Number(galleryRemove.dataset.wbGalleryIndex),
        );
        return;
      }
      const orderStart = event.target.closest("[data-wb-order-start]");
      if (orderStart) {
        updateOrder(orderStart.dataset.wbOrderStart, COMPONENT_ORDER, "已开启自定义组件顺序。", 0);
        return;
      }
      const orderMove = event.target.closest("[data-wb-order-move]");
      if (orderMove) {
        moveOrder(Number(orderMove.dataset.wbOrderIndex), orderMove.dataset.wbOrderMove);
        return;
      }
      const orderRemove = event.target.closest("[data-wb-order-remove]");
      if (orderRemove) {
        removeOrder(orderRemove.dataset.wbOrderRemove, Number(orderRemove.dataset.wbOrderIndex));
        return;
      }
      const orderAdd = event.target.closest("[data-wb-order-add]");
      if (orderAdd) {
        const select = orderAdd.closest(".wb-order-tools")?.querySelector("[data-wb-order-add-select]");
        addOrder(orderAdd.dataset.wbOrderAdd, select?.value);
        return;
      }
      const orderNatural = event.target.closest("[data-wb-order-natural]");
      if (orderNatural) {
        updateOrder(orderNatural.dataset.wbOrderNatural, [], "已恢复自然顺序。", null);
        return;
      }
      const ttsMove = event.target.closest("[data-wb-tts-fb-move]");
      if (ttsMove) {
        moveTtsFallback(ttsMove.dataset.wbTtsFbField, Number(ttsMove.dataset.wbTtsFbIndex), ttsMove.dataset.wbTtsFbMove);
        return;
      }
      const ttsRemove = event.target.closest("[data-wb-tts-fb-remove]");
      if (ttsRemove) {
        removeTtsFallback(ttsRemove.dataset.wbTtsFbRemove, Number(ttsRemove.dataset.wbTtsFbIndex));
        return;
      }
      const ttsManualToggle = event.target.closest("[data-wb-tts-fb-manual-toggle]");
      if (ttsManualToggle) {
        const name = ttsManualToggle.dataset.wbTtsFbManualToggle;
        if (state.ttsManualOpen.has(name)) {
          state.ttsManualOpen.delete(name);
          delete state.ttsFeedback[name];
          paint();
        } else {
          state.ttsManualOpen.add(name);
          delete state.ttsFeedback[name];
          paint();
          mountPoint()?.querySelector?.(`[data-wb-tts-fb-manual-input="${name}"]`)?.focus?.();
        }
        return;
      }
      const ttsManualAdd = event.target.closest("[data-wb-tts-fb-manual-add]");
      if (ttsManualAdd) {
        const name = ttsManualAdd.dataset.wbTtsFbManualAdd;
        const input = ttsManualAdd.closest(".wb-tts-fb-manual")?.querySelector("[data-wb-tts-fb-manual-input]");
        if (input) addTtsFallback(name, input.value, {focusManual: true});
        return;
      }
      const resetWindow = event.target.closest("[data-wb-reset-window]");
      if (resetWindow) { void resetWindowOverrides([resetWindow.dataset.wbResetWindow]); return; }
      const reset = event.target.closest("[data-wb-reset]");
      if (reset) { revertField(reset.dataset.wbReset); return; }
      const action = event.target.closest("[data-wb-action]")?.dataset.wbAction;
      if (!action) return;
      if (action === "save") { void save(false); return; }
      if (action === "retry") { void save(true); return; }
      if (action === "abandon") { void abandonPending(); return; }
      if (action === "reset-window-all") { void resetWindowOverrides(null); return; }
      if (action === "pick-window") {
        const picker = document.querySelector("[data-role-window]");
        if (picker) {
          picker.scrollIntoView?.({behavior: "smooth", block: "center"});
          picker.focus?.({preventScroll: true});
          try { picker.showPicker?.(); } catch (_) {}
        } else {
          document.querySelector("#shellPanel")?.scrollIntoView?.({behavior: "smooth", block: "start"});
          state.notice = "请先在页面顶部的「会话」中选择窗口。";
          state.bad = false; paint();
        }
        return;
      }
      if (action === "restriction-secondary") {
        const resolved = typeof restrictionAction === "function"
          ? restrictionAction(state.restrictionCode, state)
          : restrictionAction;
        resolved?.onClick?.(mountPoint(), state);
        return;
      }
      if (action === "reload") { void refresh({force: true}); return; }
      if (action === "reconcile") { void refresh(); return; }
      if (action === "reset") {
        if (state.stale) { void refresh({discardDraft: true}); return; }
        state.base = {...state.status.settings};
        state.draft = draftFrom(state.status.settings, state.status);
        state.conflicts = {};
        state.ttsFeedback = {};
        resets_ = [];
        state.notice = "已恢复为当前已保存配置。";
        state.bad = false; state.ok = false;
        paint();
      }
      if (action === "inherit") {
        /* 全部字段恢复继承：draft 回到已保存值，并整体标记为待重置。 */
        if (presentation === "policy" && state.status?.provenance && state.container?.layers?.length > 1) {
          const overriddenKeys = Object.entries(state.container.fields || {})
            .filter(([name, item]) => {
              const prov = state.status.provenance[name];
              return prov?.explicit === true && prov.layer === (item.writeLayer || state.container.writeLayer);
            })
            .map(([name]) => name);
          resets_ = overriddenKeys.length ? overriddenKeys : Object.keys(state.draft);
        } else {
          resets_ = Object.keys(state.draft);
        }
        state.notice = "已标记为全部恢复继承；保存后这些字段由低层配置决定。";
        state.bad = false; state.ok = false;
        paint();
      }
    }

    function addWord(name, rawWord, preserveWhitespace = false) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "word-list") return;
      const policy = item.listPolicy || {};
      const word = preserveWhitespace ? String(rawWord ?? "")
        : policy.trim ? String(rawWord ?? "").trim() : String(rawWord ?? "");
      if (!word.length) return;
      if (word.length > (policy.maxLength || 200)) {
        state.notice = `每个词条最多 ${policy.maxLength || 200} 个字符。`;
        state.bad = true; state.ok = false; paint();
        return;
      }
      const words = parseStringList(state.draft[name]) || [];
      const duplicate = policy.unique === "casefold"
        ? words.some(value => value.toLocaleLowerCase() === word.toLocaleLowerCase())
        : words.includes(word);
      if (duplicate) {
        state.notice = "这个词条已经在列表中。";
        state.bad = false; state.ok = false; paint();
        return;
      }
      if (words.length >= (policy.maxItems || 80)) {
        state.notice = `这个列表最多添加 ${policy.maxItems || 80} 项。`;
        state.bad = true; state.ok = false; paint();
        return;
      }
      words.push(word);
      updateWordList(name, words, `已添加“${wordLabel(word)}”。`, true);
    }

    function removeWordAt(name, index) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "word-list") return;
      const words = parseStringList(state.draft[name]) || [];
      if (!Number.isInteger(index) || index < 0 || index >= words.length) return;
      if (words.length <= ((item.listPolicy || {}).minItems || 0)) return;
      const [removed] = words.splice(index, 1);
      updateWordList(name, words, `已移除“${wordLabel(removed)}”。`, false);
    }

    function updateWordList(name, words, notice, focus) {
      state.draft[name] = JSON.stringify(words);
      resets_ = resets_.filter(field => field !== name);
      state.notice = notice;
      state.bad = false; state.ok = false; state.savedState = "";
      paint();
      if (focus) mountPoint()?.querySelector(`[data-wb-word-input="${name}"]`)?.focus?.();
    }

    function addReplacement(name) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "replacement-list") return;
      const form = mountPoint()?.querySelector(`[data-wb-replacement-form="${name}"]`);
      const from = String(form?.querySelector("[data-wb-replacement-from]")?.value ?? "");
      const to = String(form?.querySelector("[data-wb-replacement-to]")?.value ?? "");
      const policy = item.listPolicy || {};
      if (!from.trim() || from.length > (policy.fromMaxLength || 200)
          || to.length > (policy.toMaxLength || 500)) {
        state.notice = "请填写原词，并确认替换内容没有超过长度限制。";
        state.bad = true; state.ok = false; paint();
        return;
      }
      const pairs = parseReplacementList(state.draft[name]) || [];
      if (pairs.some(pair => pair.from === from)) {
        state.notice = "这个原词已经有替换规则。";
        state.bad = false; state.ok = false; paint();
        return;
      }
      if (pairs.length >= (policy.maxItems || 80)) {
        state.notice = `这个列表最多添加 ${policy.maxItems || 80} 条规则。`;
        state.bad = true; state.ok = false; paint();
        return;
      }
      pairs.push({from, to});
      updateStructuredList(name, pairs, `已添加“${visibleToken(from)}”的替换规则。`,
        `[data-wb-replacement-from="${name}"]`);
    }

    function removeReplacementAt(name, index) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "replacement-list") return;
      const pairs = parseReplacementList(state.draft[name]) || [];
      if (!Number.isInteger(index) || index < 0 || index >= pairs.length) return;
      const [removed] = pairs.splice(index, 1);
      updateStructuredList(name, pairs, `已移除“${visibleToken(removed.from)}”的替换规则。`,
        `[data-wb-replacement-from="${name}"]`);
    }

    function addOrder(name, kind) {
      const item = state.container?.fields[name];
      if (!state.draft || locked() || !item || item.input !== "order-list" || !COMPONENT_ORDER.includes(kind)) return;
      const order = parseStringList(state.draft[name]) || [];
      if (order.includes(kind)) return;
      order.push(kind);
      updateOrder(name, order, `已添加${COMPONENT_LABELS[kind]}。`, order.length - 1);
    }

    function moveOrder(index, direction) {
      const name = "component_order";
      if (!state.draft || locked()) return;
      const order = parseStringList(state.draft[name]) || [];
      const target = direction === "up" ? index - 1 : direction === "down" ? index + 1 : -1;
      if (index < 0 || target < 0 || target >= order.length) return;
      [order[index], order[target]] = [order[target], order[index]];
      updateOrder(name, order, "已调整组件顺序。", target);
    }

    function removeOrder(name, index) {
      if (!state.draft || locked()) return;
      const order = parseStringList(state.draft[name]) || [];
      if (!Number.isInteger(index) || index < 0 || index >= order.length) return;
      const [removed] = order.splice(index, 1);
      updateOrder(name, order, `已移除${COMPONENT_LABELS[removed]}。`, Math.max(0, index - 1));
    }

    function updateOrder(name, order, notice, focusIndex) {
      updateStructuredList(name, order, notice,
        focusIndex == null ? null : `[data-wb-order-move="up"][data-wb-order-index="${focusIndex}"]`);
    }

    function updateTtsFallback(name, ids, {notice = "", feedback = "", focusSelector = null} = {}) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "tts-fallback-list") return;
      const policy = item.listPolicy || {};
      const maxChars = item.maximumChars ?? policy.maxChars ?? 512;
      const formatted = formatTtsFallbackList(ids);
      if (Array.from(formatted).length > maxChars) {
        state.ttsFeedback[name] = `备用模型 ID 总长度不能超过 ${maxChars} 个字符。`;
        paint();
        return;
      }
      state.draft[name] = formatted;
      resets_ = resets_.filter(field => field !== name);
      if (feedback) state.ttsFeedback[name] = feedback;
      else delete state.ttsFeedback[name];
      if (notice) state.notice = notice;
      state.bad = false; state.ok = false; state.savedState = "";
      paint();
      if (focusSelector) mountPoint()?.querySelector?.(focusSelector)?.focus?.();
    }

    function addTtsFallback(name, rawInput, {fromSelect = false, focusManual = false} = {}) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "tts-fallback-list") return;
      const policy = item.listPolicy || {};
      const maxItems = policy.maxItems || 5;
      const current = parseTtsFallbackList(state.draft[name], maxItems);
      const candidates = parseTtsFallbackList(rawInput);
      if (!candidates.length) {
        state.ttsFeedback[name] = "请输入要添加的 TTS 扩展 ID。";
        paint();
        if (focusManual) mountPoint()?.querySelector?.(`[data-wb-tts-fb-manual-input="${name}"]`)?.focus?.();
        return;
      }
      if (current.length >= maxItems) {
        state.ttsFeedback[name] = `最多配置 ${maxItems} 个备用 TTS 扩展。`;
        paint();
        return;
      }
      const next = [...current];
      const added = [];
      let duplicateCount = 0;
      let overflowCount = 0;
      for (const candidate of candidates) {
        if (next.includes(candidate)) {
          duplicateCount += 1;
          continue;
        }
        if (next.length >= maxItems) {
          overflowCount += 1;
          continue;
        }
        next.push(candidate);
        added.push(candidate);
      }
      if (!added.length) {
        state.ttsFeedback[name] = duplicateCount > 0
          ? "输入的 TTS 扩展已在备用顺序中。"
          : `最多配置 ${maxItems} 个备用 TTS 扩展。`;
        paint();
        if (focusManual) mountPoint()?.querySelector?.(`[data-wb-tts-fb-manual-input="${name}"]`)?.focus?.();
        return;
      }
      const catalog = ttsFallbackCatalog(item, state.status);
      const addedName = catalog[added[0]] || added[0];
      const notes = [];
      if (duplicateCount > 0) notes.push(`已忽略 ${duplicateCount} 个重复项`);
      if (overflowCount > 0) notes.push(`超出 ${maxItems} 个上限的 ${overflowCount} 项已略过`);
      const feedback = notes.length
        ? `已添加 ${added.length} 个备用扩展（${notes.join("，")}）。`
        : "";
      const notice = added.length === 1
        ? `已添加备用 TTS「${addedName}」。`
        : `已添加 ${added.length} 个备用 TTS 扩展。`;
      const focusSelector = focusManual
        ? (next.length >= maxItems ? `[data-wb-tts-fb-manual-toggle="${name}"]` : `[data-wb-tts-fb-manual-input="${name}"]`)
        : (fromSelect ? `[data-wb-tts-fb-select="${name}"]` : null);
      updateTtsFallback(name, next, {notice, feedback, focusSelector});
    }

    function moveTtsFallback(name, index, direction) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "tts-fallback-list") return;
      const maxItems = (item.listPolicy || {}).maxItems || 5;
      const ids = parseTtsFallbackList(state.draft[name], maxItems);
      const target = direction === "up" ? index - 1 : direction === "down" ? index + 1 : -1;
      if (!Number.isInteger(index) || index < 0 || target < 0 || target >= ids.length) return;
      [ids[index], ids[target]] = [ids[target], ids[index]];
      const focusDir = (direction === "up" && target > 0) || target === ids.length - 1 ? "up" : "down";
      updateTtsFallback(name, ids, {
        notice: "已调整备用 TTS 优先级顺序。",
        focusSelector: `[data-wb-tts-fb-move="${focusDir}"][data-wb-tts-fb-field="${name}"][data-wb-tts-fb-index="${target}"]`,
      });
    }

    function reorderTtsFallback(name, fromIndex, targetIndex) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "tts-fallback-list") return;
      const maxItems = (item.listPolicy || {}).maxItems || 5;
      const ids = parseTtsFallbackList(state.draft[name], maxItems);
      if (!Number.isInteger(fromIndex) || !Number.isInteger(targetIndex)
          || fromIndex < 0 || fromIndex >= ids.length || targetIndex < 0 || targetIndex >= ids.length
          || fromIndex === targetIndex) return;
      const [moved] = ids.splice(fromIndex, 1);
      ids.splice(targetIndex, 0, moved);
      updateTtsFallback(name, ids, {notice: "已调整备用 TTS 优先级顺序。"});
    }

    function removeTtsFallback(name, index) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "tts-fallback-list") return;
      const maxItems = (item.listPolicy || {}).maxItems || 5;
      const ids = parseTtsFallbackList(state.draft[name], maxItems);
      if (!Number.isInteger(index) || index < 0 || index >= ids.length) return;
      const [removed] = ids.splice(index, 1);
      const catalog = ttsFallbackCatalog(item, state.status);
      const nextIndex = Math.min(index, ids.length - 1);
      const focusSelector = ids.length
        ? `[data-wb-tts-fb-remove="${name}"][data-wb-tts-fb-index="${nextIndex}"]`
        : `[data-wb-tts-fb-select="${name}"]`;
      updateTtsFallback(name, ids, {
        notice: `已移除备用 TTS「${catalog[removed] || removed}」。`,
        focusSelector,
      });
    }

    function updateStructuredList(name, value, notice, focusSelector) {
      if (!state.draft || locked()) return;
      state.draft[name] = JSON.stringify(value);
      resets_ = resets_.filter(field => field !== name);
      state.notice = notice;
      state.bad = false; state.ok = false; state.savedState = "";
      paint();
      if (focusSelector) mountPoint()?.querySelector(focusSelector)?.focus?.();
    }

    /* === 轻结构文本的编辑翻译 === */
    /* 生日选择器编辑后写回可见文字字段；无法解析的纪念日文字保持原样。 */
    function composeDateField(name, clear = false) {
      if (!state.draft || locked()) return;
      const group = mountPoint()?.querySelector('[data-wb-date-group="' + name + '"]');
      if (!group) return;
      const field = group.querySelector("[data-wb-field]");
      if (!field) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "date") return;
      const lunar = Boolean(group.querySelector('[data-wb-date-role="lunar"]')?.checked);
      const noYear = Boolean(group.querySelector('[data-wb-date-role="noyear"]')?.checked);
      const yearInput = group.querySelector('[data-wb-date-role="year"]');
      const solar = group.querySelector(".wb-date-solar");
      const lunarInputs = group.querySelector(".wb-date-lunar");
      if (solar) solar.hidden = lunar;
      if (lunarInputs) lunarInputs.hidden = !lunar;
      if (yearInput) yearInput.disabled = noYear || locked();
      const error = group.querySelector("[data-wb-date-error]");
      const setError = message => {
        setDateGroupError(group, message, error);
      };
      if (clear) {
        group.querySelectorAll("input,select").forEach(input => {
          if (input.type === "checkbox") input.checked = false;
          else input.value = "";
        });
        if (yearInput) yearInput.disabled = false;
        field.value = "";
        setError("");
        fireInput(field);
        return;
      }
      if (lunar) {
        const month = group.querySelector('[data-wb-date-role="month"]')?.value || "";
        const day = group.querySelector('[data-wb-date-role="day"]')?.value || "";
        const year = noYear ? "" : String(yearInput?.value || "").trim();
        const leap = Boolean(group.querySelector('[data-wb-date-role="leap"]')?.checked);
        if (!month && !day) {
          if (field.value) { setDateGroupError(group, "选择农历日期后会替换现有生日文字；清除请使用清除按钮。", error, false); return; }
          setError("");
          return;
        }
        if (!month || !day) { setDateGroupError(group, "请选择完整的农历月份和日期。", error, false); return; }
        if (year) {
          const numericYear = Number(year);
          if (!Number.isInteger(numericYear) || numericYear < 1 || numericYear > 9999) {
            setError("农历年份需在 1 至 9999 年之间；不需要年份时可勾选「不确定年份」。");
            return;
          }
          const index = lunarDateIndex(numericYear);
          if (!index) { setError("当前浏览器无法校验这个农历年份，请清空年份或更换浏览器。"); return; }
          if (!index.has(month + ":" + (leap ? "1" : "0") + ":" + Number(day))) {
            setError("这个年份没有对应的农历日期，请核对月份、日期和闰月。");
            return;
          }
        }
        field.value = birthdayText({year, month, day, leap}, true, noYear || !year);
      } else {
        const picker = /^(\d{4})-(\d{2})-(\d{2})$/.exec(
          group.querySelector('[data-wb-date-role="picker"]')?.value || "");
        if (!picker) {
          if (field.value) { setDateGroupError(group, "选择完整日期后才会替换现有生日文字；清除请使用清除按钮。", error, false); return; }
          setError("");
          return;
        }
        field.value = birthdayText({year: picker[1], month: picker[2], day: picker[3]}, false, noYear);
      }
      setError("");
      fireInput(field);
    }
    function setDateGroupError(group, message, error = group?.querySelector("[data-wb-date-error]"), invalid = Boolean(message)) {
      if (!group) return;
      group.dataset.wbDateInvalid = String(invalid);
      if (error) error.textContent = message || "";
    }
    function clearDateControls(group) {
      if (!group) return;
      group.querySelectorAll('[data-wb-date-role="year"], [data-wb-date-role="month"], '
        + '[data-wb-date-role="day"], [data-wb-date-role="picker"]').forEach(input => { input.value = ""; });
      const leap = group.querySelector('[data-wb-date-role="leap"]');
      if (leap) leap.checked = false;
      const lunar = group.querySelector('[data-wb-date-role="lunar"]');
      if (lunar) lunar.checked = false;
      const noyear = group.querySelector('[data-wb-date-role="noyear"]');
      if (noyear) { noyear.checked = false; noyear.disabled = locked(); }
      const year = group.querySelector('[data-wb-date-role="year"]');
      if (year) year.disabled = locked();
      const solar = group.querySelector(".wb-date-solar");
      const lunarPanel = group.querySelector(".wb-date-lunar");
      if (solar) solar.hidden = false;
      if (lunarPanel) lunarPanel.hidden = true;
    }
    function syncDateControlsFromText(group, parts) {
      if (!group) return;
      const lunar = Boolean(parts.lunar);
      const noYear = !parts.year;
      const lunarToggle = group.querySelector('[data-wb-date-role="lunar"]');
      const noyearToggle = group.querySelector('[data-wb-date-role="noyear"]');
      if (lunarToggle) lunarToggle.checked = lunar;
      if (noyearToggle) noyearToggle.checked = noYear;
      const year = group.querySelector('[data-wb-date-role="year"]');
      if (year) { year.value = parts.year || ""; year.disabled = noYear || locked(); }
      const month = group.querySelector('[data-wb-date-role="month"]');
      const day = group.querySelector('[data-wb-date-role="day"]');
      if (month) month.value = String(Number(parts.month));
      if (day) day.value = String(Number(parts.day));
      const leap = group.querySelector('[data-wb-date-role="leap"]');
      if (leap) leap.checked = Boolean(parts.leap);
      const picker = group.querySelector('[data-wb-date-role="picker"]');
      if (picker) {
        const pickerYear = parts.year || "2000";
        picker.value = `${pickerYear.padStart(4, "0")}-${String(parts.month).padStart(2, "0")}-${String(parts.day).padStart(2, "0")}`;
      }
      const solar = group.querySelector(".wb-date-solar");
      const lunarPanel = group.querySelector(".wb-date-lunar");
      if (solar) solar.hidden = lunar;
      if (lunarPanel) lunarPanel.hidden = !lunar;
    }
    /* 词条快选：single 模式单击选中、再击清空；multi 模式维护顿号清单。 */
    function applyChipOption(name, option) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "chips") return;
      const line = mountPoint()?.querySelector(`[data-wb-chipset="${name}"] [data-wb-field]`);
      if (!line) return;
      const current = String(line.value ?? "").trim();
      let next;
      if (item.chipOptions?.mode === "multi") {
        const parts = parseTagList(current);
        const index = parts.indexOf(option);
        if (index >= 0) parts.splice(index, 1); else parts.push(option);
        next = parts.join("、");
      } else {
        next = current === option ? "" : option;
      }
      line.value = next;
      refreshChipset(name);
      fireInput(line);
    }
    function refreshChipset(name) {
      const set = mountPoint()?.querySelector(`[data-wb-chipset="${name}"]`);
      if (!set) return;
      const item = state.container?.fields[name];
      const value = String(set.querySelector("[data-wb-field]")?.value ?? "").trim();
      const parts = parseTagList(value);
      set.querySelectorAll("[data-wb-chip]").forEach(button => {
        const on = item?.chipOptions?.mode === "multi"
          ? parts.includes(button.dataset.wbChipValue)
          : value === button.dataset.wbChipValue;
        button.classList.toggle("is-on", on);
      });
    }
    function setTagList(name, tags, notice, focusInput) {
      if (!state.draft || locked()) return;
      const field = mountPoint()?.querySelector(`[data-wb-tagset="${name}"] [data-wb-field]`);
      const raw = tags.join("、");
      if (field) field.value = raw;
      state.draft[name] = raw;
      resets_ = resets_.filter(item => item !== name);
      state.notice = notice;
      state.bad = false; state.ok = false; state.savedState = "";
      paint();
      if (focusInput) mountPoint()?.querySelector(`[data-wb-tag-input="${name}"]`)?.focus?.();
    }
    function addTag(name, rawTag) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "tags") return;
      const tag = String(rawTag ?? "").trim();
      if (!tag.length) return;
      const tags = parseTagList(state.draft[name]);
      const max = item.chipOptions?.maxTags || 24;
      if (tags.includes(tag)) {
        state.notice = "这一条已经在列表里。";
        state.bad = false; state.ok = false; paint();
        return;
      }
      if (tags.length >= max) {
        state.notice = `最多添加 ${max} 项。`;
        state.bad = true; state.ok = false; paint();
        return;
      }
      tags.push(tag);
      setTagList(name, tags, `已添加“${tag}”。`, true);
    }
    function removeTagAt(name, index) {
      if (!state.draft || locked()) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "tags") return;
      const tags = parseTagList(state.draft[name]);
      if (!Number.isInteger(index) || index < 0 || index >= tags.length) return;
      const [removed] = tags.splice(index, 1);
      setTagList(name, tags, `已移除“${removed}”。`, false);
    }
    /* 台词气泡：直接在原位增删节点并重新编号，不整卡重绘；删除与改写都会
       重新组成“一句一行”写回隐藏的 data-wb-field。 */
    function renumberQuotes(set, label) {
      set.querySelectorAll("[data-wb-quote]").forEach((node, index) => {
        const no = node.querySelector(".wb-quote-no");
        if (no) no.textContent = String(index + 1);
        const remove = node.querySelector("[data-wb-quote-remove]");
        if (remove) {
          remove.dataset.wbQuoteIndex = String(index);
          remove.setAttribute("aria-label", `删除第 ${index + 1} 句`);
        }
        const line = node.querySelector("[data-wb-quote-line]");
        if (line) line.setAttribute("aria-label", `${label} 第 ${index + 1} 句`);
      });
    }
    const supportsFieldSizing = () => typeof CSS !== "undefined"
      && typeof CSS.supports === "function" && CSS.supports("field-sizing", "content");
    function growQuotes(scope) {
      scope?.querySelectorAll?.("[data-wb-quote-line]")?.forEach(node => {
        node.style.height = "auto";
        if (node.scrollHeight > 0) node.style.height = `${node.scrollHeight}px`;
      });
    }
    function growAutoField(node) {
      if (!node || supportsFieldSizing()) return;
      const mode = node.dataset?.wbAutogrow;
      if (!mode) return;
      const maxHeight = mode === "line" ? 180 : 360;
      node.style.height = "auto";
      if (node.scrollHeight > 0) {
        const borderY = Number.isFinite(node.offsetHeight) && Number.isFinite(node.clientHeight)
          ? Math.max(0, node.offsetHeight - node.clientHeight) : 0;
        node.style.height = `${Math.min(node.scrollHeight + borderY, maxHeight)}px`;
      }
    }
    function growAutoFields(scope) {
      if (supportsFieldSizing()) return;
      scope?.querySelectorAll?.("[data-wb-autogrow]")?.forEach(growAutoField);
    }
    function syncQuoteTools(set, name) {
      const item = state.container?.fields[name];
      const maxItems = item?.listPolicy?.maxItems ?? null;
      if (maxItems == null) return;
      const nonEmpty = [...set.querySelectorAll("[data-wb-quote-line]")]
        .map(node => node.value.replace(/\s*\n+\s*/g, " ").trim()).filter(Boolean).length;
      const total = set.querySelectorAll("[data-wb-quote-line]").length;
      const badge = set.querySelector(`[data-wb-quote-count="${name}"]`);
      if (badge) {
        badge.textContent = `${nonEmpty} / ${maxItems} 句`;
        badge.classList.toggle("is-over-limit", nonEmpty > maxItems);
      }
      const addBtn = set.querySelector(`[data-wb-quote-add="${name}"]`);
      if (addBtn) addBtn.disabled = locked() || total >= maxItems;
    }
    function composeQuotes(name) {
      if (!state.draft || locked()) return;
      const set = mountPoint()?.querySelector(`[data-wb-quotes="${name}"]`);
      if (!set) return;
      const field = set.querySelector("[data-wb-field]");
      if (!field) return;
      const lines = [...set.querySelectorAll("[data-wb-quote-line]")]
        .map(node => node.value.replace(/\s*\n+\s*/g, " ").trim()).filter(Boolean);
      field.value = lines.join("\n");
      syncQuoteTools(set, name);
      fireInput(field);
    }
    function addQuote(name) {
      if (!state.draft || locked()) return;
      const set = mountPoint()?.querySelector(`[data-wb-quotes="${name}"]`);
      if (!set) return;
      const item = state.container?.fields[name];
      if (!item || item.input !== "quotes") return;
      const policy = item.listPolicy || {};
      const list = set.querySelector(".wb-quote-list");
      const index = list.querySelectorAll("[data-wb-quote-line]").length;
      if (policy.maxItems != null && index >= policy.maxItems) return;
      set.querySelector(".wb-empty-list")?.remove();
      const node = document.createElement("div");
      node.className = "wb-quote";
      node.dataset.wbQuote = "";
      const lineMaxAttr = policy.lineMaxChars != null ? ` maxlength="${e(policy.lineMaxChars)}"` : "";
      node.innerHTML = `<span class="wb-quote-no" aria-hidden="true">${index + 1}</span>`
        + `<textarea data-wb-quote-line="${e(name)}" rows="1"${lineMaxAttr} aria-label="${e(item.label || item.name)} 第 ${index + 1} 句"></textarea>`
        + `<button type="button" class="wb-quote-remove" data-wb-quote-remove="${e(name)}"`
        + ` data-wb-quote-index="${index}" aria-label="删除第 ${index + 1} 句" title="删除这句">${icon("x")}</button>`;
      list.appendChild(node);
      hydrateLucide(node);
      syncQuoteTools(set, name);
      const line = node.querySelector("textarea");
      line.focus();
    }
    function removeQuote(name, index) {
      if (!state.draft || locked()) return;
      const set = mountPoint()?.querySelector(`[data-wb-quotes="${name}"]`);
      if (!set) return;
      const nodes = [...set.querySelectorAll("[data-wb-quote]")];
      if (!Number.isInteger(index) || index < 0 || index >= nodes.length) return;
      nodes[index].remove();
      if (!set.querySelector("[data-wb-quote-line]")) {
        set.querySelector(".wb-quote-list").innerHTML = `<span class="wb-empty-list">还没有句子；新增一句试试。</span>`;
      }
      renumberQuotes(set, state.container?.fields[name]?.label || name);
      composeQuotes(name);
    }

    /* 图形化打断图库（Idea A）：上传本地图片、从角色表情包库一键挑选、备注编辑、删除与预览缓存。 */
    function galleryRouteBase() {
      const base = typeof endpoint === "string" ? endpoint.replace(/\/+$/, "") : "";
      return base ? `${base}/group-repeat` : "/astrbot_plugin_private_companion/config/group-repeat";
    }
    function commitRepeatGallery(name, entries, {repaint = true} = {}) {
      if (!state.draft || locked()) return;
      const serialized = serializeRepeatImageGallery(entries);
      state.draft[name] = serialized;
      state.savedState = "";
      state.ok = false;
      const field = mountPoint()?.querySelector?.(`[data-wb-gallery="${name}"] [data-wb-field="${name}"]`);
      if (field) field.value = serialized;
      const row = field?.closest?.(".wb-field");
      if (row) row.classList.toggle("is-dirty", Boolean(state.base && serialized !== state.base[name]));
      if (repaint) paint();
      else syncActionsBar();
    }
    function updateRepeatGalleryLabel(name, index, nextLabel) {
      if (!state.draft || locked()) return;
      const entries = parseRepeatImageGallery(state.draft[name]);
      if (!Number.isInteger(index) || index < 0 || index >= entries.length) return;
      entries[index] = {...entries[index], label: String(nextLabel ?? "").slice(0, 60)};
      commitRepeatGallery(name, entries, {repaint: false});
    }
    async function uploadRepeatGalleryFile(name, file) {
      if (!state.draft || locked() || state.repeatGalleryBusy || !file) return;
      const item = state.container?.fields?.[name];
      const maxItems = item?.listPolicy?.maxItems ?? 10;
      const entries = parseRepeatImageGallery(state.draft[name]);
      if (entries.length >= maxItems) {
        state.repeatGalleryMessage[name] = `最多配置 ${maxItems} 张打断图，请先移除一张。`;
        state.repeatGalleryError[name] = true;
        paint();
        return;
      }
      const allowedMimes = new Set(["image/png", "image/jpeg", "image/jpg", "image/webp", "image/gif"]);
      if (file.type && !allowedMimes.has(String(file.type).toLowerCase())) {
        state.repeatGalleryMessage[name] = "仅支持 PNG、JPG、WebP 或 GIF 图片格式。";
        state.repeatGalleryError[name] = true;
        paint();
        return;
      }
      if (Number(file.size || 0) > 12 * 1024 * 1024) {
        state.repeatGalleryMessage[name] = "单张图片不能超过 12 MiB。";
        state.repeatGalleryError[name] = true;
        paint();
        return;
      }
      state.repeatGalleryBusy = true;
      state.repeatGalleryMessage[name] = "正在上传打断图…";
      state.repeatGalleryError[name] = false;
      paint();
      try {
        const dataUrl = await new Promise((resolve, reject) => {
          if (typeof FileReader !== "function") {
            reject(new Error("当前浏览器不支持读取本地图片文件。"));
            return;
          }
          const reader = new FileReader();
          reader.onload = () => resolve(String(reader.result || ""));
          reader.onerror = () => reject(new Error("读取图片文件失败，请重试。"));
          reader.readAsDataURL(file);
        });
        const roleId = String(window.CompanionProduct?.role?.()?.role_id || "");
        const targetId = String(window.CompanionProduct?.selection?.()?.target_id || "");
        const payload = {data_url: dataUrl, label: ""};
        if (roleId) payload.role_id = roleId;
        if (targetId) payload.target_id = targetId;
        const uploaded = await api("POST", `${galleryRouteBase()}/interrupt-images/upload`, payload);
        if (uploaded?.preview_url && uploaded?.id) {
          state.repeatGalleryPreviews[uploaded.id] = uploaded.preview_url;
        }
        const nextEntries = [...parseRepeatImageGallery(state.draft[name]), {
          id: String(uploaded.id || `upload-${Date.now()}`),
          path: String(uploaded.path || ""),
          source: "upload",
          label: String(uploaded.label || ""),
        }].slice(0, maxItems);
        state.repeatGalleryMessage[name] = "已上传并加入图库，点击下方「保存」后生效。";
        state.repeatGalleryError[name] = false;
        state.repeatGalleryBusy = false;
        commitRepeatGallery(name, nextEntries, {repaint: true});
      } catch (err) {
        state.repeatGalleryBusy = false;
        state.repeatGalleryMessage[name] = err?.reason || err?.message || "图片上传失败，请检查格式与大小后重试。";
        state.repeatGalleryError[name] = true;
        paint();
      }
    }
    async function toggleRepeatStickerPicker(name) {
      if (!state.draft || locked()) return;
      const nextOpen = !Boolean(state.repeatStickerPickerOpen[name]);
      state.repeatStickerPickerOpen[name] = nextOpen;
      if (!nextOpen) {
        paint();
        return;
      }
      const existing = state.repeatStickerState[name];
      if (!existing || (!existing.loaded && !existing.loading)) {
        state.repeatStickerState[name] = {loading: true, loaded: false, items: [], error: ""};
        paint();
        try {
          const roleId = String(window.CompanionProduct?.role?.()?.role_id || "");
          const targetId = String(window.CompanionProduct?.selection?.()?.target_id || "");
          const query = {};
          if (roleId) query.role_id = roleId;
          if (targetId) query.target_id = targetId;
          const res = await api("GET", `${galleryRouteBase()}/sticker-candidates`, null, query);
          const items = Array.isArray(res?.items) ? res.items : [];
          for (const st of items) {
            if (st?.id && st?.preview_url) state.repeatGalleryPreviews[st.id] = st.preview_url;
          }
          state.repeatStickerState[name] = {loading: false, loaded: true, items, error: ""};
        } catch (err) {
          state.repeatStickerState[name] = {
            loading: false, loaded: false, items: [],
            error: err?.reason || err?.message || "读取角色表情包库失败，请稍后重试。",
          };
        }
      }
      paint();
    }
    function pickRepeatStickerCandidate(name, stickerIndex) {
      if (!state.draft || locked()) return;
      const stState = state.repeatStickerState[name];
      const chosen = stState?.items?.[stickerIndex];
      if (!chosen || !chosen.id || !chosen.path) return;
      const item = state.container?.fields?.[name];
      const maxItems = item?.listPolicy?.maxItems ?? 10;
      const entries = parseRepeatImageGallery(state.draft[name]);
      if (entries.length >= maxItems || entries.some(entry => entry.id === chosen.id || entry.path === chosen.path)) {
        return;
      }
      if (chosen.preview_url) state.repeatGalleryPreviews[chosen.id] = chosen.preview_url;
      const nextEntries = [...entries, {
        id: String(chosen.id),
        path: String(chosen.path),
        source: "sticker",
        label: String(chosen.label || "").slice(0, 60),
      }];
      state.repeatGalleryMessage[name] = "已从表情包库加入（不重复上传），点击下方「保存」后生效。";
      state.repeatGalleryError[name] = false;
      commitRepeatGallery(name, nextEntries, {repaint: true});
    }
    async function removeRepeatGalleryItem(name, index) {
      if (!state.draft || locked()) return;
      const entries = parseRepeatImageGallery(state.draft[name]);
      if (!Number.isInteger(index) || index < 0 || index >= entries.length) return;
      const removed = entries[index];
      const nextEntries = entries.filter((_, idx) => idx !== index);
      state.repeatGalleryMessage[name] = removed.source === "sticker"
        ? "已从打断图库移除该表情引用（原表情包不受影响）。"
        : "已从打断图库移除该图片。";
      state.repeatGalleryError[name] = false;
      commitRepeatGallery(name, nextEntries, {repaint: true});
      try {
        const roleId = String(window.CompanionProduct?.role?.()?.role_id || "");
        const targetId = String(window.CompanionProduct?.selection?.()?.target_id || "");
        const payload = {id: removed.id, source: removed.source, path: removed.path};
        if (roleId) payload.role_id = roleId;
        if (targetId) payload.target_id = targetId;
        await api("POST", `${galleryRouteBase()}/interrupt-images/delete`, payload);
      } catch {}
    }

    /* 恢复继承：清掉本层的显式值，让低层重新生效。
       记进 resets_ 以便保存时发 reset_to_inherit，而不是写一份重复值。 */
    function revertField(name) {
      if (!state.status || locked()) return;
      if (presentation === "policy" && resets_.includes(name)) {
        resets_ = resets_.filter(item => item !== name);
        state.notice = "";
        state.bad = false; state.ok = false;
        paint();
        return;
      }
      if (!resets_.includes(name)) resets_.push(name);
      state.draft[name] = state.base[name];
      delete state.ttsFeedback[name];
      state.notice = `${labels[name] || name} 已改为恢复继承；保存后低层配置重新生效。`;
      state.bad = false; state.ok = false;
      paint();
    }

    async function refresh(options = {}) {
      if (unavailable) {
        state.denied = true; state.loading = false; state.notice = unavailable; paint(); return;
      }
      /* 已经有一次读取在途时不再叠加：挂载与显式刷新都会走到这里，
         而重复请求既浪费往返，也会让后到的旧快照覆盖新快照。 */
      if (state.loading || state.busy || (state.pending && state.status)) return;
      const previousBase = state.base;
      const previousDraft = state.draft;
      const previousConflicts = state.conflicts;
      const keepDraft = !options?.discardDraft && dirty();
      const cacheKey = JSON.stringify([endpoint, group, query || null,
        scopeKeyOverride || window.CompanionProduct?.scopeKey?.() || "",
        scopeKeyOverride ? null : window.CompanionProduct?.selection?.() || null]);
      const prefetched = options?.prefetched && typeof options.prefetched === "object" ? options.prefetched : null;
      const cached = prefetched || (options?.allowCache && !options?.force && !keepDraft && !state.pending
        ? readCache(cacheKey) : null);
      const usedCache = Boolean(cached);
      const ticket = ++state.ticket;
      state.loading = true;
      state.notice = state.status ? state.notice : "";
      paint();
      try {
        let payload, retried = false;
        if (cached) {
          payload = cached;
          writeCache(cacheKey, cached);
        }
        for (let retries = 0; !cached; retries += 1) {
          try {
            /* /config multiplexes sections for the page's selected target; without
               this the server would edit the active private profile while the page
               shows a group. Other workbench routes identify their group in the path. */
            const selection = requestSection && endpoint === "/astrbot_plugin_private_companion/config"
              ? (window.CompanionProduct?.selection?.() || {}) : {};
            const targetQuery = selection.target_id
              ? {target_id: selection.target_id, ...(selection.role_id ? {role_id: selection.role_id} : {})} : null;
            const bypassGetCache = Boolean(options?.force || options?.discardDraft || state.stale || options?.allowCache === false);
            /* READ_CACHE already handled local stale-while-revalidate when allowCache=true;
               always pass dedupOnly=true on miss so product.dedupGet never returns a hidden
               15s cached snapshot with usedCache=false and skips background revalidation. */
            const dedupOnlyGet = true;
            payload = await api("GET", endpoint, null,
              targetQuery ? {...(query || {}), ...targetQuery} : (query || undefined),
              {bypassCache: bypassGetCache, dedupOnly: dedupOnlyGet});
            writeCache(cacheKey, payload);
            break;
          } catch (problem) {
            if (ticket !== state.ticket) return;
            const code = problem?.code || (isCode(problem?.message) ? problem.message : "");
            if (code !== "bridge_timeout" || retries >= 2) throw problem;
            retried = true;
            state.notice = `宿主响应超时，自动重试读取（${retries + 1}/2）…`;
            state.bad = false;
            state.denied = false;
            paint();
            await new Promise(resolve => setTimeout(resolve, retries === 0 ? 400 : 1200));
            if (ticket !== state.ticket) return;
          }
        }
        if (ticket !== state.ticket) return;
        /* 配置接口按分区返回 {sections: {name: {...}}}；取本分区那一片。 */
        const value = payload.sections ? payload.sections[group] : payload;
        const settings = value?.[valuesKey];
        const token = value?.[tokenKey];
        if (!settings || typeof settings !== "object"
            || typeof token !== "string" || token.length !== 64) {
          throw error("invalid_response");
        }
        const restriction = statusRestriction?.(value);
        if (restriction) throw error(restriction);
        const nextContainer = buildContainer(value);
        /* 读取侧的令牌名可能与发送侧不同（见 writeTokenKey）。存进 status 时
           统一成 edit_token，后续只读这一个名字；发送时再翻回 writeTokenKey。 */
        if (tokenKey !== "edit_token") value.edit_token = token;
        if (valuesKey !== "settings") value.settings = settings;
        normalizeWordLists(value.settings, nextContainer.fields);
        const changed = state.status && state.status.edit_token !== value.edit_token;
        state.status = value;
        if (value?.repeat_interrupt_previews && typeof value.repeat_interrupt_previews === "object") {
          Object.assign(state.repeatGalleryPreviews, value.repeat_interrupt_previews);
        }
        state.container = nextContainer;
        state.base = {...value.settings};
        state.draft = draftFrom(value.settings, value);
        state.conflicts = {};
        if (keepDraft) {
          for (const [name, draftValue] of Object.entries(previousDraft)) {
            if (draftValue === previousBase[name] && !resets_.includes(name)
                && !Object.hasOwn(previousConflicts, name)) continue;
            const prior = Object.hasOwn(previousConflicts, name)
              ? previousConflicts[name].base : previousBase[name];
            const reset = resets_.includes(name);
            state.draft[name] = reset ? value.settings[name] : draftValue;
            if (!Object.hasOwn(value.settings, name)
                || (value.settings[name] !== prior && (reset || value.settings[name] !== draftValue))) {
              state.conflicts[name] = {base: prior};
            }
          }
        } else {
          resets_ = [];
        }
        state.stale = false;
        let recoveredConflict = false;
        if (!state.pending) {
          const restored = restorePending();
          if (restored) {
            if (recoverConfirmedConflict(restored)) recoveredConflict = true;
            else {
              state.pending = restored;
              state.pendingReason = restored.pending_reason || "";
            }
          }
        }
        state.denied = false; state.bad = false;
        state.restrictionCode = "";
        if (recoveredConflict) {
          state.bad = true;
          state.notice = "上次保存遇到配置版本冲突，服务端没有写入；草稿已恢复，请核对后重新保存。";
        } else if (Object.keys(state.conflicts).length) {
          state.bad = true;
          state.notice = "当前配置已读取，请核对同时修改的设置。";
        } else if (keepDraft) state.notice = dirty()
          ? "已读取最新配置，你的改动已保留，保存后生效。" : "改动已与当前配置一致，无需再次保存。";
        else if (options?.quiet && !dirty()) {
          /* 保存后的补偿读取：基线已经确认过，保留「已保存」提示，
             不要用「已读取最新配置」把它顶掉。 */
        }
        else if (changed) state.notice = "已读取最新配置。";
        else if (retried) state.notice = "";
        state.loading = false;
        paint();
        if (onStatus) onStatus(value);
        if (state.pending) scheduleAutoRecovery(state.pending.operation_key, ticket);
        schedule();
        if (usedCache && !prefetched) {
          setTimeout(() => {
            if (!state.busy && !state.loading && !state.dirty() && !state.pending) {
              void refresh({...options, force: true});
            }
          }, 0);
        }
      } catch (problem) {
        if (ticket !== state.ticket) return;
        /* 读取失败后不能继续把上一份配置当成当前真实状态展示。保留用户尚未
           提交的草稿，但把它标成需要核对；没有未保存改动时连草稿基线一起丢掉，
           下一次成功读取会从服务端重新建立完整合同。 */
        const preserveDraft = dirty();
        state.status = null;
        state.container = null;
        if (!preserveDraft) {
          state.draft = null;
          state.base = null;
          resets_ = [];
        }
        state.stale = preserveDraft;
        state.loading = false;
        state.denied = true; state.bad = true;
        const problemCode = typeof problem?.code === "string" ? problem.code : "";
        state.restrictionCode = problemCode.startsWith("configuration_window_selection_")
          ? problemCode : "";
        state.notice = localized(problem, "暂时无法读取。请重新读取角色状态后重试。");
        paint();
      }
    }

    async function save(retry) {
      const restriction = state.status && statusRestriction?.(state.status);
      if (restriction) {
        state.denied = true; state.restrictionCode = restriction;
        state.notice = localized(error(restriction)); state.bad = false; paint(); return;
      }
      if (state.busy || state.loading || state.denied) return;
       if (!retry) {
         if (state.pending) { state.notice = ""; state.bad = false; paint(); return; }
        if (state.stale) { await refresh(); return; }
        if (Object.keys(state.conflicts).length) {
          state.notice = "请先选择同时修改的设置要保留哪个值。"; state.bad = true; paint(); return;
        }
        const invalidDate = mountPoint()?.querySelector('[data-wb-date-invalid="true"]');
        if (invalidDate) {
          invalidDate.querySelector("[data-wb-date-error]")?.focus?.();
          return;
        }
        const badEntries = Object.entries(state.draft).filter(([name, value]) => {
          const item = state.container.fields[name];
          // 后端允许旧备用列表含重复 ID，编辑其他字段时保留它的原始文本。
          if (item?.input === "tts-fallback-list" && value === state.base[name]) return false;
          return !valid(item, value);
        });
        const badNames = new Set(badEntries.map(([name]) => name));
        const changes = {};
        for (const [name, value] of Object.entries(state.draft)) {
          if (value !== state.base[name]) changes[wireName(name)] = value;
        }
        /* 恢复继承：这些字段要显式告诉后端「清掉本层的值」，
           而不是写一份和继承值相同的副本。 */
        const resets = Object.keys(state.draft).filter(name =>
          resets_.includes(name) && state.draft[name] === state.base[name]).map(wireName);
        const hasValidChanged = allowPartial && (
          resets.length > 0
          || Object.keys(state.draft).some(name => state.draft[name] !== state.base[name] && !badNames.has(name))
        );
        if (badEntries.length && !hasValidChanged) {
          const [firstName, firstValue] = badEntries[0];
          const item = state.container.fields[firstName];
          const message = explainInvalid(item, firstValue);
          state.bad = true; state.partial = false;
          const errorMap = {};
          for (const [name, value] of badEntries) {
            errorMap[name] = explainInvalid(state.container.fields[name], value);
          }
          state.fieldErrors = errorMap;
          /* 提示条画在卡片顶部，而按保存的人通常正停在底部：光写提示等于
             「点了没反应」。所以重绘之后把不合法的字段标出来、跳过去、
             把光标放上去——用户下一步就在那一项上，不用自己找。 */
          state.notice = badEntries.length > 1
            ? `有 ${badEntries.length} 项未通过校验（首项：${message}）。改动已保留，改好标红项就能保存。`
            : `${message}改动还在，改好这一项就能保存。`;
          paint();
          applyFieldErrorsMap(errorMap, {jumpFirst: true});
          return;
        }
        /* 组合约束（如「单批取样条数不能小于最低样本数」）不是单字段范围能表达的，
           由各分区自己声明。返回错误码即拦下，不发请求。 */
        const combined = audit ? audit({...state.draft}) : null;
        if (combined) {
          state.bad = true; state.partial = false;
          state.notice = errors[combined] || "这几项的组合不合法，请调整后再保存。";
          paint();
          return;
        }
        if (!Object.keys(changes).length && !resets.length) {
          state.notice = "设置没有变化。"; state.bad = false; state.partial = false; paint(); return;
        }
        /* 存进 pending 的是**网线名**：重试要逐字节复用原请求，
           而草稿名与网线名可能不同（见 outbound）。 */
        state.pending = {
          ...(requestSection ? {section: group} : {}),
          operation_key: crypto.randomUUID(),
          edit_token: state.status.edit_token,
          changes,
          reset_to_inherit: resets,
          ...(allowPartial ? {allow_partial: true} : {}),
        };
        savePending();
      }
      if (!state.pending) return;
       state.busy = true; state.bad = false; state.ok = false; state.partial = false;
       if (!retry) state.pendingReason = "";
       state.notice = retry ? "正在核对原保存结果…" : "正在保存…";
      paint();
      const request = {...state.pending};
      try {
        const body = {
          operation_key: request.operation_key,
          [writeTokenKey]: request.edit_token,
          changes: request.changes,
          ...(resetKey ? {[resetKey]: request.reset_to_inherit || []} : {}),
          ...(request.allow_partial ? {allow_partial: true} : {}),
          ...(saveLayer ? {layer: saveLayer} : {}),
        };
        /* /config/configure multiplexes groups and requires `section`; the
           reply/expression/memory routes identify their group in the path and
           reject unknown body keys. Keep the discriminator opt-in. */
        if (requestSection) body.section = request.section || requestSection;
        if (requestSection && endpoint === "/astrbot_plugin_private_companion/config") {
          const selection = window.CompanionProduct?.selection?.() || {};
          if (selection.target_id) body.target_id = selection.target_id;
          if (selection.role_id) body.role_id = selection.role_id;
        }
        const result = await api("POST", endpoint + savePath, body);
        const receipt = result.result ?? result;
        if (typeof receipt?.operation_id !== "string" || typeof receipt?.replayed !== "boolean") {
          throw error("invalid_response");
        }
         state.pending = null; state.pendingReason = ""; savePending();
        resets_ = [];
        clearAutoRecovery(request.operation_key);
        /* 保存确认同样按分区包裹，取本分区那一片；缺失时保留原状态。
           读取侧与发送侧的值字段名可以不同（见 valuesKey），这里也要按同一个名字回填，
           否则记忆分区保存成功后快照永远不刷新，下一次保存又会撞版本冲突。 */
        const fresh = result.status?.sections ? result.status.sections[group] : result.status;
        const freshValues = fresh && fresh[valuesKey];
        if (freshValues && typeof freshValues === "object") {
          if (valuesKey !== "settings") fresh.settings = freshValues;
          if (tokenKey !== "edit_token" && typeof fresh[tokenKey] === "string") {
            fresh.edit_token = fresh[tokenKey];
          }
          state.status = fresh;
          state.container = buildContainer(fresh);
          normalizeWordLists(fresh.settings, state.container.fields);
          state.draft = draftFrom(fresh.settings, fresh);
          state.base = {...fresh.settings};
          state.stale = false;
          state.conflicts = {};
          resets_ = [];
          if (onStatus) onStatus(fresh);
        }
        /* 🔴 保存成功后广播「这个分区已落盘」。
         *
         * 为什么必需：本工作台的基线（state.base）只在自己这条保存/读取路径上
         * 更新，而**同样展示这份资料的其他编辑面**（例如「自我 → 角色档案」里
         * 那个由 `CompanionRoleProfileDraft` 打开的整理草稿）各自留着一份
         * 生成时的旧快照。它们的脏判断是「我的草稿 vs 我的旧基线」，
         * 于是主页面明明已经保存，切分区仍然弹「还有未保存的改动」。
         * （情绪 2026-11-02 报障：自我界面保存后切换仍提示未保存。）
         *
         * 只有 profile 这两个分区有对应的外部草稿监听者，所以只在这两处派发；
         * 事件名沿用 role-profile-draft 既有的约定，不另造一套词汇。 */
        const partialSaved = receipt.partial === true
          || (Array.isArray(receipt.skipped_fields) && receipt.skipped_fields.length > 0);
        const savedFields = Array.isArray(receipt.saved_fields) ? receipt.saved_fields : [];
        const skippedFields = Array.isArray(receipt.skipped_fields) ? receipt.skipped_fields : [];
        const backendFieldErrors = Array.isArray(receipt.field_errors) ? receipt.field_errors : [];
        const updatedEvent = {role_profile: "companion:role-profile-updated",
          relationship_profile: "companion:relationship-profile-updated"}[group];
        if (updatedEvent) document.dispatchEvent(new Event(updatedEvent));
        const touchedFields = [
          ...Object.keys(request.changes || {}),
          ...(Array.isArray(request[resetKey]) ? request[resetKey] : []),
          ...savedFields,
        ];
        const voiceChanged = group === "conversation.presentation"
          && touchedFields.some(name => String(name || "").startsWith("voice_"));
        const nextSettingsSnapshot = state.status?.settings
          ? {...state.status.settings, ...(request.changes || {})}
          : {...(request.changes || {})};
        const changeDetail = {
          source: "workbench",
          instanceId: state.instanceId,
          group,
          endpoint,
          layer: saveLayer || state.container?.writeLayer || "",
          changedFields: touchedFields,
          settings: nextSettingsSnapshot,
          editToken: receipt.edit_token || state.status?.edit_token || "",
          voice: voiceChanged,
        };
        if (typeof window.CompanionProduct?.emitConfigChanged === "function") {
          window.CompanionProduct.emitConfigChanged(changeDetail);
        } else {
          clearReadCache();
          window.CompanionProduct?.invalidateGetCache?.();
          try {
            if (typeof window.dispatchEvent === "function") {
              const mk = name => (typeof window.CustomEvent === "function"
                ? new window.CustomEvent(name, {detail: changeDetail})
                : Object.assign(new Event(name), {detail: changeDetail}));
              window.dispatchEvent(mk("companion:config-changed"));
              if (voiceChanged) window.dispatchEvent(mk("companion:voice-config-changed"));
            }
          } catch {}
        }
        state.busy = false;
        if (partialSaved) {
          if (typeof receipt.edit_token === "string" && receipt.edit_token.length === 64 && state.status) {
            state.status = {...state.status, edit_token: receipt.edit_token};
          }
          const nextBase = {...(state.base || {})};
          const skippedSet = new Set(skippedFields);
          const fieldsToAdvance = savedFields.length
            ? savedFields
            : Object.keys(request.changes || {}).filter(name => !skippedSet.has(name));
          for (const fieldName of fieldsToAdvance) {
            if (state.draft && Object.hasOwn(state.draft, fieldName)) {
              nextBase[fieldName] = state.draft[fieldName];
            }
          }
          state.base = nextBase;
          const errorMap = {};
          for (const item of backendFieldErrors) {
            if (item && typeof item.field === "string" && item.field) {
              errorMap[item.field] = formatBackendFieldError(item);
            }
          }
          for (const skippedName of skippedFields) {
            if (skippedName && !errorMap[skippedName]) {
              const fieldMeta = state.container?.fields?.[skippedName];
              errorMap[skippedName] = fieldMeta && state.draft
                ? explainInvalid(fieldMeta, state.draft[skippedName])
                : formatBackendFieldError({field: skippedName});
            }
          }
          state.fieldErrors = errorMap;
          state.partial = true;
          state.ok = false;
          state.bad = false;
          state.savedState = "";
          const savedCount = fieldsToAdvance.length;
          const skippedCount = Object.keys(errorMap).length || skippedFields.length;
          state.notice = receipt.replayed
            ? `原局部保存已确认：已保存 ${savedCount} 项有效资料，另有 ${skippedCount} 项需调整（已标红并保留原输入）。`
            : `已保存 ${savedCount} 项有效资料，另有 ${skippedCount} 项未通过校验（已标红并保留你填写的内容，改好后可再次保存）。`;
          paint();
          applyFieldErrorsMap(errorMap, {jumpFirst: true});
          if (onStatus && state.status) {
            onStatus({...state.status, settings: {...(state.status.settings || {}), ...nextBase}});
          }
        } else {
          state.partial = false;
          state.fieldErrors = {};
          /* 服务端只回执、不回带新快照时（配置总线就是这样），本地基线还是
             保存前的值：底部会继续写「有未保存的改动」，紧接着的补偿读取又会把
             「已保存」覆盖成「改动已与当前配置一致，无需再次保存」——看起来像
             根本没保存。回执已经确认写入的正是这些值，先把基线前移，让成功状态
             立即可见；随后那次读取只负责校准服务端归一化后的值。 */
          if (!freshValues) state.base = {...state.draft};
          if (typeof receipt.edit_token === "string" && receipt.edit_token.length === 64 && state.status) {
            state.status = {...state.status, edit_token: receipt.edit_token};
          }
          /* 幂等重放：勾画两遍，视觉上区分「新写入」与「复用旧请求确认」。 */
          state.savedState = receipt.replayed ? " is-saved is-replayed" : " is-saved";
          state.ok = true;
          state.notice = receipt.replayed
            ? "原保存已确认：这次沿用同一个操作标识，没有重复写入。"
            : "已保存。按该分区的作用范围生效。";
          paint();
          /* 有的分区不回带新快照（记忆分区的保存确认只有操作结果），
             但写入后 edit_token 已经轮换：不重新读一次，下一次保存会拿着旧令牌
             去撞版本冲突。这里补一次读取，让令牌与基线跟上。
             注意要放在 paint() 之后：refresh() 会自己重绘并给出「已读取」提示，
             先读的话保存成功的动效就看不见了。
             quiet：这次读取只校准基线，不该把刚给出的「已保存」换成别的提示。 */
          if (!freshValues) void refresh({quiet: true});
          setTimeout(() => {
            if (state.savedState) { state.savedState = ""; paint(); }
          }, receipt.replayed ? 1800 : 1300);
        }
      } catch (problem) {
        state.busy = false;
        state.bad = true;
        const problemCode = problem?.code || (isCode(problem?.message) ? problem.message : "");
        const conflict = problemCode === "configuration_revision_conflict";
        const fenced = ["supervisor_fenced", "supervisor_generation_conflict"].includes(problemCode);
        /* 明确回绝：服务端已答复「没有写入」，待核对请求到此为止；草稿保留，
           用户改完可以重新保存。只有连接层/宿主内部错误才继续等待核对——
           那两种情况写入可能已经落库，重发会变成第二次写。 */
        const httpStatus = Number(problem?.status || problem?.statusCode || problem?.response?.status || 0);
        const isClient4xx = httpStatus >= 400 && httpStatus < 500;
        const refused = problem.confirmed || conflict || isClient4xx
          || (!!problemCode && !isUncertainCode(problemCode));
        if (refused) {
           state.pending = null; state.pendingReason = ""; savePending();
           clearAutoRecovery(request.operation_key);
           state.stale = conflict || fenced;
           state.partial = false;
           const backendErrors = Array.isArray(problem?.field_errors)
             ? problem.field_errors
             : (Array.isArray(problem?.details?.field_errors) ? problem.details.field_errors : []);
           const errorMap = {};
           for (const item of backendErrors) {
             if (item && typeof item.field === "string" && item.field) {
               errorMap[item.field] = formatBackendFieldError(item);
             }
           }
           state.fieldErrors = errorMap;
           state.notice = conflict
             ? localized(problem, "配置已经更新。草稿已保留，读取新版本后再核对。")
             : Object.keys(errorMap).length
               ? `有 ${Object.keys(errorMap).length} 项未通过校验（首项：${Object.values(errorMap)[0]}）。改动已保留，修正标红项后可重新保存。`
               : refusalNotice(problem, problemCode);
        } else {
           state.pendingReason = localized(problem, "连接没有返回保存确认。");
           state.pending.pending_reason = state.pendingReason.slice(0, 512);
           if (problemCode) state.pending.pending_reason_code = problemCode.slice(0, 80);
           savePending();
           scheduleAutoRecovery(request.operation_key, state.ticket);
           /* 待核对块会展示原因和唯一操作入口；顶部不要再重复一条红色提示。 */
           state.notice = "";
           state.bad = false;
         }
        paint();
        if (refused && Object.keys(state.fieldErrors || {}).length) {
          applyFieldErrorsMap(state.fieldErrors, {jumpFirst: true});
        }
        if (fenced && refused && dirty()) await refresh({force: true});
      }
    }

    /* 自动核对一直失败时，不能把编辑器永久锁在待核对状态。放弃这次请求并
       重新读取：由服务端当前值回答「那次到底写没写」，草稿保留；如果服务端
       值已经变了，refresh 会把它标成冲突让用户逐项选择。 */
    async function abandonPending() {
      if (!state.pending || state.busy || state.loading) return;
      const operationKey = state.pending.operation_key;
      state.pending = null;
      state.pendingReason = "";
      savePending();
      clearAutoRecovery(operationKey);
      state.notice = "已放弃核对这次请求，正在读取服务端当前配置；草稿会保留。";
      state.bad = false; state.ok = false;
      paint();
      await refresh({force: true, allowCache: false});
    }

    function stageFields(changes) {
      const entries = Object.entries(changes);
      if (!entries.length || locked() || !state.draft || state.stale
          || Object.keys(state.conflicts).length) return false;
      if (!entries.every(([name, value]) => {
        const item = state.container?.fields[name];
        return item && (!item.editable.length || item.editable.includes(item.writeLayer || state.container.writeLayer))
          && valid(item, value);
      })) return false;
      const names = Object.keys(changes);
      Object.assign(state.draft, changes);
      resets_ = resets_.filter(name => !names.includes(name));
      state.savedState = "";
      state.notice = "";
      state.bad = false; state.ok = false;
      paint();
      return true;
    }

    async function saveField(name, value) {
      const restriction = state.status && statusRestriction?.(state.status);
      if (restriction) return {state:"unavailable", message:localized(error(restriction))};
      if (state.pending) return {state: "unknown", message: state.pendingReason || state.pending.pending_reason || ""};
      if (state.busy || state.loading || state.denied || !state.status) return {state: "unavailable"};
      if (!state.draft || !state.container?.fields[name]) return {state: "unavailable"};
      if (state.stale || Object.keys(state.conflicts).length) return {state: "conflict", message: state.notice || "配置已更新，请先核对当前版本。"};
      const otherChanges = Object.keys(state.draft).some(field => field !== name && state.draft[field] !== state.base?.[field]);
      if (otherChanges || resets_.length) return {state: "dirty"};
      state.draft[name] = value;
      state.savedState = "";
      state.ok = false;
      state.notice = "";
      state.bad = false;
      if (state.base[name] === value) { paint(); return {state: "unchanged"}; }
      await save();
      if (state.ok) return {state: "saved"};
      if (state.pending) return {state: "unknown", message: state.pendingReason || state.pending.pending_reason || ""};
      if (state.stale || Object.keys(state.conflicts).length) return {state: "conflict", message: state.notice || "配置已更新，请先核对当前版本。"};
      if (state.bad) return {state: "rejected", message: state.notice || "设置未通过校验。"};
      return {state: "unchanged", message: state.notice || "设置没有变化。"};
    }

    function schedule() {
      stop();
      if (!pollMs || !state.status || document.hidden) return;
      state.timer = setTimeout(() => {
        if (!state.busy && !state.loading && !state.dirty()) void refresh({force:true});
        else schedule();
      }, pollMs);
    }
    function stop() { clearTimeout(state.timer); state.timer = null; }

    const onConfigTierChanged = () => {
      if (state.status && mountPoint()?.isConnected !== false) paint();
    };
    const onExternalConfigChanged = event => {
      const detail = event?.detail && typeof event.detail === "object" ? event.detail : {};
      if (detail.source === "workbench" && detail.instanceId === state.instanceId) return;
      const matchesGroup = !detail.group
        || detail.group === group
        || (detail.voice === true && group === "conversation.presentation");
      if (!matchesGroup) return;
      clearReadCache(group);
      if (mountPoint()?.isConnected === false) return;
      if (state.busy || state.loading || state.pending || dirty()) return;
      if (detail.settings && typeof detail.settings === "object" && state.status?.settings && detail.group === group) {
        const merged = {...state.status.settings, ...detail.settings};
        state.status = {
          ...state.status,
          settings: merged,
          ...(typeof detail.editToken === "string" && detail.editToken ? {edit_token: detail.editToken} : {}),
        };
        if (state.base) state.base = {...state.base, ...detail.settings};
        if (state.draft) state.draft = draftFrom(merged, state.status);
        if (onStatus) onStatus(state.status);
        paint();
      }
      void refresh({force: true, allowCache: false, quiet: true});
    };

    function mount() {
      /* 登记在上面的两个提前返回之前：宿主判断「有没有未保存改动」时，
         一个正在显示「未连接」提示的实例不该被漏掉（它的草稿可能还在）。 */
      registerInstance(handle);
      bind();
      window.addEventListener("companion:catalogs-updated", refreshCatalogs);
      window.addEventListener("companion:config-tier-changed", onConfigTierChanged);
      window.addEventListener("companion:config-changed", onExternalConfigChanged);
      window.addEventListener("companion:voice-config-changed", onExternalConfigChanged);
      if (!window.CompanionProduct?.hosted?.()) {
        const root = mountPoint();
        if (root) root.innerHTML = `<p class="wb-notice">${icon("info")}`
          + `<span>请从已登录的 AstrBot 管理界面打开陪伴小屋，连接 V2 运行实例后调整这些设置。</span></p>`;
        return;
      }
      if (unavailable) { void refresh(); return; }
      if (typeof endpoint !== "string" || !endpoint.startsWith(PREFIX)) {
        const root = mountPoint();
        if (root) root.innerHTML = `<p class="wb-notice is-error">${icon("alert-circle")}`
          + `<span>当前对象没有可用的配置工作区。请先选择已初始化的私聊对象和角色。</span></p>`;
        return;
      }
      if (typeof prefetch === "function") {
        Promise.resolve().then(prefetch).then(payload => {
          const mounted = mountPoint();
          if (mounted && mounted.isConnected !== false) void refresh({prefetched: payload});
        }).catch(() => { void refresh({allowCache:true}); });
      } else {
        void refresh({allowCache:true});
      }
    }

    /* 宿主页面每次 render() 会整块重写 innerHTML，把本工作台的 DOM 一起冲掉。
       实例仍活着（status/draft 都在），所以只需要重新绑定并重绘——
       不重复读取，避免切换区域产生多余往返。
       endpoint 变了（换了对象或角色）才需要真正重挂。 */
    function attach() {
      registerInstance(handle);
      bind();
      paint();
    }

    function unmount() {
      forgetInstance(handle);
      state.ticket++;
      stop();
      if (autoRecoveryTimer !== null) clearTimeout(autoRecoveryTimer);
      autoRecoveryTimer = null;
      autoRecoveryKey = "";
      unbind();
      window.removeEventListener("companion:catalogs-updated", refreshCatalogs);
      window.removeEventListener("companion:config-tier-changed", onConfigTierChanged);
      window.removeEventListener("companion:config-changed", onExternalConfigChanged);
      window.removeEventListener("companion:voice-config-changed", onExternalConfigChanged);
       state.status = null; state.container = null; state.draft = null; state.base = null;
       state.pendingReason = "";
      state.busy = false; state.loading = false; state.notice = ""; state.bad = false;
      state.ok = false; state.savedState = ""; state.drawRails = true;
      state.stale = false; state.conflicts = {};
      state.visibleGroupIds = null;
      state.navigationLimit = navigationLimit;
      state.collapsibleOpen = {};
      resets_ = [];
      emitState();
    }

    function changedFields() {
      return [...new Set([...Object.keys(state.draft || {}), ...Object.keys(state.conflicts)])]
        .filter(name => state.draft[name] !== state.base?.[name] || Object.hasOwn(state.conflicts, name)
        || resets_.includes(name)).map(name => (state.container?.fields[name]?.label || labels[name] || name)
          + (resets_.includes(name) ? '（恢复继承）' : ''));
    }

    async function saveBeforeLeave() {
      if (state.busy || state.loading) return {error: '这项配置正在处理，请稍后再保存。'};
      /* 有待核对请求时，「保存并切换」必须真的用原请求去核对——原来直接
         回一句「请回到这项配置」，而弹窗本身就把人挡在离开动作前，等于没有
         出路。核对成功就继续切换；仍然未知才把原因带回弹窗。 */
      if (state.pending) {
        await save(true);
      } else {
        await save(false);
        /* 新保存的结果没回来时，自动核对也等不及；这里立即沿用同一请求核对一次。 */
        if (state.pending) await save(true);
      }
      return !dirty() && !state.pending ? true
        : {error: state.notice || state.pendingReason || '保存尚未确认，改动已保留，请回到配置中检查。'};
    }

    function discard() {
      if (state.busy) return {error: '正在保存，请等待保存结果后再切换。'};
      state.draft = state.base ? draftFrom(state.base, state.status) : null;
      resets_ = [];
      state.conflicts = {}; state.stale = false;
      /* 用户明确选择放弃时，待核对请求也一起结束：不再让它在下次挂载时
         重新把编辑器锁住；下一次读取会用服务端的当前值回答「到底写没写」，
         服务端已经把值写进去的话会直接出现在基线上。 */
      if (state.pending) clearAutoRecovery(state.pending.operation_key);
      state.pending = null;
      state.pendingReason = "";
      savePending();
      state.notice = ''; state.bad = false;
      paint();
      return true;
    }

    async function resetWindowOverrides(fields = null) {
      if (!resetWindowPath || state.busy || state.loading || state.denied || state.pending || !state.status) return;
      const targetFields = Array.isArray(fields) && fields.length ? fields : null;
      const ticket = state.ticket;
      state.busy = true;
      state.bad = false;
      state.ok = false;
      state.notice = targetFields ? "正在恢复跟随角色默认…" : "正在清除当前会话覆盖…";
      paint();
      try {
        const body = {
          operation_key: crypto.randomUUID(),
          ...(requestSection ? {section: requestSection} : {}),
          ...(targetFields ? {fields: targetFields.map(wireName)} : {}),
          ...(saveLayer ? {layer: saveLayer} : {}),
        };
        const result = await api("POST", endpoint + resetWindowPath, body);
        if (ticket !== state.ticket) return;
        const fresh = result.status?.sections ? result.status.sections[group] : result.status;
        const freshValues = fresh && fresh[valuesKey];
        if (freshValues && typeof freshValues === "object") {
          if (valuesKey !== "settings") fresh.settings = freshValues;
          if (tokenKey !== "edit_token" && typeof fresh[tokenKey] === "string") {
            fresh.edit_token = fresh[tokenKey];
          }
          const nextContainer = buildContainer(fresh);
          normalizeWordLists(fresh.settings, nextContainer.fields);
          state.status = fresh;
          state.container = nextContainer;
          state.base = {...fresh.settings};
          state.draft = draftFrom(fresh.settings, fresh);
          state.conflicts = {};
          state.ttsFeedback = {};
          state.stale = false;
          resets_ = targetFields ? resets_.filter(name => !targetFields.includes(name)) : [];
          if (onStatus) onStatus(fresh);
        }
        const resetFields = Array.isArray(result.reset_fields) ? result.reset_fields : (targetFields || []);
        const voiceReset = group === "conversation.presentation"
          && (!targetFields || resetFields.some(name => String(name || "").startsWith("voice_")));
        const resetDetail = {
          source: "workbench",
          instanceId: state.instanceId,
          group,
          endpoint,
          layer: state.container?.writeLayer || "window",
          changedFields: resetFields,
          editToken: state.status?.edit_token || "",
          voice: voiceReset,
        };
        if (typeof window.CompanionProduct?.emitConfigChanged === "function") {
          window.CompanionProduct.emitConfigChanged(resetDetail);
        } else {
          clearReadCache();
          window.CompanionProduct?.invalidateGetCache?.();
          try {
            if (typeof window.dispatchEvent === "function") {
              const mk = name => (typeof window.CustomEvent === "function"
                ? new window.CustomEvent(name, {detail: resetDetail})
                : Object.assign(new Event(name), {detail: resetDetail}));
              window.dispatchEvent(mk("companion:config-changed"));
              if (voiceReset) window.dispatchEvent(mk("companion:voice-config-changed"));
            }
          } catch {}
        }
        state.busy = false;
        state.ok = true;
        const resetCount = Array.isArray(result.reset_fields) ? result.reset_fields.length : 0;
        if (targetFields && targetFields.length === 1) {
          const fieldLabel = labels[targetFields[0]] || targetFields[0];
          state.notice = `「${fieldLabel}」已恢复跟随角色默认。`;
        } else {
          state.notice = resetCount
            ? `已清除 ${resetCount} 项会话覆盖并恢复跟随角色默认。`
            : "当前会话已与角色通用默认一致。";
        }
        paint();
        if (!freshValues) void refresh({quiet: true, force: true});
      } catch (problem) {
        if (ticket !== state.ticket) return;
        state.busy = false;
        state.bad = true;
        state.notice = localized(problem, "恢复跟随角色失败，请刷新核对后重试。");
        paint();
      }
    }

    function refreshFieldNotes() {
      const root = mountPoint();
      if (!root || !state.container || !state.draft) return;
      for (const [name, item] of Object.entries(state.container.fields || {})) {
        if (typeof item.note !== "function") continue;
        const slot = root.querySelector?.(`[data-wb-field-note="${name}"]`);
        if (slot) {
          slot.innerHTML = item.note(state.draft[name], state) || "";
          hydrateLucide(slot);
        }
      }
    }

    function openCollapsibleGroup(groupId) {
      const id = String(groupId || "").trim();
      if (!id) return false;
      state.collapsibleOpen ||= {};
      const ownsGroup = Boolean(
        state.container?.groups?.some(group => String(group.id || "") === id)
        || (Array.isArray(sections) && sections.some(group => String(group.id || "") === id))
      );
      const root = mountPoint();
      const safeId = globalThis.CSS?.escape?.(id) || id.replace(/["\\]/g, "\\$&");
      const details = root?.querySelector?.(`details[data-wb-group="${safeId}"]`) || null;
      if (!ownsGroup && !details) return false;
      state.collapsibleOpen[id] = true;
      if (details) details.open = true;
      return true;
    }

    /* 句柄不能叫 api：同一作用域里已有一个 async function api（桥调用）。 */
    const handle = {group, title, mount, attach, unmount, refresh, refreshFieldNotes, state, save, saveField, stageFields, resetWindowOverrides, stop,
      start: schedule, selectSection, setVisibleGroups, openCollapsibleGroup, dirty, changedFields, saveBeforeLeave, discard,
      mountPoint,
      connected: () => { const root = mountPoint(); return !!root && root.isConnected !== false; }};
    return handle;
  }

  function openCollapsibleGroup(groupId, scopeNode = null) {
    const id = String(groupId || "").trim();
    if (!id) return false;
    let opened = false;
    for (const entry of LIVE) {
      try {
        if (scopeNode) {
          const host = entry.mountPoint?.();
          const matchesScope = !host
            || host === scopeNode
            || (typeof host.contains === "function" && host.contains(scopeNode))
            || (typeof scopeNode.contains === "function" && scopeNode.contains(host));
          if (!matchesScope) continue;
        }
        if (entry.openCollapsibleGroup?.(id)) opened = true;
      } catch {}
    }
    if (!opened && scopeNode) {
      for (const entry of LIVE) {
        try {
          if (entry.openCollapsibleGroup?.(id)) opened = true;
        } catch {}
      }
    }
    return opened;
  }

  return {create, openCollapsibleGroup, invalidateCache: clearReadCache, dismissScopeHints, scopeHintMarkup, scopeHintClick, scopeHintKeydown, scopeHintReset, scopeObjectForEndpoint, saveScopeLabel, errors, LAYER_LABELS, contract, valid, toDisplay, fromDisplay, choiceText,
    /* 来源清单的点击裁决是纯函数，事件处理器与测试共用它，避免界面与写回值各算一套。 */
    resolveSourceToggle,
    /* 词条解析也对外：配置覆盖自检要拿它验证注册默认值读得懂，避免审计脚本
       再写一份解析规则、和页面一起写错。 */
    parseStringList,
    /* 有草稿没保存的实例清单（含分区标题，用于提示语）。 */
    dirtyEditors: () => [...LIVE].flatMap(entry => {
      try {
        if (!entry.connected()) { entry.unmount(); return []; }
        return entry.dirty() ? [{group: entry.group, title: entry.title || entry.group,
          fields: entry.changedFields(), save: entry.saveBeforeLeave, discard: entry.discard}] : [];
      } catch { return []; }
    })};
})();

