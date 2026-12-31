/* 陪伴小屋 · 预设应用前人话前后对比 Diff 弹窗 + 一键撤销引擎（CompanionPresetDiffUndo）
 *
 * 为全站主动联系预设、回复/语音/风格预设与决策预设提供统一的纯前端安全闭环：
 *   1. 应用前精确计算当前值与预设目标值的差异，自动过滤零变动项；
 *   2. 纯中文大白话逐行格式化（「每天主动联系上限：2 次 → 5 次」），绝不暴露原始英文配置键；
 *   3. 使用浏览器原生 Top-Layer <dialog>.showModal()，支持 Escape 关闭、遮罩点击与完整焦点回退，
 *      零原生 alert()/confirm()/prompt()；
 *   4. 应用前自动捕获干净快照（含各字段原值与原脏状态），应用成功后呈现温和「撤销上次预设改动」操作条，
 *      点击 1 秒将受影响字段精准还原到应用前状态。
 */
(function initCompanionPresetDiffUndo(global) {
  "use strict";

  const DIALOG_ID = "presetDiffDialog";
  const FLOATING_BAR_ID = "presetUndoFloatingBar";
  const EVENT_NAME = "companion:preset-undo-changed";

  /* 检测原始英文配置键（如 max_contacts_24h、poke.poke_decision_engine），用于兜底净化，
     确保界面展示 100% 纯中文大白话，绝不露出裸英文键。 */
  const RAW_ENGLISH_KEY_RE = /^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)*$/;

  /* 常用枚举值纯中文兜底字典 */
  const GENERIC_ENUM_LABELS = Object.freeze({
    off: "关闭",
    custom: "自定义",
    balanced: "均衡",
    high_private: "高频私聊",
    high_group: "高频群聊",
    live: "实时高频",
    auto_jev: "自动优先 Laya",
    llm: "轻量模型辅助",
    rules_only: "仅本地规则",
    laya: "复用 Laya",
    onnx: "本地小模型",
    static: "固定表情",
    always: "每轮都触发",
    request: "按请求触发",
    adaptive: "由角色择句触发",
    plain: "直接朗读正文",
    model_tag: "模型语音标签",
    full: "完整口述",
    partial: "挑选适合口述的短句",
    whole: "整段合成一条",
    each: "每一段单独语音",
    first: "仅首段语音",
    last: "仅末段语音",
    voice_and_text: "文字与语音同发",
    voice_only: "仅发语音",
    before_text: "文字之前",
    after_text: "文字之后",
    after_media: "所有媒体之后",
    zh: "中文",
    ja: "日语",
    en: "英语",
    fixed: "固定间隔",
    random: "随机节奏",
    log: "按文字长度调节",
    buffered: "收齐后分段发送",
    incremental: "边生成边分段发送",
    words: "按分段词",
    regex: "按正则表达式",
    sentences: "按句子",
    paragraphs: "按段落",
    casual_im: "真人随口",
    classic_full: "经典完整",
    single: "一次生成",
    two_stage: "先规划再写作",
    auto: "自动识别",
    free: "自由表达",
    guided: "温和引导",
    constraint: "严格约束",
    original: "保留原文",
    translation: "中文译文",
    bilingual: "双语对照",
    linked_only: "仅关联账号（默认安全）",
    same_role_private: "同角色全部私聊",
  });

  /* 全站常见预设字段的中文元数据（标题、值格式化方式、单位与专属枚举文案） */
  const FIELD_DICTIONARY = Object.freeze({
    /* 主动与联系（proactive.contact） */
    enabled: Object.freeze({ label: "功能总开关", kind: "bool" }),
    automatic_enabled: Object.freeze({ label: "后台自动主动联系", kind: "bool" }),
    proactive_intensity_preset: Object.freeze({
      label: "主动节奏档位",
      kind: "enum",
      choices: Object.freeze({
        off: "关闭自动联系",
        custom: "自定义",
        balanced: "均衡",
        high_private: "高频私聊",
        high_group: "高频群聊",
        live: "实时高频",
      }),
    }),
    max_contacts_24h: Object.freeze({ label: "每天主动联系上限", kind: "count", unit: "次" }),
    interval_seconds: Object.freeze({ label: "两次主动联系最短间隔", kind: "duration_s" }),
    idle_seconds: Object.freeze({ label: "对话结束后最短等候", kind: "duration_s" }),
    quiet_enabled: Object.freeze({ label: "夜间免打扰时段", kind: "bool" }),
    quiet_start: Object.freeze({ label: "免打扰开始时间", kind: "text" }),
    quiet_end: Object.freeze({ label: "免打扰结束时间", kind: "text" }),
    quiet_timezone: Object.freeze({ label: "免打扰参考时区", kind: "text" }),
    unanswered_slowdown_start: Object.freeze({ label: "连续未回放缓起点", kind: "count", unit: "次" }),
    unanswered_pause_after: Object.freeze({ label: "连续未回自动暂停", kind: "count", unit: "次" }),
    enable_proactive_burst: Object.freeze({ label: "允许主动自然连发", kind: "bool" }),
    proactive_burst_max_messages: Object.freeze({ label: "单轮连发最多条数", kind: "count", unit: "条" }),
    enable_daily_greetings: Object.freeze({ label: "每日早午晚问候", kind: "bool" }),
    allow_insomnia_night_message: Object.freeze({ label: "允许深夜一条轻问候", kind: "bool" }),
    proactive_hour_activity_enabled: Object.freeze({ label: "按小时活跃曲线开口", kind: "bool" }),
    compose_protocol: Object.freeze({
      label: "主动消息起草协议",
      kind: "enum",
      choices: Object.freeze({
        reactive_continuation_v2: "多轮热续写（推荐·复用前台缓存与语感）",
        legacy_json: "经典结构化 JSON",
      }),
    }),
    proactive_expression_style: Object.freeze({ label: "主动消息表达风格", kind: "enum" }),
    proactive_cadence_engine: Object.freeze({ label: "主动节奏语义辅助引擎", kind: "enum" }),
    cross_platform_quiet_scope: Object.freeze({
      label: "跨平台活跃防打扰范围",
      kind: "enum",
      choices: Object.freeze({
        off: "关闭（仅看当前平台）",
        linked_only: "仅关联账号（默认安全）",
        same_role_private: "同角色全部私聊（单人多端）",
      }),
    }),
    cross_platform_quiet_seconds: Object.freeze({ label: "跨平台活跃静默时长", kind: "duration_s" }),

    /* 回复表达与语音（conversation.presentation） */
    streaming: Object.freeze({ label: "模型流式传输", kind: "bool" }),
    streaming_mode: Object.freeze({ label: "流式分段发送方式", kind: "enum" }),
    llm_controlled: Object.freeze({ label: "由角色自然决定分段", kind: "bool" }),
    rule_mode: Object.freeze({ label: "规则分段方式", kind: "enum" }),
    max_segments: Object.freeze({ label: "单轮最多拆分条数", kind: "count", unit: "条" }),
    min_segment_chars: Object.freeze({ label: "短句合并参考字数", kind: "count", unit: "字" }),
    threshold: Object.freeze({ label: "规则分段字数阈值", kind: "count", unit: "字" }),
    part_gap_mode: Object.freeze({ label: "多条气泡间隔方式", kind: "enum" }),
    part_gap_ms: Object.freeze({ label: "固定气泡间隔", kind: "duration_ms" }),
    part_gap_min_ms: Object.freeze({ label: "随机气泡最短间隔", kind: "duration_ms" }),
    part_gap_max_ms: Object.freeze({ label: "随机气泡最长间隔", kind: "duration_ms" }),
    enable_humanized_expression: Object.freeze({ label: "拟人化自然表达", kind: "bool" }),
    passive_cadence_enabled: Object.freeze({ label: "日常对话防单调节奏", kind: "bool" }),
    passive_cadence_engine: Object.freeze({ label: "日常对话防单调节奏引擎", kind: "enum" }),
    multimodal_gate_engine: Object.freeze({ label: "语音 / 表情包 / 配图触发门控", kind: "enum" }),
    voice_enabled: Object.freeze({ label: "语音回复开关", kind: "bool" }),
    voice_trigger_mode: Object.freeze({ label: "语音触发方式", kind: "enum" }),
    voice_generation_mode: Object.freeze({ label: "语音朗读内容方式", kind: "enum" }),
    voice_conversion_scope: Object.freeze({ label: "语音转换范围", kind: "enum" }),
    voice_segment_mode: Object.freeze({ label: "分段语音朗读方式", kind: "enum" }),
    voice_delivery_mode: Object.freeze({ label: "语音发送形式", kind: "enum" }),
    voice_position: Object.freeze({ label: "语音在消息中的位置", kind: "enum" }),
    voice_language: Object.freeze({ label: "语音语言", kind: "enum" }),
    voice_probability: Object.freeze({ label: "语音触发概率", kind: "percent" }),
    voice_cooldown_seconds: Object.freeze({ label: "语音触发冷却时间", kind: "duration_s" }),
    voice_min_speech_chars: Object.freeze({ label: "极短纯文字免配音字数阈值", kind: "count", unit: "字" }),
    voice_max_speech_chars: Object.freeze({ label: "单段朗读上限", kind: "count", unit: "字" }),
    voice_asmr_enabled: Object.freeze({ label: "ASMR 沉浸语音适配", kind: "bool" }),
    voice_asmr_mode: Object.freeze({ label: "ASMR 触发方式", kind: "enum" }),
    voice_asmr_reference_id: Object.freeze({ label: "ASMR 专属轻声音色 ID", kind: "text" }),
    voice_asmr_dsp_profile: Object.freeze({ label: "ASMR 声学贴耳处理", kind: "enum" }),
    voice_asmr_ear_motion: Object.freeze({ label: "ASMR 双耳声像方位", kind: "enum" }),
    voice_asmr_qq_stereo_mode: Object.freeze({ label: "QQ 端双耳发送方式", kind: "enum" }),
    voice_asmr_room_tone: Object.freeze({ label: "静室氛围微底噪", kind: "enum" }),
    voice_qq_voice_normalize: Object.freeze({ label: "QQ 语音条规格对齐", kind: "bool" }),
    voice_prosody_enabled: Object.freeze({ label: "口语节奏与声学微调", kind: "bool" }),
    voice_prosody_extension_id: Object.freeze({ label: "语音扩展插件 ID", kind: "text" }),
    voice_prosody_rhythm: Object.freeze({ label: "口语节奏提示", kind: "bool" }),
    voice_prosody_tidy: Object.freeze({ label: "朗读台词标点整理", kind: "bool" }),
    voice_prosody_shape_enabled: Object.freeze({ label: "声学微调", kind: "bool" }),
    voice_prosody_emotion_shape: Object.freeze({ label: "情绪声学微调", kind: "bool" }),
    voice_prosody_zh_pitch: Object.freeze({ label: "中文音高倍率", kind: "number" }),
    voice_prosody_zh_tempo: Object.freeze({ label: "中文语速倍率", kind: "number" }),
    voice_prosody_zh_eq: Object.freeze({ label: "中文均衡", kind: "enum" }),
    voice_prosody_ja_pitch: Object.freeze({ label: "日语音高倍率", kind: "number" }),
    voice_prosody_ja_tempo: Object.freeze({ label: "日语语速倍率", kind: "number" }),
    voice_prosody_ja_eq: Object.freeze({ label: "日语均衡", kind: "enum" }),
    voice_prosody_en_pitch: Object.freeze({ label: "英语音高倍率", kind: "number" }),
    voice_prosody_en_tempo: Object.freeze({ label: "英语语速倍率", kind: "number" }),
    voice_prosody_en_eq: Object.freeze({ label: "英语均衡", kind: "enum" }),
    private_debounce_enabled: Object.freeze({ label: "私聊连续输入防抖", kind: "bool" }),
    private_debounce_semantic_mode: Object.freeze({
      label: "私聊连续输入语义补话",
      kind: "enum",
      choices: Object.freeze({
        off: "仅静默计时",
        laya: "复用 Laya",
        onnx: "本地 ONNX",
      }),
    }),
    group_wakeup_semantic_review_enabled: Object.freeze({ label: "群聊提问与兴趣复核", kind: "bool" }),
    judge_enabled: Object.freeze({ label: "防骚扰边界语义分诊", kind: "bool" }),
    "qq_pre_reply_reaction.picker_mode": Object.freeze({
      label: "回复前消息贴表情方式",
      kind: "enum",
      choices: Object.freeze({
        auto_jev: "优先 Laya 动态选",
        laya_only: "优先 Laya 动态选",
        hybrid: "向量+Laya 混合",
        embedding: "仅向量匹配",
        static: "固定表情",
      }),
    }),
    "qq_pre_reply_reaction.semantics_mode": Object.freeze({
      label: "回复前贴表情语义模式",
      kind: "enum",
      choices: Object.freeze({
        auto: "自动判定",
        emotional_keep: "情感保留",
        processing_ack: "处理中提示",
      }),
    }),
    group_talk_value: Object.freeze({ label: "群聊自然旁听与搭话活跃度", kind: "number" }),
    group_natural_view_without_laya_enabled: Object.freeze({ label: "未开 Laya 时也保留低频自然看群", kind: "bool" }),
    "runtime.post_reply_sticker_enabled": Object.freeze({ label: "群聊回复后顺手配表情包", kind: "bool" }),
    qzone_gate_engine: Object.freeze({ label: "QQ 空间互动评估引擎", kind: "enum" }),
    background_gate_engine: Object.freeze({ label: "后台状态与日程辅助引擎", kind: "enum" }),
    "poke.poke_decision_engine": Object.freeze({ label: "戳一戳意图判定引擎", kind: "enum" }),
    "poke.context_reply_enabled": Object.freeze({ label: "群聊拍一拍上下文接话", kind: "bool" }),
  });

  /* 面向小白与日常用户的精选场景预设 */
  const SCENARIO_PRESETS = Object.freeze({
    contact: Object.freeze([
      Object.freeze({
        id: "gentle_companion",
        label: "轻柔陪伴",
        badge: "克制省心",
        description: "每天最多 2 次，间隔 3 小时，开启夜间免打扰，绝不刷屏打扰。",
        values: Object.freeze({
          enabled: true,
          automatic_enabled: true,
          proactive_intensity_preset: "balanced",
          max_contacts_24h: 2,
          interval_seconds: 10800,
          idle_seconds: 1800,
          quiet_enabled: true,
          enable_proactive_burst: false,
        }),
      }),
      Object.freeze({
        id: "daily_balanced",
        label: "日常均衡",
        badge: "推荐",
        description: "每天最多 5 次，间隔 1 小时，保留早午晚问候与夜间免打扰。",
        values: Object.freeze({
          enabled: true,
          automatic_enabled: true,
          proactive_intensity_preset: "balanced",
          max_contacts_24h: 5,
          interval_seconds: 3600,
          idle_seconds: 900,
          quiet_enabled: true,
          enable_daily_greetings: true,
          enable_proactive_burst: false,
        }),
      }),
      Object.freeze({
        id: "warm_frequent",
        label: "热情陪伴",
        badge: "更常找你",
        description: "每天最多 8 次，间隔 30 分钟，高频私聊档位并允许自然连发。",
        values: Object.freeze({
          enabled: true,
          automatic_enabled: true,
          proactive_intensity_preset: "high_private",
          max_contacts_24h: 8,
          interval_seconds: 1800,
          idle_seconds: 480,
          quiet_enabled: true,
          enable_daily_greetings: true,
          enable_proactive_burst: true,
        }),
      }),
      Object.freeze({
        id: "quiet_passive",
        label: "安静守候",
        badge: "仅你先开口",
        description: "暂停后台主动找你，仅在你发消息时自然回应。",
        values: Object.freeze({
          automatic_enabled: false,
          proactive_intensity_preset: "off",
          enable_proactive_burst: false,
        }),
      }),
    ]),
    reply: Object.freeze([
      Object.freeze({
        id: "natural_chat",
        label: "自然短气泡",
        badge: "推荐",
        description: "像真人一样自然分 2–5 条短句发出，带随机打字间隔与防单调。",
        values: Object.freeze({
          enabled: true,
          llm_controlled: true,
          max_segments: 5,
          min_segment_chars: 5,
          part_gap_mode: "random",
          part_gap_min_ms: 900,
          part_gap_max_ms: 2200,
          enable_humanized_expression: true,
          passive_cadence_enabled: true,
        }),
      }),
      Object.freeze({
        id: "clean_single",
        label: "清爽整段直出",
        badge: "少气泡",
        description: "关闭拆段与等待，每次完整发出一条清晰回复。",
        values: Object.freeze({
          enabled: false,
          streaming: false,
          part_gap_mode: "fixed",
          part_gap_ms: 0,
        }),
      }),
      Object.freeze({
        id: "immersive_voice",
        label: "沉浸语音陪伴",
        badge: "带语音",
        description: "开启语音朗读，由角色择句挑适合口述的短句发声，文字照常保留。",
        values: Object.freeze({
          voice_enabled: true,
          voice_trigger_mode: "adaptive",
          voice_probability: 0.45,
          voice_generation_mode: "model_tag",
          voice_conversion_scope: "partial",
          voice_delivery_mode: "voice_and_text",
        }),
      }),
      Object.freeze({
        id: "quiet_text",
        label: "安静纯文字",
        badge: "免出声",
        description: "关闭语音朗读，保留轻量最多 3 条自然短句分段。",
        values: Object.freeze({
          voice_enabled: false,
          enabled: true,
          max_segments: 3,
          part_gap_mode: "fixed",
          part_gap_ms: 800,
        }),
      }),
    ]),
  });

  const undoSnapshots = new Map();
  let latestUndoScope = "";
  let snapshotSequence = 0;
  let customConfirmHandler = null;
  let activeDialogResolve = null;
  let activeDialogReturnFocus = null;
  let floatingBarTimer = null;
  const listeners = new Set();

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  function cloneValue(value) {
    if (value === null || value === undefined || typeof value !== "object") return value;
    try { return JSON.parse(JSON.stringify(value)); } catch { return value; }
  }

  function isRawEnglishKey(text) {
    const trimmed = String(text ?? "").trim();
    if (!trimmed) return false;
    return RAW_ENGLISH_KEY_RE.test(trimmed) && (trimmed.includes("_") || trimmed.includes(".") || /^[a-z]{3,}$/.test(trimmed));
  }

  function resolveFieldMeta(fieldKey, fieldSpecs) {
    const custom = fieldSpecs && typeof fieldSpecs === "object" ? fieldSpecs[fieldKey] : null;
    const builtin = FIELD_DICTIONARY[fieldKey] || null;
    if (!custom && !builtin) return {};
    if (typeof custom === "string") {
      return { ...(builtin || {}), label: custom };
    }
    return {
      ...(builtin || {}),
      ...(custom || {}),
      choices: {
        ...(builtin?.choices || {}),
        ...(custom?.choices || {}),
      },
    };
  }

  function formatHumanLabel(fieldKey, fieldSpecs) {
    const meta = resolveFieldMeta(fieldKey, fieldSpecs);
    const candidate = typeof meta.label === "string" ? meta.label.trim() : "";
    if (candidate && !isRawEnglishKey(candidate)) return candidate;
    return "相关设置项";
  }

  function formatDurationSeconds(raw) {
    const seconds = Number(raw);
    if (!Number.isFinite(seconds)) return "未设置";
    if (seconds <= 0) return "0 秒";
    if (seconds < 60) return `${Math.round(seconds)} 秒`;
    const totalMinutes = Math.round(seconds / 60);
    if (totalMinutes < 60) {
      const remSec = Math.round(seconds % 60);
      return remSec > 0 && seconds < 300 ? `${Math.floor(seconds / 60)} 分 ${remSec} 秒` : `${totalMinutes} 分钟`;
    }
    const hours = Math.floor(totalMinutes / 60);
    const remMin = totalMinutes % 60;
    return remMin > 0 ? `${hours} 小时 ${remMin} 分钟` : `${hours} 小时`;
  }

  function formatDurationMs(raw) {
    const ms = Number(raw);
    if (!Number.isFinite(ms)) return "未设置";
    if (ms <= 0) return "0 毫秒（无停顿）";
    if (ms < 1000) return `${Math.round(ms)} 毫秒`;
    const sec = ms / 1000;
    const formatted = Number.isInteger(sec) ? String(sec) : sec.toFixed(1).replace(/\.0$/, "");
    return `${formatted} 秒`;
  }

  function formatHumanValue(fieldKey, value, fieldSpecs) {
    const meta = resolveFieldMeta(fieldKey, fieldSpecs);
    if (value === undefined || value === null || value === "") {
      return meta.emptyLabel || "未设置";
    }
    if (typeof value === "boolean") {
      if (meta.trueLabel && value) return meta.trueLabel;
      if (meta.falseLabel && !value) return meta.falseLabel;
      return value ? "开启" : "关闭";
    }
    if (meta.choices && Object.prototype.hasOwnProperty.call(meta.choices, String(value))) {
      return String(meta.choices[String(value)]);
    }
    if (meta.kind === "percent") {
      const num = Number(value);
      if (Number.isFinite(num)) {
        const pct = num <= 1 && num >= 0 ? Math.round(num * 100) : Math.round(num);
        return `${pct}%`;
      }
    }
    if (meta.kind === "duration_s") return formatDurationSeconds(value);
    if (meta.kind === "duration_ms") return formatDurationMs(value);
    if (typeof value === "number" && Number.isFinite(value)) {
      if (meta.unit) return `${value} ${meta.unit}`;
      return String(value);
    }
    if (typeof value === "string") {
      const trimmed = value.trim();
      if (!trimmed) return meta.emptyLabel || "未设置";
      if (Object.prototype.hasOwnProperty.call(GENERIC_ENUM_LABELS, trimmed)) {
        return GENERIC_ENUM_LABELS[trimmed];
      }
      if (meta.unit && /^-?\d+(?:\.\d+)?$/.test(trimmed)) {
        return `${Number(trimmed)} ${meta.unit}`;
      }
      if (isRawEnglishKey(trimmed)) {
        return "自定义项";
      }
      return trimmed.length > 48 ? `${trimmed.slice(0, 48)}…` : trimmed;
    }
    if (Array.isArray(value)) {
      return value.length ? `共 ${value.length} 项` : "空列表";
    }
    return "已自定义";
  }

  function valuesEqual(left, right) {
    if (left === right) return true;
    if (left === null || left === undefined || right === null || right === undefined) {
      return (left === null || left === undefined || left === "")
        && (right === null || right === undefined || right === "");
    }
    if (typeof left === "boolean" || typeof right === "boolean") {
      return Boolean(left) === Boolean(right);
    }
    if (typeof left === "number" || typeof right === "number") {
      const ln = Number(left);
      const rn = Number(right);
      if (Number.isFinite(ln) && Number.isFinite(rn)) return Math.abs(ln - rn) < 1e-9;
    }
    return String(left).trim() === String(right).trim();
  }

  /* 计算当前值与预设目标值的精确差异，自动忽略零变动项，全部输出纯中文人话。 */
  function computePresetDiff(currentValues, targetValues, fieldSpecs = {}) {
    const current = currentValues && typeof currentValues === "object" ? currentValues : {};
    const target = targetValues && typeof targetValues === "object" ? targetValues : {};
    const rows = [];
    for (const [field, nextVal] of Object.entries(target)) {
      if (nextVal === undefined) continue;
      const prevVal = current[field];
      if (valuesEqual(prevVal, nextVal)) continue;
      const label = formatHumanLabel(field, fieldSpecs);
      const beforeText = formatHumanValue(field, prevVal, fieldSpecs);
      const afterText = formatHumanValue(field, nextVal, fieldSpecs);
      rows.push({
        field,
        label,
        before: cloneValue(prevVal),
        after: cloneValue(nextVal),
        beforeText,
        afterText,
        summaryLine: `${label}：${beforeText} → ${afterText}`,
      });
    }
    return rows;
  }

  function emitUndoChange(scope) {
    const snapshot = scope ? (undoSnapshots.get(scope) || null) : null;
    const detail = { scope: scope || latestUndoScope, snapshot };
    for (const fn of [...listeners]) {
      try { fn(detail); } catch {}
    }
    try {
      if (typeof global.dispatchEvent === "function") {
        if (typeof global.CustomEvent === "function") {
          global.dispatchEvent(new global.CustomEvent(EVENT_NAME, { detail }));
        } else if (typeof global.Event === "function") {
          global.dispatchEvent(new global.Event(EVENT_NAME));
        }
      }
    } catch {}
  }

  function onUndoChange(handler) {
    if (typeof handler !== "function") return () => {};
    listeners.add(handler);
    return () => listeners.delete(handler);
  }

  function isInteractive() {
    if (typeof customConfirmHandler === "function") return true;
    const doc = global.document;
    if (!doc || !doc.body || typeof doc.createElement !== "function") return false;
    const probe = doc.getElementById?.(DIALOG_ID) || doc.createElement("dialog");
    return Boolean(probe && typeof probe.showModal === "function");
  }

  function restoreFocus(node) {
    if (!node || typeof node.focus !== "function") return;
    if (node.isConnected === false) return;
    try { node.focus({ preventScroll: true }); } catch { try { node.focus(); } catch {} }
  }

  function ensureDialogElement() {
    const doc = global.document;
    if (!doc || !doc.body || typeof doc.createElement !== "function") return null;
    let dialog = doc.getElementById?.(DIALOG_ID) || null;
    if (!dialog) {
      dialog = doc.createElement("dialog");
      dialog.id = DIALOG_ID;
      dialog.className = "preset-diff-dialog";
      dialog.setAttribute("aria-labelledby", "presetDiffTitle");
      dialog.setAttribute("aria-describedby", "presetDiffDesc");
      doc.body.appendChild(dialog);
    }
    if (!dialog.dataset?.presetDiffWired) {
      dialog.dataset.presetDiffWired = "1";
      dialog.addEventListener("cancel", event => {
        event.preventDefault();
        closeDiffDialog(false);
      });
      dialog.addEventListener("close", () => {
        if (activeDialogResolve) closeDiffDialog(false);
      });
      dialog.addEventListener("click", event => {
        if (event.target === dialog) {
          const bounds = dialog.getBoundingClientRect?.();
          if (!bounds || event.clientX < bounds.left || event.clientX > bounds.right
              || event.clientY < bounds.top || event.clientY > bounds.bottom) {
            closeDiffDialog(false);
          }
          return;
        }
        const cancelBtn = event.target?.closest?.("[data-preset-diff-cancel]");
        if (cancelBtn) {
          closeDiffDialog(false);
          return;
        }
        const confirmBtn = event.target?.closest?.("[data-preset-diff-confirm]");
        if (confirmBtn) {
          closeDiffDialog(true);
        }
      });
    }
    return dialog;
  }

  function closeDiffDialog(confirmed) {
    const resolve = activeDialogResolve;
    const returnFocus = activeDialogReturnFocus;
    activeDialogResolve = null;
    activeDialogReturnFocus = null;
    const dialog = global.document?.getElementById?.(DIALOG_ID);
    if (dialog && dialog.open && typeof dialog.close === "function") {
      try { dialog.close(confirmed ? "confirm" : "cancel"); } catch {}
    }
    restoreFocus(returnFocus);
    if (typeof resolve === "function") resolve(Boolean(confirmed));
  }

  function buildDiffDialogMarkup({ presetLabel, presetDesc, diff, applyNote }) {
    const rowsHtml = diff.map(row => `
      <tr class="preset-diff-row">
        <th scope="row" class="preset-diff-field">${escapeHtml(row.label)}</th>
        <td class="preset-diff-before" data-label="当前值"><span>${escapeHtml(row.beforeText)}</span></td>
        <td class="preset-diff-arrow" aria-hidden="true">→</td>
        <td class="preset-diff-after" data-label="预设值"><strong>${escapeHtml(row.afterText)}</strong></td>
      </tr>`).join("");

    return `<div class="preset-diff-card">
      <header class="preset-diff-head">
        <span class="preset-diff-mark" aria-hidden="true"><i data-lucide="sparkles"></i></span>
        <div class="preset-diff-head-copy">
          <h2 id="presetDiffTitle">确认应用「${escapeHtml(presetLabel || "场景预设")}」？</h2>
          <p id="presetDiffDesc">${escapeHtml(presetDesc || `以下 ${diff.length} 项设置将会更新，未列出的设置保持原样；应用后随时可一键撤销。`)}</p>
        </div>
        <button type="button" class="preset-diff-close" data-preset-diff-cancel aria-label="关闭预设对比弹窗" title="关闭（Esc）">
          <i data-lucide="x" aria-hidden="true"></i>
        </button>
      </header>
      <div class="preset-diff-body">
        <div class="preset-diff-summary-bar">
          <span>共调整 <strong>${diff.length}</strong> 项设置</span>
          <span>其余未改动项不刷屏</span>
        </div>
        <div class="preset-diff-table-wrap" tabindex="0" role="region" aria-label="预设改动前后对比表">
          <table class="preset-diff-table">
            <thead>
              <tr>
                <th scope="col">配置项</th>
                <th scope="col">当前值</th>
                <th scope="col" class="preset-diff-arrow-col"><span class="sr-only">变更为</span></th>
                <th scope="col">应用后</th>
              </tr>
            </thead>
            <tbody>${rowsHtml}</tbody>
          </table>
        </div>
        ${applyNote ? `<p class="preset-diff-note">${escapeHtml(applyNote)}</p>` : ""}
      </div>
      <footer class="preset-diff-actions">
        <button type="button" class="button small" data-preset-diff-cancel>取消</button>
        <button type="button" class="button primary small" data-preset-diff-confirm>确认应用（${diff.length} 项）</button>
      </footer>
    </div>`;
  }

  function openDiffDialog({
    presetLabel = "场景预设",
    presetDesc = "",
    diff = [],
    applyNote = "应用前会自动记下当前快照，应用后点一下「撤销上次预设改动」即可原样还原。",
    triggerElement = null,
  } = {}) {
    if (!Array.isArray(diff) || !diff.length) return Promise.resolve(false);
    if (typeof customConfirmHandler === "function") {
      return Promise.resolve(customConfirmHandler({ presetLabel, presetDesc, diff, applyNote }));
    }
    const dialog = ensureDialogElement();
    if (!dialog || typeof dialog.showModal !== "function") {
      return Promise.resolve(true);
    }
    if (activeDialogResolve) closeDiffDialog(false);

    activeDialogReturnFocus = triggerElement
      || (global.document?.activeElement && global.document.activeElement !== global.document.body
        ? global.document.activeElement
        : null);

    dialog.innerHTML = buildDiffDialogMarkup({ presetLabel, presetDesc, diff, applyNote });
    try {
      const pending = [...(dialog?.querySelectorAll?.("[data-lucide]:not(svg)") || [])];
      if (pending.length) global.lucide?.createIcons?.({ nodes: pending, root: { querySelectorAll: s => (s === "[data-lucide]" ? pending : []) }, attrs: { "aria-hidden": "true" } });
    } catch {}

    return new Promise(resolve => {
      activeDialogResolve = resolve;
      try {
        dialog.showModal();
      } catch {
        activeDialogResolve = null;
        activeDialogReturnFocus = null;
        resolve(true);
        return;
      }
      const confirmBtn = dialog.querySelector?.("[data-preset-diff-confirm]");
      const cancelBtn = dialog.querySelector?.("[data-preset-diff-cancel]");
      (confirmBtn || cancelBtn)?.focus?.({ preventScroll: true });
    });
  }

  function captureSnapshot({
    scope = "default",
    presetId = "",
    presetLabel = "场景预设",
    diff = [],
    dirtyFields = null,
    onRestore = null,
  } = {}) {
    const dirtySet = dirtyFields && typeof dirtyFields !== "string" && typeof dirtyFields.has === "function"
      ? dirtyFields
      : new Set(dirtyFields && typeof dirtyFields !== "string" && typeof dirtyFields[Symbol.iterator] === "function"
        ? dirtyFields
        : []);
    return {
      id: `preset-snap-${++snapshotSequence}`,
      scope: String(scope || "default"),
      presetId: String(presetId || ""),
      presetLabel: String(presetLabel || "场景预设"),
      appliedAt: Date.now(),
      changes: diff.map(row => ({
        field: row.field,
        label: row.label,
        before: cloneValue(row.before),
        after: cloneValue(row.after),
        beforeText: row.beforeText,
        afterText: row.afterText,
        wasDirty: dirtySet.has(row.field),
      })),
      onRestore: typeof onRestore === "function" ? onRestore : null,
    };
  }

  function hideFloatingUndoBar() {
    if (floatingBarTimer) {
      clearTimeout(floatingBarTimer);
      floatingBarTimer = null;
    }
    const bar = global.document?.getElementById?.(FLOATING_BAR_ID);
    if (bar) {
      bar.hidden = true;
      bar.dataset.undoScope = "";
    }
  }

  function showFloatingUndoBar(snapshot) {
    const doc = global.document;
    if (!doc || !doc.body || typeof doc.createElement !== "function" || !snapshot) return;
    let bar = doc.getElementById?.(FLOATING_BAR_ID) || null;
    if (!bar) {
      bar = doc.createElement("div");
      bar.id = FLOATING_BAR_ID;
      bar.className = "preset-undo-floating";
      bar.setAttribute("role", "status");
      bar.setAttribute("aria-live", "polite");
      bar.addEventListener("click", event => {
        const undoBtn = event.target?.closest?.("[data-preset-undo-action]");
        if (undoBtn) {
          const targetScope = undoBtn.getAttribute("data-preset-undo-action") || bar.dataset.undoScope;
          void undoLast(targetScope);
          return;
        }
        if (event.target?.closest?.("[data-preset-undo-dismiss]")) {
          hideFloatingUndoBar();
        }
      });
      doc.body.appendChild(bar);
    }
    bar.dataset.undoScope = snapshot.scope;
    bar.innerHTML = `<span class="preset-undo-floating-text">已应用「<strong>${escapeHtml(snapshot.presetLabel)}</strong>」（更新 ${snapshot.changes.length} 项）</span>
      <div class="preset-undo-floating-actions">
        <button type="button" class="button small primary" data-preset-undo-action="${escapeHtml(snapshot.scope)}">撤销上次预设改动</button>
        <button type="button" class="preset-undo-dismiss" data-preset-undo-dismiss aria-label="关闭撤销提示">×</button>
      </div>`;
    bar.hidden = false;
    if (floatingBarTimer) clearTimeout(floatingBarTimer);
    floatingBarTimer = setTimeout(() => {
      floatingBarTimer = null;
      if (bar && !bar.hidden) bar.hidden = true;
    }, 15000);
    floatingBarTimer?.unref?.();
  }

  function renderUndoBanner(scope) {
    const key = String(scope || "default");
    const snapshot = undoSnapshots.get(key);
    if (!snapshot || !snapshot.changes.length) return "";
    return `<div class="preset-undo-banner" data-preset-undo-banner="${escapeHtml(key)}" role="status" aria-live="polite">
      <div class="preset-undo-banner-copy">
        <span class="preset-undo-banner-dot" aria-hidden="true"></span>
        <span>已应用「<strong>${escapeHtml(snapshot.presetLabel)}</strong>」（调整 ${snapshot.changes.length} 项），不满意可一键还原。</span>
      </div>
      <div class="preset-undo-banner-actions">
        <button type="button" class="button small" data-preset-undo="${escapeHtml(key)}">撤销上次预设改动</button>
      </div>
    </div>`;
  }

  async function applyPresetWithDiff({
    scope = "default",
    presetId = "",
    presetLabel = "场景预设",
    presetDesc = "",
    applyNote = "",
    currentValues = {},
    targetValues = {},
    fieldSpecs = {},
    dirtyFields = null,
    onApply = null,
    onRestore = null,
    triggerElement = null,
    notify = null,
    showFloating = true,
  } = {}) {
    const diff = computePresetDiff(currentValues, targetValues, fieldSpecs);
    const speak = typeof notify === "function"
      ? notify
      : (msg => { try { global.CompanionToast?.(msg); } catch {} });

    if (!diff.length) {
      const msg = `当前设置已与「${presetLabel}」一致，无需改动。`;
      speak(msg);
      return { applied: false, reason: "no_change", diff: [], snapshot: null };
    }

    const confirmed = await openDiffDialog({
      presetLabel,
      presetDesc,
      diff,
      applyNote: applyNote || undefined,
      triggerElement,
    });

    if (!confirmed) {
      return { applied: false, reason: "cancelled", diff, snapshot: null };
    }

    const snapshot = captureSnapshot({
      scope,
      presetId,
      presetLabel,
      diff,
      dirtyFields,
      onRestore,
    });

    const patch = Object.fromEntries(diff.map(row => [row.field, cloneValue(row.after)]));
    if (typeof onApply === "function") {
      const applyResult = await onApply(patch, diff, snapshot);
      if (applyResult === false) {
        return { applied: false, reason: "apply_failed", diff, snapshot: null };
      }
    }

    undoSnapshots.set(snapshot.scope, snapshot);
    latestUndoScope = snapshot.scope;
    emitUndoChange(snapshot.scope);
    if (showFloating) showFloatingUndoBar(snapshot);
    return { applied: true, reason: "applied", diff, snapshot };
  }

  function recordAppliedSnapshot({
    scope = "default",
    presetId = "",
    presetLabel = "场景预设",
    diff = [],
    dirtyFields = null,
    onRestore = null,
    meta = null,
    showFloating = true,
  } = {}) {
    if (!Array.isArray(diff) || !diff.length) return null;
    const snapshot = captureSnapshot({
      scope,
      presetId,
      presetLabel,
      diff,
      dirtyFields,
      onRestore,
    });
    if (meta && typeof meta === "object") {
      snapshot.meta = cloneValue(meta);
    }
    undoSnapshots.set(snapshot.scope, snapshot);
    latestUndoScope = snapshot.scope;
    emitUndoChange(snapshot.scope);
    if (showFloating) showFloatingUndoBar(snapshot);
    return snapshot;
  }

  async function undoLast(scope) {
    const key = String(scope || latestUndoScope || "default");
    const snapshot = undoSnapshots.get(key);
    if (!snapshot) return { undone: false, reason: "empty", restoredFields: [] };

    const restorePatch = Object.fromEntries(
      snapshot.changes.map(item => [item.field, cloneValue(item.before)]),
    );
    const restoredFields = snapshot.changes.map(item => item.field);

    if (typeof snapshot.onRestore === "function") {
      const result = await snapshot.onRestore(restorePatch, snapshot);
      if (result === false) {
        return { undone: false, reason: "restore_failed", restoredFields: [] };
      }
    }

    undoSnapshots.delete(key);
    if (latestUndoScope === key) {
      latestUndoScope = "";
      hideFloatingUndoBar();
    }
    emitUndoChange(key);
    try {
      global.CompanionToast?.(`已撤销「${snapshot.presetLabel}」预设，${restoredFields.length} 项设置已还原。`);
    } catch {}
    return { undone: true, reason: "undone", snapshot, restorePatch, restoredFields };
  }

  function getUndoState(scope) {
    const key = String(scope || latestUndoScope || "default");
    return undoSnapshots.get(key) || null;
  }

  function clearUndo(scope) {
    if (scope) {
      const key = String(scope);
      if (!undoSnapshots.has(key)) return;
      undoSnapshots.delete(key);
      if (latestUndoScope === key) {
        latestUndoScope = "";
        hideFloatingUndoBar();
      }
      emitUndoChange(key);
      return;
    }
    if (!undoSnapshots.size) return;
    undoSnapshots.clear();
    latestUndoScope = "";
    hideFloatingUndoBar();
    emitUndoChange("");
  }

  if (typeof global.addEventListener === "function") {
    global.addEventListener("companion:scope-changed", () => {
      clearUndo();
    });
  }

  const api = {
    DIALOG_ID,
    FLOATING_BAR_ID,
    EVENT_NAME,
    FIELD_DICTIONARY,
    GENERIC_ENUM_LABELS,
    SCENARIO_PRESETS,
    isRawEnglishKey,
    formatHumanLabel,
    formatHumanValue,
    computePresetDiff,
    openDiffDialog,
    closeDiffDialog,
    captureSnapshot,
    recordAppliedSnapshot,
    applyPresetWithDiff,
    undoLast,
    getUndoState,
    clearUndo,
    renderUndoBanner,
    showFloatingUndoBar,
    hideFloatingUndoBar,
    onUndoChange,
    isInteractive,
    setConfirmHandler(handler) {
      customConfirmHandler = typeof handler === "function" ? handler : null;
    },
    _resetForTest() {
      customConfirmHandler = null;
      activeDialogResolve = null;
      activeDialogReturnFocus = null;
      clearUndo();
    },
  };

  global.CompanionPresetDiffUndo = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
