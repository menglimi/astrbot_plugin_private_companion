"use strict";
/* Laya 决策控制中心：将分散在各功能页的 Laya / JEV 决策开关统一到一屏管理。
 *
 * 三层结构：
 *   1. 全局状态与一键预设（新手零门槛：自动优先 Laya / 轻量 LLM 辅助 / 仅本地 0ms 规则）；
 *   2. 全部模块决策矩阵（4 组 10 项可调开关 + 6 项随 Laya 自动启用的内置门控）；
 *   3. 向后兼容全部已有配置键，按实时接口响应动态探测各模块字段，未合并/不适用的键绝不误写。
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

  const PRESETS = Object.freeze([
    {
      id: "auto_laya",
      label: "全链路自动优先 Laya（推荐）",
      shortLabel: "自动优先 Laya",
      badge: "推荐",
      description: "所有支持模块优先走 Laya / JEV 毫秒判断；未配置或离线时自动静默回退本地规则。",
      targets: Object.freeze({
        private_debounce_semantic_mode: "laya",
        group_wakeup_semantic_review_enabled: true,
        judge_enabled: true,
        passive_cadence_engine: "auto_jev",
        multimodal_gate_engine: "auto_jev",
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
        private_debounce_semantic_mode: "off",
        group_wakeup_semantic_review_enabled: false,
        judge_enabled: true,
        passive_cadence_engine: "llm",
        multimodal_gate_engine: "llm",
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
        private_debounce_semantic_mode: "off",
        group_wakeup_semantic_review_enabled: false,
        judge_enabled: false,
        passive_cadence_engine: "rules_only",
        multimodal_gate_engine: "rules_only",
        "qq_pre_reply_reaction.picker_mode": "static",
        proactive_cadence_engine: "rules_only",
        qzone_gate_engine: "rules_only",
        background_gate_engine: "rules_only",
        "poke.poke_decision_engine": "rules_only",
      }),
    },
  ]);

  const SWITCH_GROUPS = Object.freeze([
    {
      id: "dialogue",
      icon: "messages-square",
      title: "对话与防抖",
      subtitle: "控制私聊连续输入合并、群聊候选复核与防骚扰边界分诊",
      switches: Object.freeze([
        {
          id: "private_debounce_semantic_mode",
          source: "reply",
          field: "private_debounce_semantic_mode",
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
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "语音 / 表情包 / 配图触发门控",
          description: "在合成语音、发表情包或附带配图前快速判断当下语境是否合适。",
          jump: { next: "manage", tab: "expression", subtab: "voice", label: "语音与触发" },
        },
        {
          id: "qq_pre_reply_reaction.picker_mode",
          source: "qq_reaction",
          field: "picker_mode",
          kind: "enum",
          options: PICKER_OPTIONS,
          title: "QQ 消息气泡贴回应（回复前）",
          description: "回复生成前按入站消息语气动态挑选贴表情（严肃语境自动跳过），或始终用固定表情。",
          jump: { next: "manage", tab: "expression", subtab: "platform", label: "平台动作" },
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
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "后台状态与日记预筛",
          description: "过滤寒暄与低价值对话，决定是否值得触发后台状态刷新或日记选材。",
          jump: { next: "life", tab: "state", subtab: "", label: "状态与日程" },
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
          kind: "three_mode",
          options: THREE_MODE_OPTIONS,
          title: "收到戳一戳智能决策",
          description: "判断收到戳一戳时直接回戳、短句回应、即兴回复还是保持安静。",
          jump: { next: "manage", tab: "expression", subtab: "platform", label: "收到戳一戳" },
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

  function resolveSwitchStates(snapshots, draft = {}, context = {}) {
    const scopeKind = context.scopeKind || "";
    const result = {};
    for (const spec of ALL_SWITCHES) {
      let baseSettings = null;
      let sourcePhase = "loading";
      if (spec.source === "reply") {
        const snap = snapshots.reply;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
      } else if (spec.source === "harassment") {
        if (scopeKind && scopeKind !== "private") {
          result[spec.id] = {
            spec,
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
      } else if (spec.source === "qq_reaction") {
        const snap = snapshots.hostOptions;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.qq_pre_reply_reaction || null;
      } else if (spec.source === "poke") {
        const snap = snapshots.hostOptions;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.poke || null;
      } else if (spec.source === "proactive") {
        const snap = snapshots.proactive;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
      } else if (spec.source === "qzone") {
        const snap = snapshots.qzone;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
      } else if (spec.source === "state") {
        const snap = snapshots.state;
        sourcePhase = snap?.phase || "loading";
        baseSettings = snap?.settings || null;
      }

      if (sourcePhase === "loading") {
        result[spec.id] = {
          spec,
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
          status: "scope_private_only",
          reason: "仅私聊窗口生效",
          savedValue: null,
          value: null,
          dirty: false,
        };
        continue;
      }
      if (sourcePhase !== "ready" || !baseSettings || typeof baseSettings !== "object") {
        result[spec.id] = {
          spec,
          status: "unavailable",
          reason: snapshots[spec.source === "qq_reaction" || spec.source === "poke" ? "hostOptions" : spec.source]?.reason || "当前角色未开放此接口",
          savedValue: null,
          value: null,
          dirty: false,
        };
        continue;
      }
      if (!Object.hasOwn(baseSettings, spec.field)) {
        result[spec.id] = {
          spec,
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
      result[spec.id] = {
        spec,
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
        changes.push({ id: spec.id, spec, from: entry.savedValue, to: target });
      }
    }
    return changes;
  }

  function buildAutoGatesState(snapshots) {
    const layaSnap = snapshots.laya;
    const layaLoaded = layaSnap?.phase === "ready" && layaSnap.data && typeof layaSnap.data === "object";
    const layaEnabled = layaLoaded && layaSnap.data.enabled === true;
    const layaMode = layaLoaded ? String(layaSnap.data.mode || "") : "";
    const supportsMultimodal = layaLoaded && (layaMode === "gemini_decision" || layaSnap.data.supports_multimodal === true);

    const replySettings = snapshots.reply?.phase === "ready" ? snapshots.reply.settings : null;
    const groupSettings = snapshots.groupParticipation?.phase === "ready" ? snapshots.groupParticipation.settings : null;
    const imageReviewSettings = snapshots.imageReview?.phase === "ready" ? snapshots.imageReview.settings : null;
    const proactiveSettings = snapshots.proactive?.phase === "ready" ? snapshots.proactive.settings : null;

    return AUTO_PIGGYBACK_GATES.map(gate => {
      if (!layaLoaded) {
        return { ...gate, state: "unknown", pill: layaSnap?.phase === "loading" ? "读取中" : "待连接" };
      }
      if (!layaEnabled) {
        return { ...gate, state: "off", pill: "未启用 Laya" };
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
        if (!imageReviewSettings) {
          return supportsMultimodal
            ? { ...gate, state: "unknown", pill: "随成图审核联动" }
            : { ...gate, state: "parent_off", pill: "需多模态后端" };
        }
        if (imageReviewSettings.enable_group_nsfw_private_fallback !== true) {
          return { ...gate, state: "parent_off", pill: "成图审核未开" };
        }
        return supportsMultimodal
          ? { ...gate, state: "active", pill: "多模态预审生效" }
          : { ...gate, state: "parent_off", pill: "当前后端无图审" };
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

  function layaSummaryMeta(layaSnap) {
    if (!layaSnap || layaSnap.phase === "loading") {
      return { loaded: false, enabled: false, stateLabel: "正在读取连接状态…", modeLabel: "—", modelLabel: "—", tone: "neutral" };
    }
    if (layaSnap.phase !== "ready" || !layaSnap.data) {
      return { loaded: false, enabled: false, stateLabel: "连接配置暂不可读", modeLabel: "—", modelLabel: "—", tone: "warn" };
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
        ? (d.astrbot_provider_id || d.remote_model || "未指定提供商")
        : String(d.remote_model || d.default_model || (
          mode === "gemini_decision" ? "gemini-decision-1"
            : mode === "jev" ? "jev-latest"
              : mode === "workers_ai" ? "@cf/cloudflare/clef" : "multilingual"
        )).trim();
    const enabled = d.enabled === true;
    return {
      loaded: true,
      enabled,
      stateLabel: enabled ? "Laya 已启用" : "Laya 未启用",
      modeLabel,
      modelLabel: modelLabel || "默认模型",
      tone: enabled ? "ok" : "warn",
    };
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

  const routeMissing = error => /未找到该路由|route (?:was )?not found|no matching route/i.test(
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
  let state = createInitialState();

  function createInitialState(options = {}) {
    return {
      scopeKind: typeof options.scopeKind === "string" ? options.scopeKind : "",
      harassmentApi: typeof options.harassmentApi === "string" ? options.harassmentApi : "",
      onSaved: typeof options.onSaved === "function" ? options.onSaved : null,
      loading: false,
      busy: false,
      busyLabel: "",
      notice: "",
      bad: false,
      draft: {},
      snapshots: {
        laya: { phase: "loading", data: null, route: "" },
        reply: { phase: "loading", settings: null, editToken: "", route: "", layer: "role" },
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
    const replyLayer = selection ? (concreteWindowSelected ? "window" : "role") : "role";
    const replyFull = (concreteWindowSelected && target?.scope_kind === "private"
      ? product?.windowRole?.()?.reply_api : null) || role?.reply_api || "";
    const configFull = role?.config_api
      || (replyFull && replyFull.endsWith("/reply") ? replyFull.slice(0, -"/reply".length) + "/config" : "");
    const modelFull = ownerRole?.model_api || role?.model_api || "";
    const stateFull = role?.state_api || ownerRole?.state_api || "";
    const scopeKind = state.scopeKind || target?.scope_kind || roleTarget?.scope_kind || "";
    const harassmentRoute = state.harassmentApi
      || (scopeKind === "private" && replyFull ? relativePath(replyFull) + "/harassment" : "");

    return {
      scopeKind,
      replyLayer,
      modelRoute: relativePath(modelFull),
      replyRoute: relativePath(replyFull),
      configRoute: relativePath(configFull),
      stateRoute: relativePath(stateFull),
      harassmentRoute: relativePath(harassmentRoute),
      hostOptionsRoute: "host-options",
      proactiveConfigRoute: "config",
      selection: selection || {},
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
    const resolved = resolveSwitchStates(state.snapshots, state.draft, { scopeKind: state.scopeKind });
    return ALL_SWITCHES.filter(spec => resolved[spec.id]?.dirty).map(spec => spec.id);
  }

  function isDirty() {
    return Boolean(root) && dirtyIds().length > 0;
  }

  function discardDraft() {
    state.draft = {};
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
    state.loading = true;
    if (!preserveDraft) state.draft = {};
    paint();

    const tasks = {
      laya: endpoints.modelRoute
        ? apiRequest("GET", endpoints.modelRoute + "/laya").then(
            data => ({ phase: "ready", data, route: endpoints.modelRoute }),
            error => ({ phase: "error", data: null, route: endpoints.modelRoute, reason: error.message || "无法读取 Laya 配置" })
          )
        : Promise.resolve({ phase: "unavailable", data: null, route: "", reason: "未绑定模型配置接口" }),

      reply: endpoints.replyRoute
        ? apiRequest("GET", endpoints.replyRoute, undefined, endpoints.replyLayer ? { layer: endpoints.replyLayer } : undefined).then(
            data => ({
              phase: "ready",
              settings: data.settings || {},
              editToken: data.edit_token || "",
              route: endpoints.replyRoute,
              layer: endpoints.replyLayer || "role",
            }),
            error => ({ phase: "error", settings: null, editToken: "", route: endpoints.replyRoute, layer: endpoints.replyLayer, reason: error.message || "回复配置暂不可读" })
          )
        : Promise.resolve({ phase: "unavailable", settings: null, editToken: "", route: "", layer: "role", reason: "请先选择角色会话" }),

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
            error => ({ phase: "error", sections: {}, route: endpoints.configRoute, reason: error.message || "角色扩展配置暂不可读" })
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

    const [laya, reply, harassment, hostOptions, proactive, roleConfigs, stateSnap] = await Promise.all([
      tasks.laya,
      tasks.reply,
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

    state.snapshots = {
      laya,
      reply,
      harassment,
      hostOptions,
      proactive,
      qzone: qzoneSec?.settings
        ? { phase: "ready", settings: qzoneSec.settings, editToken: qzoneSec.edit_token || "", route: roleConfigs.route }
        : { phase: roleConfigs.phase === "ready" ? "unavailable" : roleConfigs.phase, settings: null, editToken: "", route: roleConfigs.route, reason: roleConfigs.reason || "空间配置未就绪" },
      groupParticipation: gpSec?.settings
        ? { phase: "ready", settings: gpSec.settings }
        : { phase: roleConfigs.phase === "ready" ? "unavailable" : roleConfigs.phase, settings: null },
      imageReview: imgReviewSec?.settings
        ? { phase: "ready", settings: imgReviewSec.settings }
        : { phase: roleConfigs.phase === "ready" ? "unavailable" : roleConfigs.phase, settings: null },
      state: stateSnap,
    };
    state.loading = false;
    paint();
  }

  async function saveChangesMap(changeMap, summaryLabel) {
    const entries = Object.entries(changeMap);
    if (!entries.length || state.busy) return true;
    const currentGeneration = mountGeneration;
    state.busy = true;
    state.busyLabel = summaryLabel || "正在同步配置…";
    state.notice = "";
    state.bad = false;
    paint();

    const grouped = new Map();
    for (const [switchId, nextVal] of entries) {
      const spec = SWITCH_BY_ID[switchId];
      if (!spec) continue;
      const bucket = grouped.get(spec.source) || {};
      bucket[spec.field] = nextVal;
      grouped.set(spec.source, bucket);
    }

    const failures = [];
    let updatedCount = 0;

    const runBucket = async (source, fields) => {
      const count = Object.keys(fields).length;
      try {
        if (source === "reply") {
          const snap = state.snapshots.reply;
          if (!snap?.route || !snap.editToken) throw new Error("回复配置令牌未就绪");
          const body = {
            operation_key: createOperationKey("laya-hub-reply"),
            edit_token: snap.editToken,
            changes: fields,
          };
          if (snap.layer) body.layer = snap.layer;
          await apiRequest("POST", snap.route + "/configure", body);
        } else if (source === "harassment") {
          const snap = state.snapshots.harassment;
          if (!snap?.route || !snap.settings) throw new Error("防骚扰配置未就绪");
          await apiRequest("POST", snap.route + "/settings", {
            changes: { ...snap.settings, ...fields },
          });
        } else if (source === "qq_reaction") {
          const snap = state.snapshots.hostOptions;
          const token = snap?.editTokens?.qq_pre_reply_reaction;
          if (!token) throw new Error("QQ 预回应表情令牌未就绪");
          await apiRequest("POST", "host-options/qq_pre_reply_reaction", {
            edit_token: token,
            changes: fields,
          });
        } else if (source === "poke") {
          const snap = state.snapshots.hostOptions;
          const token = snap?.editTokens?.poke;
          if (!token) throw new Error("戳一戳配置令牌未就绪");
          await apiRequest("POST", "host-options/poke", {
            edit_token: token,
            changes: fields,
          });
        } else if (source === "proactive") {
          const snap = state.snapshots.proactive;
          if (!snap?.route || !snap.editToken) throw new Error("主动联系令牌未就绪");
          await apiRequest("POST", snap.route + "/configure", {
            section: "proactive.contact",
            operation_key: createOperationKey("laya-hub-proactive"),
            edit_token: snap.editToken,
            changes: fields,
          });
        } else if (source === "qzone") {
          const snap = state.snapshots.qzone;
          if (!snap?.route || !snap.editToken) throw new Error("QQ 空间令牌未就绪");
          await apiRequest("POST", snap.route + "/configure", {
            section: "qzone",
            operation_key: createOperationKey("laya-hub-qzone"),
            edit_token: snap.editToken,
            changes: fields,
          });
        } else if (source === "state") {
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
      } catch (error) {
        failures.push({ source, message: error?.message || "保存失败" });
      }
    };

    // Host-options edits share a single plugin config file & save_plugin_config lock,
    // so run qq_reaction and poke sequentially if both are dirty; run all other domains in parallel.
    const hostKeys = ["qq_reaction", "poke"].filter(key => grouped.has(key));
    const parallelKeys = [...grouped.keys()].filter(key => !hostKeys.includes(key));

    await Promise.all([
      ...parallelKeys.map(source => runBucket(source, grouped.get(source))),
      (async () => {
        for (const source of hostKeys) {
          await runBucket(source, grouped.get(source));
          if (hostKeys.length > 1 && source === hostKeys[0]) {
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
      ? `已同步 ${updatedCount} 项，但部分模块保存失败：${failures.map(item => item.message).join("；")}`
      : `保存失败：${failures.map(item => item.message).join("；")}`;
    notifyToast(state.notice);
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

  async function applyPreset(presetId, triggerElement = null) {
    if (state.busy || state.loading) return;
    const preset = PRESETS.find(item => item.id === presetId);
    if (!preset) return;
    const resolved = resolveSwitchStates(state.snapshots, {}, { scopeKind: state.scopeKind });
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
      state.bad = false;
      state.notice = `全部可用模块已处于「${preset.label}」状态。`;
      notifyToast(state.notice);
      paint();
      return;
    }
    const changeMap = Object.fromEntries(diff.map(item => [item.id, item.to]));
    const presetApi = window.CompanionPresetDiffUndo;
    if (presetApi?.isInteractive?.()) {
      const currentValues = Object.fromEntries(diff.map(item => [item.id, item.from]));
      await presetApi.applyPresetWithDiff({
        scope: "laya",
        presetId: preset.id,
        presetLabel: preset.label,
        presetDesc: preset.description,
        currentValues,
        targetValues: changeMap,
        fieldSpecs: layaFieldSpecs(),
        triggerElement,
        notify: msg => {
          state.notice = msg;
          notifyToast(msg);
          paint();
        },
        onApply: async patch => saveChangesMap(patch, `已应用「${preset.label}」`),
        onRestore: async restorePatch => saveChangesMap(restorePatch, `已撤销「${preset.label}」预设`),
      });
      return;
    }
    await saveChangesMap(changeMap, `已应用「${preset.label}」`);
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
    const resolved = resolveSwitchStates(state.snapshots, state.draft, { scopeKind: state.scopeKind });
    const changeMap = {};
    for (const spec of ALL_SWITCHES) {
      const entry = resolved[spec.id];
      if (entry && entry.status === "available" && entry.dirty) {
        changeMap[spec.id] = entry.value;
      }
    }
    return saveChangesMap(changeMap, "已保存自定义决策组合");
  }

  function renderSwitchControl(entry) {
    const { spec, status, value, reason } = entry;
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
      return `<button type="button" role="radio" class="laya-hub-seg-btn${active ? " is-active" : ""}"
        aria-checked="${active}" data-laya-hub-switch="${esc(spec.id)}" data-laya-hub-value="${esc(serialized)}"
        title="${esc(opt.title)}" ${disabled}>${esc(opt.label)}</button>`;
    }).join("")}</div>`;
  }

  function renderJumpButton(jump) {
    if (!jump) return "";
    const attrs = [
      `data-go="${esc(jump.next)}"`,
      jump.next === "life" ? `data-life-target="${esc(jump.tab)}"` : `data-manage="${esc(jump.tab)}"`,
      jump.subtab ? `data-manage-subtab="${esc(jump.subtab)}"` : "",
      jump.contactView ? `data-contact-view="${esc(jump.contactView)}"` : "",
    ].filter(Boolean).join(" ");
    return `<button type="button" class="laya-hub-origin-link" ${attrs} title="打开「${esc(jump.label)}」细调参数">${esc(jump.label)} ${icon("arrow-up-right")}</button>`;
  }

  function paint() {
    if (!root) return;
    const resolved = resolveSwitchStates(state.snapshots, state.draft, { scopeKind: state.scopeKind });
    const activePreset = detectActivePreset(resolved);
    const meta = layaSummaryMeta(state.snapshots.laya);
    const autoGates = buildAutoGatesState(state.snapshots);
    const availableEntries = ALL_SWITCHES.map(spec => resolved[spec.id]).filter(item => item?.status === "available");
    const dirtyCount = availableEntries.filter(item => item.dirty).length;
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
        return `<article class="laya-hub-row${entry.dirty ? " is-dirty" : ""}${entry.status !== "available" ? " is-passive" : ""}" data-laya-hub-row="${esc(spec.id)}">
          <div class="laya-hub-row-copy">
            <div class="laya-hub-row-title">
              <strong>${esc(spec.title)}</strong>
              ${entry.dirty ? '<span class="laya-hub-dirty-dot">待保存</span>' : ""}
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

    root.innerHTML = `<div class="laya-hub" data-laya-preset="${esc(activePreset)}">
      <section class="laya-hub-hero" aria-label="Laya 全局状态与一键预设">
        <div class="laya-hub-hero-head">
          <div class="laya-hub-hero-copy">
            <span class="laya-hub-eyebrow">统一语义决策调度</span>
            <h2>Laya 决策控制中心</h2>
            <p>集中管理全站 10 项模块决策引擎与 6 项内置联动门控；不改动原有配置键，新手可一键托管，老手可按模块微调。</p>
          </div>
          <div class="laya-hub-hero-actions">
            ${meta.loaded ? `<label class="laya-hub-master" title="切换全局 Laya 决策总开关">
              <span><strong>全局 Laya</strong><small>${meta.enabled ? "已开启" : "已关闭"}</small></span>
              <input type="checkbox" role="switch" data-laya-hub-master ${meta.enabled ? "checked" : ""} ${state.busy ? "disabled" : ""}>
            </label>` : ""}
            <button type="button" class="button small" data-go="manage" data-manage="models" data-manage-subtab="laya" data-laya-hub-open-conn>
              前往连接与测试 ›
            </button>
            <button type="button" class="button small" data-laya-hub-refresh ${disabled ? "disabled" : ""}>刷新</button>
          </div>
        </div>
        <div class="laya-hub-status-strip">
          <span class="laya-hub-status-chip is-${esc(meta.tone)}">${icon("activity")}<b>${esc(meta.stateLabel)}</b></span>
          <span class="laya-hub-status-chip">接入方式：<b>${esc(meta.modeLabel)}</b></span>
          <span class="laya-hub-status-chip">当前模型：<b>${esc(meta.modelLabel)}</b></span>
          <span class="laya-hub-status-chip">本页可控：<b>${availableEntries.length} / ${ALL_SWITCHES.length} 项</b></span>
          <span class="laya-hub-status-chip ${presetBadgeTone}" data-laya-hub-preset-badge>${esc(presetBadgeText)}</span>
        </div>
        ${meta.loaded && !meta.enabled ? `<div class="laya-hub-banner-warn" role="note">
          <span>全局 Laya 尚未开启：此时所有设为「优先 Laya」的模块都会自动静默回退到本地 0ms 规则，不会影响正常对话。</span>
          <button type="button" class="button small" data-go="manage" data-manage="models" data-manage-subtab="laya">配置并测试连接 ›</button>
        </div>` : ""}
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
        ${!state.busy && state.notice ? `<p class="laya-hub-notice${state.bad ? " is-error" : ""}" role="status">${esc(state.notice)}</p>` : ""}
        ${!state.busy ? (window.CompanionPresetDiffUndo?.renderUndoBanner?.("laya") || "") : ""}
      </section>

      <div class="laya-hub-matrix" aria-label="全部模块决策矩阵">${groupsHtml}</div>

      <footer class="laya-hub-dirty-bar" data-laya-hub-dirty-bar ${dirtyCount ? "" : "hidden"}>
        <span>已调整 <strong>${dirtyCount}</strong> 项模块策略，保存后同步写回对应模块配置。</span>
        <div class="laya-hub-dirty-actions">
          <button type="button" class="button small" data-laya-hub-discard ${state.busy ? "disabled" : ""}>撤销更改</button>
          <button type="button" class="button small primary" data-laya-hub-save ${state.busy ? "disabled" : ""}>${state.busy ? "正在保存…" : "保存全部改动"}</button>
        </div>
      </footer>
    </div>`;

    window.lucide?.createIcons?.({ nodes: root.querySelectorAll?.("[data-lucide]") });
  }

  function onClick(event) {
    if (event.target?.closest?.('[data-preset-undo="laya"]')) {
      void window.CompanionPresetDiffUndo?.undoLast?.("laya");
      return;
    }
    const presetBtn = event.target?.closest?.("[data-laya-hub-preset]");
    if (presetBtn) {
      void applyPreset(presetBtn.dataset.layaHubPreset, presetBtn);
      return;
    }
    const switchBtn = event.target?.closest?.("[data-laya-hub-switch]");
    if (switchBtn && !state.busy) {
      const id = switchBtn.dataset.layaHubSwitch;
      const spec = SWITCH_BY_ID[id];
      if (!spec) return;
      const raw = switchBtn.dataset.layaHubValue;
      const parsed = spec.kind === "bool" ? raw === "true" : raw;
      const resolved = resolveSwitchStates(state.snapshots, {}, { scopeKind: state.scopeKind });
      const savedValue = resolved[id]?.savedValue;
      if (parsed === savedValue) {
        delete state.draft[id];
      } else {
        state.draft[id] = parsed;
      }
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
      void loadAll({ preserveDraft: false });
    }
  }

  function onChange(event) {
    const master = event.target?.closest?.("[data-laya-hub-master]");
    if (master) {
      void toggleMasterLaya(Boolean(master.checked));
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
      root.addEventListener?.("change", onChange);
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
    if (scopeChanged) {
      void loadAll();
    } else {
      paint();
    }
  }

  function unmount() {
    mountGeneration += 1;
    loadTicket += 1;
    if (guardUnregister) {
      try { guardUnregister(); } catch {}
      guardUnregister = null;
    }
    if (root) {
      root.removeEventListener?.("click", onClick);
      root.removeEventListener?.("change", onChange);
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
        label: "Laya 决策控制中心（统一管理全部 Laya / JEV 开关与一键预设）",
        help: "在一屏内切换全链路自动优先 Laya / 轻量 LLM / 仅本地规则预设，并精细控制 10 项模块决策引擎与 6 项自动联动门控。",
        aliases: [
          "Laya 控制中心", "Laya 决策控制中心", "控制中心", "决策中心", "统一配置",
          "Laya 统一配置", "JEV 控制中心", "Laya 一键预设", "laya", "jev",
        ],
      },
    ];
  }

  return {
    mount,
    unmount,
    refresh: () => loadAll({ preserveDraft: false }),
    isDirty,
    jumpBannerMarkup,
    searchEntries,
    _helpers: {
      PRESETS,
      SWITCH_GROUPS,
      ALL_SWITCHES,
      AUTO_PIGGYBACK_GATES,
      normalizeSwitchValue,
      resolveSwitchStates,
      detectActivePreset,
      computePresetDiff,
      buildAutoGatesState,
      layaSummaryMeta,
    },
  };
})();
