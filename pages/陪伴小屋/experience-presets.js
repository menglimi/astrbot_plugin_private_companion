/* 陪伴小屋「🌿 经典原味 ↔ ✨ 灵动升级」体验预设单一真源内核。
 *
 * 设计契约：
 * - 纯声明式配方，绝不新增后端全局黑盒总开关；
 * - 写入前逐组拉取实时配置计算纯中文 Diff（0 裸英文键），展示居中模态确认窗；
 * - 逐组携带 edit_token / role_edit_token 乐观锁安全落盘（role.state 走 POST .../state/command）；
 * - 灵动升级同步联动父开关 reply_quote_enabled: true，避免 reply_quote_policy 静默短路失效；
 * - 加载顺序位于 search-engine.js 之后，自动向 CompanionSearchRegistry 注册可搜条目，
 *   并在 CompanionConfigTiers 存在时自动将 EXPERIENCE_FIELD_TIERS 接入三层配置视图。 */
"use strict";
window.CompanionExperiencePresets = (() => {
  const esc = v => String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");

  const EXPERIENCE_PRESETS = Object.freeze([
    Object.freeze({
      id: "classic_original",
      icon: "🌿",
      title: "经典原味",
      subtitle: "Classic · 熟悉稳健",
      badge: "熟悉稳健",
      tagline: "完全沿用经典互动节奏与表达风格，随时可无缝切换",
      summary: "采用标准群聊防抖、温和提示空气护栏、默认关闭触发引用（经典固定策略）、保留动作括号、睡眠延后 15 分钟、自然适中篇幅、关闭话题联想，采用结构化状态。",
      highlights: Object.freeze([
        "标准防抖 · 温和提示护栏",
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
            strip_action_brackets_enabled: false,
            reply_length_preference: "balanced",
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
      tagline: "更懂读空气、更自然接话、更像住在身边的真实伙伴",
      summary: "一键启用智能情景防抖（裸图等图说）、硬节奏防话痨、自动开启引用触发消息并切至智能距离引用、自动清理动作戏括号、真睡到醒再补看、轻微话题联想、均衡充实日常与第一人称体感短语。",
      highlights: Object.freeze([
        "情景防抖 · 硬节奏防话痨",
        "开启智能距离引用 · 清理动作括号",
        "真睡到醒补看 · 均衡日常 · 体感短语",
      ]),
      patches: Object.freeze([
        Object.freeze({
          group: "conversation.presentation",
          changes: Object.freeze({
            group_debounce_preset: "smart_natural",
            group_air_guard_mode: "hard_debt",
            reply_quote_enabled: true,
            reply_quote_policy: "smart_gap",
            strip_action_brackets_enabled: true,
            reply_length_preference: "balanced",
            attention_drift_level: "subtle",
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

  const EXPERIENCE_GROUP_LABELS = Object.freeze({
    "conversation.presentation": "对话与表达节奏",
    life: "作息与睡眠策略",
    "role.state": "日程与状态融入",
  });

  const EXPERIENCE_FIELD_LABELS = Object.freeze({
    group_debounce_preset: "群聊防抖预设档位",
    group_air_guard_mode: "空气护栏约束方式",
    reply_quote_enabled: "引用触发消息",
    reply_quote_policy: "消息引用触发策略",
    strip_action_brackets_enabled: "自动清理动作戏括号",
    reply_length_preference: "回复篇幅倾向",
    attention_drift_level: "话题联想活泼度",
    rest_sleep_action: "睡着后收到消息怎么处理",
    planning_density: "每日日程安排密度",
    state_projection_style: "状态融入对话的方式",
  });

  const EXPERIENCE_VALUE_LABELS = Object.freeze({
    group_debounce_preset: Object.freeze({
      off: "关闭防抖",
      standard: "标准合并（经典）",
      smart_natural: "智能自然（情景防抖）",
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
      smart_gap: "智能距离引用",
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
  });

  /* 三层渐进式视图字段归属声明（与 CompanionConfigTiers 对齐并实时接线）。 */
  const EXPERIENCE_FIELD_TIERS = Object.freeze({
    "conversation.presentation": Object.freeze({
      reply_length_preference: "core",
      max_segments: "core",
      reply_quote_enabled: "advanced",
      group_debounce_preset: "advanced",
      group_air_guard_mode: "advanced",
      reply_quote_policy: "advanced",
      strip_action_brackets_enabled: "advanced",
      attention_drift_level: "advanced",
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
      try { tiersApi.registerFieldTiers(EXPERIENCE_FIELD_TIERS); } catch (_) {}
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
      try {
        tiersApi.classifyField = wrappedClassify;
      } catch (_) {}
    }
    return true;
  }

  const undoByScope = new Map();
  let cachedLive = { scopeKey: "", status: null, updatedAt: 0, promise: null };
  const listeners = new Set();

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

  const product = () => window.CompanionProduct;
  const activeScope = () => product()?.scopeKey?.() || "";
  const req = (method, route, body) => {
    const p = product();
    if (typeof p?.request === "function") return p.request(method, route, body, {bypassCache: method === "GET"});
    const bridge = p?.bridgeNow?.() || (typeof window !== "undefined" ? window.AstrBotPluginPage : null);
    if (!bridge) return Promise.reject(new Error("bridge_unavailable"));
    return method === "GET" ? bridge.apiGet(route, body) : bridge.apiPost(route, body);
  };
  const opKey = prefix => (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? `${prefix}-${crypto.randomUUID()}`
    : `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`);

  function formatExperienceValue(field, value) {
    if (typeof value === "boolean") return value ? "开启" : "关闭";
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
    const rel = path => {
      if (typeof path !== "string" || !path) return "";
      if (typeof p?.relative === "function") return p.relative(path);
      return path.replace(/^\/astrbot_plugin_private_companion\//, "").replace(/^\/+/, "");
    };
    return {
      reply: rel(role.reply_api),
      config: rel(role.config_api),
      state: rel(role.state_api),
      scopeKind: target?.scope_kind || "",
    };
  }

  async function readExperienceGroup(group, routes) {
    if (group === "conversation.presentation") {
      if (!routes.reply) return { available: false, settings: {}, fields: null, token: "" };
      const raw = unwrapEnvelope(await req("GET", routes.reply));
      return {
        available: true,
        settings: raw?.settings || {},
        fields: raw?.fields || null,
        token: typeof raw?.edit_token === "string" ? raw.edit_token : "",
      };
    }
    if (group === "life") {
      if (!routes.config) return { available: false, settings: {}, fields: null, token: "" };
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
      if (!routes.state) return { available: false, settings: {}, fields: null, token: "" };
      const raw = unwrapEnvelope(await req("GET", routes.state));
      return {
        available: Boolean(raw?.settings),
        settings: raw?.settings || {},
        fields: null,
        token: typeof raw?.role_edit_token === "string" ? raw.role_edit_token : "",
      };
    }
    return { available: false, settings: {}, fields: null, token: "" };
  }

  async function readExperienceLiveState() {
    const scopeKey = activeScope();
    const routes = roleRoutesForExperience();
    const groups = ["conversation.presentation", "life", "role.state"];
    const entries = await Promise.all(groups.map(async group => {
      try {
        return [group, await readExperienceGroup(group, routes)];
      } catch {
        return [group, { available: false, settings: {}, fields: null, token: "" }];
      }
    }));
    return { scopeKey, routes, groups: Object.fromEntries(entries) };
  }

  function detectActiveExperiencePreset(liveState) {
    if (!liveState?.groups) {
      return { id: "unknown", label: "体验模式", detail: "点击可实时比对当前参数", observed: 0 };
    }
    const scorePreset = preset => {
      let observed = 0;
      let matched = 0;
      for (const patch of preset.patches) {
        const live = liveState.groups[patch.group];
        if (!live?.available) continue;
        const allowed = live.fields && typeof live.fields === "object"
          ? new Set(Object.keys(live.fields))
          : null;
        for (const [key, expected] of Object.entries(patch.changes)) {
          if (allowed && !allowed.has(key)) continue;
          if (!Object.hasOwn(live.settings || {}, key)) continue;
          observed += 1;
          if (live.settings[key] === expected) matched += 1;
        }
      }
      return { observed, matched };
    };
    const classic = scorePreset(EXPERIENCE_PRESETS[0]);
    const natural = scorePreset(EXPERIENCE_PRESETS[1]);
    const observed = Math.max(classic.observed, natural.observed);
    if (!observed) {
      return { id: "unknown", label: "等待连接角色", detail: "选中私聊窗口后自动检测当前模式", observed: 0 };
    }
    if (natural.matched === natural.observed && natural.matched > classic.matched) {
      return {
        id: "natural_upgraded",
        label: "当前生效：✨ 灵动升级",
        shortLabel: "当前生效",
        detail: "已启用自然活人体验升级套餐",
        observed: natural.observed,
        matchedNatural: natural.matched,
        matchedClassic: classic.matched,
      };
    }
    if (classic.matched === classic.observed && classic.matched > natural.matched) {
      return {
        id: "classic_original",
        label: "当前生效：🌿 经典原味",
        shortLabel: "当前生效",
        detail: "当前沿用经典稳健互动与表达节奏",
        observed: classic.observed,
        matchedNatural: natural.matched,
        matchedClassic: classic.matched,
      };
    }
    return {
      id: "custom",
      label: "当前生效：已自定义混合",
      shortLabel: "自定义混合",
      detail: `与灵动升级一致 ${natural.matched}/${natural.observed} 项，可随时一键对齐任意模式`,
      observed,
      matchedNatural: natural.matched,
      matchedClassic: classic.matched,
    };
  }

  async function refreshLiveStatus({ force = false } = {}) {
    const scopeKey = product()?.scopeKey?.() || "";
    const fresh = cachedLive.status && cachedLive.scopeKey === scopeKey && (Date.now() - cachedLive.updatedAt) < 15000;
    if (!force && fresh) return cachedLive.status;
    if (!force && cachedLive.promise && cachedLive.scopeKey === scopeKey) return cachedLive.promise;
    const pending = readExperienceLiveState().then(snapshot => {
      if (activeScope() !== scopeKey || cachedLive.promise !== pending) return null;
      cachedLive = {scopeKey, status: detectActiveExperiencePreset(snapshot), updatedAt: Date.now(), promise: null};
      notifyListeners();
      return cachedLive.status;
    }, () => {
      if (cachedLive.promise === pending) cachedLive.promise = null;
      return null;
    });
    cachedLive = {scopeKey, status: getCachedStatus(), updatedAt: cachedLive.updatedAt, promise: pending};
    return pending;
  }

  function getCachedStatus() {
    const scopeKey = product()?.scopeKey?.() || "";
    if (cachedLive.scopeKey !== scopeKey) return null;
    return cachedLive.status;
  }

  function computeExperienceDiff(preset, liveState) {
    if (!preset) {
      return { groups: [], totalChanges: 0, includesTrueSleep: false, hints: [], groupStateSkipped: false };
    }
    const resultGroups = [];
    const hints = [];
    let totalChanges = 0;
    let includesTrueSleep = false;
    const stateLive = liveState?.groups?.["role.state"];
    const lifeLive = liveState?.groups?.life;
    const groupStateSkipped = Boolean(
      preset.patches.some(p => p.group === "role.state")
      && (!stateLive?.available || !liveState?.routes?.state)
      && liveState?.routes?.scopeKind === "group",
    );
    if (groupStateSkipped) {
      hints.push("当前处于群聊窗口：「日程与状态融入」属于私聊角色级设置，本次将先同步对话与作息项；切回私聊窗口后可一并同步。");
    }
    for (const patch of preset.patches) {
      const live = liveState?.groups?.[patch.group] || { available: false, settings: {}, fields: null, token: "" };
      const allowed = live.fields && typeof live.fields === "object"
        ? new Set(Object.keys(live.fields))
        : null;
      const rows = [];
      const changes = {};
      const previous = {};
      for (const [key, nextVal] of Object.entries(patch.changes)) {
        if (allowed && !allowed.has(key)) continue;
        if (patch.group === "role.state" && live.available && !Object.hasOwn(live.settings, key)
            && key === "state_projection_style") {
          continue;
        }
        const curVal = Object.hasOwn(live.settings, key) ? live.settings[key] : undefined;
        if (curVal === nextVal) continue;
        changes[key] = nextVal;
        previous[key] = curVal;
        if (key === "rest_sleep_action" && nextVal === "hold_until_wake") includesTrueSleep = true;
        rows.push({
          field: key,
          label: EXPERIENCE_FIELD_LABELS[key] || "体验选项",
          before: formatExperienceValue(key, curVal),
          after: formatExperienceValue(key, nextVal),
        });
      }
      if (rows.length) {
        totalChanges += rows.length;
        resultGroups.push({
          group: patch.group,
          groupLabel: EXPERIENCE_GROUP_LABELS[patch.group] || "配置分组",
          available: live.available && Boolean(live.token),
          token: live.token,
          changes,
          previous,
          rows,
        });
      }
    }
    if (preset.id === "natural_upgraded") {
      if (lifeLive?.available && lifeLive.settings?.enable_rest_reply_simulation === false) {
        hints.push("「私聊休息时段回复判定」当前未开启，「真睡到醒再补看」会在你开启该开关后生效（本预设不会擅自替你打开未启用的作息开关）。");
      }
      if (stateLive?.available && stateLive.settings?.enabled === false) {
        hints.push("角色「后台状态维护」当前未开启，状态体感短语会在启用状态维护后生效。");
      }
    }
    return { groups: resultGroups, totalChanges, includesTrueSleep, hints, groupStateSkipped };
  }

  async function writeExperienceGroup(group, routes, token, changes, opPrefix) {
    if (group === "conversation.presentation") {
      const res = unwrapEnvelope(await req("POST", routes.reply + "/configure", {
        operation_key: opKey(opPrefix),
        edit_token: token,
        changes,
      }));
      return typeof res?.status?.edit_token === "string" ? res.status.edit_token
        : typeof res?.edit_token === "string" ? res.edit_token : "";
    }
    if (group === "life") {
      const res = unwrapEnvelope(await req("POST", routes.config + "/configure", {
        section: "life",
        operation_key: opKey(opPrefix),
        edit_token: token,
        changes,
      }));
      return typeof res?.status?.sections?.life?.edit_token === "string" ? res.status.sections.life.edit_token : "";
    }
    if (group === "role.state") {
      const stateCommandRoute = routes.state.endsWith("/command") ? routes.state : routes.state + "/command";
      const res = unwrapEnvelope(await req("POST", stateCommandRoute, {
        action: "configure_role",
        operation_key: opKey(opPrefix),
        role_edit_token: token,
        changes,
      }));
      return typeof res?.status?.role_edit_token === "string" ? res.status.role_edit_token
        : typeof res?.role_edit_token === "string" ? res.role_edit_token : "";
    }
    return "";
  }

  async function applyExperiencePreset(presetId, { liveState = null } = {}) {
    const preset = EXPERIENCE_PRESETS.find(item => item.id === presetId);
    if (!preset) return { ok: false, message: "未找到对应的体验预设。" };
    const snapshot = liveState || await readExperienceLiveState();
    if (!snapshot.scopeKey || snapshot.scopeKey !== activeScope()) {
      return {ok: false, message: "会话已切换，请在当前会话重新预览。"};
    }
    const diff = computeExperienceDiff(preset, snapshot);
    if (!diff.totalChanges) {
      return { ok: true, appliedCount: 0, message: `当前配置已与「${preset.title}」一致，无需改动。` };
    }
    const undoEntries = [];
    const savedGroups = [];
    let appliedCount = 0;
    for (const item of diff.groups) {
      if (!item.available || !item.token) continue;
      try {
        if (snapshot.scopeKey !== activeScope()) throw new Error("scope_changed");
        let postToken = await writeExperienceGroup(
          item.group, snapshot.routes, item.token, item.changes, `exp-${preset.id}-${item.group}`,
        );
        if (!postToken) {
          const reread = await readExperienceGroup(item.group, snapshot.routes).catch(() => null);
          if (Object.entries(item.changes).every(([key, value]) => reread?.settings?.[key] === value)) {
            postToken = reread?.token || "";
          }
        }
        const prevClean = {};
        for (const [k, v] of Object.entries(item.previous)) {
          if (v !== undefined) prevClean[k] = v;
        }
        if (postToken && Object.keys(prevClean).length) {
          undoEntries.push({
            group: item.group,
            groupLabel: item.groupLabel,
            expectedToken: postToken,
            previous: prevClean,
          });
        }
        savedGroups.push(item.groupLabel);
        appliedCount += item.rows.length;
      } catch (err) {
        if (undoEntries.length) {
          undoByScope.set(snapshot.scopeKey, {presetId: preset.id, presetLabel: preset.title, entries: undoEntries});
          notifyListeners();
        }
        const savedText = savedGroups.length ? `已保存「${savedGroups.join("、")}」；` : "";
        return {
          ok: false,
          appliedCount,
          conflict: true,
          message: `${savedText}保存「${item.groupLabel}」时遇到版本冲突或暂不可写，请刷新后再试。`,
          error: err,
        };
      }
    }
    if (!appliedCount) {
      return {
        ok: false,
        appliedCount: 0,
        message: "当前角色配置令牌尚未就绪，请先绑定私聊窗口或刷新后重试。",
      };
    }
    if (undoEntries.length) {
      undoByScope.set(snapshot.scopeKey, {presetId: preset.id, presetLabel: preset.title, entries: undoEntries});
    }
    if (snapshot.scopeKey === activeScope()) {
      cachedLive.updatedAt = 0;
      void refreshLiveStatus({force: true});
    }
    notifyListeners();
    const unavailable = diff.groups.filter(group => !group.available).map(group => group.groupLabel);
    return {
      ok: true,
      presetId: preset.id,
      appliedCount,
      savedGroups,
      message: unavailable.length
        ? `已保存 ${appliedCount} 项配置。「${unavailable.join("、")}」在当前会话不可写。`
        : `已切换至「${preset.title}」，更新 ${appliedCount} 项配置。`,
    };
  }

  async function undoLastExperiencePreset() {
    const scopeKey = activeScope();
    const snap = undoByScope.get(scopeKey);
    if (!snap?.entries.length) {
      return { ok: false, message: "当前没有可撤销的体验预设切换记录。" };
    }
    const routes = roleRoutesForExperience();
    const restoredGroups = [];
    const skippedGroups = [];
    for (const entry of snap.entries) {
      const live = await readExperienceGroup(entry.group, routes).catch(() => null);
      if (scopeKey !== activeScope() || !live?.available || !live.token) {
        skippedGroups.push(entry.groupLabel);
        continue;
      }
      if (entry.expectedToken && live.token !== entry.expectedToken) {
        skippedGroups.push(`${entry.groupLabel}（期间已被单独修改，已保护跳过）`);
        continue;
      }
      try {
        await writeExperienceGroup(entry.group, routes, live.token, entry.previous, `exp-undo-${entry.group}`);
        restoredGroups.push(entry.groupLabel);
      } catch {
        skippedGroups.push(entry.groupLabel);
      }
    }
    undoByScope.delete(scopeKey);
    cachedLive.updatedAt = 0;
    notifyListeners();
    void refreshLiveStatus({ force: true }).catch(() => null);
    if (restoredGroups.length && !skippedGroups.length) {
      return { ok: true, restoredGroups, skippedGroups, message: `已撤销「${snap.presetLabel}」切换，恢复了「${restoredGroups.join("、")}」。` };
    }
    if (restoredGroups.length) {
      return { ok: true, restoredGroups, skippedGroups, message: `已恢复「${restoredGroups.join("、")}」；未覆盖：${skippedGroups.join("、")}。` };
    }
    return { ok: false, restoredGroups, skippedGroups, message: `未能撤销：${skippedGroups.join("、")}。` };
  }

  function getLastExperienceUndo() {
    return undoByScope.get(activeScope()) || null;
  }

  const ICON_CLOSE = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg>';
  const ICON_CHECK = '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="10" cy="10" r="7.5"/><path d="M6.8 10.2l2.2 2.2 4.4-4.6"/></svg>';
  const ICON_INFO = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="8" cy="8" r="6.2"/><path d="M8 7.3v3.5M8 5.1h.01"/></svg>';
  const ICON_MOON = '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12.9 10.1A5.2 5.2 0 0 1 5.9 3.1a5.4 5.4 0 1 0 7 7Z"/></svg>';

  function statusToneClass(activeId) {
    if (activeId === "natural_upgraded") return " is-upgraded";
    if (activeId === "classic_original") return " is-classic";
    if (activeId === "custom") return " is-custom";
    return "";
  }

  function experienceDiffDialogMarkup(preset, diff) {
    const isFeatured = preset.id === "natural_upgraded";
    const hasChanges = diff.totalChanges > 0;
    const groupsMarkup = diff.groups.length
      ? diff.groups.map(group => `<section class="qs-exp-diff-group">
          <h4>
            <span>${esc(group.groupLabel)}</span>
            <span class="qs-exp-group-tags">
              <span class="qs-exp-group-count">${group.rows.length} 项</span>
              ${group.available ? "" : '<span class="qs-exp-tag-muted">当前只读</span>'}
            </span>
          </h4>
          <ul class="qs-exp-diff-list">${group.rows.map(row => `<li>
            <span class="qs-exp-diff-label">${esc(row.label)}</span>
            <span class="qs-exp-diff-val"><em>${esc(row.before)}</em><span class="qs-exp-diff-arrow" aria-hidden="true">→</span><strong>${esc(row.after)}</strong></span>
          </li>`).join("")}</ul>
        </section>`).join("")
      : `<div class="qs-exp-empty" role="status">
          <span class="qs-exp-empty-icon" aria-hidden="true">${ICON_CHECK}</span>
          <div class="qs-exp-empty-copy">
            <strong>当前各项设置已与「${esc(preset.title)}」完全一致</strong>
            <span>无需重复写入；如需尝试另一套互动节奏，可随时点选另一模式预览对比。</span>
          </div>
        </div>`;
    const metaStrip = hasChanges
      ? `<div class="qs-exp-diff-meta">
          <span>共 <strong>${diff.totalChanges}</strong> 项待更新 · 涉及 <strong>${diff.groups.length}</strong> 个配置分组</span>
          <span>带版本锁安全写入 · 支持随时一键撤销</span>
        </div>`
      : "";
    const sleepNote = diff.includesTrueSleep
      ? `<p class="qs-exp-sleep-note" role="note">${ICON_MOON}<span>提示：开启「真睡到醒再补看」后，她夜里真正入睡时不会 15 分钟强行回复，而是自然醒来后再温柔补看；若希望夜里也尽快回复，可在确认后单独把「睡着后收到消息怎么处理」改回「延后 15 分钟」。</span></p>`
      : "";
    const extraHints = Array.isArray(diff.hints) && diff.hints.length
      ? `<div class="exp-dialog-hints" role="region" aria-label="生效前提提醒">
          <p class="exp-dialog-hints-title">生效前提提醒</p>
          ${diff.hints.map(note => `<p class="exp-dialog-hint" role="note">${ICON_INFO}<span>${esc(note)}</span></p>`).join("")}
        </div>`
      : "";
    const canApply = diff.groups.some(g => g.available);
    const headingText = hasChanges
      ? `切换到「${esc(preset.title)}」`
      : `「${esc(preset.title)}」已生效`;
    const primaryLabel = hasChanges
      ? `确认应用（共 ${diff.totalChanges} 项变更）`
      : "✓ 已是当前配置";
    return `<form class="qs-exp-dialog-form" method="dialog">
      <header class="qs-exp-dialog-head">
        <span class="qs-exp-dialog-mark" aria-hidden="true">${preset.icon}</span>
        <div class="qs-exp-dialog-head-copy">
          <div class="qs-exp-dialog-kicker-row">
            <span class="qs-kicker">体验模式对比确认</span>
            <span class="qs-exp-dialog-badge${isFeatured ? " is-featured" : ""}">${esc(preset.badge)}</span>
          </div>
          <h3 id="qsExpDialogTitle">${headingText}</h3>
        </div>
        <button type="button" class="qs-exp-dialog-close" data-exp-close aria-label="关闭弹窗" title="关闭（Esc）">${ICON_CLOSE}</button>
      </header>
      <div class="qs-exp-dialog-body">
        <p class="qs-exp-dialog-lead">${esc(preset.summary)}</p>
        ${metaStrip}
        ${sleepNote}
        ${groupsMarkup}
        ${extraHints}
        <p class="qs-exp-dialog-status" data-exp-status role="status" hidden></p>
      </div>
      <footer class="qs-exp-dialog-actions">
        <span class="qs-exp-dialog-foot-hint">${hasChanges ? "逐组带版本锁写入，应用后可随时一键撤销" : "无需写入 · 可随时切换对比另一体验模式"}</span>
        <div class="qs-exp-dialog-btns">
          <button type="button" class="button" data-exp-close>${hasChanges ? "取消" : "关闭"}</button>
          <button type="button" class="button primary" data-exp-confirm ${canApply ? "" : "disabled"}>${primaryLabel}</button>
        </div>
      </footer>
    </form>`;
  }

  async function openExperiencePresetDialog(presetId, { onApplied = null } = {}) {
    const preset = EXPERIENCE_PRESETS.find(item => item.id === presetId);
    if (!preset) return { ok: false, message: "未找到对应的体验预设。" };
    const liveState = await readExperienceLiveState();
    if (liveState.scopeKey !== activeScope()) return {ok: false, message: "会话已切换，请重新预览。"};
    const diff = computeExperienceDiff(preset, liveState);
    const probe = document.createElement?.("dialog");
    if (typeof probe?.showModal !== "function" || !document.body) {
      return {ok: false, message: "暂时无法打开确认窗口，请刷新后重试。"};
    }
    return new Promise(resolve => {
      const dialog = probe;
      dialog.className = "qs-exp-dialog";
      dialog.setAttribute("aria-modal", "true");
      dialog.setAttribute("aria-labelledby", "qsExpDialogTitle");
      dialog.innerHTML = experienceDiffDialogMarkup(preset, diff);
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
      dialog.addEventListener("cancel", event => {
        event.preventDefault();
        if (!busyDialog) finish({ ok: false, cancelled: true });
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
        if (event.target.closest?.("[data-exp-close]") && !busyDialog) {
          finish({ ok: false, cancelled: true });
          return;
        }
        const confirmBtn = event.target.closest?.("[data-exp-confirm]");
        if (!confirmBtn || busyDialog) return;
        const closeBtns = dialog.querySelectorAll ? [...dialog.querySelectorAll("[data-exp-close]")] : [];
        busyDialog = true;
        confirmBtn.disabled = true;
        confirmBtn.textContent = "正在保存…";
        for (const btn of closeBtns) btn.disabled = true;
        const statusEl = dialog.querySelector?.("[data-exp-status]");
        if (statusEl) {
          statusEl.hidden = false;
          statusEl.classList?.remove?.("is-error");
          statusEl.textContent = "正在保存各组设置…";
        }
        const res = await applyExperiencePreset(presetId, { liveState });
        busyDialog = false;
        if (res.ok) {
          finish(res);
          if (typeof onApplied === "function") onApplied(res);
        } else {
          for (const btn of closeBtns) btn.disabled = false;
          confirmBtn.textContent = "请重新预览";
          if (statusEl) {
            statusEl.hidden = false;
            statusEl.classList?.add?.("is-error");
            statusEl.textContent = res.message || "保存未完成，请稍后重试。";
          }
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
            <span>刚刚已切换至「<strong>${esc(undoSnap.presetLabel)}</strong>」，如想恢复原样可随时一键撤销。</span>
            <button type="button" class="button small" data-experience-undo ${busy ? "disabled" : ""}>一键撤销还原</button>
          </div>`
        : "";
      return `<section class="exp-hero-panel" id="experiencePresetsHero" data-experience-presets-host="hero" data-exp-surface="${esc(surface)}" aria-label="体验模式一键切换">
        <header class="exp-hero-head">
          <div class="exp-hero-head-copy">
            <span class="exp-hero-kicker">体验模式 · 一键切换</span>
            <h3><span class="exp-nowrap">🌿 经典原味</span> ↔ <span class="exp-nowrap">✨ 灵动升级</span></h3>
            <p>跨群聊防抖、引用、去括号、真睡眠与状态体感的一键体验配方。点选卡片先看纯中文逐项对比，确认后带版本锁安全落盘，随时可一键撤销。</p>
          </div>
          <span class="exp-live-badge${statusClass}" data-exp-live-badge>${esc(activeStatus.label || "点击预览差异")}</span>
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
        ? "一次对比并同步情景防抖、硬节奏防话痨、智能引用、真睡眠与体感短语，确认后安全落盘且支持撤销。"
        : "在熟悉的「经典原味」与「灵动升级（自然活人推荐）」之间一键预览差异并切换，随时可撤销。";
      const badgeHtml = activeId !== "unknown"
        ? `<span class="exp-compact-status${statusClass}" data-exp-live-badge>${esc(activeStatus.label)}</span>`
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
        ? `<span class="exp-compact-status${statusClass}" data-exp-live-badge>${esc(activeStatus.label)}</span>`
        : "";
      return `<div class="text-exp-strip" data-experience-preset-bar data-experience-presets-host="strip" data-exp-surface="${esc(surface)}" role="region" aria-label="体验模式一键切换">
        <div class="text-exp-copy">
          <div class="exp-compact-title-row">
            <strong>体验模式一键切换</strong>
            ${badgeHtml}
          </div>
          <small>点选先看纯中文前后差异再落盘，随时一键撤销。</small>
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
          ${activeId !== "unknown" ? `<span class="exp-compact-status${statusClass}" data-exp-live-badge>${esc(activeStatus.label)}</span>` : ""}
        </div>
        <p>不增加任何复杂总开关：点选后先以纯中文逐项对比前后变化，确认后逐组带版本锁保存，且支持一键撤销。</p>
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
          window.CompanionReplyPage?.state?.instance?.refresh?.();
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
        window.CompanionReplyPage?.state?.instance?.refresh?.();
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
        help: "一键预览纯中文差异并启用自然活人体验升级：情景防抖（裸图等图说）、硬节奏防话痨、自动开启智能距离引用、自动清理动作括号、真睡到醒补看、轻微话题联想、均衡日常与第一人称体感短语，随时一键撤销。",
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
        help: "一键预览纯中文差异并切回熟悉稳健的经典互动节奏与表达方式：标准群聊防抖、温和提示护栏、经典固定引用、保留动作括号、睡眠延后 15 分钟与结构化状态，随时一键撤销。",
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
    EXPERIENCE_GROUP_LABELS,
    EXPERIENCE_FIELD_LABELS,
    EXPERIENCE_VALUE_LABELS,
    EXPERIENCE_FIELD_TIERS,
    resolveExperienceFieldTier,
    registerExperienceFieldTiers,
    formatExperienceValue,
    readExperienceLiveState,
    detectActiveExperiencePreset,
    refreshLiveStatus,
    getCachedStatus,
    computeExperienceDiff,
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
