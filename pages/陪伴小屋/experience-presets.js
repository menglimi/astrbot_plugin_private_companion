/* 陪伴小屋「🌿 经典原味 ↔ ✨ 灵动升级 2.0」体验预设单一真源内核。
 *
 * 设计契约：
 * - 纯声明式配方，绝不新增后端全局黑盒总开关；
 * - 单调「只升不降」护航：用户已调至更高档的配置（如充实全天、活泼/跳跃联想、自然距离引用）
 *   自动归入保留区且默认不勾选，绝不反向降级；个人口味项（回复篇幅倾向）不纳入强制覆盖；
 * - 显式作用域与遮蔽透明：私聊/群聊明确展示并可切换写入层（角色默认 / 当前会话），
 *   实时侦测 shadowed_window_fields 并支持一键清理本窗口旧覆盖；群聊绝不跨会话修改私聊作息；
 * - 三层轻负担对比窗：第一层核心活人感（逐项复选）、第二层可选进阶体验（进阶体验扩展项按需选配）、
 *   第三层已自动生效能力（只读安心条 + 直达 Laya 控制中心）；
 * - 无损持久化撤销：群聊防抖覆写前完整记录全部 11 项底层参数，快照落盘 localStorage 跨刷新留存，
 *   撤销失败时保留快照支持重试，报错后弹窗按钮可重新拉取并重试。 */
