/* 陪伴小屋 · 三层渐进配置视图模块（CompanionConfigTiers）
 *
 * 为配置壳、左侧导航、统一工作台、全部功能与全局搜索提供纯前端三层心智分级：
 *   1. core（新手核心）：聚焦最常用的 6 大高频设置项，一屏零负担上手；
 *   2. advanced（常用进阶）：展开日常调优分组（记忆、防抖、作息、节日与关怀等）；
 *   3. expert（专家实验室）：完整展示全部底层配置与诊断项（默认兼容，不破坏既有测试）。
 *
 * 安全保护与无侵入契约：
 *   - 任何存在未保存改动（dirty）的表单项或分区，无论当前切到哪个层级，绝不被隐藏或丢弃；
 *   - 搜索框命中高阶配置时自动穿透展示，并标示清晰中文层级徽标；
 *   - 纯前端零侵入：不修改后端配置 Schema；偏好优先协同 browser_preferences，
 *     并在无痕 / 沙箱 iframe 下自动回退至 localStorage / sessionStorage / 内存缓存。
 */
(function initCompanionConfigTiers(global) {
  "use strict";

  const STORAGE_PREFIX = "companion.config-tier.v1:";
  const EVENT_NAME = "companion:config-tier-changed";
  const DEFAULT_TIER = "expert";

  const TIERS = Object.freeze([
    Object.freeze({
      id: "core",
      order: 1,
      label: "新手核心",
      shortLabel: "新手核心 6 项",
      badge: "核心 6 项",
      desc: "只聚焦最常用的 6 项核心设置，一屏看懂、轻松上手",
    }),
    Object.freeze({
      id: "advanced",
      order: 2,
      label: "常用进阶",
      shortLabel: "常用进阶",
      badge: "日常调优",
      desc: "展开记忆、防抖、生活作息、节日与关怀等常用设置",
    }),
    Object.freeze({
      id: "expert",
      order: 3,
      label: "专家实验室",
      shortLabel: "专家实验室",
      badge: "全量视图",
      desc: "完整展示全部底层配置、算法参数与诊断工具",
    }),
  ]);

  const TIER_BY_ID = Object.freeze(Object.fromEntries(TIERS.map(item => [item.id, item])));
  const VALID_TIERS = new Set(TIERS.map(item => item.id));

  /* 新手核心 6 大高频设置项：一屏直达，大白话中文，绝不露原始英文配置键。 */
  const CORE_SIX = Object.freeze([
    Object.freeze({
      id: "persona_identity",
      index: 1,
      title: "人设形象",
      subtitle: "设定角色称呼、头像与说话气质",
      icon: "user-round",
      route: Object.freeze({ next: "manage", tab: "governance", subtab: "profile" }),
      navSections: Object.freeze(["governance"]),
      groups: Object.freeze(["role_profile"]),
    }),
    Object.freeze({
      id: "primary_model",
      index: 2,
      title: "主回复模型",
      subtitle: "选择日常聊天使用的对话模型与线路",
      icon: "sliders-horizontal",
      route: Object.freeze({ next: "manage", tab: "models", subtab: "fn" }),
      navSections: Object.freeze(["models"]),
      groups: Object.freeze(["model"]),
    }),
    Object.freeze({
      id: "proactive_rhythm",
      index: 3,
      title: "主动找你节奏",
      subtitle: "决定会不会主动发消息、每天几次与档位",
      icon: "heart-handshake",
      route: Object.freeze({ next: "manage", tab: "contact" }),
      navSections: Object.freeze(["contact"]),
      groups: Object.freeze(["proactive.contact"]),
    }),
    Object.freeze({
      id: "voice_switch",
      index: 4,
      title: "语音开关",
      subtitle: "开启语音朗读，调整触发方式与声线",
      icon: "volume-2",
      route: Object.freeze({ next: "manage", tab: "expression", subtab: "voice" }),
      navSections: Object.freeze(["expression"]),
      groups: Object.freeze(["conversation.presentation"]),
    }),
    Object.freeze({
      id: "stickers_images",
      index: 5,
      title: "表情包与配图",
      subtitle: "管理聊天表情包与角色配图的开关和触发",
      icon: "image",
      route: Object.freeze({ next: "manage", tab: "output", subtab: "visual" }),
      navSections: Object.freeze(["output"]),
      groups: Object.freeze(["reaction", "image.output"]),
    }),
    Object.freeze({
      id: "quiet_boundaries",
      index: 6,
      title: "基础打扰边界",
      subtitle: "设置夜间免打扰时段与连续未回暂停",
      icon: "moon-star",
      route: Object.freeze({ next: "manage", tab: "contact", focusField: "quiet_enabled" }),
      navSections: Object.freeze(["contact", "decision"]),
      groups: Object.freeze(["proactive.contact", "busy_gate", "private_access"]),
    }),
  ]);

  /* 左侧导航分区所属层级。 */
  const NAV_SECTION_TIERS = Object.freeze({
    help: "core",
    setup: "core",
    host: "core",
    governance: "core",
    models: "core",
    contact: "core",
    expression: "core",
    output: "core",
    appearance: "core",
    identity: "advanced",
    "identity-people": "advanced",
    "identity-groups": "advanced",
    "identity-access": "advanced",
    "identity-feelings": "advanced",
    memory: "advanced",
    learning: "advanced",
    understanding: "advanced",
    decision: "advanced",
    maintenance: "expert",
    perception: "expert",
    action: "expert",
    phone: "expert",
    mobile: "expert",
    data: "expert",
    all: "expert",
  });

  /* 配置分组默认层级（未单独细分的字段继承分组层级）。 */
  const GROUP_DEFAULT_TIERS = Object.freeze({
    role_profile: "advanced",
    "proactive.contact": "advanced",
    "conversation.presentation": "advanced",
    reaction: "advanced",
    "image.output": "advanced",
    busy_gate: "core",
    private_access: "core",
    private_access_installation: "core",
    group_access: "core",
    memory: "advanced",
    life: "advanced",
    knowledge: "advanced",
    person: "advanced",
    "role.growth.skills": "advanced",
    library: "advanced",
    image_review: "advanced",
    quota: "advanced",
    group_participation: "advanced",
    expression_learning: "advanced",
    web_understanding: "advanced",
    "photo.reference": "advanced",
    wardrobe: "advanced",
    "device.phone": "expert",
    screen: "expert",
    recall: "expert",
    relay: "expert",
    qzone: "expert",
    budget: "expert",
    "content.authoring": "expert",
  });

  /* 段落级层级映射（如主动联系与回复设置中的逻辑段落）。 */
  const SECTION_TIERS = Object.freeze({
    "proactive.contact": Object.freeze({
      master: "core",
      rhythm: "core",
      quiet: "core",
      intensity: "advanced",
      greeting: "advanced",
      morning: "advanced",
      meal: "advanced",
      date: "advanced",
      weather: "advanced",
      bond: "advanced",
      daily: "advanced",
      followup: "advanced",
      appointment: "advanced",
      action: "advanced",
      context: "advanced",
      freshness: "expert",
      dedup: "expert",
      judgement: "expert",
      share: "expert",
      news: "expert",
      web: "expert",
      selflink: "expert",
      balance: "expert",
      screen: "expert",
      prompts: "expert",
    }),
    "conversation.presentation": Object.freeze({
      voice: "core",
      style: "core",
      segment: "advanced",
      cleanup: "expert",
      components: "advanced",
      checks: "expert",
      debounce: "advanced",
      closing: "advanced",
      wakeup_direct: "advanced",
      group_air_guard: "expert",
      group_content_safety: "expert",
      media_permissions: "advanced",
      context_image: "advanced",
      native_image: "advanced",
      image_narration: "advanced",
      video_narration: "advanced",
      file_understanding: "advanced",
      forwards: "advanced",
      tools: "expert",
    }),
    role_profile: Object.freeze({
      identity: "core",
      persona: "core",
      speech_style: "core",
      background: "advanced",
      habits: "advanced",
      boundaries: "advanced",
    }),
  });

  /* 字段级精确层级覆盖（按 group -> field 映射，最精细优先级）。 */
  const FIELD_TIERS = Object.freeze({
    role_profile: Object.freeze({
      name: "core",
      avatar_data_url: "core",
      gender: "core",
      birthday: "core",
      age: "core",
      occupation: "core",
      species: "core",
      identity: "core",
      personality: "core",
      tone: "core",
      first_person: "core",
      speech_style: "core",
      signature_phrases: "core",
      voice_examples: "core",
    }),
    "proactive.contact": Object.freeze({
      enabled: "core",
      automatic_enabled: "core",
      proactive_intensity_preset: "core",
      max_contacts_24h: "core",
      interval_seconds: "core",
      idle_seconds: "core",
      quiet_enabled: "core",
      quiet_start: "core",
      quiet_end: "core",
      quiet_timezone: "core",
      cross_platform_quiet_scope: "core",
      cross_platform_quiet_seconds: "core",
      compose_protocol: "core",
      unanswered_pause_after: "core",
      unanswered_slowdown_start: "advanced",
      unanswered_max_interval_multiplier: "expert",
      enable_proactive_burst: "advanced",
      enable_daily_greetings: "advanced",
      greeting_morning_window: "advanced",
      greeting_noon_window: "advanced",
      greeting_evening_window: "advanced",
      custom_anchor_windows: "advanced",
      meal_checkin_enabled: "advanced",
      date_checkin_enabled: "advanced",
      weather_checkin_enabled: "advanced",
      proactive_expression_style: "advanced",
      proactive_hour_activity_enabled: "advanced",
      proactive_hour_activity_curve: "expert",
      proactive_cadence_engine: "expert",
      dedup_enabled: "expert",
      dedup_policies: "expert",
      dedup_min_shared_tokens: "expert",
      dedup_min_overlap_ratio: "expert",
      silence_min_confidence: "expert",
      silence_feedback_penalty: "expert",
      enable_llm_proactive_persona_judge: "expert",
      proactive_persona_judge_threshold: "expert",
      proactive_persona_judge_cache_minutes: "expert",
      planning_history_material_limit: "expert",
      writing_history_material_limit: "expert",
      date_event_window_minutes: "expert",
      weather_event_window_minutes: "expert",
    }),
    "conversation.presentation": Object.freeze({
      enabled: "core",
      streaming: "core",
      style_prompt: "core",
      reply_length_preference: "core",
      strip_action_brackets_enabled: "advanced",
      attention_drift_level: "advanced",
      group_air_guard_mode: "advanced",
      reply_quote_policy: "advanced",
      voice_enabled: "core",
      voice_trigger_mode: "core",
      voice_probability: "core",
      voice_daily_voice_probability: "advanced",
      voice_gate_prompt: "advanced",
      voice_language: "core",
      voice_provider_id: "core",
      voice_delivery_mode: "core",
      voice_generation_mode: "advanced",
      voice_conversion_scope: "advanced",
      voice_segment_mode: "advanced",
      voice_min_speech_chars: "advanced",
      voice_max_speech_chars: "advanced",
      voice_direction_mode: "advanced",
      voice_asmr_enabled: "advanced",
      voice_asmr_mode: "advanced",
      voice_asmr_reference_id: "advanced",
      voice_asmr_dsp_profile: "advanced",
      voice_asmr_ear_motion: "expert",
      voice_asmr_qq_stereo_mode: "expert",
      voice_asmr_room_tone: "expert",
      voice_qq_voice_normalize: "advanced",
      voice_prosody_enabled: "advanced",
      voice_prosody_extension_id: "expert",
      voice_prosody_rhythm: "advanced",
      voice_prosody_tidy: "advanced",
      voice_prosody_shape_enabled: "expert",
      voice_prosody_emotion_shape: "expert",
      voice_prosody_zh_pitch: "expert",
      voice_prosody_zh_tempo: "expert",
      voice_prosody_zh_eq: "expert",
      voice_prosody_ja_pitch: "expert",
      voice_prosody_ja_tempo: "expert",
      voice_prosody_ja_eq: "expert",
      voice_prosody_en_pitch: "expert",
      voice_prosody_en_tempo: "expert",
      voice_prosody_en_eq: "expert",
      voice_cooldown_seconds: "advanced",
      voice_timeout_seconds: "expert",
      voice_private_zh_provider_id: "expert",
      voice_private_ja_provider_id: "expert",
      voice_private_en_provider_id: "expert",
      voice_group_zh_provider_id: "expert",
      voice_group_ja_provider_id: "expert",
      voice_group_en_provider_id: "expert",
      llm_controlled: "advanced",
      max_segments: "core",
      min_segment_chars: "advanced",
      part_gap_mode: "advanced",
      part_gap_ms: "advanced",
      part_gap_min_ms: "advanced",
      part_gap_max_ms: "advanced",
      part_gap_log_base: "expert",
      rule_mode: "advanced",
      rule_regex: "expert",
      split_words: "expert",
      match_width_variants: "expert",
      prompt: "expert",
      streaming_mode: "advanced",
      t2i_segmentation_mode: "expert",
      enable_humanized_expression: "advanced",
      humanized_expression_prompt: "advanced",
      passive_cadence_enabled: "advanced",
      passive_cadence_engine: "expert",
      multimodal_gate_engine: "advanced",
      private_debounce_enabled: "advanced",
      private_debounce_semantic_mode: "advanced",
      private_debounce_semantic_enabled: "expert",
      private_debounce_min_ms: "advanced",
      private_debounce_max_ms: "advanced",
      private_debounce_total_ms: "expert",
      private_closing_guard_enabled: "advanced",
      private_closing_guard_window_seconds: "advanced",
      private_closing_guard_prompt_enabled: "expert",
      content_cleanup_enabled: "expert",
      content_cleanup_mode: "expert",
      content_cleanup_scope: "expert",
      content_cleanup_rule: "expert",
      content_cleanup_words: "expert",
      content_replacement_enabled: "expert",
      content_replacements: "expert",
      framework_error_guard_enabled: "expert",
      enable_forbidden_word_recall: "expert",
      recall_forbidden_words: "expert",
      recall_forbidden_scope: "expert",
      recall_forbidden_word_case_sensitive: "expert",
      reply_diagnostic_limit: "expert",
      private_tool_profile: "expert",
      private_tool_groups: "expert",
      web_search_max_per_turn: "expert",
      video_max_selected_frames: "expert",
      group_tool_profile: "expert",
      component_order: "expert",
      group_wakeup_log_limit: "expert",
      group_wakeup_topic_interest_max_boost: "expert",
      group_wakeup_debounce_pending_penalty: "expert",
      private_image_vision_cache_max_items: "expert",
      private_image_provider_failure_cooldown_seconds: "expert",
      enable_group_injection_guard: "expert",
      enable_group_privacy_guard: "expert",
      enable_group_reality_promise_guard: "expert",
    }),
    reaction: Object.freeze({
      enabled: "core",
      trigger_probability: "advanced",
      cooldown_seconds: "advanced",
    }),
    "image.output": Object.freeze({
      chat_image_enabled: "core",
      enabled: "core",
      auto_send: "core",
      trigger_mode: "core",
      style_preset: "core",
      scene_presets_json: "expert",
      negative_prompt: "expert",
      edit_fixed_prompt: "expert",
      edit_negative_prompt: "expert",
    }),
    busy_gate: Object.freeze({
      enabled: "core",
      keywords: "advanced",
    }),
    private_access: Object.freeze({
      dialogue_default: "core",
      proactive_default: "core",
      cooldown_seconds: "advanced",
    }),
    private_access_installation: Object.freeze({
      dialogue_default: "core",
      proactive_default: "core",
      cooldown_seconds: "advanced",
    }),
    group_access: Object.freeze({
      non_whitelisted_policy: "core",
      non_whitelisted_admin_scope: "core",
      non_whitelisted_memory_mode: "core",
    }),
    life: Object.freeze({
      sleep_enabled: "advanced",
      sleepy_minutes: "expert",
      wind_down_minutes: "expert",
      wake_recovery_minutes: "expert",
      homeostasis_chat_burst_window_seconds: "expert",
      homeostasis_coregulation_hourly_cap_pct: "expert",
      diary_enabled: "advanced",
      reading_enabled: "advanced",
      enable_rest_reply_simulation: "advanced",
      rest_reply_mode: "expert",
    }),
    memory: Object.freeze({
      enabled: "advanced",
      reflection_enabled: "advanced",
      reflection_time: "advanced",
      timezone: "advanced",
    }),
  });

  const memoryFallback = new Map();
  const subscribers = new Set();
  const penetratedTargets = new Set();
  const temporarilyExpandedGroups = new Set();
  let coreSixExpanded = true;
  let currentTierCache = null;
  let activeIdentityCache = null;

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, ch => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  function normalizeTier(value) {
    const raw = typeof value === "string" ? value.trim().toLowerCase() : "";
    return VALID_TIERS.has(raw) ? raw : null;
  }

  function tierRank(tierId) {
    return TIER_BY_ID[normalizeTier(tierId) || DEFAULT_TIER].order;
  }

  function tierMeta(tierId) {
    return TIER_BY_ID[normalizeTier(tierId) || DEFAULT_TIER];
  }

  function currentIdentity() {
    try {
      const id = global.CompanionProduct?.browserPreferencesIdentity?.();
      if (typeof id === "string" && id.trim()) return id.trim();
    } catch {}
    return "local";
  }

  function storageKey(identity) {
    return STORAGE_PREFIX + (identity || currentIdentity());
  }

  function readBrowserPreferenceTier() {
    try {
      const prefs = global.CompanionProduct?.browserPreferences?.();
      if (prefs && typeof prefs === "object" && Object.prototype.hasOwnProperty.call(prefs, "config_tier")) {
        return normalizeTier(prefs.config_tier);
      }
    } catch {}
    return null;
  }

  function readStoredTier(identity) {
    const id = identity || currentIdentity();
    const fromBrowserPrefs = readBrowserPreferenceTier();
    if (fromBrowserPrefs) {
      memoryFallback.set(id, fromBrowserPrefs);
      return fromBrowserPrefs;
    }
    const key = storageKey(id);
    for (const getter of [() => global.localStorage, () => global.sessionStorage]) {
      try {
        const storage = getter();
        if (!storage || typeof storage.getItem !== "function") continue;
        const found = normalizeTier(storage.getItem(key));
        if (found) {
          memoryFallback.set(id, found);
          return found;
        }
      } catch {
        // 无痕模式或沙箱 opaque-origin 禁止 Storage，静默降级至下一层
      }
    }
    if (memoryFallback.has(id)) return memoryFallback.get(id);
    return DEFAULT_TIER;
  }

  function writeStoredTier(tier, identity) {
    const id = identity || currentIdentity();
    const key = storageKey(id);
    memoryFallback.set(id, tier);
    for (const getter of [() => global.localStorage, () => global.sessionStorage]) {
      try {
        const storage = getter();
        if (storage && typeof storage.setItem === "function") {
          storage.setItem(key, tier);
        }
      } catch {
        // 无痕模式 / 沙箱 iframe：静默保留内存状态，不报错
      }
    }
    /* 协同现有 browser_preferences：仅在宿主浏览器偏好结构显式声明了 config_tier 键时回写，
       确保对未改动的后端零侵入、不触发 browser_preferences_invalid 告警。 */
    try {
      const product = global.CompanionProduct;
      const prefs = product?.browserPreferences?.();
      if (
        prefs
        && typeof prefs === "object"
        && Object.prototype.hasOwnProperty.call(prefs, "config_tier")
        && typeof product?.saveBrowserPreferences === "function"
      ) {
        Promise.resolve(product.saveBrowserPreferences({ config_tier: tier })).catch(() => false);
      }
    } catch {}
  }

  function getTier() {
    const identity = currentIdentity();
    if (currentTierCache === null || activeIdentityCache !== identity) {
      activeIdentityCache = identity;
      currentTierCache = readStoredTier(identity);
    }
    return currentTierCache;
  }

  function emitChange(previous, next, reason) {
    const detail = { previous, tier: next, reason: reason || "user" };
    for (const handler of [...subscribers]) {
      try { handler(detail); } catch {}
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

  function setTier(nextTier, { reason = "user", silent = false } = {}) {
    const normalized = normalizeTier(nextTier);
    if (!normalized) return false;
    const identity = currentIdentity();
    const previous = getTier();
    activeIdentityCache = identity;
    currentTierCache = normalized;
    writeStoredTier(normalized, identity);
    if (normalized === "core") coreSixExpanded = true;
    if (normalized === "expert") {
      penetratedTargets.clear();
      temporarilyExpandedGroups.clear();
    }
    if (!silent && previous !== normalized) {
      emitChange(previous, normalized, reason);
    }
    return true;
  }

  function onChange(handler) {
    if (typeof handler !== "function") return () => {};
    subscribers.add(handler);
    return () => subscribers.delete(handler);
  }

  /* === 分类与纯函数过滤引擎 === */

  const REGISTERED_GROUP_ALIASES = Object.freeze({
    "conversation.image_output": "image.output",
    "role.life": "life",
  });
  const registeredFieldTiers = new Map();

  function registerFieldTiers(table = {}) {
    if (!table || typeof table !== "object") return 0;
    let count = 0;
    for (const [rawGroup, fields] of Object.entries(table)) {
      const group = String(rawGroup || "").trim();
      if (!group || !fields || typeof fields !== "object") continue;
      const canonical = REGISTERED_GROUP_ALIASES[group] || group;
      let bucket = registeredFieldTiers.get(canonical);
      if (!bucket) {
        bucket = new Map();
        registeredFieldTiers.set(canonical, bucket);
      }
      for (const [rawField, rawTier] of Object.entries(fields)) {
        const field = String(rawField || "").trim();
        const tier = normalizeTier(rawTier);
        if (!field || !tier) continue;
        bucket.set(field, tier);
        count += 1;
      }
    }
    return count;
  }

  function lookupRegisteredFieldTier(group, field) {
    if (!group || !field || !registeredFieldTiers.size) return "";
    const direct = registeredFieldTiers.get(group);
    if (direct && direct.has(field)) return direct.get(field);
    const canonical = REGISTERED_GROUP_ALIASES[group];
    if (canonical) {
      const aliased = registeredFieldTiers.get(canonical);
      if (aliased && aliased.has(field)) return aliased.get(field);
    }
    return "";
  }

  function classifyNavSection(sectionId) {
    if (typeof sectionId !== "string" || !sectionId) return "expert";
    return NAV_SECTION_TIERS[sectionId] || "expert";
  }

  function classifyField({ group = "", section = "", field = "", navTab = "" } = {}) {
    const g = String(group || "").trim();
    const s = String(section || "").trim();
    const f = String(field || "").trim();
    const canonical = REGISTERED_GROUP_ALIASES[g] || g;

    const registered = lookupRegisteredFieldTier(g, f);
    if (registered) {
      return registered;
    }
    if (g && f && FIELD_TIERS[g] && Object.prototype.hasOwnProperty.call(FIELD_TIERS[g], f)) {
      return FIELD_TIERS[g][f];
    }
    if (canonical !== g && f && FIELD_TIERS[canonical] && Object.prototype.hasOwnProperty.call(FIELD_TIERS[canonical], f)) {
      return FIELD_TIERS[canonical][f];
    }
    if (g && s && SECTION_TIERS[g] && Object.prototype.hasOwnProperty.call(SECTION_TIERS[g], s)) {
      return SECTION_TIERS[g][s];
    }
    if (g && Object.prototype.hasOwnProperty.call(GROUP_DEFAULT_TIERS, g)) {
      return GROUP_DEFAULT_TIERS[g];
    }
    if (canonical !== g && Object.prototype.hasOwnProperty.call(GROUP_DEFAULT_TIERS, canonical)) {
      return GROUP_DEFAULT_TIERS[canonical];
    }
    if (navTab) {
      return classifyNavSection(navTab);
    }
    return "expert";
  }

  function penetrationKey({ group = "", section = "", field = "", tab = "" } = {}) {
    return `${String(group || "")}::${String(section || "")}::${String(field || "")}::${String(tab || "")}`;
  }

  function penetrate(target = {}, { silent = false } = {}) {
    const g = String(target.group || "");
    const s = String(target.section || "");
    const f = String(target.field || "");
    const t = String(target.tab || "");
    if (!g && !s && !f && !t) return false;
    penetratedTargets.add(penetrationKey({ group: g, section: s, field: f, tab: t }));
    if (g && f) penetratedTargets.add(penetrationKey({ group: g, field: f }));
    if (g && s) penetratedTargets.add(penetrationKey({ group: g, section: s }));
    if (f) penetratedTargets.add(penetrationKey({ field: f }));
    if (t) penetratedTargets.add(penetrationKey({ tab: t }));
    if (!silent) emitChange(getTier(), getTier(), "search_penetration");
    return true;
  }

  function penetrateMany(targets = []) {
    if (!Array.isArray(targets) || !targets.length) return false;
    let changed = false;
    for (const target of targets) {
      if (penetrate(target, { silent: true })) changed = true;
    }
    if (changed) emitChange(getTier(), getTier(), "search_penetration");
    return changed;
  }

  function isPenetrated({ group = "", section = "", field = "", tab = "" } = {}) {
    if (!penetratedTargets.size) return false;
    const g = String(group || "");
    const s = String(section || "");
    const f = String(field || "");
    const t = String(tab || "");
    return penetratedTargets.has(penetrationKey({ group: g, section: s, field: f, tab: t }))
      || (g && f && penetratedTargets.has(penetrationKey({ group: g, field: f })))
      || (g && s && penetratedTargets.has(penetrationKey({ group: g, section: s })))
      || (f && penetratedTargets.has(penetrationKey({ field: f })))
      || (t && penetratedTargets.has(penetrationKey({ tab: t })));
  }

  function clearPenetration() {
    if (!penetratedTargets.size) return;
    penetratedTargets.clear();
    emitChange(getTier(), getTier(), "clear_penetration");
  }

  function setGroupExpanded(groupId, expanded) {
    const key = String(groupId || "").trim();
    if (!key) return;
    if (expanded) temporarilyExpandedGroups.add(key);
    else temporarilyExpandedGroups.delete(key);
    emitChange(getTier(), getTier(), "group_expand");
  }

  function isGroupExpanded(groupId) {
    return temporarilyExpandedGroups.has(String(groupId || "").trim());
  }

  /* 评估单个配置项在当前层级下的可见性与安全状态。
   * 核心铁律：
   *   1) isDirty === true 永远可见（绝不偷偷藏掉或丢弃未保存改动）；
   *   2) 搜索命中或被搜索穿透的高阶项自动可见，并携带清晰中文层级徽标；
   *   3) 正常模式按 tierRank(fieldTier) <= tierRank(tier) 渐进过滤。
   */
  function evaluateFieldVisibility(options = {}) {
    const tier = normalizeTier(options.tier) || getTier();
    const fieldTier = normalizeTier(options.fieldTier) || classifyField(options);
    const isDirty = options.isDirty === true;
    const hasSearch = typeof options.searchQuery === "string" && options.searchQuery.trim().length > 0;
    const matchesSearch = options.matchesSearch === true;
    const penetrated = options.penetrated === true
      || (!Object.prototype.hasOwnProperty.call(options, "penetrated") && isPenetrated(options));
    const expandedGroup = options.expandedGroup === true
      || (options.group && isGroupExpanded(options.group));

    const exceedsTier = tierRank(fieldTier) > tierRank(tier);
    const meta = tierMeta(fieldTier);

    if (isDirty) {
      return {
        visible: true,
        reason: exceedsTier ? "dirty_pinned" : "tier_match",
        fieldTier,
        exceedsTier,
        pinnedByDirty: exceedsTier,
        penetratedBySearch: false,
        badgeText: exceedsTier ? `已修改 · ${meta.label}` : "",
      };
    }

    if ((hasSearch && matchesSearch) || penetrated) {
      return {
        visible: true,
        reason: exceedsTier ? "search_penetrated" : "tier_match",
        fieldTier,
        exceedsTier,
        pinnedByDirty: false,
        penetratedBySearch: exceedsTier,
        badgeText: exceedsTier ? `搜索穿透 · ${meta.label}` : "",
      };
    }

    if (expandedGroup) {
      return {
        visible: true,
        reason: exceedsTier ? "group_expanded" : "tier_match",
        fieldTier,
        exceedsTier,
        pinnedByDirty: false,
        penetratedBySearch: false,
        badgeText: exceedsTier ? meta.label : "",
      };
    }

    if (!exceedsTier) {
      return {
        visible: true,
        reason: "tier_match",
        fieldTier,
        exceedsTier: false,
        pinnedByDirty: false,
        penetratedBySearch: false,
        badgeText: "",
      };
    }

    return {
      visible: false,
      reason: "hidden_by_tier",
      fieldTier,
      exceedsTier: true,
      pinnedByDirty: false,
      penetratedBySearch: false,
      badgeText: meta.label,
    };
  }

  function toStringSet(value) {
    if (!value || typeof value === "string") return new Set();
    if (typeof value.has === "function") return value;
    if (typeof value[Symbol.iterator] === "function") return new Set(value);
    return new Set();
  }

  /* 批量过滤字段列表（用于工作台、全部功能与自定义表单页）。 */
  function filterFields({
    tier = getTier(),
    group = "",
    section = "",
    navTab = "",
    fields = [],
    dirtySet = null,
    searchQuery = "",
    matchField = null,
    penetratedSet = null,
    expandedGroup = false,
  } = {}) {
    const activeTier = normalizeTier(tier) || DEFAULT_TIER;
    const dirtyLookup = toStringSet(dirtySet);
    const penetratedLookup = toStringSet(penetratedSet);
    const query = String(searchQuery || "").trim();

    const visibleFields = [];
    const hiddenFields = [];
    const dirtyPinnedFields = [];
    const penetratedFields = [];
    const details = new Map();

    for (const rawItem of fields) {
      const fieldName = typeof rawItem === "string" ? rawItem : String(rawItem?.field || rawItem?.name || "");
      if (!fieldName) continue;
      const itemGroup = typeof rawItem === "object" && rawItem?.group ? rawItem.group : group;
      const itemSection = typeof rawItem === "object" && rawItem?.section ? rawItem.section : section;
      const itemNavTab = typeof rawItem === "object" && rawItem?.navTab ? rawItem.navTab : navTab;
      const isDirty = dirtyLookup.has(fieldName) || (typeof rawItem === "object" && rawItem?.dirty === true);
      const matchesSearch = query
        ? (typeof matchField === "function" ? Boolean(matchField(rawItem, query)) : true)
        : false;
      const penetrated = penetratedLookup.has(fieldName)
        || isPenetrated({ group: itemGroup, section: itemSection, field: fieldName, tab: itemNavTab });

      const evaluation = evaluateFieldVisibility({
        tier: activeTier,
        group: itemGroup,
        section: itemSection,
        field: fieldName,
        navTab: itemNavTab,
        isDirty,
        searchQuery: query,
        matchesSearch,
        penetrated,
        expandedGroup,
      });

      details.set(fieldName, evaluation);
      if (evaluation.visible) {
        visibleFields.push(rawItem);
        if (evaluation.pinnedByDirty) dirtyPinnedFields.push(rawItem);
        if (evaluation.penetratedBySearch) penetratedFields.push(rawItem);
      } else {
        hiddenFields.push(rawItem);
      }
    }

    return {
      tier: activeTier,
      visibleFields,
      hiddenFields,
      dirtyPinnedFields,
      penetratedFields,
      hiddenCount: hiddenFields.length,
      details,
    };
  }

  /* 评估左侧导航项可见性：当前页、含未保存改动页、被搜索穿透页永不隐藏。 */
  function evaluateNavVisibility({
    tier = getTier(),
    sectionId = "",
    activeSection = "",
    hasDirty = false,
    penetrated = false,
  } = {}) {
    const activeTier = normalizeTier(tier) || DEFAULT_TIER;
    const sectionTier = classifyNavSection(sectionId);
    const exceedsTier = tierRank(sectionTier) > tierRank(activeTier);
    const meta = tierMeta(sectionTier);
    const isPenetratedSection = penetrated || isPenetrated({ tab: sectionId });

    if (hasDirty) {
      return {
        visible: true,
        reason: exceedsTier ? "dirty_pinned" : "tier_match",
        sectionTier,
        exceedsTier,
        badgeText: exceedsTier ? "有未保存" : "",
      };
    }
    if (sectionId && sectionId === activeSection) {
      return {
        visible: true,
        reason: exceedsTier ? "active_pinned" : "tier_match",
        sectionTier,
        exceedsTier,
        badgeText: exceedsTier ? meta.label : "",
      };
    }
    if (isPenetratedSection) {
      return {
        visible: true,
        reason: exceedsTier ? "search_penetrated" : "tier_match",
        sectionTier,
        exceedsTier,
        badgeText: exceedsTier ? meta.label : "",
      };
    }
    return {
      visible: !exceedsTier,
      reason: exceedsTier ? "hidden_by_tier" : "tier_match",
      sectionTier,
      exceedsTier,
      badgeText: exceedsTier ? meta.label : "",
    };
  }

  /* === 渲染器（纯令牌语义 HTML，零硬编码色值/英文裸键） === */

  function renderTierBadge(tierId, { penetrated = false, dirtyPinned = false, compact = false } = {}) {
    const meta = tierMeta(tierId);
    const toneClass = dirtyPinned
      ? "is-dirty-pinned"
      : penetrated
        ? "is-penetrated"
        : `is-tier-${meta.id}`;
    const text = dirtyPinned
      ? `已修改 · ${meta.label}`
      : penetrated
        ? `搜索穿透 · ${meta.label}`
        : meta.label;
    return `<span class="cfg-tier-badge ${toneClass}${compact ? " is-compact" : ""}" data-cfg-tier-badge="${escapeHtml(meta.id)}">${escapeHtml(text)}</span>`;
  }

  function renderCoreSixHub({ activeSection = "" } = {}) {
    const cards = CORE_SIX.map(item => {
      const isCurrent = Boolean(activeSection && item.navSections.includes(activeSection));
      const attrs = [
        `data-cfg-core-jump="${escapeHtml(item.id)}"`,
        `data-go="${escapeHtml(item.route.next)}"`,
        `data-manage="${escapeHtml(item.route.tab)}"`,
        item.route.subtab ? `data-manage-subtab="${escapeHtml(item.route.subtab)}"` : "",
        item.route.focusField ? `data-cfg-focus-field="${escapeHtml(item.route.focusField)}"` : "",
      ].filter(Boolean).join(" ");
      return `<button type="button" class="cfg-core-card${isCurrent ? " is-current" : ""}" ${attrs}>
        <span class="cfg-core-card-num" aria-hidden="true">${item.index}</span>
        <span class="cfg-core-card-icon" aria-hidden="true"><i data-lucide="${escapeHtml(item.icon)}"></i></span>
        <span class="cfg-core-card-copy">
          <strong>${escapeHtml(item.title)}</strong>
          <small>${escapeHtml(item.subtitle)}</small>
        </span>
        <span class="cfg-core-card-arrow" aria-hidden="true"><i data-lucide="chevron-right"></i></span>
      </button>`;
    }).join("");

    return `<section class="cfg-core-hub" data-cfg-core-hub aria-label="新手核心 6 项速览">
      <div class="cfg-core-hub-head">
        <div class="cfg-core-hub-title">
          <strong>新手核心 6 项 · 一屏上手</strong>
          <span>先调好这 6 项就能愉快开始陪伴，其余进阶和底层参数已为你安静收起。</span>
        </div>
        <button type="button" class="cfg-core-hub-toggle" data-cfg-core-hub-toggle aria-expanded="${coreSixExpanded}">
          ${coreSixExpanded ? "收起清单" : "展开 6 项清单"}
        </button>
      </div>
      <div class="cfg-core-grid"${coreSixExpanded ? "" : " hidden"}>${cards}</div>
    </section>`;
  }

  function renderTierBar({
    activeSection = "",
    dirtyCount = 0,
    hiddenNavCount = 0,
    showCoreHub = true,
  } = {}) {
    const current = getTier();
    const currentMeta = tierMeta(current);
    const buttons = TIERS.map(item => {
      const selected = item.id === current;
      return `<button type="button" class="cfg-tier-pill${selected ? " is-active" : ""}" role="radio" aria-checked="${selected}" data-cfg-tier="${escapeHtml(item.id)}" title="${escapeHtml(item.desc)}">
        <span class="cfg-tier-pill-label">${escapeHtml(item.shortLabel)}</span>
      </button>`;
    }).join("");

    const dirtyTag = dirtyCount > 0
      ? `<span class="cfg-tier-meta-chip is-dirty" role="status">含 ${dirtyCount} 项未保存改动（切层不隐藏）</span>`
      : "";
    const hiddenHint = hiddenNavCount > 0 && current !== "expert"
      ? `<span class="cfg-tier-meta-chip">已收起 ${hiddenNavCount} 项高阶入口</span>`
      : "";
    const penetratedHint = penetratedTargets.size > 0 && current !== "expert"
      ? `<span class="cfg-tier-meta-chip is-penetrated">搜索已临时展开高阶项 <button type="button" class="cfg-tier-inline-btn" data-cfg-tier-clear-penetration>收起</button></span>`
      : "";

    const hubMarkup = showCoreHub && current === "core"
      ? renderCoreSixHub({ activeSection })
      : "";

    return `<div class="cfg-tier-shell" data-cfg-tier-shell data-active-tier="${escapeHtml(current)}">
      <div class="cfg-tier-bar">
        <div class="cfg-tier-bar-lead">
          <span class="cfg-tier-bar-title">配置视图</span>
          <div class="cfg-tier-segmented" role="radiogroup" aria-label="配置视图层级">${buttons}</div>
        </div>
        <div class="cfg-tier-bar-meta">
          <span class="cfg-tier-bar-desc">${escapeHtml(currentMeta.desc)}</span>
          ${dirtyTag}${hiddenHint}${penetratedHint}
        </div>
      </div>
      ${hubMarkup}
    </div>`;
  }

  /* 同步左侧导航栏可见性（不破坏任何按钮节点与焦点状态）。 */
  function applyRailFiltering(navRoot, { activeSection = "", dirtySections = null } = {}) {
    if (!navRoot || typeof navRoot.querySelectorAll !== "function") {
      return { hiddenCount: 0, totalCount: 0 };
    }
    const tier = getTier();
    const dirtySet = toStringSet(dirtySections);

    let hiddenCount = 0;
    let totalCount = 0;
    const links = [...navRoot.querySelectorAll("[data-shell-section]")];
    for (const link of links) {
      const sectionId = link.dataset?.shellSection || "";
      if (!sectionId) continue;
      totalCount += 1;
      const result = evaluateNavVisibility({
        tier,
        sectionId,
        activeSection,
        hasDirty: dirtySet.has(sectionId),
      });
      link.hidden = !result.visible;
      link.dataset.cfgTierLevel = result.sectionTier;
      if (result.badgeText) link.dataset.cfgTierPinned = result.badgeText;
      else delete link.dataset.cfgTierPinned;
      if (!result.visible) hiddenCount += 1;
    }

    const groups = [...navRoot.querySelectorAll(".shell-nav-group")];
    for (const group of groups) {
      const items = [...group.querySelectorAll("[data-shell-section]")];
      if (!items.length) continue;
      group.hidden = items.every(item => item.hidden);
    }

    let summaryNode = navRoot.querySelector?.("[data-cfg-rail-summary]");
    if (hiddenCount > 0 && tier !== "expert") {
      if (!summaryNode && typeof global.document?.createElement === "function") {
        summaryNode = global.document.createElement("button");
        summaryNode.type = "button";
        summaryNode.className = "cfg-rail-tier-note";
        summaryNode.setAttribute("data-cfg-rail-summary", "");
        summaryNode.setAttribute("data-cfg-tier", "expert");
        navRoot.appendChild(summaryNode);
      }
      if (summaryNode) {
        summaryNode.hidden = false;
        summaryNode.textContent = `已折叠 ${hiddenCount} 项高阶入口 · 展开全部`;
      }
    } else if (summaryNode) {
      summaryNode.hidden = true;
    }

    if (navRoot.dataset) navRoot.dataset.cfgRailTier = tier;
    return { hiddenCount, totalCount };
  }

  function handleTierInteraction(target) {
    if (!target || typeof target.closest !== "function") return false;
    const tierBtn = target.closest("[data-cfg-tier]");
    if (tierBtn) {
      const next = tierBtn.getAttribute?.("data-cfg-tier") || tierBtn.dataset?.cfgTier;
      if (next && VALID_TIERS.has(next)) {
        setTier(next, { reason: "user" });
        return true;
      }
    }
    const toggleHub = target.closest("[data-cfg-core-hub-toggle]");
    if (toggleHub) {
      coreSixExpanded = !coreSixExpanded;
      emitChange(getTier(), getTier(), "core_hub_toggle");
      return true;
    }
    const clearPen = target.closest("[data-cfg-tier-clear-penetration]");
    if (clearPen) {
      clearPenetration();
      return true;
    }
    const expandGroup = target.closest("[data-cfg-expand-group]");
    if (expandGroup) {
      const groupId = expandGroup.getAttribute?.("data-cfg-expand-group") || expandGroup.dataset?.cfgExpandGroup;
      if (groupId) {
        setGroupExpanded(groupId, !isGroupExpanded(groupId));
        return true;
      }
    }
    return false;
  }

  function collectDirtyCount() {
    let count = 0;
    try {
      const wbEditors = global.CompanionWorkbench?.dirtyEditors?.();
      if (Array.isArray(wbEditors)) {
        for (const ed of wbEditors) {
          count += Array.isArray(ed.fields) && ed.fields.length ? ed.fields.length : 1;
        }
      }
    } catch {}
    try {
      const guards = global.CompanionPageGuards?.dirty?.();
      if (Array.isArray(guards)) {
        for (const item of guards) {
          count += Array.isArray(item.fields) && item.fields.length ? item.fields.length : 1;
        }
      }
    } catch {}
    return count;
  }

  if (typeof global.addEventListener === "function") {
    global.addEventListener("companion:browser-preferences-changed", () => {
      const identity = currentIdentity();
      const restored = readStoredTier(identity);
      const prev = currentTierCache;
      activeIdentityCache = identity;
      currentTierCache = restored;
      if (prev !== null && prev !== restored) {
        emitChange(prev, restored, "browser_preferences_sync");
      }
    });
  }

  const api = {
    TIERS,
    TIER_BY_ID,
    CORE_SIX,
    DEFAULT_TIER,
    NAV_SECTION_TIERS,
    GROUP_DEFAULT_TIERS,
    SECTION_TIERS,
    FIELD_TIERS,
    EVENT_NAME,
    normalizeTier,
    tierRank,
    tierMeta,
    getTier,
    setTier,
    onChange,
    classifyNavSection,
    classifyField,
    registerFieldTiers,
    evaluateFieldVisibility,
    filterFields,
    evaluateNavVisibility,
    penetrate,
    penetrateMany,
    isPenetrated,
    clearPenetration,
    setGroupExpanded,
    isGroupExpanded,
    renderTierBadge,
    renderCoreSixHub,
    renderTierBar,
    applyRailFiltering,
    handleTierInteraction,
    collectDirtyCount,
    /* 供单元测试清空内存状态使用 */
    _resetForTest() {
      memoryFallback.clear();
      penetratedTargets.clear();
      temporarilyExpandedGroups.clear();
      registeredFieldTiers.clear();
      coreSixExpanded = true;
      currentTierCache = null;
      activeIdentityCache = null;
    },
  };

  global.CompanionConfigTiers = api;
  if (typeof global.CompanionExperiencePresets?.registerExperienceFieldTiers === "function") {
    try { global.CompanionExperiencePresets.registerExperienceFieldTiers(api); } catch (_) {}
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
