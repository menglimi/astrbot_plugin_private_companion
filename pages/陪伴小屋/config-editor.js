/* 配置工作台的薄适配层。
   本文件此前自带整套字段渲染、草稿存储与幂等重试；这些现在归
   workbench-page.js 统一负责。这里只保留「分区 → 标题/说明/字段顺序/文案」
   的声明，以及各分区的错误映射。

   保留 create(kinds, rootProvider) 签名，app.js 的 mountConfigEditor 无需改动。 */
"use strict";
window.CompanionConfigEditors = (() => {
  const PREFIX = "/astrbot_plugin_private_companion/";

  /* 前端选择器只展示当前规范值；历史版本写进数据库的别名仍在极少数窗口里，
     读回时必须先归一，否则 valid() 会把它们判成非法，用户改别的字段也存不进去。
     这两张表与后端 rest_gate.MODE_ALIASES / proactive.configuration.INTENSITY_ALIASES
     保持一致；新增别名时两边一起改。 */
  const REST_REPLY_MODE_ALIASES = Object.freeze({
    model: "llm", "模型": "llm", llm_judge: "llm", "llm-judge": "llm",
  });
  const PROACTIVE_INTENSITY_ALIASES = Object.freeze({
    "": "custom", manual: "custom", none: "custom", default: "custom", standard: "balanced",
    active: "high_private", private: "high_private", group: "high_group",
    online: "live", "直播": "live", "高频": "live",
  });
  const normalizedChoice = (value, aliases) => {
    const text = String(value ?? "").trim().toLowerCase();
    return Object.hasOwn(aliases, text) ? aliases[text] : value;
  };
  const normalizeLifeDraft = draft => {
    draft.rest_reply_mode = normalizedChoice(draft.rest_reply_mode, REST_REPLY_MODE_ALIASES);
  };
  const normalizeContactDraft = draft => {
    draft.proactive_intensity_preset = normalizedChoice(
      draft.proactive_intensity_preset, PROACTIVE_INTENSITY_ALIASES);
  };

  /* 主动联系支持四层历史数据；公共入口只编辑全局默认，个人覆盖在私聊用户页。
     174 个字段平铺成一张卡没法用，所以按「一条链一段」拆成 24 段：
     总闸 → 节奏与额度 → 强度与连发 → 免打扰 → 重复抑制 → 开口判定，
     然后是三类契机，最后是各契机自己的触发源（问候、三餐、纪念日、天气、资讯、
     网络探索、自关联、余额、屏幕、语音与戳戳、约定、生成上下文）。
     段落 help 说的是「关掉哪一项时下面哪些项不再起作用」，不是功能简介。

     15 类契机的 45 个字段（开关 / 权重 / 暂缓）由下面这张表生成：45 个字段名
     手写一遍，漏一个不会有任何报错——内核把没声明的字段悄悄附到最后一段，
     缺标签只会让界面露出英文短名。 */
  const CONTACT_PURPOSES = [
    ["bond", "affection", "想念与亲近"], ["bond", "care", "情绪关怀"],
    ["bond", "play", "轻松互动"], ["bond", "repair", "关系修复"], ["bond", "chat", "日常话题"],
    ["daily", "greeting", "问候与纪念"], ["daily", "followup", "接回旧话题"],
    ["daily", "invitation", "共同活动邀请"], ["daily", "reminder", "约定与提醒"],
    ["daily", "meal", "饭点话题"],
    ["share", "life", "分享自己的生活"], ["share", "creation", "作品与阅读"],
    ["share", "news", "外部资讯"], ["share", "environment", "环境与状态变化"],
    ["share", "screen", "已授权屏幕观察"],
  ];
  /* 一段里的顺序是「一个契机的三个控件挨在一起」，不是按控件类型分组：
     调「饭点话题」的人不该在三个段落之间来回找。 */
  const purposeFields = bucket => CONTACT_PURPOSES.filter(([group]) => group === bucket)
    .flatMap(([, name]) => [
      name + ".enabled", name + ".weight", name + ".pause_until",
      name + ".guidance_mode", name + ".guidance_prompt",
    ]);
  const purposeLabels = (suffix, text) => Object.fromEntries(CONTACT_PURPOSES
    .map(([, name, label]) => [name + "." + suffix, label + " · " + text]));
  const CONTACT_PAUSE_FIELDS = ["pause_until",
    ...CONTACT_PURPOSES.map(([, name]) => name + ".pause_until")];
  const CONTACT_SECTIONS = [
    {id: "master", title: "总开关与补充偏好",
     help: "总闸关闭时下面各类契机都不会开口；补充偏好只是写进提示词的材料，不改变权限、频率或去重。",
     fields: ["enabled", "automatic_enabled", "note"]},
    {id: "rhythm", title: "开口节奏与每日额度",
     help: "每日实际联系额度按当前私聊窗口统计，并在免打扰时区的本地午夜刷新。模型调用单独统计，不占用联系额度；模型跳过不计实际联系，待回执发送暂时占用联系额度。",
     fields: ["interval_seconds", "idle_seconds", "max_contacts_24h",
              "unanswered_slowdown_start", "unanswered_pause_after",
              "unanswered_max_interval_multiplier"]},
    {id: "freshness", title: "素材与关系线索时效",
     help: "只约束角色活动、日记、近期私聊素材和旧式关系线索的新鲜度；主动跟进与未完话头不受这项时效限制，日程、天气和预警按来源自己的有效时间处理。",
     fields: ["event_max_age_seconds"]},
    {id: "intensity", title: "强度档位与连发",
     help: "档位只缩放间隔与安静门槛、给一个长度提示，不放宽任何额度、权限或投递规则；连发只接着一条普通话题继续。",
     fields: ["proactive_intensity_preset", "proactive_intensity_body_chars", "enable_proactive_burst",
              "proactive_burst_max_messages", "proactive_burst_gap_min_seconds",
              "proactive_burst_gap_max_seconds", "proactive_hour_activity_enabled",
              "proactive_hour_activity_curve", "proactive_closing_grace_minutes",
              "proactive_closing_contacts_threshold", "proactive_share_probability"]},
    {id: "quiet", title: "免打扰、跨平台防打扰与临时暂停",
     help: "全局暂停与个人暂停取较晚的结束时间；跨平台活跃防打扰默认只在「关联用户」同人账号间生效，已登记的日程继续执行。",
     fields: ["quiet_enabled", "quiet_start", "quiet_end", "quiet_timezone",
              "cross_platform_quiet_scope", "cross_platform_quiet_seconds", "pause_until"]},
    {id: "dedup", title: "重复与抑制",
     help: "关闭总闸后不再做任何内容去重；这里管理最近回复与已发同类内容的窗口。",
     fields: ["dedup_enabled", "dedup_last_message_enabled", "dedup_last_message_window_minutes",
              "dedup_sent_window_minutes", "dedup_min_shared_tokens",
              "dedup_min_overlap_ratio", "dedup_policies"]},
    {id: "judgement", title: "开口判定、人格复核与缓存共享",
     help: "缓存共享默认关闭；开启后主动起草与人格复核共享纯净稳定角色前缀及规范化的近期多轮对话，同时完整保留全部上下文素材。人格复核仍在草稿发出前执行。",
     fields: ["cache_sharing_proactive", "cache_sharing_history_turns",
              "silence_min_confidence", "silence_feedback_penalty",
              "enable_llm_proactive_persona_judge", "proactive_persona_judge_threshold",
              "proactive_persona_judge_cache_minutes",
              "proactive_persona_judge_exempt_purposes"]},
    {id: "bond", title: "契机：情感与陪伴",
     help: "每一类都可以单独关闭、调权重、临时暂缓；权重只在多个合适话题之间做选择，不改变频率、额度或权限。",
     fields: purposeFields("bond")},
    {id: "daily", title: "契机：日常与约定",
     help: "问候、接回旧话题、共同活动、约定与饭点：这些契机依赖日程与已登记的约定，权重同样只在候选之间做选择。",
     fields: purposeFields("daily")},
    {id: "followup", title: "接回旧话题时机",
     help: "只在上一条主动消息已确认送达、之后没有新输入且原话仍有效时接回；等待时间从已送达的记录计算，开放后只保留一个调度窗口。",
     fields: ["contact_followup_after_minutes", "contact_followup_cooldown_minutes"]},
    {id: "share", title: "契机：分享与外部",
     help: "分享自己的生活与作品、外部资讯、环境变化与屏幕观察：外部来源还要各自打开下面触发源里的总闸，这里只决定这一类契机是否参与。",
     fields: purposeFields("share")},
    {id: "greeting", title: "问候与失眠夜",
     help: "三个问候窗口按免打扰时区解释，必须在当天内结束；还可按需补充自定义轻碰面时段；深夜开口另有总闸与每日次数，默认关闭。",
     fields: ["enable_daily_greetings", "greeting_morning_window", "greeting_noon_window",
              "greeting_evening_window", "custom_anchor_windows", "greeting_idle_minutes", "allow_insomnia_night_message",
              "insomnia_night_start", "insomnia_night_end", "insomnia_night_daily_limit",
              "insomnia_require_sleep_state"]},
    {id: "morning", title: "起床与晨间确认",
     help: "按角色的历史作息预测起床窗口；先问候角色自己，再在有可靠清醒迹象且未收到新输入时最多提醒一次。",
     fields: ["morning_chain_enabled", "morning_role_greeting_enabled", "morning_nudge_enabled",
              "routine_learning_enabled", "wake_require_device_evidence", "wake_morning_start",
              "wake_morning_end", "morning_nudge_delay_minutes", "morning_nudge_max_attempts",
              "routine_window_days", "wake_contact_window_minutes", "wake_contact_min_confidence",
              "wake_contact_max_daily", "morning_wake_confidence_floor"]},
    {id: "meal", title: "饭点话题",
     help: "不是每日三餐打卡：两个时刻只是角色自己的生活节奏参考，系统会在附近小幅浮动，并按当天语境在跳过、单时段或双时段中选择；不会因为到了饭点就默认询问对方吃没吃。",
     fields: ["meal_checkin_enabled", "meal_lunch_time", "meal_dinner_time",
              "meal_care_followup_minutes"]},
    {id: "date", title: "生日与纪念日",
     help: "角色生日从人物设定读取，当前私聊对象的生日或纪念日从关系与权限资料读取；每日反思还会从双方有明确原话证据的重要互动中自动记下互动纪念日，可在聊天中用「陪伴 日期列表」查看或删除。固定公历节日由系统提供，这里不再需要填写日期清单，提前天数只决定多早开始留意。",
     fields: ["date_checkin_enabled", "date_checkin_time", "date_event_window_minutes",
              "important_date_lookahead_days"]},
    {id: "weather", title: "天气与预警",
     help: "定时问候与突变联系是两条独立链路；天气问候、突变与官方预警共用天气去重窗口。数据源与和风凭据在感知页配置。",
     fields: ["weather_checkin_enabled", "weather_checkin_time", "weather_event_window_minutes", "weather_change_enabled",
              "weather_sample_minutes", "dedup_weather_window_minutes", "official_weather_alert_enabled",
              "official_alert_poll_minutes", "official_alert_min_severity"]},
    {id: "news", title: "外部资讯源",
     help: "三个来源总闸与来源类型配合：搜索走网络探索、热榜走每日热榜、其余走分享新闻；"
           + "类型与 UID / 地址必须匹配，否则保存会被拒绝。",
     fields: ["news_share_enabled", "news_source_kind", "news_source_uid", "news_source_url",
              "news_check_interval_minutes", "news_daily_hot_read_enabled", "news_hot_sources",
              "news_hot_result_count"]},
    {id: "web", title: "网络探索",
     help: "启用后会按近期生日、纪念日、日程和关注方向生成探索目标；每轮只研究一个目标，结果先存研究笔记，生日等惊喜目标不会直接说破。最短间隔限制的是探索频率；私聊发送「陪伴 探索笔记」查看最近结果。",
     fields: ["web_exploration_enabled", "web_exploration_interests",
              "web_exploration_min_interval_hours", "web_exploration_result_count"]},
    {id: "selflink", title: "外部事件与自身经历关联",
     help: "允许角色把外部事件与自己的经历联系起来说；权重影响它与其他候选的竞争，冷却时间避免同一件事被反复关联。",
     fields: ["external_event_self_link_enabled", "external_event_self_link_weight",
              "external_event_self_link_cooldown_hours"]},
    {id: "balance", title: "余额感知",
     help: "这里说的是 Bot 所用服务的经费状态，不是对方的账户余额；阈值同时按绝对值和百分比判断，两者取更保守的一条。",
     fields: ["balance_awareness_enabled", "balance_include_amount_in_message",
              "balance_currency_label", "balance_low_threshold", "balance_critical_threshold",
              "balance_low_percent_threshold", "balance_critical_percent_threshold",
              "balance_check_interval_minutes", "balance_message_cooldown_hours"]},
    {id: "screen", title: "屏幕观察",
     help: "屏幕观察是原生设备调用，可能被设备侧拒绝；观察、晚安后看一眼、未回应补看三条链路各有自己的开关与间隔。",
     fields: ["screen_glance_enabled", "screen_glance_daily_limit", "screen_glance_cooldown_minutes",
              "screen_glance_goodnight_enabled", "screen_glance_goodnight_delay_minutes",
              "screen_glance_followup_enabled", "screen_glance_followup_after_minutes",
              "screen_glance_followup_cooldown_minutes"]},
    {id: "action", title: "语音与戳一戳",
     help: "语音与戳一戳是两种平台动作，都需要对应能力可用；这里限制的是「主动做」的次数，不影响回复里的表达。",
     fields: ["voice_action_enabled", "voice_action_max_chars", "voice_action_cooldown_minutes",
              "poke_action_enabled", "poke_action_daily_limit", "poke_action_cooldown_minutes"]},
    {id: "appointment", title: "约定与提醒时机",
     help: "约定来自日程里对方已接受、尚未开始的条目；开启自然人格开口提醒后，私聊定时提醒会按角色人格自然开口，并可按设定间隔与次数对未回复提醒温和追催。",
     fields: ["appointment_lead_minutes", "appointment_lag_minutes",
              "appointment_pre_silence_minutes",
              "reminder_persona_voice_enabled", "reminder_followup_enabled",
              "reminder_followup_interval_minutes", "reminder_followup_max_count"]},
    {id: "context", title: "生成上下文",
     help: "影响主动消息的起草协议、表达风格、防单调节奏辅助、单/两阶段生成方式、起草时能看到多少历史与说话风格补充；不改动权限、频率或投递规则。",
     fields: ["compose_protocol", "proactive_expression_style", "proactive_cadence_engine",
              "generation_mode",
              "generation_history_limit", "history_max_chars",
              "planning_history_material_limit", "writing_history_material_limit",
              "style_prompt"]},
    {id: "prompts", title: "主动表达模板",
     fields: ["expression_prompt", "news_sharing_prompt", "length_prompt", "news_length_prompt"]},
  ];
  /* 注册表只给 kind 与数值范围：HH:MM、HH:MM-HH:MM、IANA 时区、暂停时间点、
     24 小时曲线与三个逗号清单的形状都要由页面兜住，否则值会走到后端才被拒
     （后端拒绝时只回一个 invalid_contact_preference）。 */
  const CONTACT_CLOCKS = ["quiet_start", "quiet_end", "meal_lunch_time", "meal_dinner_time",
    "weather_checkin_time", "date_checkin_time", "insomnia_night_start", "insomnia_night_end"];
  const CONTACT_WINDOWS = ["greeting_morning_window", "greeting_noon_window", "greeting_evening_window"];
  const CONTACT_DEDUP_ROUTES = ["semantic", "content_fingerprint", "life_event", "event_revision",
    "event_anchor", "conversation_anchor", "daily_slot"];
  const CONTACT_HOT_SOURCES = ["weibo", "hackernews"];
  const CONTACT_SOURCE_KINDS = ["host", "disabled", "bilibili", "rss", "json", "search", "hot"];
  const CONTACT_INSTANT = /(Z|[+-]\d{2}:\d{2})$/;
  const contactWords = (value, pattern) => String(value).toLowerCase()
    .split(pattern).map(part => part.trim()).filter(Boolean);

  /* QQ 空间的七个主题。字段名、标签与场景目录都要与后端
     companion_v2/qzone/topics.py 的 TOPIC_SPECS 逐字对应：
     字段名错一个，注册表里那一项就没有控件（审计会报，页面会静默少一项）；
     场景目录错一个，保存时会被后端整组拒掉，却只说一句「设置不合法」。 */
  const QZONE_TOPIC_SECTIONS = [
    {prefix: "life_documentary", title: "生活纪实类", scenes: ["conversation", "role_activity", "date_marker"]},
    {prefix: "emotion_reflection", title: "情绪感悟类", scenes: ["conversation", "relationship", "free_expression"]},
    {prefix: "interest_hobby", title: "兴趣爱好类", scenes: ["conversation", "external_material", "role_activity"]},
    {prefix: "opinion_hot", title: "观点/热点类", scenes: ["external_material", "conversation"]},
    {prefix: "help_interaction", title: "求助/互动类",
     scenes: ["conversation", "agenda", "external_material", "relationship"]},
    {prefix: "ritual_memory", title: "仪式纪念类", scenes: ["date_marker", "relationship", "conversation"]},
    {prefix: "meaningless_status", title: "无意义水动态",
     scenes: ["free_expression", "conversation", "role_activity"]},
  ];
  /* 场景 id 的中文名，供 help 里写「可选值」用；与后端 topics.py 的 SCENES 一致。 */
  const QZONE_SCENES = {conversation: "对话", external_material: "外部资讯或材料", agenda: "日程与待办",
    role_activity: "角色活动与记录", relationship: "关系与互动", date_marker: "日期与纪念节点",
    free_expression: "自由表达"};
  const qzoneSceneWords = names => names.map(name => `${name}（${QZONE_SCENES[name]}）`).join("、");

  const QZONE_SECTIONS = [
    {id: "switches", title: "状态与动作",
     help: "关闭总闸时下面所有项都不起作用：不再发任何空间请求，也不再为它花模型额度。",
     fields: ["enabled", "like_enabled", "comment_enabled", "publish_enabled",
              "qzone_gate_engine", "auto_feed_enabled", "auto_feed_interval_minutes",
              "feed_recent_posts", "comment_recent_posts", "owner_uin"]},
    {id: "throttle", title: "发布节流",
     help: "总闸与「允许在空间发说说」都打开后才生效。这几项限制的是频率与条数，不放宽任何一项能力开关。",
     fields: ["action_min_interval_minutes", "max_actions_per_tick", "daily_limits_enabled", "publish_max_daily"]},
    {id: "life", title: "生活说说",
     help: "角色从日记和实际活动中挑选可以公开的生活片段。素材通过判断后才起草，发布时还会检查授权、间隔和每日上限。",
     fields: ["life_publish_enabled", "life_publish_active_hours", "life_publish_probability",
              "life_publish_min_interval_hours", "life_publish_max_daily", "life_publish_retry_minutes",
              "life_publish_review_enabled", "life_publish_respect_sleep", "life_publish_diary_lookback_days",
              "life_publish_style_preset", "life_publish_length_rhythm",
              "life_publish_allow_photo_only", "life_publish_image_route", "life_publish_style_prompt"]},
    {id: "topics", title: "主题判定",
     help: "一条说说在写出正文之前必须先定主题与场景：这里决定谁来定、要不要人工确认，以及给模型的补充指引。",
     fields: ["topic_auto_enabled", "topic_require_confirmation", "topic_prompt_guidance"]},
    ...QZONE_TOPIC_SECTIONS.map(topic => ({
      id: topic.prefix,
      title: topic.title,
      help: `${topic.title}的发布条件：允许的场景只有 ${qzoneSceneWords(topic.scenes)}；关掉启用后这个主题一条都不发，其他主题不受影响。`,
      fields: [`${topic.prefix}_enabled`, `${topic.prefix}_scenes`, `${topic.prefix}_min_confidence`,
               `${topic.prefix}_daily_max`, `${topic.prefix}_cooldown_minutes`],
    })),
  ];
  /* 每个主题的 helps 里那串「可选值」是各主题自己的那一份，所以逐主题拼；
     共用一句示例会把「只能用该主题自己的场景」说成另一个主题的场景。 */
  const DEFAULT_QZONE_IMAGE_ROUTES = Object.freeze({"": "跟随全局生图队列"});
  function imageRouteCatalogFromOutput(data) {
    const entries = {...DEFAULT_QZONE_IMAGE_ROUTES};
    const settings = data?.settings && typeof data.settings === "object" ? data.settings : null;
    if (!settings) return entries;
    const nai = data?.nai && typeof data.nai === "object" ? data.nai : {};
    const endpoints = new Map();
    for (const item of settings.endpoints || []) {
      if (item && typeof item === "object" && typeof item.id === "string" && item.id) {
        endpoints.set(item.id, item);
      }
    }
    const opRoutes = settings.operation_routes && typeof settings.operation_routes === "object"
      ? settings.operation_routes : null;
    const rawOrder = [];
    if (opRoutes) {
      for (const key of ["generate", "edit"]) {
        for (const route of opRoutes[key] || []) {
          if (typeof route === "string" && route && !rawOrder.includes(route)) rawOrder.push(route);
        }
      }
    } else {
      const selected = String(settings.backend || "").trim().toLowerCase();
      if (selected === "nai") rawOrder.push("nai");
      if (selected === "auto" || selected === "online_api") {
        for (const item of settings.endpoints || []) {
          if (item?.enabled === true && typeof item.id === "string" && item.id) {
            rawOrder.push(`online:${item.id}`);
          }
        }
      }
      for (const local of ["comfyui", "sd_webui"]) {
        if ((selected === "auto" || selected === local) && settings[local]?.base_url) {
          rawOrder.push(local);
        }
      }
    }
    for (const route of rawOrder) {
      if (route === "nai") {
        if (nai.available === false) continue;
        const model = typeof nai.default_model === "string" && nai.default_model.trim()
          ? `（${nai.default_model.trim()}）` : "";
        entries.nai = `NovelAI${model}`;
        continue;
      }
      if (route === "comfyui") {
        if (!settings.comfyui?.base_url && settings.backend !== "comfyui") continue;
        entries.comfyui = "ComfyUI 本地工作流";
        continue;
      }
      if (route === "sd_webui") {
        if (!settings.sd_webui?.base_url && settings.backend !== "sd_webui") continue;
        entries.sd_webui = "Stable Diffusion WebUI 本地模型";
        continue;
      }
      if (route.startsWith("online:")) {
        const epId = route.slice(7);
        const ep = endpoints.get(epId);
        if (!ep || ep.enabled !== true) continue;
        const title = String(ep.name || ep.model || epId).trim();
        const model = String(ep.model || "").trim();
        const platform = String(ep.platform || "").trim();
        const parts = [title];
        if (model && model !== title) parts.push(model);
        if (platform && platform !== "auto" && !parts.includes(platform)) parts.push(platform);
        entries[route] = parts.join(" · ");
      }
    }
    return entries;
  }
  function qzoneAudit(values) {
    if (typeof values.owner_uin === "string") {
      const ownerUin = values.owner_uin.trim();
      if (ownerUin && !/^\d{1,20}$/.test(ownerUin)) return "qzone_owner_uin_invalid";
    }
    if (typeof values.life_publish_image_route === "string") {
      const route = values.life_publish_image_route;
      if (route.length > 64 || /[\x00\r\n]/.test(route)) return "qzone_configuration_invalid";
    }
    for (const topic of QZONE_TOPIC_SECTIONS) {
      const name = `${topic.prefix}_scenes`;
      const value = values[name];
      /* 未改动的字段可能不在草稿里；那种情况下不判，免得把「没动过」当成错。 */
      if (typeof value !== "string") continue;
      const scenes = value.split(",").map(part => part.trim());
      if (scenes.some(scene => !topic.scenes.includes(scene))
          || new Set(scenes).size !== scenes.length) return "qzone_scene_list_invalid";
    }
    return null;
  }  function updateRoleProfileSummary(status) {
    const settings = status?.settings || {};
    const buttons = [...document.querySelectorAll("[data-profile-field]")];
    let filled = 0;
    let total = 0;
    for (const button of buttons) {
      let fields = [];
      try { fields = JSON.parse(button.dataset.profileFields || "[]"); } catch {}
      if (!fields.length) fields = [button.dataset.profileField];
      const trackedFields = fields;
      const count = trackedFields.filter(name => typeof settings[name] === "string" && settings[name].trim().length > 0).length;
      const saved = count > 0;
      filled += count;
      total += trackedFields.length;
      button.dataset.complete = String(saved);
      button.setAttribute("aria-label", `${button.dataset.profileLabel}${saved ? `，已有 ${count} 项资料` : "，尚无资料"}，打开对应设定`);
    }
    const count = document.querySelector("[data-profile-count]");
    const progress = document.querySelector("[data-profile-progress]");
    const fill = document.querySelector("[data-profile-fill]");
    if (count) count.textContent = `${filled} / ${total}`;
    if (progress) {
      progress.setAttribute("aria-valuemax", String(total));
      progress.setAttribute("aria-valuenow", String(filled));
    }
    if (fill) {
      /* 完成度既支持旧的横向进度条（style.width），也支持自我页的环形进度
         （stroke-dasharray）；两者都由 data-profile-fill 承载。 */
      const ratio = total ? filled / total : 0;
      if (fill.style && "strokeDasharray" in fill.style) {
        const circumference = 2 * Math.PI * 15.5;
        fill.style.strokeDasharray =
          `${(circumference * ratio).toFixed(2)} ${circumference.toFixed(2)}`;
      } else {
        fill.style.width = `${ratio * 100}%`;
      }
    }

    const name = String(settings.name || "").trim();
    const title = document.querySelector("[data-profile-name]");
    if (title) title.textContent = name || title.dataset.profileFallback || "当前角色";
    const avatarUrl = String(settings.avatar_data_url || "");
    if (typeof window.dispatchEvent === "function" && typeof window.CustomEvent === "function") {
      window.dispatchEvent(new window.CustomEvent("companion:role-avatar-sync", {
        detail: {avatar_data_url: avatarUrl, name},
      }));
    }
    document.querySelectorAll("[data-profile-portrait]").forEach(portrait => {
      portrait.classList.toggle("has-avatar", Boolean(avatarUrl));
    });
    document.querySelectorAll("[data-profile-avatar]").forEach(image => {
      image.hidden = !avatarUrl;
      if (avatarUrl) image.src = avatarUrl;
      else image.removeAttribute("src");
    });
    document.querySelectorAll("[data-profile-emblem]").forEach(emblem => {
      emblem.hidden = Boolean(avatarUrl);
      emblem.textContent = Array.from(name)[0] || emblem.dataset.profileFallback || "设";
    });
    document.querySelectorAll("[data-profile-avatar-remove]").forEach(button => {
      button.hidden = !avatarUrl;
    });
    document.querySelectorAll("[data-profile-avatar-label]").forEach(label => {
      label.textContent = avatarUrl ? "更换头像" : "上传头像";
    });
    const first = (...keys) => keys.map(key => String(settings[key] || "").trim()).find(Boolean) || "待补充";
    const identity = document.querySelector('[data-profile-signal="identity"]');
    const appearance = document.querySelector('[data-profile-signal="appearance"]');
    const personality = document.querySelector('[data-profile-signal="personality"]');
    const world = document.querySelector('[data-profile-signal="world"]');
    const voice = document.querySelector('[data-profile-signal="voice"]');
    if (identity) identity.textContent = first("occupation", "species", "identity");
    if (appearance) appearance.textContent = first("appearance_points", "hair", "appearance");
    if (personality) personality.textContent = first("personality", "reaction_patterns", "speech_style");
    if (world) world.textContent = [settings.world_name, settings.era].filter(Boolean).join(" · ") || first("tone", "world");
    if (voice) voice.textContent = first("speech_style", "first_person", "reaction_patterns");
  }

  /* 每个分区：标题、说明、字段顺序、字段标签与帮助。
     取值范围刻意不在页面声明——它由后端下发的 FieldDefinition 契约决定，
     避免页面写死一份会与校验器漂移的副本。 */
  const spec = {
    quota: {
      title: "生图每日额度",
      note: "按安装与角色生效，-1 表示不限，0 表示禁止；只统计确认生成成功的图片，本地日按会话时区归零。",
      labels: {
        private_owner_max_daily: "本人私聊每日张数",
        private_friend_max_daily: "他人私聊每日张数",
        group_max_daily: "群聊每日张数",
        proactive_max_daily: "主动生图每日张数",
      },
      helps: {},
      order: ["private_owner_max_daily", "private_friend_max_daily",
              "group_max_daily", "proactive_max_daily"],
    },
    image_review: {
      title: "群图成图审核",
      note: "启用后，群内成图须经审核才会带图发送；关闭会跳过审核，图片按原流程进入群聊。",
      labels: {
        enable_group_nsfw_private_fallback: "启用群聊成图审核",
        group_nsfw_image_review_mode: "审核方式",
        group_nsfw_image_review_sensitivity: "判定尺度",
        group_nsfw_image_review_min_confidence: "判定置信度下限",
        group_nsfw_image_review_timeout_seconds: "单次审核超时（秒）",
        group_nsfw_image_review_max_dimension: "送审图片最长边像素",
        group_nsfw_image_review_max_images: "单次送审图片张数",
        group_nsfw_image_review_failure_action: "审核未得到有效结论时",
        group_nsfw_image_review_custom_prompt: "审核提示词补充",
        review_provider: "审核模型扩展",
        review_dual_provider: "第二审核模型",
      },
      helps: {
        enable_group_nsfw_private_fallback: "这是审核总开关：关闭时跳过审核并按原流程发送群图；开启后只有判定安全的图片才会留在群内。明确判定不适合群聊时，会移除群内图片，并在请求者有已授权私聊通道时尝试私聊投递。",
        group_nsfw_image_review_mode: "单模型使用下方审核模型；双模型复核需要两份有效结论，第二审核模型留空时无法判定安全。",
        review_provider: "留空跟随图片审核任务路由；指定时使用所选视觉模型。旧版 astrbot_first 等策略名不是模型 ID，请重新选择。",
        review_dual_provider: "双模型复核时使用；请选择另一视觉模型。",
        group_nsfw_image_review_timeout_seconds: "每个审核模型的最长等待时间；双模型分别计时。任务模型档案中设置的更短超时仍会生效。",
        group_nsfw_image_review_max_dimension: "0 表示按原尺寸送审。",
        group_nsfw_image_review_failure_action: "处理超时、模型不可用或无法判定：私聊选项会保留群聊文字，并在请求者私聊已授权时尝试投递原图；仅文字选项不会私聊投递。明确判定不适合群聊时的私聊回退不受此项影响。",
        group_nsfw_image_review_custom_prompt: "留空使用内置提示词；只补充判定尺度，不能放宽既有边界。",
      },
      /* 这些字段在注册表里是 TEXT，取值约束在 review_settings 的校验器里；
         选项必须与后端常量保持一致，否则保存会被拒绝。 */
      choices: {
        group_nsfw_image_review_mode: {single: "单模型", dual: "双模型复核"},
        group_nsfw_image_review_sensitivity: {relaxed: "宽松", balanced: "标准", strict: "严格"},
        group_nsfw_image_review_failure_action: {private: "尝试私聊投递原图", block: "群聊仅发送文字"},
      },
      catalogs: {
        review_provider: () => window.CompanionImageReviewModelChoices || {"": "跟随任务路由"},
        review_dual_provider: () => ({...(window.CompanionImageReviewModelChoices || {}), "": "不使用"}),
      },
      order: ["enable_group_nsfw_private_fallback", "group_nsfw_image_review_mode",
              "group_nsfw_image_review_sensitivity", "group_nsfw_image_review_min_confidence",
              "group_nsfw_image_review_timeout_seconds", "group_nsfw_image_review_max_dimension",
              "group_nsfw_image_review_max_images", "group_nsfw_image_review_failure_action",
              "group_nsfw_image_review_custom_prompt", "review_provider", "review_dual_provider"],
    },
    "image.output": {
      title: "生图偏好",
      note: "主动生图使用角色的文生图服务，并计入「生图每日额度」。图库表情包在「表情配图」中设置。",
      scopeNote: "按角色生效",
      labels: {chat_image_enabled:"对话生图总开关",
        trigger_mode:"非指令生图", allow_user_requests:"允许用户请求生图",
        group_enabled:"允许群聊生图", request_permission:"生图权限",
        max_calls_per_turn:"单轮最多生图次数",
        image_delivery_mode:"成图投递方式",
        inspect_generated_image:"生图后自动看图复核",
        pending_image_auto_fallback:"私聊已生图漏发自动补发",
        proactive_enabled:"允许主动生图", proactive_probability:"主动生图概率", proactive_max_daily:"主动生图每日上限",
        prompt_format:"表达方式", style:"画面风格",
        style_prompt:"自定义风格（第 1 层 · 全局）",
        apply_style_prompt_to_nai:"NAI 路线也叠加自定义风格词",
        translated_prompt_cache_json:"提示词英译缓存（自动维护）",
        negative_mode:"负面策略", negative_prompt:"自定义负面提示词",
        fixed_prompt_mode:"固定提示词注入方式（第 2 层 · 角色/镜头）",
        apply_fixed_prompt_only_for_character:"仅角色入镜时注入固定提示词",
        enrichment_enabled:"启用独立画面补全模型", enrichment_provider_id:"补全文本模型 ID",
        enrichment_timeout_seconds:"补全超时（秒）", enrichment_max_tokens:"补全输出 Token 上限",
        text2img_fixed_prompt:"文生图 · 固定提示词", text2img_negative_prompt:"文生图 · 负面提示词",
        selfie_fixed_prompt:"自拍 / 人像 · 固定提示词", selfie_negative_prompt:"自拍 / 人像 · 负面提示词",
        edit_fixed_prompt:"改图 · 固定提示词", edit_negative_prompt:"改图 · 负面提示词",
        scene_presets_json:"场景预设（JSON）"},
      helps:{
        chat_image_enabled:"控制该角色在私聊和群聊中的生图及改图。关闭后会跳过对话中的生图工具和参考图准备；主动联系生图有单独开关。",
        enrichment_enabled:"默认关闭。生图前额外调用一次选定的文本模型补充画面细节，可能产生费用；失败或超时沿用原提示词。原图微调和蒙版编辑不补全。",
        enrichment_provider_id:"填写 AstrBot 已配置的文本模型服务商 ID；该模型只收到本轮原话、画面描述、有效场景和必要角色资料，不收到参考图。",
        enrichment_timeout_seconds:"允许 1–120 秒；还受本次生图任务剩余时限约束。",
        enrichment_max_tokens:"允许 256–4096；截断的结果会丢弃并保留原提示词。",
        allow_user_requests:"控制是否允许用户在对话中请求生图或改图（需与「非指令生图」非关闭同时生效）；关闭后只拦截对话中的用户请求，不影响主动生图。",
        proactive_enabled:"允许角色在后台主动联系时生成图片，仍受主动生图额度和当前联系策略限制。",
        group_enabled:"关闭后群聊不再向模型提供生图与改图工具；私聊请求和主动生成不受影响。",
        request_permission:"仅核心管理员：只有安装核心管理员可以请求生图或改图；所有人：当前会话中可正常回复的成员都可以请求。群聊请求还要开启「允许群聊生图」。",
        max_calls_per_turn:"限制同一轮对话内原生生图/改图工具最多执行的次数（填 -1 表示不限，允许 1–20，默认 3），防止模型重复触发循环生图。",
        image_delivery_mode:"自动发送：成图后立即投递给用户，速度最快；模型复核：先返回给对话模型确认后再发。",
        inspect_generated_image:"开启后，生成图片后会把图片交给支持视觉的模型自动检查画面构图与人物一致性；会增加一次视觉调用耗时与费用，默认关闭。",
        pending_image_auto_fallback:"仅私聊生效。开启后，若模型画完图却本轮忘了主动发送，收尾时自动补发缓存图片，避免白白消耗生图额度。",
        fixed_prompt_mode:"前置拼接：生图时由系统直接拼入提示词开头；工具引导：不硬性拼接，改为写入生图工具说明供模型结合镜头视角与构图按需选用（适合背影、局部特写或多角色同框）。",
        apply_fixed_prompt_only_for_character:"开启后，各类固定提示词仅在角色本人入镜/自拍或携带身份参考图时注入；纯风景/纯物件（scene_only）以及无身份参考的改图（edit_preserve）会自动跳过角色固定词。",
        style_prompt:"第 1 层全局风格词（画风、光影、质感等）。非 NAI 路线默认生效；主路线为 NAI 时默认由 NAI 插件画风槽接管，如需叠加请开启下方「NAI 路线也叠加自定义风格词」。",
        apply_style_prompt_to_nai:"默认关闭，避免与 NAI 插件画师串重复叠加。开启后，即使走 NAI 路线也会把上方「自定义风格」并入最终提示词。",
        negative_mode:"控制默认负面提示词的组合方式；当主路线为 NAI 直连时，默认负面提示词由 NAI 生图插件接管。",
        negative_prompt:"填写通用负面提示词；当主路线为 NAI 直连时，画师串与负面提示词由 NAI 生图插件接管。",
      },
      choices:{trigger_mode:{tool:"工具优先",rules:"规则快判",off:"关闭"},
        request_permission:{core_only:"仅核心管理员",everyone:"所有人"},
        image_delivery_mode:{auto_send:"自动发送",model_review:"模型复核"},
        prompt_format:{traditional:"传统标签",natural:"自然语言",nai:"NAI 联动"},
        style:{realistic:"真实",anime:"二次元",custom:"其他"},
        negative_mode:{safe_default:"安全默认",merge:"合并自定义",replace:"完全替换"},
        fixed_prompt_mode:{prepend:"前置拼接",guide:"工具引导"}},
      segmentedChoices:["trigger_mode","request_permission","image_delivery_mode","prompt_format","style","negative_mode","fixed_prompt_mode"],
      searchAliases:{
        chat_image_enabled:["关闭画图","关闭生图","对话画图","聊天生图","发图总开关"],
        image_delivery_mode:["成图发送","出图直发","模型复核发图"],
        inspect_generated_image:["成图质检","回看成图","生图复查"],
        pending_image_auto_fallback:[
          "私聊已生图漏发自动补发","已生图自动补发","生图漏发补发","缓存图片自动补发",
          "pending自动补发","pending_image_auto_fallback","auto fallback",
        ],
      },
      rows:{style_prompt:2,negative_prompt:2,text2img_fixed_prompt:2,text2img_negative_prompt:2,
        selfie_fixed_prompt:2,selfie_negative_prompt:2,edit_fixed_prompt:2,edit_negative_prompt:2,
        scene_presets_json:7},
      order:["chat_image_enabled","trigger_mode","allow_user_requests","group_enabled","request_permission","max_calls_per_turn",
        "image_delivery_mode","inspect_generated_image","pending_image_auto_fallback",
        "proactive_enabled","proactive_probability","proactive_max_daily",
        "enrichment_enabled","enrichment_provider_id","enrichment_timeout_seconds","enrichment_max_tokens",
        "prompt_format","style","style_prompt","apply_style_prompt_to_nai","negative_mode","negative_prompt",
        "fixed_prompt_mode","apply_fixed_prompt_only_for_character",
        "text2img_fixed_prompt","text2img_negative_prompt","selfie_fixed_prompt","selfie_negative_prompt",
        "edit_fixed_prompt","edit_negative_prompt","scene_presets_json"],
      sections:[{id:"triggers",title:"对话生图",fields:["chat_image_enabled","trigger_mode","allow_user_requests",
        "group_enabled","request_permission","max_calls_per_turn","image_delivery_mode",
        "inspect_generated_image","pending_image_auto_fallback"]},
        {id:"proactive",title:"主动生图",
          help:"主动生图共享「表达 → 语音朗读 → 语音/表情包/配图智能触发门控」：缺乏视觉画面感的抽象想法会在扣减每日额度前自动跳过。",
          fields:["proactive_enabled","proactive_probability","proactive_max_daily"]},
        {id:"enrichment",title:"独立画面补全",fields:["enrichment_enabled","enrichment_provider_id","enrichment_timeout_seconds","enrichment_max_tokens"]},
        {id:"style",title:"风格与策略",fields:["prompt_format","style","style_prompt","apply_style_prompt_to_nai","negative_mode","negative_prompt"]},
        {id:"prompts",title:"各类画面提示词",fields:["fixed_prompt_mode","apply_fixed_prompt_only_for_character",
          "text2img_fixed_prompt","text2img_negative_prompt",
          "selfie_fixed_prompt","selfie_negative_prompt","edit_fixed_prompt","edit_negative_prompt"]},
        {id:"scenes",title:"场景预设",fields:["scene_presets_json"]}],
    },
    reaction: {
      title: "表情检索",
      note: "表情回复会先经「表达 → 语音朗读 → 语音/表情包/配图智能触发门控」过滤代码、报错与严肃语境，再从素材库按文字与向量检索候选并按下面设置决定复核与发送；这里只改检索口径，不动素材本身。",
      scopeNote: "插件安装全局",
      labels: {
        low_latency_enabled: "低延迟模式",
        embedding_backfill_enabled: "后台补齐向量",
        candidate_limit: "每轮候选素材数",
        embedding_candidate_limit: "向量检索候选上限",
        embedding_backfill_batch_size: "补齐批次大小",
        embedding_backfill_interval_seconds: "补齐间隔（秒）",
        embedding_weight: "向量权重",
        embedding_score_threshold: "向量相似度门槛",
        vision_verify_mode: "视觉复核",
      },
      helps: {
        low_latency_enabled: "开启后跳过较慢的复核路径，优先按时发出；回复更及时，但误选表情的概率会高一点。",
        embedding_backfill_enabled: "为还没有向量的表情素材在后台补建索引；关闭后只检索已经建好向量的素材。",
        candidate_limit: "每一轮最终交给回复阶段的候选数量。调大更容易找到贴切素材，也会增加复核与生成的负担。",
        embedding_candidate_limit: "向量检索先取回多少条做粗筛。调大召回更广，但内存和计算量也会上升；1200 适合大多数素材库。",
        embedding_backfill_batch_size: "后台每次补建多少条向量。调大补得快，但会占用更多 CPU / 内存，低配设备建议保持 24 左右。",
        embedding_backfill_interval_seconds: "两轮后台补建之间等待多久；0 表示不按固定间隔补齐，只在需要时补。",
        embedding_weight: "向量分与文字分的相对权重；越大越偏向语义相近，越小越依赖关键词。",
        embedding_score_threshold: "向量相似度低于这个值就不进入候选；调高更严格、更少但更准，调低更宽松。",
        vision_verify_mode: "是否让视觉模型再看一眼候选图：不复核最快；仅向量命中时复核兼顾速度与准确；每次复核最稳但最慢。",
      },
      choices: {vision_verify_mode: {off: "不复核", embedding: "仅向量命中时复核", always: "每次复核"}},
      order: ["low_latency_enabled", "embedding_backfill_enabled", "candidate_limit",
              "embedding_candidate_limit", "embedding_backfill_batch_size",
              "embedding_backfill_interval_seconds", "embedding_weight",
              "embedding_score_threshold", "vision_verify_mode"],
    },
    busy_gate: {
      title: "忙碌时的回复与联系",
      note: "管理忙碌时的私聊回复与主动联系。群聊静默可在下方单独设置。",
      labels: {
        busy_reply_gate_enabled: "启用忙碌处理",
        busy_reply_min_delay_seconds: "私聊回复最短顺延（秒）",
        busy_reply_max_delay_seconds: "私聊回复最长顺延（秒）",
        busy_reply_proactive_resume_buffer_minutes: "主动联系恢复缓冲（分钟）",
        busy_activity_keywords: "忙碌活动关键词",
        busy_exclude_keywords: "排除忙碌关键词",
        busy_urgent_keywords: "紧急关键词",
      },
      helps: {
        busy_reply_gate_enabled: "关闭后不再根据角色日程延后私聊回复，也不暂停普通主动联系。",
        busy_activity_keywords: "命中后判为忙碌。用逗号、空格或换行分隔，也可以用 JSON 数组；单条不超过 24 个字，最多 64 条。",
        busy_exclude_keywords: "命中后取消忙碌判定，优先级高于忙碌关键词。",
        busy_urgent_keywords: "命中后立即回复，即使在忙碌窗口内。",
        busy_reply_min_delay_seconds: "识别到忙碌时，本轮私聊回复至少顺延多久。",
        busy_reply_max_delay_seconds: "识别到忙碌时，本轮私聊回复最多顺延多久。",
        busy_reply_proactive_resume_buffer_minutes: "忙碌结束后的这段时间里不发起普通主动消息，避免刚忙完就被打断。",
      },
      order: ["busy_reply_gate_enabled", "busy_reply_min_delay_seconds",
              "busy_reply_max_delay_seconds", "busy_reply_proactive_resume_buffer_minutes",
              "busy_activity_keywords", "busy_exclude_keywords", "busy_urgent_keywords"],
      sections: [
        {id: "reply", title: "私聊回复延迟", help: "这组只影响已经收到的私聊：忙碌时把本轮回复放进等待窗口，紧急关键词仍然立即通过。",
         fields: ["busy_reply_gate_enabled", "busy_reply_min_delay_seconds", "busy_reply_max_delay_seconds"]},
        {id: "contact", title: "主动联系恢复", help: "这组只影响普通主动联系：忙碌结束后再等一段缓冲，并用关键词识别哪些日程算忙碌。",
         fields: ["busy_reply_proactive_resume_buffer_minutes", "busy_activity_keywords",
                  "busy_exclude_keywords", "busy_urgent_keywords"]},
      ],
    },
    budget: {
      title: "每日 Token 软限额",
      note: "默认关闭。全局开启后角色设置才生效，普通回复不受影响。",
      labels: {
        enable_daily_token_soft_limit: "启用每日软限额",
        daily_token_soft_limit: "每日软限额（token）",
      },
      helps: {enable_daily_token_soft_limit: "全局关闭后，角色开关不能重新开启限额。",
              daily_token_soft_limit: "达到后暂缓新的可选后台任务，已开始的会走完。"},
      searchAliases: {
        enable_daily_token_soft_limit: ["每日 Token 软限额", "软限额开关", "后台任务预算开关", "model.budget.enable_daily_token_soft_limit"],
        daily_token_soft_limit: ["每日 Token 软限额", "软限额阈值", "后台预算上限", "model.budget.daily_token_soft_limit"],
      },
      order: ["enable_daily_token_soft_limit", "daily_token_soft_limit"],
    },
    recall: {
      title: "撤回原文转写",
      note: "只读取本窗口内已撤回的入站消息，用于理解上下文；不会把它们当成新的聊天内容。",
      labels: {
        transcribe_enabled: "允许读取撤回原文",
        transcribe_max_items: "单次最多读取条数",
        transcribe_text_chars: "单条原文最长字数",
        transcribe_window_minutes: "回溯时间窗（分钟）",
      },
      helps: {
        transcribe_enabled: "关闭时撤回消息只记为「已撤回」，不保留原文。",
        transcribe_window_minutes: "只回溯这段时间内撤回的消息；超出窗口的不会被读取。",
      },
      order: ["transcribe_enabled", "transcribe_max_items", "transcribe_text_chars",
              "transcribe_window_minutes"],
    },
    relay: {
      title: "跨窗口与跨群递话",
      note: "核心管理员向外递话默认开启，但仍只发白名单目标并默认先确认；"
        + "其他人向核心管理员递话也默认开启，可单独限制发送者、正文长度或直接关闭。",
      labels: {
        enabled: "允许核心管理员在本窗口向外递话",
        require_confirm: "你发起的递话需要先确认",
        max_text_chars: "单次递话最长字数",
        allowed_targets: "可递话的私聊目标",
        allowed_groups: "可递话的群聊目标",
        member_cache_minutes: "群成员缓存分钟",
        prefer_relationship_names: "优先用关系网名称解析 @",
        multi_target_limit: "单次多目标上限",
        default_style: "默认转述风格",
        core_target_id: "你的私聊目标（其他人只能递到这里）",
        member_relay_enabled: "允许其他人向核心管理员递话",
        member_relay_max_text_chars: "他人递话最长字数",
        member_relay_allowed_senders: "可向核心管理员递话的人",
      },
      helps: {
        enabled: "关闭后，核心管理员也不能通过本窗口向外递话；其他人向核心管理员递话不受此项影响。",
        require_confirm: "开启后，你发起的递话会先弹确认，确认后才真正发出。",
        allowed_targets: "填私聊 id，多个用逗号分隔；留空表示你不能主动私聊递话。",
        allowed_groups: "填群号，多个用逗号分隔；群名会被解析到这些白名单群。",
        member_cache_minutes: "群列表和成员解析结果缓存多久，避免频繁请求平台。",
        prefer_relationship_names: "开启时先查本群关系网里的旧称呼，再回落到平台当前群名片。",
        multi_target_limit: "一次 relay_message_many / relay_send_many 最多处理几个目标。",
        default_style: "original 逐字发送；soft 更委婉；persona 按角色语气。模型会在调用工具前完成改写。",
        core_target_id: "其他用户发起的递话只会送到这个私聊，不会发到别处。",
        member_relay_enabled: "默认开启。关闭后，其他人不能通过本窗口向核心管理员递话。",
        member_relay_max_text_chars: "只限制其他人递给核心管理员的正文长度，不影响核心管理员向外递话。",
        member_relay_allowed_senders: "填私聊账号 ID，多个用逗号分隔；留空表示所有能私聊到你的人都可以递话。",
      },
      choices: {default_style: {original: "逐字原样", soft: "委婉一点", persona: "按角色语气"}},
      order: ["enabled", "require_confirm", "max_text_chars", "allowed_targets", "allowed_groups",
              "member_cache_minutes", "prefer_relationship_names", "multi_target_limit",
              "default_style", "core_target_id", "member_relay_enabled",
              "member_relay_max_text_chars", "member_relay_allowed_senders"],
    },
    screen: {
      title: "屏幕解读、桌面在场、入站看屏与日记素材",
      note: "决定截到的画面能否被解读、是否开启低开销桌面在场感知、是否在私聊入站回复时自动附带临时实时截屏，以及能否作为日记素材；各项默认关闭。",
      labels: {
        interpretation_enabled: "解读屏幕画面",
        journal_material_enabled: "允许作为日记素材",
        journal_material_max_chars: "单条素材最长字数",
        background_presence_enabled: "后台电脑在场感知",
        background_poll_interval_seconds: "在场状态轮询间隔（秒）",
        reply_auto_capture_enabled: "入站回复自动附带实时截屏",
        reply_auto_capture_cooldown_seconds: "入站截屏最小冷却时长（秒）",
      },
      helps: {
        interpretation_enabled: "主动识屏需要开启解读。关闭后，聊天中按需采集的截图仍可保存。",
        journal_material_enabled: "仍受日记本身的授权约束；关闭时不会绕过日记权限。",
        background_presence_enabled: "仅轮询电脑活跃、观影、空闲、挂机、锁屏与熄屏状态及脱敏应用、媒体、电源与近期活动轨迹（不传截图、零视觉模型消耗），仅存内存并在私聊回复时参考。",
        background_poll_interval_seconds: "轮询采集端在场状态的间隔，范围 30 至 600 秒；仅在开启后台电脑在场感知后生效。",
        reply_auto_capture_enabled: "本人私聊发来消息时，直接抓取一张仅存内存的临时实时截屏附给支持图像的前台回复模型（零额外视觉模型消耗，不落盘、不写入历史记录）；锁屏、熄屏、挂机或私密应用时自动跳过，可单独开启，也可与后台电脑在场感知配合使用。",
        reply_auto_capture_cooldown_seconds: "同一私聊窗口两次入站自动截屏之间的最短冷却时长，范围 0 至 600 秒（0 表示不限冷却、每轮入站均尝试附带）；仅在开启入站回复自动附带实时截屏后生效。",
      },
      order: [
        "interpretation_enabled",
        "journal_material_enabled",
        "journal_material_max_chars",
        "background_presence_enabled",
        "background_poll_interval_seconds",
        "reply_auto_capture_enabled",
        "reply_auto_capture_cooldown_seconds",
      ],
    },
    web_understanding: {
      title: "网页理解",
      note: "对方发来链接时，读那一页的正文再回答；只读 http(s)，内网地址一律拒绝，页面里的脚本不执行。",
      labels: {
        enabled: "自动读取消息里的链接",
        max_links: "每轮最多读几条",
        max_chars: "单页正文最多字数",
        timeout_seconds: "单页抓取超时（秒）",
      },
      helps: {
        enabled: "关闭后链接只当作普通文字，不再抓取正文。",
        max_links: "同时发多条链接时只读前几条，其余当作普通文字。",
        max_chars: "超出部分截断；注入时标明是摘录，不代表已核实。",
        timeout_seconds: "超时按「没读到」处理，不会拖住整轮回复。",
      },
      order: ["enabled", "max_links", "max_chars", "timeout_seconds"],
    },
    person: {
      title: "熟人卡",
      note: "为已经认识的对象维护一张简要卡片，并控制角色在私聊与群聊之间如何保留在场感。",
      labels: {
        acquaintance_enabled: "启用熟人卡",
        acquaintance_card_chars: "卡片最长字数",
        cross_window_awareness_enabled: "启用跨窗口在场",
        cross_window_cross_group_enabled: "启用跨群在场汇总",
        cross_window_continuity_enabled: "重复提问自然承接",
        cross_window_continuity_minutes: "承接回看分钟",
        cross_window_private_group_hours: "群活动回看小时",
        cross_window_max_items: "最多几条群摘要",
        cross_window_attention_minutes: "转场提示分钟",
        cross_window_attention_wait_seconds: "另一窗口最多等待秒",
        cross_window_group_identity_enabled: "群内识别私聊关系",
        cross_window_peer_minutes: "群互动回看分钟",
        cross_window_peer_reply_minutes: "接话回看分钟",
        private_group_context_mode: "群聊引用私聊上下文",
        private_group_context_minutes: "私聊回看分钟",
        private_group_context_chars: "私聊摘要字数",
      },
      choices: {private_group_context_mode: {
        base: "基础（熟人卡摘要）", summary: "私聊摘要", transparent: "通透",
      }},
      segmentedChoices: ["private_group_context_mode"],
      helps: {
        acquaintance_enabled: "熟人卡总开关；关闭后不再读取、记录或更新熟人卡，并一并停用跨窗口在场。",
        acquaintance_card_chars: "卡片过长会挤占上下文，建议只留关键内容。",
        cross_window_awareness_enabled: "关闭后不记录也不注入跨窗口在场；关闭熟人卡会一并关闭。",
        cross_window_cross_group_enabled: "关闭后群聊不再汇总当前发言者在其他群的近期动态（避免与外接记忆插件在群聊双注入），仍保留私聊往来识别与私聊窗口的跨窗口在场。",
        cross_window_continuity_enabled: "对方刚在群里问过近似问题时，给角色一个自然接续提示；只使用对方本人和角色自己的内容。",
        cross_window_continuity_minutes: "只匹配这个时间内的近期群聊；建议保留 30 分钟。",
        cross_window_private_group_hours: "只回看当前私聊对象本人近期的群发言摘要。",
        cross_window_max_items: "越多越占上下文，建议保留 3–4 条。",
        cross_window_attention_minutes: "本人最近一次活动在群聊且在此分钟内，才给“刚从群里过来”的提示；0 表示关闭。",
        cross_window_attention_wait_seconds: "同一角色另一个窗口仍在生成时，最多等这么久；超时只给转场提示。",
        cross_window_group_identity_enabled: "群聊中仅告诉角色“这个成员也和你私聊过”，不暴露私聊内容。",
        cross_window_peer_minutes: "统计“群里还有几个人在说话”的短窗口。",
        cross_window_peer_reply_minutes: "统计“有人接你之前的话”的回看窗口。",
        private_group_context_mode: "基础档使用熟人卡摘要。私聊摘要档仅提示是否有近期私聊互动。通透档会向群聊模型提供当前发言者已核验会话中的脱敏片段。",
        private_group_context_minutes: "只读取这段时间内的私聊；超出部分不进入群聊上下文。",
        private_group_context_chars: "摘要总字数上限；越长越占上下文，也越容易暴露私密细节。",
      },
      order: ["acquaintance_enabled", "acquaintance_card_chars", "cross_window_awareness_enabled",
        "cross_window_cross_group_enabled",
        "cross_window_continuity_enabled", "cross_window_continuity_minutes",
        "cross_window_private_group_hours", "cross_window_max_items", "cross_window_attention_minutes",
        "cross_window_attention_wait_seconds", "cross_window_group_identity_enabled",
        "cross_window_peer_minutes", "cross_window_peer_reply_minutes",
        "private_group_context_mode", "private_group_context_minutes", "private_group_context_chars"],
    },
    private_access: {
      title: "新用户默认权限",
      note: "按当前角色生效。已绑定用户的对话与主动权限仍可逐人调整；这里设置新用户默认权限和已绑定用户被拒时的回复。陌生号在单独的全局设置中处理。",
      labels: {
        dialogue_default: "新用户默认可对话",
        proactive_default: "新用户默认可被主动联系",
        denied_reply: "已绑定用户无权限时回的话",
        notice_cooldown_seconds: "同一人多久内只回一次",
      },
      helps: {
        dialogue_default: "关闭后，新出现的私聊用户不会得到回复，只会收到下面那句话。",
        proactive_default: "默认关闭：角色不会主动找刚认识的人说话，直到你在关系页为他打开。",
        denied_reply: "留空表示不发送拒绝回复；陌生号使用全局设置中的文案。",
        notice_cooldown_seconds: "默认 6 小时。填 0 表示对方每发一条就回一次。",
      },
      choices: {},
      order: ["dialogue_default", "proactive_default", "denied_reply",
        "notice_cooldown_seconds"],
      sections: [
        {id: "defaults", title: "新用户默认权限",
         fields: ["dialogue_default", "proactive_default"]},
        {id: "denied", title: "无权限回复",
         fields: ["denied_reply", "notice_cooldown_seconds"]},
      ],
    },
    private_access_installation: {
      title: "陌生号处理",
      note: "插件安装全局生效，适用于没有绑定、也不在任何目标里的私聊账号。已绑定用户仍使用所属角色的权限设置。",
      labels: {
        stranger_notice_enabled: "婉拒陌生号",
        stranger_notice_daily_cap: "每天最多回复陌生号几条",
        denied_reply: "陌生号收到的回复",
        notice_cooldown_seconds: "同一陌生号多久内只回一次",
      },
      helps: {
        stranger_notice_enabled: "关闭后不向陌生号发送拒绝回复。",
        stranger_notice_daily_cap: "安装内所有陌生号共用每日上限；填 0 表示不回复。",
        denied_reply: "留空表示不发送拒绝回复。",
        notice_cooldown_seconds: "填 0 表示每次都可回复，仍受每日总量限制。",
      },
      choices: {},
      order: ["stranger_notice_enabled", "stranger_notice_daily_cap",
        "denied_reply", "notice_cooldown_seconds"],
      sections: [
        {id: "strangers", title: "陌生号处理",
         fields: ["stranger_notice_enabled", "stranger_notice_daily_cap",
           "denied_reply", "notice_cooldown_seconds"]},
      ],
    },
    group_access: {
      title: "非白名单群规则",
      note: "插件安装全局生效、保存即生效，适用于未加入「账号与会话 → 群聊目标」的群聊。白名单群仍按原设置完整运行。",
      labels: {
        non_whitelisted_policy: "未加白名单群的管理员触发策略",
        non_whitelisted_admin_scope: "可触发的管理员范围",
        non_whitelisted_memory_mode: "非白名单群的记忆写入方式",
      },
      helps: {
        non_whitelisted_policy: "当管理员借助 AstrBot「管理员可忽略群白名单」在未勾选群目标的群里 @ 机器人、引用回复或唤醒时的处理方式。",
        non_whitelisted_admin_scope: "默认与 AstrBot「管理员可忽略群白名单」保持一致；多管理员共用同一 Bot 时可收紧为仅陪伴核心主人。",
        non_whitelisted_memory_mode: "仅在同时安装「记忆伴侣」时生效；未安装记忆伴侣时保持默认即可。",
      },
      choices: {
        non_whitelisted_policy: {
          off: "严格遵循白名单（默认）",
          admin_split_voice: "管理员触发：仅分段与语音",
          admin_full_companion: "管理员触发：完整陪伴（推荐）",
        },
        non_whitelisted_admin_scope: {
          astrbot_admin_or_core: "AstrBot 管理员及核心主人（默认）",
          core_only: "仅陪伴核心主人",
        },
        non_whitelisted_memory_mode: {
          read_only_isolated: "仅回忆，不写入长期记忆（默认）",
          follow_memory_plugin: "跟随记忆伴侣设置",
        },
      },
      fieldNotes: {
        non_whitelisted_policy: value => {
          if (value === "admin_full_companion") {
            return '<div class="wb-nonwl-callout is-full-companion" role="status" data-nonwl-policy="admin_full_companion">'
              + '<div class="wb-nonwl-callout-title">当前已自动启用公共群安全护栏</div>'
              + '<ul class="wb-nonwl-callout-list">'
              + '<li>仅响应管理员的 @ / 引用 / 唤醒，陌生群友不会触发</li>'
              + '<li>完整享有分段、语音、人设感知、表情、本条与引用看图及工具能力（临时群自动关闭群记忆写入、黑话学习与后台研究工具）</li>'
              + '<li>自动锁定：不自主插话 · 不复读 · 不戳一戳 · 不后台给全群识图</li>'
              + '<li>以临时路由运行，不写入常驻「群聊目标」与「关系网 → 群聊」目录</li>'
              + '</ul></div>';
          }
          if (value === "admin_split_voice") {
            return '<div class="wb-nonwl-callout is-split-voice" role="status" data-nonwl-policy="admin_split_voice">'
              + '<div class="wb-nonwl-callout-title">轻量分段与语音通道（零落盘）</div>'
              + '<ul class="wb-nonwl-callout-list">'
              + '<li>仅响应管理员的 @ / 引用 / 唤醒，自动继承当前角色的分段与语音设置</li>'
              + '<li>不注入人设感知与工具，不写入群旁听、群档案或目录</li>'
              + '<li>全链路出站防标签泄漏底线强制开启，流式与非流式均零内部标记残留</li>'
              + '</ul></div>';
          }
          return '<div class="wb-nonwl-callout is-off" role="status" data-nonwl-policy="off">'
            + '<div class="wb-nonwl-callout-title">严格遵循群聊白名单（兼容默认）</div>'
            + '<ul class="wb-nonwl-callout-list">'
            + '<li>未加入「群聊目标」的群交还 AstrBot 原生处理，不启用陪伴分段与语音</li>'
            + '<li>全链路出站防标签泄漏硬底线仍强制开启，绝不会向群里漏出原始分段或语音标记</li>'
            + '</ul></div>';
        },
      },
      searchAliases: {
        non_whitelisted_policy: [
          "非白名单群", "未加白名单群", "非白名单群规则", "管理员触发",
          "管理员忽略白名单", "非白名单群分段", "非白名单群语音", "公共群护栏",
        ],
        non_whitelisted_admin_scope: ["可触发管理员范围", "仅核心主人", "AstrBot管理员"],
        non_whitelisted_memory_mode: ["非白名单群记忆", "仅回忆不写入", "记忆伴侣隔离"],
      },
      order: [
        "non_whitelisted_policy",
        "non_whitelisted_admin_scope",
        "non_whitelisted_memory_mode",
      ],
      navigationLimit: 0,
      sections: [
        {id: "policy", title: "非白名单群触发策略",
         fields: ["non_whitelisted_policy"]},
        {id: "advanced_scope", title: "进阶范围与记忆边界", collapsible: true,
         fields: ["non_whitelisted_admin_scope", "non_whitelisted_memory_mode"]},
      ],
    },
    "expression.learning": {
      title: "表达学习策略",
      note: "",
      labels: {
        window_hours: "样本回看时长 / 小时",
        sample_limit: "单次样本上限",
        min_samples: "私聊样本门槛",
        group_min_samples: "群聊样本门槛",
        sample_chars: "单条样本长度上限",
        minimum_confidence: "候选最低置信度",
        auto_adopt_enabled: "自动采纳表达规则",
        auto_adopt_min_confidence: "自动采纳最低置信度",
        prereview_mode: "表达安全预审模式",
        demoted_release_hours: "负反馈冷却期 / 小时",
        active_signal_limit: "待审与启用规则上限",
        auto_eviction_enabled: "满库自动择优软归档",
        rules_per_turn: "每轮注入规则数",
        payload_chars: "注入长度上限",
        rotation_candidate_limit: "轮换候选数",
        rotation_decay_hours: "规则轮换间隔 / 小时",
        scan_interval_minutes: "私聊学习扫描间隔 / 分钟",
        group_scan_interval_minutes: "群聊学习扫描间隔 / 分钟",
        learning_mode: "学习强度",
        private_learning_enabled: "私聊表达学习",
        group_learning_enabled: "群聊表达学习",
        private_application_enabled: "私聊应用规则",
        group_application_enabled: "群聊应用规则",
        sample_review_enabled: "审核原始样本",
        style_review_enabled: "发送前表达复核",
        group_daily_batch_limit: "角色群聊每日学习批次",
        group_new_messages: "群聊新增消息门槛",
        mmr_diversity_enabled: "表达召回 MMR 去同质化",
        top_level_text_only: "仅采集顶层纯文本净源",
      },
      helps: {
        private_learning_enabled: "从和你的私聊里学习称呼、语气和习惯；只学表达，不记隐私。",
        group_learning_enabled: "从群聊里学习说话分寸和梗；不会把群里的私事带进私聊。",
        private_application_enabled: "把学到的表达用在私聊回复里；关闭后仍可继续学习，只是不拿来回复。",
        group_application_enabled: "把学到的表达用在群聊回复里；关闭后群聊不受学习结果影响。",
        sample_review_enabled: "原始样本先进入待整理区，由你确认后再归纳成规则。",
        auto_adopt_enabled: "开启后，达到采纳门槛的新规则直接启用，其余候选由你审核。",
        auto_adopt_min_confidence: "默认 0.85。候选还需达到采样策略中的最低置信度。",
        prereview_mode: "默认保持纯人工逐条审阅（最稳妥）；需手动开启才可切换批量辅助预审或安全自动预审试用，且保留 7 天审计回滚。",
        demoted_release_hours: "被负反馈打回的规则，冷却结束后还需新的高置信度样本才能自动恢复。手动拒绝或停用的规则由你恢复。",
        minimum_confidence: "低于这个分数的单条候选不进入待审，减少一次性口癖和偶然句式；0 表示不过滤，默认 0.65。",
        style_review_enabled: "回复发出前检查是否学过头、照抄或断句不自然；只做小幅修正，不改事实和承诺。",
        mmr_diversity_enabled: "默认开启（推荐）。按相关性与差异度联合挑选本轮表达习惯，避免多条近义尾音或同质句式扎堆挤占名额。",
        top_level_text_only: "默认开启（推荐）。采集学习样本时自动剔除引用回复、合并转发、图片文字识别与语音转写内容，只保留本人亲手打字的顶层正文。",
        active_signal_limit: "默认 200，可调范围 12–480。控制每个表达学习来源可同时保留的待审与启用规则总数。",
        auto_eviction_enabled: "默认开启（推荐）。规则数达上限时自动将最久未用、低分旧规则软归档至「已停用」（可随时恢复），置顶锁与好评规则永不误删。",
      },
      choices: {
        learning_mode: {light: "轻量", balanced: "均衡", aggressive: "深入"},
        prereview_mode: {
          manual: "纯人工逐条审阅（默认 · 最稳妥）",
          batch_assisted: "批量辅助预审（勾选确认 · 7 天可回滚）",
          safe_auto_trial: "安全自动预审试用（仅低风险高置信 · 7 天可回滚）",
        },
      },
      searchAliases: {
        private_learning_enabled: ["私聊表达学习", "私聊学习总开关", "expression.learning.private_learning_enabled"],
        group_learning_enabled: ["群聊表达学习", "群聊学习总开关", "expression.learning.group_learning_enabled"],
        style_review_enabled: ["表达复核", "风格复核", "防学过头"],
        prereview_mode: ["表达预审", "安全预审", "批量预审", "表达自动预审", "7天回滚", "prereview_mode", "expression.learning.prereview_mode"],
        mmr_diversity_enabled: ["MMR", "去同质化", "表达多样性", "防口癖复读", "expression.learning.mmr_diversity_enabled"],
        top_level_text_only: ["顶层纯文本", "净源采集", "剔除引用转发", "过滤语音转写", "expression.learning.top_level_text_only"],
        active_signal_limit: ["规则上限", "规则库容量", "表达规则上限", "expression.learning.active_signal_limit"],
        auto_eviction_enabled: ["满库自动淘汰", "自动择优软归档", "自动软归档", "软归档", "expression.learning.auto_eviction_enabled"],
      },
      order: ["learning_mode", "private_learning_enabled", "group_learning_enabled",
        "private_application_enabled", "group_application_enabled",
        "sample_review_enabled", "style_review_enabled", "auto_adopt_enabled",
        "auto_adopt_min_confidence", "prereview_mode", "demoted_release_hours", "top_level_text_only",
        "window_hours", "sample_limit",
        "min_samples", "group_min_samples", "sample_chars", "minimum_confidence", "scan_interval_minutes",
        "group_scan_interval_minutes",
        "group_daily_batch_limit", "group_new_messages", "active_signal_limit", "auto_eviction_enabled",
        "rules_per_turn", "mmr_diversity_enabled", "payload_chars", "rotation_candidate_limit", "rotation_decay_hours"],
      sections: [
        {id: "behavior", title: "应用与复核", fields: ["learning_mode", "private_learning_enabled", "group_learning_enabled",
          "private_application_enabled", "group_application_enabled", "sample_review_enabled", "style_review_enabled"]},
        {id: "adoption", title: "规则采纳", fields: ["auto_adopt_enabled", "auto_adopt_min_confidence", "prereview_mode", "demoted_release_hours"]},
        {id: "sampling", title: "采样策略", fields: ["top_level_text_only", "window_hours", "sample_limit", "min_samples",
          "group_min_samples", "sample_chars", "minimum_confidence", "scan_interval_minutes", "group_scan_interval_minutes",
          "group_daily_batch_limit",
          "group_new_messages"]},
        {id: "rotation", title: "规则容量", fields: ["active_signal_limit", "auto_eviction_enabled", "rules_per_turn", "mmr_diversity_enabled",
          "payload_chars", "rotation_candidate_limit", "rotation_decay_hours"]},
      ],
    },
    "role.growth.skills": {
      title: "技能领域",
      note: "",
      labels: {
        enabled: "启用技能成长",
        custom_skills: "自定义技能领域",
        schedule_influence_strength: "影响日程的强度",
      },
      helps: {
        enabled: "关闭后暂停技能进展提案和自动日程、生活状态参考；已有记录保留，仍可管理。",
        custom_skills: "最多 8 项，每项不超过 24 字。",
        schedule_influence_strength: "",
      },
      choices: {schedule_influence_strength: {0: "不影响", 1: "轻微参考", 2: "留出练习时间",
                                              3: "优先安排相关活动"}},
      order: ["enabled", "schedule_influence_strength", "custom_skills"],
      sections: [
        {id: "shared", title: "角色技能领域",
         fields: ["enabled", "schedule_influence_strength", "custom_skills"]},
      ],
    },
    role_profile: {
      title: "角色稳定档案",
      note: "按角色保存，仅供主动联系、日记、日程、出图与复盘等后台任务参考（主对话仅读取生日用于日期感知，不会与 AstrBot「人格设定」重复注入或产生双倍消耗）。日常聊天人格请在 AstrBot「人格设定」中维护；也可在页底一键整理为 AstrBot 人格文本，核对后手动复制或送入人格工坊精修。",
      labels: {
        name: "姓名",
        avatar_data_url: "角色头像",
        species: "种族",
        birthday: "生日",
        age: "年龄感",
        gender: "性别",
        occupation: "职业",
        identity: "身份经历补充",
        appearance_points: "外貌识别点",
        hair: "发型 / 发色",
        eyes: "瞳色",
        clothing: "服饰风格",
        image_identity_hint: "图像识别线索（头像/截图昵称/水印）",
        appearance: "外貌补充",
        personality: "性格描述",
        first_person: "自称与代词",
        speech_style: "说话方式",
        emotional_style: "情绪表达",
        social_distance: "社交距离与熟悉后的变化",
        reaction_patterns: "典型反应倾向",
        voice_examples: "口吻示例",
        signature_phrases: "标志性表达",
        persona_inner_voice_prompt: "内心独白声线",
        daily_habits: "日常习惯",
        key_lore: "关键设定",
        character_extra: "其他角色补充",
        motivations: "价值与目标补充",
        core_values: "重视的事",
        desire: "核心欲望 / 长期目标",
        hobbies: "爱好",
        boundaries: "互动边界",
        taboos: "禁忌",
        world_name: "所处世界",
        era: "时代背景",
        tone: "基本法则 / 基调",
        rules: "特殊规则",
        scenes: "主要活动场景",
        network: "世界观关系网",
        world_extra: "其他世界补充",
        world: "世界设定补充",
        worldview_adaptation: "世界观时代适配",
        worldview_custom_note: "自定义世界观说明",
        main_companion_subject: "主要陪伴对象",
        expression_private_source_mode: "私聊学习来源",
        expression_private_source_subject_ids: "指定学习来源",
        expression_private_application_mode: "私聊规则应用范围",
        expression_private_application_subject_ids: "指定规则应用对象",
      },
      helps: {
        name: "角色在设定中的姓名；上方角色展示会优先显示这里。",
        species: "人类、精灵、仿生人等；没有特殊种族时可留空。",
        birthday: "角色出生日期或纪念日；支持直接输入农历与公历，年份不确定时可留空。",
        age: "填写年龄感或保留原有生日设定；新的明确生日也可填入“生日”字段。",
        gender: "角色自我认同的性别；不需要的设定可留空。",
        occupation: "职业、身份、所属组织或社会位置。",
        identity: "保留原来整段身份与经历文字；新字段不会覆盖它。",
        appearance_points: "体态、标志物、伤痕、配饰等一眼能认出的特征。",
        hair: "发型、发色，以及重要时的变化。",
        eyes: "瞳色、眼部特征或非人角色的视觉特征。",
        clothing: "日常服饰倾向；具体衣物可在「产出 · 衣柜」管理。",
        image_identity_hint: "用于在头像、截图、水印里认出这个角色，不是外貌描述；长相细节写上面几项或「外貌补充」。",
        avatar_data_url: "角色头像图片，保存于当前角色档案。",
        appearance: "保留原来整段外貌文字；新字段不会覆盖它。",
        personality: "保留原来整段性格文字；可与说话方式、习惯字段并用。",
        first_person: "角色如何称呼自己，以及需要稳定使用的自称或代词。",
        speech_style: "语速、句长、口头禅、玩笑方式与情绪表达。",
        emotional_style: "角色通常怎样流露开心、担忧、吃醋、愤怒或安慰；写成倾向，不是固定台词。",
        social_distance: "对陌生人、朋友和亲近之人的相处距离，以及熟悉后会出现的变化。",
        reaction_patterns: "遇到夸奖、批评、冷场、撒娇或意见不合时，角色通常如何回应。",
        voice_examples: "写几句符合角色口吻的原创示例，展示节奏和措辞；不必写完整场景。",
        signature_phrases: "角色偶尔会用的标志性说法，以及需要避免频繁重复的表达。",
        persona_inner_voice_prompt: "专用于日记、梦境与自我复盘的内心独白口吻，可与平时聊天的说话方式分开；不影响聊天前缀缓存。",
        daily_habits: "作息、偏爱的日常活动、反复出现的小习惯。",
        key_lore: "对角色身份、关系、能力或经历有持续影响的关键事实。",
        character_extra: "无法归入上方细项、但需要长期记住的角色补充。",
        motivations: "保留原来整段价值与目标文字；新字段不会覆盖它。",
        core_values: "角色做选择时最看重的原则或事物。",
        desire: "长期想要得到、守护、改变或完成的事。",
        hobbies: "兴趣、收藏、擅长或愿意主动聊起的事。",
        boundaries: "保留原来整段互动边界；关系与用户的具体资料仍在「关系与权限」。",
        taboos: "角色会避开的主题、行为或情境。",
        world_name: "世界、地区、组织或故事舞台的名称。",
        era: "时代、科技水平或历史阶段。",
        tone: "世界观的日常基调，例如温暖、严谨、荒诞或危机四伏。",
        rules: "魔法、科技、社会制度等会影响行动的稳定规则。",
        scenes: "常驻地点、日常活动场景或重要环境。",
        network: "阵营、组织或重要人物之间的关系脉络。",
        world_extra: "无法归入前面字段、但需要保持一致的背景。",
        world: "保留原来整段世界观文字；新字段不会覆盖它。",
        worldview_adaptation: "为日程、天气与日记提供静态世界观底色，避免古风或奇幻角色冒出现代词串戏；随角色固定，不影响聊天缓存。",
        worldview_custom_note: "仅在「世界观时代适配」选为自定义时生效，写一句简短的世界观落地说明（不超过 240 字）。",
        main_companion_subject: "对应角色的 owner 身份。只从当前角色已绑定的私聊对象中选择；AstrBot 管理员身份不会自动成为 owner。",
        expression_private_source_mode: "决定哪些私聊可作为表达学习来源；每段关系自己的学习开关、授权和素材撤回仍然有效。",
        expression_private_source_subject_ids: "仅在来源设为“指定对象”时使用。只会读取目录中属于当前角色的私聊关系。",
        expression_private_application_mode: "决定哪些私聊可以使用本角色在获准来源关系中学到的规则。群聊仍只使用本群规则。",
        expression_private_application_subject_ids: "仅在应用范围设为“指定对象”时使用。",
      },
      choices: {
        worldview_adaptation: {auto: "自动识别", modern: "现代日常", ancient: "古风架空", fantasy: "奇幻异世", custom: "自定义"},
        expression_private_source_mode: {owner: "主要陪伴对象", selected: "指定对象", all: "所有获准私聊"},
        expression_private_application_mode: {owner: "主要陪伴对象", selected: "指定对象", all: "所有私聊"}},
      rows: {identity: 4, appearance: 4, personality: 5, first_person: 2, speech_style: 3, motivations: 4, boundaries: 4,
             world: 5, image_identity_hint: 3, network: 3, world_extra: 3, worldview_custom_note: 2,
             persona_inner_voice_prompt: 4,
             key_lore: 3, character_extra: 3, emotional_style: 3, social_distance: 3,
             reaction_patterns: 4, voice_examples: 5},
      /* 控件形态：这些字段的值全部仍是 TEXT 字符串，只是把「往 textarea 里
         写约定格式」换成对应的专门控件（date/chips/quotes/tags，见内核）；
         姓名、外貌、时代这类一行放得下的事实字段声明为单行输入，
         避免默认 textarea 把两列排布顶成通栏。 */
      inputs: {birthday: "date", gender: "chips", species: "chips", first_person: "chips",
        voice_examples: "quotes", signature_phrases: "tags", hobbies: "tags",
        name: "line", avatar_data_url: "line", age: "line", occupation: "line", appearance_points: "line",
        hair: "line", eyes: "line", clothing: "line", image_identity_hint: "line",
        world_name: "line", era: "line", tone: "line",
        main_companion_subject: "catalog-select",
        expression_private_source_subject_ids: "identity-checklist",
        expression_private_application_subject_ids: "identity-checklist"},
      chipOptions: {
        gender: {mode: "single", options: ["女", "男", "无性别"]},
        species: {mode: "single", options: ["人类", "精灵", "仿生人", "AI", "兽人"]},
        first_person: {mode: "single", options: ["我", "人家", "吾", "本座"]},
      },
      segmentedChoices: ["worldview_adaptation", "expression_private_source_mode",
        "expression_private_application_mode"],
      order: ["name", "species", "birthday", "age", "gender", "occupation", "identity", "key_lore", "character_extra", "avatar_data_url", "appearance_points", "hair", "eyes",
        "clothing", "image_identity_hint", "appearance", "personality", "first_person", "speech_style", "emotional_style", "social_distance",
        "reaction_patterns", "voice_examples", "signature_phrases", "persona_inner_voice_prompt", "daily_habits", "motivations",
        "core_values", "desire", "hobbies", "boundaries", "taboos", "worldview_adaptation", "worldview_custom_note",
        "world_name", "era", "tone",
        "rules", "scenes", "network", "world_extra", "world", "main_companion_subject",
        "expression_private_source_mode", "expression_private_source_subject_ids",
        "expression_private_application_mode", "expression_private_application_subject_ids"],
      scopeNote: "当前角色 · 所有会话共享",
      allowPartial: true,
      onStatus: updateRoleProfileSummary,
      sections: [
        {id: "identity", title: "基础身份", help: "姓名、种族、生日、年龄感、职业、关键经历与补充。", fields: ["name", "gender", "birthday", "age", "occupation", "species", "key_lore", "identity", "character_extra", "avatar_data_url"]},
        {id: "appearance", title: "外貌与识别", help: "发型、瞳色、服饰和能稳定辨认角色的线索。", fields: ["appearance_points", "hair", "eyes", "clothing", "image_identity_hint", "appearance"]},
        {id: "personality", title: "性格与日常", help: "性格底色、日常习惯和角色做事的稳定倾向。", fields: ["personality", "daily_habits"]},
        {id: "voice", title: "口吻与反应", help: "用自称、情绪表达、典型反应、示例台词和内心独白声线写出角色表里如一的感觉。", fields: ["voice_examples", "signature_phrases", "first_person", "speech_style", "emotional_style", "social_distance", "reaction_patterns", "persona_inner_voice_prompt"]},
        {id: "motivations", title: "价值与目标", help: "做选择的原则、长期目标与兴趣。", fields: ["core_values", "desire", "hobbies", "motivations"]},
        {id: "boundaries", title: "相处边界", help: "互动偏好、禁忌与关系资料入口。", fields: ["boundaries", "taboos"]},
        {id: "world", title: "世界蓝图", help: "世界观时代适配、世界、时代、规则、场景与人物网络。", fields: ["worldview_adaptation", "worldview_custom_note", "world_name", "era", "tone", "rules", "scenes", "network", "world_extra", "world"]},
        {id: "expression_learning", title: "表达学习范围", help: "选择角色的主要陪伴对象，以及私聊表达规则的学习来源和应用对象。", fields: ["main_companion_subject", "expression_private_source_mode", "expression_private_source_subject_ids", "expression_private_application_mode", "expression_private_application_subject_ids"]},
      ],
    },
    relationship_profile: {
      title: "当前关系资料",
      note: "按当前角色和私聊对象保存；仅用于这段关系的对话，不会带到其他用户或群聊。",
      labels: {
        default_nickname: "对用户的称呼",
        user_gender: "用户性别",
        user_birthday: "对方生日或纪念日",
        user_occupation: "用户职业",
        role_relation: "用户与角色的关系",
        interaction: "相处方式",
        extra: "其他补充",
      },
      helps: {
        default_nickname: "角色平时如何称呼当前这位用户；没有固定称呼时留空。",
        user_gender: "只记录对方明确告诉你的内容；不确定时留空。",
        user_birthday: "生日或纪念日；支持直接输入农历与公历，年份不确定时可留空。",
        user_occupation: "当前用户明确提供的职业；避免猜测。",
        role_relation: "例如朋友、搭档、家人；按你确认的关系填写。",
        interaction: "你们熟悉的相处节奏、互动习惯或需要留意的关系背景。",
        extra: "只对当前用户有效的其他补充；避免放入角色自身设定。",
      },
      rows: {default_nickname: 2, user_gender: 2, user_birthday: 2, user_occupation: 2,
             role_relation: 3, interaction: 4, extra: 4},
      inputs: {user_birthday: "date", user_gender: "chips", role_relation: "chips",
        default_nickname: "line", user_occupation: "line"},
      chipOptions: {
        user_gender: {mode: "single", options: ["女", "男", "未说明"]},
        role_relation: {mode: "single", options: ["朋友", "搭档", "家人", "恋人", "同事", "同学"]},
      },
      order: ["default_nickname", "user_gender", "user_birthday", "user_occupation",
        "role_relation", "interaction", "extra"],
      scopeNote: "当前角色 × 当前私聊用户 · 跨窗口共享该关系",
      allowPartial: true,
      sections: [
        {id: "person", title: "这位用户", help: "称呼与对方明确提供的基本资料。", fields: [
          "default_nickname", "user_gender", "user_birthday", "user_occupation"]},
        {id: "relationship", title: "你们的相处", help: "当前角色与这位用户之间的关系和相处背景。", fields: [
          "role_relation", "interaction", "extra"]},
      ],
    },
    knowledge: {
      title: "世界知识与来源",
      note: "",
      labels: {
        import_enabled: "自动导入本地世界书",
        import_paths: "本地世界书路径",
        source_ids: "AstrBot 知识库与文档",
        entry_limit: "最多读取片段数",
        entry_char_limit: "单条片段字数上限",
        source_limit: "最多读取来源数",
        candidate_char_budget: "单轮候选字符预算",
        inject_enabled: "在对话中引用所选资料",
        official_in_core: "核心回复也由 V2 检索官方知识库",
        inject_max_entries: "每轮最多引用条数",
        inject_max_chars: "每轮引用字符上限",
        member_recognition_enabled: "启用成员资料注入",
        member_match_aliases: "按消息中的别名匹配成员",
        member_inject_limit: "每轮成员资料条数",
        member_clue_chars: "每轮成员资料字数",
      },
      helps: {
        import_enabled: "开启后会在启动或刷新时自动读取下方本地世界书 JSON；默认关闭，不影响已勾选的 AstrBot 官方知识库。",
        import_paths: "填写要自动导入的世界书 JSON 文件或目录（相对 AstrBot 数据目录，多项可用换行、逗号或分号分隔；仅在开启「自动导入本地世界书」时读取）。",
        inject_enabled: "让角色在聊天时自动检索并参考已选的世界知识与官方知识库；关闭后回复不会注入知识背景。",
        official_in_core: "当 AstrBot 自带检索漏掉知识库时开启，让插件直接按原话检索并注入所选知识库；默认关闭（同时开启可能与 AstrBot 原生检索结果重复）。",
        member_recognition_enabled: "回复时自动带入已记录的成员相处资料，按当前发言者账号或本轮提及的唯一名称匹配。",
        member_match_aliases: "聊到成员常用昵称或别名时也能命中其资料；关闭后仅按当前发言者账号匹配。",
        member_clue_chars: "单轮注入所有成员资料的总字数上限，避免占用过多对话上下文。",
      },
      inputs: {source_ids: "source-checklist"},
      catalogs: {source_ids: (status) => status?.knowledge_sources || []},
      searchAliases: {
        import_enabled: ["本地世界书", "自动导入世界书", "世界书导入", "worldbook", "knowledge.import_enabled"],
        import_paths: ["世界书路径", "本地世界书路径", "世界书 JSON", "worldbook", "knowledge.import_paths"],
      },
      order: ["source_ids", "import_enabled", "import_paths", "entry_limit", "entry_char_limit", "source_limit",
              "candidate_char_budget", "inject_enabled", "official_in_core",
              "inject_max_entries",
              "inject_max_chars", "member_recognition_enabled", "member_match_aliases",
              "member_inject_limit", "member_clue_chars"],
      sections: [
        {id: "import", title: "AstrBot 官方知识库", fields: ["source_ids", "import_enabled", "import_paths",
                  "entry_limit", "entry_char_limit", "source_limit", "candidate_char_budget"]},
        {id: "inject", title: "在对话中引用", fields: [
          "inject_enabled", "official_in_core", "inject_max_entries", "inject_max_chars"]},
        {id: "members", title: "成员相处资料",
         fields: ["member_recognition_enabled", "member_match_aliases", "member_inject_limit",
                  "member_clue_chars"]},
      ],
    },
    life: {
      title: "日记、梦境与休息",
      note: "日记与阅读日程、生活执行权限和写作偏好按配置范围生效；角色时区模式、日记时区与自动睡眠作息按角色共享。角色状态页的睡眠状态模拟是另一项设置。",
      labels: {
        enabled: "启用生活日程总开关",
        diary_enabled: "每天自动写日记",
        diary_time: "写日记的时刻（HH:MM）",
        timezone: "日记时区",
        timezone_mode: "角色时区模式",
        sleep_enabled: "按角色作息自动入睡",
        sleep_time: "入睡时刻（HH:MM）",
        sleep_timezone: "作息时区（独立设置）",
        sleep_variation_minutes: "自然浮动上限（分钟）",
        sleep_window_minutes: "入睡窗口（分钟）",
        sleep_minutes: "睡眠时长（分钟）",
        sleepy_minutes: "入睡前犯困过渡时长（分钟）",
        wind_down_minutes: "睡前放松过渡时长（分钟）",
        wake_recovery_minutes: "醒后缓神过渡时长（分钟）",
        reading_enabled: "启用阅读角",
        reading_previous_chars: "同书已读前文字符数",
        reading_share_in_group: "群聊及其他窗口可提及书目摘要",
        derive_enabled: "从日记提取衍生材料",
        diary_style_prompt: "日记风格补充",
        dream_enabled: "生成梦境",
        dream_theme_candidates: "梦境题材参考",
        dream_mixed_themes_enabled: "允许题材混搭",
        dream_intimate_theme_enabled: "允许亲密题材",
        dream_afterglow_mode: "醒后余韵强度",
        enable_rest_reply_simulation: "启用休息时段回复判定",
        rest_sleep_action: "睡眠时消息处理",
        rest_reply_mode: "判定方式",
        rest_reply_probability: "概率判定放行率（%）",
        rest_reply_llm_threshold: "叫醒评分阈值（0=关闭评分捷径）",
        rest_reply_active_windows: "生效时段",
        rest_reply_awake_grace_minutes: "被唤醒后免重判（分钟）",
        enable_rest_backlog_reply: "记录休息期未回消息",
        rest_backlog_max_messages: "补看消息上限",
        homeostasis_enabled: "启用双轨生理稳态引擎",
        homeostasis_bimodal_nap_enabled: "启用双峰昼夜午休节律",
        homeostasis_chat_burst_window_seconds: "私聊连发气泡合并窗口（秒）",
        homeostasis_coregulation_hourly_cap_pct: "安抚对话每小时减压上限（%）",
      },
      helps: {
        enabled: "关闭后日记、自动睡眠与阅读例程都不再登记或执行。自动睡眠还需单独开启「按角色作息自动入睡」。",
        diary_enabled: "只登记一个每日写作日程；写成什么、写不写由角色按实际情况决定。",
        diary_time: "24 小时制，形如 23:50。按当前生效的日记时区排程。",
        timezone: "使用 IANA 时区名，例如 Asia/Shanghai。开启同频陪伴后，日记按用户时区排程。",
        timezone_mode: "同频陪伴按用户时区计算作息、日记与问候。独立角色城市按角色设置计算，适合有异地设定的角色。",
        sleep_enabled: "角色共享的作息开关。自动入睡还需要生活日程总开关开启，并有已授权的私聊执行窗口；这与角色状态页的睡眠状态模拟是两件事。",
        sleep_time: "这是入睡时间的中心点；实际时间会在浮动上限内缓慢提前或延后，连续几天变化不会突然跳动。按作息时区解释，24 小时制。",
        sleep_timezone: "作息默认沿用日记时区。需要为异地角色单独设置作息时，再填写指定的 IANA 时区。",
        sleep_variation_minutes: "这是节律自然变化的最大范围，不是每天重新抽取一次。偏移会沿用前几天的趋势并逐步变化；同一角色、同一天在重启和窗口切换后保持一致。设为 0 即固定，最多 ±120 分钟。",
        sleep_window_minutes: "到达作息时刻后进入观察窗口；窗口内结合睡眠压力和近期负荷决定何时入睡，窗口结束仍未困倦时按计划开始。设为 0 表示到点入睡，最多 360 分钟。",
        sleepy_minutes: "距离预计入睡还剩这么久时，角色进入「犯困」阶段（还会叠加睡眠欠债，最多额外提前 60 分钟）。默认 60 分钟，允许 10–240。",
        wind_down_minutes: "距离预计入睡还剩这么久时，角色进入「准备睡了」的放松过渡阶段。默认 20 分钟，允许 5–120。",
        wake_recovery_minutes: "刚睡醒后保持「刚醒缓神」过渡状态的时长，结束后切回完全清醒。默认 30 分钟，允许 5–180。",
        reading_enabled: "只登记阅读角是否可用；读了什么、读到哪由角色记录。",
        reading_previous_chars: "默认 0 关闭。每次阅读可从同次导入、同一窗口已读的前 3 个片段末尾合计取最多 2000 字符。增加输入长度，每个片段仍只生成一次读后感。",
        reading_share_in_group: "默认关闭。开启后，角色可在群聊或同一角色的其他私聊窗口自然提及已读书目名与阅读进度；不会透出书中原文、读后感、私聊内容、聊天对象或日记梦境。",
        derive_enabled: "从日记正文提取摘要、梦境一类衍生材料；关闭时只保存原正文。",
        diary_style_prompt: "补充日记的写法偏好；留空使用默认风格。",
        dream_enabled: "关闭后暂停生成梦境和推送新梦境碎片。睡眠、起床、日记和日程照常运行。",
        dream_theme_candidates: "作为可选参考写进梦境提示词，最多取前 6 项；用逗号或顿号分隔。不必全部用上。",
        dream_mixed_themes_enabled: "允许梦境题材轻微混搭，仍要求叙述自然连贯。",
        dream_intimate_theme_enabled: "允许暧昧或亲密的梦境题材；仍是梦的记法，不构成现实事件。",
        dream_afterglow_mode: "决定醒后余韵写得多明显；自动按上下文决定。",
        enable_rest_reply_simulation: "仅作用于私聊窗口；关闭时休息时段不额外判定，按正常流程回复。",
        rest_sleep_action: "延期回复会在约 15 分钟后重试；醒后补看会先挂起消息，角色醒来后再将消息作为上下文自然回应。挂起期间不会发出回复。",
        rest_reply_mode: "概率判定按下面的百分比放行；模型判定按边界分与模型分决定。",
        rest_reply_llm_threshold: "评分达到该值就直接叫醒：100 是「快醒/起床/救命」这类明确请求，72 是「在吗/睡了吗/想你」。阈值越低越容易被叫醒；设为 0 关闭这条捷径，概率判定只按百分比放行，模型判定只看模型分。",
        rest_reply_active_windows: "形如 23:00-08:30,12:20-13:40；结束时间早于开始时间视为跨零点。留空表示全天生效。",
        rest_reply_awake_grace_minutes: "被叫醒后的这段时间里不再重新判定，避免又被当成在睡。",
        enable_rest_backlog_reply: "开启后会记录休息期间收到的消息，醒来时作为补看材料；不会逐条补发。",
        rest_backlog_max_messages: "补看材料的条数上限，超出只保留最近的几条。",
        homeostasis_enabled: "开启后将日间充实活跃度与身心应激分离建模，支持散步、休闲、午休、共同活动与安抚对话的多源自然回血；关闭则回退到传统四通道线性负荷。",
        homeostasis_bimodal_nap_enabled: "结合 24 小时主节律与 12 小时午后困倦谷平滑评估自动午休倾向，避免轻松愉快聊一天却误触发午睡。",
        homeostasis_chat_burst_window_seconds: "私聊中无回合标识的连续短消息在该秒数间隔内自动折叠为同一逻辑回合，避免高频连发气泡误拉高负荷。默认 90 秒，允许 15–300。",
        homeostasis_coregulation_hourly_cap_pct: "安抚类对话在任意滑动 60 分钟窗口内最多可缓解的身心应激百分比上限，防止高频安抚消息把高压直接清零。默认 18%，允许 5–35。",
      },
      choices: {timezone_mode: {follow_user: "同频陪伴 · 跟随我的时区", role_city: "独立角色城市 · 按角色当地时区"},
                rest_sleep_action: {defer_15m: "约 15 分钟后重试", hold_until_wake: "醒后补看并自然回应"},
                rest_reply_mode: {probability: "概率判定", llm: "模型判定"},
                dream_afterglow_mode: {auto: "自动", "轻": "轻", "标准": "标准", "明显": "明显"}},
      suggestions: {timezone: ["Asia/Shanghai", "Asia/Tokyo", "Asia/Hong_Kong", "Asia/Singapore",
        "Europe/London", "America/New_York", "America/Los_Angeles", "UTC"]},
      fieldNotes: {
        timezone_mode: (value, state) => {
          const policy = state?.status?.timezone_policy || {};
          const esc = v => String(v ?? "").replace(/[&<>"']/g, ch => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]));
          if (value === "follow_user") {
            const effectiveTz = policy.user_timezone || policy.effective_role_timezone || "Asia/Shanghai";
            return `<div class="wb-tz-callout is-follow-user" role="status" data-wb-tz-callout="follow_user">`
              + `<span class="wb-tz-callout-dot" aria-hidden="true"></span>`
              + `<span><strong>当前有效时区：${esc(effectiveTz)}</strong>（跟随用户自动同步，下方独立城市时区暂停生效，原值已保留供切回时使用）</span>`
              + `</div>`;
          }
          const cityTz = state?.draft?.sleep_timezone || state?.draft?.timezone || policy.configured_role_timezone || "Asia/Shanghai";
          return `<div class="wb-tz-callout is-role-city" role="status" data-wb-tz-callout="role_city">`
            + `<span class="wb-tz-callout-dot" aria-hidden="true"></span>`
            + `<span><strong>当前有效时区：${esc(cityTz)}</strong>（独立角色城市模式 · 按角色当地时区计算作息、日记与日程）</span>`
            + `</div>`;
        },
      },
      pausedWhen: {
        timezone: {
          timezone_mode: "follow_user",
          badge: "同频暂停生效",
          note: "当前处于「同频陪伴」模式，此独立城市时区暂停生效；原值已保留，切回「独立角色城市」后自动恢复。",
        },
        sleep_timezone: {
          timezone_mode: "follow_user",
          badge: "同频暂停生效",
          note: "当前处于「同频陪伴」模式，睡眠作息跟随用户时区；原值已保留，切回「独立角色城市」后自动恢复。",
        },
        homeostasis_bimodal_nap_enabled: {
          homeostasis_enabled: false,
          badge: "稳态总开关已关",
          note: "双轨生理稳态引擎已关闭，双峰午休节律暂停生效；原值已保留，重新开启后自动恢复。",
        },
        homeostasis_chat_burst_window_seconds: {
          homeostasis_enabled: false,
          badge: "稳态总开关已关",
          note: "双轨生理稳态引擎已关闭，私聊连发归并窗口暂停生效；原值已保留，重新开启后自动恢复。",
        },
        homeostasis_coregulation_hourly_cap_pct: {
          homeostasis_enabled: false,
          badge: "稳态总开关已关",
          note: "双轨生理稳态引擎已关闭，安抚减压每小时上限暂停生效；原值已保留，重新开启后自动恢复。",
        },
      },
      searchAliases: {
        timezone_mode: ["时区模式", "同频陪伴", "跟随用户时区", "独立角色城市", "异地时区"],
        timezone: ["日记时区", "生活例程时区", "日记记在哪一天"],
        sleep_timezone: ["睡眠时区", "作息独立时区", "独立睡眠时区"],
        sleepy_minutes: ["犯困时长", "困倦过渡", "睡前犯困"],
        wind_down_minutes: ["睡前放松", "入睡前过渡", "准备睡了"],
        wake_recovery_minutes: ["醒后缓神", "刚醒过渡", "睡醒恢复"],
        rest_sleep_action: ["真睡眠", "睡着不回", "睡到醒再补看", "醒后补看", "睡着后延迟回复"],
        homeostasis_enabled: ["生理稳态", "双轨生理稳态", "双轨负荷", "压力回血", "日间活跃度", "身心应激"],
        homeostasis_bimodal_nap_enabled: ["双峰午休", "午后困倦", "午睡节律", "昼夜双峰"],
        homeostasis_chat_burst_window_seconds: ["连发气泡合并", "碎嘴合并", "私聊回合折叠", "气泡窗口"],
        homeostasis_coregulation_hourly_cap_pct: ["安抚减压上限", "安抚回血上限", "每小时减压上限", "抗刷上限"],
      },
      /* 旧版曾把 llm 写成 model / 模型 / llm_judge；后端写入仍接受这些别名，
         但下拉只保留规范值。先归一草稿，才能通过 valid() 并把规范值写回。 */
      normalizeDraft: normalizeLifeDraft,
      /* 两个时刻字段用时间控件。注册表里它们是 TEXT，内核的 valid() 对 TEXT
         只判「是不是字符串」，所以 HH:MM 的形状由下面的 audit 兜住。
         时区也是 TEXT，但必须声明成单行——内核默认把 TEXT 画成 textarea。 */
      inputs: {diary_time: "time", sleep_time: "time", timezone: "line", sleep_timezone: "line"},
      audit: lifeAudit,
      order: ["enabled", "timezone_mode", "timezone", "diary_enabled", "diary_time",
              "sleep_enabled", "sleep_time", "sleep_variation_minutes", "sleep_window_minutes", "sleep_minutes",
              "sleepy_minutes", "wind_down_minutes", "wake_recovery_minutes", "sleep_timezone",
              "reading_enabled", "reading_previous_chars", "reading_share_in_group", "derive_enabled",
              "diary_style_prompt", "dream_enabled", "dream_theme_candidates", "dream_mixed_themes_enabled",
              "dream_intimate_theme_enabled", "dream_afterglow_mode",
              "enable_rest_reply_simulation", "rest_sleep_action", "rest_reply_mode", "rest_reply_probability",
              "rest_reply_llm_threshold", "rest_reply_active_windows",
              "rest_reply_awake_grace_minutes", "enable_rest_backlog_reply",
              "rest_backlog_max_messages",
              "homeostasis_enabled", "homeostasis_bimodal_nap_enabled",
              "homeostasis_chat_burst_window_seconds", "homeostasis_coregulation_hourly_cap_pct"],
      /* 例程（日记/睡眠/阅读）与写作偏好、休息判定是三条独立的链：
         总闸关着时例程不登记；写作偏好只影响文本；休息判定只管回复时机。 */
      sections: [
        {id: "routine", title: "生活例程与时区", help: "关闭总闸时，日记、睡眠与阅读的日程都不再登记。",
         fields: ["enabled", "timezone_mode", "timezone", "diary_enabled", "diary_time", "reading_enabled", "reading_previous_chars", "reading_share_in_group", "derive_enabled"]},
        {id: "sleep", title: "睡眠作息", help: "自动执行需开启生活日程总开关，并选择已授权的有效窗口。睡眠状态模拟在角色状态页单独设置。",
         fields: ["sleep_enabled", "sleep_time", "sleep_variation_minutes", "sleep_window_minutes", "sleep_minutes",
                  "sleepy_minutes", "wind_down_minutes", "wake_recovery_minutes", "sleep_timezone"]},
        {id: "writing", title: "日记与梦境", help: "写作偏好，只影响日记与梦境的文本，不改变任何权限或事实。",
         fields: ["diary_style_prompt", "dream_enabled", "dream_theme_candidates", "dream_mixed_themes_enabled",
                  "dream_intimate_theme_enabled", "dream_afterglow_mode"]},
        {id: "rest", title: "私聊休息时段回复判定（仅作用于私聊）", help: "仅作用于私聊窗口：关闭总闸时，下面各项都不起作用，按正常流程回复；如需角色睡着后静默群聊，请使用上方「群聊睡眠静默」。",
         fields: ["enable_rest_reply_simulation", "rest_sleep_action", "rest_reply_mode", "rest_reply_probability",
                  "rest_reply_llm_threshold", "rest_reply_active_windows",
                  "rest_reply_awake_grace_minutes"]},
        {id: "backlog", title: "醒来后的补看材料", help: "只记录休息期间收到的消息作为补看材料，不会逐条补发。",
         fields: ["enable_rest_backlog_reply", "rest_backlog_max_messages"]},
        {id: "homeostasis", title: "生理稳态与自然恢复", help: "按角色共享生效：把日间充实度与身心应激分离，支持多源自然回血与双峰午休节律。",
         fields: ["homeostasis_enabled", "homeostasis_bimodal_nap_enabled",
                  "homeostasis_chat_burst_window_seconds", "homeostasis_coregulation_hourly_cap_pct"]},
      ],
    },
    library: {
      title: "书架",
      note: "按角色生效。书架只保存书目、来源引用与阅读状态；作品正文与图片由扩展持有，因此小说与漫画共用这同一套设置。",
      labels: {
        enabled: "启用书架",
        reviews_enabled: "允许写书评",
        reading_excerpt_chars: "单轮读取字数上限",
        manual_entries_enabled: "允许手工添加书目",
        max_entries_per_page: "每页列出条目数",
        rating_enabled: "允许给作品打分",
        preference_influence_enabled: "把阅读偏好写进提示词",
        preference_min_ratings: "形成偏好的最少打分数",
        preference_max_terms: "单次提示词最多列出的作品数",
        min_interval_hours: "两次主动开口的最短间隔（小时）",
        share_probability: "主动分享读书进展的概率",
        ask_probability: "主动询问对方阅读的概率",
      },
      helps: {
        enabled: "关闭后读取与写入都不可用；已保存的书目与阅读进度保留，重新开启即可继续。",
        reviews_enabled: "书评必须引用真实读过的位置作为依据；关闭只是不允许新写，已有书评保留。",
        reading_excerpt_chars: "一次回复里可引入的作品正文上限，避免整本书进入上下文。",
        manual_entries_enabled: "手工条目与扩展登记的书目并存；同名时以扩展登记的为准，手工条目不覆盖它。",
        max_entries_per_page: "书目列表的单页上限，只影响列出数量。",
        rating_enabled: "打分范围是 1 到 5。不打分的书评只是「读过」，不参与口味判断。",
        preference_influence_enabled: "偏好只作为口味参考注入，不是本轮要求，角色可以不同意；关闭后完全不注入。",
        preference_min_ratings: "打分数不到这个下限时什么都不注入——证据不足时沉默，比给一个更弱的猜测好。",
        preference_max_terms: "一次最多列出几部作品，按口味强弱取前几名；只影响注入，不改动已保存的书评。",
        min_interval_hours: "这个间隔记录在数据表里，重启不会被重置；间隔没到就不会开口，概率再高也一样。",
        share_probability: "先看间隔再看概率：间隔没到时，即使设为 1 也不会开口。",
        ask_probability: "与主动分享各自计时，一次分享不会占掉一次询问的机会。",
      },
      choices: {},
      order: ["enabled", "reviews_enabled", "reading_excerpt_chars",
              "manual_entries_enabled", "max_entries_per_page",
              "rating_enabled", "preference_influence_enabled",
              "preference_min_ratings", "preference_max_terms",
              "min_interval_hours", "share_probability", "ask_probability"],
      /* 总闸关着时其余各项都不起作用，所以先给开关，再给受它约束的上限。 */
      sections: [
        {id: "switches", title: "能力开关", help: "关闭书架后，下面各项都不起作用。",
         fields: ["enabled", "reviews_enabled", "manual_entries_enabled"]},
        {id: "limits", title: "读取与列出上限", help: "只影响单轮引入的正文字数与列表条数，不改变已保存的数据。",
         fields: ["reading_excerpt_chars", "max_entries_per_page"]},
        {id: "preference", title: "阅读偏好", help: "打分先攒够下限才形成口味；偏好只是参考，不是本轮要求。",
         fields: ["rating_enabled", "preference_influence_enabled",
                  "preference_min_ratings", "preference_max_terms"]},
        {id: "triggers", title: "主动开口的频率", help: "先看最短间隔，再看概率；间隔记录在数据表里，重启不重置。",
         fields: ["min_interval_hours", "share_probability", "ask_probability"]},
      ],
    },
    "content.authoring": {
      title: "原生创作",
      note: "按角色生效。有 Content 权限时，新作正文会直接保存进作品库；续写读取固定版本并保存候选稿，封面按下面的开关单独生成。",
      labels: {
        enabled: "启用原生创作",
        direction_prompt: "创作方向",
        cover_enabled: "允许作品带封面",
        max_covers_per_work: "同一版本最多保留的封面数",
      },
      helps: {
        enabled: "开启后，只有明确要求创作并留存作品时才会调用；关闭不会影响已经保存的 Content 作品。",
        direction_prompt: "留空则顺着角色原本的性格与近期心境自由落笔；填写后会作为长期的写作底色温和引导题材与文风。",
        /* 说明按 content/content/cover_assets.py 的实际行为写：
           关掉开关不是清空历史，而是不再接受新的封面关联；超限时新的那张不保存。 */
        cover_enabled: "封面与它所属的作品版本绑定。关闭只会停止新的封面：已经存下的封面仍可查看，也不会被删除。",
        max_covers_per_work: "同一篇作品的同一版本最多几张封面（1–8）。达到上限后新的封面不会保存，旧的照旧；作品换到新版本后，旧封面记为历史版本，不占这个名额。",
      },
      placeholders: {
        direction_prompt: "写下她平时偏爱的体裁、笔触或想慢慢写下去的母题（选填）。例如：偏爱安静克制的日常随笔与带一点晚风余韵的短篇故事，少用宏大说教，多留生活里的细小光影…",
      },
      softMaxChars: {
        direction_prompt: 1200,
      },
      choices: {},
      order: ["enabled", "direction_prompt", "cover_enabled", "max_covers_per_work"],
      sections: [
        {id: "availability", title: "创作能力", help: "只在私聊提供；是否能保存仍由 Content 当前授权决定。",
         fields: ["enabled"]},
        {id: "direction", title: "创作方向", help: "长期偏好作为提示词材料，不改变作品权限或保存方式。",
         fields: ["direction_prompt"]},
        {id: "cover", title: "作品封面", help: "封面跟着作品版本走；生成图片仍要 Content 的生图授权。",
         fields: ["cover_enabled", "max_covers_per_work"]},
      ],
    },
    wardrobe: {
      title: "衣柜",
      note: "按角色生效。衣物条目本身保存在数据表里，这里只决定能不能用、能说多少、一次能收几张图。",
      labels: {
        enabled: "启用衣柜",
        tendency: "穿衣倾向说明",
        prompt_enabled: "允许把衣柜写进提示词",
        prompt_max_items: "单次提示词最多列出的衣物件数",
        image_max_count: "一次穿搭请求最多识别的图片数",
        image_prompt: "穿搭识图要求",
      },
      helps: {
        enabled: "关闭后既不进提示词，也不接受新的识图入库；已保存的衣物条目保留，重新开启即可继续。",
        tendency: "用你自己的话描述角色的穿衣倾向，最多 800 字；超长会被拒绝而不是截断。",
        prompt_enabled: "关闭时衣柜完全不进提示词，条目仍可查看与维护。",
        prompt_max_items: "只限制一次写进提示词的件数，不删改已保存的条目。",
        image_max_count: "一次穿搭请求最多处理几张图，多出的图片不会被处理。",
        image_prompt: "识图入库时对衣物的额外要求，最多 800 字。",
      },
      placeholders: {
        tendency: "例如：平时偏爱柔软针织衫与浅色系裙装，秋冬常备暖色调长外套，避免过于花哨的装饰…",
        image_prompt: "例如：优先记录版型、材质与主色调，忽略背景杂物与人物姿势…",
      },
      softMaxChars: {
        tendency: 800,
        image_prompt: 800,
      },
      choices: {},
      order: ["enabled", "tendency", "prompt_enabled", "prompt_max_items",
              "image_max_count", "image_prompt"],
      sections: [
        {id: "switches", title: "能力开关", help: "总闸关闭时，下面各项都不起作用。",
         fields: ["enabled", "prompt_enabled"]},
        {id: "material", title: "提示词材料", help: "决定衣柜能说多少，以及一次能收几张图。",
         fields: ["prompt_max_items", "image_max_count"]},
        {id: "words", title: "你自己的话", help: "倾向与识图要求都按原样使用，超长会被拒绝。",
         fields: ["tendency", "image_prompt"]},
      ],
    },
    "photo.reference": {
      title: "参考图",
      note: "按角色生效。启用参考图后私聊可用；只有打开「允许群聊使用参考图」才会向群聊提供该角色的素材。参考素材按登记条目保存在资产表里，配置里不存文件路径；改动过的素材在使用时会被拒绝。",
      labels: {
        enabled: "启用参考图",
        group_enabled: "允许群聊使用参考图",
        daily_outfit_enabled: "启用每日穿搭图",
        daily_outfit_rotation_days: "衣柜候选轮换间隔（天）",
      },
      helps: {
        enabled: "关闭后参考图既不能读取也不能新登记；已登记的素材保留，撤回仍然可用。",
        group_enabled: "单独控制本角色的已登记参考图能否用于群聊；默认关闭，私聊使用不受它影响。",
        daily_outfit_enabled: "根据角色设定、当天日程和已配置的天气生成穿搭图，需要可用的 Image 生图路线。",
        daily_outfit_rotation_days: "选取衣柜参考时优先避开这段时间内选过的衣物。",
      },
      choices: {},
      order: ["enabled", "group_enabled", "daily_outfit_enabled", "daily_outfit_rotation_days"],
      sections: [
        {id: "switches", title: "能力开关", help: "每日穿搭图有独立开关，生成时可选用角色参考图。",
         fields: ["enabled", "group_enabled", "daily_outfit_enabled"]},
        {id: "rotation", title: "轮换",
         fields: ["daily_outfit_rotation_days"]},
      ],
    },
    "device.phone": {
      title: "ADB 操作设置",
      labels: {
        enabled: "允许角色操作手机",
        adb_path: "adb 可执行文件路径",
        serial: "目标设备序列号",
        connect: "无线调试地址（host:port）",
        max_steps: "单个任务最多步数",
        unicode_input: "中文输入方式",
        ime_restore_seconds: "输入法切回延迟（秒）",
        payment_confirmation: "付款确认方式",
        allowed_actions: "允许的动作",
        allowed_subjects: "允许使用的对象（逗号分隔）",
        proactive_enabled: "允许角色按日程查看手机",
        proactive_packages: "允许主动查看的应用",
      },
      helps: {
        enabled: "关闭后，角色停止新建和启动手机操作任务。",
        adb_path: "留空时依次查 ANDROID_HOME、ANDROID_SDK_ROOT、Windows 默认 SDK 目录和 PATH。",
        serial: "多台设备或按日程使用时，需要明确选择一台手机。",
        connect: "Android 无线调试页面显示的 IP 地址和端口。",
        max_steps: "单个任务最多走几步。步数越多越慢，也越容易在界面变化时走偏。",
        unicode_input: "关闭时只接受可打印 ASCII；中文/emoji 需要手机端安装并启用 ADBKeyboard。",
        ime_restore_seconds: "打完中文后延迟这么久再切回原输入法；立刻切回会丢字。",
        payment_confirmation: "每次确认是默认选项。自行决定时，角色可按当前任务决定是否先问你，例如在授权范围内准备惊喜。无需确认时，订单复核通过便可提交。本单明确提出的付款前确认要求优先生效。",
        allowed_actions: "点击下方标签快捷开关；done 与 fail 为必选项。force_stop 默认关闭，仅在需要强行结束卡死应用时开启。",
        allowed_subjects: "留空表示所有能私聊这个角色的对象都可以使用；建议填写你自己的 subject id。",
        proactive_enabled: "开启后，角色会在日程开始时唤醒空闲手机，请 Android 解除锁屏，再打开获准的应用读取页面。系统要求验证时，本次活动会跳过。",
        proactive_packages: "填写 Android 应用包名，用逗号或换行分隔，例如 org.example.reader。安排日程时只会使用这里的应用。",
      },
      choices: {
        unicode_input: {off: "关闭（仅 ASCII）", adbkeyboard: "ADBKeyboard"},
        payment_confirmation: {always: "每次确认", assistant_decides: "自行决定", never: "无需确认"},
      },
      segmentedChoices: ["unicode_input"],
      inputs: {adb_path: "line", serial: "line", connect: "line"},
      rows: {allowed_actions: 2, allowed_subjects: 3, proactive_packages: 2},
      order: ["enabled", "adb_path", "serial", "connect", "proactive_enabled", "proactive_packages",
        "max_steps", "unicode_input", "ime_restore_seconds", "payment_confirmation", "allowed_actions", "allowed_subjects"],
      sections: [
        {id: "master", title: "连接与设备",
         help: "控制当前角色的手机操作总开关，并指定 ADB 程序路径、目标设备或无线调试地址。",
         fields: ["enabled", "adb_path", "serial", "connect"]},
        {id: "proactive", title: "按日程使用",
         help: "允许角色在日程中查看指定应用的当前页面，并把已确认的操作结果记录到手机使用页。",
         fields: ["proactive_enabled", "proactive_packages"]},
        {id: "typing", title: "输入方式与步数上限",
         help: "控制中文输入法切换延迟，以及单次手机操作任务最多执行的步骤数。",
         fields: ["unicode_input", "ime_restore_seconds", "max_steps"]},
        {id: "payments", title: "付款确认与风险",
         help: "选择自行决定或无需确认，角色可能在你过目之前提交订单，产生实际支出或送错商品、地址。订单受理后可能无法取消。",
         fields: ["payment_confirmation"]},
        {id: "scope", title: "操作授权与访问范围",
         help: "可视化勾选角色可用的手机动作，并限定哪些私聊对象可以触发手机操作。",
         fields: ["allowed_actions", "allowed_subjects"]},
      ],
    },
    group_participation: {
      title: "群聊参与",
      note: "决定角色在群里怎么旁听、何时接话，以及复读跟读的尺度。话题线只为当前群聊回复提供参考，不会单独唤醒或主动发言。",
      labels: {
        mention_force_reply_enabled: "被 @ 或命中唤醒词时直接应答",
        enable_group_social_context: "启用群聊氛围参考",
        enable_group_topic_threads: "跟踪群聊话题线",
        group_topic_thread_max: "最多保留的话题线",
        enable_group_mood_detection: "识别群聊氛围",
        enable_group_roleplay_strength: "判断扮演强度",
        enable_group_moments: "记录本群名场面",
        enable_group_moment_portrait: "识别当前发言者线索",
        enable_group_joke_guard: "启用接梗护栏",
        enable_group_persona_denoise: "原人格去噪",
        enable_group_interjection: "允许主动插话",
        group_interject_style_preset: "主动插话风格档位",
        group_interject_dynamic_decay_enabled: "启用动态衰减冷却与软上限",
        group_interject_reply_now_threshold: "Laya 此刻插话自然度门槛（reply_now）",
        group_interject_min_interval_minutes: "两次插话最短间隔（分钟）",
        group_interject_max_daily: "每日插话上限",
        enable_group_interjection_feedback: "按反馈调整插话",
        group_interject_feedback_window_seconds: "反馈统计时间窗（秒）",
        enable_group_repeat_follow: "开启复读参与（跟读／打断）",
        group_repeat_count_distinct_users_only: "只在多人重复时触发",
        group_repeat_trigger_threshold: "触发复读动作的重复次数",
        group_repeat_decision_engine: "触发决策方式",
        group_repeat_laya_confidence_threshold: "Laya 触发置信门槛",
        group_repeat_interrupt_cooldown_minutes: "打断冷却间隔（分钟）",
        group_repeat_follow_probability: "跟读概率",
        group_repeat_interrupt_probability: "打断复读的初始概率",
        group_repeat_interrupt_probability_step: "未命中后概率递增",
        group_repeat_interrupt_mode: "打断复读方式",
        group_repeat_interrupt_text: "自定义打断语池（最多 20 句）",
        group_repeat_interrupt_provider_id: "打断专用模型",
        group_repeat_interrupt_thinking_effort: "打断思考强度",
        group_repeat_interrupt_timeout_seconds: "生成超时上限（秒）",
        group_repeat_interrupt_speculative_prefetch: "第 N-1 条提前抢跑",
        group_repeat_interrupt_prewarm_enabled: "后台预热人设打断池",
        group_repeat_interrupt_cancel_after_other_msgs: "切话题自动取消条数",
        group_repeat_interrupt_quote_on_interleave: "中途插话自动引用",
        group_repeat_interrupt_images: "图形化打断图库（最多 10 张）",
        group_repeat_interrupt_media_strategy: "有图时的出招方式",
        group_repeat_interrupt_image_path: "打断复读时发的图片（兼容旧版路径）",
        group_repeat_window_seconds: "统计重复的时间窗（秒）",
        group_context_max_age_hours: "群聊历史回看时长（小时）",
        group_lurking_history_enabled: "启用陪伴自托管群聊记录",
        group_lurking_persist_max_messages: "持久化最大消息数量",
        group_lurking_inject_max_messages: "注入上下文最大消息数量",
        group_lurking_dedupe_host_icl: "自动去重 AstrBot 重复群记录",
        group_vision_caption_mode: "群图看图模式",
        group_vision_provider_id: "群聊看图模型",
        group_vision_timeout_seconds: "看图超时秒数",
        group_vision_max_concurrency: "后台并发看图上限",
        group_vision_sticker_policy: "群聊表情包看图策略",
        group_vision_thumb_cache_mb: "防过期缩略图磁盘上限（MB）",
        group_vision_thumb_ttl_days: "缩略图保留天数",
        group_vision_coexistence_mode: "与 AstrBot 看图共存策略",
        enable_group_behavior_learning: "学习群聊互动习惯",
        enable_group_behavior_imitation: "允许自然参与互动",
        enable_group_behavior_feedback: "学习互动对象的反馈",
        group_behavior_guidance: "互动偏好与边界",
        sleep_mute_group_enabled: "进入睡眠时自动静默群聊",
        sleep_mute_group_allow_wake: "睡眠静默期间允许破冰",
      },
      helps: {
        mention_force_reply_enabled: "有人在群里 @ 角色或叫到唤醒词时立刻回复（前提是通过基本群聊权限检查）。",
        enable_group_social_context: "让角色读懂群里的热闹氛围、梗和扮演尺度；关闭后下方五项氛围参考全部停用，只按字面意思理解对话。",
        enable_group_topic_threads: "记住近 90 分钟群里正在聊的话题与是否已接话，帮助自然延续上下文；仅从授权可见窗口估算参与人数，不保存成员身份。",
        group_topic_thread_max: "同时跟踪的活跃话题数量（范围 3–40 条；超限保留最近活跃项，90 分钟无新消息自动过期）。",
        enable_group_mood_detection: "根据近期群聊判断当前气氛偏轻松还是严肃，仅作表达参考，不代表对成员的定性。",
        enable_group_roleplay_strength: "随群里气氛自动拿捏玩闹或收敛的尺度，只调整语气幅度。",
        enable_group_moments: "记住群里反复出现的梗，方便自然接梗；不会写成成员个人档案。",
        enable_group_moment_portrait: "参考当前发言者的表达习惯来拿捏接梗尺度，仅使用可见发言。",
        enable_group_joke_guard: "察觉群里有人明显不适或反对时自动收敛玩笑力度。",
        enable_group_persona_denoise: "开口前滤掉容易出戏的通用助手腔调，更贴近原人格。",
        enable_group_interjection: "允许角色在合适时机自然插话（仍受下方档位、动态衰减、间隔与每日上限约束；关闭后下面相关项全部停用）。",
        group_interject_style_preset: "选择主动插话节奏预设：「经典静态」沿用固定冷却与硬上限；「傲娇高冷克制档」约 10 次/天软上限、18 分钟基准冷却并开启动态衰减与自然度门槛；「自然群友」约 18 次/天；「活跃接梗」约 32 次/天；「自定义」完全按下方大范围自由数值生效。",
        group_interject_dynamic_decay_enabled: "默认关闭（经典原味保持静态上限）。开启后按近期插话频次动态指数拉长冷却，超过软上限后平滑抬高 Laya 自然度门槛，告别死板硬锁死。",
        group_interject_reply_now_threshold: "Laya 评估当前消息是否自然适合此刻顺口插话的自然度门槛（0.15–0.95，默认 0.58；傲娇高冷克制档建议 0.62）。",
        group_interject_min_interval_minutes: "调小会让插话更积极，调大更克制（填 0 表示不限制两次插话的间隔）。",
        group_interject_max_daily: "限制角色每天在本群最多主动插话几次（支持 0–200 宽范围；开启动态衰减时为软上限，填 0 表示完全不主动插话）。",
        enable_group_interjection_feedback: "根据群友对插话的热情或冷场反馈自动调节插话频率；关闭后只按固定间隔与上限判断。",
        group_interject_feedback_window_seconds: "观察插话后群友反应的时间窗（秒）；调小只看最近的几句反馈。",
        enable_group_repeat_follow: "遇到大家刷屏复读时，复读只会跟读原句或打断，不会生成长回答；关闭后完全不参与复读。",
        group_repeat_count_distinct_users_only: "只把多位不同群友的重复计入复读，避免同一人连刷触发跟读。",
        group_repeat_trigger_threshold: "连续重复达到这次数后才考虑跟读或打断（图片、语音等占位消息不计数）。",
        group_repeat_decision_engine: "「固定概率」沿用下方概率抽签（兼容旧配置）；「自动优先 Laya」优先由 Laya 语义判定并保护祝福/严肃队形，Laya 离线时平滑回退概率抽签；「仅 Laya 语义」完全由 Laya 结合语境与冷却克制触发，并自动隐藏下方概率项。",
        group_repeat_laya_confidence_threshold: "Laya 判定的把握达到该门槛才允许跟读或打断，避免每次刷屏都机械出手（范围 0.30–0.95，默认 0.60）。",
        group_repeat_interrupt_cooldown_minutes: "本群刚打断过一次复读后，至少间隔多少分钟才允许再次打断（0 表示不限冷却，默认 5 分钟；同时传入 Laya 语境防连刷）。",
        group_repeat_follow_probability: "越接近 1 越容易顺手跟一句（范围 0–1）。",
        group_repeat_interrupt_probability: "命中时发送下方打断图或打断语（范围 0–1；与跟读共用每日主动插话额度）。",
        group_repeat_interrupt_probability_step: "达标但未触发时，下一次自动提高的触发概率（单次连续复读最多触发一次）。",
        group_repeat_interrupt_mode: "「多句轮换」零消耗毫秒发送并自动去重不连抽；「人设即兴」结合当前刷屏原句与近几句群聊现场发挥；「混合模式」优先人设即兴，同时拿下方台词作口吻参考，并用预热池零延迟兜底。",
        group_repeat_interrupt_text: "每句一行（最多 20 句、单句不超过 80 字）。多句轮换模式自动去重轮播；混合模式下作为口吻示例与兜底句池；打断图不可用时也会回落这里。",
        group_repeat_interrupt_provider_id: "自由选择任意已加载的 AstrBot 聊天模型；留空默认依次跟随「群聊快聊模型 → 戳一戳模型 → 主对话模型」。",
        group_repeat_interrupt_thinking_effort: "完全尊重你的选择：「跟随模型默认」不改写模型原有思考设置；其余档位按需显式指定思考强度。",
        group_repeat_interrupt_timeout_seconds: "允许 1–30 秒（步长 0.5 秒），自由设定生成等待上限；超时自动无感回落到预热池或自定义打断语。",
        group_repeat_interrupt_speculative_prefetch: "开启后，群里连续复读到第 N-1 条时静默异步起草打断语；第 N 条一到即可 0ms 瞬发，未达阈值或被打断则静默取消。",
        group_repeat_interrupt_prewarm_enabled: "开启后，闲时无状态后台预热 12–16 句贴合原人格的打断短句（不污染主对话上下文），余量不足一半时自动补充；混合模式下超时瞬间兜底。",
        group_repeat_interrupt_cancel_after_other_msgs: "生成期间若群里新来了达到该条数的非复读消息，动态取消发送且不扣每日插话额度；填 0 表示永不自动取消。",
        group_repeat_interrupt_quote_on_interleave: "生成期间若群里穿插了少量其他消息（未达取消条数），自动引用最后一条复读消息发出打断语，像真人一样自然对上楼层。",
        group_repeat_interrupt_images: "上传本地图片（PNG/JPG/WebP/GIF，单张 ≤ 12 MiB）或从当前角色表情包库一键挑选（最多 10 张）；可附简短适用备注供 Laya 同次推理挑图，内置最近 4 张不连发防重环。",
        group_repeat_interrupt_media_strategy: "配置了打断图时的发送方式：「仅发打断图」沿用旧行为直接发图；「图文随机混发」自然交替发文字或打断图（Laya 可按梗选出招）；「先字后图连击」先发打断短句，停顿 0.8–1.4 秒再补发一张契合图。",
        group_repeat_interrupt_image_path: "保留兼容旧版配置的本机单图路径（若已填写且不在上方图库中，运行时仍会自动纳入候选池）。",
        group_repeat_window_seconds: "调大更容易把稍隔几秒的重复算在一起（统计窗口，单位秒）。",
        group_context_max_age_hours: "决定角色回看多久以内的群聊记录（单位小时；更早的发言不会带入本轮上下文）。",
        group_lurking_history_enabled: "默认关闭（🌿 经典原味兼容多平台现有习惯）。开启后由陪伴自托管 SQLite 持久化保存群聊潜水消息（含文字、引用、@、图片、语音、视频、转发与卡片），重启不丢且增量注入；兼容 QQ/OneBot、Telegram、Discord、微信 webridge、WebChat 等平台（无消息 ID/引用的平台自动优雅降级为纯文本与标准附件）。",
        group_lurking_persist_max_messages: "每个群在本地数据库最多持久化保留多少条消息（范围 50–10000，默认 700；未手动修改时自动跟随性能调优档位）。",
        group_lurking_inject_max_messages: "仅增量注入自机器人上次发言之后的新群消息上限（范围 16–2000，默认 300；例如 5 条新消息只注入 5 条，隔夜 500 条截取最新 300 条，无隐藏字数截断）。",
        group_lurking_dedupe_host_icl: "若同时开着 AstrBot 内置群聊上下文（group_icl_enable），先提取其中的图片描述再自动剥离重复群史，避免每轮花双份 Token。",
        group_vision_caption_mode: "默认关闭（🌿 经典原味不主动消耗视觉额度）。「后台预看图」在群友发图后立即后台异步看图并缓存，支持未引用直接追问“如何评价？”；「先保鲜按需看图」仅 0-Token 本地存 WebP 防链接过期，引用旧图时按需看图；「关闭」不下载不看图。兼容多平台标准图片附件，无 rkey/OneBot 接口的平台自动平滑降级。",
        group_vision_provider_id: "指定用来理解群聊图片的视觉模型；留空默认跟随当前群聊的多模态主对话模型，保留完整思考能力不降级。",
        group_vision_timeout_seconds: "单张群图调用视觉模型的最大等待秒数（范围 30–300，默认 75 秒），彻底告别 25 秒硬超时中断白烧 Token。",
        group_vision_max_concurrency: "群里连发多图时允许后台同时看几张（范围 1–16，未手动修改时跟随性能调优档位）。",
        group_vision_sticker_policy: "「同图只看一次」相同表情包按 SHA-256 全局只看一次永久免费复用（省 90%+ 费用）；「跳过表情包」不调用视觉模型；「每张都看」全部正常看图。",
        group_vision_thumb_cache_mb: "群友发图时趁 QQ 链接新鲜压缩保存 ≤640px WebP 缩略图的磁盘上限（范围 32–4096 MB，超限按最久未用自动淘汰，文字摘要保留 30 天）。",
        group_vision_thumb_ttl_days: "本地 WebP 缩略图滚动保留天数（范围 1–90 天，默认 7 天）；过期后 30 天内引用旧图仍自动回退视觉文字摘要，不再出现 [图片不可用]。",
        group_vision_coexistence_mode: "「智能避让」检测到 AstrBot 内置 image_caption 开启时仅做 0-Token 本地保鲜不重复调视觉模型；「陪伴主导」由陪伴全权负责群图理解。",
        enable_group_behavior_learning: "从本群已认证成员的日常发言里默默整理互动习惯笔记，只记录不主动发言。",
        enable_group_behavior_imitation: "回复群聊时自然融入已学到的互动习惯，只优化表达、不单独开口。",
        enable_group_behavior_feedback: "根据发言后群友的真实回应微调互动习惯，没有回应不会误判为受欢迎。",
        sleep_mute_group_enabled: "角色入睡期间自动在群里静音（暂停回复、复读与戳一戳），醒来后自动恢复。",
        sleep_mute_group_allow_wake: "决定睡着时能不能叫醒：「完全屏蔽」连 @ 也不回；「仅允许 @ 我」有人 @ 才回；「仅 @ 我 且紧急」只有 @ 且说急事才醒。",
      },
      choices: {
        group_interject_style_preset: {
          classic: "经典静态（旧默认）",
          tsundere_restrained: "傲娇高冷克制档（推荐）",
          natural_peer: "自然群友",
          lively_peer: "活跃接梗",
          custom: "自定义",
        },
        group_repeat_decision_engine: {
          probability: "固定概率",
          auto_jev: "自动优先 Laya",
          laya_only: "仅 Laya 语义",
        },
        group_repeat_interrupt_mode: {
          pool: "多句轮换",
          llm: "人设即兴",
          hybrid: "混合模式",
        },
        group_repeat_interrupt_media_strategy: {
          image_only: "仅发打断图",
          mixed: "图文随机混发",
          text_then_image: "先字后图连击",
        },
        group_repeat_interrupt_thinking_effort: {
          follow: "跟随模型默认",
          off: "关闭",
          minimal: "极低",
          low: "低",
          medium: "中",
          high: "高",
        },
        sleep_mute_group_allow_wake: {
          none: "完全屏蔽（连 @ 也不回）",
          mention: "仅允许 @ 我 破冰",
          urgent_mention: "仅允许 @ 我 且紧急唤醒",
        },
        group_vision_caption_mode: {
          eager_background: "后台预看图（推荐）",
          pre_expiry_lazy: "先保鲜按需看图",
          off: "关闭自管看图",
        },
        group_vision_sticker_policy: {
          dedup_once: "同图只看一次（推荐）",
          skip: "跳过表情包",
          always: "每张都看",
        },
        group_vision_coexistence_mode: {
          auto_yield: "智能避让（推荐）",
          companion_primary: "陪伴主导",
        },
      },
      segmentedChoices: [
        "group_interject_style_preset",
        "group_repeat_decision_engine",
        "group_repeat_interrupt_mode",
        "group_repeat_interrupt_media_strategy",
        "group_vision_caption_mode",
        "group_vision_sticker_policy",
        "group_vision_coexistence_mode",
      ],
      inputs: {
        group_repeat_interrupt_text: "quotes",
        group_repeat_interrupt_images: "repeat-image-gallery",
        group_repeat_interrupt_image_path: "legacy-path-fold",
      },
      listFields: {
        group_repeat_interrupt_text: {minItems: 1, maxItems: 20, lineMaxChars: 80},
        group_repeat_interrupt_images: {maxItems: 10, labelMaxChars: 60},
      },
      steps: {
        group_interject_reply_now_threshold: 0.02,
        group_repeat_interrupt_timeout_seconds: 0.5,
        group_repeat_laya_confidence_threshold: 0.05,
      },
      quotaUnits: {
        group_topic_thread_max: "条",
        group_interject_min_interval_minutes: "分钟",
        group_interject_max_daily: "次/天",
        group_interject_feedback_window_seconds: "秒",
        group_repeat_trigger_threshold: "次",
        group_repeat_window_seconds: "秒",
        group_repeat_interrupt_timeout_seconds: "秒",
        group_repeat_interrupt_cancel_after_other_msgs: "条",
        group_repeat_interrupt_cooldown_minutes: "分钟",
        group_context_max_age_hours: "小时",
        group_lurking_persist_max_messages: "条",
        group_lurking_inject_max_messages: "条",
        group_vision_timeout_seconds: "秒",
        group_vision_max_concurrency: "路",
        group_vision_thumb_cache_mb: "MB",
        group_vision_thumb_ttl_days: "天",
      },
      catalogs: {
        group_repeat_interrupt_provider_id: status => {
          const entries = {"": "跟随默认（快聊/主聊）"};
          for (const item of status?.chat_providers || []) {
            if (item && typeof item.id === "string" && item.id) {
              entries[item.id] = item.label || item.id;
            }
          }
          return entries;
        },
        group_vision_provider_id: status => {
          const entries = {"": "跟随当前群聊视觉/主对话模型"};
          for (const item of status?.chat_providers || []) {
            if (item && typeof item.id === "string" && item.id) {
              entries[item.id] = item.label || item.id;
            }
          }
          return entries;
        },
      },
      visibility: {
        sleep_mute_group_allow_wake: {sleep_mute_group_enabled: true},
        group_lurking_persist_max_messages: {group_lurking_history_enabled: true},
        group_lurking_inject_max_messages: {group_lurking_history_enabled: true},
        group_lurking_dedupe_host_icl: {group_lurking_history_enabled: true},
        group_vision_provider_id: {group_vision_caption_mode: ["eager_background", "pre_expiry_lazy"]},
        group_vision_timeout_seconds: {group_vision_caption_mode: ["eager_background", "pre_expiry_lazy"]},
        group_vision_max_concurrency: {group_vision_caption_mode: ["eager_background"]},
        group_vision_sticker_policy: {group_vision_caption_mode: ["eager_background", "pre_expiry_lazy"]},
        group_vision_thumb_cache_mb: {group_vision_caption_mode: ["eager_background", "pre_expiry_lazy"]},
        group_vision_thumb_ttl_days: {group_vision_caption_mode: ["eager_background", "pre_expiry_lazy"]},
        group_vision_coexistence_mode: {group_vision_caption_mode: ["eager_background", "pre_expiry_lazy"]},
        group_repeat_laya_confidence_threshold: {group_repeat_decision_engine: ["auto_jev", "laya_only"]},
        group_repeat_follow_probability: {group_repeat_decision_engine: ["probability", "auto_jev"]},
        group_repeat_interrupt_probability: {group_repeat_decision_engine: ["probability", "auto_jev"]},
        group_repeat_interrupt_probability_step: {group_repeat_decision_engine: ["probability", "auto_jev"]},
        group_repeat_interrupt_media_strategy: {
          group_repeat_interrupt_images: "__has_repeat_interrupt_image__",
        },
        group_repeat_interrupt_provider_id: {group_repeat_interrupt_mode: ["llm", "hybrid"]},
        group_repeat_interrupt_thinking_effort: {group_repeat_interrupt_mode: ["llm", "hybrid"]},
        group_repeat_interrupt_timeout_seconds: {group_repeat_interrupt_mode: ["llm", "hybrid"]},
        group_repeat_interrupt_speculative_prefetch: {group_repeat_interrupt_mode: ["llm", "hybrid"]},
        group_repeat_interrupt_prewarm_enabled: {group_repeat_interrupt_mode: ["llm", "hybrid"]},
        group_repeat_interrupt_cancel_after_other_msgs: {group_repeat_interrupt_mode: ["llm", "hybrid"]},
        group_repeat_interrupt_quote_on_interleave: {group_repeat_interrupt_mode: ["llm", "hybrid"]},
        group_lurking_persist_max_messages: {group_lurking_history_enabled: true},
        group_lurking_inject_max_messages: {group_lurking_history_enabled: true},
        group_lurking_dedupe_host_icl: {group_lurking_history_enabled: true},
      },
      searchAliases: {
        group_repeat_decision_engine: [
          "触发决策方式", "复读决策方式", "复读 Laya 决策", "固定概率", "自动优先 Laya", "仅 Laya 语义",
          "group_repeat_decision_engine",
        ],
        group_repeat_laya_confidence_threshold: [
          "Laya 触发置信门槛", "复读置信门槛", "复读 Laya 阈值", "group_repeat_laya_confidence_threshold",
        ],
        group_repeat_interrupt_cooldown_minutes: [
          "打断冷却间隔", "复读打断冷却", "防连刷冷却", "group_repeat_interrupt_cooldown_minutes",
        ],
        group_repeat_interrupt_images: [
          "打断图库", "图形化打断图库", "打断复读图片", "复读表情包挑选", "上传打断图",
          "group_repeat_interrupt_images",
        ],
        group_repeat_interrupt_media_strategy: [
          "有图时的出招方式", "图文随机混发", "先字后图连击", "仅发打断图",
          "group_repeat_interrupt_media_strategy",
        ],
        group_repeat_interrupt_mode: [
          "打断复读方式", "智能打断复读", "多句轮换", "人设即兴打断", "混合模式打断",
          "group_repeat_interrupt_mode",
        ],
        group_repeat_interrupt_text: [
          "打断复读语", "打断语池", "多句打断", "台词气泡池", "禁止复读",
          "group_repeat_interrupt_text",
        ],
        group_repeat_interrupt_provider_id: [
          "打断专用模型", "复读打断模型", "群复读模型", "group_repeat_interrupt_provider_id",
        ],
        group_repeat_interrupt_thinking_effort: [
          "打断思考强度", "复读打断思考", "思考强度", "group_repeat_interrupt_thinking_effort",
        ],
        group_repeat_interrupt_timeout_seconds: [
          "打断生成超时", "复读打断超时", "生成超时上限", "group_repeat_interrupt_timeout_seconds",
        ],
        group_repeat_interrupt_speculative_prefetch: [
          "提前抢跑", "N-1 预生成", "复读抢跑", "零延迟打断",
          "group_repeat_interrupt_speculative_prefetch",
        ],
        group_repeat_interrupt_prewarm_enabled: [
          "后台预热打断池", "预热人设打断池", "人设打断池", "group_repeat_interrupt_prewarm_enabled",
        ],
        group_repeat_interrupt_cancel_after_other_msgs: [
          "切话题自动取消", "复读打断取消条数", "防过时打断", "group_repeat_interrupt_cancel_after_other_msgs",
        ],
        group_repeat_interrupt_quote_on_interleave: [
          "中途插话自动引用", "插话引用复读", "打断自动引用", "group_repeat_interrupt_quote_on_interleave",
        ],
        sleep_mute_group_enabled: [
          "群聊睡眠静默", "睡眠静默群聊", "睡眠一键静默群聊", "睡着屏蔽群聊",
          "睡眠屏蔽群消息", "睡着不回群", "闭麦静听", "sleep_mute_group_enabled",
        ],
        sleep_mute_group_allow_wake: [
          "群聊睡眠静默", "睡眠静默破冰", "睡着允许@", "睡着紧急唤醒",
          "sleep_mute_group_allow_wake",
        ],
        group_lurking_history_enabled: [
          "自托管群历史", "群聊潜水历史", "群潜水持久化", "自托管群聊记录",
          "group_lurking_history_enabled",
        ],
        group_lurking_persist_max_messages: [
          "持久化最大消息数量", "群聊持久化条数", "潜水保留条数",
          "group_lurking_persist_max_messages",
        ],
        group_lurking_inject_max_messages: [
          "注入上下文最大消息数量", "群聊注入条数", "潜水注入上限",
          "group_lurking_inject_max_messages",
        ],
        group_lurking_dedupe_host_icl: [
          "去重群历史", "剥离重复群记录", "group_icl 去重",
          "group_lurking_dedupe_host_icl",
        ],
        group_vision_caption_mode: [
          "群图看图模式", "后台预看图", "先保鲜按需看图", "替代 image_caption", "group_vision_caption_mode",
        ],
        group_vision_provider_id: [
          "群聊看图模型", "群图视觉模型", "group_vision_provider_id",
        ],
        group_vision_timeout_seconds: [
          "看图超时秒数", "群图超时", "视觉模型超时", "group_vision_timeout_seconds",
        ],
        group_vision_max_concurrency: [
          "后台并发看图上限", "群图并发数", "group_vision_max_concurrency",
        ],
        group_vision_sticker_policy: [
          "群聊表情包看图策略", "表情包去重", "同图只看一次", "group_vision_sticker_policy",
        ],
        group_vision_thumb_cache_mb: [
          "防过期缩略图磁盘上限", "QQ 旧图保鲜缓存", "WebP 缩略图池", "group_vision_thumb_cache_mb",
        ],
        group_vision_thumb_ttl_days: [
          "缩略图保留天数", "群图保鲜天数", "group_vision_thumb_ttl_days",
        ],
        group_vision_coexistence_mode: [
          "与 AstrBot 看图共存策略", "智能避让 image_caption", "group_vision_coexistence_mode",
        ],
        group_interject_style_preset: [
          "主动插话风格档位", "傲娇高冷克制档", "tsundere_restrained", "群聊插话预设", "group_interject_style_preset",
        ],
        group_interject_dynamic_decay_enabled: [
          "动态衰减冷却", "插话动态衰减", "软上限", "dynamic_decay", "group_interject_dynamic_decay_enabled",
        ],
        group_interject_reply_now_threshold: [
          "此刻插话自然度门槛", "reply_now", "Laya 插话自然度", "group_interject_reply_now_threshold",
        ],
      },
      order: ["mention_force_reply_enabled", "enable_group_topic_threads", "group_topic_thread_max",
              "enable_group_social_context", "enable_group_mood_detection",
              "enable_group_roleplay_strength", "enable_group_moments",
              "enable_group_moment_portrait", "enable_group_joke_guard",
              "enable_group_persona_denoise",
              "enable_group_interjection", "group_interject_style_preset",
              "group_interject_dynamic_decay_enabled", "group_interject_reply_now_threshold",
              "group_interject_min_interval_minutes",
              "group_interject_max_daily", "enable_group_interjection_feedback",
              "group_interject_feedback_window_seconds",
              "enable_group_repeat_follow", "group_repeat_count_distinct_users_only",
              "group_repeat_trigger_threshold", "group_repeat_decision_engine",
              "group_repeat_laya_confidence_threshold", "group_repeat_interrupt_cooldown_minutes",
              "group_repeat_follow_probability",
              "group_repeat_interrupt_probability", "group_repeat_interrupt_probability_step",
              "group_repeat_window_seconds", "group_repeat_interrupt_mode",
              "group_repeat_interrupt_text", "group_repeat_interrupt_provider_id",
              "group_repeat_interrupt_thinking_effort", "group_repeat_interrupt_timeout_seconds",
              "group_repeat_interrupt_cancel_after_other_msgs",
              "group_repeat_interrupt_speculative_prefetch", "group_repeat_interrupt_prewarm_enabled",
              "group_repeat_interrupt_quote_on_interleave",
              "group_repeat_interrupt_images", "group_repeat_interrupt_media_strategy",
              "group_repeat_interrupt_image_path",
              "group_lurking_history_enabled", "group_lurking_persist_max_messages",
              "group_lurking_inject_max_messages", "group_context_max_age_hours",
              "group_lurking_dedupe_host_icl",
              "group_vision_caption_mode", "group_vision_provider_id",
              "group_vision_timeout_seconds", "group_vision_max_concurrency",
              "group_vision_sticker_policy", "group_vision_thumb_cache_mb",
              "group_vision_thumb_ttl_days", "group_vision_coexistence_mode",
              "enable_group_behavior_learning", "enable_group_behavior_imitation",
              "enable_group_behavior_feedback", "group_behavior_guidance",
              "sleep_mute_group_enabled", "sleep_mute_group_allow_wake"],
      /* 三条链各自独立：氛围参考有一层总闸，插话与跟读各有自己的总闸与预算。
         不分组的话，关掉总闸后调下面的数字会毫无反应，看着像坏了。 */
      sections: [
        {id: "direct_address", title: "明确点名", fields: ["mention_force_reply_enabled"]},
        {id: "behavior", title: "行为模仿", help: "",
         fields: ["enable_group_behavior_learning", "enable_group_behavior_imitation",
                  "enable_group_behavior_feedback", "group_behavior_guidance"]},
        {id: "topics", title: "群聊话题线", help: "按群与角色追踪近 90 分钟活跃话题，仅供当前回复上下文参考。",
         fields: ["enable_group_topic_threads", "group_topic_thread_max"]},
        {id: "atmosphere", title: "群聊氛围参考", help: "先开启总开关，再按需组合氛围倾向、扮演强度、名场面与发言者线索。",
         fields: ["enable_group_social_context", "enable_group_mood_detection",
                  "enable_group_roleplay_strength", "enable_group_moments",
                  "enable_group_moment_portrait"]},
        {id: "joke_guard", title: "玩笑护栏", help: "检测到群内明确不适或反对时，自动收敛接梗与玩笑尺度。",
         fields: ["enable_group_joke_guard"]},
        {id: "denoise", title: "表达去噪", help: "只影响说话的腔调，不改变原人格、身份与授权。",
         fields: ["enable_group_persona_denoise"]},
        {id: "interjection", title: "主动插话", help: "仅在开启总开关后生效，支持傲娇高冷克制档、动态衰减软上限、Laya 自然度门槛与群友反馈约束。",
         fields: ["enable_group_interjection", "group_interject_style_preset",
                  "group_interject_dynamic_decay_enabled", "group_interject_reply_now_threshold",
                  "group_interject_min_interval_minutes",
                  "group_interject_max_daily", "enable_group_interjection_feedback",
                  "group_interject_feedback_window_seconds"]},
        {id: "repeat", title: "复读（跟读／打断）", help: "跟读原句或按多句轮换／人设即兴／混合模式俏皮打断，支持 Laya 语义决策、图形化打断图库与图文混发策略。",
         fields: ["enable_group_repeat_follow", "group_repeat_count_distinct_users_only",
                  "group_repeat_trigger_threshold", "group_repeat_decision_engine",
                  "group_repeat_laya_confidence_threshold", "group_repeat_interrupt_cooldown_minutes",
                  "group_repeat_follow_probability",
                  "group_repeat_interrupt_probability", "group_repeat_interrupt_probability_step",
                  "group_repeat_window_seconds", "group_repeat_interrupt_mode",
                  "group_repeat_interrupt_text", "group_repeat_interrupt_provider_id",
                  "group_repeat_interrupt_thinking_effort", "group_repeat_interrupt_timeout_seconds",
                  "group_repeat_interrupt_cancel_after_other_msgs",
                  "group_repeat_interrupt_speculative_prefetch", "group_repeat_interrupt_prewarm_enabled",
                  "group_repeat_interrupt_quote_on_interleave",
                  "group_repeat_interrupt_images", "group_repeat_interrupt_media_strategy",
                  "group_repeat_interrupt_image_path"]},
        {id: "history", title: "群聊自托管上下文", help: "持久化保存群聊潜水消息并增量注入（仅上次发言后的新消息），重启不丢、不破 KV-Cache。",
         fields: ["group_lurking_history_enabled", "group_lurking_persist_max_messages",
                  "group_lurking_inject_max_messages", "group_context_max_age_hours",
                  "group_lurking_dedupe_host_icl"]},
        {id: "sleep_mute", title: "群聊睡眠静默", help: "入睡后暂停群聊互动，醒来后自动恢复。可为单个群聊单独设置。",
         fields: ["sleep_mute_group_enabled", "sleep_mute_group_allow_wake"]},
      ],
    },
    /* 主动联系全局默认，也是最长的一个分区（174 项 / 24 段）。
       它此前四个触点全缺，92 个字段在任何页面上都点不到；段落声明在这里，
       段落之外的字段会被内核悄悄附到最后一段，所以 order 由段落拼出来。 */
    "proactive.contact": {
      title: "主动联系偏好",
      note: "全局默认；个人偏好在私聊用户页调整。",
      scopeNote: "全局默认设置",
      labels: {
        enabled: "允许主动联系",
        automatic_enabled: "启用后台自动联系",
        note: "补充联系偏好",
        interval_seconds: "两次联系至少间隔（秒）",
        idle_seconds: "对话结束后至少等候（秒）",
        event_max_age_seconds: "近况素材与关系线索有效时长（秒）",
        max_contacts_24h: "每个私聊窗口每日最多实际联系（条）",
        unanswered_slowdown_start: "连续未回应几次后开始放慢",
        unanswered_pause_after: "连续未回应几次后暂停（0 表示不暂停）",
        unanswered_max_interval_multiplier: "放慢后的最大间隔倍数",
        proactive_intensity_preset: "主动节奏档位",
        proactive_intensity_body_chars: "单条主动消息字数提示（0 表示按档位）",
        enable_proactive_burst: "允许连发续话",
        proactive_burst_max_messages: "一轮最多连发几条",
        proactive_burst_gap_min_seconds: "连发最短间隔（秒）",
        proactive_burst_gap_max_seconds: "连发最长间隔（秒）",
        proactive_hour_activity_enabled: "按本地小时曲线加权",
        proactive_hour_activity_curve: "24 小时活跃曲线（24 个 0.05–2 的权重）",
        proactive_closing_grace_minutes: "一轮结束后的静默时长（分钟）",
        proactive_closing_contacts_threshold: "连续联系几条后进入静默",
        proactive_share_probability: "分享自己生活与作品的概率（%）",
        quiet_enabled: "启用免打扰时段",
        quiet_start: "免打扰开始",
        quiet_end: "免打扰结束",
        quiet_timezone: "免打扰时区",
        cross_platform_quiet_scope: "跨平台活跃防打扰范围",
        cross_platform_quiet_seconds: "跨平台活跃静默时长（秒）",
        pause_until: "暂缓全部联系至（ISO 时间）",
        dedup_enabled: "启用重复抑制",
        dedup_last_message_enabled: "与角色最后一条回复比对",
        dedup_last_message_window_minutes: "最后一条回复的回看窗口（分钟）",
        dedup_sent_window_minutes: "已发同类内容的不重复时长（分钟）",
        dedup_weather_window_minutes: "天气与预警内容的不重复时长（分钟）",
        dedup_min_shared_tokens: "短话题最少共享词数",
        dedup_min_overlap_ratio: "长话题最低重叠比例",
        dedup_policies: "启用的去重路线",
        cache_sharing_proactive: "主动消息复用前台纯净角色前缀",
        cache_sharing_history_turns: "缓存共享附带的最近真实对话轮数",
        silence_min_confidence: "开口置信度门槛（0–1）",
        silence_feedback_penalty: "沉默反馈降权（0–1）",
        enable_llm_proactive_persona_judge: "草稿发出前做人格复核",
        proactive_persona_judge_threshold: "复核通过分阈值",
        proactive_persona_judge_cache_minutes: "复核结果缓存时长（分钟）",
        proactive_persona_judge_exempt_purposes: "免复核的契机",
        ...purposeLabels("enabled", "允许这类联系"),
        ...purposeLabels("weight", "相对权重"),
        ...purposeLabels("pause_until", "暂缓至（ISO 时间）"),
        ...purposeLabels("guidance_mode", "本轮指导模式"),
        ...purposeLabels("guidance_prompt", "自定义本轮指导"),
        enable_daily_greetings: "启用每日问候",
        greeting_morning_window: "早间问候窗口",
        greeting_noon_window: "午间问候窗口",
        greeting_evening_window: "晚间问候窗口",
        custom_anchor_windows: "自定义问候/锚点时段",
        greeting_idle_minutes: "问候前至少安静（分钟）",
        allow_insomnia_night_message: "允许深夜失眠时段开口",
        insomnia_night_start: "失眠时段开始",
        insomnia_night_end: "失眠时段结束",
        insomnia_night_daily_limit: "失眠夜每日最多开口（次）",
        insomnia_require_sleep_state: "只在睡不着的状态下开口",
        morning_chain_enabled: "启用晨间起床链",
        morning_role_greeting_enabled: "允许角色醒来后先问候",
        morning_nudge_enabled: "允许清醒确认提醒",
        routine_learning_enabled: "学习并使用起床习惯",
        wake_require_device_evidence: "清醒确认需要设备证据",
        wake_morning_start: "起床窗口开始",
        wake_morning_end: "起床窗口结束",
        morning_nudge_delay_minutes: "醒来后多久再提醒（分钟）",
        morning_nudge_max_attempts: "每次起床最多提醒次数",
        routine_window_days: "学习起床习惯的天数",
        wake_contact_window_minutes: "醒来后允许联系的窗口（分钟）",
        wake_contact_min_confidence: "清醒迹象最低可信度（%）",
        wake_contact_max_daily: "每天最多清醒确认提醒（次）",
        morning_wake_confidence_floor: "预测起床窗口的最低可信度",
        meal_checkin_enabled: "启用饭点话题",
        meal_lunch_time: "午餐大致时刻",
        meal_dinner_time: "晚餐大致时刻",
        meal_care_followup_minutes: "饭点后可接话窗口（分钟）",
        date_checkin_enabled: "启用生日与纪念日问候",
        date_checkin_time: "重要日子问候时刻",
        date_event_window_minutes: "重要日子问候有效窗口（分钟）",
        important_date_lookahead_days: "提前几天开始留意",
        weather_checkin_enabled: "定时天气问候",
        weather_checkin_time: "天气问候时刻",
        weather_event_window_minutes: "定时天气问候有效窗口（分钟）",
        weather_change_enabled: "天气突变时联系",
        weather_sample_minutes: "天气采样间隔（分钟）",
        official_weather_alert_enabled: "转发官方气象预警",
        official_alert_poll_minutes: "预警轮询间隔（分钟）",
        official_alert_min_severity: "最低预警级别",
        news_share_enabled: "启用新闻分享源",
        news_source_kind: "资讯来源类型",
        news_source_uid: "B 站 UID",
        news_source_url: "RSS / HTTPS JSON 地址",
        news_check_interval_minutes: "资讯检查间隔（分钟）",
        news_daily_hot_read_enabled: "启用每日热榜",
        news_hot_sources: "热榜来源",
        news_hot_result_count: "热榜每次取几条",
        web_exploration_enabled: "启用网络探索",
        web_exploration_interests: "探索兴趣词",
        web_exploration_min_interval_hours: "两次探索最短间隔（小时）",
        web_exploration_result_count: "每次探索取几条",
        external_event_self_link_enabled: "允许外部事件关联自身经历",
        external_event_self_link_weight: "关联权重",
        external_event_self_link_cooldown_hours: "两次关联最短间隔（小时）",
        balance_awareness_enabled: "允许因余额变化联系",
        balance_include_amount_in_message: "消息里带上具体金额",
        balance_currency_label: "货币单位文字",
        balance_low_threshold: "余额偏低阈值（绝对值）",
        balance_critical_threshold: "余额危险阈值（绝对值）",
        balance_low_percent_threshold: "余额偏低阈值（百分比）",
        balance_critical_percent_threshold: "余额危险阈值（百分比）",
        balance_check_interval_minutes: "余额检查间隔（分钟）",
        balance_message_cooldown_hours: "两次余额提醒最短间隔（小时）",
        screen_glance_enabled: "启用屏幕观察联系",
        screen_glance_daily_limit: "每日最多观察（次）",
        screen_glance_cooldown_minutes: "两次观察最短间隔（分钟）",
        screen_glance_goodnight_enabled: "晚安后主动看一眼",
        screen_glance_goodnight_delay_minutes: "晚安后等待时长（分钟）",
        screen_glance_followup_enabled: "未回应时补看一眼",
        screen_glance_followup_after_minutes: "未回应多久后补看（分钟）",
        screen_glance_followup_cooldown_minutes: "两次补看最短间隔（分钟）",
        voice_action_enabled: "允许主动发语音",
        voice_action_max_chars: "语音转写最长字数",
        voice_action_cooldown_minutes: "两条语音最短间隔（分钟）",
        poke_action_enabled: "允许主动戳一戳",
        poke_action_daily_limit: "每日最多戳一戳（次）",
        poke_action_cooldown_minutes: "两次戳一戳最短间隔（分钟）",
        appointment_lead_minutes: "约定前多久开口（分钟）",
        appointment_lag_minutes: "约定到点后仍可补说（分钟）",
        appointment_pre_silence_minutes: "约定前的静默时长（分钟）",
        reminder_persona_voice_enabled: "自然人格开口提醒（默认关闭）",
        reminder_followup_enabled: "未回复温和追催（默认关闭）",
        reminder_followup_interval_minutes: "追催间隔（分钟）",
        reminder_followup_max_count: "最多追催次数",
        contact_followup_after_minutes: "接回旧话题前的等待时间（分钟）",
        contact_followup_cooldown_minutes: "接回旧话题的冷却时间（分钟）",
        generation_history_limit: "主动消息参考的近期对话轮数",
        generation_mode: "主动消息生成方式",
        compose_protocol: "主动消息起草协议",
        planning_history_material_limit: "两阶段规划历史材料上限（项）",
        writing_history_material_limit: "两阶段写作历史材料上限（项）",
        proactive_expression_style: "主动消息表达风格",
        proactive_cadence_engine: "主动节奏语义辅助引擎",
        history_max_chars: "历史材料最长字数",
        important_dates: "自定义重要日期（JSON）",
        style_prompt: "主动开口的风格补充",
        expression_prompt: "主动表达模板",
        news_sharing_prompt: "新闻分享模板",
        length_prompt: "主动篇幅模板",
        news_length_prompt: "新闻篇幅模板",
      },
      /* 只写「这一项为什么重要」和它跟别项的关系；单位已在标签里。 */
      helps: {
        enabled: "设置全局默认；个人偏好与主动联系授权在私聊用户页调整。",
        automatic_enabled: "关闭时资讯、天气、余额、屏幕这些自动契机都不再发起；提醒与约定由日程自己负责，不受这里影响。",
        note: "写成自己的话，作为联系偏好写进提示词；不改变权限、频率或去重。",
        interval_seconds: "两次主动开口之间的最短间隔；连续未回应的次数越多，实际间隔按下面的倍数放大。",
        idle_seconds: "收到消息或送达回复后，重新计算这段安静时间。",
        event_max_age_seconds: "角色活动、日记、近期私聊材料和旧式关系线索只在这段时间内有效；不限制主动跟进或未完话头，也不覆盖日程、天气和预警来源的有效期。",
        max_contacts_24h: "按当前私聊窗口免打扰时区的本地自然日统计已确认发送的联系。待回执发送暂时占用，明确未发送、失败或取消后释放；模型跳过不计入实际联系。",
        unanswered_slowdown_start: "从这里开始，每多一次未回应就多放慢一档。",
        unanswered_pause_after: "连续未回应达到该次数后停止常规联系，直到对方再次开口；0 表示不暂停。",
        unanswered_max_interval_multiplier: "放慢的上限倍数，避免间隔无限增长。",
        proactive_intensity_preset: "关闭档位暂停自动联系。自定义档位沿用已配置的间隔、等候和连发设置。",
        proactive_intensity_body_chars: "0 表示使用档位自带的长短提示。",
        enable_proactive_burst: "连发只接着一条普通话题继续：提醒、预警、问候与分享不会拖出一串消息。",
        proactive_burst_max_messages: "一轮的总条数上限；档位要求的条数更少时以档位为准。",
        proactive_burst_gap_min_seconds: "启用连发后，回复送达到下一次主动联系也要满足此下限。",
        proactive_burst_gap_max_seconds: "比最小值小时按最小值处理。",
        proactive_hour_activity_enabled: "关闭时保持固定的时段网格，不做小时加权。",
        proactive_hour_activity_curve: "必须写满 24 个数字（0.05–2.00），按免打扰时区的小时对齐；数量不对会被拒绝，而不是悄悄回退到默认曲线。",
        proactive_closing_grace_minutes: "连续联系达到下面的条数后，安静这段时间再恢复普通机会；0 表示不进入收尾静默。",
        proactive_closing_contacts_threshold: "一轮连续联系达到该条数即进入收尾静默。",
        proactive_share_probability: "只作用于「分享自己的生活」与「作品与阅读」两类契机；提醒与预警不受影响，100 表示每次都发。",
        quiet_enabled: "免打扰时段内不会开口，这是全局时段，不区分契机。",
        quiet_start: "24 小时制，形如 23:00；与结束时间相同表示全天免打扰。",
        quiet_end: "可以早于开始时间，表示跨午夜。",
        quiet_timezone: "IANA 时区名，如 Asia/Shanghai；小时活跃曲线也按这个时区对齐。",
        cross_platform_quiet_scope: "控制跨平台聊天活跃时如何防打扰另一端主动联系：推荐保持「仅已关联同人账号」（100% 多用户安全，即使主动渠道为不共享仍生效）；「同角色全部私聊」仅限单人自用 Bot。",
        cross_platform_quiet_seconds: "同一人在另一平台刚聊完后，本端至少静默多少秒不发起新主动话题（0–86400）；0 表示跟随「对话结束后至少等候」。",
        pause_until: "留空取消全局暂停；个人暂停仍生效。时间需带时区，形如 2026-09-28T12:00:00+00:00。",
        dedup_enabled: "关闭时不再做任何内容去重，重复话题会照常发出。",
        dedup_last_message_enabled: "与角色最后一条回复比对，避免把刚说过的话再说一遍。",
        dedup_last_message_window_minutes: "只回看这段时间内角色的最后一条回复。",
        dedup_sent_window_minutes: "这段时间内发过相同内容的联系不会重发。",
        dedup_weather_window_minutes: "天气问候、天气突变与官方预警共用这条更长的窗口。",
        dedup_min_shared_tokens: "短话题的判定门槛；共享词数不够就判为新话题。",
        dedup_min_overlap_ratio: "比较长话题时参考词面重叠比例。设为 0 时按场景和语义判断。",
        dedup_policies: "逗号分隔的路线名，只能填 semantic、content_fingerprint、life_event、event_revision、event_anchor、conversation_anchor、daily_slot；写错或重复会被拒绝。",
        cache_sharing_proactive: "开启后，主动起草与人格复核会复用稳定角色前缀和去重后的近期对话，并保留本轮上下文素材。",
        cache_sharing_history_turns: "缓存共享主动消息携带的最近真实消息条数（0–24），默认 8。",
        silence_min_confidence: "模型给出的把握低于这个门槛时，这次机会记为沉默而不发送；0 表示不设门槛。",
        silence_feedback_penalty: "被忽略或打断后，同类机会的权重按这个幅度下调。",
        enable_llm_proactive_persona_judge: "草稿写完后先由模型复核是否符合人格；复核不通过就丢弃这条草稿。",
        proactive_persona_judge_threshold: "复核分低于该阈值即不通过。",
        proactive_persona_judge_cache_minutes: "相同草稿在这段时间内复用复核结论，避免反复调用模型。",
        proactive_persona_judge_exempt_purposes: "逗号分隔的契机名，可填 affection、care、play、repair、chat、greeting、life、creation、news、followup、invitation、reminder、environment、meal、screen。",
        ...Object.fromEntries(CONTACT_PURPOSES.flatMap(([, name, label]) => [
          [name + ".enabled", `控制「${label}」这一类契机是否参与主动联系候选生成与调度；关闭后不再主动发起此类联系，个人偏好仍可在私聊用户页单独调整。`],
          [name + ".pause_until", "留空取消该契机的全局暂停；个人暂停仍生效。时间需带时区。"],
          [name + ".guidance_mode", `控制「${label}」在主动联系本轮表达指导中的内置表达/提问引导：沿用内置默认、自定义或关闭；今日已发次数、对方回应状态、来源核验与 send/skip 协议始终保留。`],
          [name + ".guidance_prompt", `当「${label}」本轮指导模式设为自定义时生效（最多 2000 字）；仅用于引导该契机的表达方向，不覆盖事实与安全边界。`],
        ])),
        enable_daily_greetings: "关闭时三个问候窗口都不再开口。",
        greeting_morning_window: "本地时间 HH:MM-HH:MM，必须当天内结束，不能跨午夜。",
        greeting_noon_window: "本地时间 HH:MM-HH:MM，必须当天内结束，不能跨午夜。",
        greeting_evening_window: "本地时间 HH:MM-HH:MM，必须当天内结束，不能跨午夜。",
        custom_anchor_windows: "留空沿用默认三档；需要额外轻碰面时段时可按逗号填写，如「午茶 15:30-16:20, 睡前 22:00-22:30」（当天内 HH:MM-HH:MM，最多 6 组，遵循免打扰与睡眠缓冲）。",
        greeting_idle_minutes: "对方刚说过话的这段时间里不问候，避免打断；0 表示不等待。",
        allow_insomnia_night_message: "深夜开口单独受这条总闸控制，默认关闭；它不会绕过免打扰与暂停。",
        insomnia_night_start: "24 小时制，形如 23:00；可以晚于结束时间表示跨午夜，两者相同表示不设深夜窗口。",
        insomnia_night_end: "深夜窗口按每日次数等分，每一份最多开口一次。",
        insomnia_night_daily_limit: "0 表示不在深夜开口。",
        insomnia_require_sleep_state: "开启后只有角色确实处于睡不着的状态（角色状态里的睡眠线索）才会开口。",
        morning_chain_enabled: "晨间链关闭时，不会生成角色醒来问候或清醒确认提醒。",
        morning_role_greeting_enabled: "角色醒来后可以先自然问候；这不是对用户已醒的判断。",
        morning_nudge_enabled: "只有起床证据通过窗口、可信度、去重和新输入检查后，才允许发一次确认提醒。",
        routine_learning_enabled: "从近期有效的起床记录学习窗口；关闭后仍可使用手动窗口，不再更新习惯。",
        wake_require_device_evidence: "开启后清醒确认必须包含已授权设备来源的证据。",
        wake_morning_start: "本地时间 HH:MM，起床预测与清醒确认只在该窗口开始后考虑。",
        wake_morning_end: "本地时间 HH:MM，必须晚于开始；窗口结束后不会翻旧账。",
        morning_nudge_delay_minutes: "检测到清醒后等待这段时间再确认，给对方自然开口的机会。",
        morning_nudge_max_attempts: "每个起床事件最多提醒几次；0 表示不提醒。",
        routine_window_days: "使用最近多少天的作息样本；样本不足时采用保守默认窗口。",
        wake_contact_window_minutes: "清醒确认只在起床迹象出现后的这段时间内有效。",
        wake_contact_min_confidence: "低于此值的清醒迹象只记录诊断，不触发主动联系。",
        wake_contact_max_daily: "按本地日限制清醒确认提醒次数，避免反复打扰。",
        morning_wake_confidence_floor: "低于此可信度的历史作息预测不会生成晨间候选。",
        meal_checkin_enabled: "关闭时两个饭点都不再产生话题机会。",
        meal_lunch_time: "按免打扰时区解释，24 小时制，形如 12:00；实际机会会在前后小幅浮动，且可能整日跳过。",
        meal_dinner_time: "按免打扰时区解释，24 小时制，形如 18:00；实际机会会在前后小幅浮动，且可能整日跳过。",
        meal_care_followup_minutes: "这段窗口内角色仍可自然接一句；如果语境不合适，可以直接跳过。",
        date_checkin_enabled: "关闭时不再主动提及生日与纪念日。",
        date_checkin_time: "按免打扰时区解释，24 小时制，形如 09:00。",
        date_event_window_minutes: "到达重要日子问候时刻后，这段窗口内允许发出问候；超出窗口则当天不再补发。默认 45 分钟，允许 5–240。",
        important_date_lookahead_days: "提前这几天开始留意；0 只在当天问候。生日与纪念日自动读取：角色生日在人物设定中维护，对方生日或纪念日在关系与权限资料中维护，重要互动纪念日由每日反思自动创建。",
        weather_checkin_enabled: "按下面的时刻取一次当前天气并问候；需要先在感知页设置角色地点。",
        weather_checkin_time: "按免打扰时区解释，24 小时制，形如 08:30。",
        weather_event_window_minutes: "到达定时天气问候时刻后，这段窗口内允许发出天气问候；超出窗口则当天不再补发。默认 45 分钟，允许 5–240。",
        weather_change_enabled: "在两次采样之间天气变化明显时才有机会开口。",
        weather_sample_minutes: "采样越密越容易发现突变，但也会更频繁地读取天气。",
        official_weather_alert_enabled: "只转发角色地点所属区域的官方预警；需要先在感知页设置角色的预警城市与区域。",
        official_alert_poll_minutes: "轮询间隔；数据源凭据由插件环境配置提供，没配好时预警源不会就绪。",
        official_alert_min_severity: "低于所选级别的预警不转发；「不限制」表示全部转发。",
        news_share_enabled: "只有来源类型不是搜索或热榜时，这个总闸才决定资讯契机是否开启。",
        news_source_kind: "类型与下面的 UID / 地址必须匹配：B 站动态要 UID，RSS 与 HTTPS JSON 要地址。",
        news_source_uid: "仅在来源类型为 B 站动态时填写，十进制数字。",
        news_source_url: "仅在来源类型为 RSS / Atom 或 HTTPS JSON 时填写，必须是 https 地址。",
        news_check_interval_minutes: "最短检查间隔；网络探索还会额外受它自己的最短间隔约束。",
        news_daily_hot_read_enabled: "来源类型为热榜时，这个总闸决定热榜契机是否开启。",
        news_hot_sources: "逗号分隔，只能填 weibo 或 hackernews，且不能重复；留空会被拒绝。",
        news_hot_result_count: "每次读取热榜取前几条。",
        web_exploration_enabled: "独立按兴趣与近期节点执行后台网络探索，可与 RSS / B 站 / 热榜等资讯来源并行启用；来源类型设为搜索时也控制搜索资讯源。",
        web_exploration_interests: "写成一串兴趣词，作为搜索词与筛选参考；不改变任何外部发送。",
        web_exploration_min_interval_hours: "两次探索之间的最短间隔，避免反复抓取同一个主题。",
        web_exploration_result_count: "每次探索最多读取几条结果。",
        external_event_self_link_enabled: "关闭后外部事件不会与角色自己的经历联系起来说。",
        external_event_self_link_weight: "与其它候选竞争时的权重；越大越容易被选中。",
        external_event_self_link_cooldown_hours: "这段时间内不重复做同一种关联。",
        balance_awareness_enabled: "关闭时余额变化不再作为开口理由。",
        balance_include_amount_in_message: "开启后可以把具体金额说进消息里；这里说的是服务经费，不是对方的欠款。",
        balance_currency_label: "金额后面的单位文字，不超过 20 字。",
        balance_low_threshold: "剩余额度低于该值判为「偏低」。",
        balance_critical_threshold: "剩余额度低于该值判为「危险」；与偏低阈值同时生效时取更小的一条。",
        balance_low_percent_threshold: "按剩余比例判断偏低；总额未知时只看绝对值。",
        balance_critical_percent_threshold: "按剩余比例判断危险；与偏低比例同时生效时取更小的一条。",
        balance_check_interval_minutes: "多久读一次余额状态。",
        balance_message_cooldown_hours: "两次余额提醒之间的最短间隔，避免反复提同一件事。",
        screen_glance_enabled: "总闸；关闭时下面三条链路都不起作用。",
        screen_glance_daily_limit: "每天最多主动观察几次；0 表示不观察。",
        screen_glance_cooldown_minutes: "两次观察之间的最短间隔。",
        screen_glance_goodnight_enabled: "晚安之后隔一段时间看一眼对方是否已经休息。",
        screen_glance_goodnight_delay_minutes: "晚安后等待多久再看；太短会显得在盯着。",
        screen_glance_followup_enabled: "说出的话一段时间没有回应时，看一眼再决定要不要补一句。",
        screen_glance_followup_after_minutes: "未回应多久之后才看这一眼。",
        screen_glance_followup_cooldown_minutes: "两次补看之间的最短间隔，避免连续窥屏。",
        voice_action_enabled: "需要语音能力可用；只影响主动发出的语音，不影响回复里的语音。",
        voice_action_max_chars: "语音只念这段长度的文本，超出部分会被截断，空白会合并成空格。",
        voice_action_cooldown_minutes: "两条主动语音之间的最短间隔；0 表示不按间隔限制。",
        poke_action_enabled: "需要平台支持戳一戳；关闭时不使用这个动作。",
        poke_action_daily_limit: "每天最多主动戳几次，按免打扰时区的零点归零；0 表示不使用。",
        poke_action_cooldown_minutes: "两次戳一戳之间的最短间隔；0 表示不按间隔限制。",
        appointment_lead_minutes: "约定开始前多久开口；0 表示到点才说。",
        appointment_lag_minutes: "约定开始后仍可补说的时长；超出后这次机会直接作废，不会翻旧账。",
        appointment_pre_silence_minutes: "约定前的这段时间里不发别的主动消息，避免刚提醒完又被别的话题盖过；0 表示不静默。",
        reminder_persona_voice_enabled: "开启后，私聊定时提醒会由角色按当前人格与近期语境自然开口（进入对话上下文与记忆，并由插件现有语音策略决定文字或语音）；默认关闭以保持原样发送提醒原文。",
        reminder_followup_enabled: "需先开启「自然人格开口提醒」；提醒发出后若对方尚未回复，按间隔温和追催，收到对方任意回复后立即停止。",
        reminder_followup_interval_minutes: "提醒发出后未收到回复时，等待多久发出下一次温和追催（3–120 分钟）。",
        reminder_followup_max_count: "单次到期提醒未获回复时最多温和追催几次（1–5 次）；达到上限、超时或对方回复即停止。",
        contact_followup_after_minutes: "原主动消息确认送达后，至少等候多久才考虑接回；新消息到达或原话失效时不会触发。",
        contact_followup_cooldown_minutes: "两次接回旧话题之间的最短间隔；从最近一次接回记录计算。",
        generation_history_limit: "按一轮对话计数，同一轮的分段会合并；默认 8 轮，安全上限 64 轮，仍受上下文字数预算约束；0 表示不带入近期对话。",
        generation_mode: "决定主动消息按单阶段直接起草（single）还是先规划切口再写作（two_stage）。",
        compose_protocol: "多轮热续写在规划通过后直接复用前台私聊的完整角色档案与近期多轮对话自然续写纯文本，提升拟人语感与前缀缓存命中（若已配置规划模型，即使生成方式设为「一次调用」也会自动先完成规划再续写）；官方预警、余额提醒与管理诊断始终保留结构化协议。经典结构化 JSON 保持原有 JSON 起草方式。",
        planning_history_material_limit: "两阶段模式下，规划阶段最多带入的历史材料项数（安全上限 24 项，0 表示停用）；同时受上方近期对话轮数与历史字数总预算约束。",
        writing_history_material_limit: "两阶段模式下，写作阶段最多带入的历史材料项数（安全上限 24 项，0 表示停用）；同时受上方近期对话轮数与历史字数总预算约束。",
        proactive_expression_style: "「真人随口」允许 5–25 字独立短句、观察碎片与自然陈述收尾；「经典完整」保留原有较完整的展开写法。",
        proactive_cadence_engine: "「自动优先 Laya JEV」检测到可用 Laya / JEV 时自动辅助选姿态与筛查 AI 味，未配置或离线时静默回退本地规则绝不消耗付费 LLM；「轻量 LLM 辅助」复用任务路由里的轻量模型；「仅本地规则」只运行零耗时本地防单调规则。",
        history_max_chars: "这些历史材料的总字数上限，防止挤占本轮上下文。",
        important_dates: "JSON 数组格式的自定义重要日期（最多 32 项）；常规生日与纪念日已自动从角色设定和关系资料读取。",
        style_prompt: "用你自己的话补充主动开口的风格；留空使用默认。",
        expression_prompt: "主动联系的表达方式；保存后替换该段模板。",
        news_sharing_prompt: "新闻分享时使用的表达模板；保存后替换该段模板。",
        length_prompt: "篇幅模板需保留 {chars}，它会替换为当前总字数。",
        news_length_prompt: "新闻篇幅模板需保留 {chars}，所有气泡合计使用该字数。",
      },
      /* 枚举字段在注册表里都是 TEXT，取值合法性由 ContactField / NewsSource 校验；
         选项必须与后端常量一致，否则保存会被拒。 */
      choices: {
        cross_platform_quiet_scope: {
          linked_only: "仅已关联同人账号（推荐 · 多用户安全）",
          off: "关闭跨平台防打扰",
          same_role_private: "同角色全部私聊（仅限单人自用 Bot）",
        },
        proactive_intensity_preset: {off: "关闭自动联系", custom: "自定义", balanced: "均衡", high_private: "私聊更主动",
                                     high_group: "群聊更主动", live: "高频"},
        news_source_kind: {host: "默认数据源", disabled: "停用资讯源", bilibili: "B 站动态",
                           rss: "RSS / Atom", json: "HTTPS JSON", search: "网络搜索",
                           hot: "热榜"},
        official_alert_min_severity: {"": "不限制（全部转发）", minor: "蓝色 · 一般",
                                      moderate: "黄色 · 较重", severe: "橙色 · 严重",
                                      extreme: "红色 · 特别严重"},
        ...Object.fromEntries(CONTACT_PURPOSES.map(([, name]) => [
          name + ".guidance_mode",
          {default: "沿用内置默认", custom: "自定义本轮指导", off: "关闭内置表达/提问引导"},
        ])),
        generation_mode: {single: "单阶段直接起草", two_stage: "两阶段先规划再写作"},
        compose_protocol: {
          reactive_continuation_v2: "多轮热续写（推荐·复用前台缓存与语感）",
          legacy_json: "经典结构化 JSON",
        },
        proactive_expression_style: {casual_im: "真人随口（推荐）", classic_full: "经典完整"},
        proactive_cadence_engine: {auto_jev: "自动优先 Laya JEV（推荐）",
                                   llm: "轻量 LLM 辅助（复用任务路由）",
                                   rules_only: "仅本地规则"},
      },
      searchAliases: {
        quiet_timezone: ["免打扰独立时区", "节律盘时区", "用户时区"],
        cross_platform_quiet_scope: ["跨平台防打扰", "跨平台活跃防打扰", "QQ微信防撞车", "跨端防打扰", "linked_only", "same_role_private"],
        cross_platform_quiet_seconds: ["跨平台静默时长", "跨端静默秒数", "跨平台冷却", "QQ聊天微信不发"],
        compose_protocol: ["主动消息起草协议", "多轮热续写", "主动热续写", "热续写", "纯文本主动", "复用前台语感", "compose_protocol", "reactive_continuation_v2", "legacy_json"],
        custom_anchor_windows: ["自定义问候时段", "自定义锚点", "轻碰面时段", "双人默契时段", "custom_anchor_windows"],
        proactive_expression_style: ["真人随口", "经典完整", "短句", "随口", "主动表达风格", "casual_im", "classic_full"],
        proactive_cadence_engine: ["节奏辅助", "语义辅助", "Laya JEV", "JEV", "防单调", "去AI味", "AI味", "仅本地规则", "轻量LLM", "auto_jev", "rules_only"],
      },
      /* 旧版强度档位使用 manual / standard / active / group / online 等写法；
         它们仍是后端接受的别名，但选项只列规范档位。读回时归一后再校验。 */
      normalizeDraft: normalizeContactDraft,
      /* 时刻用时间控件（值仍是字符串）；时区、时间点、清单这类短文本声明成单行，
         否则内核按 TEXT 默认画成多行框。 */
      inputs: {
        ...Object.fromEntries(CONTACT_PAUSE_FIELDS.map(name => [name, "line"])),
        quiet_timezone: "line",
        greeting_morning_window: "line", greeting_noon_window: "line", greeting_evening_window: "line",
        custom_anchor_windows: "line",
        news_source_uid: "line", news_source_url: "line", news_hot_sources: "line",
        dedup_policies: "line", proactive_persona_judge_exempt_purposes: "line",
        balance_currency_label: "line",
        quiet_start: "time", quiet_end: "time", meal_lunch_time: "time", meal_dinner_time: "time",
        weather_checkin_time: "time", date_checkin_time: "time",
        insomnia_night_start: "time", insomnia_night_end: "time",
        wake_morning_start: "time", wake_morning_end: "time",
      },
      audit: contactAudit,
      sections: CONTACT_SECTIONS,
      navigationLimit: CONTACT_SECTIONS.length,
      /* order 由段落拼出来：手写一份 174 项的 order 只会与段落声明漂移，
         而漂移的表现是「字段没有控件」或「同一个字段出现两次」，都不报错。 */
      order: CONTACT_SECTIONS.flatMap(section => section.fields),
    },
    /* QQ 空间：角色级的公开动作开关、节流，以及七个主题各自的发布条件。
     *
     * 这一组里**没有凭据字段**，一个都没有：登录态由宿主账号或手动放置的凭据
     * 提供，页面上只能刷新它，不能在这里填。所以这些项回答三件事——角色能不能
     * 在空间里公开动作（总闸 + 三个能力开关）、一轮能做多少（间隔、条数、
     * 每日上限），以及一条说说要满足什么条件才发得出去（主题判定 + 七个主题）。
     * 值按角色共享，窗口层只作为旧值的回落，
     * 卡片右上角由内核显示实际写入层，无需另外声明 scopeNote。
     *
     * 七个主题各 5 项由下面两张表拼出来——所有字段名手写一遍，
     * 漏一个不会有任何报错，只会让审计
     * 报「没有控件声明」；场景取值也必须与后端 topics.py 的 TOPIC_SPECS 一致，
     * 多写一个合法的场景 id 会在后端整组校验时被拒（那个场景不属于这个主题）。 */
    qzone: {
      title: "QQ 空间设置",
      note: "决定角色的 QQ 空间能力放不放行公开动作、一轮能做多少，以及发说说前必须确定的主题与场景。关闭总闸时下面几项都不起作用；登录凭据不在这一组里维护。",
      labels: {
        enabled: "启用 QQ 空间",
        like_enabled: "允许给空间动态点赞",
        comment_enabled: "允许回复空间评论",
        publish_enabled: "允许在空间发说说",
        qzone_gate_engine: "空间动态与评论智能门控",
        auto_feed_enabled: "定时浏览好友动态",
        auto_feed_interval_minutes: "浏览好友动态间隔（分钟）",
        feed_recent_posts: "每次刷空间读取条数",
        comment_recent_posts: "回复前回看自己的说说条数",
        owner_uin: "主人 QQ 号",
        action_min_interval_minutes: "两次同类公开动作最短间隔（分钟）",
        max_actions_per_tick: "单轮公开动作上限",
        daily_limits_enabled: "启用每日次数限制",
        publish_max_daily: "每日说说上限",
        topic_auto_enabled: "允许模型自行发布",
        topic_require_confirmation: "主题必须人工确认",
        topic_prompt_guidance: "补充表达指引",
        life_publish_enabled: "启用生活说说",
        life_publish_active_hours: "自动发布与浏览时段（角色时区）",
        life_publish_probability: "每次检查的素材评估概率",
        life_publish_review_enabled: "复核 Laya 跳过的生活片段",
        life_publish_min_interval_hours: "两条生活说说最短间隔（小时）",
        life_publish_max_daily: "生活说说每日上限",
        life_publish_retry_minutes: "生活说说失败重试间隔（分钟）",
        life_publish_respect_sleep: "睡眠时暂停检查生活说说",
        life_publish_diary_lookback_days: "生活说说回看日记天数",
        life_publish_style_preset: "生活说说文风",
        life_publish_length_rhythm: "生活说说篇幅",
        life_publish_allow_photo_only: "允许只发配图",
        life_publish_image_route: "生活说说生图路线",
        life_publish_style_prompt: "生活说说风格补充",
        ...Object.fromEntries(QZONE_TOPIC_SECTIONS.flatMap(({prefix, title}) => [
          [prefix + "_enabled", title + " · 启用"],
          [prefix + "_scenes", title + " · 允许的场景"],
          [prefix + "_min_confidence", title + " · 置信度门槛"],
          [prefix + "_daily_max", title + " · 每日上限"],
          [prefix + "_cooldown_minutes", title + " · 最短间隔（分钟）"],
        ])),
      },
      helps: {
        enabled: "关闭后不再发任何空间请求，也不再为它花模型额度；页面上手动刷空间同样会被挡。",
        like_enabled: "关闭时点赞按钮不可用；已经点过赞的动态不受影响。",
        comment_enabled: "关闭时空间评论回复不可用，不影响私聊或群聊。回复是公开动作，未确认的结果不会自动重发。",
        publish_enabled: "关闭时不能发说说。发布同样是公开动作，还要受下面的间隔、每日上限与主题条件约束。",
        qzone_gate_engine: "生活说说发布前/后筛查与简短评论分流的门控引擎：自动优先 Laya JEV（未配置或不可用时静默回退 0ms 本地规则）；轻量 LLM 辅助（复用任务模型路由做简短判定与至多一次防小作文收短）；仅本地规则（只做 0ms 素材变化指纹、节奏控制与低信息评论分流）。",
        auto_feed_enabled: "在已授权的私聊定时读取好友动态。角色休息时暂停，最近一批动态可在下方查看 30 分钟。点赞和评论需另行操作。",
        auto_feed_interval_minutes: "默认 120 分钟。每 15 分钟检查一次，到达间隔后在角色的自动发布与浏览时段内读取。",
        feed_recent_posts: "刷空间一次最多读多少条，好友动态与我的动态都在这个范围内，1 到 30。",
        comment_recent_posts: "回复前回看自己最近几条说说，用来判断上下文，1 到 20。",
        owner_uin: "需要查看主人 QQ 空间动态时填写纯数字 QQ 号（不超过 20 位）；留空表示暂不指定。",
        action_min_interval_minutes: "点赞、回复、发说说共用这一条间隔，5 到 1440 分钟；调小只是允许更频繁，不代表会真的更频繁。",
        max_actions_per_tick: "一轮里最多做几个公开动作，1 到 5。调大不会放宽间隔，也不会放宽每日上限。",
        daily_limits_enabled: "开启时同时执行说说总数、各主题和生活说说的每日上限；关闭后每日次数不限，冷却间隔、内容去重和发布授权仍然生效。",
        publish_max_daily: "仅在「启用每日次数限制」开启时生效：每天最多发几条说说，1 到 10；达到上限后当天不再发。",
        topic_auto_enabled: "开启后才允许模型在无需人工确认的情况下自行发布；默认关闭，关着时模型提出的主题必须有人确认。",
        topic_require_confirmation: "开启时模型提出的主题必须有人确认才能发布；默认开启，只有上面那项打开且这一项关闭，模型才可能不经过确认就发。",
        topic_prompt_guidance: "给模型的补充表达指引（例如口吻、篇幅、不要写什么）；只影响怎么写，不改主题目录、场景放行与任何授权。",
        life_publish_enabled: "开启后按下面的间隔与概率把角色自己的生活写成说说；还需要「启用 QQ 空间」和「允许在空间发说说」同时打开，发布时仍会再查一次主题门槛与额度。",
        life_publish_active_hours: "生活说说和定时浏览共用，按角色时区计算。默认 9-23，也可填 09:30-22:30、22-2（跨午夜）或 0-24（全天）。",
        life_publish_probability: "每次满足时段和间隔条件后，按这个概率评估素材。0 表示关闭自动发布，1 表示每次都评估，实际发布还取决于素材和审核结果。",
        life_publish_review_enabled: "自动优先 Laya JEV 模式下，跳过持续到重试间隔后，若有日记或实际活动，每个角色每天最多调用一次轻量模型复核。只有明确通过才会起草。",
        life_publish_min_interval_hours: "两条成功说说的最短间隔，1 到 168 小时；只按成功发布计算，草稿或已知发布失败不会占满整个间隔。",
        life_publish_max_daily: "仅在「启用每日次数限制」开启时生效：生活说说每天最多发几条，1 到 10；与「每日说说上限」同时生效时，先撞到哪条算哪条。",
        life_publish_retry_minutes: "草稿或已知发布失败后，隔多少分钟允许再试，5 到 180；结果未知仍会按更长的间隔等待，避免重复发布。",
        life_publish_respect_sleep: "角色睡眠或休息时跳过本次发布检查，不排队补发。",
        life_publish_diary_lookback_days: "限制自动写生活说说时最多参考最近几天的日记，1 到 7 天（默认 1 天，仅参考最近 1 篇新鲜日记），避免翻出陈旧日记反复发过时动态。",
        life_publish_style_preset: "选择接近日常动态的口语、简短图注，或描述较细的日记体。",
        life_publish_length_rhythm: "指定文字篇幅，或让长度随内容变化。",
        life_publish_allow_photo_only: "已有配图时，允许正文留空。配图失败时使用备用文字。",
        life_publish_image_route: "为自动生活说说配图单独指定首选生图路线；留空表示跟随「生图模型」里的全局生图队列。提示词模式（标签/自然语言）会自动随所选路线切换，所选路线不可用时会回退默认队列。",
        life_publish_style_prompt: "只影响生活说说的语气与写法（例如更口语、少用感叹号）；不改变主题、授权、间隔与任何事实边界。",
        ...Object.fromEntries(QZONE_TOPIC_SECTIONS.flatMap(({prefix, title, scenes}) => [
          [prefix + "_enabled", "关闭后这个主题的说说一律不发，模型提出的该主题会被拒；不影响其他主题。"],
          [prefix + "_scenes", `这个主题允许出现在哪些场景，用半角逗号分隔，只能填该主题自己的场景：${qzoneSceneWords(scenes)}。留空、重复或写了别的场景会被后端拒绝；多个场景之间没有优先级。`],
          [prefix + "_min_confidence", "主题判定置信度门槛，0 到 1 之间的小数；低于它就不发这一条。「发说说」里由人手动选择的主题按 1 处理。"],
          [prefix + "_daily_max", "仅在「启用每日次数限制」开启时生效：这个主题每天最多发几条，0 到 10；0 表示这个主题一条都不发。与「每日说说上限」同时生效时，先撞到哪条算哪条。"],
          [prefix + "_cooldown_minutes", "这个主题两次发布之间的最短间隔，0 到 1440 分钟；0 表示不按主题单独限制间隔。"],
        ])),
      },
      choices: {
        qzone_gate_engine: {
          auto_jev: "自动优先 Laya JEV",
          llm: "轻量 LLM 辅助",
          rules_only: "仅本地规则",
        },
        life_publish_style_preset: {
          natural_feed: "日常动态",
          minimal_photo: "极简晒图",
          classic_diary: "日记体",
        },
        life_publish_length_rhythm: {
          varied: "自然起伏",
          short: "简短",
          medium: "中等",
          long: "较长",
        },
      },
      catalogs: {
        life_publish_image_route: () => ({...DEFAULT_QZONE_IMAGE_ROUTES}),
      },
      searchAliases: {
        auto_feed_enabled: ["自动刷空间", "自动浏览好友动态"],
        life_publish_review_enabled: ["说说复核", "生活动态跳过"],
        life_publish_diary_lookback_days: ["生活说说回看日记", "陈旧日记", "回看日记天数"],
        life_publish_image_route: [
          "生活说说生图路线", "空间生图路线", "说说生图路线", "QQ空间生图路线",
          "生活说说生图模型", "空间配图路线", "QQ空间配图路线", "preferred_route",
          "life_publish_image_route", "NovelAI", "NAI", "ComfyUI", "SD WebUI",
        ],
        qzone_gate_engine: [
          "空间智能门控", "空间动态门控", "空间评论分流", "空间门控",
          "说说防小作文", "反小作文", "素材变化门控", "评论点赞分流",
          "Laya JEV", "auto_jev", "rules_only", "qzone_gate_engine",
        ],
      },
      order: QZONE_SECTIONS.flatMap(section => section.fields),
      /* 段落就是这条链：先看能不能公开动作，再看一轮做多少，然后看主题怎么判定，
         最后是七个主题各自的发布条件。总闸关着时后面几段调成什么都不起作用，
         所以第一段的 help 点明这一点。 */
      sections: QZONE_SECTIONS,
      navigationLimit: QZONE_SECTIONS.length,
      /* 注册表把 {id}_scenes 当普通 TEXT，但它只能填该主题自己的场景 id。
         写错一个（例如给生活纪实类填了 free_expression）后端会拒掉整组保存，
         却只说一句「设置不合法」，所以在页面先按主题目录查一遍。 */
      audit: qzoneAudit,
    },
  };

  /* 跨字段/跨字段类型的校验：注册表只给 kind 与数值范围，
     HH:MM 时刻与 IANA 时区的形状得由页面兜住，否则值会走到后端才被拒。
     内核期望返回单个错误码字符串（不是数组）。 */
  const CLOCK=/^([01]\d|2[0-3]):[0-5]\d$/;
  const isZone=value=>{ try { new Intl.DateTimeFormat("zh-CN",{timeZone:String(value)}).format(); return true; } catch { return false; } };
  function lifeAudit(values) {
    for (const name of ["diary_time","sleep_time"])
      if (typeof values[name]==="string" && !CLOCK.test(values[name])) return "life_clock_invalid";
    for (const name of ["timezone","sleep_timezone"])
      if (typeof values[name]==="string" && !isZone(values[name])) return "life_timezone_invalid";
    if (values.timezone_mode != null && values.timezone_mode !== "follow_user" && values.timezone_mode !== "role_city")
      return "life_timezone_mode_invalid";
    if (!Number.isInteger(values.sleep_variation_minutes) || values.sleep_variation_minutes < 0 || values.sleep_variation_minutes > 120)
      return "life_sleep_variation_invalid";
    if (values.sleep_window_minutes != null && (!Number.isInteger(values.sleep_window_minutes)
        || values.sleep_window_minutes < 0 || values.sleep_window_minutes > 360)) return "life_sleep_window_invalid";
    if (values.sleepy_minutes != null && (!Number.isInteger(values.sleepy_minutes)
        || values.sleepy_minutes < 10 || values.sleepy_minutes > 240)) return "life_sleep_rhythm_invalid";
    if (values.wind_down_minutes != null && (!Number.isInteger(values.wind_down_minutes)
        || values.wind_down_minutes < 5 || values.wind_down_minutes > 120)) return "life_sleep_rhythm_invalid";
    if (values.wake_recovery_minutes != null && (!Number.isInteger(values.wake_recovery_minutes)
        || values.wake_recovery_minutes < 5 || values.wake_recovery_minutes > 180)) return "life_sleep_rhythm_invalid";
    if (values.homeostasis_chat_burst_window_seconds != null && (!Number.isInteger(values.homeostasis_chat_burst_window_seconds)
        || values.homeostasis_chat_burst_window_seconds < 15 || values.homeostasis_chat_burst_window_seconds > 300))
      return "life_homeostasis_burst_window_invalid";
    if (values.homeostasis_coregulation_hourly_cap_pct != null && (!Number.isInteger(values.homeostasis_coregulation_hourly_cap_pct)
        || values.homeostasis_coregulation_hourly_cap_pct < 5 || values.homeostasis_coregulation_hourly_cap_pct > 35))
      return "life_homeostasis_coreg_cap_invalid";
    return null;
  }

  /* 主动联系偏好里注册表管不住的形状更多：时刻、问候窗口、时区、暂停时间点、
     24 小时曲线与三个逗号清单。后端拒绝时只回一个 invalid_contact_preference，
     说不出是哪一项错，所以在页面就把明显不合法的值拦下来。
     这里的判定与 ContactField.validate 对齐，只有曲线一项比后端更严——
     后端在数量不是 24 时会静默换成默认曲线，静默改写比拒绝更难发现。 */
  function contactAudit(values) {
    for (const name of CONTACT_CLOCKS)
      if (typeof values[name]==="string" && !CLOCK.test(values[name]))
        return "proactive_contact_clock_invalid";
    for (const name of CONTACT_WINDOWS) {
      const value = values[name];
      if (typeof value!=="string") continue;
      const [start, end] = value.split("-");
      if (!CLOCK.test(start||"") || !CLOCK.test(end||"") || !(start < end))
        return "proactive_contact_window_invalid";
    }
    if (typeof values.custom_anchor_windows==="string" && values.custom_anchor_windows.trim()) {
      const raw = values.custom_anchor_windows.trim();
      if (raw.length > 512 || /[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(raw))
        return "proactive_contact_window_invalid";
      const anchorWindowToken = /([0-2]\d:[0-5]\d)-([0-2]\d:[0-5]\d)/;
      const isBadAnchorLabel = (rawLabel) => {
        if (rawLabel == null) return false;
        if (typeof rawLabel !== "string") return true;
        const trimmed = rawLabel.trim();
        if (!trimmed) return false;
        if (trimmed.startsWith("[") || /[,，;；\r\n]/.test(trimmed) || anchorWindowToken.test(trimmed)) return true;
        const cleaned = trimmed.replace(/^[\s:：\-—|]+|[\s:：\-—|]+$/g, "");
        return cleaned.startsWith("[") || anchorWindowToken.test(cleaned);
      };
      const seenWindows = new Set();
      if (raw.startsWith("[")) {
        let parsed;
        try { parsed = JSON.parse(raw); } catch { return "proactive_contact_window_invalid"; }
        if (!Array.isArray(parsed) || parsed.length > 6) return "proactive_contact_window_invalid";
        for (const entry of parsed) {
          let win = "";
          if (typeof entry === "string") {
            win = entry.trim();
          } else if (entry && typeof entry === "object" && !Array.isArray(entry)) {
            const rawLabel = Object.prototype.hasOwnProperty.call(entry, "label") ? entry.label : entry.name;
            if (isBadAnchorLabel(rawLabel)) return "proactive_contact_window_invalid";
            win = typeof entry.window === "string" ? entry.window.trim() : "";
            if (!win && entry.start && entry.end)
              win = `${String(entry.start).trim()}-${String(entry.end).trim()}`;
          } else {
            return "proactive_contact_window_invalid";
          }
          const match = /^([0-2]\d:[0-5]\d)-([0-2]\d:[0-5]\d)$/.exec(win);
          if (!match || !CLOCK.test(match[1]) || !CLOCK.test(match[2]) || !(match[1] < match[2]))
            return "proactive_contact_window_invalid";
          const canonical = `${match[1]}-${match[2]}`;
          if (seenWindows.has(canonical)) return "proactive_contact_window_invalid";
          seenWindows.add(canonical);
        }
      } else {
        const chunks = raw.split(/[,，;；\n]+/).map(s => s.trim()).filter(Boolean);
        if (chunks.length > 6) return "proactive_contact_window_invalid";
        for (const chunk of chunks) {
          const matches = [...chunk.matchAll(/([0-2]\d:[0-5]\d)-([0-2]\d:[0-5]\d)/g)];
          if (matches.length !== 1) return "proactive_contact_window_invalid";
          const match = matches[0];
          const prefix = (chunk.slice(0, match.index) + " " + chunk.slice(match.index + match[0].length))
            .replace(/^[\s:：\-—|]+|[\s:：\-—|]+$/g, "");
          if (isBadAnchorLabel(prefix)) return "proactive_contact_window_invalid";
          if (!CLOCK.test(match[1]) || !CLOCK.test(match[2]) || !(match[1] < match[2]))
            return "proactive_contact_window_invalid";
          const canonical = `${match[1]}-${match[2]}`;
          if (seenWindows.has(canonical)) return "proactive_contact_window_invalid";
          seenWindows.add(canonical);
        }
      }
    }
    if (typeof values.quiet_timezone==="string" && !isZone(values.quiet_timezone))
      return "proactive_contact_timezone_invalid";
    for (const name of CONTACT_PAUSE_FIELDS) {
      const value = values[name];
      if (typeof value!=="string" || !value) continue;
      if (!CONTACT_INSTANT.test(value) || !Number.isFinite(Date.parse(value)))
        return "proactive_contact_pause_invalid";
    }
    if (typeof values.proactive_hour_activity_curve==="string") {
      const parts = values.proactive_hour_activity_curve.replace(/，/g, ",").split(",").map(part => part.trim());
      if (parts.length!==24 || parts.some(part => part==="" || !Number.isFinite(Number(part))))
        return "proactive_contact_curve_invalid";
    }
    if (typeof values.dedup_policies==="string") {
      const routes = contactWords(values.dedup_policies, /[,，;；\s]+/);
      if (new Set(routes).size!==routes.length || routes.some(route => !CONTACT_DEDUP_ROUTES.includes(route)))
        return "proactive_contact_list_invalid";
    }
    if (typeof values.news_hot_sources==="string") {
      /* 后端只按半角逗号切分，所以这里也不能把顿号当分隔符。 */
      const sources = contactWords(values.news_hot_sources, ",");
      if (!sources.length || new Set(sources).size!==sources.length
          || sources.some(source => !CONTACT_HOT_SOURCES.includes(source)))
        return "proactive_contact_list_invalid";
    }
    if (typeof values.proactive_persona_judge_exempt_purposes==="string") {
      const purposes = contactWords(values.proactive_persona_judge_exempt_purposes, /[,，;；\s]+/);
      const known = CONTACT_PURPOSES.map(([, name]) => name);
      if (new Set(purposes).size!==purposes.length || purposes.some(purpose => !known.includes(purpose)))
        return "proactive_contact_list_invalid";
    }
    if (typeof values.important_dates==="string") {
      try {
        const rows = JSON.parse(values.important_dates || "[]");
        if (!Array.isArray(rows) || rows.length > 32) return "proactive_contact_dates_invalid";
      } catch { return "proactive_contact_dates_invalid"; }
    }
    const kind = values.news_source_kind;
    if (typeof kind==="string" && !CONTACT_SOURCE_KINDS.includes(kind))
      return "proactive_contact_source_invalid";
    /* 类型与 UID / 地址不匹配时后端在整组校验里就会失败，先说清楚是哪一项。 */
    if (kind==="bilibili" && !/^[1-9][0-9]{0,19}$/.test(String(values.news_source_uid||"")))
      return "proactive_contact_source_invalid";
    if ((kind==="rss" || kind==="json") && !/^https:\/\/\S+$/i.test(String(values.news_source_url||"")))
      return "proactive_contact_source_invalid";
    for (const [, name] of CONTACT_PURPOSES) {
      const mode = values[name + ".guidance_mode"];
      if (typeof mode === "string" && !["default", "custom", "off"].includes(mode))
        return "proactive_contact_configuration_invalid";
      const prompt = values[name + ".guidance_prompt"];
      if (typeof prompt === "string" && (prompt.length > 2000 || /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(prompt)))
        return "proactive_contact_configuration_invalid";
    }
    return null;
  }

  /* 所有配置错误码统一收敛在 workbench-page.js 的 CompanionWorkbench.errors，
     避免在适配层维护第二份会漂移的副本。 */

  /* 配置接口地址取自 page/targets 下发的 config_api；
     回退到按 reply_api 推导，保证未升级的宿主目录仍可用。
   *
   * **必须判空**：`window.CompanionProduct` 是宿主注入后才有的一层，
   * 而它注入得比页面脚本晚（正常时序，不是异常）。原先这里直接读
   * `product.role()`，注入未完成时抛 TypeError——而调用它的
   * mountPanelWorkspaces() 是在 paintPanel() 里同步、无 try/catch 调的，
   * 一次抛错会让**整条面板挂载链**中断：这一页的配置分区没有，后面所有
   * 工作区也全都不会挂上。用户看到的就是「这些页面完全无法使用」。
   * 读不到就返回 null，由调用方渲染等待态，而不是把整页一起带走。 */
  const INSTALLATION_KINDS = new Set(["proactive.contact", "reaction", "budget", "private_access_installation", "group_access"]);
  const SETUP_ENDPOINT = PREFIX + "setup/config";
  const groupOnlyUnavailable = (product, kind, override) => !(typeof override === "string" && override.endsWith("/reply/participation"))
    && product?.roleTarget?.()?.scope_kind === "group" && kind !== "system.prompts"
    && !INSTALLATION_KINDS.has(kind);
  function endpointFor(product, override = "", kinds = []) {
    if (override === SETUP_ENDPOINT) return override;
    if (Array.isArray(kinds) && kinds.some(kind => INSTALLATION_KINDS.has(kind))) {
      return kinds.every(kind => INSTALLATION_KINDS.has(kind)) ? PREFIX + "config" : null;
    }
    if (kinds.some(kind => groupOnlyUnavailable(product, kind, override))) return null;
    if (override) return typeof override === "string" && override.startsWith(PREFIX)
      && (override.endsWith("/config") || override.endsWith("/reply/participation")) ? override : null;
    if (!product || typeof product.role !== "function") return null;
    const fromManifest = product.role()?.config_api;
    if (typeof fromManifest === "string" && fromManifest.startsWith(PREFIX)) return fromManifest;
    const reply = product.role()?.reply_api;
    if (typeof reply === "string" && reply.startsWith(PREFIX) && reply.endsWith("/reply")) {
      return reply.slice(0, -"/reply".length) + "/config";
    }
    return null;
  }

  function sleepMuteBannerMarkup(enabled, autoSleepEnabled) {
    if (enabled !== true) return "";
    if (autoSleepEnabled === true) {
      return '<div class="wb-sleep-mute-banner is-linked" role="status" data-sleep-mute-status="linked">'
        + '<span>已关联角色的自动睡眠状态。</span></div>';
    }
    if (autoSleepEnabled !== false) return "";
    return '<div class="wb-sleep-mute-banner is-warn" role="status" data-sleep-mute-status="auto-sleep-off">'
      + '<span>当前角色的自动入睡已关闭。配置了本群休息时段时，系统会按该时段静默。可前往日记与生活开启自动入睡。</span>'
      + '<button type="button" class="wb-sleep-mute-jump" data-go="life" data-life-target="diary" data-sleep-schedule-jump>前往睡眠作息 ›</button></div>';
  }

  function focusSleepMuteCard(scopeRoot) {
    if (typeof document === "undefined") return false;
    const container = scopeRoot || document;
    const card = container.querySelector?.('[data-config-host="group_participation"] [data-wb-card="group_participation"]')
      || document.querySelector?.('[data-config-host="group_participation"] [data-wb-group="sleep_mute"]')?.closest?.("[data-wb-card]")
      || document.querySelector?.('[data-wb-group="sleep_mute"]')?.closest?.("[data-wb-card]");
    if (!card) return false;
    const reduced = Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
    card.scrollIntoView?.({behavior: reduced ? "auto" : "smooth", block: "center"});
    card.classList?.remove?.("is-sleep-mute-pulse");
    void card.offsetWidth;
    card.classList?.add?.("is-sleep-mute-pulse");
    const timer = setTimeout(() => card.classList?.remove?.("is-sleep-mute-pulse"), 1500);
    timer?.unref?.();
    const control = card.querySelector?.('[data-wb-field="sleep_mute_group_enabled"]');
    control?.focus?.({preventScroll: true});
    return true;
  }

  function sectionOfField(group, fieldName) {
    const definition = spec[group];
    if (!definition) return "";
    for (const section of definition.sections || []) {
      if (Array.isArray(section.fields) && section.fields.includes(fieldName)) return section.id || "";
    }
    return "";
  }

  function sectionIdsFor(group) {
    const definition = spec[group];
    if (!definition || !Array.isArray(definition.sections)) return Object.freeze([]);
    return Object.freeze(definition.sections.map(section => section.id).filter(Boolean));
  }

  function collapsibleGroupIds(group = "") {
    if (group) {
      const definition = spec[group];
      return Object.freeze((definition?.sections || [])
        .filter(section => section.collapsible === true)
        .map(section => section.id));
    }
    const items = [];
    for (const [groupName, definition] of Object.entries(spec)) {
      for (const section of definition.sections || []) {
        if (section.collapsible === true) items.push(Object.freeze({group: groupName, section: section.id}));
      }
    }
    return Object.freeze(items);
  }

  function dependencyOf(fieldName, preferredGroup = "") {
    const orderedEntries = preferredGroup && Object.hasOwn(spec, preferredGroup)
      ? [[preferredGroup, spec[preferredGroup]], ...Object.entries(spec).filter(([g]) => g !== preferredGroup)]
      : Object.entries(spec);
    for (const [groupName, definition] of orderedEntries) {
      const rule = definition.visibility?.[fieldName];
      if (!rule || typeof rule !== "object") continue;
      const conditions = Object.entries(rule).map(([parentField, expected]) => ({
        field: parentField,
        group: groupName,
        section: sectionOfField(groupName, parentField),
        label: definition.labels?.[parentField] || parentField,
        expected,
        expectedLabel: expected === true ? "开启"
          : expected === false ? "关闭"
            : definition.choices?.[parentField]?.[expected] || String(expected),
      }));
      if (conditions.length) {
        return {
          group: groupName,
          section: sectionOfField(groupName, fieldName),
          field: fieldName,
          label: definition.labels?.[fieldName] || fieldName,
          conditions,
        };
      }
    }
    return null;
  }

  /* 一个挂载点承载多个分区；每个分区各持一个工作台实例，
     草稿互不共享，与后端「每分区独立 edit_token」的生效范围保持一致。 */
  function create(kinds, rootProvider, views = {}, endpointOverride = "") {
    const product = window.CompanionProduct;
    const names = (kinds || []).filter(kind => Object.hasOwn(spec, kind));
    const kindEndpointOverride = kind => (typeof views?.[kind]?.endpoint === "string" && views[kind].endpoint
      ? views[kind].endpoint : endpointOverride);
    const unavailableKinds = new Set(names.filter(kind => {
      const ov = kindEndpointOverride(kind);
      return ov !== SETUP_ENDPOINT && groupOnlyUnavailable(product, kind, ov);
    }));
    const sharedNames = names.filter(kind => !unavailableKinds.has(kind) && !views?.[kind]?.endpoint);
    const endpoint = sharedNames.length ? endpointFor(product, endpointOverride, sharedNames) : "";
    const resolvedEndpoints = new Map();
    for (const kind of names) {
      if (unavailableKinds.has(kind)) {
        resolvedEndpoints.set(kind, endpoint || endpointOverride || "");
      } else if (views?.[kind]?.endpoint) {
        resolvedEndpoints.set(kind, endpointFor(product, views[kind].endpoint, [kind]) || "");
      } else {
        resolvedEndpoints.set(kind, endpoint || "");
      }
    }
    const availableNames = names.filter(kind => !unavailableKinds.has(kind));
    if (!names.length || (availableNames.length && availableNames.every(kind => !resolvedEndpoints.get(kind)))) return null;
    if (!window.CompanionWorkbench?.create) return null;
    let rolePeople = [];
    let qzoneImageRoutes = {...DEFAULT_QZONE_IMAGE_ROUTES};
    /* One page often owns several configuration groups.  The backend accepts a
       comma-separated `sections` query, so fetch them once and hand each
       workbench its slice instead of making one request per section.  The
       shared promise is lazy: the first mounted editor starts it, all later
       editors reuse the same response. */
    const batchableNames = sharedNames.filter(kind => resolvedEndpoints.get(kind) === endpoint
      && !spec[kind]?.query && !views?.[kind]?.query);
    const canBatchRead = batchableNames.length > 1 && Boolean(endpoint) && typeof product?.request === "function";
    let batchRead = null;
    let batchPrimed = false;
    if (canBatchRead) {
      const sectionNames = batchableNames.join(",");
      const configBus = endpoint === PREFIX + "config";
      batchRead = () => {
        if (!batchRead.promise) {
          /* The shared /config route resolves the page's selected target; other
             endpoints identify their role in the path and reject extra fields. */
          const selection = configBus ? (product?.selection?.() || {}) : {};
          const query = {sections: sectionNames,
            ...(selection.target_id ? {target_id: selection.target_id} : {}),
            ...(selection.role_id ? {role_id: selection.role_id} : {})};
          const relativeEndpoint = typeof product?.relative === "function"
            ? product.relative(endpoint)
            : (endpoint.startsWith(PREFIX) ? endpoint.slice(PREFIX.length) : endpoint).replace(/^\/+/, "");
          batchRead.promise = Promise.resolve(product.request("GET", relativeEndpoint,
            query)).then(payload => {
              if (!payload || typeof payload !== "object" || typeof payload.sections !== "object") {
                throw new Error("batch configuration response is invalid");
              }
              return payload;
            }).catch(error => {
              batchRead.promise = null;
              throw error;
            });
        }
        return batchRead.promise;
      };
    }

    const instances = names.map(kind => {
      const base = spec[kind];
      const view = views?.[kind];
      let current = base;
      if (kind === "role_profile") {
        const people = () => {
          const entries = {"": "请选择私聊对象"};
          rolePeople.forEach(person => {
            const name = person.display_name || person.admin_nickname || person.native_account_id || person.subject_id;
            entries[person.subject_id] = `${name}${person.platform ? ` · ${person.platform}` : ""}`;
          });
          return entries;
        };
        current = {...current, catalogs: {...current.catalogs,
          main_companion_subject: people,
          expression_private_source_subject_ids: people,
          expression_private_application_subject_ids: people}};
      }
      if (kind === "qzone") {
        current = {
          ...current,
          catalogs: {
            ...current.catalogs,
            life_publish_image_route: () => ({...qzoneImageRoutes}),
          },
        };
      }
      if (Array.isArray(view?.sectionIds)) {
        const selected = new Set(view.sectionIds);
        const sections = (base.sections || []).filter(section => selected.has(section.id));
        if (!sections.length) return null;
        current = {...current, title:view.title || base.title, note:view.note ?? base.note,
          sections, order:sections.flatMap(section => section.fields || [])};
      }
      if (view) {
        for (const key of ["title", "note", "scopeNote", "scopeBadge", "restrictionAction", "navigationLimit", "segmentedChoices", "onStatus", "presentation", "embedded", "sectionTabPrefix", "initialSection", "query", "requestSection", "savePath", "resetKey", "normalizeDraft", "quotaNoZero", "quotaUnits"]) {
          if (Object.hasOwn(view, key)) current = {...current, [key]:view[key]};
        }
        for (const key of ["labels", "helps", "rows", "placeholders", "softMaxChars", "inputs", "catalogs", "listFields", "steps", "visibility", "pausedWhen", "fieldNotes"]) {
          if (view[key]) current = {...current, [key]:{...current[key], ...view[key]}};
        }
      }
      const kindEndpoint = resolvedEndpoints.get(kind) || endpoint;
      const inBatch = batchRead && batchableNames.includes(kind);
      return window.CompanionWorkbench.create({
      group: kind,
      /* 配置总线复用一条 /config/configure 路由，必须在写请求中带分区名；
         其他工作台走各自的路径，不应收到这个额外字段。 */
      requestSection: Object.hasOwn(current, "requestSection") ? current.requestSection : kind,
      title: current.title,
      note: current.note ?? "",
      labels: current.labels,
      helps: current.helps,
      /* 枚举选项必须转交内核：注册表里这些字段是 TEXT，
         取值合法性只有内核的 valid() 知道，漏传就会被当成任意文本放过。 */
      choices: current.choices || {},
      suggestions: current.suggestions || {},
      /* 旧枚举值在进入表单前按分区归一；只改草稿、不改 base，
         因此归一后的值仍算未保存改动，会在下一次保存时写回规范值。 */
      normalizeDraft: current.normalizeDraft || null,
      order: current.order,
      /* 补充范围说明；本次保存层由内核按后端字段合同展示。 */
      scopeNote: current.scopeNote || "",
      scopeBadge: current.scopeBadge || "",
      /* 段落声明同样必须转交：漏传时内核退回单段渲染，分组与依赖说明
         会被静默丢掉——看起来一切正常，只是少了几段。 */
      sections: current.sections || null,
      navigationLimit: current.navigationLimit ?? 8,
      presentation: current.presentation || "",
      embedded: Boolean(current.embedded),
      quotaNoZero: current.quotaNoZero || ["max_calls_per_turn"],
      quotaUnits: current.quotaUnits || {
        max_calls_per_turn: "次",
        private_owner_max_daily: "张/天",
        private_friend_max_daily: "张/天",
        group_max_daily: "张/天",
        proactive_max_daily: "张/天",
      },
      sectionTabPrefix: current.sectionTabPrefix || "",
      initialSection: current.initialSection || null,
      /* time 控件（值仍是字符串）与跨字段校验同样要转交内核。 */
      inputs: current.inputs || {},
      catalogs: current.catalogs || {},
      fieldNotes: current.fieldNotes || {},
      visibility: current.visibility || {},
      pausedWhen: current.pausedWhen || {},
      rows: current.rows || {},
      placeholders: current.placeholders || {},
      softMaxChars: current.softMaxChars || {},
      /* 分段条、词条限制与词条快选同样由 spec/view 声明；漏传时内核退回默认值或普通文本框。 */
      segmentedChoices: current.segmentedChoices || [],
      listFields: current.listFields || {},
      steps: current.steps || {},
      chipOptions: current.chipOptions || {},
      audit: current.audit || null,
      allowPartial: Boolean(current.allowPartial),
      onStatus: current.onStatus || null,
      endpoint: kindEndpoint,
      scopeKey: kindEndpoint === SETUP_ENDPOINT ? view?.scopeKey : null,
      unavailable: unavailableKinds.has(kind)
        ? "当前角色只有群聊入口，此设置尚无角色默认接口。请在「账号与会话」配置该角色的私聊入口后使用。" : "",
      restrictionAction: current.restrictionAction || null,
      statusRestriction: status => {
        if (kindEndpoint === SETUP_ENDPOINT) return "";
        if (typeof product?.selection !== "function") return "";
        const fields = status?.fields || {};
        const fieldNames = Object.keys(fields);
        const fallbackLayer = status?.scope || status?.layers?.at(-1) || "window";
        const needsWindow = fieldNames.some(name => {
          const field = fields[name], layer = field.write_layer || fallbackLayer;
          return ["window", "relationship"].includes(layer)
            && (!field.editable_layers?.length || field.editable_layers.includes(layer));
        }) || (!fieldNames.length && ["window", "relationship"].includes(fallbackLayer));
        if (!needsWindow) return "";
        const selected = product.selection();
        if (!selected?.target_id) return "configuration_window_selection_required";
        const boundTarget = kindEndpoint?.match(/\/targets\/([^/]+)\/roles\//)?.[1];
        return boundTarget && boundTarget !== selected.target_id ? "configuration_window_selection_mismatch" : "";
      },
      /* Multi-section pages share one batched response; a single-section page
         keeps the normal direct read. */
      prefetch: inBatch && !unavailableKinds.has(kind) ? async () => {
        const payload = await batchRead();
        if (!payload.sections[kind]) throw new Error("batch configuration section is missing");
        return {sections: {[kind]: payload.sections[kind]}};
      } : null,
      /* 每分区各读一次：后端按 sections 过滤，避免一个分区解析失败牵连另一个。 */
      query: Object.hasOwn(current, "query") ? current.query : {sections: kind},
      savePath: current.savePath || "/configure",
      resetWindowPath: Object.hasOwn(current, "resetWindowPath") ? current.resetWindowPath : (kindEndpoint === SETUP_ENDPOINT ? "" : "/reset-window"),
      resetKey: current.resetKey || null,
      mount: () => {
        const root = rootProvider();
        return root ? root.querySelector(`[data-config-host="${kind}"]`) : null;
      },
      });
    }).filter(Boolean);
    if (!instances.length) return null;

    if (names.includes("role_profile") && typeof product.acquaintanceDirectory === "function") {
      const roleId = product.role()?.role_id;
      const botId = product.roleTarget()?.bot_id;
      Promise.resolve(product.acquaintanceDirectory()).then(directory => {
        if (product.role()?.role_id !== roleId || product.roleTarget()?.bot_id !== botId) return;
        rolePeople = (directory?.persons || []).filter(person => person.private_target === true
          && person.role_id === roleId && person.bot_id === botId && person.subject_id);
        window.dispatchEvent(new Event("companion:catalogs-updated"));
      }).catch(() => {
        rolePeople = [];
        window.dispatchEvent(new Event("companion:catalogs-updated"));
      });
    }

    let onImageConfigChanged = null;
    if (names.includes("qzone") && typeof product?.request === "function"
        && typeof product?.relative === "function" && product.role?.()?.model_api) {
      const roleId = product.role()?.role_id;
      const botId = product.roleTarget?.()?.bot_id;
      const loadQzoneImageRoutes = () => {
        const modelApi = product.role?.()?.model_api;
        if (!modelApi) return;
        const outputPath = `${product.relative(modelApi)}/image/output`;
        Promise.resolve(product.request("GET", outputPath)).then(data => {
          if (product.role?.()?.role_id !== roleId || product.roleTarget?.()?.bot_id !== botId) return;
          qzoneImageRoutes = imageRouteCatalogFromOutput(data);
          window.dispatchEvent(new Event("companion:catalogs-updated"));
        }).catch(() => {
          qzoneImageRoutes = {...DEFAULT_QZONE_IMAGE_ROUTES};
          window.dispatchEvent(new Event("companion:catalogs-updated"));
        });
      };
      loadQzoneImageRoutes();
      onImageConfigChanged = event => {
        if (event?.detail?.domain === "image") loadQzoneImageRoutes();
      };
      window.addEventListener?.("companion:config-changed", onImageConfigChanged);
    }

    return {
      endpoint,
      /* 草稿由工作台自行从 sessionStorage 恢复。 */
      restore() {},
      paint() {
        const root = rootProvider();
        if (!root) return;
        root.classList.add("config-editors");
        root.textContent = "";
        if (typeof document !== "undefined" && typeof document.createElement === "function"
            && names.some(kind => kind === "qzone" || kind === "proactive.contact")) {
          const banner = document.createElement("aside");
          banner.className = "laya-hub-jump-banner is-compact";
          banner.setAttribute?.("role", "note");
          banner.setAttribute?.("aria-label", "Laya 决策控制中心入口");
          banner.innerHTML = '<span class="laya-hub-jump-copy"><span>所有 Laya / JEV 开关现已汇总至「决策 → Laya 控制中心」，可一键统调</span></span>'
            + '<button type="button" class="laya-hub-jump-btn" data-laya-hub-jump data-go="manage" data-manage="decision" data-manage-subtab="laya" data-decision-view="laya">前往控制中心 ›</button>';
          root.appendChild(banner);
        }
        for (const kind of names) {
          const holder = document.createElement("div");
          holder.dataset.configHost = kind;
          root.appendChild(holder);
        }
        for (const instance of instances) instance.mount();
      },
      read(kind) {
        /* The first read of a freshly painted multi-section page is already
           served by the shared batch.  Later explicit reads (after save or a
           conflict) keep the normal per-section refresh path. */
        if (batchRead && !batchPrimed && !kind) {
          batchPrimed = true;
          const nonBatched = instances.filter(instance => !batchableNames.includes(instance.group));
          return Promise.all([
            batchRead().catch(() => null),
            ...nonBatched.map(instance => instance.refresh()),
          ]);
        }
        return Promise.all(instances.filter(instance => !kind || instance.group === kind)
          .map(instance => instance.refresh()));
      },
      refreshFieldNotes(kind) {
        for (const instance of instances) {
          if (!kind || instance.group === kind) instance.refreshFieldNotes?.();
        }
      },
      selectSection(id) { for (const instance of instances) instance.selectSection(id); },
      openCollapsibleGroup(groupId) {
        let opened = false;
        for (const instance of instances) {
          if (instance.openCollapsibleGroup?.(groupId)) opened = true;
        }
        return opened;
      },
      setVisibleGroups(ids, preferredId, options) {
        for (const instance of instances) {
          if (options === undefined) instance.setVisibleGroups?.(ids, preferredId);
          else instance.setVisibleGroups?.(ids, preferredId, options);
        }
      },
      saveField(kind, field, value) {
        const instance = instances.find(item => item.group === kind);
        return instance ? instance.saveField(field, value) : Promise.resolve({state: "unavailable"});
      },
      stop() { for (const instance of instances) instance.stop(); },
      unmount() {
        if (onImageConfigChanged) {
          window.removeEventListener?.("companion:config-changed", onImageConfigChanged);
        }
        for (const instance of instances) instance.unmount();
      },
      start() { for (const instance of instances) instance.start(); },
      get state() { return {instances}; },
    };
  }

  function searchEntries() {
    return Object.entries(spec).flatMap(([group, definition]) => {
      const sections = Array.isArray(definition.sections) && definition.sections.length
        ? definition.sections : [{id: "", title: definition.title || group,
          fields: definition.order || Object.keys(definition.labels || {})}];
      const names = new Set([...(definition.order || []), ...sections.flatMap(section => section.fields || [])]);
      const sectionByField = new Map();
      for (const section of sections) {
        for (const field of section.fields || []) {
          if (!sectionByField.has(field)) sectionByField.set(field, section);
        }
      }
      return [...names].map(field => {
        const section = sectionByField.get(field) || sections[sections.length - 1];
        return {
          group, groupTitle: definition.title || group, field,
          label: definition.labels?.[field] || field,
          help: definition.helps?.[field] || "",
          section: section?.id || "", sectionTitle: section?.title || definition.title || group,
          sectionCount: definition.sections?.length || 0,
          aliases: definition.searchAliases?.[field] || [],
          ...(group === "group_participation" ? {paths: [`conversation.group_participation.${field}`]} : {}),
        };
      });
    });
  }

  return {create, spec, searchEntries, imageRouteCatalogFromOutput, sleepMuteBannerMarkup, focusSleepMuteCard, dependencyOf, sectionOfField, sectionIdsFor, collapsibleGroupIds, get errors() { return window.CompanionWorkbench?.errors || {}; }, endpointFor};
})();