"use strict";
window.CompanionExperiencePresets = (() => {
  const esc = v => String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

  /* 有序挡位单调阶梯（仅在「灵动升级」时启用“只升不降”保护；切回经典原味时正常允许回退）。 */
  const MONOTONIC_TIERS = Object.freeze({
    planning_density: Object.freeze({ sparse: 1, balanced: 2, full_day: 3 }),
    attention_drift_level: Object.freeze({ off: 0, subtle: 1, lively: 2, scattered: 3 }),
    attention_anchor_policy: Object.freeze({ strict: 1, balanced: 2, loose: 3 }),
    reply_quote_policy: Object.freeze({ classic: 1, smart_gap: 2, probabilistic: 3 }),
    group_auto_quote_policy: Object.freeze({ never: 0, auto: 1, smart_gap: 2, probabilistic: 3 }),
  });

  /* 群聊防抖预设会同时覆写以下 10 项底层参数；撤销前必须全量快照以保证自定义/关闭状态零损还原。 */
  const GROUP_DEBOUNCE_CONCRETE_KEYS = Object.freeze([
    "group_debounce_enabled",
    "group_debounce_min_ms",
    "group_debounce_max_ms",
    "group_debounce_total_ms",
    "group_burst_enabled",
    "group_burst_merge_scope",
    "group_burst_window_seconds",
    "group_burst_rate_threshold",
    "group_burst_merge_seconds",
    "group_burst_max_messages",
  ]);

  /* 仅当后端字段列表里存在时才纳入对比的较新字段（兼容旧版本或精简测试夹具）。 */
  const OPTIONAL_SCHEMA_CORE_FIELDS = new Set([
    "group_auto_quote_policy",
    "attention_anchor_policy",
  ]);

  const EXPERIENCE_PRESETS = Object.freeze([
    Object.freeze({
      id: "classic_original",
      icon: "🌿",
      title: "经典原味",
      subtitle: "Classic · 熟悉稳健",
      badge: "熟悉稳健",
      tagline: "完全沿用经典互动节奏与表达风格，随时可无缝切换",
      modalTitle: "切回「经典原味」",
      summary: "采用标准群聊防抖、温和提示空气护栏、默认关闭触发引用（经典固定策略）、保留动作括号、关闭话题联想、睡眠延后 15 分钟与结构化状态；个人篇幅偏好保持不变。",
      highlights: Object.freeze([
        "标准群聊防抖 · 温和提示护栏",
        "经典固定引用 · 保留动作括号",
        "睡眠延后 15 分钟 · 结构化状态",
      ]),
      patches: Object.freeze([
        Object.freeze({
          group: "conversation.presentation",
          changes: Object.freeze({
            group_debounce_preset: "standard",
            group_air_guard_mode: "prompt_hint",
            reply_quote_enabled: false,
            reply_quote_policy: "classic",
            group_auto_quote_policy: "auto",
            strip_action_brackets_enabled: false,
            attention_drift_level: "off",
          }),
        }),
        Object.freeze({
          group: "life",
          changes: Object.freeze({
            rest_sleep_action: "defer_15m",
          }),
        }),
        Object.freeze({
          group: "role.state",
          changes: Object.freeze({
            planning_density: "sparse",
            state_projection_style: "structured",
          }),
        }),
      ]),
    }),
    Object.freeze({
      id: "natural_upgraded",
      icon: "✨",
      title: "灵动升级",
      subtitle: "自然活人体验升级 · 推荐",
      badge: "推荐升级",
      tagline: "更懂读空气、更自然接话，像住在身边的真实伙伴",
      modalTitle: "升级到「灵动升级」",
      summary: "按需补齐自然群聊节奏、去括号舞台腔、真睡到醒与体感表达；你已调到更高档的设置会自动保留，绝不反向降级，刷新页面后仍可一键撤销。",
      highlights: Object.freeze([
        "群聊情景防抖 · 硬节奏防话痨",
        "自然距离引用 · 清理动作括号",
        "真睡到醒补看 · 均衡日常 · 体感短语",
      ]),
      patches: Object.freeze([
        Object.freeze({
          group: "conversation.presentation",
          changes: Object.freeze({
            group_debounce_preset: "smart_natural",
            group_air_guard_mode: "hard_debt",
            reply_quote_enabled: true,
            reply_quote_policy: "probabilistic",
            group_auto_quote_policy: "probabilistic",
            strip_action_brackets_enabled: true,
            attention_drift_level: "subtle",
            attention_anchor_policy: "balanced",
          }),
        }),
        Object.freeze({
          group: "life",
          changes: Object.freeze({
            rest_sleep_action: "hold_until_wake",
          }),
        }),
        Object.freeze({
          group: "role.state",
          changes: Object.freeze({
            planning_density: "balanced",
            state_projection_style: "embodied_prose",
          }),
        }),
      ]),
    }),
  ]);

  /* 第二层：可选进阶体验扩展项（严格遵循最小惊讶原则，默认不勾选，由用户按需选配）。 */
  const TALK_VALUE_OPTIONS = Object.freeze([
    Object.freeze({ value: 0.15, label: "安静 0.15" }),
    Object.freeze({ value: 0.35, label: "适中 0.35 · 推荐" }),
    Object.freeze({ value: 0.6, label: "活跃 0.60" }),
  ]);

  const OPTIONAL_ADDONS = Object.freeze([
    Object.freeze({
      id: "group_talk_value",
      group: "conversation.presentation",
      title: "群聊自然旁听与搭话活跃度",
      description: "没人专门 @ 她时，按节奏顺手看一眼群里在聊什么、遇合适话头随口接一句；自带轮数冷却，不会连着抢话刷屏。",
      defaultChoice: 0.35,
      choices: TALK_VALUE_OPTIONS,
    }),
    Object.freeze({
      id: "post_reply_sticker",
      group: "host.laya_runtime",
      title: "群聊回复后顺手配表情包",
      description: "群里发完文字回复后，用本地表情库瞬间挑一张契合语气的表情包跟在后面（不额外调大模型；遇严肃语境或对方拒收时自动收手）。",
    }),
    Object.freeze({
      id: "group_tool_economy",
      group: "host.group_tool_budget",
      title: "群聊工具按需延迟检索与无损省流",
      description: "压低群聊工具列表体积并无损折叠超长历史工具返回值，稳住高缓存命中率且可随时按句柄回查原文。",
    }),
    Object.freeze({
      id: "laya_private_debounce",
      group: "conversation.presentation",
      privateOnly: true,
      requiresLayaReady: true,
      title: "私聊连续输入启用 Laya 语义补话",
      description: "检测到你的 Laya 决策通道已就绪；开启后私聊连发短句时会智能判断话是否说完，减少抢答打断。",
    }),
  ]);

  /* 第三层：已自动生效的底层活人能力（零冗余开关，只读安心展示）。 */
  const AUTO_ACTIVE_CAPABILITIES = Object.freeze([
    "语义风格贴合",
    "群聊熟词与黑话理解",
    "跨会话近期心绪延续",
    "渐进式流式语音",
    "日常防单调节奏",
  ]);

  const EXPERIENCE_GROUP_LABELS = Object.freeze({
    "conversation.presentation": "对话与表达节奏",
    life: "作息与睡眠策略",
    "role.state": "日程与状态融入",
    "host.group_tool_budget": "群聊提速与省流（全局）",
    "host.laya_runtime": "回复后表情补片（全局）",
  });

  const EXPERIENCE_FIELD_LABELS = Object.freeze({
    group_debounce_preset: "群聊防抖预设档位",
    group_air_guard_mode: "空气护栏约束方式",
    reply_quote_enabled: "引用触发消息",
    reply_quote_policy: "群聊消息引用策略",
    group_auto_quote_policy: "群聊自动引用策略",
    strip_action_brackets_enabled: "自动清理动作戏括号",
    reply_length_preference: "回复篇幅倾向",
    attention_drift_level: "话题联想活泼度",
    attention_anchor_policy: "话题联想收束方式",
    group_talk_value: "群聊自然旁听与搭话活跃度",
    private_debounce_semantic_mode: "私聊语义防抖模式",
    rest_sleep_action: "睡着后收到消息怎么处理",
    planning_density: "每日日程安排密度",
    state_projection_style: "状态融入对话的方式",
    post_reply_sticker_enabled: "群聊回复后顺手配表情包",
    group_tool_discovery_enabled: "群聊工具按需延迟检索",
    tool_result_compaction_preset: "超长工具结果折叠档位",
  });

  const EXPERIENCE_VALUE_LABELS = Object.freeze({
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
    }),
    group_auto_quote_policy: Object.freeze({
      auto: "自动（默认）",
      probabilistic: "自然距离引用（按楼层与间隔灵动决定）",
      always: "总是引用",
      never: "从不自动引用",
    }),
    reply_length_preference: Object.freeze({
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
      structured: "结构化字段（经典）",
      embodied_prose: "第一人称体感短语",
    }),
    tool_result_compaction_preset: Object.freeze({
      off: "关闭",
      conservative_lossless: "保守无损折叠（可回查原文）",
    }),
  });

  /* 三层渐进式视图字段归属声明（通过 CompanionConfigTiers.registerFieldTiers 真实生效）。 */
  const EXPERIENCE_FIELD_TIERS = Object.freeze({
    "conversation.presentation": Object.freeze({
      reply_length_preference: "core",
      max_segments: "core",
      reply_quote_enabled: "advanced",
      group_debounce_preset: "advanced",
      group_air_guard_mode: "advanced",
      reply_quote_policy: "advanced",
      group_auto_quote_policy: "advanced",
      strip_action_brackets_enabled: "advanced",
      attention_drift_level: "advanced",
      attention_anchor_policy: "advanced",
      group_attention_drift_level: "advanced",
      group_attention_anchor_policy: "advanced",
      group_talk_value: "advanced",
      group_natural_view_without_laya_enabled: "expert",
    }),
    "image.output": Object.freeze({
      chat_image_enabled: "core",
    }),
    life: Object.freeze({
      timezone_mode: "core",
      timezone: "core",
      rest_sleep_action: "advanced",
      sleep_timezone: "expert",
    }),
    "proactive.contact": Object.freeze({
      quiet_timezone: "expert",
    }),
    "role.state": Object.freeze({
      planning_timezone: "core",
      planning_density: "advanced",
      state_projection_style: "expert",
    }),
  });

  const GROUP_TIER_ALIASES = Object.freeze({
    "conversation.image_output": "image.output",
    "role.life": "life",
  });

  function resolveExperienceFieldTier(group, field) {
    if (!group || !field) return "";
    const canonicalGroup = GROUP_TIER_ALIASES[group] || group;
    const table = EXPERIENCE_FIELD_TIERS[canonicalGroup];
    return table && Object.hasOwn(table, field) ? table[field] : "";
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
  const UNDO_STORAGE_PREFIX = "companion.experience.undo.v2:";
  const UNDO_TTL_MS = 24 * 60 * 60 * 1000;
  const undoByScope = new Map();
  let cachedLive = { scopeKey: "", status: null, updatedAt: 0, promise: null };
  const listeners = new Set();

  function getBrowserStorage() {
    try {
      if (typeof window !== "undefined" && window.localStorage) return window.localStorage;
    } catch (_) {}
    return null;
  }

  function undoStorageKey(scopeKey) {
    const id = product()?.identity?.() || {};
    const inst = typeof id.installation_id === "string" ? id.installation_id : "";
    const op = typeof id.operator_id === "string" ? id.operator_id : "";
    return `${UNDO_STORAGE_PREFIX}${inst}|${op}|${scopeKey || ""}`;
  }

  function saveUndoSnapshot(scopeKey, snap) {
    if (!scopeKey || !snap?.entries?.length) return;
    const record = { ...snap, savedAt: Date.now() };
    undoByScope.set(scopeKey, record);
    const storage = getBrowserStorage();
    if (storage) {
      try { storage.setItem(undoStorageKey(scopeKey), JSON.stringify(record)); } catch (_) {}
    }
  }

  function deleteUndoSnapshot(scopeKey) {
    if (!scopeKey) return;
    undoByScope.delete(scopeKey);
    const storage = getBrowserStorage();
    if (storage) {
      try { storage.removeItem(undoStorageKey(scopeKey)); } catch (_) {}
    }
  }

  function loadUndoSnapshot(scopeKey) {
    if (!scopeKey) return null;
    const mem = undoByScope.get(scopeKey);
    if (mem) {
      if (mem.savedAt && (Date.now() - mem.savedAt) > UNDO_TTL_MS) {
        deleteUndoSnapshot(scopeKey);
        return null;
      }
      return mem;
    }
    const storage = getBrowserStorage();
    if (!storage) return null;
    try {
      const raw = storage.getItem(undoStorageKey(scopeKey));
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || !Array.isArray(parsed.entries) || !parsed.entries.length) {
        storage.removeItem(undoStorageKey(scopeKey));
        return null;
      }
      if (parsed.savedAt && (Date.now() - parsed.savedAt) > UNDO_TTL_MS) {
        storage.removeItem(undoStorageKey(scopeKey));
        return null;
      }
      undoByScope.set(scopeKey, parsed);
      return parsed;
    } catch (_) {
      return null;
    }
  }

  function notifyListeners() {
    for (const listener of listeners) {
      try { listener({ status: cachedLive.status, undo: getLastExperienceUndo() }); } catch (_) {}
    }
  }

  function subscribe(listener) {
    if (typeof listener !== "function") return () => {};
    listeners.add(listener);
    return () => listeners.delete(listener);
  }

  const product = () => (typeof window !== "undefined" ? window.CompanionProduct : null);
  const activeScope = () => product()?.scopeKey?.() || "";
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

  function formatExperienceValue(field, value) {
    if (typeof value === "boolean") return value ? "开启" : "关闭";
    if (field === "group_talk_value") {
      const n = Number(value);
      if (!Number.isFinite(n) || n <= 0) return "关闭（仅被叫到时回复）";
      if (Math.abs(n - 0.15) < 0.005) return "安静旁听（0.15）";
      if (Math.abs(n - 0.35) < 0.005) return "自然适中（0.35 · 推荐）";
      if (Math.abs(n - 0.6) < 0.005) return "热心活跃（0.60）";
      return `自然活跃度 ${n.toFixed(2)}`;
    }
    if (value == null || value === "") return "默认设置";
    const dict = EXPERIENCE_VALUE_LABELS[field];
    if (dict && Object.hasOwn(dict, String(value))) return dict[String(value)];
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
    const role = p?.role?.() || {};
    const target = p?.target?.() || null;
    const selection = typeof p?.selection === "function" ? p.selection() : null;
    const rel = path => {
      if (typeof path !== "string" || !path) return "";
      if (typeof p?.relative === "function") return p.relative(path);
      return path.replace(/^\/astrbot_plugin_private_companion\//, "").replace(/^\/+/, "");
    };
    const scopeKind = target?.scope_kind || "";
    const isGroup = scopeKind === "group";
    const concreteWindow = Boolean(
      target
      && (!selection || !selection.target_id || selection.target_id === target.target_id)
      && target.participant_id !== "*"
      && target.group_id !== "*"
      && (target.target_id || target.participant_id || target.group_id),
    );
    const windowRole = concreteWindow && !isGroup && typeof p?.windowRole === "function" ? p.windowRole() : null;
    const replyPath = windowRole?.reply_api || role.reply_api;
    /* P0-2：群聊的 config_api 是借用的私聊窗口路由，绝不可用于群聊灵动预设写入私聊作息！ */
    const configApiBorrowed = Boolean(role.config_api_borrowed || isGroup);
    const windowTitle = concreteWindow
      ? (typeof p?.targetLabel === "function" ? p.targetLabel(target) : (target.display_name || target.name || target.group_id || target.participant_id || "当前会话"))
      : "";
    return {
      reply: rel(replyPath),
      config: configApiBorrowed ? "" : rel(role.config_api),
      state: isGroup ? "" : rel(role.state_api),
      hostOptions: "host-options",
      scopeKind,
      isGroup,
      configApiBorrowed,
      concreteWindow,
      windowTitle: String(windowTitle || ""),
    };
  }

  function defaultWriteLayerFor(routes) {
    if (!routes) return "role";
    if (routes.isGroup) return routes.concreteWindow ? "window" : "role";
    return "role";
  }

  function layerLabelFor(group, writeLayer, routes) {
    if (group === "conversation.presentation") {
      if (writeLayer === "window") return routes?.isGroup ? "本群覆盖" : "本会话覆盖";
      return "角色默认";
    }
    if (group === "life") return "本私聊窗口";
    if (group === "role.state") return "角色默认";
    if (group === "host.group_tool_budget" || group === "host.laya_runtime") return "全局宿主";
    return "";
  }

  async function readExperienceGroup(group, routes, { layer = "" } = {}) {
    if (group === "conversation.presentation") {
      if (!routes.reply) {
        return {
          available: false, settings: {}, fields: null, token: "", layer: layer || "",
          shadowedWindowFields: [], shadowedWindows: [], windowOverrideFields: [], layaReady: false,
        };
      }
      const query = layer === "role" || layer === "window" ? { layer } : undefined;
      const raw = unwrapEnvelope(await req("GET", routes.reply, query));
      const semLaya = raw?.private_debounce_semantic_status?.laya;
      const cadLaya = raw?.passive_cadence_status?.laya;
      return {
        available: true,
        settings: raw?.settings || {},
        fields: raw?.fields || null,
        token: typeof raw?.edit_token === "string" ? raw.edit_token : "",
        layer: raw?.configuration_layer || raw?.scope || layer || "",
        shadowedWindowFields: Array.isArray(raw?.shadowed_window_fields) ? raw.shadowed_window_fields : [],
        shadowedWindows: Array.isArray(raw?.shadowed_windows) ? raw.shadowed_windows : [],
        windowOverrideFields: Array.isArray(raw?.window_override_fields) ? raw.window_override_fields : [],
        layaReady: Boolean(semLaya?.ready || cadLaya?.ready),
      };
    }
    if (group === "life") {
      if (!routes.config || routes.isGroup || routes.configApiBorrowed) {
        return { available: false, settings: {}, fields: null, token: "" };
      }
      const raw = unwrapEnvelope(await req("GET", routes.config, { sections: "life" }));
      const sec = raw?.sections?.life || null;
      return {
        available: Boolean(sec),
        settings: sec?.settings || {},
        fields: sec?.fields || null,
        token: typeof sec?.edit_token === "string" ? sec.edit_token : "",
      };
    }
    if (group === "role.state") {
      if (!routes.state || routes.isGroup) {
        return { available: false, settings: {}, fields: null, token: "" };
      }
      const raw = unwrapEnvelope(await req("GET", routes.state));
      return {
        available: Boolean(raw?.settings),
        settings: raw?.settings || {},
        fields: null,
        token: typeof raw?.role_edit_token === "string" ? raw.role_edit_token : "",
      };
    }
    if (group === "host.group_tool_budget" || group === "host.laya_runtime") {
      if (!routes.hostOptions) return { available: false, settings: {}, fields: null, token: "" };
      const raw = unwrapEnvelope(await req("GET", routes.hostOptions));
      if (group === "host.group_tool_budget") {
        const budget = raw?.group_tool_budget;
        const hasEconomy = Boolean(budget && typeof budget === "object"
          && Object.hasOwn(budget, "group_tool_discovery_enabled")
          && Object.hasOwn(budget, "tool_result_compaction_preset"));
        return {
          available: hasEconomy,
          settings: hasEconomy ? budget : {},
          fields: null,
          token: typeof raw?.edit_tokens?.group_tool_budget === "string" ? raw.edit_tokens.group_tool_budget : "",
        };
      }
      const layaRuntime = raw?.laya_runtime;
      const hasLayaRuntime = Boolean(layaRuntime && typeof layaRuntime === "object"
        && Object.hasOwn(layaRuntime, "post_reply_sticker_enabled"));
      return {
        available: hasLayaRuntime,
        settings: hasLayaRuntime ? layaRuntime : {},
        fields: null,
        token: typeof raw?.edit_tokens?.laya_runtime === "string" ? raw.edit_tokens.laya_runtime : "",
      };
    }
    return { available: false, settings: {}, fields: null, token: "" };
  }

  async function readExperienceLiveState({ writeLayer = "" } = {}) {
    const scopeKey = activeScope();
    const routes = roleRoutesForExperience();
    const resolvedLayer = writeLayer === "role" || writeLayer === "window"
      ? writeLayer
      : defaultWriteLayerFor(routes);
    const [reply, life, state, hostRaw] = await Promise.all([
      readExperienceGroup("conversation.presentation", routes, { layer: resolvedLayer }).catch(() => ({
        available: false, settings: {}, fields: null, token: "", layer: resolvedLayer,
        shadowedWindowFields: [], shadowedWindows: [], windowOverrideFields: [], layaReady: false,
      })),
      readExperienceGroup("life", routes).catch(() => ({ available: false, settings: {}, fields: null, token: "" })),
      readExperienceGroup("role.state", routes).catch(() => ({ available: false, settings: {}, fields: null, token: "" })),
      routes.hostOptions
        ? req("GET", routes.hostOptions).then(unwrapEnvelope).catch(() => null)
        : Promise.resolve(null),
    ]);
    const budget = hostRaw?.group_tool_budget;
    const hasEconomy = Boolean(budget && typeof budget === "object"
      && Object.hasOwn(budget, "group_tool_discovery_enabled")
      && Object.hasOwn(budget, "tool_result_compaction_preset"));
    const layaRt = hostRaw?.laya_runtime;
    const hasLayaRt = Boolean(layaRt && typeof layaRt === "object"
      && Object.hasOwn(layaRt, "post_reply_sticker_enabled"));
    return {
      scopeKey,
      routes,
      writeLayer: resolvedLayer,
      groups: {
        "conversation.presentation": reply,
        life,
        "role.state": state,
        "host.group_tool_budget": {
          available: hasEconomy,
          settings: hasEconomy ? budget : {},
          fields: null,
          token: typeof hostRaw?.edit_tokens?.group_tool_budget === "string" ? hostRaw.edit_tokens.group_tool_budget : "",
        },
        "host.laya_runtime": {
          available: hasLayaRt,
          settings: hasLayaRt ? layaRt : {},
          fields: null,
          token: typeof hostRaw?.edit_tokens?.laya_runtime === "string" ? hostRaw.edit_tokens.laya_runtime : "",
        },
      },
    };
  }

  function detectActiveExperiencePreset(liveState) {
    if (!liveState?.groups) {
      return { id: "unknown", label: "体验模式", detail: "点击可实时比对当前参数", observed: 0 };
    }
    const isGroup = Boolean(liveState?.routes?.isGroup);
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
    if (natural.satisfied === natural.observed && natural.satisfied > classic.matched) {
      const higherCount = natural.higherFields.length;
      const higherSummary = higherCount
        ? natural.higherFields.map(item => `${item.label}保持更丰富的「${item.currentLabel}」`).join("；")
        : "已启用自然活人体验升级套餐";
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
    const scopeKey = product()?.scopeKey?.() || "";
    const fresh = cachedLive.status && cachedLive.scopeKey === scopeKey && (Date.now() - cachedLive.updatedAt) < 15000;
    if (!force && fresh) return cachedLive.status;
    if (!force && cachedLive.promise && cachedLive.scopeKey === scopeKey) return cachedLive.promise;
    const pending = readExperienceLiveState().then(snapshot => {
      if (activeScope() !== scopeKey || cachedLive.promise !== pending) return null;
      cachedLive = { scopeKey, status: detectActiveExperiencePreset(snapshot), updatedAt: Date.now(), promise: null };
      notifyListeners();
      return cachedLive.status;
    }, () => {
      if (cachedLive.promise === pending) cachedLive.promise = null;
      return null;
    });
    cachedLive = { scopeKey, status: getCachedStatus(), updatedAt: cachedLive.updatedAt, promise: pending };
    return pending;
  }

  function getCachedStatus() {
    const scopeKey = product()?.scopeKey?.() || "";
    if (cachedLive.scopeKey !== scopeKey) return null;
    return cachedLive.status;
  }

  function rowItemKey(group, field) {
    return `${group}:${field}`;
  }

  function resolveCurrentWindowShadowedFields(replyLive) {
    if (!replyLive || replyLive.layer === "window") return [];
    const windows = Array.isArray(replyLive.shadowedWindows) ? replyLive.shadowedWindows : [];
    const currentWin = windows.find(w => w && w.is_current_window && Array.isArray(w.fields));
    if (currentWin) return currentWin.fields;
    return Array.isArray(replyLive.shadowedWindowFields) ? replyLive.shadowedWindowFields : [];
  }

  function buildOptionalAddonsView(preset, liveState) {
    if (!preset || preset.id !== "natural_upgraded") return [];
    const replyLive = liveState?.groups?.["conversation.presentation"] || { available: false, settings: {}, fields: null };
    const budgetLive = liveState?.groups?.["host.group_tool_budget"] || { available: false, settings: {}, token: "" };
    const layaRtLive = liveState?.groups?.["host.laya_runtime"] || { available: false, settings: {}, token: "" };
    const isGroup = Boolean(liveState?.routes?.isGroup);
    const items = [];

    for (const addon of OPTIONAL_ADDONS) {
      if (addon.privateOnly && isGroup) continue;
      if (addon.requiresLayaReady && !replyLive.layaReady) continue;

      if (addon.id === "group_talk_value") {
        const allowed = !replyLive.fields || Object.hasOwn(replyLive.fields, "group_talk_value");
        const hasKey = Object.hasOwn(replyLive.settings || {}, "group_talk_value");
        if (!replyLive.available || (!allowed && !hasKey)) continue;
        const curNum = Number(replyLive.settings?.group_talk_value ?? 0);
        const alreadyOn = Number.isFinite(curNum) && curNum > 0;
        items.push({
          ...addon,
          available: Boolean(replyLive.token),
          alreadyOn,
          currentLabel: formatExperienceValue("group_talk_value", curNum),
          selectedChoice: alreadyOn ? curNum : addon.defaultChoice,
        });
        continue;
      }

      if (addon.id === "post_reply_sticker") {
        if (layaRtLive.available) {
          const alreadyOn = layaRtLive.settings?.post_reply_sticker_enabled === true;
          items.push({
            ...addon,
            available: Boolean(layaRtLive.token),
            alreadyOn,
            currentLabel: alreadyOn ? "已开启" : "未开启",
          });
        } else {
          items.push({
            ...addon,
            available: false,
            alreadyOn: false,
            quietHint: "需先更新宿主运行接口后，即可在此或「Laya 控制中心」一键开启。",
          });
        }
        continue;
      }

      if (addon.id === "group_tool_economy") {
        if (!budgetLive.available) continue;
        const discOn = budgetLive.settings?.group_tool_discovery_enabled === true;
        const compOn = budgetLive.settings?.tool_result_compaction_preset === "conservative_lossless";
        const alreadyOn = discOn && compOn;
        items.push({
          ...addon,
          available: Boolean(budgetLive.token),
          alreadyOn,
          currentLabel: alreadyOn ? "已全部开启" : (discOn || compOn ? "已开启部分" : "未开启"),
        });
        continue;
      }

      if (addon.id === "laya_private_debounce") {
        if (!replyLive.available || !Object.hasOwn(replyLive.settings || {}, "private_debounce_semantic_mode")) continue;
        const alreadyOn = replyLive.settings?.private_debounce_semantic_mode === "laya";
        items.push({
          ...addon,
          available: Boolean(replyLive.token),
          alreadyOn,
          currentLabel: formatExperienceValue("private_debounce_semantic_mode", replyLive.settings?.private_debounce_semantic_mode),
        });
      }
    }
    return items;
  }

  function computeExperienceDiff(preset, liveState) {
    if (!preset) {
      return {
        groups: [], preservedRows: [], optionalAddons: [], totalChanges: 0,
        preservedCount: 0, includesTrueSleep: false, hints: [], groupStateSkipped: false,
        shadowedFields: [], writeLayer: "role", voiceEnabled: false, voiceAsmrEnabled: false,
      };
    }
    const resultGroups = [];
    const preservedRows = [];
    const hints = [];
    let totalChanges = 0;
    let includesTrueSleep = false;
    const isUpgrading = preset.id === "natural_upgraded";
    const isGroup = Boolean(liveState?.routes?.isGroup);
    const writeLayer = liveState?.writeLayer || defaultWriteLayerFor(liveState?.routes);
    const replyLive = liveState?.groups?.["conversation.presentation"] || { available: false, settings: {}, fields: null, token: "" };
    const stateLive = liveState?.groups?.["role.state"];
    const lifeLive = liveState?.groups?.life;

    const groupStateSkipped = Boolean(
      isGroup && preset.patches.some(p => p.group === "role.state" || p.group === "life"),
    );

    const touchedReplyFields = new Set();
    for (const patch of preset.patches) {
      /* P0-2：群聊绝不读取或写入私聊专属的 life / role.state 分组！ */
      if (isGroup && (patch.group === "life" || patch.group === "role.state")) continue;
      const live = liveState?.groups?.[patch.group] || { available: false, settings: {}, fields: null, token: "" };
      if (!live.available) continue;
      const allowed = live.fields && typeof live.fields === "object"
        ? new Set(Object.keys(live.fields))
        : null;
      const rows = [];
      const groupPreserved = [];
      const changes = {};
      const previous = {};
      for (const [key, nextVal] of Object.entries(patch.changes)) {
        if (allowed && !allowed.has(key)) continue;
        if (!Object.hasOwn(live.settings || {}, key)) {
          if (OPTIONAL_SCHEMA_CORE_FIELDS.has(key) || key === "state_projection_style") continue;
          continue;
        }
        const curVal = live.settings[key];
        if (patch.group === "conversation.presentation") touchedReplyFields.add(key);
        if (curVal === nextVal) continue;
        const higher = isUpgrading && isMonotonicHigher(key, curVal, nextVal);
        const row = {
          itemKey: rowItemKey(patch.group, key),
          group: patch.group,
          groupLabel: EXPERIENCE_GROUP_LABELS[patch.group] || "配置分组",
          field: key,
          label: EXPERIENCE_FIELD_LABELS[key] || "体验选项",
          before: formatExperienceValue(key, curVal),
          after: formatExperienceValue(key, nextVal),
          currentValue: curVal,
          nextValue: nextVal,
          preservedHigher: higher,
          defaultChecked: !higher,
        };
        if (higher) {
          groupPreserved.push(row);
          preservedRows.push(row);
        } else {
          changes[key] = nextVal;
          previous[key] = curVal;
          if (key === "rest_sleep_action" && nextVal === "hold_until_wake") includesTrueSleep = true;
          rows.push(row);
        }
      }
      if (rows.length || groupPreserved.length) {
        totalChanges += rows.length;
        resultGroups.push({
          group: patch.group,
          groupLabel: EXPERIENCE_GROUP_LABELS[patch.group] || "配置分组",
          layerBadge: layerLabelFor(patch.group, writeLayer, liveState?.routes),
          available: live.available && Boolean(live.token),
          token: live.token,
          changes,
          previous,
          rows,
          preservedRows: groupPreserved,
        });
      }
    }

    /* 检测当前窗口中会遮蔽角色通用默认的旧覆盖字段 */
    const rawShadowed = writeLayer === "role" ? resolveCurrentWindowShadowedFields(replyLive) : [];
    const shadowedFields = rawShadowed.filter(f => touchedReplyFields.has(f) || f === "group_talk_value");

    /* 完整生效前提检查（不越权替用户开父开关，诚实告知生效前提） */
    if (isUpgrading) {
      if (!isGroup && lifeLive?.available) {
        if (lifeLive.settings?.enabled === false) {
          hints.push("角色「生活节律」总开关当前未开启，「真睡到醒再补看」会在开启生活节律与睡眠作息后生效。");
        } else if (lifeLive.settings?.sleep_enabled === false) {
          hints.push("角色「昼夜睡眠作息」当前未开启，「真睡到醒再补看」会在开启睡眠作息后生效。");
        }
        if (lifeLive.settings?.enable_rest_reply_simulation === false) {
          hints.push("「私聊休息时段回复判定」当前未开启，「真睡到醒再补看」会在你开启该开关后生效（本预设不会擅自替你打开未启用的作息开关）。");
        }
      }
      if (!isGroup && stateLive?.available) {
        if (stateLive.settings?.enabled === false) {
          hints.push("角色「后台状态维护」当前未开启，第一人称体感短语会在启用状态维护后生效。");
        }
        if (stateLive.settings?.planning_enabled === false) {
          hints.push("角色「每日日程规划」当前未开启，每日日程安排密度会在启用日程规划后生效。");
        }
      }
      if (replyLive?.available) {
        if (replyLive.settings?.group_air_guard_enabled === false) {
          hints.push("「群聊空气护栏」父开关当前未开启，「硬节奏防话痨」会在打开空气护栏后生效。");
        }
        if (replyLive.settings?.reply_quote_group_enabled === false) {
          hints.push("「群聊内启用引用」子开关当前未开启，群聊自然距离引用会在打开该开关后生效。");
        }
      }
    }

    const optionalAddons = buildOptionalAddonsView(preset, liveState);
    return {
      groups: resultGroups,
      preservedRows,
      optionalAddons,
      totalChanges,
      preservedCount: preservedRows.length,
      includesTrueSleep,
      hints,
      groupStateSkipped,
      shadowedFields,
      writeLayer,
      voiceEnabled: replyLive?.settings?.voice_enabled === true,
      voiceAsmrEnabled: replyLive?.settings?.voice_asmr_enabled === true,
    };
  }

  function extractFreshToken(group, res) {
    if (!res || typeof res !== "object") return "";
    if (group === "conversation.presentation") {
      return typeof res?.status?.edit_token === "string" ? res.status.edit_token
        : typeof res?.edit_token === "string" ? res.edit_token : "";
    }
    if (group === "life") {
      return typeof res?.result?.edit_token === "string" ? res.result.edit_token
        : typeof res?.edit_token === "string" ? res.edit_token
        : typeof res?.status?.sections?.life?.edit_token === "string" ? res.status.sections.life.edit_token : "";
    }
    if (group === "role.state") {
      return typeof res?.role_edit_token === "string" ? res.role_edit_token
        : typeof res?.status?.role_edit_token === "string" ? res.status.role_edit_token : "";
    }
    if (group === "host.group_tool_budget") {
      return typeof res?.edit_tokens?.group_tool_budget === "string" ? res.edit_tokens.group_tool_budget : "";
    }
    if (group === "host.laya_runtime") {
      return typeof res?.edit_tokens?.laya_runtime === "string" ? res.edit_tokens.laya_runtime : "";
    }
    return "";
  }

  async function writeExperienceGroup(group, routes, token, changes, opPrefix, { layer = "" } = {}) {
    if (group === "conversation.presentation") {
      const payload = {
        operation_key: opKey(opPrefix),
        edit_token: token,
        changes,
      };
      if (layer === "role" || layer === "window") payload.layer = layer;
      const res = unwrapEnvelope(await req("POST", routes.reply + "/configure", payload));
      return extractFreshToken(group, res);
    }
    if (group === "life") {
      const res = unwrapEnvelope(await req("POST", routes.config + "/configure", {
        section: "life",
        operation_key: opKey(opPrefix),
        edit_token: token,
        changes,
      }));
      return extractFreshToken(group, res);
    }
    if (group === "role.state") {
      const stateCommandRoute = routes.state.endsWith("/command") ? routes.state : routes.state + "/command";
      const res = unwrapEnvelope(await req("POST", stateCommandRoute, {
        action: "configure_role",
        operation_key: opKey(opPrefix),
        role_edit_token: token,
        changes,
      }));
      return extractFreshToken(group, res);
    }
    if (group === "host.group_tool_budget") {
      const res = unwrapEnvelope(await req("POST", `${routes.hostOptions}/group_tool_budget`, {
        edit_token: token,
        changes,
      }));
      return extractFreshToken(group, res);
    }
    if (group === "host.laya_runtime") {
      const res = unwrapEnvelope(await req("POST", `${routes.hostOptions}/laya_runtime`, {
        edit_token: token,
        changes,
      }));
      return extractFreshToken(group, res);
    }
    return "";
  }

  async function resetShadowedWindowFields(routes, fields) {
    if (!routes?.reply || !Array.isArray(fields) || !fields.length) {
      return { ok: false, resetFields: [], message: "没有需要清理的窗口覆盖项。" };
    }
    const res = unwrapEnvelope(await req("POST", routes.reply + "/reset-window", {
      operation_key: opKey("exp-reset-window"),
      fields,
      layer: "window",
    }));
    const resetFields = Array.isArray(res?.reset_fields) ? res.reset_fields : fields;
    return {
      ok: true,
      resetFields,
      status: res?.status || null,
      message: `已清理 ${resetFields.length} 项本窗口旧覆盖，将立即继承角色通用默认。`,
    };
  }

  function buildLosslessPreviousMap(group, changes, liveSettings) {
    const prev = {};
    const settings = liveSettings || {};
    for (const key of Object.keys(changes)) {
      if (Object.hasOwn(settings, key) && settings[key] !== undefined) {
        prev[key] = settings[key];
      }
    }
    /* P0-3：覆写 group_debounce_preset 前，完整保存全部 10 个底层防抖数值/开关，
       让「高级自定义」或「关闭防抖」在撤销时 100% 无损还原。 */
    if (group === "conversation.presentation" && Object.hasOwn(changes, "group_debounce_preset")) {
      for (const concreteKey of GROUP_DEBOUNCE_CONCRETE_KEYS) {
        if (Object.hasOwn(settings, concreteKey) && settings[concreteKey] !== undefined) {
          prev[concreteKey] = settings[concreteKey];
        }
      }
    }
    return prev;
  }

  function collectWritePlan(preset, snapshot, diff, { selectedKeys = null, optionalSelections = null } = {}) {
    const useSelection = Boolean(selectedKeys && typeof selectedKeys.has === "function");
    const planByGroup = new Map();
    const ensureGroup = groupName => {
      if (planByGroup.has(groupName)) return planByGroup.get(groupName);
      const live = snapshot.groups[groupName] || { available: false, settings: {}, token: "" };
      const entry = {
        group: groupName,
        groupLabel: EXPERIENCE_GROUP_LABELS[groupName] || "配置分组",
        available: live.available && Boolean(live.token),
        token: live.token,
        layer: groupName === "conversation.presentation" ? (snapshot.writeLayer || diff.writeLayer) : "",
        changes: {},
        liveSettings: live.settings || {},
        count: 0,
      };
      planByGroup.set(groupName, entry);
      return entry;
    };

    for (const grp of diff.groups) {
      const allRows = [...grp.rows, ...(grp.preservedRows || [])];
      for (const row of allRows) {
        const chosen = useSelection ? selectedKeys.has(row.itemKey) : row.defaultChecked;
        if (!chosen) continue;
        const target = ensureGroup(grp.group);
        target.changes[row.field] = row.nextValue;
        target.count += 1;
      }
    }

    if (optionalSelections && typeof optionalSelections === "object" && preset.id === "natural_upgraded") {
      if (optionalSelections.group_talk_value?.enabled) {
        const val = Number(optionalSelections.group_talk_value.value ?? 0.35);
        if (Number.isFinite(val) && val > 0) {
          const target = ensureGroup("conversation.presentation");
          if (target.liveSettings.group_talk_value !== val) {
            target.changes.group_talk_value = val;
            target.count += 1;
          }
        }
      }
      if (optionalSelections.laya_private_debounce?.enabled) {
        const target = ensureGroup("conversation.presentation");
        if (target.liveSettings.private_debounce_semantic_mode !== "laya") {
          target.changes.private_debounce_semantic_mode = "laya";
          target.count += 1;
        }
      }
      if (optionalSelections.post_reply_sticker?.enabled) {
        const target = ensureGroup("host.laya_runtime");
        if (target.available && target.liveSettings.post_reply_sticker_enabled !== true) {
          target.changes.post_reply_sticker_enabled = true;
          target.count += 1;
        }
      }
      if (optionalSelections.group_tool_economy?.enabled) {
        const target = ensureGroup("host.group_tool_budget");
        if (target.available) {
          if (target.liveSettings.group_tool_discovery_enabled !== true) {
            target.changes.group_tool_discovery_enabled = true;
            target.count += 1;
          }
          if (target.liveSettings.tool_result_compaction_preset !== "conservative_lossless") {
            target.changes.tool_result_compaction_preset = "conservative_lossless";
            target.count += 1;
          }
        }
      }
    }

    return [...planByGroup.values()].filter(item => item.count > 0);
  }

  function refreshSurfacesAfterMutation(detail) {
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

  async function applyExperiencePreset(
    presetId,
    { liveState = null, writeLayer = "", selectedKeys = null, optionalSelections = null, clearShadowedFields = null } = {},
  ) {
    const preset = EXPERIENCE_PRESETS.find(item => item.id === presetId);
    if (!preset) return { ok: false, message: "未找到对应的体验预设。" };
    const snapshot = liveState || await readExperienceLiveState({ writeLayer });
    if (!snapshot.scopeKey || snapshot.scopeKey !== activeScope()) {
      return { ok: false, message: "会话已切换，请在当前会话重新预览。" };
    }
    const diff = computeExperienceDiff(preset, snapshot);
    const writePlan = collectWritePlan(preset, snapshot, diff, { selectedKeys, optionalSelections });
    const fieldsToClear = Array.isArray(clearShadowedFields) && snapshot.writeLayer === "role"
      ? clearShadowedFields.filter(Boolean)
      : [];

    if (!writePlan.length && !fieldsToClear.length) {
      return { ok: true, appliedCount: 0, message: `当前配置已与「${preset.title}」一致，无需改动。` };
    }

    const undoEntries = [];
    const savedGroups = [];
    let appliedCount = 0;

    for (const item of writePlan) {
      if (!item.available || !item.token) continue;
      try {
        if (snapshot.scopeKey !== activeScope()) throw new Error("scope_changed");
        let postToken = await writeExperienceGroup(
          item.group, snapshot.routes, item.token, item.changes,
          `exp-${preset.id}-${item.group}`, { layer: item.layer },
        );
        if (!postToken) {
          const reread = await readExperienceGroup(item.group, snapshot.routes, { layer: item.layer }).catch(() => null);
          if (Object.entries(item.changes).every(([key, value]) => reread?.settings?.[key] === value)) {
            postToken = reread?.token || "";
          }
        }
        const prevClean = buildLosslessPreviousMap(item.group, item.changes, item.liveSettings);
        if (postToken && Object.keys(prevClean).length) {
          undoEntries.push({
            group: item.group,
            groupLabel: item.groupLabel,
            layer: item.layer || "",
            expectedToken: postToken,
            previous: prevClean,
          });
        }
        savedGroups.push(item.groupLabel);
        appliedCount += item.count;
      } catch (err) {
        if (undoEntries.length) {
          saveUndoSnapshot(snapshot.scopeKey, {
            presetId: preset.id,
            presetLabel: preset.title,
            writeLayer: snapshot.writeLayer,
            entries: undoEntries,
          });
          notifyListeners();
        }
        const savedText = savedGroups.length ? `已保存「${savedGroups.join("、")}」；` : "";
        return {
          ok: false,
          appliedCount,
          conflict: true,
          message: `${savedText}保存「${item.groupLabel}」时遇到版本冲突或暂不可写，点击下方按钮即可重新拉取并重试。`,
          error: err,
        };
      }
    }

    let clearedWindowCount = 0;
    if (fieldsToClear.length && snapshot.routes.reply) {
      try {
        const prevWin = await readExperienceGroup("conversation.presentation", snapshot.routes, { layer: "window" }).catch(() => null);
        const resetRes = await resetShadowedWindowFields(snapshot.routes, fieldsToClear);
        clearedWindowCount = resetRes.resetFields.length;
        if (clearedWindowCount && prevWin?.available) {
          const restoredWinMap = {};
          for (const key of resetRes.resetFields) {
            if (Object.hasOwn(prevWin.settings, key) && prevWin.settings[key] !== undefined) {
              restoredWinMap[key] = prevWin.settings[key];
            }
          }
          const postWinToken = typeof resetRes?.status?.edit_token === "string"
            ? resetRes.status.edit_token
            : (await readExperienceGroup("conversation.presentation", snapshot.routes, { layer: "window" }).catch(() => null))?.token || "";
          if (postWinToken && Object.keys(restoredWinMap).length) {
            undoEntries.push({
              group: "conversation.presentation",
              groupLabel: "本会话旧覆盖",
              layer: "window",
              expectedToken: postWinToken,
              previous: restoredWinMap,
            });
          }
        }
      } catch (_) {
        /* 角色默认已落盘；窗口清理失败时友好提示用户可重试 */
      }
    }

    if (!appliedCount && !clearedWindowCount) {
      return {
        ok: false,
        appliedCount: 0,
        message: "当前角色配置令牌尚未就绪，请先绑定会话窗口或刷新后重试。",
      };
    }

    if (undoEntries.length) {
      saveUndoSnapshot(snapshot.scopeKey, {
        presetId: preset.id,
        presetLabel: preset.title,
        writeLayer: snapshot.writeLayer,
        entries: undoEntries,
      });
    }

    if (snapshot.scopeKey === activeScope()) {
      cachedLive.updatedAt = 0;
      void refreshLiveStatus({ force: true });
    }
    notifyListeners();
    const unavailable = writePlan.filter(group => !group.available).map(group => group.groupLabel);
    const clearSuffix = clearedWindowCount ? `，并清理了 ${clearedWindowCount} 项本窗口旧覆盖` : "";
    return {
      ok: true,
      presetId: preset.id,
      appliedCount,
      clearedWindowCount,
      savedGroups,
      message: unavailable.length
        ? `已保存 ${appliedCount} 项配置${clearSuffix}。「${unavailable.join("、")}」在当前会话不可写。`
        : (appliedCount
          ? `已切换至「${preset.title}」，更新 ${appliedCount} 项配置${clearSuffix}。`
          : `已清理 ${clearedWindowCount} 项本窗口旧覆盖，「${preset.title}」现已在本会话生效。`),
    };
  }

  async function undoLastExperiencePreset() {
    const scopeKey = activeScope();
    const snap = loadUndoSnapshot(scopeKey);
    if (!snap?.entries?.length) {
      return { ok: false, message: "当前没有可撤销的体验预设切换记录。" };
    }
    const routes = roleRoutesForExperience();
    const restoredGroups = [];
    const skippedGroups = [];
    const retryableEntries = [];

    for (const entry of snap.entries) {
      const live = await readExperienceGroup(entry.group, routes, { layer: entry.layer || "" }).catch(() => null);
      if (scopeKey !== activeScope() || !live?.available || !live.token) {
        skippedGroups.push(entry.groupLabel);
        retryableEntries.push(entry);
        continue;
      }
      if (entry.expectedToken && live.token !== entry.expectedToken) {
        skippedGroups.push(`${entry.groupLabel}（期间已被单独修改，已保护跳过）`);
        continue;
      }
      try {
        await writeExperienceGroup(
          entry.group, routes, live.token, entry.previous,
          `exp-undo-${entry.group}`, { layer: entry.layer || "" },
        );
        restoredGroups.push(entry.groupLabel);
      } catch {
        skippedGroups.push(entry.groupLabel);
        retryableEntries.push(entry);
      }
    }

    /* P0-3：撤销失败时绝不静默删快照！仅在全部还原或剩余项均为用户手动覆盖保护时才清理快照。 */
    if (retryableEntries.length) {
      saveUndoSnapshot(scopeKey, { ...snap, entries: retryableEntries });
    } else {
      deleteUndoSnapshot(scopeKey);
    }

    cachedLive.updatedAt = 0;
    notifyListeners();
    void refreshLiveStatus({ force: true }).catch(() => null);
    const result = restoredGroups.length && !skippedGroups.length
      ? { ok: true, restoredGroups, skippedGroups, message: `已撤销「${snap.presetLabel}」切换，恢复了「${restoredGroups.join("、")}」。` }
      : restoredGroups.length
        ? { ok: true, restoredGroups, skippedGroups, message: `已恢复「${restoredGroups.join("、")}」；未覆盖：${skippedGroups.join("、")}。` }
        : { ok: false, restoredGroups, skippedGroups, message: `未能撤销：${skippedGroups.join("、")}（快照已保留，可稍后重试）。` };
    if (result.ok) refreshSurfacesAfterMutation({ action: "undo", ...result });
    return result;
  }

  function getLastExperienceUndo() {
    return loadUndoSnapshot(activeScope());
  }

  const ICON_CLOSE = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg>';
  const ICON_CHECK = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="7.5"/><path d="M6.8 10.2l2.2 2.2 4.4-4.6"/></svg>';
  const ICON_INFO = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><path d="M8 7.3v3.5M8 5.1h.01"/></svg>';
  const ICON_MOON = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12.9 10.1A5.2 5.2 0 0 1 5.9 3.1a5.4 5.4 0 1 0 7 7Z"/></svg>';
  const ICON_SHIELD = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 2.2 13 4.3v3.4c0 3-2.1 5.1-5 6.1-2.9-1-5-3.1-5-6.1V4.3L8 2.2Z"/><path d="m5.8 8.1 1.5 1.5 3-3.1"/></svg>';

  function statusToneClass(activeId) {
    if (activeId === "natural_upgraded") return " is-upgraded";
    if (activeId === "classic_original") return " is-classic";
    if (activeId === "custom") return " is-custom";
    return "";
  }

  function renderScopeBarMarkup(routes, writeLayer) {
    if (!routes?.concreteWindow) {
      const text = routes?.isGroup
        ? "当前为群聊通用默认层；本次仅调整群聊互动节奏，私聊作息与日程不受影响。"
        : "写入范围：角色通用默认（所有未单独覆盖的会话继承）。";
      return `<div class="qs-exp-scope-note" role="note">${ICON_INFO}<span>${esc(text)}</span></div>`;
    }
    const winName = routes.windowTitle || "当前会话";
    const roleText = routes.isGroup
      ? "写入角色通用默认（所有群聊继承）"
      : "写入角色通用默认（推荐 · 所有会话继承）";
    const winText = routes.isGroup
      ? `仅应用到当前群聊（${winName}）`
      : `仅应用到当前会话（${winName}）`;
    const firstOpt = routes.isGroup
      ? { value: "window", label: winText }
      : { value: "role", label: roleText };
    const secondOpt = routes.isGroup
      ? { value: "role", label: roleText }
      : { value: "window", label: winText };
    const groupNote = routes.isGroup
      ? `<p class="qs-exp-scope-subnote">${ICON_INFO}<span>本次仅调整群聊互动节奏；私聊专属的睡眠作息与每日日程保持不变。</span></p>`
      : "";
    return `<div class="qs-exp-scope-wrap" data-exp-scope-wrap>
      <div class="qs-exp-scope-bar" role="radiogroup" aria-label="配置写入范围">
        ${[firstOpt, secondOpt].map(opt => {
          const active = writeLayer === opt.value;
          return `<button type="button" class="qs-exp-scope-opt${active ? " is-active" : ""}" role="radio" aria-checked="${active ? "true" : "false"}" data-exp-layer="${opt.value}">${esc(opt.label)}</button>`;
        }).join("")}
      </div>
      ${groupNote}
    </div>`;
  }

  function renderShadowWarningMarkup(diff, clearShadowChecked) {
    if (!diff.shadowedFields?.length || diff.writeLayer !== "role") return "";
    const labels = diff.shadowedFields.map(f => EXPERIENCE_FIELD_LABELS[f] || f);
    const previewNames = labels.slice(0, 2).join("、");
    const count = labels.length;
    return `<div class="qs-exp-shadow-warn" role="alert" data-exp-shadow-warn>
      <div class="qs-exp-shadow-head">
        ${ICON_INFO}
        <span>当前会话对「<strong>${esc(previewNames)}</strong>」${count > 2 ? `等 ${count} 项` : `（共 ${count} 项）`}留有单独的窗口旧设置，会优先盖住角色通用默认，导致刚开启的灵动项在本窗口看不出变化。</span>
      </div>
      <div class="qs-exp-shadow-controls">
        <label class="qs-exp-shadow-check">
          <input type="checkbox" data-exp-clear-shadow ${clearShadowChecked ? "checked" : ""}>
          <span>顺便清理这 ${count} 项本窗口旧覆盖，让灵动升级立刻生效</span>
        </label>
        <button type="button" class="button small qs-exp-shadow-btn" data-exp-reset-shadow-now>一键清理本窗口旧覆盖</button>
      </div>
    </div>`;
  }

  function experienceDiffDialogMarkup(preset, diff, state = {}) {
    const isFeatured = preset.id === "natural_upgraded";
    const routes = state.routes || {};
    const writeLayer = state.writeLayer || diff.writeLayer || "role";
    const selectedKeys = state.selectedKeys && typeof state.selectedKeys.has === "function"
      ? state.selectedKeys
      : new Set(diff.groups.flatMap(g => g.rows.map(r => r.itemKey)));
    const optionalSelections = state.optionalSelections || {};
    const clearShadowChecked = state.clearShadowChecked !== false && Boolean(diff.shadowedFields?.length);

    let selectedCoreCount = 0;
    let selectedHigherCount = 0;
    for (const grp of diff.groups) {
      for (const r of grp.rows) if (selectedKeys.has(r.itemKey)) selectedCoreCount += 1;
      for (const r of (grp.preservedRows || [])) if (selectedKeys.has(r.itemKey)) selectedHigherCount += 1;
    }
    let selectedOptionalCount = 0;
    for (const addon of (diff.optionalAddons || [])) {
      if (addon.available && !addon.alreadyOn && optionalSelections[addon.id]?.enabled) {
        selectedOptionalCount += 1;
      }
    }
    const totalSelected = selectedCoreCount + selectedHigherCount + selectedOptionalCount;
    const keptHigherCount = Math.max(0, diff.preservedCount - selectedHigherCount);
    const hasPendingOrPreserved = diff.totalChanges > 0 || diff.preservedCount > 0;
    const canApply = (totalSelected > 0 && (
      diff.groups.some(g => g.available && [...g.rows, ...(g.preservedRows || [])].some(r => selectedKeys.has(r.itemKey)))
      || selectedOptionalCount > 0
    )) || (clearShadowChecked && diff.shadowedFields?.length > 0);

    const groupsMarkup = diff.groups.some(g => g.rows.length > 0)
      ? diff.groups.filter(g => g.rows.length > 0).map(group => {
          const checkedInGroup = group.rows.filter(r => selectedKeys.has(r.itemKey)).length;
          const allChecked = checkedInGroup === group.rows.length;
          return `<section class="qs-exp-diff-group" data-exp-group-section="${esc(group.group)}">
            <h4>
              <span class="qs-exp-group-title-wrap">
                <span>${esc(group.groupLabel)}</span>
                ${group.layerBadge ? `<span class="qs-exp-layer-badge">${esc(group.layerBadge)}</span>` : ""}
              </span>
              <span class="qs-exp-group-tags">
                <span class="qs-exp-group-count" data-exp-group-count="${esc(group.group)}">${checkedInGroup}/${group.rows.length} 项</span>
                ${group.available
                  ? `<button type="button" class="qs-exp-group-toggle" data-exp-toggle-group="${esc(group.group)}">${allChecked ? "取消本组" : "全选本组"}</button>`
                  : '<span class="qs-exp-tag-muted">当前只读</span>'}
              </span>
            </h4>
            <ul class="qs-exp-diff-list">${group.rows.map(row => {
              const checked = selectedKeys.has(row.itemKey);
              return `<li class="qs-exp-check-row${checked ? "" : " is-skipped"}" data-exp-row="${esc(row.itemKey)}">
                <label class="qs-exp-row-check-label">
                  <input type="checkbox" class="qs-exp-checkbox" data-exp-item-check="${esc(row.itemKey)}" ${checked ? "checked" : ""} ${group.available ? "" : "disabled"}>
                  <span class="qs-exp-diff-label">${esc(row.label)}</span>
                </label>
                <span class="qs-exp-diff-val"><em>${esc(row.before)}</em><span class="qs-exp-diff-arrow" aria-hidden="true">→</span><strong>${esc(row.after)}</strong></span>
              </li>`;
            }).join("")}</ul>
          </section>`;
        }).join("")
      : `<div class="qs-exp-empty" role="status">
          <span class="qs-exp-empty-icon" aria-hidden="true">${ICON_CHECK}</span>
          <div class="qs-exp-empty-copy">
            <strong>${diff.preservedCount > 0
              ? `「${esc(preset.title)}」核心项已全部到位（含 ${diff.preservedCount} 项更高档保留）`
              : `当前各项核心设置已与「${esc(preset.title)}」完全一致`}</strong>
            <span>${diff.preservedCount > 0
              ? "无需降级已有更丰富配置；你仍可在下方勾选可选进阶体验，或随时切换另一模式对比。"
              : "无需重复写入；如需体验可选进阶能力，可在下方按需勾选，或点选另一模式对比。"}</span>
          </div>
        </div>`;

    const preservedMarkup = diff.preservedRows?.length
      ? `<section class="qs-exp-preserved-section" aria-label="已达更高档自动保留项">
          <div class="qs-exp-preserved-head">
            <span class="qs-exp-preserved-title">${ICON_SHIELD}<span>已达更高档 · 自动为你保留（绝不反向降级）</span></span>
            <span class="qs-exp-preserved-pill">保留 ${keptHigherCount} 项</span>
          </div>
          <ul class="qs-exp-diff-list">${diff.preservedRows.map(row => {
            const checked = selectedKeys.has(row.itemKey);
            return `<li class="qs-exp-check-row is-preserved${checked ? " is-override-checked" : ""}" data-exp-row="${esc(row.itemKey)}">
              <div class="qs-exp-preserved-main">
                <label class="qs-exp-row-check-label">
                  <input type="checkbox" class="qs-exp-checkbox" data-exp-item-check="${esc(row.itemKey)}" ${checked ? "checked" : ""}>
                  <span class="qs-exp-diff-label">${esc(row.label)}</span>
                  <span class="qs-exp-preserved-badge">已达更高档 · 自动保留</span>
                </label>
                <p class="qs-exp-preserved-note">当前已是更丰富的「<strong>${esc(row.before)}</strong>」，默认为你保留；仅在手动勾选时才改回「${esc(row.after)}」。</p>
              </div>
            </li>`;
          }).join("")}</ul>
        </section>`
      : "";

    const optionalMarkup = isFeatured && (diff.optionalAddons?.length || diff.voiceEnabled)
      ? `<details class="qs-exp-optional" ${selectedOptionalCount > 0 ? "open" : ""}>
          <summary class="qs-exp-optional-summary">
            <span class="qs-exp-optional-title-group">
              <strong>可选进阶体验</strong>
              <small>群聊自然看群、聊完顺手配表情与长对话省流优化，按你的使用场景自由选配</small>
            </span>
            <span class="qs-exp-optional-count">${selectedOptionalCount > 0 ? `已选 ${selectedOptionalCount} 项` : "按需勾选"}</span>
          </summary>
          <div class="qs-exp-optional-body">
            ${(diff.optionalAddons || []).map(addon => {
              const sel = optionalSelections[addon.id] || {};
              const checked = Boolean(sel.enabled);
              const choiceVal = Number(sel.value ?? addon.selectedChoice ?? addon.defaultChoice ?? 0.35);
              if (addon.quietHint) {
                return `<div class="qs-exp-addon-card is-quiet">
                  <div class="qs-exp-addon-copy">
                    <strong>${esc(addon.title)}</strong>
                    <p>${esc(addon.description)}</p>
                    <small class="qs-exp-addon-hint">${esc(addon.quietHint)}</small>
                  </div>
                </div>`;
              }
              const choicesHtml = addon.choices && !addon.alreadyOn
                ? `<div class="qs-exp-talk-pills" role="group" aria-label="群聊活跃度档位">${addon.choices.map(c => {
                    const isPicked = Math.abs(choiceVal - c.value) < 0.005;
                    return `<button type="button" class="qs-exp-talk-pill${isPicked ? " is-picked" : ""}" data-exp-addon-choice="${esc(addon.id)}" data-exp-choice-value="${c.value}">${esc(c.label)}</button>`;
                  }).join("")}</div>`
                : "";
              return `<div class="qs-exp-addon-card${addon.alreadyOn ? " is-enabled" : (checked ? " is-selected" : "")}" data-exp-addon-card="${esc(addon.id)}">
                <label class="qs-exp-addon-check-row">
                  <input type="checkbox" class="qs-exp-checkbox" data-exp-addon-check="${esc(addon.id)}" ${addon.alreadyOn || checked ? "checked" : ""} ${addon.alreadyOn || !addon.available ? "disabled" : ""}>
                  <span class="qs-exp-addon-copy">
                    <span class="qs-exp-addon-title-line">
                      <strong>${esc(addon.title)}</strong>
                      <span class="qs-exp-addon-state${addon.alreadyOn ? " is-on" : ""}">${esc(addon.alreadyOn ? `已开启 · ${addon.currentLabel}` : (addon.currentLabel || "未开启"))}</span>
                    </span>
                    <p>${esc(addon.description)}</p>
                  </span>
                </label>
                ${choicesHtml}
              </div>`;
            }).join("")}
            ${diff.voiceEnabled ? `<div class="qs-exp-addon-card is-link-only">
              <div class="qs-exp-addon-copy">
                <span class="qs-exp-addon-title-line">
                  <strong>ASMR 贴耳轻语语境适配</strong>
                  <span class="qs-exp-addon-state${diff.voiceAsmrEnabled ? " is-on" : ""}">${diff.voiceAsmrEnabled ? "已开启" : "按需在语音页调整"}</span>
                </span>
                <p>语音回复已开启；不越权改动音色参数，如需开启贴耳轻哄适配请前往语音设置页。</p>
              </div>
              <button type="button" class="button small qs-exp-link-btn" data-exp-nav="#manage/expression/voice">前往「表达 → 语音」→</button>
            </div>` : ""}
          </div>
        </details>`
      : "";

    const layer3Markup = isFeatured
      ? `<section class="qs-exp-auto-strip" aria-label="已自动生效能力">
          <div class="qs-exp-auto-head">
            <span class="qs-exp-auto-title">已自动生效能力</span>
            <div class="qs-exp-auto-chips">${AUTO_ACTIVE_CAPABILITIES.map(cap => `<span class="qs-exp-auto-chip">✓ ${esc(cap)}</span>`).join("")}</div>
          </div>
          <p class="qs-exp-boundary-note">
            <span>互动质感由「灵动升级」打理 · 主动找你频率见「灵魂预设」 · 小模型判断见</span>
            <button type="button" class="qs-exp-inline-link" data-exp-nav="#manage/decision">Laya 控制中心 →</button>
          </p>
        </section>`
      : "";

    const metaStrip = (hasPendingOrPreserved || selectedOptionalCount > 0)
      ? `<div class="qs-exp-diff-meta" data-exp-diff-meta>
          <span>已选 <strong>${totalSelected}</strong> 项变更${keptHigherCount > 0 ? ` · 自动保留 <strong>${keptHigherCount}</strong> 项更高档` : ""}</span>
          <span>带版本锁安全写入 · 刷新后仍可一键撤销</span>
        </div>`
      : "";

    const sleepNote = diff.includesTrueSleep && diff.groups.some(g => g.group === "life" && g.rows.some(r => r.field === "rest_sleep_action" && selectedKeys.has(r.itemKey)))
      ? `<p class="qs-exp-sleep-note" role="note">${ICON_MOON}<span>提示：开启「真睡到醒再补看」后，她夜里真正入睡时不会每 15 分钟硬醒回复，而是自然醒来后再温柔补看；随时可取消勾选或事后单独改回。</span></p>`
      : "";

    const extraHints = Array.isArray(diff.hints) && diff.hints.length
      ? `<div class="exp-dialog-hints" role="region" aria-label="生效前提提醒">
          <p class="exp-dialog-hints-title">生效前提提醒</p>
          ${diff.hints.map(note => `<p class="exp-dialog-hint" role="note">${ICON_INFO}<span>${esc(note)}</span></p>`).join("")}
        </div>`
      : "";

    const headingText = preset.modalTitle || (hasPendingOrPreserved ? `切换到「${preset.title}」` : `「${preset.title}」已生效`);
    const primaryLabel = totalSelected > 0
      ? (keptHigherCount > 0
        ? `确认应用（已选 ${totalSelected} 项 · 保留 ${keptHigherCount} 项）`
        : `确认应用（共 ${totalSelected} 项变更）`)
      : (clearShadowChecked && diff.shadowedFields?.length
        ? `仅清理 ${diff.shadowedFields.length} 项窗口旧覆盖`
        : (hasPendingOrPreserved ? "未勾选变更项" : "✓ 已是当前配置"));

    return `<form class="qs-exp-dialog-form" method="dialog">
      <header class="qs-exp-dialog-head">
        <span class="qs-exp-dialog-mark" aria-hidden="true">${preset.icon}</span>
        <div class="qs-exp-dialog-head-copy">
          <div class="qs-exp-dialog-kicker-row">
            <span class="qs-kicker">体验模式对比确认</span>
            <span class="qs-exp-dialog-badge${isFeatured ? " is-featured" : ""}">${esc(preset.badge)}</span>
          </div>
          <h3 id="qsExpDialogTitle">${esc(headingText)}</h3>
        </div>
        <button type="button" class="qs-exp-dialog-close" data-exp-close aria-label="关闭弹窗" title="关闭（Esc）">${ICON_CLOSE}</button>
      </header>
      <div class="qs-exp-dialog-body">
        <p class="qs-exp-dialog-lead">${esc(preset.summary)}</p>
        ${renderScopeBarMarkup(routes, writeLayer)}
        ${renderShadowWarningMarkup(diff, clearShadowChecked)}
        ${metaStrip}
        ${sleepNote}
        <div class="qs-exp-layer-block">
          ${isFeatured ? '<div class="qs-exp-layer-head"><strong>核心活人感</strong><small>稳妥无额外负担的日常陪伴升级，默认勾选尚未开启的项目</small></div>' : ""}
          ${groupsMarkup}
          ${preservedMarkup}
        </div>
        ${optionalMarkup}
        ${extraHints}
        ${layer3Markup}
        <p class="qs-exp-dialog-status" data-exp-status role="status" hidden></p>
      </div>
      <footer class="qs-exp-dialog-actions">
        <span class="qs-exp-dialog-foot-hint">${canApply ? "带版本锁安全写入 · 支持跨刷新一键撤销" : "无需写入 · 可随时切换对比另一体验模式"}</span>
        <div class="qs-exp-dialog-btns">
          <button type="button" class="button" data-exp-close>${canApply ? "取消" : "关闭"}</button>
          <button type="button" class="button primary" data-exp-confirm ${canApply ? "" : "disabled"}>${esc(primaryLabel)}</button>
        </div>
      </footer>
    </form>`;
  }

  async function openExperiencePresetDialog(presetId, { onApplied = null } = {}) {
    const preset = EXPERIENCE_PRESETS.find(item => item.id === presetId);
    if (!preset) return { ok: false, message: "未找到对应的体验预设。" };
    let liveState = await readExperienceLiveState();
    if (liveState.scopeKey !== activeScope()) return { ok: false, message: "会话已切换，请重新预览。" };
    let diff = computeExperienceDiff(preset, liveState);

    const probe = document.createElement?.("dialog");
    if (typeof probe?.showModal !== "function" || !document.body) {
      return { ok: false, message: "暂时无法打开确认窗口，请刷新后重试。" };
    }

    const defaultSelectionFor = currentDiff => new Set(
      currentDiff.groups.flatMap(g => g.rows.map(r => r.itemKey)),
    );

    let writeLayer = liveState.writeLayer;
    let selectedKeys = defaultSelectionFor(diff);
    const optionalSelections = {};
    let clearShadowChecked = diff.shadowedFields.length > 0;
    let needsRefreshRetry = false;

    return new Promise(resolve => {
      const dialog = probe;
      dialog.className = "qs-exp-dialog";
      dialog.setAttribute("aria-modal", "true");
      dialog.setAttribute("aria-labelledby", "qsExpDialogTitle");

      const repaint = () => {
        dialog.innerHTML = experienceDiffDialogMarkup(preset, diff, {
          routes: liveState.routes,
          writeLayer,
          selectedKeys,
          optionalSelections,
          clearShadowChecked,
        });
      };
      repaint();
      document.body.append(dialog);

      let busyDialog = false;
      let settled = false;
      const finish = payload => {
        if (settled) return;
        settled = true;
        try { if (dialog.open) dialog.close(); } catch {}
        dialog.remove();
        resolve(payload);
      };

      const setStatus = (text, { isError = false } = {}) => {
        const statusEl = dialog.querySelector?.("[data-exp-status]");
        if (!statusEl) return;
        statusEl.hidden = !text;
        statusEl.classList?.toggle?.("is-error", Boolean(isError));
        statusEl.textContent = text || "";
      };

      dialog.addEventListener("cancel", event => {
        event.preventDefault();
        if (!busyDialog) finish({ ok: false, cancelled: true });
      });

      dialog.addEventListener("change", event => {
        if (busyDialog) return;
        const itemBox = event.target?.closest?.("[data-exp-item-check]");
        if (itemBox) {
          const key = itemBox.dataset?.expItemCheck;
          if (key) {
            if (itemBox.checked) selectedKeys.add(key);
            else selectedKeys.delete(key);
            repaint();
          }
          return;
        }
        const addonBox = event.target?.closest?.("[data-exp-addon-check]");
        if (addonBox) {
          const addonId = addonBox.dataset?.expAddonCheck;
          if (addonId) {
            const cur = optionalSelections[addonId] || {};
            optionalSelections[addonId] = { ...cur, enabled: Boolean(addonBox.checked) };
            repaint();
          }
          return;
        }
        const shadowBox = event.target?.closest?.("[data-exp-clear-shadow]");
        if (shadowBox) {
          clearShadowChecked = Boolean(shadowBox.checked);
          repaint();
        }
      });

      dialog.addEventListener("click", async event => {
        if (event.target === dialog && !busyDialog && typeof dialog.getBoundingClientRect === "function") {
          const box = dialog.getBoundingClientRect();
          if (event.clientX < box.left || event.clientX > box.right
              || event.clientY < box.top || event.clientY > box.bottom) {
            finish({ ok: false, cancelled: true });
            return;
          }
        }
        if (event.target?.closest?.("[data-exp-close]") && !busyDialog) {
          finish({ ok: false, cancelled: true });
          return;
        }

        const navBtn = event.target?.closest?.("[data-exp-nav]");
        if (navBtn && !busyDialog) {
          const hash = navBtn.dataset?.expNav || "";
          finish({ ok: false, cancelled: true, navigatedTo: hash });
          if (hash && typeof window !== "undefined" && window.location) {
            window.location.hash = hash;
          }
          return;
        }

        const layerBtn = event.target?.closest?.("[data-exp-layer]");
        if (layerBtn && !busyDialog) {
          const nextLayer = layerBtn.dataset?.expLayer;
          if ((nextLayer === "role" || nextLayer === "window") && nextLayer !== writeLayer) {
            busyDialog = true;
            setStatus("正在读取所选范围的配置…");
            try {
              const refreshed = await readExperienceLiveState({ writeLayer: nextLayer });
              if (refreshed.scopeKey === activeScope()) {
                liveState = refreshed;
                writeLayer = nextLayer;
                diff = computeExperienceDiff(preset, liveState);
                selectedKeys = defaultSelectionFor(diff);
                clearShadowChecked = diff.shadowedFields.length > 0;
                needsRefreshRetry = false;
                repaint();
              }
            } catch {
              setStatus("切换范围读取失败，请稍后重试。", { isError: true });
            } finally {
              busyDialog = false;
            }
          }
          return;
        }

        const groupToggle = event.target?.closest?.("[data-exp-toggle-group]");
        if (groupToggle && !busyDialog) {
          const groupName = groupToggle.dataset?.expToggleGroup;
          const grp = diff.groups.find(g => g.group === groupName);
          if (grp) {
            const allOn = grp.rows.every(r => selectedKeys.has(r.itemKey));
            for (const r of grp.rows) {
              if (allOn) selectedKeys.delete(r.itemKey);
              else selectedKeys.add(r.itemKey);
            }
            repaint();
          }
          return;
        }

        const choiceBtn = event.target?.closest?.("[data-exp-addon-choice]");
        if (choiceBtn && !busyDialog) {
          const addonId = choiceBtn.dataset?.expAddonChoice;
          const value = Number(choiceBtn.dataset?.expChoiceValue);
          if (addonId && Number.isFinite(value)) {
            optionalSelections[addonId] = { enabled: true, value };
            repaint();
          }
          return;
        }

        const resetShadowBtn = event.target?.closest?.("[data-exp-reset-shadow-now]");
        if (resetShadowBtn && !busyDialog && diff.shadowedFields.length) {
          busyDialog = true;
          resetShadowBtn.disabled = true;
          setStatus("正在清理本窗口旧覆盖…");
          try {
            const res = await resetShadowedWindowFields(liveState.routes, diff.shadowedFields);
            const refreshed = await readExperienceLiveState({ writeLayer });
            liveState = refreshed;
            diff = computeExperienceDiff(preset, liveState);
            clearShadowChecked = diff.shadowedFields.length > 0;
            repaint();
            setStatus(res.message);
            refreshSurfacesAfterMutation({ action: "reset_shadow", ...res });
          } catch {
            setStatus("清理本窗口旧覆盖失败，请稍后重试。", { isError: true });
          } finally {
            busyDialog = false;
          }
          return;
        }

        const confirmBtn = event.target?.closest?.("[data-exp-confirm]");
        if (!confirmBtn || busyDialog || confirmBtn.disabled) return;
        const closeBtns = dialog.querySelectorAll ? [...dialog.querySelectorAll("[data-exp-close]")] : [];
        busyDialog = true;
        confirmBtn.disabled = true;
        confirmBtn.textContent = "正在保存…";
        for (const btn of closeBtns) btn.disabled = true;
        setStatus(needsRefreshRetry ? "正在重新获取最新配置令牌并重试…" : "正在保存已勾选的设置…");

        if (needsRefreshRetry) {
          const fresh = await readExperienceLiveState({ writeLayer }).catch(() => null);
          if (fresh && fresh.scopeKey === activeScope()) {
            liveState = fresh;
            diff = computeExperienceDiff(preset, liveState);
          }
          needsRefreshRetry = false;
        }

        const res = await applyExperiencePreset(presetId, {
          liveState,
          writeLayer,
          selectedKeys,
          optionalSelections,
          clearShadowedFields: clearShadowChecked ? diff.shadowedFields : [],
        });
        busyDialog = false;
        if (res.ok) {
          refreshSurfacesAfterMutation(res);
          finish(res);
          if (typeof onApplied === "function") onApplied(res);
        } else {
          for (const btn of closeBtns) btn.disabled = false;
          /* Bug #4 修复：失败时解锁确认按钮，支持一键重新拉取最新令牌后重试！ */
          confirmBtn.disabled = false;
          confirmBtn.textContent = "重新拉取并重试";
          needsRefreshRetry = true;
          setStatus(res.message || "保存未完成，请点击重试。", { isError: true });
        }
      });

      dialog.tabIndex = -1;
      dialog.showModal();
      dialog.focus?.({ preventScroll: true });
    });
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
        ? `<div class="exp-undo-bar" role="status" data-exp-undo-bar>
            <span>刚刚已切换至「<strong>${esc(undoSnap.presetLabel)}</strong>」，刷新后仍可随时一键无损撤销。</span>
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
      </section>`;
    }

    if (variant === "compact") {
      const leadTitle = surface === "decision"
        ? "想要一键开启全套自然活人升级？"
        : "互动体验模式（经典原味 ↔ 灵动升级）";
      const leadNote = surface === "decision"
        ? "逐项勾选同步群聊情景防抖、硬节奏防话痨、自然距离引用、真睡眠与体感短语；更高档设置自动保留，随时支持撤销。"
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
          <small>逐项勾选纯中文前后差异再落盘，更高档设置自动保留，随时一键撤销。</small>
        </div>
        <div class="text-exp-actions">
          <button type="button" class="button small${activeId === "classic_original" ? " is-exp-current" : ""}" data-experience-preset="classic_original" ${busy ? "disabled" : ""}>🌿 经典原味</button>
          <button type="button" class="button small primary${activeId === "natural_upgraded" ? " is-exp-current" : ""}" data-experience-preset="natural_upgraded" ${busy ? "disabled" : ""}>✨ 灵动升级（推荐）</button>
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

  function syncHost(container) {
    if (!container?.querySelectorAll) return false;
    const hosts = container.querySelectorAll("[data-experience-presets-host]");
    if (!hosts.length) return false;
    let updated = false;
    for (const host of hosts) {
      const variant = host.dataset?.experiencePresetsHost || "";
      if (!variant) continue;
      const surface = host.dataset?.expSurface || "";
      host.outerHTML = renderCard({ variant, surface });
      updated = true;
    }
    return updated;
  }

  function showGlobalToast(message) {
    if (!message || typeof document === "undefined") return;
    if (typeof window !== "undefined" && typeof window.toast === "function") {
      window.toast(message);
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
        help: "逐项预览纯中文差异并切回熟悉稳健的经典互动节奏与表达方式：标准群聊防抖、温和提示护栏、经典固定引用、保留动作括号、睡眠延后 15 分钟与结构化状态，随时一键撤销。",
        aliases: [
          "经典", "经典原味", "经典模式", "原味", "Classic", "体验模式", "体验预设",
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
    ];
  }

  const api = {
    EXPERIENCE_PRESETS,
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
    openExperiencePresetDialog,
    undoLastExperiencePreset,
    getLastExperienceUndo,
    renderCard,
    syncHost,
    handleActionClick,
    subscribe,
    searchEntries,
  };

  if (typeof window !== "undefined") {
    window.CompanionSearchRegistry?.register?.("module.experiencePresets", searchEntries);
    registerExperienceFieldTiers(window.CompanionConfigTiers);
    if (typeof window.addEventListener === "function") {
      window.addEventListener("companion:scope-changed", () => {
        cachedLive.updatedAt = 0;
        if (listeners.size && typeof document !== "undefined" && document.querySelector?.("[data-experience-presets-host]")) {
          void refreshLiveStatus({ force: true });
        }
      });
    }
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
      document.addEventListener("DOMContentLoaded", () => {
        registerExperienceFieldTiers(window.CompanionConfigTiers);
      }, { once: true });
    }
  }

  return api;
})();
