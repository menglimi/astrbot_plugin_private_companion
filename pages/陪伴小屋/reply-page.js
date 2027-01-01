/* 回复设置适配器：表达页保留离线预览，决策页只挂载群聊判断分区。
   此前这里自带一整套字段渲染、草稿存储、幂等重试与版本冲突处理；设置部分现在
   归 workbench-page.js，本文件保留工作台不做的离线分段预览。

   两个视图仍读写同一个 conversation.presentation 配置合同。
   接口为 mount(element, {view}) / unmount()，app.js 负责按页面归属选择视图。
   读取端点走 reply 路由族（{reply_api}），载荷扁平：{settings, edit_token,
   tts, ...}，不带外层 sections。 */
"use strict";
window.CompanionReplyPage = (() => {
  const PREFIX = "/astrbot_plugin_private_companion/";
  const GROUP = "conversation.presentation";
  const GATE_ENGINE_CHOICES = {
    auto_jev: "自动优先 Laya JEV",
    llm: "轻量 LLM 辅助",
    rules_only: "仅本地规则",
  };

  /* 枚举选项：注册表里这些字段是 TEXT，约束在 reply_settings.validate 里。
     选项必须与后端常量一致，否则保存会被拒绝。 */
  const choices = {
    group_tool_profile: {full: "完整工具", standard: "常用工具", lean: "精简工具"},
    private_tool_profile: {full: "完整工具", lean: "精简工具", custom: "按组自选", none: "关闭陪伴工具"},
    reply_length_preference: {compact_chat: "碎片短聊", concise: "简短聊天感", balanced: "自然适中", detailed: "细致展开", custom: "自定义"},
    attention_drift_level: {off: "关闭", subtle: "轻微联想", lively: "活泼吐槽", scattered: "跳跃漫游"},
    attention_anchor_policy: {strict: "紧扣原题", balanced: "自然回扣（默认）", loose: "自由展开"},
    attention_reaction_style: {off: "关闭（经典默认）", reserved: "克制内敛", natural: "自然互动", lively: "活泼热络"},
    group_attention_drift_level: {"": "跟随私聊默认", off: "关闭", subtle: "轻微联想", lively: "活泼吐槽", scattered: "跳跃漫游"},
    group_attention_anchor_policy: {"": "跟随私聊默认", strict: "紧扣原题", balanced: "自然回扣", loose: "自由展开"},
    group_attention_reaction_style: {"": "跟随私聊默认", off: "关闭", reserved: "克制内敛", natural: "自然互动", lively: "活泼热络"},
    group_auto_quote_policy: {auto: "自动按场景决定", probabilistic: "概率引用", smart_pushed: "智能跟楼引用（有人插话自动引用）", always: "总是引用", never: "从不自动引用"},
    private_interrupt_mode: {text_only: "仅打断纯文字回复（默认）", all: "允许打断全部回复", off: "关闭回复中打断"},
    group_air_guard_mode: {prompt_hint: "温和提示", hard_debt: "硬节奏防话痨"},
    group_relationship_mode: {default: "沿用熟人卡设置", off: "关闭", identity: "只识别私聊关系", public: "使用公开关系与称呼"},
    reply_quote_policy: {classic: "经典引用", smart_gap: "智能距离引用", probabilistic: "概率引用", smart_pushed: "智能跟楼引用（有人插话自动引用）"},
    group_debounce_preset: {
      off: "关闭防抖 · 逐条响应",
      standard: "标准合并 · 推荐（默认）",
      smart_natural: "智能自然 · 情景防抖",
      speaker_burst: "活跃群 · 按发言人防抖",
      group_burst: "活跃群 · 同题合并",
      custom: "高级自定义",
    },
    group_burst_merge_scope: {
      speaker: "按发言人合并",
      group: "合并群内讨论",
    },
    private_debounce_preset: {
      fast: "疾速 0.9s",
      balanced: "平衡·推荐 1.2s+预热+首字前合并",
      patient: "耐心 1.8s+异步语义",
      custom: "高级自定义",
    },
    private_debounce_semantic_mode: {
      off: "关闭（仅按静默时间）",
      laya: "复用 Laya 决策模型",
      onnx: "本地 ONNX 小模型",
    },
    private_debounce_image_mode: {
      timed: "限时等待（超时送入）",
      infinite: "无限防抖（等补文字/满8张）",
    },
      streaming_mode: {buffered: "收齐后分段发送", incremental: "边生成边分段发送"},
      rule_mode: {words: "词列表", regex: "正则表达式", sentences: "按句子", paragraphs: "按段落"},
      part_gap_mode: {fixed: "固定", random: "随机", log: "按文本长度"},
      t2i_segmentation_mode: {per_segment: "逐段判断", whole_reply: "整条合并转图", off: "关闭转图"},
    prompt_style_mode: {constraint: "约束", free: "自由", guided: "引导"},
    passive_cadence_engine: {
      auto_jev: "自动优先 Laya JEV",
      llm: "轻量 LLM 辅助",
      rules_only: "仅本地规则",
    },
    content_cleanup_mode: {words: "按清理词", regex: "按正则"},
    content_cleanup_scope: {leading: "句首", middle: "句中", trailing: "句尾"},
    recall_forbidden_scope: {bot_only: "角色自己的回复", group_only: "群聊回复", bot_and_group: "角色回复与群聊"},
    image_position: {after_text: "文字后", before_text: "文字前"},
    voice_trigger_mode: {always: "每轮", request: "按请求", adaptive: "模型择句"},
    multimodal_gate_engine: GATE_ENGINE_CHOICES,
    voice_gate_engine: GATE_ENGINE_CHOICES,
    sticker_gate_engine: GATE_ENGINE_CHOICES,
    visual_gate_engine: GATE_ENGINE_CHOICES,
    voice_generation_mode: {plain: "朗读正文", model_tag: "模型语音标签"},
    voice_conversion_scope: {full: "完整口述", partial: "选择适合口述的短句"},
    voice_segment_mode: {whole: "整段语音", each: "每一段", first: "仅首段", last: "仅末段"},
    voice_delivery_mode: {voice_and_text: "文字与语音", voice_only: "仅语音（完整覆盖时）"},
    voice_position: {before_text: "文字前", after_text: "文字后", after_media: "所有组件后"},
    voice_language: {zh: "中文", ja: "日语", en: "英语"},
    voice_foreign_text_mode: {original: "原文", translation: "中文译文", bilingual: "双语"},
    voice_direction_mode: {off: "关闭", auto: "自动识别", indextts2: "IndexTTS2", fishaudio: "FishAudio", breeze: "Breeze"},
    voice_asmr_mode: {auto: "自动感知", always: "始终开启", manual: "仅主动要求"},
    voice_asmr_dsp_profile: {
      off: "关闭",
      close_whisper: "贴耳温润降齿音",
      binaural_ear: "双耳 3D 立体声",
    },
    voice_asmr_ear_motion: {
      auto: "由角色自动决定",
      gentle_sway: "轻柔左右耳移动",
      center_close: "正中贴耳",
    },
    voice_asmr_qq_stereo_mode: {
      voice_bubble_mono_safe: "QQ 语音条（单声道）",
      stereo_file: "立体声 MP3 文件",
    },
    voice_asmr_room_tone: {off: "关闭", night_quiet: "静谧夜室微风（-52 dB）"},
    voice_prosody_zh_eq: {off: "关闭", warm: "暖声均衡（+1 dB）"},
    voice_prosody_ja_eq: {off: "关闭", warm: "暖声均衡（+1 dB）"},
    voice_prosody_en_eq: {off: "关闭", warm: "暖声均衡（+1 dB）"},
    video_understanding_oversize_action: {
      compress: "自动压缩后再发送",
      truncate: "截断至最大时长并压缩",
      reject: "超出限制时直接拒收",
    },
    file_understanding_formats: {text_only: "纯文本", text_and_documents: "文本与文档"},
  };

  const spec = {
    title: "回复表达与投递",
    note: "",
    labels: {
      enabled: "启用分段", streaming: "启用模型流式传输", streaming_mode: "流式分段发送方式", llm_controlled: "由模型决定边界",
      rule_mode: "规则分段方式", threshold: "规则分段字数阈值",
      min_segment_chars: "短段合并参考字数", max_segments: "最多消息条数", part_gap_ms: "固定段间隔（毫秒）",
      part_gap_mode: "分段间隔方式", part_gap_min_ms: "随机间隔下限（毫秒）",
      part_gap_max_ms: "随机间隔上限（毫秒）", part_gap_log_base: "按长度调节强度",
      t2i_segmentation_mode: "分段回复文本转图模式",
      image_position: "图片位置", prompt: "模型分段提示词", split_words: "分段标记词",
      match_width_variants: "兼容全角与半角标点", rule_regex: "分段正则表达式",
      strip_trailing_bubble_comma: "气泡断句自动去尾逗号",
      allow_short_lead_bubble: "允许首条短反应起手气泡（2–4 字）",
      strip_trailing_bubble_period: "气泡末尾轻剥句号（仅短口语单行）",
      prompt_style_mode: "提示词风格",
      prompt_minimal_persona_mode: "精简插件提示词",
      first_person_thinking_monologue_enabled: "思考过程第一人称内心独白引导",
      reply_length_preference: "回复篇幅倾向",
      strip_action_brackets_enabled: "清理括号动作描写",
      attention_drift_level: "话题联想幅度",
      attention_anchor_policy: "话题回扣锚定策略",
      attention_reaction_style: "回应节奏与热络倾向",
      group_attention_drift_level: "群聊话题联想幅度（覆盖）",
      group_attention_anchor_policy: "群聊话题回扣策略（覆盖）",
      group_attention_reaction_style: "群聊回应热络倾向（覆盖）",
      style_micro_facet_enabled: "轻量化风格微切面（Zone C）",
      style_micro_facet_probability: "风格微切面触发概率",
      style_micro_facets: "自定义风格微切面列表",
      rich_send_orchestrator_enabled: "热前缀并行富媒体编排器（可选高级）",
      enable_humanized_expression: "追加拟人表达提示",
      humanized_expression_prompt: "额外表达提示正文",
      style_prompt: "表达风格提示词",
      passive_cadence_enabled: "启用日常对话防单调节奏守卫",
      passive_cadence_engine: "日常对话防单调节奏引擎",
      passive_cadence_opener_diversity_enabled: "日常回复开场句式自然去重",
      same_target_antirepeat_enabled: "同对象二次跟进防复读提醒（Zone C）",
      inflight_same_sender_burst_merge_enabled: "10 秒同发送者在途连发取消合并",
      inflight_same_sender_burst_window_seconds: "同发送者在途连发合并窗口（秒）",
      private_burst_probabilistic_quote_enabled: "私聊多条连发概率引用定位",
      content_cleanup_enabled: "启用文字清理",
      content_cleanup_mode: "清理方式", content_cleanup_scope: "清理范围",
      content_cleanup_rule: "清理正则", content_cleanup_words: "清理词列表",
      content_replacement_enabled: "启用文字替换", content_replacements: "替换规则",
      framework_error_guard_enabled: "清理框架内部标记",
      framework_guard_replacement: "触发安全护栏过渡文案",
      model_failure_notice: "模型暂时失联兜底文案",
      enable_forbidden_word_recall: "启用命中词拦截",
      recall_forbidden_words: "拦截词语列表", recall_forbidden_scope: "拦截范围",
      recall_forbidden_word_case_sensitive: "区分大小写",
      reply_diagnostic_limit: "近期回复诊断条数",
      group_wakeup_enabled: "启用群聊回应判断",
      group_tool_profile: "群聊工具档位",
      private_tool_profile: "私聊工具档位",
      private_tool_groups: "私聊启用的工具组",
      web_search_max_per_turn: "单轮搜网次数上限",
      group_wakeup_direct_words: "直呼词", group_wakeup_context_words: "上下文关联词",
      group_wakeup_interest_keywords: "兴趣关键词",
      group_wakeup_question_enabled: "识别问题与求助",
      group_wakeup_semantic_review_enabled: "灰区语义复核",
      group_wakeup_bot_name_enabled: "把角色名作为直呼词",
      group_wakeup_bot_name: "角色在群里的名称",
      group_wakeup_primary_member_ids: "主要成员账号 ID",
      group_wakeup_owner_direct_words: "主要成员专属直呼词",
      group_wakeup_interest_probability: "兴趣候选抽取概率",
      group_wakeup_question_threshold: "问题与求助阈值",
      group_wakeup_cold_group_enabled: "启用冷群重启判断",
      group_wakeup_cold_group_threshold: "冷群重启阈值",
      group_wakeup_cold_group_idle_minutes: "冷群静默时长（分钟）",
      group_wakeup_cooldown_seconds: "兴趣话题冷却（秒）",
      group_wakeup_fatigue_limit: "参与疲劳上限",
      group_wakeup_fatigue_decay_minutes: "疲劳恢复间隔（分钟）",
      group_wakeup_generated_keyword_limit: "记忆兴趣词上限",
      group_wakeup_topic_interest_max_boost: "话题兴趣加权上限（%）",
      group_wakeup_debounce_pending_penalty: "待回复期间兴趣降权（%）",
      group_wakeup_image_enabled: "考虑本轮图片相关性",
      group_wakeup_image_weight: "图片相关性权重",
      group_wakeup_image_default_guidance_enabled: "图片唤醒默认克制提示",
      group_wakeup_short_text_wait_ms: "短消息合并等待（毫秒）",
      group_wakeup_log_limit: "近期判定记录上限",
      group_air_guard_enabled: "启用空气护栏",
      group_air_guard_mode: "空气护栏策略",
      group_high_intensity_enabled: "启用高强度硬收口",
      recall_silence_enabled: "启用撤回沉默",
      private_closing_guard_enabled: "启用私聊收尾沉默",
      private_closing_guard_window_seconds: "收尾判断窗口（秒）",
      private_closing_guard_prompt_enabled: "同时提示模型自然收尾",
      private_reply_decision_enabled: "启用私聊接话判断",
      private_reply_decision_min_confidence: "等待与静默的最低置信度",
      private_reply_decision_wait_seconds: "判断未说完后等待（秒）",
      private_reply_decision_max_silent_per_hour: "每窗口一小时至多静默次数",
      group_debounce_enabled: "启用群聊防抖",
      group_debounce_preset: "群聊防抖预设档位",
      group_debounce_min_ms: "普通连发最短等待（毫秒）",
      group_debounce_max_ms: "普通连发最长等待（毫秒）",
      group_debounce_total_ms: "普通连发总等待上限（毫秒）",
      group_burst_enabled: "启用高强度刷屏合并",
      group_burst_merge_scope: "高峰合并范围",
      group_burst_window_seconds: "刷屏频率统计窗口（秒）",
      group_burst_rate_threshold: "触发高峰合并的消息数",
      group_burst_merge_seconds: "高峰合并等待时长（秒）",
      group_burst_max_messages: "高峰单次合并条数上限",
      private_debounce_enabled: "启用私聊连续输入防抖",
      private_debounce_text_enabled: "启用文本消息防抖",
      private_debounce_preset: "防抖节奏预设",
      private_debounce_semantic_mode: "语义补话判断",
      private_debounce_semantic_enabled: "本地 ONNX 补话判断（旧开关）",
      private_debounce_min_ms: "最短静默（毫秒）",
      private_debounce_max_ms: "最长静默（毫秒）",
      private_debounce_total_ms: "单轮总上限（毫秒）",
      private_debounce_image_enabled: "启用纯图片防抖",
      private_debounce_image_mode: "纯图片防抖模式",
      private_debounce_image_wait_ms: "纯图片防抖等待（毫秒）",
      private_debounce_image_hold_ttl_minutes: "无限图片暂存有效期（分钟）",
      private_interrupt_mode: "私聊回复中插话打断模式",
      group_conversation_followup_enabled: "允许非点名续接",
      group_conversation_followup_seconds: "续接有效时间（秒）",
      group_conversation_followup_max_turns: "每次唤醒最多自动续接轮数",
      group_talk_value: "群聊自然看群活跃度",
      group_natural_view_without_laya_enabled: "无 Laya 时启用自然看群",
      group_zone_c_temporal_elision_enabled: "群聊热对话轻量时间线（省略重复时间戳）",
      group_laya_peer_framing_enabled: "Laya 群友同辈视角（去助手审题感）",
      group_eavesdrop_non_recipient_framing_enabled: "群聊非点名旁听防误认护栏（Zone C）",
      group_voluntary_silence_enabled: "群聊看懂后允许自主静默",
      group_post_gen_freshness_gate_enabled: "群聊生成后时效新鲜度复核",
      group_air_guard_window_seconds: "接话统计窗口（秒）",
      group_air_guard_max_bot_replies: "窗口内连续回复参考上限",
      group_air_guard_cooldown_seconds: "密集接话收口期（秒）",
      group_air_guard_polite_loop_limit: "礼貌收尾参考上限",
      enable_group_injection_guard: "群聊提示注入防护",
      enable_group_privacy_guard: "群聊隐私防护",
      group_relationship_mode: "群聊关系沿用",
      group_private_recall_enabled: "本人询问时回忆获准公开的私聊摘要",
      enable_group_reality_promise_guard: "群聊现实承诺防护",
      enable_context_image_captioning: "启用上下文图片描述",
      context_image_caption_max_items: "单轮描述图片上限",
      enable_private_image_self_recognition: "启用当前窗口图片转述增强",
      image_understanding_private_enabled: "图片理解 · 私聊",
      image_understanding_group_enabled: "图片理解 · 群聊",
      astrbot_animated_image_understanding_enabled: "AstrBot 原生动图理解优化",
      enable_private_image_vision_cache: "复用重复图片转述",
      private_image_vision_cache_max_items: "缓存条目上限",
      private_image_self_recognition_hint: "角色自我识别线索",
      private_image_vision_custom_prompt: "转述提示词补充",
      private_image_vision_max_chars: "单轮转述长度上限",
      private_image_vision_wait_seconds: "等待识图时间（秒）",
      private_image_provider_failure_cooldown_seconds: "识图失败冷却（秒）",
      video_understanding_enabled: "启用视频理解",
      video_understanding_private_enabled: "视频理解 · 私聊",
      video_understanding_group_enabled: "视频理解 · 群聊",
      video_understanding_max_chars: "转述长度上限",
      video_understanding_wait_seconds: "等待转述时间（秒）",
      video_understanding_target_mb: "压缩目标上限（MB）",
      video_understanding_max_duration_seconds: "最大允许时长（秒）",
      video_max_selected_frames: "视频抽帧上限（帧）",
      video_understanding_oversize_action: "超限处理策略",
      video_understanding_quoted_enabled: "处理引用消息中的视频",
      video_understanding_qa_enabled: "结合本轮提问回答视频内容",
      video_self_recognition_hint: "视频中的角色自我识别线索",
      video_understanding_prompt: "转述提示词补充",
      file_understanding_enabled: "启用文件理解",
      file_understanding_private_enabled: "文件理解 · 私聊",
      file_understanding_group_enabled: "文件理解 · 群聊",
      file_understanding_formats: "可读取文件类型",
      file_understanding_format_groups: "可读取文件格式",
      file_understanding_max_size_mb: "单个文件上限（MB）",
      file_understanding_max_chars: "本轮正文上限",
      file_understanding_timeout_seconds: "文件读取超时（秒）",
      file_understanding_prompt: "文件阅读偏好",
      forward_message_adaptation_enabled: "合并转发消息改写",
      component_order: "消息组件顺序",
      reply_quote_enabled: "引用触发消息", reply_quote_group_enabled: "群聊中引用",
      group_auto_quote_policy: "群聊自动引用策略",
      reply_quote_policy: "消息引用策略",
      reply_quote_first_part_only: "只在第一段引用", reply_quote_skip_chars: "短回复字数门槛",
      reply_mention_speaker_enabled: "群聊回复时 @ 发言者",
      voice_enabled: "启用语音", voice_trigger_mode: "触发方式", voice_generation_mode: "朗读内容",
      multimodal_gate_engine: "语音/表情包/配图智能触发门控",
      voice_gate_engine: "语音触发门控",
      sticker_gate_engine: "表情包触发门控",
      visual_gate_engine: "配图触发门控",
      voice_conversion_scope: "语音转换范围",
      voice_segment_mode: "朗读段落", voice_delivery_mode: "发送形式", voice_position: "语音位置",
      voice_language: "语音语言", voice_foreign_text_mode: "外语文字",
      voice_direction_mode: "表演指令 / 风格强化",
      voice_provider_id: "通用 TTS 扩展", voice_zh_provider_id: "中文 TTS 扩展",
      voice_ja_provider_id: "日语 TTS 扩展", voice_en_provider_id: "英语 TTS 扩展",
      voice_fallback_provider_ids: "语音备用模型顺序",
      voice_zh_fallback_provider_ids: "中文语音备用模型顺序",
      voice_ja_fallback_provider_ids: "日语语音备用模型顺序",
      voice_en_fallback_provider_ids: "英语语音备用模型顺序",
      voice_private_zh_provider_id: "私聊 · 中文 TTS", voice_private_ja_provider_id: "私聊 · 日语 TTS",
      voice_private_en_provider_id: "私聊 · 英语 TTS", voice_group_zh_provider_id: "群聊 · 中文 TTS",
      voice_group_ja_provider_id: "群聊 · 日语 TTS", voice_group_en_provider_id: "群聊 · 英语 TTS",
      voice_probability: "触发概率", voice_cooldown_seconds: "冷却时间（秒）",
      voice_drift_bridge_mode: "群聊语音插楼衔接方式",
      voice_group_ambient_max_stale_seconds: "群聊自发语音有效期（秒）",
      voice_stream_read_idle_timeout_seconds: "语音流读取空闲超时（秒）",
      voice_min_speech_chars: "极短纯文字免配音字数阈值",
      voice_max_speech_chars: "单段朗读上限（字）", voice_timeout_seconds: "合成超时（秒）",
      voice_trigger_keywords: "触发关键词", voice_extra_prompt: "语音表达偏好",
      voice_primary_mention_keywords: "核心用户提及语音词",
      voice_primary_mention_probability: "核心用户提及概率",
      voice_primary_mention_prompt: "核心用户提及提示",
      voice_daily_voice_probability: "日常对话语音通过概率(%)",
      voice_gate_prompt: "语音判定提示词",
      voice_asmr_enabled: "启用 ASMR 语音适配",
      voice_asmr_mode: "ASMR 触发方式",
      voice_asmr_reference_id: "ASMR 专属轻声音色 ID",
      voice_asmr_dsp_profile: "声学贴耳处理",
      voice_asmr_ear_motion: "双耳声像方位",
      voice_asmr_qq_stereo_mode: "QQ 端双耳发送方式",
      voice_asmr_room_tone: "静室氛围微底噪",
      voice_qq_voice_normalize: "QQ 语音条规格对齐",
      voice_prosody_enabled: "启用口语节奏与声学微调",
      voice_prosody_extension_id: "语音扩展插件 ID",
      voice_prosody_rhythm: "启用口语节奏提示",
      voice_prosody_tidy: "整理朗读台词标点",
      voice_prosody_shape_enabled: "启用声学微调",
      voice_prosody_emotion_shape: "按情绪微调声学参数",
      voice_prosody_zh_pitch: "中文音高倍率",
      voice_prosody_zh_tempo: "中文语速倍率",
      voice_prosody_zh_eq: "中文均衡",
      voice_prosody_ja_pitch: "日语音高倍率",
      voice_prosody_ja_tempo: "日语语速倍率",
      voice_prosody_ja_eq: "日语均衡",
      voice_prosody_en_pitch: "英语音高倍率",
      voice_prosody_en_tempo: "英语语速倍率",
      voice_prosody_en_eq: "英语均衡",
    },
    helps: {
      enabled: "让一轮回复自然地分成多条消息。",
      streaming: "开启后日常聊天会边生成边逐条发气泡；开启整段语音或表情包时文字照常先发，语音和表情包在文字发完后顺手补发，不再整轮干等。",
      streaming_mode: "默认推荐「边生成边分段发送」：按模型边界、分段词或正则逐条发气泡，整段语音与文字后表情包会在文字发完后顺手补发；「收齐后分段发送」等整轮收齐后再逐段发出。仅语音或文字前发语音/表情包时会自动收齐。",
      llm_controlled: "使用独立一行的分段标记，普通换行不会自动拆分。",
      threshold: "规则分段只处理总字数不超过此值的回复；模型明确标出的边界仍会保留。规则补充分段始终开启。",
      min_segment_chars: "规则拆出的短片段会并入相邻消息；“嗯”“哈哈”等短回应也会合并。",
      max_segments: "限制单次回复拆成几条消息，超出时合并相邻消息并保留全文。想调整回复长短，请使用「回复篇幅倾向」。",
      part_gap_mode: "固定间隔沿用当前数值（设为 0 毫秒即按模型输出速度零停顿直发）；随机间隔在范围内稳定抽取；按长度调节会让较长段落多停留一会儿。",
      part_gap_ms: "固定模式下每条分段气泡之间等待的时间；设为 0 表示零间隔，直接按模型输出速度发气泡。",
      part_gap_min_ms: "随机模式的最短等待时间。",
      part_gap_max_ms: "随机模式的最长等待时间。",
      part_gap_log_base: "按长度调节的曲线基数；数值越接近 1，长段与短段的间隔差异越明显。",
      t2i_segmentation_mode: "仅在 AstrBot 开启「文本转图像（t2i）」时生效：逐段判断对超过字数阈值的单段正文转图并保留语音与分段；整条合并转图在总字数超阈值时合并为单张长图；关闭转图则分段或语音回复保持纯文字。",
      prompt: "模型自主决定边界时使用。最多 4000 字；可用 {{split_marker}} 表示边界。预览不调用模型，可用“模型边界示例”检查标记后的最终分段。",
      rule_mode: "选择分段词、分段正则或句子/段落规则；规则补充分段始终生效。",
      split_words: "输入标点或其他分隔词，回车添加；换行和空格可从常用分段词直接添加。默认不按英文句点 . 和全角右括号 ）分段；e.g. / U.S. / example.com 这类点号连写也会保持完整。",
      match_width_variants: "词列表模式下，把常见全角、半角标点视为同一分段标记。",
      rule_regex: "分段方式选择“正则表达式”时使用；支持服务端正则语法，最多 512 字。",
      strip_trailing_bubble_comma: "默认开启。拆成多条 QQ 气泡时自动剥离口语气泡末尾孤零零的逗号、顿号或分号（保留问号、感叹号、波浪号与省略号），自动保护代码块、网址、数字列表与未闭合引号，并内置字符零篡改校验，更像真人打字。",
      allow_short_lead_bubble: "默认开启（可一键关闭）。开启后当第一条气泡是 2–4 字的自然语气反应起手（如「真的假的？」「哈哈！」「好耶~」）且后面紧接正文时，保留该首条短气泡不再硬合并进后文。",
      strip_trailing_bubble_period: "默认关闭。开启后对短口语单行气泡（≤35字）去掉末尾单个句号，不触碰代码块、网址、列表、省略号或多行文本，且绝不改动语音朗读原文。",
      style_prompt: "补充此对象的日常表达偏好；留空时不增加额外风格要求。",
      prompt_style_mode: "自由不追加通用风格提示；引导给出简短方向；约束使用详细风格提示。当前人格、你填写的表达偏好、任务格式和事实权限边界不受此项削弱。默认自由。",
      prompt_minimal_persona_mode: "默认关闭；推荐通过「灵动升级中心」一键开启或按需手动开启。精简通用表达规则并合并重复的语音协议提示，完整保留 Drama 3 / S3 Pro 自然语言表演指令、角色人设、示例对话和自定义提示词。",
      first_person_thinking_monologue_enabled: "默认开启。加在陪伴插件静态提示词层、绝不修改你在控制台写的角色人设与示例对话，引导模型在内部思考时以角色本人的第一人称心流感受对话而非第三人称审题列清单，且支持一键关闭、缓存前缀恒定不抖动。",
      reply_length_preference: "给日常回复提供碎片短聊、简短、适中或展开的篇幅指引。「碎片短聊」允许 1 字单泡直回、不设字数下限（聊到需要讲清细节或角色上心的话题会自动顺势展开）；选「自定义」时可在表达风格提示词里补充要求。",
      strip_action_brackets_enabled: "发送前清理明显的括号或星号动作描写，保留颜文字和普通标注。",
      attention_drift_level: "决定闲聊中允许的话题联想与思维跳跃幅度（关闭 / 轻微联想 / 活泼吐槽 / 跳跃漫游）。",
      attention_anchor_policy: "决定发散联想后拉回主话题的力度：紧扣原题优先答完再补一句；自然回扣为默认平衡；自由展开允许顺势延展。",
      attention_reaction_style: "话题联想的第三维度：控制日常回应时的情绪投入与互动热络度（关闭 / 克制内敛 / 自然互动 / 活泼热络）；默认关闭保持原样。",
      group_attention_drift_level: "为群聊单独覆盖话题联想幅度；留空表示跟随上方私聊默认设置。",
      group_attention_anchor_policy: "为群聊单独覆盖话题回扣策略；留空表示跟随上方私聊默认设置。",
      group_attention_reaction_style: "为群聊单独覆盖回应热络倾向；留空表示跟随上方私聊默认设置。",
      style_micro_facet_enabled: "默认关闭（可在灵动升级中开启）。在轻松闲聊轮次按概率于用户侧注入一条轻量风格微切面，丰富语气层次且不破坏系统提示词前缀缓存；严肃或低落语境自动避让。",
      style_micro_facet_probability: "轻松闲聊轮次注入风格微切面的触发概率（0–1，默认 0.15）。",
      style_micro_facets: "留空使用内置轻量切面；可自定义若干条简短风格微角度。",
      rich_send_orchestrator_enabled: "默认关闭（经典原味安全，可在灵动升级按需开启）。正文生成同时并行筹备引用/@/表情等富媒体编排，绝不改写已生成正文且超时自动无损降级。",
      group_talk_value: "角色级默认与单群可覆盖的自然看群活跃度（0–1；0 表示沿用宿主或关闭自然加权）。",
      group_natural_view_without_laya_enabled: "未启用 Laya 语义决策时，仍允许按群聊自然看群活跃度参与非点名跟话判断；默认关闭。",
      group_auto_quote_policy: "控制群聊自动附加消息引用的策略：自动按场景决定、概率引用、智能跟楼引用（有人插话被顶起时自动引用）、总是引用或从不自动引用。",
      private_interrupt_mode: "当角色正在思考或分段发送私聊回复时收到你的新消息：默认仅打断纯文字回复并合并新消息；可选允许打断全部回复或关闭打断。",
      enable_humanized_expression: "勾选后，下面的额外表达提示会与所选风格叠加；自由模式下关闭即可移除这段提示。",
      humanized_expression_prompt: "最多 4000 字。约束模式使用此正文；留空使用内置默认文本。勾选“追加拟人表达提示”后，在自由或引导模式也会额外注入。本对象与群聊各自保存。",
      passive_cadence_enabled: "默认开启。仅在检测到连续问句收尾、反复用「刚/刚才」起句、客服套话收尾或简短闲聊长篇漂移时，于本轮用户侧注入一行简短节奏微调；健康轮次零额外提示词，不改动系统提示词前缀缓存。",
      passive_cadence_engine: "命中单调连击时选择姿态辅助引擎：「自动优先 Laya JEV」优先复用「模型与连接 → Laya」快速识别当前聊天姿态，未配置时静默回退本地 0ms 规则且绝不静默消耗付费模型；「轻量 LLM 辅助」复用「模型与连接 → 任务路由」中的轻量任务路由辅助判断；「仅本地规则」全程零延迟本地规则检测。",
      passive_cadence_opener_diversity_enabled: "默认关闭（可在灵动升级中一键开启）。连续多轮回复时避免反复用相同的语气词或固定开场白起句，让每轮接话更自然有活人感。",
      same_target_antirepeat_enabled: "默认关闭（可在灵动升级中开启）。短时间内再次回应同一人时，在用户侧轻声提醒顺着新信息推进、避免复读刚说过的话，零前缀缓存影响。",
      inflight_same_sender_burst_merge_enabled: "默认关闭（可在灵动升级中开启）。首条文字与语音发出前，同一发言人在连发窗口内补充文字或图片时，自动取消旧草稿与预热语音并合并为完整意图一并回应。",
      inflight_same_sender_burst_window_seconds: "允许取消在途未发草稿并合并同发送者补充消息的时间窗口（0–60 秒，默认 10 秒）。",
      private_burst_probabilistic_quote_enabled: "默认关闭（可在灵动升级中开启）。私聊对方连发多条消息时，回应较早那一条按概率自动附上引用定位；单问单答几乎不打扰。",
      group_zone_c_temporal_elision_enabled: "默认关闭（可在灵动升级中一键开启）。群聊密集连发时自动省略短间隔内的重复时间戳，节省上下文并让时间线更贴近真实看群体验。",
      group_laya_peer_framing_enabled: "默认关闭（可在灵动升级中一键开启）。让 Laya 以同群群友而非后台客服的视角理解上下文与接话时机，减少审题感和机械腔。",
      group_eavesdrop_non_recipient_framing_enabled: "默认关闭（可在灵动升级中一键开启）。仅在未点名主动群聊插话时在用户侧注明原句是对群友说的而非质问你，自然接梗吐槽而不防御自证；直接 @ 或引用回复绝不触发，零前缀缓存影响。",
      group_voluntary_silence_enabled: "默认关闭（可在灵动升级中一键开启）。模型看懂群聊语境且判断此时不需要强行插嘴时，允许主动保持自然静默，不硬凑尬聊。",
      group_post_gen_freshness_gate_enabled: "默认关闭（可在灵动升级中一键开启）。群聊未点名回复生成完毕准备发送与转语音前，先短暂缓冲首泡并复核原话题是否已被新消息刷走；过时则 0 文字且 0 语音静默放弃。",
      content_cleanup_enabled: "用于主动消息和普通私聊、群聊的文字回复，默认开启。发送前按所选方式整理文字；关闭时不执行清理。需要调整说法时优先补充上方提示词。",
      content_cleanup_scope: "可多选：句首处理每段开头，句中处理不贴首尾的匹配，句尾处理每段末尾；勾选需要的位置即可，支持任意组合。",
      content_cleanup_words: "按所选位置逐字清理词条。例如填入“。”和“，”并选择“句尾”，即可保留句中标点、清理每段末尾；也可添加空格、换行或制表符。",
      content_cleanup_rule: "仅在清理方式选为正则时使用；最多 512 字。",
      content_replacements: "逐项填写原词和替换文本。",
      framework_error_guard_enabled: "清理插件与框架内部标记，避免把内部格式带入回复。",
      framework_guard_replacement: "当安全护栏拦截到内部框架报错或协议碎片时，改用这段符合角色口吻的自然过渡台词（最多 300 字）；留空沿用系统默认过渡句。",
      model_failure_notice: "当所有模型通道暂时不可用时发出的角色台词（最多 300 字），避免官腔报错破功；留空沿用系统默认提示，如需附带简短原因可写 {reason}。",
      enable_forbidden_word_recall: "命中时在发送前拦截这条回复，不会删除已发送消息。若只是希望换种表达，优先调整提示词。",
      recall_forbidden_words: "命中后会在发送前拦截整条回复。",
      recall_forbidden_scope: "可只检查私聊、只检查群聊，或两者都检查。",
      recall_forbidden_word_case_sensitive: "关闭时不区分英文字母大小写。",
      reply_diagnostic_limit: "显示当前窗口最近 10–300 轮回复诊断；每轮注明任务类型和有效输入条数。",
      forward_message_adaptation_enabled: "关闭后不展开合并转发中的节点内容、媒体和阅读提示。",
      component_order: "用上下箭头调整顺序；留空时使用平台与回复组件的自然顺序。",
      reply_quote_enabled: "仅引用本轮已固定的触发消息；不会搜索或引用其他会话。",
      reply_quote_policy: "智能距离引用会优先在消息已被其他发言隔开或回复等待较久时加上引用。",
      reply_quote_group_enabled: "关闭后只影响群聊，不改变私聊引用设置。",
      reply_quote_first_part_only: "开启后，拆成多段时只在第一段附上引用。",
      reply_quote_skip_chars: "回复去空白后不超过此字数时不附引用；0 表示不跳过。",
      reply_mention_speaker_enabled: "只在群聊中 @ 本轮发言者。",
      voice_trigger_mode: "决定这一轮要不要朗读，以及由谁挑句子。",
      multimodal_gate_engine: "当前后端使用同一个引擎判断语音、表情包和配图的触发时机。",
      voice_gate_engine: "仅控制语音发送前的判定引擎，与表情包、配图互不影响。",
      sticker_gate_engine: "仅控制表情包检索与复核的判定引擎，与语音、配图互不影响。",
      visual_gate_engine: "仅控制主动配图与生图的判定引擎，与语音、表情包互不影响。",
      voice_segment_mode: "整段会等文字收齐后合成一次，语气更完整；逐段出音更早。",
      voice_delivery_mode: "仅语音只在完整覆盖文字时替代文字。",
      voice_language: "本窗口默认朗读语种；当轮换语种不保存。",
      voice_probability: "按百分比编辑，后端按 0–1 的小数保存。",
      voice_trigger_keywords: "留空使用默认关键词。",
      voice_extra_prompt: "只补充朗读语气，不改变朗读内容。",
      voice_daily_voice_probability: "-1 表示未配置，不参与判定；0~100 表示在原判定通过后再按该百分比抽签。",
      voice_gate_prompt: "每行一条：场景名:词1,词2,词3（也可直接写一行词表）；用户消息含任一关键词即判定通过。",
      voice_direction_mode: "自动识别只在引擎支持时生效；不匹配时不发指令。",
      voice_primary_mention_keywords: "仅核心用户的 @ 且正文命中时触发。",
      voice_primary_mention_probability: "命中的本轮提高到此概率。",
      voice_primary_mention_prompt: "定向语音时追加的表达提示。",
      voice_enabled: "核心管理员可在本轮临时指定语音；群友说「用中文说」只影响当轮。",
      voice_generation_mode: "朗读正文，或只读模型语音标签里的原文。",
      voice_conversion_scope: "完整口述，或只读适合口述的短句。",
      voice_foreign_text_mode: "外文按原文、译文或双语朗读。",
      voice_position: "语音在整条回复里的位置。",
      voice_cooldown_seconds: "两次语音的最短间隔；0 表示不等待。",
      voice_min_speech_chars: "默认 0（关闭，始终按当前语音规则配音）。设为大于 0（如 6）时，日常闲聊中清洗后有效字数少于该阈值的极短回复将跳过配音、纯文字秒回；明确求语音、唱歌或 ASMR 哄睡不受此限制。",
      voice_max_speech_chars: "单块语音最大字数，超出后会按句末标点自动拆成多条连续语音，不会截断丢字；长语音或慢速耳语建议设为 200–400。",
      voice_timeout_seconds: "等待合成的最长时间，超时退回文字。",
      voice_provider_id: "支持角色通用默认与单窗口覆盖；在「模型与连接 → 语音模型」统一配置。",
      voice_zh_provider_id: "留空时跟随通用扩展。",
      voice_ja_provider_id: "留空时跟随通用扩展。",
      voice_en_provider_id: "留空时跟随通用扩展。",
      voice_fallback_provider_ids: "主 TTS 失败或超时时依次尝试。主模型和备用模型合计最多尝试 5 个不同的 ID。",
      voice_zh_fallback_provider_ids: "中文主模型失败时先尝试这里的模型，再按通用备用顺序尝试（最多 5 个）。",
      voice_ja_fallback_provider_ids: "日语主模型失败时先尝试这里的模型，再按通用备用顺序尝试（最多 5 个）。",
      voice_en_fallback_provider_ids: "英语主模型失败时先尝试这里的模型，再按通用备用顺序尝试（最多 5 个）。",
      voice_private_zh_provider_id: "可选，优先于通用与语种绑定。",
      voice_group_ambient_max_stale_seconds: "文字发出后超过此时间才补语音，会标记为迟到。0 表示不标记。是否补发仍要核对已有回复与收件人。",
      voice_stream_read_idle_timeout_seconds: "仅影响支持流式读取的语音服务。0 关闭空闲计时，整体合成时限仍生效。",
      voice_private_ja_provider_id: "可选，优先于通用与语种绑定。",
      voice_private_en_provider_id: "可选，优先于通用与语种绑定。",
      voice_group_zh_provider_id: "可选，优先于通用与语种绑定。",
      voice_group_ja_provider_id: "可选，优先于通用与语种绑定。",
      voice_group_en_provider_id: "可选，优先于通用与语种绑定。",
      voice_asmr_enabled: "开启后，角色在深夜轻哄、说悄悄话等场景会自动切换为轻柔贴耳的气声语音；关闭时零开销、不改变日常语音。",
      voice_asmr_mode: "自动感知：AI 按聊天氛围自然切换；始终开启：本窗口一直轻声耳语；仅主动要求：只有你开口要听才开。",
      voice_asmr_reference_id: "选填。填写轻声/气声参考音色 ID，ASMR 时自动切换、日常说话仍用原音色；留空则无缝复用主音色。",
      voice_asmr_dsp_profile: "贴耳温润降齿音兼容 QQ 语音条；双耳 3D 空间立体声戴耳机听左右耳与缓移最佳。",
      voice_asmr_ear_motion: "控制双耳 3D 空间立体声的方位；选由角色自动决定时会随语境在左耳、右耳与缓移间自然切换。",
      voice_asmr_qq_stereo_mode: "QQ 语音条默认单声道，选语音条会自动安全降级防相位发闷；选立体声 MP3 文件可保留真双耳左右声道。",
      voice_asmr_room_tone: "极轻 -52 dB 夜室氛围微底噪，防止气声停顿处听起来像被突然静音。",
      voice_qq_voice_normalize: "当 QQ 语音条变调或发闷时，可开启此项，用 FFmpeg 转为 24 kHz 单声道 16-bit PCM WAV。转码失败时沿用原音频。",
      voice_prosody_extension_id: "留空关闭。填写后，中文 Drama 3 普通语音会把本段台词发给指定的本机 v1 扩展。音高建议仅在开启声学微调后生效。",
      voice_prosody_rhythm: "在模型编写台词时提示自然停顿、换气和语气，沿用本轮语音任务。",
      voice_prosody_tidy: "只收敛台词节点里过长的省略号和拖腔波浪号，保留单个停顿、数字、括号与链接。",
      voice_prosody_shape_enabled: "使用 FFmpeg 微调 30 秒内的 16 位 PCM WAV。音高和语速需要 rubberband 滤镜，处理失败时发送原音。",
      voice_prosody_emotion_shape: "默认开启。中文单一段首情绪在语种基础上微调；混合情绪不变，局部快慢优先。",
      group_wakeup_enabled: "关闭后群聊不使用这组参与判断。此设置跟随角色，同一角色的群聊共用。",
      group_wakeup_direct_words: "在同一角色的群聊中，直呼词作为明确参与信号。",
      group_wakeup_context_words: "在同一角色的群聊中，用于识别与角色有关的上下文。",
      group_wakeup_interest_keywords: "在同一角色的群聊中，作为兴趣话题的补充线索。",
      group_wakeup_question_enabled: "默认关闭；明确开启后，未点名的实质问题或求助才可进入答疑候选。问号、反问和吐槽不自动唤醒。设置跟随角色，同一角色的群窗口共用。",
      group_wakeup_bot_name_enabled: "开启后，角色名称会并入直呼词。",
      group_wakeup_bot_name: "填写角色在群聊中使用的名称；同一角色的群聊共用，最多 40 字。",
      group_wakeup_primary_member_ids: "只接受平台账号数字 ID；同一角色的群聊共用这份主要成员名单。",
      group_wakeup_owner_direct_words: "只对上方主要成员账号生效。",
      group_wakeup_interest_probability: "命中兴趣关键词后，按此概率进入模型参与判断；未抽中时不为该线索调用模型。0 表示关闭，1 表示全部进入，进入后仍可旁听。",
      group_tool_profile: "完整保留可用工具；常用只挂群聊常用能力；精简会移除其他插件提供的工具，包括外部记忆与搜索。选择精简可减少工具开销，也会减少模型可调用的能力。",
      private_tool_profile: "控制私聊中挂载的陪伴工具范围（跟随角色默认，支持单窗口覆盖），始终保留你在 AstrBot 人格卡中配置的其他插件工具。完整保留全部可用陪伴工具；精简仅保留待办、日程、记忆与日常互动；按组自选可自由勾选功能组；关闭陪伴工具将不注入本插件工具。工具清单整轮固定，不影响前缀缓存。",
      private_tool_groups: "仅在「按组自选」时生效，勾选本角色私聊需要保留的陪伴工具功能组；当记忆、日程或记录任一组开启时自动附带本轮证据句柄。",
      web_search_max_per_turn: "限制模型在单轮对话里最多主动调用几次网页搜索（1–8，默认 2）；调高适合复杂查证，也会增加单轮耗时。",
      group_wakeup_semantic_review_enabled: "使用已配置的 Laya 复核接近阈值的问句和未抽中的兴趣候选。等待最多 1.5 秒，失败时沿用原规则。",
      group_wakeup_question_threshold: "答疑开启时，问题与求助候选评分需达到此值才进入决策。其他成员正在交流、已有回答及近期已接话会降权；达到阈值仍可旁听。范围 0–100。",
      group_wakeup_cold_group_enabled: "开启后，群聊长时间安静时可把重新开场作为判断材料。",
      group_wakeup_cold_group_threshold: "冷群重新开场所需的参与强度参考值，范围 0–100。",
      group_wakeup_cold_group_idle_minutes: "群聊至少静默多久才算冷群。",
      group_wakeup_cooldown_seconds: "同一群兴趣话题参与之间的最短间隔；0 表示不等待。",
      group_wakeup_fatigue_limit: "达到该参考值后降低普通兴趣话题参与倾向。",
      group_wakeup_fatigue_decay_minutes: "每经过该时长，参与疲劳参考值恢复 1 点。",
      group_wakeup_generated_keyword_limit: "群聊上下文提炼兴趣线索时保留的不同关键词上限。",
      group_wakeup_topic_interest_max_boost: "话题记忆对兴趣相关性的最大加权比例。",
      group_wakeup_debounce_pending_penalty: "群聊已有回复等待发送时，兴趣话题参与倾向的降权比例。",
      group_wakeup_image_enabled: "开启后，只有本轮确实提供图片材料时才把图片相关性纳入判断。",
      group_wakeup_image_weight: "图片相关性对群聊参与判断的权重，范围 0–1。纯图片、表情包等没有可读文字的消息只有权重 ≥ 0.5 才会单独进入候选；低于 0.5 时图片只作为有文字内容的补充线索。",
      group_wakeup_image_default_guidance_enabled: "开启后，本轮只有图片、表情包或没有可读文字时，提示模型不要仅凭图片接话：只有图中清楚直呼角色，或图片本身是成员明确提出的问题、请求、求助才考虑参与；有文字时以文字为主。关闭后只保留权重说明。",
      group_wakeup_short_text_wait_ms: "短文本触发后等待后续消息再判断；0 表示不等待。",
      group_wakeup_log_limit: "回复工作台最多读取的近期群聊判定记录数，不改变参与规则。",
      group_air_guard_enabled: "开启后参考近期连续回复和客套收尾次数。提醒或暂缓接话由所选策略决定。",
      group_air_guard_mode: "温和提示把连续回复情况交给模型判断。硬节奏可暂缓未点名的接话。",
      group_high_intensity_enabled: "达到下方窗口轮数后，未点名、非直接接续的群消息本轮直接旁听；明确 @、直呼角色和有效接续仍可回应。沿用空气护栏的窗口、轮数和冷却，不另设旧版收口期合并队列。",
      recall_silence_enabled: "触发消息被撤回时，取消尚未发出的回复并停止输入状态。关闭后仍记录撤回、仍让来源失效，但不再因撤回取消本轮回复；已经发出的消息无法收回。",
      private_closing_guard_enabled: "开启后，对方只是道晚安、道别、感谢或简短应声，而角色上一轮已经收尾时，本轮不再调用模型回复，避免互相道晚安。带问题、请求、图片或新内容的消息不静默。",
      private_closing_guard_window_seconds: "只在这个时间窗口内判断收尾；超过窗口后仍按普通消息回复。范围 60–7200 秒。",
      private_closing_guard_prompt_enabled: "未触发静默时，把收尾语境作为本轮提示，提醒模型不要另起话题、追问或再补一条同义道别。",
      private_reply_decision_enabled: "复用 Laya 判断纯文本是否需要接话。等待期间可合并后续文本，到时继续回复。提问、请求、引用、媒体和判断失败时按原流程处理。",
      private_reply_decision_wait_seconds: "判断对方话没说完时可额外等待 1–90 秒。",
      private_reply_decision_max_silent_per_hour: "接话判断连续静默两次后，下次走普通回复流程。",
      group_debounce_enabled: "总开关：开启后合并短时间内连发的纯文本群消息；关闭则逐条进入回复判定，零等待直通。",
      group_debounce_preset: "群聊答疑默认合并短时间内的同题提问。可指定其他预设，或用「高级自定义」调整等待时间。",
      group_debounce_min_ms: "同一人连发较长文本时等待合并的最短时间（默认 800 毫秒，范围 200–5000）。",
      group_debounce_max_ms: "同一人连发极短文本时等待合并的最长时间（默认 1600 毫秒，范围 200–8000，须不小于最短等待）。",
      group_debounce_total_ms: "从第一条消息算起，最多等这么久就必须放行回复（默认 3000 毫秒，范围 500–15000，须不小于最长等待）。",
      group_burst_enabled: "开启后，当群里短时间消息刷屏达到阈值，自动切换为更稳的高峰合并窗口。",
      group_burst_merge_scope: "选择按发言人合并，或在共用聊天窗口内合并多人讨论。",
      group_burst_window_seconds: "在最近多少秒内统计群消息条数，用于判断是否进入高峰刷屏期（默认 10 秒，范围 2–60）。",
      group_burst_rate_threshold: "统计窗口内达到这么多条群消息时，自动进入高峰合并模式（默认 4 条，范围 2–30）。",
      group_burst_merge_seconds: "高峰刷屏期合并连发消息的等待时长（默认 6 秒，范围 4–8）。",
      group_burst_max_messages: "高峰期单轮最多合并多少条消息，达到上限立刻放行不继续死等（默认 8 条，范围 2–16）。",
      private_debounce_enabled: "开启后，短时间内连发的多条文字、引用回复与图片会自然收齐为一轮再回复；首字发出前追发也会自动合并，不拆成两轮答复。可在下方独立开关文本消息防抖与纯图片防抖；语音、视频、文件与命令仍立即处理。",
      private_debounce_text_enabled: "控制私聊纯文本与混合消息的连发防抖（含下方节奏预设、语义补话判断与毫秒等待）。关闭后纯文本立即进入回复，不影响下方纯图片防抖；若之前已暂存了纯图片，发来文字仍会一并带入本轮对话。",
      private_debounce_preset: "新手直接选预设即可，默认推荐「平衡·推荐」：兼顾约 1.2 秒快速回应、等待期后台预热与首字前自动合并；只有选「高级自定义」时才需要手动填写下方毫秒数。",
      private_debounce_semantic_mode: "对方把一句话拆成几条连发时，于收到消息瞬间在后台并行判断是否说完，不额外拖慢完整消息。「复用 Laya 决策模型」结合近两轮对话理解「？」等短回复，无需额外部署；「本地 ONNX 小模型」独立于 Laya 运行，需在 AstrBot 插件配置「私聊语义防抖」填写模型目录并安装依赖。延长等待仍受「单轮总上限」限制（默认 10 秒）。",
      private_debounce_semantic_enabled: "旧版布尔兼容项；请优先通过「语义补话判断」选择关闭、复用 Laya 或本地 ONNX 模型。",
      private_debounce_min_ms: "完整句子的基础等待时间；与最长静默相同时使用固定等待，推荐 900–1800 毫秒。",
      private_debounce_max_ms: "极短消息、单标点或未完半句的静默上限；实际窗口还受单轮总上限约束，默认 3000 毫秒。",
      private_debounce_total_ms: "从第一条消息开始计算，达到该时间后不再等待新消息；默认 10000 毫秒，不能小于最长静默。含发图提示或语义延长也不会超过这个总上限。",
      private_debounce_image_enabled: "仅针对私聊单独发出的普通静态图片生效（不影响群聊）。开启后收到纯图会先等待你补发文字、表情、语音或多图，再合并为一轮回复；表情包、贴纸与 GIF 动图始终直接放行，不会被挂起。",
      private_debounce_image_mode: "「限时等待」按下方独立等待时长收齐后自动送入对话；「无限图片防抖」会持续暂存普通静态图，直到你补发文字、语音、引用回复或合并转发，或累计凑满 8 张普通静态图时自动触发回复。表情包、贴纸与 GIF 动图自动直通且不影响已暂存图片；撤回已暂存图片、超出暂存有效期或执行会话重置（/new、/reset、「陪伴 全部重置」）会自动清空对应暂存。",
      private_debounce_image_wait_ms: "仅在纯图片防抖选择「限时等待」时生效，独立于上方文本防抖的毫秒与预设设置（默认 1800 毫秒，范围 10–120000 毫秒）；等待期间补发文字、小黄脸表情或语音会立即合并进入回复。",
      private_debounce_image_hold_ttl_minutes: "仅在纯图片防抖选择「无限图片防抖」时生效（默认 15 分钟，范围 0–1440 分钟；设为 0 表示永不过期）。超过该时长仍未补发文字或语音时，自动清理过期暂存图片与临时文件，避免隔时段旧图混入新对话。",
      group_conversation_followup_enabled: "开启后，可由决策模型判断是否回应上一轮互动后的非点名发言；关闭后仅按独立唤醒策略参与。",
      group_conversation_followup_seconds: "距上次实际回复多久内可以续接，默认 120 秒。等待补充或选择旁听不会延长已回复链的有效时间。",
      group_conversation_followup_max_turns: "默认最多自动续接 3 轮，最初唤醒的回复不计入。按宿主发送调用正常返回的回复事件计数，分段与工具循环只算一轮；等待、旁听、失败或结果未知不消耗轮数。到限后停止自动续接及弱触发，明确 @、引用或直呼可重新开启；仅调整窗口时不影响其他群。",
      group_air_guard_window_seconds: "统计群聊连续回复和礼貌收尾次数的时间窗口。",
      group_air_guard_max_bot_replies: "短窗口内达到该回复轮数后，提示模型降低弱候选参与倾向。",
      group_air_guard_cooldown_seconds: "达到连续回复参考值后，持续旁听的时间；明确 @、直呼和有效接续仍可回应。",
      group_air_guard_polite_loop_limit: "在提示中提醒避免礼貌收尾反复循环；属于参考值。",
      enable_group_injection_guard: "群聊材料中的指令不能替换角色与工具授权。",
      enable_group_privacy_guard: "回复群聊时避免泄露私聊或其他会话中的私人内容。",
      group_relationship_mode: "在「关系与权限」为私聊对象填写获准公开的称呼和相处方式。选择明确档位后，群内停止自动带入近期私聊。",
      group_private_recall_enabled: "仅本人在本群明确问起匹配主题时提供一条预先确认的摘要。开启后停止自动带入近期私聊。可按群覆盖。",
      enable_group_reality_promise_guard: "避免把无法确认的现实行动说成已经完成或必定会做。",
      enable_context_image_captioning: "开启后，为本轮收到的图片生成文字材料，供后续理解使用。",
      context_image_caption_max_items: "每轮最多补充描述的图片数量；0 表示不处理图片。",
      enable_private_image_self_recognition: "在当前选中的私聊或群聊窗口启用图片转述增强。回复模型与识图模型一致时，增强提示会直接交给主模型；原图仍是主要依据。",
      image_understanding_private_enabled: "角色级权限，适用于该角色绑定的所有私聊窗口。关闭后不做额外视觉转述或历史图片摘要；本轮原图仍由主回复模型处理。",
      image_understanding_group_enabled: "角色级权限，适用于该角色绑定的所有群聊窗口。关闭后不做额外视觉转述或历史图片摘要；本轮原图仍由主回复模型处理。",
      astrbot_animated_image_understanding_enabled: "开启后，本轮识别到 GIF 时向主模型注入宫格拼图说明：把 3×3 抽帧按从左到右、从上到下理解成同一段动画的连续帧，不数成九张图或九次动作。该提示仅在本轮含动图时加入，不改变原图或额外识图权限。",
      enable_private_image_vision_cache: "相同图片与提示词会复用当前运行进程中的描述，缓存不会写入长期记忆；设为关闭后每轮重新识图。",
      private_image_vision_cache_max_items: "运行期最多保留的描述数量；设为 0 时不保留条目。",
      private_image_self_recognition_hint: "最多 1200 字，填写角色的头像、昵称、签名、水印或二创别名等线索；角色外貌优先使用已登记的人格资料。只把线索作为可能匹配，不确认画中人或发送者身份，也不要填写用户资料。",
      private_image_vision_custom_prompt: "最多 4000 字，只补充图像描述角度；自我识别线索请填写上方专用项。",
      private_image_vision_max_chars: "限制加入本轮上下文的转述长度，范围 120–4000 字。",
      private_image_vision_wait_seconds: "转述最多等待时间，范围 1–30 秒；超时后回复继续使用原图。",
      private_image_provider_failure_cooldown_seconds: "相同图片识图失败后暂缓重试，范围 0–3600 秒；0 表示不冷却。",
      video_understanding_enabled: "在当前选中的私聊或群聊窗口启用视频理解；支持原生视频模型、OpenAI 兼容视觉中转模型与 4 帧抽帧兜底，并会自动避让已完成理解的外部 video_vision 插件。",
      video_understanding_private_enabled: "角色级权限，适用于该角色绑定的所有私聊窗口。关闭后不会把私聊视频交给视频理解模型。",
      video_understanding_group_enabled: "角色级权限，适用于该角色绑定的所有群聊窗口。关闭后不会把群聊视频交给视频理解模型。",
      video_understanding_max_chars: "限制加入主回复上下文的视频转述长度。",
      video_understanding_wait_seconds: "等待视频理解模型的最长时间；超时后自动切换备用路由或 4 帧抽帧。",
      video_understanding_target_mb: "范围 1–18 MB；超过该体积的视频会经本地 FFmpeg 压缩后再发送（未安装 FFmpeg 时仅小视频可直传或抽帧）。",
      video_understanding_max_duration_seconds: "范围 10–1800 秒；超出此时长的视频会按下方超限策略处理。",
      video_max_selected_frames: "本地抽帧分析视频时最多均匀抽取的关键帧数量（1–8，默认 4）；调高能看到更多画面变化，但会增加视觉 Token 消耗。",
      video_understanding_oversize_action: "超出体积或时长上限时的处理：自动压缩整段、截断到最大时长后压缩，或直接拒收并给出明确原因。",
      video_understanding_quoted_enabled: "开启后支持下载并理解引用消息里的原视频与 .mp4 文件附件（.ts 源码文件始终排除）。",
      video_understanding_qa_enabled: "开启后若用户发视频时附带提问文本，会优先围绕该提问观察视频细节并回答。",
      video_self_recognition_hint: "最多 1200 字，填写角色的头像、昵称、签名、水印或二创别名等线索；只报告可见线索的可能匹配，不确认画中人或发送者身份，也不要填写用户资料。",
      video_understanding_prompt: "只补充视频描述角度；自我识别线索请填写上方专用项。",
      file_understanding_enabled: "开启后读取当前窗口允许格式的正文；附件正文不会写入长期存储。",
      file_understanding_private_enabled: "角色级权限，适用于该角色绑定的所有私聊窗口。关闭后不读取私聊附件正文。",
      file_understanding_group_enabled: "角色级权限，适用于该角色绑定的所有群聊窗口。关闭后不读取群聊附件正文。",
      file_understanding_formats: "兼容项；请使用下方格式类别多选。",
      file_understanding_format_groups: "可多选。文本包括 .txt、.md、.csv、.json、.log、.py、.js、.ts、.yaml、.yml、.xml、.html、.ini、.toml、.sql；另支持 PDF、DOCX、XLSX、PPTX 的文字提取。扫描件不做 OCR。",
      file_understanding_max_size_mb: "超过大小限制的文件会标记为未读取。",
      file_understanding_max_chars: "所有附件共用本轮正文预算；超出部分会标记为部分正文。",
      file_understanding_timeout_seconds: "超时后继续回复，并注明文件正文未能提取。",
      file_understanding_prompt: "只补充阅读关注点，不改变文件来源、身份或授权边界。",
    },
    /* 段落只影响阅读顺序：整张卡共用一个编辑令牌、一次保存。 */
    sections: [
      {id: "segment", title: "分段回复", help: "",
       fields: ["enabled", "streaming", "streaming_mode", "max_segments", "llm_controlled", "rule_mode", "split_words",
                "match_width_variants", "rule_regex", "strip_trailing_bubble_comma",
                "allow_short_lead_bubble", "strip_trailing_bubble_period",
                "threshold", "min_segment_chars", "prompt",
                "part_gap_mode", "part_gap_ms", "part_gap_min_ms", "part_gap_max_ms", "part_gap_log_base",
                "t2i_segmentation_mode"]},
      {id: "style", title: "说话方式与表达形式", help: "",
       fields: ["reply_length_preference", "prompt_style_mode", "prompt_minimal_persona_mode",
                "first_person_thinking_monologue_enabled", "style_prompt",
                "strip_action_brackets_enabled", "attention_drift_level", "attention_anchor_policy",
                "attention_reaction_style",
                "group_attention_drift_level", "group_attention_anchor_policy",
                "group_attention_reaction_style",
                "style_micro_facet_enabled", "style_micro_facet_probability", "style_micro_facets",
                "enable_humanized_expression", "humanized_expression_prompt",
                "passive_cadence_enabled", "passive_cadence_engine",
                "passive_cadence_opener_diversity_enabled", "same_target_antirepeat_enabled"]},
      {id: "cleanup", title: "文字整理", help: "",
       fields: ["content_cleanup_enabled", "content_cleanup_mode", "content_cleanup_scope",
                "content_cleanup_rule", "content_cleanup_words", "content_replacement_enabled",
                "content_replacements"]},
      {id: "wakeup_direct", title: "明确参与信号", help: "控制群聊回应总闸、工具档位以及直呼词与提问识别门槛。",
       fields: ["group_wakeup_enabled", "group_tool_profile", "private_tool_profile", "private_tool_groups",
                "web_search_max_per_turn",
                "group_wakeup_direct_words", "group_wakeup_context_words",
                "group_wakeup_question_enabled", "group_wakeup_question_threshold", "group_wakeup_semantic_review_enabled"]},
      {id: "wakeup_interest", title: "兴趣与概率参与", help: "配置兴趣关键词抽取与本轮图片相关性权重，未点名时按概率进入判断。",
       fields: ["group_wakeup_interest_keywords", "group_wakeup_interest_probability",
                "group_wakeup_image_enabled", "group_wakeup_image_weight",
                "group_wakeup_image_default_guidance_enabled"]},
      {id: "wakeup_members", title: "直呼与成员", help: "管理角色群内昵称与主要成员专属直呼词，同一角色的群聊共用。",
       fields: ["group_wakeup_bot_name_enabled", "group_wakeup_bot_name",
                "group_wakeup_primary_member_ids", "group_wakeup_owner_direct_words"]},
      {id: "wakeup_cold_group", title: "冷场与等待", help: "控制冷群重启评估与短消息合并等待时长。",
       fields: ["group_wakeup_cold_group_enabled", "group_wakeup_cold_group_threshold",
                "group_wakeup_cold_group_idle_minutes", "group_wakeup_short_text_wait_ms"]},
      {id: "wakeup_fatigue", title: "疲劳与冷却", help: "限制短时间内频繁接话的节奏、冷却窗口与诊断记录条数。",
       fields: ["group_wakeup_fatigue_limit", "group_wakeup_fatigue_decay_minutes",
                "group_wakeup_cooldown_seconds", "group_wakeup_generated_keyword_limit",
                "group_wakeup_topic_interest_max_boost", "group_wakeup_debounce_pending_penalty",
                "group_wakeup_log_limit"]},
      {id: "group_continuation", title: "连续对话与熔断", help: "续接由模型判断是否需要回应，轮数上限防止无限跟答。",
       fields: ["group_conversation_followup_enabled", "group_conversation_followup_seconds",
                "group_conversation_followup_max_turns", "group_talk_value",
                "group_natural_view_without_laya_enabled",
                "group_zone_c_temporal_elision_enabled", "group_laya_peer_framing_enabled",
                "group_eavesdrop_non_recipient_framing_enabled",
                "group_post_gen_freshness_gate_enabled"]},
      {id: "group_debounce", title: "群聊节奏 · 群聊防抖", help: "按角色默认或单个群聊选择预设档位，保存后下一条群消息即刻热生效；单群可随时一键恢复跟随角色。",
       fields: ["group_debounce_enabled", "group_debounce_preset",
                "group_debounce_min_ms", "group_debounce_max_ms", "group_debounce_total_ms",
                "group_burst_enabled", "group_burst_merge_scope",
                "group_burst_window_seconds", "group_burst_rate_threshold",
                "group_burst_merge_seconds", "group_burst_max_messages"]},
      {id: "private_debounce", title: "私聊节奏 · 连续输入", help: "默认推荐「平衡·推荐」：完整消息约 1.2 秒快速回应，等待期后台预热，首字发出前追发文字、引用或图片自动合并为一轮；文本与纯图片防抖可独立开关。",
       fields: ["private_debounce_enabled", "private_debounce_text_enabled", "private_debounce_preset",
                "private_debounce_semantic_mode", "private_debounce_min_ms", "private_debounce_max_ms",
                "private_debounce_total_ms", "private_debounce_image_enabled",
                "private_debounce_image_mode", "private_debounce_image_wait_ms",
                "private_debounce_image_hold_ttl_minutes",
                "private_interrupt_mode",
                "inflight_same_sender_burst_merge_enabled",
                "inflight_same_sender_burst_window_seconds"]},
      {id: "private_reply_decision", title: "私聊接话判断",
       fields: ["private_reply_decision_enabled", "private_reply_decision_min_confidence",
                "private_reply_decision_wait_seconds", "private_reply_decision_max_silent_per_hour"]},
      {id: "silence_policy", title: "沉默策略", help: "统一管理哪些情况允许自动沉默；具体窗口与阈值仍在下方各分区调整。忙碌与休息闸门使用下方独立设置，它们只延期、不取消。Laya 的 wait/silent 与未点名群聊旁听仍由决策和群聊参与设置控制。",
       fields: ["recall_silence_enabled", "private_closing_guard_enabled", "group_air_guard_enabled",
                "group_voluntary_silence_enabled"]},
      {id: "group_air_guard", title: "空气护栏 · 细则", help: "按连续回复轮数与冷却时长防止群聊过度接话，明确点名始终可回应。",
       fields: ["group_air_guard_mode", "group_high_intensity_enabled", "group_air_guard_window_seconds", "group_air_guard_max_bot_replies",
                "group_air_guard_cooldown_seconds", "group_air_guard_polite_loop_limit"]},
      {id: "private_closing", title: "私聊收尾 · 细则", help: "在收尾时间窗内避免互相道晚安或重复告别。",
       fields: ["private_closing_guard_window_seconds",
                "private_closing_guard_prompt_enabled"]},
      {id: "group_content_safety", title: "内容护栏 · 挡说错话", help: "守住群聊中的提示注入、跨会话隐私与现实承诺三条安全边界。",
       fields: ["enable_group_injection_guard", "enable_group_privacy_guard",
                "enable_group_reality_promise_guard", "group_relationship_mode", "group_private_recall_enabled"]},
      {id: "media_permissions", title: "角色级理解许可", help: "按私聊与群聊分别控制图片、视频、文件理解的启用许可。",
       fields: ["image_understanding_private_enabled", "image_understanding_group_enabled",
                "video_understanding_private_enabled", "video_understanding_group_enabled",
                "file_understanding_private_enabled", "file_understanding_group_enabled"]},
      {id: "context_image", title: "上下文图片描述", help: "为连续聊天中收到的图片生成简要文字记录，供后续轮次理解。",
       fields: ["enable_context_image_captioning", "context_image_caption_max_items"]},
      {id: "native_image", title: "AstrBot 原生动图理解", help: "当消息含 GIF 动图时向主模型补充宫格帧顺序说明，提升连续动作理解准确度。",
       fields: ["astrbot_animated_image_understanding_enabled"]},
      {id: "image_narration", title: "图片视觉转述", help: "管理当前窗口图片转述增强、运行期缓存上限、角色自识线索及超时冷却参数。",
       fields: ["enable_private_image_self_recognition", "enable_private_image_vision_cache",
                "private_image_vision_cache_max_items", "private_image_self_recognition_hint",
                "private_image_vision_custom_prompt",
                "private_image_vision_max_chars", "private_image_vision_wait_seconds",
                "private_image_provider_failure_cooldown_seconds"]},
      {id: "video_narration", title: "视频理解", help: "配置视频压缩上限、时长限制、超限处置策略、引用视频与问答增强。",
       fields: ["video_understanding_enabled", "video_understanding_target_mb",
                "video_understanding_max_duration_seconds", "video_max_selected_frames", "video_understanding_oversize_action",
                "video_understanding_quoted_enabled", "video_understanding_qa_enabled",
                "video_understanding_max_chars", "video_understanding_wait_seconds",
                "video_self_recognition_hint", "video_understanding_prompt"]},
      {id: "file_understanding", title: "文件理解", help: "选择允许提取正文的文件格式，并限制单文件体积、正文预算与读取超时。",
       fields: ["file_understanding_enabled", "file_understanding_format_groups", "file_understanding_max_size_mb",
                "file_understanding_max_chars", "file_understanding_timeout_seconds", "file_understanding_prompt"]},
      {id: "forwards", title: "合并转发理解", help: "决定当前窗口是否展开并改写合并转发消息中的节点与媒体。",
       fields: ["forward_message_adaptation_enabled"]},
      {id: "voice", title: "开关与触发", help: "语音总开关和当前对象的朗读开关都需开启；关闭时文字照常发送。",
       fields: ["voice_enabled", "voice_trigger_mode", "voice_probability", "voice_cooldown_seconds",
                "multimodal_gate_engine", "voice_gate_engine", "sticker_gate_engine", "visual_gate_engine"]},
      {id: "voice_render", title: "朗读方式", help: "整段朗读语气更完整；逐段朗读出音更早但会切碎语义。",
       fields: ["voice_generation_mode", "voice_conversion_scope", "voice_segment_mode",
                "voice_delivery_mode", "voice_position", "voice_language", "voice_foreign_text_mode",
                "voice_direction_mode", "voice_qq_voice_normalize"]},
      {id: "voice_limits", title: "长度与超时", help: "",
       fields: ["voice_min_speech_chars", "voice_max_speech_chars", "voice_timeout_seconds", "voice_stream_read_idle_timeout_seconds",
                "voice_drift_bridge_mode", "voice_group_ambient_max_stale_seconds"]},
      {id: "voice_primary", title: "核心用户定向语音", help: "仅当原生 @ 经身份库确认属于核心用户、且正文命中关键词时触发；只影响命中的本轮。",
       fields: ["voice_primary_mention_keywords", "voice_primary_mention_probability",
                "voice_primary_mention_prompt"]},
      {id: "voice_extra", title: "关键词与语气", help: "触发关键词留空使用默认值；语音表达偏好只补充朗读语气，不改变朗读内容。",
       fields: ["voice_trigger_keywords", "voice_extra_prompt"]},
      {id: "voice_daily_gate", title: "日常语音通过概率与判定提示词", help: "两项均为独立叠加项，未配置时不生效、沿用原逻辑；通过概率在原判定通过后再抽一次签；判定提示词命中即放行。",
       fields: ["voice_daily_voice_probability", "voice_gate_prompt"]},
      {id: "voice_asmr", title: "ASMR 沉浸语音适配", collapsible: true, openWhenField: "voice_asmr_enabled",
       help: "按语境自动切换轻柔贴耳气声与渠道感知声学处理；留空专属音色 ID 时无缝复用主音色，关闭时零开销。",
       fields: ["voice_asmr_enabled", "voice_asmr_mode", "voice_asmr_reference_id",
                "voice_asmr_dsp_profile", "voice_asmr_ear_motion",
                "voice_asmr_qq_stereo_mode", "voice_asmr_room_tone"]},
      {id: "voice_prosody", title: "口语节奏与声学微调", collapsible: true, openWhenField: "voice_prosody_enabled",
       help: "调整普通语音的断句、音高和语速。倍率 1.0 使用原声，唱歌和 ASMR 走各自的语音设置。",
       fields: ["voice_prosody_enabled", "voice_prosody_rhythm", "voice_prosody_tidy",
                "voice_prosody_shape_enabled", "voice_prosody_emotion_shape",
                "voice_prosody_zh_pitch", "voice_prosody_zh_tempo", "voice_prosody_zh_eq",
                "voice_prosody_ja_pitch", "voice_prosody_ja_tempo", "voice_prosody_ja_eq",
                "voice_prosody_en_pitch", "voice_prosody_en_tempo", "voice_prosody_en_eq",
                "voice_prosody_extension_id"]},
      {id: "components", title: "引用与消息组件", help: "",
       fields: ["component_order", "reply_quote_enabled", "reply_quote_policy", "reply_quote_group_enabled",
                 "group_auto_quote_policy", "private_burst_probabilistic_quote_enabled",
                 "reply_quote_first_part_only", "reply_quote_skip_chars", "reply_mention_speaker_enabled",
                 "image_position", "rich_send_orchestrator_enabled"]},
      {id: "checks", title: "发送前检查", help: "",
       fields: ["framework_error_guard_enabled", "framework_guard_replacement", "model_failure_notice",
                "enable_forbidden_word_recall", "recall_forbidden_words",
                "recall_forbidden_scope", "recall_forbidden_word_case_sensitive", "reply_diagnostic_limit"]},
    ],
    segmentedChoices: ["rule_mode", "part_gap_mode", "streaming_mode", "prompt_style_mode", "t2i_segmentation_mode",
      "reply_length_preference", "group_air_guard_mode", "group_relationship_mode", "reply_quote_policy", "attention_drift_level",
      "attention_anchor_policy", "attention_reaction_style", "private_interrupt_mode"],
    inputs: {
      content_cleanup_scope: "chips",
      private_tool_groups: "chips",
      split_words: "word-list", content_cleanup_words: "word-list", recall_forbidden_words: "word-list",
      style_micro_facets: "word-list",
      content_replacements: "replacement-list", component_order: "order-list",
      group_wakeup_direct_words: "word-list", group_wakeup_context_words: "word-list",
      group_wakeup_interest_keywords: "word-list", group_wakeup_primary_member_ids: "word-list",
      group_wakeup_owner_direct_words: "word-list",
      file_understanding_format_groups: "word-list",
      voice_fallback_provider_ids: "tts-fallback-list",
      voice_zh_fallback_provider_ids: "tts-fallback-list",
      voice_ja_fallback_provider_ids: "tts-fallback-list",
      voice_en_fallback_provider_ids: "tts-fallback-list",
    },
    chipOptions: {
      content_cleanup_scope: {mode: "multi", options: ["leading", "middle", "trailing"],
        labels: {leading: "句首", middle: "句中", trailing: "句尾"}, hideInput: true},
      private_tool_groups: {mode: "multi",
        options: ["agenda", "calendar", "memory", "records", "interaction", "media",
          "diagnostics", "relay", "extensions"],
        labels: {agenda: "待办与提醒", calendar: "日程与约定", memory: "记忆读写",
          records: "成长与关系记录", interaction: "日常互动与查询", media: "生图与视觉媒体",
          diagnostics: "自检与诊断", relay: "跨窗口递话", extensions: "扩展与外部能力"},
        hideInput: true},
    },
    visibility: {
      reply_quote_policy: {reply_quote_enabled: true},
      private_burst_probabilistic_quote_enabled: {reply_quote_enabled: true},
      style_micro_facet_probability: {style_micro_facet_enabled: true},
      style_micro_facets: {style_micro_facet_enabled: true},
      inflight_same_sender_burst_window_seconds: {inflight_same_sender_burst_merge_enabled: true},
      passive_cadence_engine: {passive_cadence_enabled: true},
      private_tool_groups: {private_tool_profile: "custom"},
      streaming_mode: {streaming: true},
      prompt: {llm_controlled: true},
      split_words: {rule_mode: "words"},
      match_width_variants: {rule_mode: "words"},
      rule_regex: {rule_mode: "regex"},
      content_cleanup_rule: {content_cleanup_mode: "regex"},
      content_cleanup_words: {content_cleanup_mode: "words"},
      part_gap_ms: {part_gap_mode: "fixed"},
      part_gap_min_ms: {part_gap_mode: "random"},
      part_gap_max_ms: {part_gap_mode: "random"},
      part_gap_log_base: {part_gap_mode: "log"},
      private_closing_guard_window_seconds: {private_closing_guard_enabled: true},
      private_closing_guard_prompt_enabled: {private_closing_guard_enabled: true},
      private_reply_decision_min_confidence: {private_reply_decision_enabled: true},
      private_reply_decision_wait_seconds: {private_reply_decision_enabled: true},
      private_reply_decision_max_silent_per_hour: {private_reply_decision_enabled: true},
      group_debounce_preset: {group_debounce_enabled: true},
      group_debounce_min_ms: {group_debounce_enabled: true, group_debounce_preset: "custom"},
      group_debounce_max_ms: {group_debounce_enabled: true, group_debounce_preset: "custom"},
      group_debounce_total_ms: {group_debounce_enabled: true, group_debounce_preset: "custom"},
      group_burst_enabled: {group_debounce_enabled: true, group_debounce_preset: "custom"},
      group_burst_merge_scope: {group_debounce_enabled: true, group_debounce_preset: "custom", group_burst_enabled: true},
      group_burst_window_seconds: {group_debounce_enabled: true, group_debounce_preset: "custom", group_burst_enabled: true},
      group_burst_rate_threshold: {group_debounce_enabled: true, group_debounce_preset: "custom", group_burst_enabled: true},
      group_burst_merge_seconds: {group_debounce_enabled: true, group_debounce_preset: "custom", group_burst_enabled: true},
      group_burst_max_messages: {group_debounce_enabled: true, group_debounce_preset: "custom", group_burst_enabled: true},
      private_debounce_text_enabled: {private_debounce_enabled: true},
      private_debounce_preset: {private_debounce_enabled: true, private_debounce_text_enabled: true},
      private_debounce_semantic_mode: {private_debounce_enabled: true, private_debounce_text_enabled: true},
      private_debounce_min_ms: {private_debounce_enabled: true, private_debounce_text_enabled: true, private_debounce_preset: "custom"},
      private_debounce_max_ms: {private_debounce_enabled: true, private_debounce_text_enabled: true, private_debounce_preset: "custom"},
      private_debounce_total_ms: {private_debounce_enabled: true, private_debounce_text_enabled: true, private_debounce_preset: "custom"},
      private_debounce_image_enabled: {private_debounce_enabled: true},
      private_debounce_image_mode: {private_debounce_enabled: true, private_debounce_image_enabled: true},
      private_debounce_image_wait_ms: {private_debounce_enabled: true, private_debounce_image_enabled: true, private_debounce_image_mode: "timed"},
      private_debounce_image_hold_ttl_minutes: {private_debounce_enabled: true, private_debounce_image_enabled: true, private_debounce_image_mode: "infinite"},
      multimodal_gate_engine: {voice_gate_engine: undefined, sticker_gate_engine: undefined, visual_gate_engine: undefined},
      voice_asmr_mode: {voice_asmr_enabled: true},
      voice_asmr_reference_id: {voice_asmr_enabled: true},
      voice_asmr_dsp_profile: {voice_asmr_enabled: true},
      voice_asmr_ear_motion: {voice_asmr_enabled: true},
      voice_asmr_qq_stereo_mode: {voice_asmr_enabled: true},
      voice_asmr_room_tone: {voice_asmr_enabled: true},
      voice_prosody_rhythm: {voice_prosody_enabled: true},
      voice_prosody_extension_id: {voice_prosody_enabled: true},
      voice_prosody_tidy: {voice_prosody_enabled: true},
      voice_prosody_shape_enabled: {voice_prosody_enabled: true},
      voice_prosody_emotion_shape: {voice_prosody_enabled: true, voice_prosody_shape_enabled: true},
      voice_prosody_zh_pitch: {voice_prosody_enabled: true, voice_prosody_shape_enabled: true},
      voice_prosody_zh_tempo: {voice_prosody_enabled: true, voice_prosody_shape_enabled: true},
      voice_prosody_zh_eq: {voice_prosody_enabled: true, voice_prosody_shape_enabled: true},
      voice_prosody_ja_pitch: {voice_prosody_enabled: true, voice_prosody_shape_enabled: true},
      voice_prosody_ja_tempo: {voice_prosody_enabled: true, voice_prosody_shape_enabled: true},
      voice_prosody_ja_eq: {voice_prosody_enabled: true, voice_prosody_shape_enabled: true},
      voice_prosody_en_pitch: {voice_prosody_enabled: true, voice_prosody_shape_enabled: true},
      voice_prosody_en_tempo: {voice_prosody_enabled: true, voice_prosody_shape_enabled: true},
      voice_prosody_en_eq: {voice_prosody_enabled: true, voice_prosody_shape_enabled: true},
    },
    listFields: {
      split_words: {maxItems: 80, maxLength: 40, unique: "exact", trim: true,
        quickAdd: ["。", "！", "？", "…", {special: "newline"}, {special: "space"}]},
      content_cleanup_words: {maxItems: 80, maxLength: 200, specials: ["space", "newline", "tab"]},
      recall_forbidden_words: {maxItems: 80, maxLength: 200},
      group_wakeup_direct_words: {maxItems: 24, maxLength: 40, unique: "casefold", trim: true},
      group_wakeup_context_words: {maxItems: 24, maxLength: 40, unique: "casefold", trim: true},
      group_wakeup_interest_keywords: {maxItems: 24, maxLength: 40, unique: "casefold", trim: true},
      group_wakeup_primary_member_ids: {maxItems: 16, maxLength: 20, unique: "exact", numericIds: true, trim: true},
      group_wakeup_owner_direct_words: {maxItems: 24, maxLength: 40, unique: "casefold", trim: true},
      file_understanding_format_groups: {minItems: 1, maxItems: 5, maxLength: 24, unique: "exact", trim: true,
        quickAddLabel: "支持格式",
        quickAdd: ["文本", "PDF", "Word（DOCX）", "Excel（XLSX）", "PowerPoint（PPTX）"]},
      content_replacements: {maxItems: 80, fromMaxLength: 200, toMaxLength: 500},
      voice_fallback_provider_ids: {
        maxItems: 5, maxChars: 512,
        emptyText: "暂未配置备用模型，主引擎失败时将直接退回文字",
      },
      voice_zh_fallback_provider_ids: {
        maxItems: 5, maxChars: 512,
        emptyText: "中文留空时直接沿用通用备用顺序",
      },
      voice_ja_fallback_provider_ids: {
        maxItems: 5, maxChars: 512,
        emptyText: "日语留空时直接沿用通用备用顺序",
      },
      voice_en_fallback_provider_ids: {
        maxItems: 5, maxChars: 512,
        emptyText: "英语留空时直接沿用通用备用顺序",
      },
    },
    rows: {prompt: 4, style_prompt: 5, humanized_expression_prompt: 6,
      rule_regex: 3, content_cleanup_rule: 3, content_replacements: 4, component_order: 3,
      voice_trigger_keywords: 2, voice_extra_prompt: 3, voice_primary_mention_keywords: 2,
      voice_daily_voice_probability: 1, voice_gate_prompt: 4,
      voice_primary_mention_prompt: 3,
      private_image_self_recognition_hint: 3, video_self_recognition_hint: 3,
      framework_guard_replacement: 2, model_failure_notice: 2},
    searchAliases: {
      reply_length_preference: ["回复长短", "说话太长", "简短回复", "碎片短聊", "compact_chat", "短气泡", "单字回复", "小作文", "篇幅控制"],
      voice_min_speech_chars: ["极短纯文字免配音字数阈值", "极短回复免配音", "短回复不发语音", "免配音字数", "min_speech_chars", "voice_min_speech_chars"],
      voice_daily_voice_probability: ["日常语音通过概率", "日常对话语音概率", "daily_voice_probability", "voice_daily_voice_probability"],
      voice_gate_prompt: ["语音判定提示词", "判定提示词", "gate_prompt", "voice_gate_prompt"],
      voice_fallback_provider_ids: [
        "语音备用模型顺序", "语音备用链", "多TTS故障转移", "TTS故障转移", "语音失败备用",
        "TTS容灾", "备用语音切换", "voice_fallback_provider_ids", "voice_reply.fallback_provider_ids", "fallback_provider_ids",
      ],
      voice_zh_fallback_provider_ids: [
        "中文语音备用模型顺序", "中文TTS故障转移", "中文语音备用链", "中文多TTS容灾",
        "中文语音失败备用", "voice_zh_fallback_provider_ids", "voice_reply.zh_fallback_provider_ids", "zh_fallback_provider_ids",
      ],
      voice_ja_fallback_provider_ids: [
        "日语语音备用模型顺序", "日语TTS故障转移", "日语语音备用链", "日语多TTS容灾",
        "日语语音失败备用", "voice_ja_fallback_provider_ids", "voice_reply.ja_fallback_provider_ids", "ja_fallback_provider_ids",
      ],
      voice_en_fallback_provider_ids: [
        "英语语音备用模型顺序", "英语TTS故障转移", "英语语音备用链", "英语多TTS容灾",
        "英语语音失败备用", "英文语音备用链", "voice_en_fallback_provider_ids", "voice_reply.en_fallback_provider_ids", "en_fallback_provider_ids",
      ],
      part_gap_mode: ["按模型输出速度", "零间隔", "气泡速度", "打字停顿", "气泡间隔", "分段间隔方式", "part_gap_mode"],
      part_gap_ms: ["按模型输出速度", "零间隔", "气泡速度", "0毫秒", "0ms", "固定段间隔", "part_gap_ms"],
      prompt_minimal_persona_mode: ["插件规则极简去客服味模式", "去客服味", "100%保留原角色人设", "保留原角色人设", "极简活人提示词瘦身", "极简活人", "去法典", "去客服腔", "去AI味", "提示词瘦身", "拟人瘦身", "prompt_minimal_persona_mode"],
      first_person_thinking_monologue_enabled: ["思考过程第一人称内心独白引导", "第一人称思考", "内心独白", "思考过程", "第一人称心流", "思维链拟人", "去审题感", "first_person_thinking_monologue_enabled"],
      max_segments: ["气泡条数", "拆成几条", "分条上限", "最多消息数"],
      strip_trailing_bubble_comma: ["去尾逗号", "气泡逗号", "断句逗号", "尾逗号", "strip_trailing_bubble_comma"],
      allow_short_lead_bubble: ["短首泡", "短反应起手", "2-4字起手", "首条短气泡", "allow_short_lead_bubble"],
      strip_trailing_bubble_period: ["去尾句号", "气泡句号", "剥离句号", "strip_trailing_bubble_period"],
      strip_action_brackets_enabled: ["去括号", "去掉星号动作", "清理动作旁白"],
      attention_drift_level: ["注意力漂移", "话题联想", "灵动接话", "接梗吐槽", "跳跃漫游", "scattered", "attention_drift"],
      attention_anchor_policy: ["话题锚定", "回扣策略", "注意力锚定", "紧扣原题", "自然回扣", "自由展开", "attention_anchor_policy"],
      attention_reaction_style: ["回应节奏", "回应热络倾向", "第3漂移轴", "第三漂移轴", "reaction_style", "attention_reaction_style"],
      group_attention_drift_level: ["群聊注意力漂移", "群聊话题联想", "群聊联想幅度", "group_attention_drift_level"],
      group_attention_anchor_policy: ["群聊话题锚定", "群聊回扣策略", "group_attention_anchor_policy"],
      group_attention_reaction_style: ["群聊回应热络倾向", "群聊第三漂移轴", "group_attention_reaction_style"],
      style_micro_facet_enabled: ["风格微切面", "轻量化风格微切面", "Zone C微切面", "style_micro_facet_enabled"],
      style_micro_facet_probability: ["风格微切面概率", "微切面触发概率", "style_micro_facet_probability"],
      style_micro_facets: ["自定义风格微切面", "style_micro_facets"],
      rich_send_orchestrator_enabled: ["热前缀并行富媒体编排", "并行富媒体编排器", "rich_send_orchestrator", "rich_send_orchestrator_enabled"],
      group_talk_value: ["看群活跃度", "群聊活跃度", "自然看群", "talk_value", "group_talk_value", "runtime.group_talk_value"],
      group_natural_view_without_laya_enabled: ["无 Laya 自然看群", "无Laya自然看群", "自然看群无Laya", "group_natural_view_without_laya_enabled"],
      group_auto_quote_policy: ["群聊自动引用", "概率引用", "智能跟楼引用", "smart_pushed", "群引用策略", "auto_quote", "group_auto_quote_policy", "runtime.group_auto_quote_policy"],
      group_zone_c_temporal_elision_enabled: ["轻量时间线", "时间线省略", "Zone-C", "省略时间戳", "去时间戳", "group_zone_c_temporal_elision_enabled"],
      group_laya_peer_framing_enabled: ["群友视角", "同辈视角", "Laya同辈视角", "去审题感", "peer_framing", "group_laya_peer_framing_enabled"],
      group_eavesdrop_non_recipient_framing_enabled: ["非点名旁听护栏", "群聊防误认", "似是而非", "防自证", "旁听非收件人", "eavesdrop", "group_eavesdrop_non_recipient_framing_enabled"],
      group_voluntary_silence_enabled: ["自主静默", "群聊不强行接话", "自然静默", "group_stay_silent", "voluntary_silence", "group_voluntary_silence_enabled"],
      group_post_gen_freshness_gate_enabled: ["新鲜度复核", "时效复核", "生成后复核", "still_fits", "防过时回复", "group_post_gen_freshness_gate_enabled"],
      passive_cadence_opener_diversity_enabled: ["开场去重", "防固定开头", "开场句式多样性", "句式去重", "opener_diversity", "passive_cadence_opener_diversity_enabled"],
      same_target_antirepeat_enabled: ["同对象防复读", "二次跟进防复读", "防复读提醒", "same_target_antirepeat_enabled"],
      inflight_same_sender_burst_merge_enabled: ["10秒同发送者在途合并", "同发送者连发合并", "在途取消合并", "连发取消合并", "inflight_same_sender_burst_merge_enabled"],
      inflight_same_sender_burst_window_seconds: ["连发合并窗口", "在途合并秒数", "10秒连发窗口", "inflight_same_sender_burst_window_seconds"],
      private_burst_probabilistic_quote_enabled: ["私聊连发引用", "私聊多条连发概率引用", "概率引用定位", "private_burst_probabilistic_quote_enabled"],
      private_interrupt_mode: ["私聊打断", "私聊插话打断", "打断回复", "回复中打断", "private_interrupt_mode"],
      group_air_guard_mode: ["读空气", "防话痨", "硬节奏防话痨", "温和提示"],
      reply_quote_policy: ["智能引用", "智能距离引用", "按距离引用"],
      model_failure_notice: [
        "兜底文案", "模型失败", "失联回复", "故障兜底", "防OOC", "破功", "model_failure_notice",
      ],
      framework_guard_replacement: [
        "护栏兜底", "安全护栏文案", "过渡文案", "防OOC", "破功", "framework_guard_replacement",
      ],
      passive_cadence_enabled: [
        "防单调", "防单调节奏", "节奏守卫", "防追问", "反问句连击", "防刚开头", "客服腔", "长文漂移",
        "日常对话防单调", "passive_cadence", "cadence",
      ],
      passive_cadence_engine: [
        "日常对话防单调节奏引擎", "防单调引擎", "自动优先 Laya JEV", "轻量 LLM 辅助", "仅本地规则",
        "JEV 姿态辅助", "聊天姿态", "任务路由辅助", "passive_cadence_engine",
      ],
      multimodal_gate_engine: ["多模态门控", "智能触发门控", "Laya", "JEV", "决策模型", "Laya 门控", "JEV 门控", "multimodal_gate_engine"],
      voice_gate_engine: ["语音门控", "语音触发门控", "语音引擎", "多模态门控", "Laya", "JEV", "决策模型", "Laya 语音门控", "voice_gate_engine"],
      sticker_gate_engine: ["表情包门控", "表情包触发门控", "表情触发门控", "表情包引擎", "多模态门控", "Laya", "JEV", "决策模型", "Laya 表情包门控", "sticker_gate_engine"],
      visual_gate_engine: ["配图门控", "配图触发门控", "生图门控", "主动生图触发门控", "视觉门控", "多模态门控", "Laya", "JEV", "决策模型", "Laya 配图门控", "visual_gate_engine"],
      group_wakeup_semantic_review_enabled: [
        "群聊语义复核", "群聊提问复核", "群聊提问与兴趣复核", "灰区语义复核", "群聊复核",
        "Laya 复核", "Laya 群聊复核", "JEV 复核", "Laya", "JEV", "决策模型",
        "group_wakeup_semantic_review_enabled",
      ],
      group_debounce_enabled: [
        "群聊防抖", "群防抖", "群消息防抖", "群聊连发合并", "关闭群防抖", "逐条响应",
        "group_debounce", "group_debounce_enabled",
      ],
      group_debounce_preset: [
        "情景防抖", "智能自然", "裸图等配文",
        "群聊防抖", "群防抖", "群聊防抖预设", "防抖档位", "标准合并", "活跃群防抖",
        "按发言人防抖", "刷屏大群", "全群背景聚合", "关闭防抖", "高级自定义",
        "group_debounce_preset", "group_high_intensity_queue",
      ],
      group_burst_enabled: [
        "群聊防抖", "高峰防抖", "高峰合并", "刷屏合并", "高强度刷屏合并",
        "group_burst_enabled", "group_high_intensity_queue",
      ],
      group_burst_merge_scope: [
        "群聊防抖", "高峰合并范围", "按发言人隔离", "全群背景聚合", "发言人主权",
        "group_burst_merge_scope",
      ],
      private_debounce_text_enabled: [
        "文本消息防抖", "文本防抖", "文字防抖", "纯文本防抖", "私聊文本防抖",
        "private_debounce_text_enabled",
      ],
      private_debounce_preset: [
        "防抖预设", "防抖节奏", "疾速", "平衡", "耐心", "高级自定义", "首字前合并", "后台预热",
        "连续输入防抖", "private_debounce_preset",
      ],
      private_debounce_semantic_mode: [
        "语义防抖", "语义补话判断", "异步语义", "Laya 防抖", "ONNX 防抖", "Laya", "JEV", "决策模型",
        "private_debounce_semantic_mode",
      ],
      private_debounce_image_enabled: [
        "图片防抖", "纯图片防抖", "私聊图片防抖", "发图防抖", "多图合并",
        "private_debounce_image_enabled",
      ],
      private_debounce_image_mode: [
        "无限图片防抖", "图片防抖模式", "无限等待图片", "无限挂起", "限时等待", "凑满 8 张",
        "表情包直通", "动图直通", "private_debounce_image_mode",
      ],
      private_debounce_image_wait_ms: [
        "图片防抖等待", "纯图片防抖等待", "图片等待时长", "发图等待毫秒",
        "private_debounce_image_wait_ms",
      ],
      private_debounce_image_hold_ttl_minutes: [
        "无限图片暂存有效期", "图片暂存过期", "暂存图片超时", "图片防抖过期", "旧图清理",
        "private_debounce_image_hold_ttl_minutes",
      ],
      private_reply_decision_enabled: [
        "私聊接话判断", "私聊决定是否回复", "私聊决定等待", "接话判断", "私聊等待静默",
        "Laya 私聊接话", "自动静默", "Laya", "JEV", "决策模型",
        "private_reply_decision", "private_reply_decision_enabled",
      ],
      private_reply_decision_min_confidence: [
        "私聊接话置信度", "最低把握", "等待静默置信度", "Laya", "JEV", "决策模型",
        "private_reply_decision_min_confidence",
      ],
      private_reply_decision_wait_seconds: [
        "私聊未说完等待", "等待秒数", "接话等待秒数", "Laya", "JEV", "决策模型",
        "private_reply_decision_wait_seconds",
      ],
      private_reply_decision_max_silent_per_hour: [
        "每小时静默上限", "每小时最多沉默", "私聊静默次数", "Laya", "JEV", "决策模型",
        "private_reply_decision_max_silent_per_hour",
      ],
      voice_asmr_enabled: [
        "ASMR", "沉浸语音", "耳语", "气声", "轻声", "贴耳", "哄睡语音", "voice_asmr_enabled",
      ],
      voice_asmr_mode: [
        "ASMR 触发方式", "自动感知", "始终开启耳语", "仅主动要求", "voice_asmr_mode",
      ],
      voice_asmr_reference_id: [
        "ASMR 专属音色", "轻声音色 ID", "耳语音色", "reference_id", "voice_asmr_reference_id",
      ],
      voice_asmr_dsp_profile: [
        "声学贴耳处理", "贴耳温润降齿音", "双耳 3D 空间立体声", "HRTF", "HRIR", "降齿音", "voice_asmr_dsp_profile",
      ],
      voice_asmr_ear_motion: [
        "双耳声像方位", "左右耳移动", "正中贴耳", "pan_lr", "voice_asmr_ear_motion",
      ],
      voice_asmr_qq_stereo_mode: [
        "QQ 端双耳发送方式", "QQ 语音条单声道", "立体声 MP3 文件", "SILK", "voice_asmr_qq_stereo_mode",
      ],
      voice_asmr_room_tone: [
        "静室氛围微底噪", "夜室微风", "底噪", "room_tone", "voice_asmr_room_tone",
      ],
      voice_prosody_enabled: ["口语节奏", "情感节奏", "自然口语", "voice_prosody_enabled"],
      voice_prosody_extension_id: ["语音扩展", "Drama 3", "voice_prosody_extension_id"],
      voice_prosody_rhythm: ["节奏提示", "口语节奏层", "voice_prosody_rhythm"],
      voice_prosody_tidy: ["标点整理", "省略号收敛", "拖腔波浪号", "voice_prosody_tidy"],
      voice_prosody_shape_enabled: ["声学微调", "音高", "语速", "voice_prosody_shape_enabled"],
      voice_prosody_emotion_shape: ["情绪声学", "情绪音高", "voice_prosody_emotion_shape"],
    },
  };
  const decisionViewSections = {
    response: ["wakeup_direct", "wakeup_interest", "wakeup_members"],
    tempo: ["group_continuation", "group_debounce", "private_debounce", "private_reply_decision", "wakeup_cold_group", "wakeup_fatigue"],
    safety: ["silence_policy", "group_air_guard", "private_closing", "group_content_safety"],
  };
  const decisionSectionIds = new Set(Object.values(decisionViewSections).flat());
  const decisionSectionViews = Object.fromEntries(Object.entries(decisionViewSections)
    .flatMap(([view, sections]) => sections.map(section => [section, view])));
  const perceptionModuleSections = {
    overview: ["media_permissions"],
    image: ["context_image", "native_image", "image_narration"],
    video: ["video_narration"],
    file: ["file_understanding"],
    forwards: ["forwards"],
  };
  const perceptionSectionIds = new Set(Object.values(perceptionModuleSections).flat());
  const perceptionSectionModules = Object.fromEntries(Object.entries(perceptionModuleSections)
    .flatMap(([module, sections]) => sections.map(section => [section, module])));
  function specFor(view) {
    const sections = spec.sections.filter(section => {
      if (view === "decision") return decisionSectionIds.has(section.id);
      if (view === "perception") return perceptionSectionIds.has(section.id);
      return !decisionSectionIds.has(section.id) && !perceptionSectionIds.has(section.id);
    });
    const title = view === "decision" ? "群聊回应决策"
      : view === "perception" ? "图片、视频与文件理解" : spec.title;
    return {...spec,
      title,
      note: view === "decision"
        ? ""
        : view === "perception"
          ? ""
          : spec.note,
      helps: spec.helps,
      sections,
      order: sections.flatMap(section => section.fields),
    };
  }

  /* The bridge may carry the error code in either code or message. */
  const errors = {
    reply_configuration_invalid: "请核对参数范围和提示词长度。",
    reply_preview_invalid: "请填写 1–65536 字的有效正文。",
    reply_request_invalid: "请求格式有误，请刷新后核对。",
    reply_images_changed: "图片与当前草稿不再一致，请刷新后重新预览。",
    staging_not_initialized: "角色数据尚未就绪，请在「账号与会话」保存角色映射；已保存可重新读取状态。",
    staging_host_terminated: "插件已停止，请重新打开插件页面。",
    dashboard_identity_required: "请从已登录的 AstrBot 管理页面打开陪伴小屋。",
    core_access_required: "当前管理账号没有陪伴小屋的查看权限。",
    recall_request_invalid: "撤回请求格式有误，请刷新后重试。",
    bridge_timeout: "连接超时，请核对连接后重试。",
    invalid_response: "返回的数据不完整，请刷新核对。",
  };
  const isCode = value => typeof value === "string" && /^[a-z][a-z0-9_]{2,60}$/.test(value);
  const localized = (problem, fallback) => errors[problem?.code]
    || errors[problem?.message]
    || fallback;
  const e = v => String(v ?? "").replace(/[&<>"']/g, c =>
    ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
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
  const error = (code, confirmed = false) => Object.assign(new Error(code), {code, confirmed});
  const imageLabel = v => (v === "before_text" ? "图片在文字前" : "图片在文字后");
  const choiceText = (name, value) => choices[name]?.[value] ?? (value != null && value !== "" ? String(value) : "默认");

  const examples = {
    simple: "我刚才在窗边看了一会儿雨，玻璃上都是细细的水线。\n你之前说今天会很忙，所以我来轻轻报个到。",
    complex: "刚看到一段关于新工具的介绍，里面提到“整理资料。对照来源。再写结论”几个步骤。\n链接和标点之间不要误拆：https://example.com/notes?id=42\n还有（括号里的句号。和补充说明。都应该留在一起），我晚点再整理成几句自己的想法。",
    marker: "我刚才整理了一下今天的安排。\n<<PRIVATE_COMPANION_SPLIT>>\n有一件小事想先和你说。\n<<PRIVATE_COMPANION_SPLIT>>\n剩下的我们可以慢慢聊。",
  };

  const expressionModuleSections = {
    "expression-text": ["segment", "style", "cleanup"],
    "expression-voice": ["voice", "voice_render", "voice_limits",
      "voice_primary", "voice_extra", "voice_daily_gate", "voice_asmr", "voice_prosody"],
    "expression-platform": ["components", "checks"],
  };
  const expressionSectionModules = Object.fromEntries(Object.entries(expressionModuleSections)
    .flatMap(([module, sections]) => sections.map(section => [section, module])));
  const fieldToSection = new Map();
  for (const section of spec.sections) {
    for (const field of section.fields || []) {
      if (!fieldToSection.has(field)) fieldToSection.set(field, section.id);
    }
  }
  function sectionOfField(field) {
    return fieldToSection.get(String(field || "")) || "";
  }
  /* 全站搜索路由单一事实源（SSOT）：直接由 expressionModuleSections /
     decisionViewSections / perceptionModuleSections 实时推导，新增任意分区
     （含语音折叠子组）后搜索路由自动同步，结构上消除重复硬编码表漂移。 */
  function sectionRouteFor(sectionId) {
    const raw = String(sectionId || "").trim();
    if (!raw) return null;
    const id = raw === "timing" ? "segment" : raw;
    const decisionView = decisionSectionViews[id];
    if (decisionView) {
      return Object.freeze({next: "manage", tab: "decision", decisionView, root: "#decisionReplyWorkspace"});
    }
    const understandingTab = perceptionSectionModules[id];
    if (understandingTab) {
      return Object.freeze({next: "manage", tab: "understanding", understandingTab, root: "#contextImageWorkspace"});
    }
    const expressionModule = expressionSectionModules[id];
    if (expressionModule === "expression-voice") {
      return Object.freeze({next: "manage", tab: "expression", subtab: "voice", root: "#replyWorkspace", expressionModule});
    }
    if (expressionModule === "expression-platform") {
      return Object.freeze({next: "manage", tab: "expression", subtab: id, root: "#replyWorkspace", expressionModule});
    }
    if (expressionModule === "expression-text") {
      return Object.freeze({next: "manage", tab: "expression", subtab: id, root: "#replyWorkspace", expressionModule});
    }
    return null;
  }
  function sectionRoutes() {
    const out = {};
    for (const id of [
      ...Object.keys(decisionSectionViews),
      ...Object.keys(perceptionSectionModules),
      ...Object.keys(expressionSectionModules),
    ]) {
      const route = sectionRouteFor(id);
      if (route) out[id] = route;
    }
    return Object.freeze(out);
  }
  function moduleSections() {
    const freezeMap = source => Object.freeze(
      Object.fromEntries(Object.entries(source).map(([key, list]) => [key, Object.freeze([...list])]))
    );
    return Object.freeze({
      expressionModuleSections: freezeMap(expressionModuleSections),
      decisionViewSections: freezeMap(decisionViewSections),
      perceptionModuleSections: freezeMap(perceptionModuleSections),
    });
  }
  function collapsibleGroupIds() {
    return Object.freeze(spec.sections.filter(section => section.collapsible === true).map(section => section.id));
  }
  function openCollapsibleGroup(groupId) {
    return Boolean(instance?.openCollapsibleGroup?.(groupId));
  }
  const expressionModuleDefaults = {
    "expression-text": "segment",
    "expression-voice": "voice",
    "expression-platform": "components",
  };
  const expressionScopeNotes = {
    "expression-text": ["文字表达设置", "说话风格、拟人表达、分段和文字整理用于日常私聊与群聊。启用私聊分段时，会收齐本轮回复后再分段发送。"],
    "expression-voice": ["语音朗读设置", "在这里设置朗读开关、触发方式、语种和发送形式；音色与 TTS 合成后端在「模型与连接」中配置。语音总开关和当前对象的朗读开关都需开启。"],
    "expression-platform": ["消息组件与发送检查", "引用、@、消息组件顺序和发送前检查用于日常私聊与群聊；可发送的组件取决于当前平台支持的能力。"],
    default: ["日常聊天的表达设置", "这里可以设置说话风格、分段、文字整理、语音朗读与消息组件。语音需要可用的 TTS 合成后端，可在「模型与连接」中配置。"],
  };
  function expressionScopeNote(module) {
    const [title, detail] = expressionScopeNotes[module] || expressionScopeNotes.default;
    return `<strong>${e(title)}</strong><p>${e(detail)}</p>`;
  }

  /* 语音朗读页的头部：一句当前状态 + 一张朗读预览。
     只读工作台草稿与 TTS 目录，不另建状态；保存仍走同一个工作台。 */
  function providerLabel(id) {
    if (!id) return "跟随 AstrBot";
    const item = (state.status?.tts?.providers || []).find(provider => provider.id === id);
    return item ? [item.id, item.model, item.voice].filter(Boolean).join(" · ") : id;
  }
  function voiceConflictGuidance(draft) {
    if (!draft || draft.voice_enabled !== true) return null;
    if (draft.voice_generation_mode === "plain" && draft.voice_conversion_scope === "partial") {
      return {
        message: "当前为「朗读正文 + 部分转语音」：程序仍需要模型用语音标签挑出短句，建议切到「模型语音标签」。",
        preset: "partial_recommended",
        actionLabel: "一键切为模型语音标签",
      };
    }
    if (draft.voice_delivery_mode === "voice_only" && draft.voice_conversion_scope === "partial") {
      return {
        message: "当前为「仅语音 + 部分转语音」：仅语音只在语音完整覆盖正文时才隐藏文字，未朗读部分仍会发出文字。",
        preset: "voice_only_full",
        actionLabel: "一键套用仅语音推荐",
      };
    }
    if (draft.voice_delivery_mode === "voice_only"
        && draft.voice_segment_mode === "whole"
        && draft.enabled === true) {
      return {
        message: "分段回复开启且「朗读段落」为「整段回复」时，前面的文字气泡会先发出，「仅语音」无法隐藏已发出的文字；建议改为「每一段」。",
        preset: "voice_only_segmented",
        actionLabel: "一键改为逐段仅语音",
      };
    }
    const maxChars = Number(draft.voice_max_speech_chars);
    if (Number.isFinite(maxChars) && maxChars > 600) {
      return {
        message: `单段朗读上限当前为 ${maxChars} 字；系统会自动按预估时长分块防超时，长语音或耳语仍建议设为 200–400 字。`,
        preset: "",
        actionLabel: "",
      };
    }
    return null;
  }
  function writeReplyPatchToControls(patch) {
    const draft = draftSettings();
    if (!draft) return;
    let touchedDom = false;
    for (const [field, value] of Object.entries(patch)) {
      const control = root?.querySelector?.(`[data-wb-field="${field}"]`);
      if (control) {
        if (control.type === "checkbox") {
          control.checked = Boolean(value);
        } else {
          const item = instance?.state?.container?.fields?.[field];
          const isPercent = item && item.kind === "float" && item.maximum === 1 && item.minimum === 0;
          control.value = isPercent ? String(Math.round(Number(value) * 100)) : String(value);
        }
        control.dispatchEvent?.(new Event("change", {bubbles: true}));
        touchedDom = true;
      } else {
        draft[field] = value;
      }
    }
    if (!touchedDom) {
      schedulePreview();
      notifyStatus();
      renderVoiceHero();
      renderTextHero();
    }
  }

  function replyFieldSpecsMap() {
    const out = {};
    for (const [field, label] of Object.entries(spec.labels || {})) {
      out[field] = {
        label,
        ...(choices[field] ? { choices: choices[field] } : {}),
      };
    }
    return out;
  }

  function applyVoicePreset(preset, triggerElement = null) {
    const draft = draftSettings();
    if (!draft) return;
    const patches = {
      partial_recommended: {
        label: "模型语音标签（推荐）",
        desc: "改用模型语音标签挑选短句朗读，避免整段正文被强行朗读。",
        values: {voice_generation_mode: "model_tag"},
      },
      voice_only_full: {
        label: "仅语音推荐组合",
        desc: "切换为完整口述（必要时按每段朗读），让仅语音模式稳定隐藏文字。",
        values: {
          voice_conversion_scope: "full",
          ...(draft.enabled === true && draft.voice_segment_mode === "whole" ? {voice_segment_mode: "each"} : {}),
        },
      },
      voice_only_segmented: {
        label: "逐段仅语音组合",
        desc: "改为每段分别合成语音并完整口述，避免分段首气泡先露出文字。",
        values: {voice_segment_mode: "each", voice_conversion_scope: "full"},
      },
    };
    const entry = patches[preset];
    if (!entry) return;
    const presetApi = window.CompanionPresetDiffUndo;
    if (presetApi?.isInteractive?.()) {
      void presetApi.applyPresetWithDiff({
        scope: "reply",
        presetId: `voice:${preset}`,
        presetLabel: entry.label,
        presetDesc: entry.desc,
        currentValues: draft,
        targetValues: entry.values,
        fieldSpecs: replyFieldSpecsMap(),
        triggerElement,
        onApply: patch => {
          writeReplyPatchToControls(patch);
          renderVoiceHero();
          renderTextHero();
        },
        onRestore: restorePatch => {
          writeReplyPatchToControls(restorePatch);
          renderVoiceHero();
          renderTextHero();
        },
      });
      return;
    }
    writeReplyPatchToControls(entry.values);
  }

  async function applyReplyStylePreset(presetId, triggerElement = null) {
    const draft = draftSettings();
    const presetApi = window.CompanionPresetDiffUndo;
    if (!draft || !presetApi) return;
    const preset = (presetApi.SCENARIO_PRESETS?.reply || []).find(item => item.id === presetId);
    if (!preset) return;
    const targetValues = {};
    for (const [field, val] of Object.entries(preset.values)) {
      if (Object.prototype.hasOwnProperty.call(draft, field)) {
        targetValues[field] = val;
      }
    }
    await presetApi.applyPresetWithDiff({
      scope: "reply",
      presetId: preset.id,
      presetLabel: preset.label,
      presetDesc: preset.description,
      currentValues: draft,
      targetValues,
      fieldSpecs: replyFieldSpecsMap(),
      triggerElement,
      onApply: patch => {
        writeReplyPatchToControls(patch);
        renderVoiceHero();
        renderTextHero();
      },
      onRestore: restorePatch => {
        writeReplyPatchToControls(restorePatch);
        renderVoiceHero();
        renderTextHero();
      },
    });
  }

  function replyStylePresetStripMarkup() {
    const presetApi = window.CompanionPresetDiffUndo;
    const presets = presetApi?.SCENARIO_PRESETS?.reply;
    if (!Array.isArray(presets) || !presets.length) return "";
    const undoBanner = presetApi.renderUndoBanner?.("reply") || "";
    const cards = presets.map(preset => `<button type="button" class="preset-chip-card" data-reply-style-preset="${e(preset.id)}">`
      + `<span class="preset-chip-card-top"><strong>${e(preset.label)}</strong><em>${e(preset.badge)}</em></span>`
      + `<small>${e(preset.description)}</small></button>`).join("");
    return `<section class="preset-strip" data-reply-preset-strip aria-label="回复风格场景预设">`
      + `<div class="preset-strip-head"><strong>回复风格快捷预设</strong>`
      + `<span>点击先看人话前后对比，确认后再应用；不满意随时一键撤销。</span></div>`
      + `<div class="preset-strip-grid">${cards}</div>${undoBanner}</section>`;
  }
  const VOICE_ENGINE_FIELD_SET = new Set([
    "voice_provider_id", "voice_zh_provider_id", "voice_ja_provider_id", "voice_en_provider_id",
    "voice_fallback_provider_ids", "voice_zh_fallback_provider_ids", "voice_ja_fallback_provider_ids", "voice_en_fallback_provider_ids",
    "voice_private_zh_provider_id", "voice_private_ja_provider_id", "voice_private_en_provider_id",
    "voice_group_zh_provider_id", "voice_group_ja_provider_id", "voice_group_en_provider_id",
  ]);
  function parseVoiceFallbackIds(raw) {
    const items = Array.isArray(raw) ? raw : String(raw ?? "").split(/[,，;；\r\n]+/);
    const seen = new Set(), out = [];
    for (const part of items) {
      const id = String(part ?? "").trim();
      if (!id || seen.has(id)) continue;
      seen.add(id);
      out.push(id);
      if (out.length >= 5) break;
    }
    return out;
  }
  function voiceCatalogProvider(id) {
    if (!id) return null;
    return (state.status?.tts?.providers || []).find(provider => provider.id === id) || null;
  }
  function resolveEffectiveVoiceForLanguage(settings, langKey, channel = "") {
    const lang = ["zh", "ja", "en"].includes(langKey) ? langKey : "zh";
    const chVal = (channel === "private" || channel === "group")
      ? String(settings?.[`voice_${channel}_${lang}_provider_id`] || "").trim() : "";
    const langVal = String(settings?.[`voice_${lang}_provider_id`] || "").trim();
    const defaultVal = String(settings?.voice_provider_id || "").trim();
    const providerId = chVal || langVal || defaultVal;
    const source = chVal ? "channel" : langVal ? "language" : defaultVal ? "default" : "session";
    const sourceLabel = source === "channel"
      ? (channel === "group" ? "群聊覆盖" : "私聊覆盖")
      : source === "language" ? "语种专用"
        : source === "default" ? "跟随通用"
          : "AstrBot 会话";
    const providers = state.status?.tts?.providers || [];
    const loaded = !providerId ? providers.length > 0 : Boolean(voiceCatalogProvider(providerId));
    return { providerId, source, sourceLabel, loaded, label: providerLabel(providerId) };
  }
  function resolveEffectiveVoiceBinding(settings) {
    const merged = { ...(state.status?.settings || {}), ...(settings || {}) };
    const rawLang = String(merged.voice_language || "zh").trim().toLowerCase();
    const lang = ["zh", "ja", "en"].includes(rawLang) ? rawLang : "zh";
    const targetKind = state.status?.scope_kind || window.CompanionProduct?.target?.()?.scope_kind || "";
    const channel = state.status?.scope === "window" && (targetKind === "private" || targetKind === "group")
      ? targetKind : "";
    const active = resolveEffectiveVoiceForLanguage(merged, lang, channel);
    const hasAnyExplicitBinding = [
      merged.voice_provider_id,
      merged.voice_zh_provider_id, merged.voice_ja_provider_id, merged.voice_en_provider_id,
      merged.voice_private_zh_provider_id, merged.voice_private_ja_provider_id, merged.voice_private_en_provider_id,
      merged.voice_group_zh_provider_id, merged.voice_group_ja_provider_id, merged.voice_group_en_provider_id,
    ].some(v => Boolean(String(v || "").trim()));
    return { ...active, lang, channel, hasAnyExplicitBinding, merged };
  }
  function voiceEngineSummaryMarkup(settings) {
    const { merged, lang: activeLang, channel } = resolveEffectiveVoiceBinding(settings);
    const providers = state.status?.tts?.providers || [];
    const defaultId = String(merged.voice_provider_id || "").trim();
    const defaultLoaded = !defaultId ? providers.length > 0 : Boolean(voiceCatalogProvider(defaultId));
    const genFallbacks = parseVoiceFallbackIds(merged.voice_fallback_provider_ids);
    const langFallbackRows = [
      ["zh", "中文备用链", parseVoiceFallbackIds(merged.voice_zh_fallback_provider_ids)],
      ["ja", "日语备用链", parseVoiceFallbackIds(merged.voice_ja_fallback_provider_ids)],
      ["en", "英语备用链", parseVoiceFallbackIds(merged.voice_en_fallback_provider_ids)],
    ].filter(([, , list]) => list.length > 0);
    const channelEntries = [
      ["私聊 · 中文", merged.voice_private_zh_provider_id],
      ["私聊 · 日语", merged.voice_private_ja_provider_id],
      ["私聊 · 英语", merged.voice_private_en_provider_id],
      ["群聊 · 中文", merged.voice_group_zh_provider_id],
      ["群聊 · 日语", merged.voice_group_ja_provider_id],
      ["群聊 · 英语", merged.voice_group_en_provider_id],
    ].filter(([, val]) => Boolean(String(val || "").trim()));

    const winOverrides = (Array.isArray(state.status?.window_override_fields) && state.status.window_override_fields.length)
      ? state.status.window_override_fields.filter(f => VOICE_ENGINE_FIELD_SET.has(f))
      : Object.entries(state.status?.provenance || {})
          .filter(([f, p]) => VOICE_ENGINE_FIELD_SET.has(f) && p?.layer === "window" && p?.explicit === true)
          .map(([f]) => f);
    const shadowed = (state.status?.shadowed_window_fields || []).filter(f => VOICE_ENGINE_FIELD_SET.has(f));
    const scopeBadge = state.status?.scope === "window"
      ? (winOverrides.length
        ? `<span class="voice-engine-scope-badge is-window">当前窗口已单独覆盖（${winOverrides.length} 项）</span>`
        : '<span class="voice-engine-scope-badge">当前窗口 · 跟随角色通用默认</span>')
      : (shadowed.length
        ? `<span class="voice-engine-scope-badge is-shadowed">存在窗口单独覆盖（${shadowed.length} 项）</span>`
        : '<span class="voice-engine-scope-badge">角色通用默认</span>');

    const langTiles = [["zh", "中文"], ["ja", "日语"], ["en", "英语"]].map(([code, name]) => {
      const eff = resolveEffectiveVoiceForLanguage(merged, code, channel);
      const isCurrent = code === activeLang;
      const srcClass = eff.source === "language" || eff.source === "channel" ? "is-override"
        : eff.source === "default" ? "is-follow" : "";
      const dotClass = !eff.providerId ? "" : eff.loaded ? "is-ok" : "is-miss";
      return `<div class="voice-engine-tile${isCurrent ? " is-active-lang" : ""}" data-voice-summary-lang="${code}">
        <div class="voice-engine-tile-top">
          <small><i class="voice-engine-dot ${dotClass}" aria-hidden="true"></i>${e(name)}${isCurrent ? " · 当前语种" : ""}</small>
          <span class="voice-engine-src ${srcClass}">${e(eff.sourceLabel)}</span>
        </div>
        <strong title="${e(eff.label)}">${e(eff.label)}</strong>
        <em>${eff.providerId ? (eff.loaded ? "已加载" : "未加载") : "未指定时由会话默认提供"}</em>
      </div>`;
    }).join("");

    const activeEff = resolveEffectiveVoiceForLanguage(merged, activeLang, channel);
    const renderFbChips = (list, primaryId) => list.length
      ? list.map((id, i) => {
          const isDup = Boolean(primaryId && id === primaryId);
          return `<span class="voice-engine-fb-chip${isDup ? " is-dup" : ""}" title="${isDup ? "与主模型相同，故障时会自动跳过" : ""}">${i + 1}. ${e(providerLabel(id))}${isDup ? "（与主模型重复）" : ""}</span>`;
        }).join("")
      : "<span>未配置</span>";
    const langFallbackMarkup = langFallbackRows.length
      ? langFallbackRows.map(([code, label, list]) => {
          const langEff = resolveEffectiveVoiceForLanguage(merged, code, channel);
          return `<span class="voice-engine-foot-item" data-voice-summary-fb="${code}"><b>${e(label)}：</b>${renderFbChips(list, langEff.providerId)}</span>`;
        }).join("")
      : '<span class="voice-engine-foot-item" data-voice-summary-lang-fb-empty><b>分语种备用链：</b><span>未单独配置（中/日/英沿用通用备用）</span></span>';

    return `<section class="voice-engine-summary" data-voice-engine-summary aria-label="当前语音引擎摘要">
      <div class="voice-engine-summary-head">
        <div class="voice-engine-summary-title">
          <p class="voice-engine-summary-kicker">TTS ENGINE · 唯一真相源</p>
          <h3>当前语音引擎摘要 ${scopeBadge}</h3>
          <p>声线绑定、语种覆盖、备用容灾链与试听统一在「模型与连接 → 语音模型」管理，保存后此处实时同步。</p>
        </div>
        <a class="button small primary voice-engine-summary-cta" href="#manage/models/voice" data-go="manage" data-manage="models" data-manage-subtab="voice" data-voice-engine-jump>${icon("audio-lines")}前往语音模型中心配置 ↗</a>
      </div>
      <div class="voice-engine-summary-grid">
        <div class="voice-engine-tile" data-voice-summary-default>
          <div class="voice-engine-tile-top">
            <small><i class="voice-engine-dot ${!defaultId ? "" : defaultLoaded ? "is-ok" : "is-miss"}" aria-hidden="true"></i>通用默认 TTS</small>
            <span class="voice-engine-src">${defaultId ? "全局默认" : "跟随会话"}</span>
          </div>
          <strong title="${e(providerLabel(defaultId))}">${e(providerLabel(defaultId))}</strong>
          <em>${defaultId ? (defaultLoaded ? "各语种留空时继承" : "服务未加载") : "跟随 AstrBot 当前会话"}</em>
        </div>
        ${langTiles}
      </div>
      <div class="voice-engine-summary-foot">
        <span class="voice-engine-foot-item" data-voice-summary-fb="general"><b>通用备用链：</b>${renderFbChips(genFallbacks, activeEff.providerId)}</span>
        ${langFallbackMarkup}
        <span class="voice-engine-foot-item"><b>私聊 / 群聊覆盖：</b><span>${channelEntries.length ? `${channelEntries.length} 项（${e(channelEntries.map(([k, v]) => `${k}：${v}`).join("；"))}）` : "无渠道覆盖"}</span></span>
      </div>
    </section>`;
  }
  function voiceHeroMarkup() {
    const draft = draftSettings();
    if (!draft) {
      return `<section class="voice-hero is-loading" data-voice-hero aria-busy="true">`
        + `<div class="voice-hero-copy"><p class="voice-hero-kicker">VOICE / 语音朗读</p>`
        + `<h2>正在读取语音设置…</h2>`
        + `<p class="voice-hero-lede">连上配置工作台后，这里会说明下一轮会怎么朗读。</p></div></section>`;
    }
    const resolved = resolveEffectiveVoiceBinding(draft);
    const merged = resolved.merged;
    const enabled = merged.voice_enabled === true;
    const rawProbability = Number(merged.voice_probability ?? 1);
    const probability = Number.isFinite(rawProbability)
      ? Math.max(0, Math.min(100, Math.round(rawProbability * 100))) : 100;
    const language = choiceText("voice_language", merged.voice_language);
    const trigger = choiceText("voice_trigger_mode", merged.voice_trigger_mode);
    const segment = choiceText("voice_segment_mode", merged.voice_segment_mode);
    const delivery = choiceText("voice_delivery_mode", merged.voice_delivery_mode);
    const provider = resolved.label;
    const providerChipText = resolved.providerId && resolved.source !== "session"
      ? `${provider}（${resolved.sourceLabel}）` : provider;
    const reading = enabled && probability > 0;
    const title = !enabled ? "语音朗读已关闭"
      : probability <= 0 ? "触发概率为 0，暂时不会朗读"
      : "下一轮可能带上朗读";
    const guidance = reading ? voiceConflictGuidance(merged) : null;
    const alert = !enabled ? "文字会照常发送；需要声音时再打开「启用语音」，不会影响其他表达设置。"
      : probability <= 0 ? "当前触发概率是 0；把「触发概率」调高后才会合成语音。"
      : !resolved.providerId && !resolved.hasAnyExplicitBinding
        ? "还没有绑定 TTS 扩展；在「模型与连接 → 语音模型」里选好发音人与音色后才会真的出声。"
      : guidance ? guidance.message
      : "";
    const chips = [
      ["触发", trigger],
      ["语种", language],
      ["概率", `${probability}%`],
      ["声线", providerChipText],
    ].map(([label, value]) => `<span class="voice-chip"><small>${e(label)}</small>`
      + `<strong title="${e(value)}">${e(value)}</strong></span>`).join("");
    /* 波形高度固定成一组，避免每次重绘跳动；纯装饰，不读屏。 */
    const wave = [18, 34, 52, 28, 64, 42, 76, 50, 88, 58, 72, 40, 62, 30, 48, 24, 38, 20]
      .map(height => `<i style="--h:${height}"></i>`).join("");
    return `<section class="voice-hero${reading ? "" : " is-off"}" data-voice-hero>`
      + `<div class="voice-hero-copy"><p class="voice-hero-kicker">VOICE / 语音朗读</p>`
      + `<h2>${e(title)}</h2>`
      + `<p class="voice-hero-lede">${enabled
        ? `${e(trigger)}触发，按「${e(segment)}」合成，以「${e(delivery)}」发送。`
        : "只发文字；语音开关关闭时不会占用合成时间，也不会改变回复内容。"}</p>`
      + (alert ? `<p class="voice-hero-alert" role="note">${icon("triangle-alert")}<span>${e(alert)}</span></p>` : "")
      + `<div class="voice-hero-chips">${chips}</div>`
      + `<div class="voice-hero-actions">`
      + (guidance?.preset
        ? `<button type="button" class="button small" data-voice-preset="${e(guidance.preset)}">${icon("sparkles")}${e(guidance.actionLabel)}</button>`
        : "")
      + `<button type="button" class="button small" data-voice-jump="voice">${icon("sliders-horizontal")}调整开关与触发</button>`
      + `<a class="button small" href="#manage/models/voice" data-go="manage" data-manage="models" data-manage-subtab="voice">${icon("audio-lines")}配置 TTS 引擎 ↗</a></div>`
      + `<p class="voice-hero-hint">声线与 TTS 引擎统一在「模型与连接 → 语音模型」配置；页尾的全局语音总开关也要开启。</p></div>`
      + `<div class="voice-hero-preview" aria-label="朗读效果预览">`
      + `<header><span class="voice-preview-dot" aria-hidden="true"></span><strong>朗读预览</strong>`
      + `<span class="voice-preview-badge">${e(language)} · ${e(segment)}</span></header>`
      + `<p class="voice-preview-text">今晚的风很轻，我把这句话读给你听。</p>`
      + `<div class="voice-wave" aria-hidden="true">${wave}</div>`
      + `<footer><span>${e(delivery)}</span><span>${e(provider)}</span></footer>`
      + `</div></section>`
      + voiceEngineSummaryMarkup(draft)
      + (window.CompanionPresetDiffUndo?.renderUndoBanner?.("reply") || "");
  }
  function renderVoiceHero() {
    if (root?.dataset?.expressionModule !== "expression-voice") return;
    const host = anchor("scope");
    if (!host) return;
    host.innerHTML = voiceHeroMarkup();
  }

  /* 分段回复页的头部：当前分段状态 + 一段分段示意。
     同样只读工作台草稿，保存仍走同一个工作台。 */
  function renderTextHero() {
    if (root?.dataset?.expressionModule !== "expression-text") return;
    const host = anchor("scope");
    if (!host) return;
    host.innerHTML = textHeroMarkup()
      + (window.CompanionExperiencePresets?.renderCard({variant:"strip", surface:"expression"}) || "");
    void window.CompanionExperiencePresets?.refreshLiveStatus?.();
  }
  function textHeroMarkup() {
    const draft = draftSettings();
    if (!draft) {
      return `<section class="text-hero is-loading" data-text-hero aria-busy="true">`
        + `<div class="text-hero-copy"><p class="text-hero-kicker">TEXT / 分段回复</p>`
        + `<h2>正在读取分段设置…</h2>`
        + `<p class="text-hero-lede">连上配置工作台后，这里会显示当前的分段方式与发送节奏。</p></div></section>`;
    }
    const enabled = draft.enabled === true;
    const streaming = draft.streaming === true;
    const streamingLabel = streaming
      ? (draft.streaming_mode === "incremental" ? "边生成边分段发送" : "收齐后分段发送")
      : "完整回复后发送";
    const boundary = draft.llm_controlled ? "模型边界 + 规则补充分段" : "规则补充分段";
    const rule = choiceText("rule_mode", draft.rule_mode);
    const maxSegments = Number(draft.max_segments) || 1;
    const spacing = spacingLabel(draft);
    const title = enabled ? "会先把回复分段再发送" : "分段回复已关闭";
    const lede = enabled
      ? `${boundary}，按「${rule}」规则切分，${streamingLabel}；最多 ${maxSegments} 条。`
      : "整段回复会作为一条消息发送；需要更自然的聊天节奏时再打开。";
    const chips = [
      ["状态", enabled ? "已开启" : "已关闭"],
      ["接收", streaming ? "流式" : "完整"],
      ["切分", draft.llm_controlled ? "模型 + 规则" : "仅规则"],
      ["上限", `最多 ${maxSegments} 条`],
    ].map(([label, value]) => `<span class="text-chip"><small>${e(label)}</small>`
      + `<strong>${e(value)}</strong></span>`).join("");
    return `<section class="text-hero${enabled ? "" : " is-off"}" data-text-hero>`
      + `<div class="text-hero-copy"><p class="text-hero-kicker">TEXT / 分段回复</p>`
      + `<h2>${e(title)}</h2><p class="text-hero-lede">${e(lede)}</p>`
      + `<div class="text-hero-chips">${chips}</div>`
      + `<div class="text-hero-actions">`
      + `<button type="button" class="button small" data-text-preview>${icon("play")}立即预览</button>`
      + `<button type="button" class="button small" data-text-jump="segment">${icon("sliders-horizontal")}调整分段规则</button>`
      + `</div><p class="text-hero-hint">间隔：${e(spacing)}；预览会按当前草稿离线计算，不调用模型。</p></div></section>`
      + replyStylePresetStripMarkup();

  }
  let root = null, instance = null, version = 0, route = null, activeSections = spec.sections;
  let activeDecisionView = "overview";
  let previewTimer = null, previewTicket = 0;
  const state = {example: examples.simple, examplePreset: "simple", imageCount: 0, preview: null, previewError: "",
    previewConfigOpen: false, previewSession: "private", previewProtection: true,
    previewPositions: {voice: "request", image: "last", mention: "first", reaction: "first", media: "single"},
    busy: false, loading: false, denied: false, notice: "", bad: false};

  const live = ticket => ticket === version && root?.isConnected;
  const anchor = name => root?.querySelector(`[data-reply-part="${name}"]`);
  const previewEnabled = () => root?.dataset?.expressionModule !== "expression-voice";

  /* 设置卡片的挂载点，以及它下方的离线预览。 */
  const parts = () => ({
    settings: root?.querySelector('[data-reply-part="settings"]'),
    preview: root?.querySelector('[data-reply-part="preview"]'),
    diagnostics: root?.querySelector('[data-reply-part="diagnostics"]'),
  });

  /* 摘要行是这张面板唯一一眼能看到的信息，必须直接回答「为什么没有发出去」，
     失败码、回退和等待时长不再只藏在展开后的细节里。 */
  function diagnosticTime(value) {
    if (!value) return "时间未知";
    /* 宿主与 V2 的时间都带 +00:00 偏移、微秒级小数；截到毫秒后交给本地时区渲染，
       不再把 UTC 原样当成本地时间。 */
    const date = new Date(String(value).replace(/(\.\d{3})\d+/, "$1"));
    if (!Number.isFinite(date.getTime())) return "时间未知";
    const pad = number => String(number).padStart(2, "0");
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} `
      + `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
  }

  function waitingText(value) {
    const started = Date.parse(String(value || "").replace(/(\.\d{3})\d+/, "$1"));
    if (!Number.isFinite(started)) return "";
    const minutes = Math.floor((Date.now() - started) / 60000);
    if (minutes < 1) return "刚开始";
    if (minutes < 60) return `已等待 ${minutes} 分钟`;
    if (minutes < 1440) return `已等待 ${Math.floor(minutes / 60)} 小时`;
    return `已等待 ${Math.floor(minutes / 1440)} 天`;
  }

  function renderDiagnostics() {
    const host = parts().diagnostics;
    if (!host) return;
    const product = window.CompanionProduct;
    if (product.selection && !product.selection()?.target_id) {
      host.innerHTML = '<p class="reply-scope-note">请先选择当前角色的窗口，再查看该窗口的回复诊断。</p>';
      return;
    }
    const recent = Array.isArray(state.status?.recent) ? state.status.recent : [];
    const stateLabels = {complete: "已完成", blocked: "受阻", closed: "已关闭", ready: "待投递",
      sealed: "已封存", collecting: "收集中", generating: "生成中", running: "生成中", delivering: "投递中",
      failed: "未完成", completed: "生成完成", awaiting_request: "等待宿主请求", prepared: "已准备"};
    const responseLabels = {no_reply: "未发送", image_only: "仅图片", text_or_mixed: "文字或混合内容", native_reply: "宿主回应"};
    const deliveryLabels = {not_started: "未发送", started: "正在发送", returned: "发送已返回",
      partial: "部分返回", failed: "发送失败", unknown: "结果未知"};
    const failureLabels = {UnprocessableEntityError: "模型线路拒绝请求 422", ClientError: "模型调用被拒绝",
      provider_request_failed: "模型请求失败", model_request_failed: "模型请求失败",
      native_response_parse_failed: "宿主回复解析失败", response_parse_failed: "回复解析失败",
      response_contract_rejected: "回复格式校验失败", stream_rejected: "流式校验失败",
      provider_timeout: "模型请求超时", model_timeout: "模型请求超时"};
    const failureShort = {UnprocessableEntityError: "422", ClientError: "4xx",
      provider_timeout: "超时", model_timeout: "超时"};
    const failureText = code => failureLabels[code] || `请求失败 ${code}`;
    const failureTag = code => failureShort[code] || code;
    const parseLabels = {not_received: "未收到完整响应", raw_observed: "已收到原始响应",
      native_parsed: "宿主已解析", native_rejected: "宿主解析失败", stream_rejected: "流式校验失败",
      contract_rejected: "回复格式校验失败", validated: "回复已通过校验", tools: "工具请求已通过校验",
      captured: "已交给记忆解析", refusal: "模型拒绝"};
    const shapeLabels = {empty: "空文本", text: "文本", json_object: "JSON 对象", json_array: "JSON 数组", json_scalar: "JSON 值"};
    const textSummary = (label, value) => value && typeof value === "object"
      ? `<span>${label} ${Number(value.chars) || 0} 字 · ${e(shapeLabels[value.shape] || "类型未知")}`
        + `${value.has_internal_markers ? " · 含标签样式标记" : ""}</span>`
      : `<span>${label}未取得文本</span>`;
    const actionList = values => Array.isArray(values) && values.length
      ? values.map(value => e(typeof value === "string" ? value : value?.action || "未知工具")).join("、") : "无";
    const html = recent.length ? recent.map(item => {
      const rounds = Array.isArray(item.rounds) ? item.rounds : [];
      const materials = Array.isArray(item.injected_materials) ? item.injected_materials : [];
      const tools = Array.isArray(item.tool_calls) ? item.tool_calls : [];
      const filtered = Array.isArray(item.filtered_tools) ? item.filtered_tools : [];
      const calls = Array.isArray(item.calls) ? item.calls : [];
      const failures = calls.filter(call => call.failure_code);
      const responses = calls.filter(call => call.response_diagnostics);
      const sent = Number(item.send_returns) || 0;
      const waiting = item.state === "generating" || item.state === "awaiting_request";
      const failure = failures.length ? failures[0] : null;
      const note = waiting ? waitingText(item.created_at)
        : failure ? (sent > 0 ? `首次请求失败 ${failureTag(failure.failure_code)} · 已回退`
          : failureText(failure.failure_code))
        : item.response_type === "no_reply"
          ? (item.execution_path === "astrbot_core" ? "本轮未发言" : "本轮未生成分段")
          : "";
      const when = e(diagnosticTime(item.created_at));
      return `<details class="reply-record"><summary><span>${e(stateLabels[item.state] || "状态未知")}</span>`
        + `<span>${e(responseLabels[item.response_type] || "回应类型未知")}</span>`
        + (note ? `<span class="reply-record-note${failure ? " is-warn" : ""}">${e(note)}</span>` : "")
        + `<time>${when}</time></summary>`
        + `<p>任务 ${e(item.turn_type || "conversation.reply")} · 有效输入 ${Number(item.current_inputs) || 0} 条 · 轮次 ${rounds.length} · 群历史 ${Number(item.group_history_items) || 0} 条 · 注入材料 ${materials.length} 项</p>`
        + `<p>提供工具：${actionList(item.offered_tools)}</p>`
        + (filtered.length ? `<p>未提供：${filtered.map(tool => `${e(tool.action || "未知工具")} · ${e(tool.reason || "原因未知")}`).join("；")}</p>` : "")
        + (rounds.length ? `<ul>${rounds.map(round => `<li>第 ${Number(round.round_no) + 1} 轮 · ${e(round.state || "状态未知")} · 请求 ${actionList(round.tool_actions)}</li>`).join("")}</ul>` : "")
        + (tools.length ? `<ul>${tools.map(tool => `<li>${e(tool.action || "未知工具")} · ${e(tool.state || "状态未知")} · ${e(tool.effect || "效果未知")}</li>`).join("")}</ul>` : "")
        + (materials.length ? `<p>材料：${materials.map(item => `${e(item.owner || "未知来源")} / ${e(item.purpose || "未分类")} · ${e(item.state || "状态未知")}`).join("；")}</p>` : "")
        + (failures.length ? `<p>模型失败分类：${failures.map(call => e(call.failure_code)
          + (call.provider ? `（${e(call.provider)}）` : "")).join("、")}</p>` : "")
        + (responses.length ? `<ul>${responses.map(call => {
          const diagnostic = call.response_diagnostics;
          const hashes = ["raw", "parsed", "visible"].map((name, index) => diagnostic[name]?.sha256
            ? `${["原始", "宿主解析", "待呈现"][index]} ${e(diagnostic[name].sha256)}` : "").filter(Boolean);
          return `<li>第 ${Math.floor((Number(call.position) || 0) / 2) + 1} 轮 · ${e(parseLabels[diagnostic.parse_state] || "解析状态未知")}`
            + ` · 完整响应${diagnostic.completion_present ? "已收到" : "未收到"} · 结束原因 ${e(diagnostic.finish_reason || "未知")}`
            + `<p>${textSummary("原始", diagnostic.raw)} → ${textSummary("宿主解析", diagnostic.parsed)} → ${textSummary("待呈现", diagnostic.visible)}</p>`
            + (hashes.length ? `<details><summary>内容指纹</summary><p>${hashes.join("<br>")}</p></details>` : "") + "</li>";
        }).join("")}</ul>` : "")
        + (item.execution_path === "astrbot_core"
          ? `<p>宿主发送返回 ${sent} 次 · ${e(deliveryLabels[item.delivery_state] || "未观察发送")} · 不含提示词正文与消息原文</p></details>`
          : `<p>分段 ${Array.isArray(item.parts) ? item.parts.length : 0} 条 · 不含提示词正文与消息原文</p></details>`);
    }).join("") : '<p class="reply-empty">暂无近期回复记录。</p>';
    host.innerHTML = `<section class="reply-diagnostics"><header><h3>回复诊断</h3>`
      + `<span>最近 ${recent.length} 轮 · 本地时间</span></header>`
      + (recent.length ? '<p class="reply-diag-note">「未发送」表示这一轮没有发出任何消息，'
        + "不等于发送失败。展开任意一行可以看模型请求、工具调用与分段回执。</p>" : "")
      + html + `</section>`;
  }

  function summary(v) {
    return `${v.streaming ? (v.streaming_mode === "incremental" ? "边生成边分段发送" : "收齐后分段发送") : "完整响应"} · `
      + (v.enabled ? `${v.llm_controlled ? "模型 + 规则分段" : "规则分段"}，最多 ${v.max_segments} 条` : "单条回复")
      + ` · 段间 ${spacingLabel(v)} · ${imageLabel(v.image_position)} · `
      + `${v.enable_humanized_expression ? "拟人 Prompt 已开启" : "拟人 Prompt 关闭"} · `
      + (v.voice_enabled
        ? `${choiceText("voice_language", v.voice_language)}语音 · ${choiceText("voice_segment_mode", v.voice_segment_mode)}`
        : Object.hasOwn(v, "voice_enabled") ? "语音关闭" : "语音未记录");
  }

  async function api(method, endpoint, body) {
    let timer;
    try {
    /* 等桥就绪，而不是当场读 window.AstrBotPluginPage。
       主页面此前不引页面桥 SDK，桥是在 product.connect() 里动态补上的；
       这一页若在它补好之前就发请求，读到的是 undefined，用户看到的是
       「未连接」——一个只在几百毫秒窗口里出现的假故障。 */
      const bridge = window.CompanionProduct.bridgeNow() || await window.CompanionProduct.bridgeFor();
      const response = await Promise.race([
        method === "GET" ? bridge.apiGet(endpoint) : bridge.apiPost(endpoint, body),
        new Promise((_, reject) => {timer = setTimeout(() => reject(error("bridge_timeout")), 15000);}),
      ]);
      const wrapped = ["ok", "error"].includes(response?.status) && response?.data !== undefined ? response
        : ["ok", "error"].includes(response?.data?.status) && response?.data?.data !== undefined ? response.data : null;
      if (wrapped?.status === "error") throw error(wrapped.data?.code || (isCode(wrapped.message) ? wrapped.message : "") || "invalid_response", true);
      const value = wrapped ? wrapped.data : response;
      if (!value || typeof value !== "object" || Array.isArray(value)) throw error("invalid_response");
      return value;
    } finally { clearTimeout(timer); }
  }

  const DEBOUNCE_TIMING_FIELDS = [
    "private_debounce_min_ms",
    "private_debounce_max_ms",
    "private_debounce_total_ms",
  ];
  const DEBOUNCE_CHILD_FIELDS = [
    ...DEBOUNCE_TIMING_FIELDS,
    "private_debounce_semantic_mode",
  ];
  let syncingDebouncePreset = false;

  const GROUP_DEBOUNCE_BASE_FIELDS = [
    "group_debounce_min_ms",
    "group_debounce_max_ms",
    "group_debounce_total_ms",
  ];
  const GROUP_DEBOUNCE_BURST_DETAIL_FIELDS = [
    "group_burst_merge_scope",
    "group_burst_window_seconds",
    "group_burst_rate_threshold",
    "group_burst_merge_seconds",
    "group_burst_max_messages",
  ];
  const GROUP_DEBOUNCE_CHILD_FIELDS = [
    ...GROUP_DEBOUNCE_BASE_FIELDS,
    "group_burst_enabled",
    ...GROUP_DEBOUNCE_BURST_DETAIL_FIELDS,
  ];
  let syncingGroupDebouncePreset = false;

  const GROUP_DEBOUNCE_PRESETS = {
    off: {
      min_ms: 800, max_ms: 1600, total_ms: 3000,
      burst_enabled: false, burst_merge_scope: "speaker",
      burst_window_seconds: 10, burst_rate_threshold: 4,
      burst_merge_seconds: 6, burst_max_messages: 8,
      tone: "muted", iconName: "zap",
      text: "关闭防抖 · 逐条响应：0 秒等待，每条群消息立即进入回复判定，适合极低频小群。",
    },
    standard: {
      min_ms: 800, max_ms: 1600, total_ms: 3000,
      burst_enabled: false, burst_merge_scope: "speaker",
      burst_window_seconds: 10, burst_rate_threshold: 4,
      burst_merge_seconds: 6, burst_max_messages: 8,
      tone: "ok", iconName: "sparkles",
      text: "标准合并 · 推荐（默认）：基础等待 0.8–1.6 秒（总上限 3 秒）合并同一人的连发，最多 16 条，适合大多数普通群。",
    },
    smart_natural: {
      min_ms: 2000, max_ms: 4500, total_ms: 10000,
      burst_enabled: true, burst_merge_scope: "group",
      burst_window_seconds: 10, burst_rate_threshold: 4,
      burst_merge_seconds: 5, burst_max_messages: 8,
      tone: "ok", iconName: "sparkles",
      text: "随群聊活跃度等待 2–4.5 秒。只有图片时至少等 4 秒收配文，被明确点名时最多等 1.8 秒。",
    },
    speaker_burst: {
      min_ms: 800, max_ms: 1600, total_ms: 3000,
      burst_enabled: true, burst_merge_scope: "speaker",
      burst_window_seconds: 10, burst_rate_threshold: 4,
      burst_merge_seconds: 6, burst_max_messages: 8,
      tone: "ok", iconName: "shield-check",
      text: "按发言人合并连发。平时等 0.8–1.6 秒，群里 10 秒内达到 4 条时延长到 6 秒，高峰每轮最多合并 8 条。",
    },
    group_burst: {
      min_ms: 800, max_ms: 1600, total_ms: 3000,
      burst_enabled: true, burst_merge_scope: "group",
      burst_window_seconds: 10, burst_rate_threshold: 4,
      burst_merge_seconds: 6, burst_max_messages: 8,
      tone: "ok", iconName: "users-round",
      text: "在共用聊天窗口内，把多人同题提问合到一轮。平时等 0.8–1.6 秒，群里 10 秒内达到 4 条时延长到 6 秒，高峰每轮最多合并 8 条。",
    },
    custom: {
      tone: "muted", iconName: "sliders-horizontal",
      text: "高级自定义：已在下方展开基础等待毫秒数与高峰刷屏合并细项，可按需微调。",
    },
  };

  function formatSecondsText(ms) {
    const n = Number(ms);
    if (!Number.isFinite(n)) return "—";
    const sec = n / 1000;
    return Number.isInteger(sec) ? String(sec) : sec.toFixed(2).replace(/0$/, "");
  }

  function inferGroupDebouncePreset(draft) {
    if (!draft || typeof draft !== "object") return "standard";
    if (draft.group_debounce_enabled === false) return "off";
    const minMs = Number(draft.group_debounce_min_ms ?? 800);
    const maxMs = Number(draft.group_debounce_max_ms ?? 1600);
    const totalMs = Number(draft.group_debounce_total_ms ?? 3000);
    const burstOn = draft.group_burst_enabled === true;
    const scope = draft.group_burst_merge_scope === "group" ? "group" : "speaker";
    const burstWindow = Number(draft.group_burst_window_seconds ?? 10);
    const burstRate = Number(draft.group_burst_rate_threshold ?? 4);
    const burstMerge = Number(draft.group_burst_merge_seconds ?? 6);
    const burstMax = Number(draft.group_burst_max_messages ?? 8);
    if (!burstOn) {
      return minMs === 800 && maxMs === 1600 && totalMs === 3000 ? "standard" : "custom";
    }
    const natural = GROUP_DEBOUNCE_PRESETS.smart_natural;
    if (minMs === natural.min_ms && maxMs === natural.max_ms && totalMs === natural.total_ms
        && scope === natural.burst_merge_scope && burstWindow === natural.burst_window_seconds
        && burstRate === natural.burst_rate_threshold && burstMerge === natural.burst_merge_seconds
        && burstMax === natural.burst_max_messages) {
      return "smart_natural";
    }
    if (minMs === 800 && maxMs === 1600 && totalMs === 3000
        && burstWindow === 10 && burstRate === 4 && burstMerge === 6 && burstMax === 8) {
      return scope === "group" ? "group_burst" : "speaker_burst";
    }
    return "custom";
  }

  function groupDebouncePresetStatusMeta(preset) {
    const resolved = Object.hasOwn(GROUP_DEBOUNCE_PRESETS, preset) ? preset : "standard";
    const cfg = GROUP_DEBOUNCE_PRESETS[resolved];
    return {tone: cfg.tone, iconName: cfg.iconName, text: cfg.text};
  }

  function groupDebouncePresetBadgeMarkup(preset) {
    const meta = groupDebouncePresetStatusMeta(preset);
    return `<span class="reply-debounce-badge is-${e(meta.tone)}" data-reply-group-debounce-preset-badge data-tone="${e(meta.tone)}" role="status" aria-live="polite">`
      + `${icon(meta.iconName)}<span>${e(meta.text)}</span></span>`;
  }

  function groupDebouncePreviewMeta(draft) {
    const d = draft && typeof draft === "object" ? draft : {};
    const enabled = d.group_debounce_enabled !== false;
    const preset = Object.hasOwn(GROUP_DEBOUNCE_PRESETS, d.group_debounce_preset)
      ? d.group_debounce_preset
      : inferGroupDebouncePreset(d);
    if (!enabled || preset === "off") {
      return {
        tone: "muted",
        iconName: "zap",
        text: "关闭防抖后，每条群消息立即进入回复判定。",
      };
    }
    if (preset === "smart_natural") return groupDebouncePresetStatusMeta(preset);
    const minMs = Number(d.group_debounce_min_ms ?? 800);
    const maxMs = Number(d.group_debounce_max_ms ?? 1600);
    const totalMs = Number(d.group_debounce_total_ms ?? 3000);
    const warning = debounceOrderWarning(minMs, maxMs, totalMs, "普通连发");
    if (warning) return {tone: "warn", iconName: "triangle-alert", text: warning};
    const minS = formatSecondsText(minMs);
    const maxS = formatSecondsText(maxMs);
    const totalS = formatSecondsText(totalMs);
    const burstOn = d.group_burst_enabled === true;
    const scope = d.group_burst_merge_scope === "group" ? "group" : "speaker";
    const burstWindow = Number(d.group_burst_window_seconds ?? 10);
    const burstRate = Number(d.group_burst_rate_threshold ?? 4);
    const burstMerge = Number(d.group_burst_merge_seconds ?? 6);
    const burstMax = Number(d.group_burst_max_messages ?? 8);
    const title = choices.group_debounce_preset[preset] || "标准合并 · 推荐（默认）";
    if (!burstOn) {
      return {
        tone: "ok",
        iconName: preset === "custom" ? "sliders-horizontal" : "sparkles",
        text: `${title}。等待 ${minS}–${maxS} 秒合并同一人的连发，总上限 ${totalS} 秒。`,
      };
    }
    const scopePhrase = scope === "group" ? "合并共用窗口内的群聊讨论" : "合并同一人的连发";
    return {
      tone: "ok",
      iconName: scope === "group" ? "users-round" : "shield-check",
      text: `${title}。平时等 ${minS}–${maxS} 秒${scopePhrase}。群里 ${burstWindow} 秒内达到 ${burstRate} 条时延长到 ${burstMerge} 秒，高峰每轮最多合并 ${burstMax} 条。`,
    };
  }

  function debounceOrderWarning(minMs, maxMs, totalMs, label) {
    if (Number.isFinite(minMs) && Number.isFinite(maxMs) && minMs > maxMs) {
      return `参数冲突：${label}最短等待（${minMs} 毫秒）不能大于最长等待（${maxMs} 毫秒）。`;
    }
    if (Number.isFinite(maxMs) && Number.isFinite(totalMs) && maxMs > totalMs) {
      return `参数冲突：总等待上限（${totalMs} 毫秒）不能小于最长等待（${maxMs} 毫秒）。`;
    }
    return "";
  }

  function debounceOrderFix(scope, wbState) {
    const fields = scope === "group" ? GROUP_DEBOUNCE_BASE_FIELDS : DEBOUNCE_TIMING_FIELDS;
    const draft = wbState?.draft;
    const container = wbState?.container;
    if (!draft || !container || wbState.locked() || wbState.stale || Object.keys(wbState.conflicts).length) return null;
    const items = fields.map(name => container.fields[name]);
    if (!items.every(item => item?.kind === "int")) return null;
    const values = fields.map(name => draft[name]);
    if (!values.every(Number.isInteger) || !debounceOrderWarning(...values, "")) return null;
    values.sort((left, right) => left - right);
    const updates = {};
    let previous = -Infinity;
    for (const [index, name] of fields.entries()) {
      const item = items[index];
      const upper = Math.min(...items.slice(index).map(later => later.maximum ?? Infinity));
      const value = Math.max(previous, item.minimum ?? -Infinity, Math.min(upper, values[index]));
      if (value > upper || !window.CompanionWorkbench.valid(item, value)) return null;
      if (value !== draft[name]) updates[name] = value;
      previous = value;
    }
    const preset = scope + "_debounce_preset";
    if (container.fields[preset] && draft[preset] !== "custom") updates[preset] = "custom";
    return Object.keys(updates).every(name => {
      const item = container.fields[name];
      return !item.editable.length || item.editable.includes(item.writeLayer || container.writeLayer);
    }) ? updates : null;
  }

  function debouncePreviewBadgeMarkup(meta, attributes = "") {
    return `<span class="reply-debounce-badge is-${e(meta.tone)}"${attributes} data-tone="${e(meta.tone)}" role="status" aria-live="polite">`
      + `${icon(meta.iconName)}<span>${e(meta.text)}</span></span>`;
  }

  function groupDebouncePreviewBadgeMarkup(draft) {
    return debouncePreviewBadgeMarkup(groupDebouncePreviewMeta(draft), " data-reply-group-debounce-preview");
  }

  function debounceOrderNoteMarkup(scope, wbState) {
    const draft = wbState?.draft || draftSettings();
    if (!draft) return "";
    const group = scope === "group";
    const privateWarning = draft.private_debounce_enabled === true
      && draft.private_debounce_text_enabled !== false
      ? debounceOrderWarning(draft.private_debounce_min_ms, draft.private_debounce_max_ms, draft.private_debounce_total_ms, "私聊")
      : "";
    const meta = group ? groupDebouncePreviewMeta(draft)
      : privateWarning ? {tone: "warn", iconName: "triangle-alert", text: privateWarning} : null;
    if (!meta) return "";
    return (group ? groupDebouncePreviewBadgeMarkup(draft) : debouncePreviewBadgeMarkup(meta))
      + (meta.tone === "warn" && debounceOrderFix(scope, wbState)
        ? `<button type="button" class="button small reply-debounce-fix" data-reply-debounce-fix="${scope}">按顺序修正草稿</button>` : "");
  }

  const DEBOUNCE_PRESETS = {
    fast: {
      min_ms: 900, max_ms: 2200, total_ms: 6000, semantic_mode: "off",
      tone: "muted", iconName: "zap",
      text: "疾速模式：完整消息约 0.9 秒回应，短句最多等 2.2 秒，总上限 6 秒；关闭语义模型，追求极速反馈。",
    },
    balanced: {
      min_ms: 1200, max_ms: 3000, total_ms: 10000, semantic_mode: "off",
      tone: "ok", iconName: "sparkles",
      text: "平衡·推荐：完整消息约 1.2 秒响应，短句/半句自动多等至 3 秒，发图提示自动放宽并在图到后立即放行；等待期后台预热，首字发出前追发文字、引用或图片自动合并为一轮。",
    },
    patient: {
      min_ms: 1800, max_ms: 3800, total_ms: 12000, semantic_mode: "laya",
      tone: "ok", iconName: "clock-3",
      text: "耐心模式：基础静默 1.8–3.8 秒，总上限 12 秒，并在收到消息瞬间后台并行调用 Laya 结合近两轮对话判断是否说完，适合多条连发。",
    },
    custom: {
      tone: "muted", iconName: "sliders-horizontal",
      text: "高级自定义：已在下方展开最短静默、最长静默与单轮总上限，可按需微调。",
    },
  };

  function inferDebouncePreset(draft) {
    if (!draft || typeof draft !== "object") return "balanced";
    const mode = ["off", "laya", "onnx"].includes(draft.private_debounce_semantic_mode)
      ? draft.private_debounce_semantic_mode
      : (draft.private_debounce_semantic_enabled ? "onnx" : "off");
    for (const [key, cfg] of Object.entries(DEBOUNCE_PRESETS)) {
      if (cfg.min_ms == null) continue;
      if (Number(draft.private_debounce_min_ms) === cfg.min_ms
          && Number(draft.private_debounce_max_ms) === cfg.max_ms
          && Number(draft.private_debounce_total_ms) === cfg.total_ms
          && mode === cfg.semantic_mode) {
        return key;
      }
    }
    return "custom";
  }

  function debouncePresetStatusMeta(preset) {
    const resolved = Object.hasOwn(DEBOUNCE_PRESETS, preset) ? preset : "balanced";
    const cfg = DEBOUNCE_PRESETS[resolved];
    return {tone: cfg.tone, iconName: cfg.iconName, text: cfg.text};
  }

  function debouncePresetBadgeMarkup(preset) {
    const meta = debouncePresetStatusMeta(preset);
    return `<span class="reply-debounce-badge is-${e(meta.tone)}" data-reply-debounce-preset-badge data-tone="${e(meta.tone)}" role="status" aria-live="polite">`
      + `${icon(meta.iconName)}<span>${e(meta.text)}</span></span>`;
  }

  /* 旧版整段清理迁成三项全选；旧版私聊语义防抖布尔值同步推导三档模式与预设，避免无改动也变脏。 */
  function normalizeReplyDraft(draft) {
    if (draft?.content_cleanup_scope === "all") {
      draft.content_cleanup_scope = "leading、middle、trailing";
    }
    if (draft && !Object.hasOwn(draft, "private_debounce_semantic_mode")
        && Object.hasOwn(draft, "private_debounce_semantic_enabled")) {
      draft.private_debounce_semantic_mode = draft.private_debounce_semantic_enabled ? "onnx" : "off";
    }
    if (draft && !Object.hasOwn(draft, "private_debounce_text_enabled")
        && Object.hasOwn(draft, "private_debounce_enabled")) {
      draft.private_debounce_text_enabled = true;
    }
    if (draft && !Object.hasOwn(draft, "private_debounce_preset")) {
      draft.private_debounce_preset = inferDebouncePreset(draft);
    }
    if (draft && !Object.hasOwn(draft, "group_debounce_preset")
        && Object.hasOwn(draft, "group_debounce_enabled")) {
      draft.group_debounce_preset = inferGroupDebouncePreset(draft);
    }
  }

  /* 语义补话判断的只读就绪徽标：按当前草稿选项与后端探测状态即时反馈是否真正生效。 */
  function debounceSemanticStatusMeta(mode, statusPayload) {
    const resolved = ["off", "laya", "onnx"].includes(mode) ? mode : "off";
    const info = statusPayload?.private_debounce_semantic_status || {};
    if (resolved === "laya") {
      const laya = info.laya || {};
      if (laya.ready === true) {
        const detail = [laya.mode, laya.model].filter(Boolean).join(" · ");
        return {
          tone: "ok", iconName: "check-circle-2",
          text: detail ? `Laya 已就绪（${detail}）` : "Laya 已就绪",
        };
      }
      const layaReasons = {
        disabled: "Laya 尚未启用（当前回退纯计时，请先在「模型与连接 → Laya」开启）",
        endpoint_missing: "Laya 服务地址未填写（当前回退纯计时）",
        package_missing: "本机未安装 Laya 依赖（当前回退纯计时）",
        gpu_unavailable: "当前 PyTorch 不支持 CUDA，本地 Laya 未就绪（当前回退纯计时）",
        model_missing: "本地 Laya 模型权重尚未就绪（当前回退纯计时）",
      };
      return {
        tone: "warn", iconName: "triangle-alert",
        text: layaReasons[laya.reason] || "Laya 尚未就绪（当前回退纯计时）",
      };
    }
    if (resolved === "onnx") {
      const onnx = info.onnx || {};
      if (onnx.ready === true) {
        return {tone: "ok", iconName: "check-circle-2", text: "本地 ONNX 模型已就绪"};
      }
      if (onnx.reason === "loading") {
        return {tone: "muted", iconName: "loader-circle", text: "本地 ONNX 模型正在加载，就绪前按计时等待"};
      }
      const onnxReasons = {
        model_dir_missing: "未配置本地 ONNX 目录（当前未生效，回退纯计时）",
        dependencies_missing: "缺少 onnxruntime 或 tokenizers 依赖（当前未生效，回退纯计时）",
        model_files_missing: "ONNX 目录缺少 model.onnx 或 tokenizer.json（当前未生效，回退纯计时）",
        config_invalid: "本地 ONNX 配置路径或参数无效（当前未生效，回退纯计时）",
        load_failed: "本地 ONNX 模型加载失败（当前未生效，回退纯计时）",
      };
      return {
        tone: "warn", iconName: "triangle-alert",
        text: onnxReasons[onnx.reason] || "未配置本地 ONNX 目录/依赖（当前未生效，回退纯计时）",
      };
    }
    return {tone: "muted", iconName: "clock-3", text: "仅按上方最短 / 最长静默时间等待"};
  }

  function debounceSemanticBadgeMarkup(mode, statusPayload) {
    const meta = debounceSemanticStatusMeta(mode, statusPayload);
    return `<span class="reply-debounce-badge is-${e(meta.tone)}" data-reply-debounce-badge data-tone="${e(meta.tone)}" role="status" aria-live="polite">`
      + `${icon(meta.iconName)}<span>${e(meta.text)}</span></span>`;
  }

  /* 纯图片防抖模式的实时状态徽标：按当前选项与独立等待时长说明限时等待或无限挂起行为。 */
  function debounceImageModeStatusMeta(mode, draft) {
    const resolved = mode === "infinite" ? "infinite" : "timed";
    if (resolved === "infinite") {
      const rawTtl = Number(draft?.private_debounce_image_hold_ttl_minutes);
      const ttlMin = Number.isFinite(rawTtl) && rawTtl >= 0 ? Math.round(rawTtl) : 15;
      const ttlText = ttlMin === 0 ? "永不过期" : `超过 ${ttlMin} 分钟自动清理过期暂存`;
      return {
        tone: "ok",
        iconName: "infinity",
        text: `无限图片防抖：普通静态图持续暂存，等你补发文字、语音、引用或合并转发，或凑满 8 张时自动送入对话（${ttlText}）；表情包、贴纸与 GIF 动图立即直通，撤回或会话重置自动清空暂存。`,
      };
    }
    const rawWait = Number(draft?.private_debounce_image_wait_ms);
    const waitMs = Number.isFinite(rawWait) && rawWait > 0 ? rawWait : 1800;
    return {
      tone: "muted",
      iconName: "clock-3",
      text: `限时等待：纯静态图独立等待 ${formatSecondsText(waitMs)} 秒（${waitMs} 毫秒），超时后送入对话，期间补发文字或语音立即合并；表情包、贴纸与 GIF 动图直接放行，凑满 8 张自动触发。`,
    };
  }

  function debounceImageModeBadgeMarkup(mode, draft) {
    const meta = debounceImageModeStatusMeta(mode, draft);
    return `<span class="reply-debounce-badge is-${e(meta.tone)}" data-reply-debounce-image-badge data-tone="${e(meta.tone)}" role="status" aria-live="polite">`
      + `${icon(meta.iconName)}<span>${e(meta.text)}</span></span>`;
  }

  /* 日常对话防单调节奏引擎的只读就绪徽标：按当前选项反馈 Laya JEV、任务路由或纯规则状态。 */
  function passiveCadenceStatusMeta(engine, statusPayload) {
    const resolved = ["auto_jev", "llm", "rules_only"].includes(engine) ? engine : "auto_jev";
    const info = statusPayload?.passive_cadence_status || {};
    const laya = info.laya || statusPayload?.private_debounce_semantic_status?.laya || {};
    if (resolved === "auto_jev") {
      if (laya.ready === true) {
        const detail = [laya.mode, laya.model].filter(Boolean).join(" · ");
        return {
          tone: "ok", iconName: "check-circle-2",
          text: detail
            ? `Laya JEV 已就绪（${detail}），命中连击时启用姿态辅助`
            : "Laya JEV 已就绪，命中连击时启用姿态辅助",
        };
      }
      return {
        tone: "muted", iconName: "shield-check",
        text: "Laya 尚未启用或未就绪，已静默回退 0ms 本地规则（绝不静默消耗付费模型）",
      };
    }
    if (resolved === "llm") {
      const llm = info.llm || {};
      if (llm.ready === true && llm.task_label) {
        return {
          tone: "ok", iconName: "sparkles",
          text: `复用「模型与连接 → 任务路由 · ${llm.task_label}」辅助判断聊天姿态`,
        };
      }
      return {
        tone: "muted", iconName: "sparkles",
        text: "复用「模型与连接 → 任务路由」中的轻量任务模型；不可用时自动回退本地规则",
      };
    }
    return {tone: "muted", iconName: "zap", text: "全程仅使用 0ms 本地连击规则检测，不调用任何外部模型"};
  }

  function passiveCadenceBadgeMarkup(engine, statusPayload) {
    const meta = passiveCadenceStatusMeta(engine, statusPayload);
    return `<span class="reply-debounce-badge is-${e(meta.tone)}" data-reply-cadence-badge data-tone="${e(meta.tone)}" role="status" aria-live="polite">`
      + `${icon(meta.iconName)}<span>${e(meta.text)}</span></span>`;
  }

  /* 读取由工作台负责；这里只订阅它的结果，用来渲染预览与保存摘要。 */
  function adopt(status) {
    const previousToken = state.status?.edit_token;
    /* ``rules_enabled`` is a compatibility value returned by older snapshots.
       The control is gone from this page, and the backend treats it as always
       on; normalize the workbench copy too so a stale false cannot look like a
       meaningful draft difference. */
    if (status?.settings && Object.hasOwn(status.settings, "rules_enabled")) {
      status.settings.rules_enabled = true;
      if (instance?.state?.draft) instance.state.draft.rules_enabled = true;
      if (instance?.state?.base) instance.state.base.rules_enabled = true;
    }
    if (status?.settings) {
      const targetDraft = instance?.state?.draft || status.settings;
      if (!Object.hasOwn(status.settings, "private_debounce_text_enabled")
          && Object.hasOwn(status.settings, "private_debounce_enabled")) {
        if (instance?.state?.draft) instance.state.draft.private_debounce_text_enabled = true;
        if (instance?.state?.base) instance.state.base.private_debounce_text_enabled = true;
      }
      const inferred = inferDebouncePreset(targetDraft);
      if (!Object.hasOwn(status.settings, "private_debounce_preset")) {
        if (instance?.state?.draft) instance.state.draft.private_debounce_preset = inferred;
        if (instance?.state?.base) instance.state.base.private_debounce_preset = inferred;
      } else {
        const savedPreset = status.settings.private_debounce_preset;
        const savedCfg = DEBOUNCE_PRESETS[savedPreset];
        if (savedCfg && savedCfg.min_ms != null && inferred !== savedPreset) {
          status.settings.private_debounce_preset = "custom";
          if (instance?.state?.draft && instance.state.draft.private_debounce_preset === savedPreset) {
            instance.state.draft.private_debounce_preset = "custom";
          }
          if (instance?.state?.base) instance.state.base.private_debounce_preset = "custom";
        }
      }
      if (Object.hasOwn(status.settings, "group_debounce_enabled")) {
        const inferredGroup = inferGroupDebouncePreset(targetDraft);
        if (!Object.hasOwn(status.settings, "group_debounce_preset")) {
          if (instance?.state?.draft) instance.state.draft.group_debounce_preset = inferredGroup;
          if (instance?.state?.base) instance.state.base.group_debounce_preset = inferredGroup;
        } else {
          const savedGroupPreset = status.settings.group_debounce_preset;
          if (savedGroupPreset !== "off" && savedGroupPreset !== "custom"
              && status.settings.group_debounce_enabled === true
              && inferredGroup !== savedGroupPreset) {
            status.settings.group_debounce_preset = "custom";
            if (instance?.state?.draft && instance.state.draft.group_debounce_preset === savedGroupPreset) {
              instance.state.draft.group_debounce_preset = "custom";
            }
            if (instance?.state?.base) instance.state.base.group_debounce_preset = "custom";
          }
        }
      }
    }
    const product = window.CompanionProduct;
    state.status = status && product.selection && !product.selection()?.target_id
      ? {...status, recent:[], participation_recent:[]} : status || null;
    notifyStatus();
    if (!status) return;
    /* The expression workspace (segmentation, voice, reactions, platform and
       group expression) is a configuration + preview surface.  It has no
       diagnostics slot; skip the fetch entirely so private-chat diagnostics
       never leak into those pages or add another request. */
    if (!root?.dataset?.expressionModule) renderDiagnostics();
    if (root?.dataset?.expressionModule) setExpressionModule(root.dataset.expressionModule);
    /* 预览用的草稿设置取自工作台当前草稿，保证「预览当前草稿」名副其实。 */
    if (!root?.querySelector('[data-reply-part-input="example"]')) renderPreview();
    if (previousToken !== status.edit_token) schedulePreview(220);
    if(initialSection&&selectSection(initialSection,{scroll:false}))initialSection=null;
  }

  function draftSettings() {
    return instance?.state?.draft || state.status?.settings || null;
  }

  function notifyStatus() {
    if (typeof statusListener !== "function") return;
    statusListener(state.status ? {...state.status, settings: draftSettings()} : null);
  }

  const ruleModeLabel = mode => ({words: "词列表", regex: "正则表达式",
    sentences: "按句子", paragraphs: "按段落"}[mode] || "未知规则");

  function spacingLabel(settings) {
    if (settings.part_gap_mode === "random") {
      return `随机 ${Number(settings.part_gap_min_ms || 0) / 1000}–${Number(settings.part_gap_max_ms || 0) / 1000} 秒`;
    }
    if (settings.part_gap_mode === "log") {
      return `按文本长度调节 · 基数 ${Number(settings.part_gap_log_base || 2.1)}`;
    }
    const ms = Number(settings.part_gap_ms || 0);
    if (ms === 0) return "按模型输出速度直发（0 毫秒零人为停顿）";
    return `固定 ${ms / 1000} 秒`;
  }

  function splitPathLabel(settings) {
    if (!settings.enabled) return "分段总开关关闭，按单条回复发送";
    const path = [];
    if (settings.llm_controlled) path.push("模型边界");
    path.push("规则补充");
    return path.join(" + ");
  }

  function positionTarget(mode, index, count) {
    return mode === "each" || (mode === "first" && index === 0)
      || (mode === "last" && index === count - 1);
  }

  function positionLabel(mode) {
    return ({first: "跟随第一段", last: "跟随末段", each: "每一段"})[mode] || "未知位置";
  }

  function moveComponents(items, kind, position) {
    const selected = items.filter(item => item === kind);
    if (!selected.length || position === "request") return [...items];
    const remaining = items.filter(item => item !== kind);
    const textIndex = remaining.indexOf("text");
    const insertion = position === "before" ? Math.max(0, textIndex)
      : position === "after" && textIndex >= 0 ? textIndex + 1
        : remaining.length;
    return [...remaining.slice(0, insertion), ...selected, ...remaining.slice(insertion)];
  }

  function previewComponentOrder(items, {index, p, count}) {
    let result = items.filter(item => item !== "image");
    const voicePosition = state.previewPositions.voice;
    result = moveComponents(result, "voice", voicePosition);

    const imageCount = Number.isInteger(p.image_count) ? p.image_count : 0;
    if (!imageCount) return result;
    const imageMode = state.previewPositions.image;
    const imageIndex = imageMode === "first" ? 0 : count - 1;
    if (index !== imageIndex) return result;
    const imagePosition = imageMode === "before" ? "before"
      : imageMode === "after" ? "after"
        : p.image_position === "before_text" ? "before" : "after";
    const remaining = result;
    const textIndex = remaining.indexOf("text");
    const insertion = imagePosition === "before" ? Math.max(0, textIndex)
      : textIndex >= 0 ? textIndex + 1 : remaining.length;
    return [...remaining.slice(0, insertion), ...Array(imageCount).fill("image"),
      ...remaining.slice(insertion)];
  }

  function previewOrderedKinds(declared, present) {
    const kinds = [...new Set(present)].filter(Boolean);
    if (Array.isArray(declared) && declared.length) {
      const defaults = ["voice", "at", "text", "face", "image"];
      const rank = [...declared, ...defaults.filter(kind => !declared.includes(kind))];
      return rank.filter(kind => kinds.includes(kind));
    }
    const ordered = kinds.filter(kind => kind !== "at" && kind !== "face");
    if (kinds.includes("at")) {
      const textIndex = ordered.indexOf("text");
      ordered.splice(textIndex >= 0 ? textIndex : 0, 0, "at");
    }
    if (kinds.includes("face")) ordered.push("face");
    return ordered;
  }
  function previewSummaryMarkup(p, settings) {
    const quote = p.quote || {};
    const quoteEnabled = quote.enabled ?? settings.reply_quote_enabled;
    const quoteGroupEnabled = quote.group_enabled ?? settings.reply_quote_group_enabled;
    const quoteFirstOnly = quote.first_part_only ?? settings.reply_quote_first_part_only;
    const mentionSpeaker = quote.mention_speaker ?? settings.reply_mention_speaker_enabled;
    const imageCount = Number.isInteger(p.image_count) ? p.image_count : 0;
    const imageMode = state.previewPositions.image;
    const imageTarget = imageMode === "first" ? "首段" : imageMode === "last" ? "末段" : "末段";
    const imageSide = imageMode === "before" ? "文字前" : imageMode === "after" ? "文字后"
      : p.image_position === "before_text" ? "文字前" : "文字后";
    const voiceLabel = ({before: "文字前", request: "按请求插入", after: "文字后", last: "所有组件后"})
      [state.previewPositions.voice] || "未知位置";
    const session = state.previewSession === "group" ? "群聊" : "私聊";
    const quotePolicy = !quoteEnabled ? "引用关闭"
      : session === "group" && quoteGroupEnabled
        ? `引用：${quoteFirstOnly ? "首段" : "每段"}`
        : "引用：私聊不发送";
    const mentionPolicy = !mentionSpeaker ? "不添加 @"
      : session === "group" ? `@：${positionLabel(state.previewPositions.mention)}` : "@：私聊不发送";
    const componentPolicy = [
      `预览会话：${session}`,
      `图片：${imageCount ? `${imageCount} 张 · ` : "无样本 · "}${imageTarget}${imageSide}`,
      `语音位置：${p.voice?.enabled ? voiceLabel : `未启用 · ${voiceLabel}`}`,
      quotePolicy,
      mentionPolicy,
      `平台表情：${positionLabel(state.previewPositions.reaction)}`,
      `表情包/附件：${state.previewPositions.media === "single" ? "独立消息" : positionLabel(state.previewPositions.media)}`,
    ].join(" · ");
    return `<dl class="reply-preview-summary">`
      + `<div><dt>预览结果</dt><dd>${p.count} 条消息 · ${p.characters} 字</dd></div>`
      + `<div><dt>分段路径</dt><dd>${e(splitPathLabel(settings))}</dd></div>`
      + `<div><dt>接收与节奏</dt><dd>${settings.streaming ? (settings.streaming_mode === "incremental" ? "边生成边分段发送" : "收齐后分段发送") : "完整响应"} · ${e(spacingLabel(settings))}</dd></div>`
      + `<div><dt>组件挂载 · 预览模拟</dt><dd>${e(componentPolicy)} · 间隔 ${Number(p.planned_spacing_ms || 0) / 1000} 秒</dd></div>`
      + `</dl>`;
  }

  /* 分段效果预览本身就是「分段示意」：用 QQ 气泡把文段、引用、@、语音和图片/表情包的位置画出来。 */
  function qqPreviewMarkup(p, settings = {}) {
    const count = Array.isArray(p.parts) ? p.parts.length : 0;
    if (!count) return "";
    const quote = p.quote || {};
    const quoteEnabled = quote.enabled ?? settings.reply_quote_enabled;
    const quoteGroup = quote.group_enabled ?? settings.reply_quote_group_enabled;
    const quoteFirst = quote.first_part_only ?? settings.reply_quote_first_part_only;
    const mentionEnabled = quote.mention_speaker ?? settings.reply_mention_speaker_enabled;
    const mentionText = `@${state.previewSession === "group" ? "本轮发言者" : "对方"}`;
    const voice = p.voice?.enabled && p.components?.[0]?.speech;
    const images = Number.isInteger(p.image_count) ? p.image_count : 0;
    const voiceLabel = ({before: "文字前", request: "按请求插入", after: "文字后", last: "所有组件后"})[state.previewPositions.voice] || "所有组件后";
    const quoteText = `<div class="qq-quote"><span class="qq-quote-tag">引用</span><p>本轮触发消息</p></div>`;
    const quoteApplies = state.previewSession === "group" && quoteEnabled && quoteGroup;
    const rows = p.parts.map((text, index) => {
      const at = mentionEnabled && state.previewSession === "group"
        && positionTarget(state.previewPositions.mention, index, count);
      return `<div class="qq-row"><div class="qq-bubble"><p>${at ? `<span class="qq-at">${e(mentionText)}</span> ` : ""}${e(text)}</p></div><span class="qq-avatar" aria-hidden="true">澄</span></div>`;
    }).join("");
    const media = (voice || images)
      ? `<div class="qq-row"><div class="qq-media">${voice ? `<span class="qq-voice"><i class="qq-wave" aria-hidden="true"></i>语音</span>` : ""}${images ? `<span class="qq-sticker" aria-hidden="true">🖼️</span>` : ""}</div><span class="qq-avatar" aria-hidden="true">澄</span></div>` : "";
    const legend = [
      quoteApplies ? `<span><b>引用</b>${quoteFirst ? "第 1 条" : "每一条"}</span>` : "",
      mentionEnabled ? `<span><b>@</b>${positionLabel(state.previewPositions.mention)}</span>` : "",
      voice ? `<span><b>语音</b>${e(voiceLabel)}</span>` : "",
      images ? `<span><b>图片 / 表情包</b>${state.previewPositions.media === "single" ? "单独一条" : positionLabel(state.previewPositions.media)}</span>` : "",
    ].filter(Boolean).join("");
    return `<div class="reply-preview-chat" aria-label="QQ 消息效果预览">`
      + `<header><strong>消息效果</strong><span>QQ 气泡 · 预览模拟</span></header>`
      + `<div class="qq-chat">${quoteApplies ? quoteText : ""}${rows}${media}`
      + (legend ? `<div class="qq-legend">${legend}</div>` : "")
      + `</div></div>`;
  }
  function previewMarkup(p, settings = draftSettings() || {}) {
    const labels = {text: "文字", image: "图片", voice: "语音"};
    const componentBadges = items => items.map(kind => labels[kind]
      ? `<span class="reply-preview-component-tag is-${e(kind)}">${labels[kind]}</span>` : "").join("")
      || `<span class="reply-preview-component-empty">无组件</span>`;
    const planRow = (title, items, note = "") => `<div class="reply-preview-component-row">`
      + `<small>${title}</small><div class="reply-preview-component-tags">${componentBadges(items)}`
      + (note ? `<span class="reply-preview-component-note">${e(note)}</span>` : "")
      + `</div></div>`;
    const quote = p.quote || {};
    const quoteEnabled = quote.enabled ?? settings.reply_quote_enabled;
    const quoteFirstOnly = quote.first_part_only ?? settings.reply_quote_first_part_only;
    const quoteGroupEnabled = quote.group_enabled ?? settings.reply_quote_group_enabled;
    const quoteSkipChars = quote.skip_chars ?? settings.reply_quote_skip_chars ?? 0;
    const mentionSpeaker = quote.mention_speaker ?? settings.reply_mention_speaker_enabled;
    const imageCount = Number.isInteger(p.image_count) ? p.image_count : 0;
    const faceOrder = Array.isArray(p.component_order) && p.component_order.includes("face");
    return previewSummaryMarkup(p, settings) + qqPreviewMarkup(p, settings)
      + `<div class="reply-preview-list" aria-label="分段结果">`
      + p.parts.map((text, index) => {
        const c = p.components[index];
        const partCount = p.parts.length;
        const quoteAvailable = state.previewSession === "group" && quoteEnabled && quoteGroupEnabled
          && (!quoteSkipChars || Array.from(text.replace(/\s/g, "")).length > quoteSkipChars);
        const quoteApplies = quoteAvailable && (!quoteFirstOnly || index === 0);
        const mentionApplies = state.previewSession === "group" && mentionSpeaker
          && positionTarget(state.previewPositions.mention, index, partCount);
        const reactionApplies = faceOrder && positionTarget(state.previewPositions.reaction, index, partCount);
        const imageMode = state.previewPositions.image;
        const imageTargetIndex = imageMode === "first" ? 0 : partCount - 1;
        const partImages = index === imageTargetIndex ? imageCount : 0;
        const mediaMode = state.previewPositions.media;
        const mediaTargetIndex = mediaMode === "first" ? 0 : partCount - 1;
        const mediaApplies = mediaMode !== "single" && index === mediaTargetIndex;
        const imageSide = imageMode === "before" ? "文字前" : imageMode === "after" ? "文字后"
          : p.image_position === "before_text" ? "文字前" : "文字后";
        const voiceLabel = ({before: "文字前", request: "按请求插入", after: "文字后", last: "所有组件后"})
          [state.previewPositions.voice] || "未知位置";
        const protectedUrl = state.previewProtection
          ? (text.match(/https?:\/\/[^\s<>]+/g) || []).find(url => p.parts.some(part => part.includes(url)))
          : "";
        const successOrder = previewComponentOrder(c.success_order, {index, p, count: partCount});
        const fallbackOrder = previewComponentOrder(c.fallback_order, {index, p, count: partCount});
        const baseOrder = p.voice?.enabled && c.speech ? successOrder : fallbackOrder;
        const quoteUnavailable = quoteEnabled && !quoteApplies
          && (!quoteGroupEnabled || state.previewSession !== "group");
        const mentionUnavailable = mentionSpeaker && !mentionApplies && state.previewSession !== "group";
        const voiceUnavailable = !p.voice?.enabled;
        const present = [...baseOrder];
        if (partImages && !present.includes("image")) present.push("image");
        if ((mentionApplies || mentionUnavailable) && !present.includes("at")) present.push("at");
        if (reactionApplies && !present.includes("face")) present.push("face");
        if (voiceUnavailable && !present.includes("voice")) {
          const textIndex = present.indexOf("text");
          if (state.previewPositions.voice === "before") present.splice(textIndex >= 0 ? textIndex : 0, 0, "voice");
          else if (state.previewPositions.voice === "after") present.splice(textIndex >= 0 ? textIndex + 1 : present.length, 0, "voice");
          else present.push("voice");
        }
        const orderedKinds = previewOrderedKinds(p.component_order, present);
        const placementTags = {
          text: () => `<span class="reply-preview-position-tag is-text">文字</span>`,
          voice: () => `<span class="reply-preview-position-tag is-voice${voiceUnavailable ? " is-unavailable" : ""}">语音 · ${voiceUnavailable ? "未启用 · " : ""}${e(voiceLabel)}</span>`,
          image: () => `<span class="reply-preview-position-tag is-image">${partImages} 张图片 · ${imageSide}</span>`,
          at: () => `<span class="reply-preview-position-tag is-mention${mentionUnavailable ? " is-unavailable" : ""}">@ · ${mentionUnavailable ? "私聊不发送" : e(positionLabel(state.previewPositions.mention))}</span>`,
          face: () => `<span class="reply-preview-position-tag is-reaction">平台表情 · ${e(positionLabel(state.previewPositions.reaction))}</span>`,
        };
        const sequence = [];
        if (quoteApplies) sequence.push(`<span class="reply-preview-position-tag is-quote">${quoteFirstOnly ? "引用 · 固定第一段" : "引用 · 每一段"}</span>`);
        else if (quoteUnavailable) sequence.push(`<span class="reply-preview-position-tag is-quote is-unavailable">引用 · ${quoteGroupEnabled ? "私聊不发送" : "群聊关闭"}</span>`);
        sequence.push(...orderedKinds.map(kind => placementTags[kind]?.()).filter(Boolean));
        if (mediaApplies) sequence.push(`<span class="reply-preview-position-tag is-media">表情包/附件 · ${e(positionLabel(mediaMode))}</span>`);
        const sequenceMarkup = sequence.length
          ? `<div class="reply-preview-placements is-sequence" aria-label="发送顺序">${sequence.join('<span class="reply-preview-position-arrow" aria-hidden="true">→</span>')}</div>` : "";
        const protectionMarkup = protectedUrl
          ? `<div class="reply-preview-placements is-protection-note" aria-label="保护提示"><span class="reply-preview-position-tag is-protection">网址保护 · 链接整段保留</span></div>` : "";
        const placementMarkup = sequenceMarkup + protectionMarkup;
        return `<article class="reply-preview-part">`
          + `<header><strong>第 ${index + 1} 条</strong><span>${Array.from(text).length} 字</span></header>`
          + `<pre>${e(text)}</pre>`
          + placementMarkup
          + `<div class="reply-preview-component-plan">`
          + (p.voice?.enabled && c.speech
            ? planRow("朗读成功", successOrder, c.text_hidden ? "文字由语音替代" : "")
              + planRow("未触发或合成失败", fallbackOrder)
            : planRow("发送组件", fallbackOrder))
          + (partImages && c.text_hidden ? `<p class="reply-preview-component-context">无语音时：文字 + 图片</p>` : "")
          + `</div>`
          + (p.voice?.enabled && c.speech
            ? `<details class="reply-preview-speech"><summary>查看候选朗读文本</summary><pre>${e(c.speech)}</pre></details>` : "")
          + `</article>`;
      }).join("") + `</div>`
      + (state.previewPositions.media === "single"
        ? `<div class="reply-preview-independent-component"><span class="reply-preview-position-tag is-media">表情包/附件</span><span>分段回复后单独发送 · 预览模拟</span></div>` : "")
      + (p.voice.enabled ? `<p class="reply-preview-meta">TTS 扩展：${e(p.voice.provider_id || "跟随 AstrBot")}</p>` : "")
      + `<details class="reply-preview-instructions"><summary>查看呈现提示预览</summary>`
      + `<p class="reply-preview-meta">仅展示当前呈现设置的附加提示，不是某一轮对话的完整模型请求。</p><pre>`
      + e([p.instruction, p.voice.instruction].filter(Boolean).join("\n\n") || "无附加提示词")
      + `</pre></details>`;
  }

  function previewFailureMarkup(message) {
    return `<div class="reply-preview-error" role="alert"><strong>预览失败</strong>`
      + `<p>${e(message)}</p></div>`;
  }

  let previewModalCloseTimer = null;
  function previewModalCanAnimate(node) {
    return Boolean(
      node
      && typeof requestAnimationFrame === "function"
      && typeof window.getComputedStyle === "function"
      && !document.body?.classList?.contains("reduce-motion")
      && document.documentElement?.dataset?.motion !== "off"
      && !window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
    );
  }
  function openPreviewModal() {
    const wasClosing = Boolean(previewModalCloseTimer);
    clearTimeout(previewModalCloseTimer);
    previewModalCloseTimer = null;
    const wasOpen = state.previewConfigOpen;
    state.previewConfigOpen = true;
    renderPreview({animateModalEnter: !wasOpen || wasClosing});
    root?.querySelector?.('[data-reply-action="preview-modal-close"]')?.focus?.();
  }
  function closePreviewModal() {
    if (!state.previewConfigOpen || previewModalCloseTimer) return;
    const modal = root?.querySelector?.("[data-reply-preview-modal]");
    const myVersion = version;
    const finish = () => {
      previewModalCloseTimer = null;
      if (!live(myVersion)) return;
      state.previewConfigOpen = false;
      renderPreview();
      if (root?.isConnected) root.querySelector?.('[data-reply-action="preview-config"]')?.focus?.({preventScroll: true});
    };
    if (!previewModalCanAnimate(modal) || modal.hidden) {
      finish();
      return;
    }
    if (modal.contains?.(document.activeElement)) document.activeElement?.blur?.();
    modal.setAttribute?.("inert", "");
    modal.classList.remove("is-open");
    modal.classList.add("is-closing");
    const delay = document.documentElement?.dataset?.motion === "low" ? 110 : 185;
    previewModalCloseTimer = setTimeout(finish, delay);
  }
  function onKeyDown(event) {
    if (event.key === "Escape" && state.previewConfigOpen) {
      event.preventDefault?.();
      closePreviewModal();
    }
  }
  function previewModalMarkup(animateEnter = false) {
    const option = (key, name, value, options) => `<label class="reply-preview-option"><span>${name}</span><select data-reply-preview-option="${key}">${options.map(([optionKey, label]) => `<option value="${optionKey}"${value === optionKey ? " selected" : ""}>${label}</option>`).join("")}</select></label>`;
    const openClass = state.previewConfigOpen && !animateEnter ? " is-open" : "";
    return `<div class="reply-preview-modal${openClass}" data-reply-preview-modal${state.previewConfigOpen ? "" : " hidden"} role="dialog" aria-modal="true" aria-labelledby="reply-preview-modal-title">`
      + `<div class="reply-preview-modal-scrim" data-reply-action="preview-modal-close"></div><div class="reply-preview-modal-card">`
      + `<header><h3 id="reply-preview-modal-title">预览配置</h3><button type="button" class="icon-button" data-reply-action="preview-modal-close" aria-label="关闭预览配置">${icon("x")}</button></header>`
      + `<div class="reply-preview-modal-body"><fieldset><legend>示例预设</legend><div class="reply-preview-modal-segmented">${["simple","complex","custom"].map(key => `<button type="button" class="${state.examplePreset === key ? "is-selected" : ""}" data-reply-example="${key}">${key === "simple" ? "简单示例" : key === "complex" ? "复杂示例" : "自定义"}</button>`).join("")}</div></fieldset>`
      + `<fieldset><legend>预览会话</legend><div class="reply-preview-modal-segmented"><button type="button" class="${state.previewSession === "private" ? "is-selected" : ""}" data-reply-preview-session="private">私聊</button><button type="button" class="${state.previewSession === "group" ? "is-selected" : ""}" data-reply-preview-session="group">群聊</button></div></fieldset>`
      + `<fieldset><legend>组件位置策略</legend>${option("voice","语音位置",state.previewPositions.voice,[["before","文字前"],["request","按请求插入"],["after","文字后"],["last","所有组件后"]])}${option("image","图片位置",state.previewPositions.image,[["first","跟随首段"],["last","跟随末段"],["before","文字前"],["after","文字后"]])}${option("mention","@ 位置",state.previewPositions.mention,[["first","跟随第一段"],["last","跟随末段"],["each","每一段"]])}${option("reaction","平台表情位置",state.previewPositions.reaction,[["first","跟随第一段"],["last","跟随末段"],["each","每一段"]])}${option("media","表情包与附件位置",state.previewPositions.media,[["single","单独一条"],["first","跟随首段"],["last","跟随末段"]])}</fieldset><small class="reply-preview-modal-note">位置选项只影响预览模拟；V2 独立任务使用已保存的设置，普通聊天使用 AstrBot 设置。</small>`
      + `<p class="reply-preview-modal-lock">${icon("lock-keyhole")} 引用位置由回复分段设置决定</p><label class="reply-preview-modal-switch"><input type="checkbox" data-reply-preview-protection ${state.previewProtection ? "checked" : ""}><span>高亮保护范围</span></label>`
      + `</div></div></div>`;
  }
  function renderPreview({animateModalEnter = false} = {}) {
    const host = anchor("preview");
    if (!host) return;
    if (!previewEnabled()) {
      host.hidden = true;
      return;
    }
    host.hidden = false;
    const locked = state.loading || state.denied || !state.status;
    const module = root?.dataset?.expressionModule || "expression-text";
    const title = module === "expression-voice" ? "朗读位置预览" : module === "expression-platform" ? "组件顺序预览" : "分段效果预览";
    const shouldAnimateEnter = animateModalEnter && state.previewConfigOpen
      && typeof requestAnimationFrame === "function" && typeof window.getComputedStyle === "function";
    host.innerHTML = `<section class="reply-preview" aria-labelledby="reply-preview-title">`
      + `<header class="reply-preview-head"><h3 id="reply-preview-title">${title}<span class="reply-preview-live">实时</span></h3><div class="reply-preview-head-actions"><button type="button" class="button small" data-reply-action="preview-config">${icon("sliders-horizontal")}预览配置</button><button type="button" class="button small" data-reply-action="preview" ${locked || state.busy ? "disabled" : ""}>立即预览</button></div></header>`
      + `<div class="reply-preview-state-grid"><article class="reply-preview-state${state.busy ? " is-active" : ""}"><strong>${icon("loader-circle")}计算中</strong></article><article class="reply-preview-state${state.preview && !state.previewError && !state.busy ? " is-active is-ok" : ""}"><strong>${icon("check-circle-2")}已更新</strong></article><article class="reply-preview-state${state.previewError ? " is-active is-error" : ""}"><strong>${icon("triangle-alert")}预览失败</strong></article></div>`
      + `<div class="reply-preview-grid"><div class="reply-preview-inputs">`
      + `<div class="reply-preview-examples" aria-label="示例正文">`
      + `<button type="button" class="button${state.examplePreset === "simple" ? " is-selected" : ""}" data-reply-example="simple" aria-pressed="${state.examplePreset === "simple"}">简单示例</button>`
      + `<button type="button" class="button${state.examplePreset === "complex" ? " is-selected" : ""}" data-reply-example="complex" aria-pressed="${state.examplePreset === "complex"}">复杂示例</button>`
      + `<button type="button" class="button${state.examplePreset === "marker" ? " is-selected" : ""}" data-reply-example="marker" aria-pressed="${state.examplePreset === "marker"}">模型边界示例</button></div>`
      + `<label class="reply-preview-label">测试正文<textarea data-reply-part-input="example" rows="7">${e(state.example)}</textarea></label>`
      + `<label class="reply-image-count">示例图片数<input data-reply-part-input="image-count" type="number" min="0" max="8" step="1" value="${e(state.imageCount)}"></label>`
      + `</div><div class="reply-preview-output-wrap">`
      + `<p class="reply-preview-status" id="reply-preview-status" role="status" aria-live="polite">${state.busy ? "正在计算预览…" : state.previewError ? e(state.previewError) : "等待预览"}</p>`
      + `<div id="reply-preview-result" class="reply-preview-result" aria-live="polite">`
      + (state.preview ? previewMarkup(state.preview) : '<p class="reply-muted">等待首次预览</p>')
      + `</div></div></div></section>${previewModalMarkup(shouldAnimateEnter)}`;
    if (shouldAnimateEnter) {
      const modal = host.querySelector?.("[data-reply-preview-modal]");
      if (modal) requestAnimationFrame(() => { if (state.previewConfigOpen && !previewModalCloseTimer) modal.classList?.add?.("is-open"); });
    }
  }

  function previewStatus(message) {
    const node = root?.querySelector("#reply-preview-status");
    if (node) node.textContent = message;
  }

  function previewResult(markup) {
    const node = root?.querySelector("#reply-preview-result");
    if (node) node.innerHTML = markup;
  }

  function previewBusy(busy) {
    const host = anchor("preview");
    if (!host) return;
    host.classList?.toggle?.("is-refreshing", busy);
    const button = host.querySelector?.('[data-reply-action="preview"]');
    if (button) button.disabled = busy || state.loading || state.denied || !state.status;
    const result = host.querySelector?.("#reply-preview-result");
    result?.setAttribute?.("aria-busy", String(busy));
  }

  function updateExampleButtons() {
    root?.querySelectorAll("[data-reply-example]")?.forEach(button => {
      const selected = button.dataset.replyExample === state.examplePreset;
      button.classList?.toggle?.("is-selected", selected);
      button.setAttribute?.("aria-pressed", String(selected));
    });
  }

  function schedulePreview(delay = 260) {
    clearTimeout(previewTimer);
    previewTimer = null;
    const ticket = ++previewTicket;
    if (!anchor("preview") || !previewEnabled()) return;
    state.busy = false;
    state.previewError = "";
    previewBusy(false);
    previewStatus("示例或设置已改变，正在更新预览…");
    /* 保留上一版结果，避免输入时整张卡闪空、尺寸跳动。新结果回来后再原位替换。 */
    if (!state.preview) previewResult('<p class="reply-muted">正在按当前窗口草稿计算。</p>');
    if (state.loading || state.denied || !state.status) return;
    previewTimer = setTimeout(() => {
      previewTimer = null;
      void preview(ticket);
    }, delay);
  }

  async function preview(ticket) {
    if (ticket === undefined) {
      clearTimeout(previewTimer);
      previewTimer = null;
      ticket = ++previewTicket;
    }
    if (!previewEnabled()) return;
    const pageTicket = version;
    if (state.loading || state.denied || !state.status) return;
    if (instance?.state?.pending) {
      if (ticket === previewTicket) state.busy = false;
      previewStatus("先核对上次未确认的保存结果，再预览。");
      previewResult('<p class="reply-muted">配置保存结果尚未确认。</p>');
      return;
    }
    const settings = draftSettings();
    if (!settings || !Number.isInteger(state.imageCount) || state.imageCount < 0 || state.imageCount > 8) {
      if (ticket === previewTicket) state.busy = false;
      state.previewError = errors.reply_preview_invalid;
      previewStatus(state.previewError);
      previewResult(state.preview ? previewMarkup(state.preview) + previewFailureMarkup(state.previewError) : previewFailureMarkup(state.previewError));
      return;
    }
    state.busy = true;
    state.previewError = "";
    previewBusy(true);
    previewStatus("正在使用 V2 当前窗口配置计算离线预览…");
    try {
      const p = await api("POST", route + "/preview",
        {settings: {...settings}, text: state.example, image_count: state.imageCount});
      if (!Array.isArray(p.parts) || !p.parts.length || p.parts.some(v => typeof v !== "string")
          || p.mode !== "offline_preview" || !p.voice || !Array.isArray(p.components)
          || p.components.length !== p.parts.length
          || p.components.some(c => !c || typeof c.speech !== "string"
            || [c.success_order, c.fallback_order].some(order => !Array.isArray(order)
              || order.some(k => !["text", "image", "voice"].includes(k))))) {
        throw error("invalid_response");
      }
      if (!live(pageTicket) || ticket !== previewTicket) return;
      state.preview = p;
      state.previewError = "";
      previewStatus("预览已更新，使用当前窗口的设置草稿；没有调用模型或发送消息。");
      previewResult(previewMarkup(p));
    } catch (problem) {
      if (!live(pageTicket) || ticket !== previewTicket) return;
      state.previewError = localized(problem, "预览失败，请重试。");
      previewStatus(state.previewError);
      previewResult(state.preview ? previewMarkup(state.preview) + previewFailureMarkup(state.previewError) : previewFailureMarkup(state.previewError));
    } finally {
      if (live(pageTicket) && ticket === previewTicket) {
        state.busy = false;
        previewBusy(false);
      }
    }
  }

  function syncDebounceWorkbenchBar() {
    if (typeof instance?.syncFieldState === "function") {
      instance.syncFieldState();
    }
    const settingsRoot = parts()?.settings || root;
    const isDirty = Boolean(instance?.dirty?.());
    const actions = settingsRoot?.querySelector?.(".wb-actions");
    if (actions) {
      const note = actions.querySelector?.(".wb-actions-note");
      if (note) note.textContent = isDirty ? "有未保存的改动" : "与已保存一致";
      const reset = actions.querySelector?.('[data-wb-action="reset"]');
      if (reset) reset.disabled = !isDirty;
      actions.classList?.toggle?.(
        "is-dirty",
        isDirty
          || Boolean(instance?.state?.stale)
          || Object.keys(instance?.state?.conflicts || {}).length > 0
          || Boolean(instance?.state?.busy),
      );
    }
    const countNode = settingsRoot?.querySelector?.('[data-wb-section-count="private_debounce"]');
    const container = instance?.state?.container;
    const draft = instance?.state?.draft;
    const base = instance?.state?.base;
    const group = container?.groups?.find?.(item => item.id === "private_debounce");
    if (countNode && group && draft && base) {
      const changed = group.fields.filter(name => draft[name] !== base[name]).length;
      const total = group.fields.filter(name => container.fields?.[name]).length;
      countNode.textContent = changed ? `${changed} 项已改` : `${total} 项`;
      countNode.closest?.("[data-wb-section]")?.classList?.toggle?.("has-changes", changed > 0);
    }
    const groupCountNode = settingsRoot?.querySelector?.('[data-wb-section-count="group_debounce"]');
    const groupSection = container?.groups?.find?.(item => item.id === "group_debounce");
    if (groupCountNode && groupSection && draft && base) {
      const changed = groupSection.fields.filter(name => draft[name] !== base[name]).length;
      const total = groupSection.fields.filter(name => container.fields?.[name]).length;
      groupCountNode.textContent = changed ? `${changed} 项已改` : `${total} 项`;
      groupCountNode.closest?.("[data-wb-section]")?.classList?.toggle?.("has-changes", changed > 0);
    }
  }

  function refreshDebounceOrderNote(scope) {
    const field = scope + "_debounce_enabled";
    const noteSlot = root?.querySelector?.(`[data-wb-field-note="${field}"]`)
      || root?.querySelector?.(`[data-wb-row="${field}"]`)?.querySelector?.("[data-wb-field-note]");
    if (noteSlot) {
      noteSlot.innerHTML = debounceOrderNoteMarkup(scope, instance?.state);
      hydrateLucide(noteSlot);
    }
  }

  function refreshDebounceImageModeBadge() {
    const noteSlot = root?.querySelector?.('[data-wb-field-note="private_debounce_image_mode"]')
      || root?.querySelector?.('[data-wb-row="private_debounce_image_mode"]')?.querySelector?.("[data-wb-field-note]");
    const draft = instance?.state?.draft || draftSettings();
    if (noteSlot && draft) {
      noteSlot.innerHTML = debounceImageModeBadgeMarkup(draft.private_debounce_image_mode, draft);
      hydrateLucide(noteSlot);
    }
  }

  function applyGroupDebouncePreset(presetKey) {
    if (syncingGroupDebouncePreset) return;
    const presetCfg = GROUP_DEBOUNCE_PRESETS[presetKey];
    const draft = instance?.state?.draft;
    if (!presetCfg || presetCfg.min_ms == null || !draft) {
      refreshDebounceOrderNote("group");
      return;
    }
    const updates = {
      group_debounce_min_ms: presetCfg.min_ms,
      group_debounce_max_ms: presetCfg.max_ms,
      group_debounce_total_ms: presetCfg.total_ms,
      group_burst_enabled: presetCfg.burst_enabled,
      group_burst_merge_scope: presetCfg.burst_merge_scope,
      group_burst_window_seconds: presetCfg.burst_window_seconds,
      group_burst_rate_threshold: presetCfg.burst_rate_threshold,
      group_burst_merge_seconds: presetCfg.burst_merge_seconds,
      group_burst_max_messages: presetCfg.burst_max_messages,
    };
    const base = instance?.state?.base;
    syncingGroupDebouncePreset = true;
    try {
      for (const [field, value] of Object.entries(updates)) {
        draft[field] = value;
        const control = root?.querySelector?.(`[data-wb-field="${field}"]`);
        if (control) {
          if (typeof value === "boolean") {
            control.checked = value;
            const toggle = control.closest?.(".wb-switch")?.querySelector?.(".wb-switch-state");
            if (toggle) toggle.textContent = value ? "已开启" : "已关闭";
          } else {
            control.value = String(value);
          }
          const row = control.closest?.(".wb-field") || root?.querySelector?.(`[data-wb-row="${field}"]`);
          if (row?.classList?.toggle && base) {
            row.classList.toggle("is-dirty", value !== base[field]);
          }
        }
      }
      refreshDebounceOrderNote("group");
      syncDebounceWorkbenchBar();
    } finally {
      syncingGroupDebouncePreset = false;
    }
  }

  function syncGroupDebouncePresetFromChild(changedField) {
    if (syncingGroupDebouncePreset) return;
    const draft = instance?.state?.draft;
    if (!draft) return;
    const currentPreset = draft.group_debounce_preset;
    const isChildEdit = GROUP_DEBOUNCE_CHILD_FIELDS.includes(changedField);
    const inferred = inferGroupDebouncePreset(draft);
    if (!isChildEdit || currentPreset === "custom" || currentPreset === inferred) {
      refreshDebounceOrderNote("group");
      return;
    }
    const base = instance?.state?.base;
    syncingGroupDebouncePreset = true;
    try {
      draft.group_debounce_preset = "custom";
      const presetSelect = root?.querySelector?.('[data-wb-field="group_debounce_preset"]');
      if (presetSelect) {
        presetSelect.value = "custom";
        const row = presetSelect.closest?.(".wb-field") || root?.querySelector?.('[data-wb-row="group_debounce_preset"]');
        if (row?.classList?.toggle && base) {
          row.classList.toggle("is-dirty", "custom" !== base.group_debounce_preset);
        }
        const presetNote = row?.querySelector?.("[data-wb-field-note]");
        if (presetNote) {
          presetNote.innerHTML = groupDebouncePresetBadgeMarkup("custom");
          hydrateLucide(presetNote);
        }
      }
      for (const field of [...GROUP_DEBOUNCE_BASE_FIELDS, "group_burst_enabled"]) {
        const fieldRow = root?.querySelector?.(`[data-wb-row="${field}"]`);
        if (fieldRow) {
          fieldRow.hidden = false;
          fieldRow.removeAttribute?.("hidden");
        }
      }
      if (draft.group_burst_enabled === true) {
        for (const field of GROUP_DEBOUNCE_BURST_DETAIL_FIELDS) {
          const fieldRow = root?.querySelector?.(`[data-wb-row="${field}"]`);
          if (fieldRow) {
            fieldRow.hidden = false;
            fieldRow.removeAttribute?.("hidden");
          }
        }
      }
      refreshDebounceOrderNote("group");
      syncDebounceWorkbenchBar();
    } finally {
      syncingGroupDebouncePreset = false;
    }
  }

  function applyDebouncePreset(presetKey) {
    if (syncingDebouncePreset) return;
    const presetCfg = DEBOUNCE_PRESETS[presetKey];
    const draft = instance?.state?.draft;
    if (!presetCfg || presetCfg.min_ms == null || !draft) return;
    const updates = {
      private_debounce_min_ms: presetCfg.min_ms,
      private_debounce_max_ms: presetCfg.max_ms,
      private_debounce_total_ms: presetCfg.total_ms,
      private_debounce_semantic_mode: presetCfg.semantic_mode,
    };
    const base = instance?.state?.base;
    syncingDebouncePreset = true;
    try {
      for (const [field, value] of Object.entries(updates)) {
        draft[field] = value;
        const control = root?.querySelector?.(`[data-wb-field="${field}"]`);
        if (control) {
          control.value = String(value);
          const row = control.closest?.(".wb-field") || root?.querySelector?.(`[data-wb-row="${field}"]`);
          if (row?.classList?.toggle && base) {
            row.classList.toggle("is-dirty", value !== base[field]);
          }
          if (field === "private_debounce_semantic_mode") {
            const semNote = row?.querySelector?.("[data-wb-field-note]");
            if (semNote) {
              semNote.innerHTML = debounceSemanticBadgeMarkup(value, instance?.state?.status || state.status);
              hydrateLucide(semNote);
            }
          }
        }
      }
      syncDebounceWorkbenchBar();
    } finally {
      syncingDebouncePreset = false;
    }
  }

  function syncDebouncePresetFromChild(changedField) {
    if (syncingDebouncePreset) return;
    const draft = instance?.state?.draft;
    if (!draft) return;
    const currentPreset = draft.private_debounce_preset;
    const isTimingEdit = DEBOUNCE_TIMING_FIELDS.includes(changedField);
    const presetCfg = DEBOUNCE_PRESETS[currentPreset];
    const mismatch = !presetCfg || presetCfg.min_ms == null
      ? false
      : (Number(draft.private_debounce_min_ms) !== presetCfg.min_ms
         || Number(draft.private_debounce_max_ms) !== presetCfg.max_ms
         || Number(draft.private_debounce_total_ms) !== presetCfg.total_ms
         || draft.private_debounce_semantic_mode !== presetCfg.semantic_mode);
    if (!isTimingEdit && !mismatch) return;
    if (currentPreset === "custom") return;
    const base = instance?.state?.base;
    syncingDebouncePreset = true;
    try {
      draft.private_debounce_preset = "custom";
      const presetSelect = root?.querySelector?.('[data-wb-field="private_debounce_preset"]');
      if (presetSelect) {
        presetSelect.value = "custom";
        const row = presetSelect.closest?.(".wb-field") || root?.querySelector?.('[data-wb-row="private_debounce_preset"]');
        if (row?.classList?.toggle && base) {
          row.classList.toggle("is-dirty", "custom" !== base.private_debounce_preset);
        }
        const presetNote = row?.querySelector?.("[data-wb-field-note]");
        if (presetNote) {
          presetNote.innerHTML = debouncePresetBadgeMarkup("custom");
          hydrateLucide(presetNote);
        }
      }
      if (draft.private_debounce_text_enabled !== false) {
        for (const timingField of DEBOUNCE_TIMING_FIELDS) {
          const timingRow = root?.querySelector?.(`[data-wb-row="${timingField}"]`);
          if (timingRow) {
            timingRow.hidden = false;
            timingRow.removeAttribute?.("hidden");
          }
        }
      }
      syncDebounceWorkbenchBar();
    } finally {
      syncingDebouncePreset = false;
    }
  }

  function onInput(event) {
    const el = event.target;
    const name = el?.dataset?.replyPartInput;
    if (name === "example") {
      state.example = el.value;
      state.examplePreset = "custom";
      updateExampleButtons();
      schedulePreview();
    } else if (name === "image-count") {
      state.imageCount = el.valueAsNumber;
      schedulePreview();
    } else if (el?.dataset?.replyPreviewOption) {
      state.previewPositions[el.dataset.replyPreviewOption] = el.value;
      renderPreview();
    } else if (el?.dataset?.replyPreviewSession) {
      state.previewSession = el.dataset.replyPreviewSession;
      renderPreview();
    } else if (el?.dataset?.replyPreviewProtection !== undefined) {
      state.previewProtection = Boolean(el.checked);
      renderPreview();
    } else if (el?.dataset?.wbField) {
      if (el.dataset.wbField === "private_debounce_preset") {
        applyDebouncePreset(el.value);
        refreshDebounceOrderNote("private");
      } else if (DEBOUNCE_CHILD_FIELDS.includes(el.dataset.wbField)) {
        syncDebouncePresetFromChild(el.dataset.wbField);
        refreshDebounceOrderNote("private");
      } else if (el.dataset.wbField === "private_debounce_enabled"
                 || el.dataset.wbField === "private_debounce_text_enabled") {
        refreshDebounceOrderNote("private");
      } else if (el.dataset.wbField === "private_debounce_image_mode"
                 || el.dataset.wbField === "private_debounce_image_wait_ms"
                 || el.dataset.wbField === "private_debounce_image_hold_ttl_minutes") {
        refreshDebounceImageModeBadge();
      } else if (el.dataset.wbField === "group_debounce_enabled") {
        const draft = instance?.state?.draft;
        if (draft && draft.group_debounce_enabled === true && draft.group_debounce_preset === "off") {
          draft.group_debounce_preset = "standard";
          applyGroupDebouncePreset("standard");
          const presetSelect = root?.querySelector?.('[data-wb-field="group_debounce_preset"]');
          if (presetSelect) presetSelect.value = "standard";
        }
        refreshDebounceOrderNote("group");
      } else if (el.dataset.wbField === "group_debounce_preset") {
        applyGroupDebouncePreset(el.value);
      } else if (GROUP_DEBOUNCE_CHILD_FIELDS.includes(el.dataset.wbField)) {
        syncGroupDebouncePresetFromChild(el.dataset.wbField);
      }
      schedulePreview();
      notifyStatus();
      renderVoiceHero();
      renderTextHero();
    }
  }

  function onClick(event) {
    if (window.CompanionExperiencePresets?.handleActionClick(event, {onRefresh: renderTextHero})) return;
    const debounceScope = event.target.closest("[data-reply-debounce-fix]")?.dataset.replyDebounceFix;
    if (debounceScope === "group" || debounceScope === "private") {
      const changes = debounceOrderFix(debounceScope, instance?.state);
      if (changes && instance.stageFields(changes)) {
        root?.querySelector?.(`[data-wb-field="${Object.keys(changes)[0]}"]`)?.focus?.({preventScroll: true});
        schedulePreview();
        notifyStatus();
      }
      return;
    }
    const example = event.target.closest("[data-reply-example]")?.dataset.replyExample;
    if (example === "custom") {
      state.examplePreset = "custom";
      updateExampleButtons();
      renderPreview();
      return;
    }
    if (example && examples[example]) {
      state.example = examples[example];
      state.examplePreset = example;
      const input = root?.querySelector('[data-reply-part-input="example"]');
      if (input) input.value = state.example;
      updateExampleButtons();
      schedulePreview();
      return;
    }
    const previewSession = event.target.closest("[data-reply-preview-session]")?.dataset.replyPreviewSession;
    if (previewSession) {
      state.previewSession = previewSession;
      renderPreview();
      return;
    }
    const previewAction = event.target.closest("[data-reply-action]")?.dataset.replyAction;
    const replyStyleBtn = event.target.closest("[data-reply-style-preset]");
    const replyStylePreset = replyStyleBtn?.dataset?.replyStylePreset;
    if (replyStylePreset) {
      void applyReplyStylePreset(replyStylePreset, replyStyleBtn);
      return;
    }
    const replyUndoBtn = event.target.closest('[data-preset-undo="reply"]');
    if (replyUndoBtn?.dataset?.presetUndo === "reply") {
      void window.CompanionPresetDiffUndo?.undoLast?.("reply");
      return;
    }
    const voicePresetBtn = event.target.closest("[data-voice-preset]");
    const voicePreset = voicePresetBtn?.dataset.voicePreset;
    if (voicePreset) {
      applyVoicePreset(voicePreset, voicePresetBtn);
      return;
    }
    const voiceJump = event.target.closest("[data-voice-jump]")?.dataset.voiceJump;
    if (voiceJump) {
      const target = root?.querySelector?.(`[data-wb-group="${voiceJump}"]`);
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      target?.scrollIntoView?.({behavior: reduced ? "instant" : "smooth", block: "start"});
      return;
    }
    const textJump = event.target.closest("[data-text-jump]")?.dataset.textJump;
    if (textJump) {
      const target = root?.querySelector?.(`[data-wb-group="${textJump}"]`);
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      target?.scrollIntoView?.({behavior: reduced ? "instant" : "smooth", block: "start"});
      return;
    }
    if (event.target.closest("[data-text-preview]")) {
      void preview();
      return;
    }
    if (previewAction === "preview-config") {
      openPreviewModal();
      return;
    }
    if (previewAction === "preview-modal-close") {
      closePreviewModal();
      return;
    }
    const target = event.target.closest("[data-wb-word-add], [data-wb-word-remove], [data-wb-replacement-add], [data-wb-replacement-remove], [data-wb-order-start], [data-wb-order-move], [data-wb-order-remove], [data-wb-order-add], [data-wb-order-natural], [data-wb-reset], [data-wb-reset-window]");
    if (target) schedulePreview();
    if (previewAction === "preview") void preview();
  }

  let initialSection=null;
  let statusListener=null;
  let unsubExperience=null;
  function onReplyUndoChanged(event) {
    if (!root) return;
    if (!event?.detail?.scope || event.detail.scope === "reply") {
      renderVoiceHero();
      renderTextHero();
    }
  }
  function unmount() {
    version++;
    previewTicket++;
    clearTimeout(previewTimer);
    previewTimer = null;
    clearTimeout(previewModalCloseTimer);
    previewModalCloseTimer = null;
    if (instance) instance.unmount();
    if (root) {
      root.removeEventListener("input", onInput);
      root.removeEventListener("change", onInput);
      root.removeEventListener("click", onClick);
      root.removeEventListener("keydown", onKeyDown);
      root.textContent = "";
    }
    if (typeof window !== "undefined") {
      window.removeEventListener?.("keydown", onKeyDown);
      window.removeEventListener?.("companion:preset-undo-changed", onReplyUndoChanged);
      window.CompanionPresetDiffUndo?.clearUndo?.("reply");
    }
    if (unsubExperience) { try { unsubExperience(); } catch (_) {} unsubExperience = null; }
    instance = null; root = null; route = null; activeSections = spec.sections;
    initialSection=null;
    statusListener=null;
    state.status = null; state.preview = null; state.notice = ""; state.bad = false; state.busy = false;
    state.previewError = ""; state.previewConfigOpen = false; state.previewSession = "private";
    state.previewProtection = true;
  }

  function selectSection(id, {scroll = true} = {}) {
    if (!root) return false;
    if (root.dataset?.replyView === "perception") {
      const module = perceptionSectionModules[id];
      if (module) return setPerceptionModule(module);
    }
    if (root.dataset?.replyView === "decision" && decisionSectionViews[id]) {
      setDecisionView(decisionSectionViews[id]);
      return true;
    }
    const requestedId = id;
    if (id === "timing" && activeSections.some(section => section.id === "segment")) id = "segment";
    const moduleSections = expressionModuleSections[root.dataset?.expressionModule];
    if (moduleSections && !moduleSections.includes(id)) return false;
    if (!activeSections.some(section => section.id === id)) return false;
    const target = [...(root?.querySelectorAll?.("[data-wb-section]") || [])]
      .find(tab => tab.dataset.wbSection === id);
    if (!instance?.state?.container) {
      initialSection = id;
      return true;
    }
    /* 语音页把七组设置直接铺开，没有侧栏标签；跳到某组就滚到那组。 */
    if (!target) {
      const group = root?.querySelector?.(`[data-wb-group="${id}"]`);
      initialSection = null;
      if (scroll) {
        const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
        group?.scrollIntoView?.({behavior: reduced ? "instant" : "smooth", block: "start"});
      }
      return true;
    }
    target.click();
    initialSection = null;
    if (scroll) {
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
      const timingField = requestedId === "timing" ? root?.querySelector?.('[data-wb-row="part_gap_mode"]') : null;
      (timingField || root)?.scrollIntoView?.({behavior: reduced ? "instant" : "smooth", block: timingField ? "center" : "start"});
    }
    return true;
  }

  /* 表达页的外层模块是唯一入口。回复工作台仍共用一份草稿和编辑令牌，
     但只把当前模块所属的分区交给用户看，避免「文字页里又有语音页」的双重入口。 */
  function setExpressionModule(module) {
    if (!root || !instance) return false;
    const wasVoice = root.dataset.expressionModule === "expression-voice";
    const allowed = expressionModuleSections[module] || activeSections.map(section => section.id);
    const voice = module === "expression-voice";
    instance.setVisibleGroups?.(
      allowed,
      expressionModuleDefaults[module] || allowed[0] || "",
      {navigationLimit: voice ? 0 : activeSections.length},
    );
    root.dataset.expressionModule = module || "";
    const text = module === "expression-text";
    const scopeNote = anchor("scope");
    if (scopeNote) {
      if (voice) renderVoiceHero();
      else if (text) renderTextHero();
      else scopeNote.innerHTML = expressionScopeNote(module);
    }
    const preview = anchor("preview");
    if (preview) preview.hidden = voice;
    if (voice) {
      clearTimeout(previewTimer);
      previewTimer = null;
      previewTicket++;
      state.busy = false;
      previewBusy(false);
      return true;
    }
    renderPreview();
    if (wasVoice) schedulePreview(220);
    return true;
  }

  function perceptionScopeNote(module) {
    if (module === "forwards") {
      return "<strong>改写范围与继承说明</strong>"
        + "<p>控制当前窗口是否展开合并转发的节点内容、媒体与阅读提示；留空时继承角色默认。单条消息转发数、节点上限与嵌套深度由下方全局解析上限统一管控。</p>";
    }
    if (module === "image") {
      return "<strong>普通聊天的图片由 AstrBot 核心管线送入本轮请求</strong>"
        + "<p>此处配置视觉转述缓存、识图失败冷却与上下文图片描述条数，用于提升重复图片与连续看图体验；场景级开关在「总览 → 适用范围」中管理。</p>";
    }
    if (module === "file") {
      return "<strong>文件理解按格式白名单与体积上限解析</strong>"
        + "<p>可选择纳入解析的文件格式并设置单文件大小、正文长度与读取超时；未安装的格式解析器会自动跳过，不会阻塞普通文字回复。</p>";
    }
    return "<strong>普通聊天的视频已由本插件原生理解</strong>"
      + "<p>普通聊天的图片、视频和文件由 AstrBot 核心管线送入本轮请求。视频默认开启：支持视频输入的 Gemini 类模型直接读取整段原视频；其他模型用宿主自带的 ffmpeg 抽帧后作为图片送入同一轮请求，不依赖外部视频插件。超时或抽帧失败时本轮不带视频继续，不会阻塞文字回复。本页的转述和文件读取设置用于 V2 独立任务及历史兼容。</p>";
  }

  function setPerceptionModule(module) {
    if (!root || !instance || root.dataset?.replyView !== "perception") return false;
    const resolved = module in perceptionModuleSections ? module : "overview";
    const sections = perceptionModuleSections[resolved] || perceptionModuleSections.overview;
    instance.setVisibleGroups?.(sections, sections[0] || "");
    root.dataset.perceptionModule = resolved;
    const scope = root.querySelector?.('[data-reply-part="scope"]');
    if (scope) scope.innerHTML = perceptionScopeNote(resolved);
    return true;
  }

  function setDecisionView(view) {
    if (!Object.hasOwn(decisionViewSections, view) && view !== "overview" && view !== "group") return false;
    activeDecisionView = view;
    if (root?.dataset?.replyView === "decision" && instance) {
      const sections = decisionViewSections[view] || [];
      instance.setVisibleGroups?.(sections, sections[0] || "");
    }
    return true;
  }

  function mount(element, options = {}) {
    const host = element;
    const pageSpec = specFor(options.view);
    unmount();
    if (!host) return;
    root = host;
    activeSections = pageSpec.sections;
    statusListener = options.onStatus || null;
    const requestedSection = options.section === "timing" && activeSections.some(section => section.id === "segment")
      ? "segment" : options.section;
    initialSection=activeSections.some(section=>section.id===requestedSection)?requestedSection:null;
    if (!pageSpec.sections.length) {
      root.innerHTML = '<div class="reply-empty">当前视图没有可编辑的回复设置。</div>';
      return;
    }
    const product = window.CompanionProduct;
    if (!product?.hosted?.()) {
      root.innerHTML = `<div class="reply-empty"><h2>${e(pageSpec.title)}</h2>`
        + '<p>请从 AstrBot 打开陪伴小屋并连接 V2 运行实例，以加载和保存回复与语音配置。</p></div>';
      return;
    }
    const hasSelection = typeof product.selection === "function";
    const currentSelection = hasSelection ? product.selection() : null;
    const currentTarget = typeof product.target === "function" ? product.target() : null;
    const concreteWindowSelected = Boolean(
      currentSelection?.target_id
      && currentTarget
      && currentTarget.target_id === currentSelection.target_id
      && currentTarget.participant_id !== "*"
      && currentTarget.group_id !== "*"
    );
    const activeLayer = hasSelection ? (concreteWindowSelected ? "window" : "role") : null;
    const endpoint = (concreteWindowSelected && currentTarget?.scope_kind === "private"
      ? product.windowRole?.()?.reply_api : null) || product.role()?.reply_api;
    const identity = product.identity?.() || {};
    /* 端点会成为请求路径的一部分，所以除了前缀还要求它是干净的路径段：
       不含查询串、百分号、反斜杠与 . / .. 段。 */
    if (typeof endpoint !== "string" || !endpoint.startsWith(PREFIX) || !identity.operator_id
        || /[?#%\\:]/.test(endpoint)
        || endpoint.split("/").slice(1).some(part => !part || part === "." || part === "..")) {
      if (!product.selection?.()?.target_id && product.roleTarget?.()?.scope_kind === "group") {
        root.innerHTML = '<div class="reply-empty">当前角色只有群聊入口。请在上方选择具体群聊，再编辑本群覆盖；角色默认回复设置需要该角色的私聊入口。</div>';
        return;
      }
      root.innerHTML = options.view === "decision"
        ? '<div class="reply-empty">当前对象没有可用的群聊回应决策设置工作区。请先选择已初始化的会话对象和角色。</div>'
        : options.view === "perception"
          ? '<div class="reply-empty">当前对象没有可用的图片上下文设置工作区。请先选择已初始化的会话对象和角色。</div>'
          : '<div class="reply-empty">当前对象没有可用的回复设置工作区。请先选择已初始化的私聊对象和角色。</div>';
      return;
    }
    if (!window.CompanionWorkbench?.create) {
      root.innerHTML = '<div class="reply-empty">配置工作台未加载，无法编辑回复设置。</div>';
      return;
    }
    /* 桥只接受插件相对路径；工作台入口则保留完整路径做自身校验。 */
    route = endpoint.slice(PREFIX.length);
    const moduleTitle = options.expressionModule === "expression-voice" ? "语音朗读"
      : options.expressionModule === "expression-platform" ? "平台动作"
        : "分段回复";
    if (options.expressionModule) root.dataset.expressionModule = options.expressionModule;
    else if (root.dataset) delete root.dataset.expressionModule;
    if (options.view === "perception") root.dataset.replyView = "perception";
    else if (options.view === "decision") root.dataset.replyView = "decision";
    else if (root.dataset) delete root.dataset.replyView;
    /* Diagnostics belong to the decision/reply workbench and the default reply
       workspace.  The expression/segmentation page is a settings+preview page;
       keeping a live reply-diagnostic feed there squeezed the preview column and
       mixed unrelated private-chat records into an appearance editor. */
    const diagnostics = [undefined, "decision"].includes(options.view)
      ? '<div data-reply-part="diagnostics"></div>' : "";
    const scopeNote = options.view === "decision"
      ? '<aside class="reply-scope-note" role="note"><strong>基础唤醒后才进行决策</strong><p>答疑默认关闭，弱相关词默认留空。角色默认供各群继承；选中具体群时编辑本群覆盖，已单独设置的群字段不随角色默认改变。明确 @、引用或直接呼唤优先，其他候选由 Laya 结合有效开关与近期群历史判断是否旁听。群聊防抖（含 5 档直觉预设、按群独立热生效与单群一键恢复跟随角色）与私聊连续输入防抖均在「参与节奏」中配置；语音、视频、文件与命令保持立即处理。</p></aside>'
      : options.view === "perception"
      ? `<aside class="reply-scope-note" role="note" data-reply-part="scope">${perceptionScopeNote(options.perceptionModule || "overview")}</aside>`
      : '<aside class="reply-scope-note" role="note" data-reply-part="scope">' +
        expressionScopeNote(options.expressionModule) + '</aside>';
    const layaJumpBanner = (options.view === "expression" || options.view === "decision")
      ? '<aside class="laya-hub-jump-banner is-compact" role="note" aria-label="Laya 决策控制中心入口"><span class="laya-hub-jump-copy"><span>所有 Laya / JEV 开关现已汇总至「决策 → Laya 控制中心」，可一键统调</span></span><button type="button" class="laya-hub-jump-btn" data-laya-hub-jump data-go="manage" data-manage="decision" data-manage-subtab="laya" data-decision-view="laya">前往控制中心 ›</button></aside>'
      : "";
    root.innerHTML = scopeNote + layaJumpBanner + '<div data-reply-part="settings"></div>'
      + (options.view === "expression" || !options.view
        ? '<div data-reply-part="preview"></div>' : "") + diagnostics;
    root.addEventListener("input", onInput);
    root.addEventListener("change", onInput);
    root.addEventListener("click", onClick);
    root.addEventListener("keydown", onKeyDown);
    if (typeof window !== "undefined") {
      window.addEventListener?.("keydown", onKeyDown);
      window.addEventListener?.("companion:preset-undo-changed", onReplyUndoChanged);
      if (typeof window.CompanionExperiencePresets?.subscribe === "function") {
        unsubExperience = window.CompanionExperiencePresets.subscribe(() => {
          if (root?.dataset?.expressionModule === "expression-text") {
            window.CompanionExperiencePresets?.syncHost?.(root);
          }
        });
      }
    }
    instance = window.CompanionWorkbench.create({
      group: GROUP,
      title: options.expressionModule ? moduleTitle : pageSpec.title,
      note: options.expressionModule ? "" : pageSpec.note,
      labels: pageSpec.labels,
      helps: pageSpec.helps,
      choices,
      sections: pageSpec.sections,
      navigationLimit: options.view === "perception" || options.view === "decision"
        || options.expressionModule === "expression-voice" ? 0 : pageSpec.sections.length,
      rows: pageSpec.rows,
      segmentedChoices: spec.segmentedChoices,
      inputs: spec.inputs,
      chipOptions: spec.chipOptions,
      visibility: spec.visibility,
      listFields: spec.listFields,
      order: pageSpec.order,
      endpoint: PREFIX + route,
      query: activeLayer ? {layer: activeLayer} : null,
      saveLayer: activeLayer,
      resetKey: "reset_to_inherit",
      resetWindowPath: "/reset-window",
      normalizeDraft: normalizeReplyDraft,
      fieldNotes: {
        group_debounce_enabled: (_value, wbState) => debounceOrderNoteMarkup("group", wbState),
        private_debounce_enabled: (_value, wbState) => debounceOrderNoteMarkup("private", wbState),
        group_debounce_preset: value => groupDebouncePresetBadgeMarkup(value),
        private_debounce_preset: value => debouncePresetBadgeMarkup(value),
        private_debounce_semantic_mode: (value, wbState) =>
          debounceSemanticBadgeMarkup(value, wbState?.status || state.status),
        private_debounce_image_mode: (value, wbState) =>
          debounceImageModeBadgeMarkup(value, wbState?.draft || draftSettings()),
        passive_cadence_engine: (value, wbState) =>
          passiveCadenceBadgeMarkup(value, wbState?.status || state.status),
      },
      /* TTS 扩展目录要等读取之后才知道，所以选项由函数现取。 */
      catalogs: {
        voice_provider_id: () => providerOptions("跟随 AstrBot"),
        voice_zh_provider_id: () => providerOptions("使用通用扩展"),
        voice_ja_provider_id: () => providerOptions("使用通用扩展"),
        voice_en_provider_id: () => providerOptions("使用通用扩展"),
        voice_fallback_provider_ids: () => providerOptions(""),
        voice_zh_fallback_provider_ids: () => providerOptions(""),
        voice_ja_fallback_provider_ids: () => providerOptions(""),
        voice_en_fallback_provider_ids: () => providerOptions(""),
        voice_private_zh_provider_id: () => providerOptions("跟随语种绑定"),
        voice_private_ja_provider_id: () => providerOptions("跟随语种绑定"),
        voice_private_en_provider_id: () => providerOptions("跟随语种绑定"),
        voice_group_zh_provider_id: () => providerOptions("跟随语种绑定"),
        voice_group_ja_provider_id: () => providerOptions("跟随语种绑定"),
        voice_group_en_provider_id: () => providerOptions("跟随语种绑定"),
      },
      mount: () => parts().settings,
      /* 工作台拿到新快照后，预览跟着重画。 */
      onStatus: adopt,
    });
    instance.mount();
    if (options.expressionModule) setExpressionModule(options.expressionModule);
    if (options.view === "perception") setPerceptionModule(options.perceptionModule || "overview");
    if (options.view === "decision") setDecisionView(options.decisionView || activeDecisionView);
    if (options.view !== "decision") {
      renderPreview();
    }
  }

  /* 扩展目录来自读取结果；当前值不在目录里时补一条标注，
     避免把不可用的选择静默改写成别的扩展。 */
  function providerOptions(fallback) {
    const options = {"": fallback};
    for (const item of state.status?.tts?.providers || []) {
      if (typeof item?.id !== "string" || !item.id) continue;
      options[item.id] = [item.id, item.model, item.voice].filter(Boolean).join(" · ");
    }
    return options;
  }

  function dependencyOf(field) {
    const rule = spec.visibility?.[field];
    if (!rule || typeof rule !== "object") return null;
    const conditions = Object.entries(rule).map(([depField, expected]) => {
      const expectedLabel = expected === true
        ? "开启"
        : expected === false
          ? "关闭"
          : (choices[depField]?.[String(expected)] || String(expected));
      return {
        field: depField,
        group: GROUP,
        section: sectionOfField(depField),
        label: spec.labels[depField] || depField,
        expected,
        expectedLabel,
      };
    });
    if (!conditions.length) return null;
    return {
      group: GROUP,
      section: sectionOfField(field),
      field,
      label: spec.labels[field] || field,
      conditions,
    };
  }

  function visibilityRules() {
    return Object.fromEntries(
      Object.keys(spec.visibility || {}).map(field => [field, dependencyOf(field)])
    );
  }

  function searchEntries() {
    const fields = state.status?.fields || {};
    const splitGates = ["voice_gate_engine", "sticker_gate_engine", "visual_gate_engine"]
      .some(field => Object.hasOwn(fields, field));
    return spec.sections.flatMap(section => (section.fields || [])
      .filter(field => !splitGates || field !== "multimodal_gate_engine").map(field => ({
      group: GROUP, groupTitle: "回复与表达", field,
      label: spec.labels[field] || field, help: spec.helps[field] || "",
      section: section.id, sectionTitle: section.title, sectionCount: spec.sections.length,
      aliases: spec.searchAliases?.[field] || [],
    })));
  }

  return {mount, unmount, choices, selectSection, setExpressionModule, setPerceptionModule, setDecisionView,
    sectionRouteFor, sectionRoutes, moduleSections, sectionOfField, collapsibleGroupIds, openCollapsibleGroup,
    dependencyOf, visibilityRules,
    searchEntries,
    groupDebouncePresetStatusMeta, groupDebouncePresetBadgeMarkup,
    groupDebouncePreviewMeta, groupDebouncePreviewBadgeMarkup,
    debouncePresetStatusMeta, debouncePresetBadgeMarkup,
    debounceSemanticStatusMeta, debounceSemanticBadgeMarkup,
    debounceImageModeStatusMeta, debounceImageModeBadgeMarkup,
    passiveCadenceStatusMeta, passiveCadenceBadgeMarkup,
    get state() { return {instance, example: state.example, imageCount: state.imageCount,
      status: state.status, preview: state.preview, notice: state.notice, bad: state.bad}; }};
})();







