/* 极速开箱向导（4 步：主/备用模型 → 角色与称呼 → 实时配置比对与 4 张相处预设卡 → 真实生态搭档自检）。
 * 严格遵循 v7.4.0 setup/config 契约与用户红线：绝不自动替换或降级用户已选模型。 */
"use strict";
window.CompanionQuickstartWizard = (() => {
  const esc = v => String(v ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  const safeDataUrl = v => {
    const raw = String(v || "").trim();
    return /^data:image\/(?:png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+$/i.test(raw) ? raw : "";
  };

  const PRESETS = Object.freeze([
    {
      id: "gentle_daily",
      badge: "推荐",
      icon: "🌿",
      title: "温柔日常",
      tagline: "像住在一起的老朋友，节奏舒缓自然",
      summary: "适度主动问候（每日最多 4 次）、开启夜间免打扰（23:00–08:00）、温和自然分段，不刷屏。",
      highlights: ["每日主动上限 4 次", "23:00–08:00 夜间免打扰", "自然对话分段"],
      patches: [
        {
          section: "proactive.contact",
          changes: {
            enabled: true,
            automatic_enabled: true,
            proactive_intensity_preset: "balanced",
            max_contacts_24h: 4,
            quiet_enabled: true,
            quiet_start: "23:00",
            quiet_end: "08:00",
          },
        },
      ],
    },
    {
      id: "clingy_companion",
      badge: "高互动",
      icon: "💛",
      title: "粘人陪伴",
      tagline: "经常主动惦记你，早晚问候与情绪接住",
      summary: "提高主动联系频率（每日最多 8 次）、缩短安静等待门槛、开启早午晚问候与连发表达。",
      highlights: ["每日主动上限 8 次", "开启早午晚日常问候", "允许自然连发消息"],
      patches: [
        {
          section: "proactive.contact",
          changes: {
            enabled: true,
            automatic_enabled: true,
            proactive_intensity_preset: "high_private",
            max_contacts_24h: 8,
            enable_daily_greetings: true,
            enable_proactive_burst: true,
            quiet_enabled: true,
            quiet_start: "00:00",
            quiet_end: "07:30",
          },
        },
      ],
    },
    {
      id: "quiet_saver",
      badge: "极省 Token",
      icon: "🌙",
      title: "安静省流",
      tagline: "只在你找她时温暖回应，平时静静陪伴",
      summary: "关闭自动主动联系，保留你发消息时的完整回复体验，把后台消耗降到最低。",
      highlights: ["关闭自动主动开口", "仅在你主动对话时回应", "后台 Token 消耗极低"],
      patches: [
        {
          section: "proactive.contact",
          changes: {
            enabled: false,
            automatic_enabled: false,
          },
        },
      ],
    },
    {
      id: "group_spark",
      badge: "群聊向",
      icon: "🎉",
      title: "群聊活宝",
      tagline: "在群里也能看懂气氛、适度接话不冷场",
      summary: "保留私聊温柔陪伴，同时开启群聊氛围观察与适度主动插话，配合降噪防刷屏。",
      highlights: ["开启群聊氛围观察", "适度参与热闹话题", "自带频控与降噪防刷屏"],
      patches: [
        {
          section: "proactive.contact",
          changes: {
            enabled: true,
            automatic_enabled: true,
            proactive_intensity_preset: "balanced",
            max_contacts_24h: 4,
            quiet_enabled: true,
          },
        },
        {
          section: "group_participation",
          changes: {
            enable_group_social_context: true,
            enable_group_interjection: true,
          },
        },
      ],
    },
  ]);

  const KEEP_CURRENT_ID = "keep_current";

  /* 顶层声明式「经典原味 ↔ 灵动升级」一键体验预设：
     纯声明式配方，不引入全局开关；确认前逐组拉取实时配置计算纯中文差异，
     逐组携带 edit_token / role_edit_token 乐观锁安全落盘，并支持一键撤销。 */
  const EXPERIENCE_PRESETS = Object.freeze([
    Object.freeze({
      id: "classic_original",
      icon: "🌿",
      title: "经典原味",
      badge: "熟悉稳健",
      tagline: "完全沿用经典互动节奏与表达风格，随时可无缝切换",
      summary: "采用标准群聊防抖、温和提示空气护栏、经典消息引用、保留动作括号、睡眠延后 15 分钟、自然适中篇幅、关闭话题漂移与结构化状态。",
      highlights: ["标准防抖 + 温和提示护栏", "经典引用 + 保留动作括号", "睡眠延后 15 分钟 · 结构化状态"],
      patches: Object.freeze([
        Object.freeze({
          group: "conversation.presentation",
          changes: Object.freeze({
            group_debounce_preset: "standard",
            group_air_guard_mode: "prompt_hint",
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
      badge: "推荐体验",
      tagline: "更懂读空气、更自然接话、更像住在身边的真实伙伴",
      summary: "一键开启智能情景防抖（裸图等图说）、硬节奏防话痨、智能距离引用、自动清理动作戏括号、真睡到醒再补看、轻微话题联想、均衡充实日常与自然体感短语。",
      highlights: ["情景防抖 + 硬节奏防话痨", "智能距离引用 + 清理动作括号", "真睡到醒补看 + 均衡日常 + 体感短语"],
      patches: Object.freeze([
        Object.freeze({
          group: "conversation.presentation",
          changes: Object.freeze({
            group_debounce_preset: "smart_natural",
            group_air_guard_mode: "hard_debt",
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

  /* 三层渐进式视图字段归属声明（与 #1160 CompanionConfigTiers 对齐）。 */
  const EXPERIENCE_FIELD_TIERS = Object.freeze({
    "conversation.presentation": Object.freeze({
      reply_length_preference: "core",
      max_segments: "core",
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

  let lastExperienceUndo = null;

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
    const rel = path => {
      if (typeof path !== "string" || !path) return "";
      if (typeof p?.relative === "function") return p.relative(path);
      return path.replace(/^\/astrbot_plugin_private_companion\//, "").replace(/^\/+/, "");
    };
    return {
      reply: rel(role.reply_api),
      config: rel(role.config_api) || "setup/config",
      state: rel(role.state_api),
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
    const routes = roleRoutesForExperience();
    const groups = ["conversation.presentation", "life", "role.state"];
    const entries = await Promise.all(groups.map(async group => {
      try {
        return [group, await readExperienceGroup(group, routes)];
      } catch {
        return [group, { available: false, settings: {}, fields: null, token: "" }];
      }
    }));
    return { routes, groups: Object.fromEntries(entries) };
  }

  function computeExperienceDiff(preset, liveState) {
    if (!preset) return { groups: [], totalChanges: 0, includesTrueSleep: false };
    const resultGroups = [];
    let totalChanges = 0;
    let includesTrueSleep = false;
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
    return { groups: resultGroups, totalChanges, includesTrueSleep };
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
      const res = unwrapEnvelope(await req("POST", routes.state, {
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
        let postToken = await writeExperienceGroup(
          item.group, snapshot.routes, item.token, item.changes, `exp-${preset.id}-${item.group}`,
        );
        if (!postToken) {
          const reread = await readExperienceGroup(item.group, snapshot.routes).catch(() => null);
          postToken = reread?.token || "";
        }
        const prevClean = {};
        for (const [k, v] of Object.entries(item.previous)) {
          if (v !== undefined) prevClean[k] = v;
        }
        if (Object.keys(prevClean).length) {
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
          lastExperienceUndo = { presetId: preset.id, presetLabel: preset.title, entries: undoEntries, appliedAt: Date.now() };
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
      lastExperienceUndo = { presetId: preset.id, presetLabel: preset.title, entries: undoEntries, appliedAt: Date.now() };
    }
    return {
      ok: true,
      appliedCount,
      savedGroups,
      message: `已切换至「${preset.title}」（更新 ${appliedCount} 项配置），随时可一键撤销或单独微调。`,
    };
  }

  async function undoLastExperiencePreset() {
    if (!lastExperienceUndo || !lastExperienceUndo.entries?.length) {
      return { ok: false, message: "当前没有可撤销的体验预设切换记录。" };
    }
    const snap = lastExperienceUndo;
    const routes = roleRoutesForExperience();
    const restoredGroups = [];
    const skippedGroups = [];
    for (const entry of snap.entries) {
      const live = await readExperienceGroup(entry.group, routes).catch(() => null);
      if (!live?.available || !live.token) {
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
    lastExperienceUndo = null;
    if (restoredGroups.length && !skippedGroups.length) {
      return { ok: true, restoredGroups, skippedGroups, message: `已撤销「${snap.presetLabel}」切换，恢复了「${restoredGroups.join("、")}」。` };
    }
    if (restoredGroups.length) {
      return { ok: true, restoredGroups, skippedGroups, message: `已恢复「${restoredGroups.join("、")}」；未覆盖：${skippedGroups.join("、")}。` };
    }
    return { ok: false, restoredGroups, skippedGroups, message: `未能撤销：${skippedGroups.join("、")}。` };
  }

  function getLastExperienceUndo() {
    return lastExperienceUndo ? { ...lastExperienceUndo } : null;
  }

  function experienceDiffDialogMarkup(preset, diff) {
    const groupsMarkup = diff.groups.length
      ? diff.groups.map(group => `<section class="qs-exp-diff-group">
          <h4>${esc(group.groupLabel)}${group.available ? "" : '<span class="qs-exp-tag-muted">当前只读</span>'}</h4>
          <ul class="qs-exp-diff-list">${group.rows.map(row => `<li>
            <span class="qs-exp-diff-label">${esc(row.label)}</span>
            <span class="qs-exp-diff-val"><em>${esc(row.before)}</em><span aria-hidden="true">→</span><strong>${esc(row.after)}</strong></span>
          </li>`).join("")}</ul>
        </section>`).join("")
      : `<p class="qs-exp-empty">当前各项设置已与「${esc(preset.title)}」完全一致，无需重复写入。</p>`;
    const sleepNote = diff.includesTrueSleep
      ? `<p class="qs-exp-sleep-note" role="note">提示：开启「真睡到醒再补看」后，她夜里真正入睡时不会 15 分钟强行回复，而是自然醒来后再温柔补看；若希望夜里也尽快回复，可在确认后单独把「睡着后收到消息怎么处理」改回「延后 15 分钟」。</p>`
      : "";
    const canApply = diff.groups.some(g => g.available);
    return `<form class="qs-exp-dialog-form" method="dialog">
      <header class="qs-exp-dialog-head">
        <div>
          <span class="qs-kicker">${preset.icon} 体验预设确认</span>
          <h3 id="qsExpDialogTitle">切换到「${esc(preset.title)}」</h3>
        </div>
        <button type="button" class="button small" data-exp-close aria-label="关闭弹窗">关闭</button>
      </header>
      <div class="qs-exp-dialog-body">
        <p class="qs-exp-dialog-lead">${esc(preset.summary)}</p>
        ${sleepNote}
        ${groupsMarkup}
        <p class="qs-exp-dialog-status" data-exp-status role="status" hidden></p>
      </div>
      <footer class="qs-exp-dialog-actions">
        <button type="button" class="button" data-exp-close>取消</button>
        <button type="button" class="button primary" data-exp-confirm ${canApply ? "" : "disabled"}>${diff.totalChanges ? `确认应用（共 ${diff.totalChanges} 项变更）` : "已是当前配置"}</button>
      </footer>
    </form>`;
  }

  async function openExperiencePresetDialog(presetId, { onApplied = null } = {}) {
    const preset = EXPERIENCE_PRESETS.find(item => item.id === presetId);
    if (!preset) return { ok: false, message: "未找到对应的体验预设。" };
    const liveState = await readExperienceLiveState();
    const diff = computeExperienceDiff(preset, liveState);
    if (typeof document?.createElement !== "function" || !document.body) {
      const res = await applyExperiencePreset(presetId, { liveState });
      if (res.ok && typeof onApplied === "function") onApplied(res);
      return res;
    }
    const probe = document.createElement("dialog");
    if (typeof probe.showModal !== "function") {
      const res = await applyExperiencePreset(presetId, { liveState });
      if (res.ok && typeof onApplied === "function") onApplied(res);
      return res;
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
        busyDialog = true;
        confirmBtn.disabled = true;
        confirmBtn.textContent = "正在安全落盘…";
        const statusEl = dialog.querySelector?.("[data-exp-status]");
        if (statusEl) {
          statusEl.hidden = false;
          statusEl.textContent = "正在逐组校验版本锁并保存…";
        }
        const res = await applyExperiencePreset(presetId, { liveState });
        busyDialog = false;
        if (res.ok) {
          if (typeof onApplied === "function") onApplied(res);
          finish(res);
        } else {
          confirmBtn.disabled = false;
          confirmBtn.textContent = "重试应用";
          if (statusEl) {
            statusEl.hidden = false;
            statusEl.classList?.add?.("is-error");
            statusEl.textContent = res.message || "保存未完成，请稍后重试。";
          }
        }
      });
      dialog.showModal();
    });
  }

  const STEPS = [
    { id: 1, key: "model", label: "主模型", title: "第 1 步 · 确认陪伴主模型" },
    { id: 2, key: "persona", label: "角色与称呼", title: "第 2 步 · 角色名与对你的称呼" },
    { id: 3, key: "preset", label: "相处预设", title: "第 3 步 · 选一套喜欢的相处节奏" },
    { id: 4, key: "ecosystem", label: "生态搭档", title: "第 4 步 · 可选能力自检（随时可跳过）" },
  ];

  const INTENSITY_LABELS = {
    balanced: "均衡日常",
    high_private: "私聊高频",
    high_group: "群聊活跃",
    live: "高频直播",
    low: "克制低频",
    custom: "自定义",
  };

  const PRESET_FIELD_LABELS = {
    enabled: "主动联系",
    automatic_enabled: "自动主动联系",
    proactive_intensity_preset: "联系节奏",
    max_contacts_24h: "每日联系上限",
    quiet_enabled: "夜间免打扰",
    quiet_start: "免打扰开始",
    quiet_end: "免打扰结束",
    enable_daily_greetings: "日常问候",
    enable_proactive_burst: "自然连发",
    enable_group_social_context: "群聊氛围观察",
    enable_group_interjection: "群聊主动插话",
  };

  const product = () => window.CompanionProduct;
  const req = (method, route, body) => {
    const p = product();
    if (typeof p?.request === "function") return p.request(method, route, body);
    const bridge = p?.bridgeNow?.() || window.AstrBotPluginPage;
    if (!bridge) return Promise.reject(new Error("bridge_unavailable"));
    return method === "GET" ? bridge.apiGet(route, body) : bridge.apiPost(route, body);
  };
  const opKey = prefix => (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? `${prefix}-${crypto.randomUUID()}`
    : `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`);

  let root = null;
  let onDone = null;
  let onSwitchFull = null;

  function initialState() {
    return {
      step: 1,
      loading: false,
      busy: false,
      notice: "",
      bad: false,
      warn: false,
      setupStatus: null,
      selectedProvider: "",
      selectedFallback: "",
      fallbackChain: [],
      fallbackTouched: false,
      roleName: "",
      initialRoleName: "",
      userNickname: "",
      initialNickname: "",
      roleAvatarUrl: "",
      roleNameLimit: 80,
      nicknameLimit: 100,
      profileLoaded: false,
      presetLoaded: false,
      liveProactive: null,
      liveGroup: null,
      matchedPreset: "",
      selectedPreset: "gentle_daily",
      appliedPreset: "",
      ecosystem: {
        memory: { state: "unknown", label: "检测中", detail: "" },
        image: { state: "unknown", label: "检测中", detail: "" },
        voice: { state: "unknown", label: "检测中", detail: "" },
        laya: { state: "unknown", label: "检测中", detail: "" },
      },
    };
  }

  let state = initialState();

  function providerList() {
    const providers = state.setupStatus?.model?.providers || state.setupStatus?.providers || [];
    return Array.isArray(providers) ? providers : [];
  }

  function providerDisplay(id) {
    const found = providerList().find(item => item.id === id);
    if (!found) return id;
    return found.model ? `${found.id} · ${found.model}` : (found.name || found.id);
  }

  function detectMatchedPreset(proactive, group) {
    if (!proactive || typeof proactive !== "object" || !Object.keys(proactive).length) return "";
    if (proactive.enabled === false && proactive.automatic_enabled === false) {
      return "quiet_saver";
    }
    const gSocial = Boolean(group?.enable_group_social_context);
    const gInterject = Boolean(group?.enable_group_interjection);
    if (
      proactive.enabled === true
      && proactive.automatic_enabled === true
      && proactive.proactive_intensity_preset === "high_private"
      && Number(proactive.max_contacts_24h) === 8
      && proactive.enable_daily_greetings === true
      && proactive.enable_proactive_burst === true
      && proactive.quiet_enabled === true
      && proactive.quiet_start === "00:00"
      && proactive.quiet_end === "07:30"
    ) {
      return "clingy_companion";
    }
    if (
      proactive.enabled === true
      && proactive.automatic_enabled === true
      && proactive.proactive_intensity_preset === "balanced"
      && Number(proactive.max_contacts_24h) === 4
      && proactive.quiet_enabled === true
      && gSocial && gInterject
    ) {
      return "group_spark";
    }
    if (
      proactive.enabled === true
      && proactive.automatic_enabled === true
      && proactive.proactive_intensity_preset === "balanced"
      && Number(proactive.max_contacts_24h) === 4
      && proactive.quiet_enabled === true
      && proactive.quiet_start === "23:00"
      && proactive.quiet_end === "08:00"
      && !gInterject
    ) {
      return "gentle_daily";
    }
    return "";
  }

  function normalizeCapability(caps, key, legacyFlag, fallbackOffLabel) {
    const entry = caps?.[key];
    if (entry && typeof entry === "object") {
      const capState = entry.state || (entry.ready ? "ok" : "off");
      return {
        state: capState,
        label: entry.label || (entry.ready ? "已就绪" : fallbackOffLabel),
        detail: entry.detail || "",
      };
    }
    return legacyFlag
      ? { state: "ok", label: "已就绪", detail: "" }
      : { state: "off", label: fallbackOffLabel, detail: "" };
  }

  function hydrateStatus(status) {
    state.setupStatus = status || {};
    const model = status?.model || {};
    const currentProvider = model.provider_id || "";
    if (!state.selectedProvider && currentProvider) state.selectedProvider = currentProvider;

    const rawChain = Array.isArray(model.fallback_provider_ids)
      ? model.fallback_provider_ids.filter(item => typeof item === "string" && item.trim() && item !== state.selectedProvider)
      : [];
    const currentFallback = (model.fallback_provider_id || rawChain[0] || "").trim();
    if (!state.fallbackTouched) {
      state.selectedFallback = currentFallback && currentFallback !== state.selectedProvider ? currentFallback : "";
      state.fallbackChain = rawChain.length ? rawChain : (state.selectedFallback ? [state.selectedFallback] : []);
    }

    const role = product()?.role?.();
    const profileSummary = status?.profile_summary;
    if (profileSummary && typeof profileSummary === "object" && profileSummary.loaded) {
      state.profileLoaded = true;
      state.roleNameLimit = Number(profileSummary.role_name_limit) || 80;
      state.nicknameLimit = Number(profileSummary.nickname_limit) || 100;
      state.roleAvatarUrl = safeDataUrl(profileSummary.avatar_data_url);
      const canonicalRole = typeof profileSummary.role_name === "string" ? profileSummary.role_name : "";
      const canonicalNick = typeof profileSummary.default_nickname === "string" ? profileSummary.default_nickname : "";
      if (!state.roleName && canonicalRole) {
        state.roleName = canonicalRole;
        state.initialRoleName = canonicalRole;
      }
      if (!state.userNickname && canonicalNick) {
        state.userNickname = canonicalNick;
        state.initialNickname = canonicalNick;
      }
    }
    if (!state.roleName) {
      const fallbackRole = status?.role?.name || role?.role_name || status?.binding?.role_name || "";
      state.roleName = fallbackRole;
      if (!state.initialRoleName) state.initialRoleName = fallbackRole;
    }
    if (!state.userNickname) {
      const fallbackNick = status?.relationship?.default_nickname || "";
      state.userNickname = fallbackNick;
      if (!state.initialNickname) state.initialNickname = fallbackNick;
    }

    const presetSummary = status?.preset_summary;
    if (presetSummary && typeof presetSummary === "object" && presetSummary.loaded) {
      state.presetLoaded = true;
      state.liveProactive = presetSummary.proactive || {};
      state.liveGroup = presetSummary.group_participation || {};
      state.matchedPreset = detectMatchedPreset(state.liveProactive, state.liveGroup);
      state.selectedPreset = state.matchedPreset || KEEP_CURRENT_ID;
    }

    const mc = status?.memory_companion;
    if (mc?.state === "connected" || mc?.state === "ready") {
      state.ecosystem.memory = { state: "ok", label: "已连接就绪 · 我会牢牢记住你", detail: "我会牢牢记住你" };
    } else if (mc?.state === "external_other") {
      const extName = mc.external_name || "外部记忆插件";
      state.ecosystem.memory = { state: "ok", label: `已连接就绪 · ${extName}`, detail: extName };
    } else if (mc?.state === "disabled") {
      state.ecosystem.memory = { state: "warn", label: "已安装但未启用", detail: "" };
    } else if (mc?.state === "bridge_disabled") {
      state.ecosystem.memory = { state: "warn", label: "协作桥接未打开", detail: "" };
    } else {
      state.ecosystem.memory = { state: "off", label: "未安装（可选）", detail: "" };
    }

    const caps = status?.capabilities || {};
    state.ecosystem.image = normalizeCapability(caps, "image", Boolean(caps.image_ready || status?.image?.enabled), "未配置（可选）");
    state.ecosystem.voice = normalizeCapability(caps, "voice", Boolean(caps.voice_ready || status?.voice?.enabled), "未配置（可选）");
    state.ecosystem.laya = normalizeCapability(caps, "laya", Boolean(caps.laya_ready || status?.laya?.enabled), "未配置（可选）");
  }

  async function loadInitial() {
    state.loading = true;
    state.notice = "";
    state.bad = false;
    render();
    try {
      const status = await req("GET", "setup/status");
      hydrateStatus(status || {});
    } catch (err) {
      state.bad = true;
      state.notice = err?.reason || err?.message || "读取当前状态失败，你仍可切换完整向导或稍后重试。";
    } finally {
      state.loading = false;
      render();
    }
  }

  async function saveStepModel() {
    if (!state.selectedProvider) {
      state.bad = true;
      state.notice = "请先选择一个可用的文本模型提供方。";
      render();
      return;
    }
    state.busy = true;
    state.bad = false;
    state.warn = false;
    state.notice = "正在保存主模型设置…";
    render();
    try {
      const payload = { provider_id: state.selectedProvider };
      const cleanedFallback = state.selectedFallback && state.selectedFallback !== state.selectedProvider
        ? state.selectedFallback : "";
      if (state.fallbackTouched) {
        payload.fallback_provider_id = cleanedFallback;
      }
      const res = await req("POST", "setup/model", payload);
      if (res?.status) hydrateStatus(res.status);
      state.fallbackTouched = false;
      state.notice = cleanedFallback
        ? `已将「${state.selectedProvider}」设为陪伴主模型，备用回退「${cleanedFallback}」。`
        : `已将「${state.selectedProvider}」设为陪伴主模型。`;
      state.step = 2;
    } catch (err) {
      state.bad = true;
      state.notice = err?.reason || err?.message || "保存模型失败，请检查模型提供方状态后重试。";
    } finally {
      state.busy = false;
      render();
    }
  }

  async function saveStepPersona() {
    const nickname = state.userNickname.trim();
    const roleName = state.roleName.trim();
    if (!nickname && !roleName) {
      state.step = 3;
      state.notice = "已保留现有称呼与角色设置，进入相处预设。";
      state.bad = false;
      state.warn = false;
      render();
      return;
    }
    if (state.profileLoaded && roleName === state.initialRoleName.trim() && nickname === state.initialNickname.trim()) {
      state.step = 3;
      state.notice = "角色名与称呼已与现有配置一致，无需重复写入。";
      state.bad = false;
      state.warn = false;
      render();
      return;
    }
    state.busy = true;
    state.bad = false;
    state.warn = false;
    state.notice = "正在保存称呼与角色信息…";
    render();
    try {
      const role = product()?.role?.();
      const hasRoleConfigApi = Boolean(role?.config_api);
      const wantRole = Boolean(roleName && (!state.profileLoaded || roleName !== state.initialRoleName.trim()));
      const wantNick = Boolean(nickname && (!state.profileLoaded || nickname !== state.initialNickname.trim()));
      const attempted = (wantRole ? 1 : 0) + (wantNick ? 1 : 0);
      let savedCount = 0;
      let roleSaved = false;
      let nickSaved = false;
      if (hasRoleConfigApi) {
        const configBase = product().relative(role.config_api);
        if (wantRole) {
          const readRes = await req("GET", configBase, { sections: "role_profile" }).catch(() => null);
          const tok = readRes?.sections?.role_profile?.edit_token;
          if (tok) {
            await req("POST", configBase + "/configure", {
              section: "role_profile",
              operation_key: opKey("qs-role"),
              edit_token: tok,
              changes: { name: roleName },
            });
            savedCount++;
            roleSaved = true;
            state.initialRoleName = roleName;
          }
        }
        if (wantNick) {
          const readRes = await req("GET", configBase, { sections: "relationship_profile" }).catch(() => null);
          const tok = readRes?.sections?.relationship_profile?.edit_token;
          if (tok) {
            await req("POST", configBase + "/configure", {
              section: "relationship_profile",
              operation_key: opKey("qs-rel"),
              edit_token: tok,
              changes: { default_nickname: nickname },
            });
            savedCount++;
            nickSaved = true;
            state.initialNickname = nickname;
          }
        }
      } else {
        const profileRes = await req("GET", "setup/profile").catch(() => null);
        const roleTok = profileRes?.role_profile?.edit_token;
        const relTok = profileRes?.relationship_profile?.edit_token;
        if (wantRole && roleTok) {
          await req("POST", "setup/profile/save", {
            target: "role_profile",
            operation_key: opKey("qs-setup-role"),
            edit_token: roleTok,
            changes: { name: roleName },
          });
          savedCount++;
          roleSaved = true;
          state.initialRoleName = roleName;
        }
        if (wantNick && relTok) {
          await req("POST", "setup/profile/save", {
            target: "relationship_profile",
            operation_key: opKey("qs-setup-rel"),
            edit_token: relTok,
            changes: { default_nickname: nickname },
          });
          savedCount++;
          nickSaved = true;
          state.initialNickname = nickname;
        }
      }
      if (savedCount === 0) {
        state.bad = true;
        state.notice = "暂未能写入称呼与角色名（请先绑定核心私聊窗口，或点击「保持现状，下一步」稍后在「人物资料」补填）。";
      } else if (savedCount < attempted) {
        state.bad = false;
        state.notice = roleSaved && !nickSaved
          ? "已保存角色名；称呼需绑定私聊窗口后再写入（已进入下一步，可稍后补填）。"
          : "已保存称呼；角色名暂未写入（已进入下一步，可稍后在「人物资料」补填）。";
        state.step = 3;
      } else {
        state.bad = false;
        state.notice = "角色与称呼已保存。";
        state.step = 3;
      }
    } catch (err) {
      state.bad = true;
      state.notice = err?.reason || err?.message || "称呼暂未写入（可先跳过，稍后在「人物资料」补填）。";
    } finally {
      state.busy = false;
      render();
    }
  }

  function isBindingRequiredError(err) {
    if (typeof err === "string") return err.includes("setup_binding_confirmation_required");
    const text = [err?.code, err?.error, err?.reason, err?.message]
      .filter(Boolean)
      .map(v => String(v))
      .join(" ");
    return text.includes("setup_binding_confirmation_required");
  }

  async function clearPendingPreset() {
    if (!state.setupStatus?.pending_preset_count) return;
    const result = await req("POST", "setup/preset/defer", {patches: []});
    if (result?.pending_preset_count !== 0) throw new Error("暂存的预设清理失败，请重试。");
    state.setupStatus.pending_preset_count = 0;
  }

  async function applyPreset(presetId) {
    const keepCurrent = presetId === KEEP_CURRENT_ID;
    const preset = PRESETS.find(item => item.id === presetId);
    if (!keepCurrent && !preset) return;
    state.selectedPreset = presetId;
    state.busy = true;
    state.bad = false;
    state.warn = false;
    state.notice = keepCurrent ? "正在确认保留当前配置…" : `正在应用「${preset.title}」相处预设…`;
    render();
    try {
      if (keepCurrent) {
        await clearPendingPreset();
        state.notice = "已保留当前相处配置。";
        state.step = 4;
        return;
      }
      const role = product()?.role?.();
      const configBase = role?.config_api
        ? product().relative(role.config_api)
        : "setup/config";
      const totalSections = preset.patches.length;
      let appliedSections = 0;
      const unboundPatches = [];
      for (const patch of preset.patches) {
        let readErr = null;
        const readRes = await req("GET", configBase, { sections: patch.section }).catch(err => {
          readErr = err;
          return null;
        });
        if (isBindingRequiredError(readErr || readRes?.section_errors?.[patch.section])) {
          unboundPatches.push(patch);
          continue;
        }
        const sec = readRes?.sections?.[patch.section];
        if (!sec?.edit_token) {
          if (!readErr && !role?.config_api && state.setupStatus?.binding?.confirmed === false && patch.section === "group_participation") {
            unboundPatches.push(patch);
          }
          continue;
        }
        // Only send fields that exist in this backend's registered contract.
        const allowed = sec.fields ? Object.keys(sec.fields) : Object.keys(patch.changes);
        const filtered = {};
        for (const [k, v] of Object.entries(patch.changes)) {
          if (allowed.includes(k)) filtered[k] = v;
        }
        if (!Object.keys(filtered).length) continue;
        try {
          await req("POST", configBase + "/configure", {
            section: patch.section,
            operation_key: opKey(`qs-preset-${preset.id}`),
            edit_token: sec.edit_token,
            changes: filtered,
          });
          appliedSections++;
        } catch (writeErr) {
          if (isBindingRequiredError(writeErr)) {
            unboundPatches.push(patch);
            continue;
          }
          throw writeErr;
        }
      }
      const unboundSections = unboundPatches.map(patch => patch.section);
      const queued = unboundPatches.length ? await req("POST", "setup/preset/defer", {
        preset_id: preset.id,
        patches: unboundPatches,
        replace: true,
      }).catch(() => null) : null;
      const queuedSections = Array.isArray(queued?.deferred_sections) ? queued.deferred_sections : [];
      if (queuedSections.length) {
        state.setupStatus = {...state.setupStatus, pending_preset_count: queued.pending_preset_count};
      } else if (!unboundPatches.length && appliedSections === totalSections) {
        await clearPendingPreset();
      }
      if (appliedSections === totalSections && totalSections > 0) {
        state.appliedPreset = preset.id;
        state.matchedPreset = preset.id;
        state.bad = false;
        state.warn = false;
        state.notice = `已应用「${preset.title}」预设（未改动任何模型选择）。随时可在对应页面微调。`;
      } else if (queuedSections.length) {
        state.appliedPreset = "";
        state.matchedPreset = "";
        state.warn = true;
        const queuedGroup = queuedSections.includes("group_participation");
        if (appliedSections > 0 && queuedGroup) {
          state.notice = "已保存私聊基础节奏。群聊配置将在确认窗口且宿主就绪后自动应用。";
        } else {
          state.notice = `「${preset.title}」有 ${queuedSections.length} 项已暂存，确认窗口且宿主就绪后会自动应用。`;
        }
      } else if (appliedSections > 0) {
        state.appliedPreset = "";
        state.matchedPreset = "";
        state.bad = false;
        state.warn = true;
        const groupDeferred = unboundSections.includes("group_participation");
        state.notice = groupDeferred
          ? "已保存私聊基础节奏。完成窗口绑定后，可重新应用预设以启用群聊。"
          : `已保存「${preset.title}」预设中的 ${appliedSections} / ${totalSections} 项。请检查配置后重试。`;
      } else {
        state.appliedPreset = "";
        state.matchedPreset = "";
        state.bad = false;
        state.warn = true;
        state.notice = unboundSections.length
          ? `「${preset.title}」预设待保存。请先完成窗口绑定，再应用预设。`
          : `「${preset.title}」预设保存失败。请检查配置后重试。`;
      }
      state.step = 4;
    } catch (err) {
      state.bad = true;
      state.warn = false;
      state.notice = err?.reason || err?.message || "应用预设时遇到暂不可写状态，可先进入下一步，稍后在主动联系页微调。";
    } finally {
      state.busy = false;
      render();
    }
  }

  function presetChangesMarkup(preset) {
    if (!preset || !state.presetLoaded) return "";
    const valueLabel = (key, value) => typeof value === "boolean" ? (value ? "开启" : "关闭")
      : key === "proactive_intensity_preset" ? (INTENSITY_LABELS[value] || "其他")
      : key === "max_contacts_24h" ? `${value} 次/天` : value;
    const rows = [];
    let hasUnread = false;
    for (const {section, changes} of preset.patches) {
      const current = (section === "group_participation" ? state.liveGroup : state.liveProactive) || {};
      for (const [key, next] of Object.entries(changes)) {
        if (!Object.hasOwn(current, key) || current[key] == null) {
          hasUnread = true;
          continue;
        }
        if (current[key] === next) continue;
        rows.push(`<li>${esc(PRESET_FIELD_LABELS[key])}：${esc(valueLabel(key, current[key]))} → ${esc(valueLabel(key, next))}</li>`);
      }
    }
    const note = hasUnread ? '<p>部分参数暂无当前值，应用时会重新读取。</p>' : "";
    const changes = rows.length ? `<ul>${rows.join("")}</ul>` : hasUnread ? "" : "<p>当前配置与这套预设一致。</p>";
    return `<details class="qs-preset-preview qs-preset-changes" data-qs-preset-changes>
      <summary>查看预计参数变更</summary>${changes}${note}
    </details>`;
  }

  function liveConfigSummaryMarkup() {
    if (!state.presetLoaded || !state.liveProactive) return "";
    const p = state.liveProactive;
    const g = state.liveGroup || {};
    const proactiveOn = Boolean(p.enabled && p.automatic_enabled);
    const intensity = INTENSITY_LABELS[p.proactive_intensity_preset] || p.proactive_intensity_preset || "均衡";
    const dailyMax = p.max_contacts_24h != null ? `${p.max_contacts_24h} 次/天` : "默认";
    const quiet = p.quiet_enabled
      ? `${p.quiet_start || "23:00"}–${p.quiet_end || "08:00"}`
      : "未开启";
    const groupStatus = g.enable_group_interjection
      ? "氛围观察 + 主动插话"
      : g.enable_group_social_context
        ? "仅氛围观察"
        : "默认克制";
    const matched = PRESETS.find(item => item.id === state.matchedPreset);
    return `<div class="qs-live-summary" data-qs-live-summary>
      <div class="qs-live-summary-head">
        <strong>当前生效配置</strong>
        <span class="qs-live-tag">${matched ? `匹配预设：${esc(matched.title)}` : "已自定义 · 未套用模板"}</span>
      </div>
      <dl class="qs-live-facts">
        <div><dt>私聊主动</dt><dd>${proactiveOn ? `已开启 · ${esc(intensity)}` : "已关闭（仅回应）"}</dd></div>
        <div><dt>每日上限</dt><dd>${esc(dailyMax)}</dd></div>
        <div><dt>免打扰</dt><dd>${esc(quiet)}</dd></div>
        <div><dt>群聊参与</dt><dd>${esc(groupStatus)}</dd></div>
      </dl>
    </div>`;
  }

  function stepContentMarkup() {
    if (state.step === 1) {
      const providers = providerList();
      const current = state.selectedProvider || state.setupStatus?.model?.provider_id || "";
      const fallbackChoices = providers.filter(p => p.id !== current);
      const currentFallback = state.selectedFallback && state.selectedFallback !== current ? state.selectedFallback : "";
      const extraFallbacks = (state.fallbackChain || []).filter(id => id && id !== current && id !== currentFallback);
      return `<div class="qs-step-body">
        <p class="qs-lead">选择一个已经在 AstrBot 里配好的对话模型，用于日常思考、记忆整理与主动陪伴。<strong>你随时可以换，系统绝不会偷偷替你降级。</strong></p>
        ${providers.length
          ? `<div class="qs-model-stack">
              <label class="qs-field"><span>陪伴主模型提供方</span>
                <select data-qs-provider ${state.busy ? "disabled" : ""}>
                  <option value="">请选择一个可用模型…</option>
                  ${providers.map(p => `<option value="${esc(p.id)}" ${p.id === current ? "selected" : ""}>${esc(p.model ? `${p.id} · ${p.model}` : p.id)}</option>`).join("")}
                </select>
              </label>
              <label class="qs-field"><span>备用 / 回退模型提供方（可选，主模型异常时自动回退）</span>
                <select data-qs-fallback-provider ${state.busy ? "disabled" : ""}>
                  <option value="">不使用备用模型</option>
                  ${fallbackChoices.map(p => `<option value="${esc(p.id)}" ${p.id === currentFallback ? "selected" : ""}>${esc(p.model ? `${p.id} · ${p.model}` : p.id)}</option>`).join("")}
                </select>
              </label>
              ${extraFallbacks.length ? `<div class="qs-fallback-chain" aria-label="已配置的后续备用链">
                <span>后续多级回退链（将原样保留）：</span>
                ${extraFallbacks.map(id => `<em class="qs-chip">${esc(providerDisplay(id))}</em>`).join("")}
              </div>` : ""}
            </div>`
          : '<p class="qs-hint">暂未读到模型列表（可在 AstrBot 管理面板添加提供商，或点击下方「跳过此步」稍后在「模型与连接」配置）。</p>'}
        <div class="qs-actions">
          <button type="button" class="button primary" data-qs-action="save-model" ${state.busy || !state.selectedProvider ? "disabled" : ""}>${state.busy ? "保存中…" : "确认主模型并继续"}</button>
          <button type="button" class="button" data-qs-action="next" ${state.busy ? "disabled" : ""}>已配好，直接下一步</button>
        </div>
      </div>`;
    }
    if (state.step === 2) {
      const binding = state.setupStatus?.binding || {};
      const boundText = binding.confirmed
        ? `已绑定私聊窗口（${binding.display_name || binding.participant_id || "当前管理员"}）`
        : "尚未绑定核心私聊窗口（可在下方切到完整向导发一句绑定指令）";
      const displayRole = state.roleName.trim() || "陪伴角色";
      const displayNick = state.userNickname.trim() || "尚未设置称呼";
      const monogram = Array.from(displayRole)[0] || "伴";
      const roleMax = Math.max(state.roleNameLimit || 80, state.roleName.length);
      const nickMax = Math.max(state.nicknameLimit || 100, state.userNickname.length);
      return `<div class="qs-step-body">
        <p class="qs-lead">起个顺耳的名字和称呼，让她第一句话就显得自然熟悉。已自动同步现有角色档案，留空或未改时会原样保留。</p>
        <div class="qs-identity-card" data-qs-identity-preview>
          <div class="qs-identity-avatar${state.roleAvatarUrl ? " has-photo" : ""}" aria-hidden="true">
            ${state.roleAvatarUrl ? `<img src="${esc(state.roleAvatarUrl)}" alt="">` : `<span>${esc(monogram)}</span>`}
          </div>
          <div class="qs-identity-copy">
            <strong>${esc(displayRole)}</strong>
            <div class="qs-identity-meta">
              <span class="qs-identity-chip">对你的称呼：${esc(displayNick)}</span>
              <span class="qs-bound-pill${binding.confirmed ? " is-ok" : ""}">${esc(boundText)}</span>
            </div>
          </div>
        </div>
        <div class="qs-field-grid">
          <label class="qs-field"><span>她的名字（角色称呼）</span>
            <input type="text" maxlength="${roleMax}" data-qs-role-name value="${esc(state.roleName)}" placeholder="例如：小满、林晚、星野…" ${state.busy ? "disabled" : ""}>
          </label>
          <label class="qs-field"><span>她怎么称呼你</span>
            <input type="text" maxlength="${nickMax}" data-qs-nickname value="${esc(state.userNickname)}" placeholder="例如：阿明、师兄、你的昵称…" ${state.busy ? "disabled" : ""}>
          </label>
        </div>
        <div class="qs-actions">
          <button type="button" class="button" data-qs-action="prev" ${state.busy ? "disabled" : ""}>上一步</button>
          <button type="button" class="button primary" data-qs-action="save-persona" ${state.busy ? "disabled" : ""}>${state.busy ? "保存中…" : "保存并继续"}</button>
          <button type="button" class="button" data-qs-action="next" ${state.busy ? "disabled" : ""}>保持现状，下一步</button>
        </div>
      </div>`;
    }
    if (state.step === 3) {
      const keepSelected = state.selectedPreset === KEEP_CURRENT_ID;
      const active = PRESETS.find(item => item.id === state.selectedPreset) || null;
      const showKeepCard = state.presetLoaded && !state.matchedPreset;
      return `<div class="qs-step-body">
        <p class="qs-lead">挑一套最合你心意的相处节奏，一键填好日常参数（全部只改节律与开关，绝不动你的模型选择）。</p>
        ${liveConfigSummaryMarkup()}
        ${showKeepCard ? `<button type="button" class="qs-keep-card${keepSelected ? " is-selected" : ""}" data-qs-preset="${KEEP_CURRENT_ID}" role="radio" aria-checked="${keepSelected ? "true" : "false"}">
          <span class="qs-preset-icon" aria-hidden="true">✨</span>
          <span class="qs-keep-copy">
            <strong>保留当前自定义配置（不改动）</strong>
            <small>检测到你已经精细调整过主动联系或群聊参数，默认保持现状；如需切换模板，点选下方任意预设卡即可。</small>
          </span>
          <span class="qs-preset-badge is-live">当前配置</span>
        </button>` : ""}
        <div class="qs-preset-grid" role="radiogroup" aria-label="相处预设卡">${PRESETS.map(p => {
          const picked = p.id === state.selectedPreset;
          const isCurrent = p.id === state.matchedPreset;
          const applied = p.id === state.appliedPreset;
          const badgeText = applied ? "已应用" : isCurrent ? "当前配置" : p.badge;
          return `<button type="button" class="qs-preset-card${picked ? " is-selected" : ""}" data-qs-preset="${esc(p.id)}" role="radio" aria-checked="${picked ? "true" : "false"}">
            <div class="qs-preset-top">
              <span class="qs-preset-icon" aria-hidden="true">${p.icon}</span>
              <strong>${esc(p.title)}</strong>
              <span class="qs-preset-badge${isCurrent || applied ? " is-live" : ""}">${esc(badgeText)}</span>
            </div>
            <p class="qs-preset-tagline">${esc(p.tagline)}</p>
            <ul class="qs-preset-points">${p.highlights.map(h => `<li>${esc(h)}</li>`).join("")}</ul>
          </button>`;
        }).join("")}</div>
        <p class="qs-preset-preview">${active
          ? `已选「<strong>${esc(active.title)}</strong>」：${esc(active.summary)}`
          : "已选「<strong>保留当前自定义配置</strong>」：点击下方按钮将直接进入下一步，不改动任何现有参数。"}</p>
        ${presetChangesMarkup(active)}
        <section class="qs-exp-section" data-qs-experience-presets aria-label="互动质感一键预设">
          <div class="qs-exp-head">
            <div>
              <h4>互动质感 · 一键切换体验（可选）</h4>
              <p>不增加任何复杂总开关：点选后先以纯中文逐项对比前后变化，确认后逐组带版本锁保存，且支持一键撤销。</p>
            </div>
          </div>
          <div class="qs-exp-grid">${EXPERIENCE_PRESETS.map(exp => `<button type="button" class="qs-exp-card${exp.id === "natural_upgraded" ? " is-featured" : ""}" data-qs-exp-preset="${esc(exp.id)}" ${state.busy ? "disabled" : ""}>
            <div class="qs-preset-top">
              <span class="qs-preset-icon" aria-hidden="true">${exp.icon}</span>
              <strong>${esc(exp.title)}</strong>
              <span class="qs-preset-badge${exp.id === "natural_upgraded" ? " is-live" : ""}">${esc(exp.badge)}</span>
            </div>
            <p class="qs-preset-tagline">${esc(exp.tagline)}</p>
            <ul class="qs-preset-points">${exp.highlights.map(h => `<li>${esc(h)}</li>`).join("")}</ul>
          </button>`).join("")}</div>
          ${lastExperienceUndo ? `<div class="qs-exp-undo" role="status">
            <span>已应用「<strong>${esc(lastExperienceUndo.presetLabel)}</strong>」体验预设</span>
            <button type="button" class="button small" data-qs-exp-undo ${state.busy ? "disabled" : ""}>一键撤销还原</button>
          </div>` : ""}
        </section>
        <div class="qs-actions">
          <button type="button" class="button" data-qs-action="prev" ${state.busy ? "disabled" : ""}>上一步</button>
          <button type="button" class="button primary" data-qs-action="apply-preset" ${state.busy ? "disabled" : ""}>${state.busy ? "应用中…" : (active ? `应用「${active.title}」并继续` : "保留当前配置并继续")}</button>
          <button type="button" class="button" data-qs-action="next" ${state.busy ? "disabled" : ""}>暂不更改，下一步</button>
        </div>
      </div>`;
    }
    const ecoItems = [
      { key: "memory", icon: "🧠", title: "长期记忆搭档", desc: "跨天记住你的喜好、约定与重要日子", jump: ["manage", "memory"] },
      { key: "image", icon: "🎨", title: "日常照片与穿搭", desc: "支持自拍、生活照与参考图穿搭", jump: ["manage", "output"] },
      { key: "voice", icon: "🎙️", title: "语音回复 (TTS)", desc: "用专属声线给你发语音消息", jump: ["manage", "models", "voice"] },
      { key: "laya", icon: "💬", title: "Laya 群聊语义判断", desc: "更聪明地判断群里什么时候接话、什么时候旁听", jump: ["manage", "models", "laya"] },
    ];
    return `<div class="qs-step-body">
      <p class="qs-lead">以下状态实时读取自你的当前环境；它们都是<strong>锦上添花的可选搭档</strong>，随时可以启用或调整。</p>
      <ul class="qs-eco-grid">${ecoItems.map(item => {
        const info = state.ecosystem[item.key] || { state: "off", label: "未配置（可选）" };
        return `<li class="qs-eco-card is-${esc(info.state)}" data-qs-eco-card="${esc(item.key)}">
          <div class="qs-eco-head">
            <span class="qs-eco-title"><span class="qs-eco-dot is-${esc(info.state)}" aria-hidden="true"></span>${item.icon} <strong>${esc(item.title)}</strong></span>
            <span class="qs-eco-pill is-${esc(info.state)}">${esc(info.label)}</span>
          </div>
          <p>${esc(item.desc)}</p>
          <div class="qs-eco-foot">
            <button type="button" class="button small" data-qs-jump="${esc(item.jump.join("/"))}">${info.state === "ok" ? "查看设置 →" : "去配置 →"}</button>
          </div>
        </li>`;
      }).join("")}</ul>
      <div class="qs-actions">
        <button type="button" class="button" data-qs-action="prev">上一步</button>
        <button type="button" class="button primary" data-qs-action="finish">完成开箱，进入陪伴小屋</button>
        <button type="button" class="button" data-qs-action="start-tour">先看 30 秒界面导览</button>
      </div>
    </div>`;
  }

  function render() {
    if (!root || !root.isConnected) return;
    const stepObj = STEPS.find(s => s.id === state.step) || STEPS[0];
    const progressPct = Math.round((state.step / STEPS.length) * 100);
    root.innerHTML = `<section class="qs-shell" data-quickstart-wizard aria-label="极速开箱向导">
      <header class="qs-head">
        <div class="qs-head-copy">
          <span class="qs-kicker">🌿 3 分钟极速开箱 · 新手友好</span>
          <h3>${esc(stepObj.title)}</h3>
        </div>
        <div class="qs-head-actions">
          <button type="button" class="button small" data-qs-action="start-tour">界面导览</button>
          <button type="button" class="button small" data-qs-action="switch-full">切到完整分步向导</button>
        </div>
      </header>
      <div class="qs-progress-rail" aria-hidden="true"><i style="width:${progressPct}%"></i></div>
      <ol class="qs-stepper" aria-label="极速开箱步骤">${STEPS.map(s => {
        const cls = s.id === state.step ? "is-current" : s.id < state.step ? "is-done" : "";
        return `<li class="${cls}"><button type="button" data-qs-step="${s.id}" aria-current="${s.id === state.step ? "step" : "false"}"><i>${s.id < state.step ? "✓" : s.id}</i><span>${esc(s.label)}</span></button></li>`;
      }).join("")}</ol>
      ${state.notice ? `<div class="qs-notice${state.bad ? " is-error" : state.warn ? " is-warn" : ""}" role="status">${esc(state.notice)}</div>`
        : state.setupStatus?.pending_preset_count ? '<div class="qs-notice is-warn" role="status">有预设正在等待窗口绑定和宿主就绪。</div>' : ""}
      ${state.loading ? '<p class="qs-loading">正在读取开箱状态…</p>' : stepContentMarkup()}
    </section>`;
  }

  function onClick(event) {
    const t = event.target;
    const stepBtn = t.closest("[data-qs-step]");
    if (stepBtn && !state.busy) {
      state.step = Number(stepBtn.dataset.qsStep) || 1;
      state.notice = "";
      state.bad = false;
      state.warn = false;
      render();
      return;
    }
    const expBtn = t.closest("[data-qs-exp-preset]");
    if (expBtn && !state.busy) {
      void openExperiencePresetDialog(expBtn.dataset.qsExpPreset, {
        onApplied: res => {
          state.bad = false;
          state.warn = false;
          state.notice = res.message || "";
          render();
        },
      });
      return;
    }
    if (t.closest("[data-qs-exp-undo]") && !state.busy) {
      state.busy = true;
      state.notice = "正在校验各组版本锁并撤销上次体验切换…";
      render();
      void undoLastExperiencePreset().then(res => {
        state.busy = false;
        state.bad = !res.ok;
        state.warn = Boolean(res.skippedGroups?.length);
        state.notice = res.message || "";
        render();
      });
      return;
    }
    const presetBtn = t.closest("[data-qs-preset]");
    if (presetBtn && !state.busy) {
      state.selectedPreset = presetBtn.dataset.qsPreset;
      render();
      return;
    }
    const jumpBtn = t.closest("[data-qs-jump]");
    if (jumpBtn) {
      const parts = jumpBtn.dataset.qsJump.split("/");
      window.navigate?.(...parts);
      return;
    }
    const actionBtn = t.closest("[data-qs-action]");
    if (!actionBtn) return;
    const action = actionBtn.dataset.qsAction;
    if (action === "prev" && state.step > 1) { state.step--; state.notice = ""; state.bad = false; state.warn = false; render(); return; }
    if (action === "next" && state.step < STEPS.length) { state.step++; state.notice = ""; state.bad = false; state.warn = false; render(); return; }
    if (action === "save-model") { void saveStepModel(); return; }
    if (action === "save-persona") { void saveStepPersona(); return; }
    if (action === "apply-preset") { void applyPreset(state.selectedPreset); return; }
    if (action === "switch-full") { onSwitchFull?.(); return; }
    if (action === "start-tour") { window.CompanionTour?.start?.(); return; }
    if (action === "finish") {
      onDone?.();
      window.navigate?.("life", "home");
    }
  }

  function updateIdentityPreviewLive() {
    if (!root) return;
    const card = root.querySelector?.("[data-qs-identity-preview]");
    if (!card) return;
    const nameEl = card.querySelector?.("strong");
    const chipEl = card.querySelector?.(".qs-identity-chip");
    const avatarSpan = card.querySelector?.(".qs-identity-avatar span");
    const displayRole = state.roleName.trim() || "陪伴角色";
    const displayNick = state.userNickname.trim() || "尚未设置称呼";
    if (nameEl) nameEl.textContent = displayRole;
    if (chipEl) chipEl.textContent = `对你的称呼：${displayNick}`;
    if (avatarSpan) avatarSpan.textContent = Array.from(displayRole)[0] || "伴";
  }

  function onInput(event) {
    const t = event.target;
    if (t.matches?.("[data-qs-provider]")) {
      state.selectedProvider = t.value;
      if (state.selectedFallback === state.selectedProvider) {
        state.selectedFallback = "";
      }
      render();
    } else if (t.matches?.("[data-qs-fallback-provider]")) {
      state.selectedFallback = t.value;
      state.fallbackTouched = true;
    } else if (t.matches?.("[data-qs-role-name]")) {
      state.roleName = t.value;
      updateIdentityPreviewLive();
    } else if (t.matches?.("[data-qs-nickname]")) {
      state.userNickname = t.value;
      updateIdentityPreviewLive();
    }
  }

  function unmount() {
    if (root) {
      root.removeEventListener("click", onClick);
      root.removeEventListener("input", onInput);
      root.removeEventListener("change", onInput);
    }
    root = null;
    onDone = null;
    onSwitchFull = null;
  }

  function mount(host, options = {}) {
    unmount();
    state = initialState();
    root = host;
    if (!root) return;
    onDone = typeof options.onDone === "function" ? options.onDone : null;
    onSwitchFull = typeof options.onSwitchFull === "function" ? options.onSwitchFull : null;
    root.addEventListener("click", onClick);
    root.addEventListener("input", onInput);
    root.addEventListener("change", onInput);
    render();
    void loadInitial();
  }

  return {
    mount,
    unmount,
    PRESETS,
    EXPERIENCE_PRESETS,
    EXPERIENCE_GROUP_LABELS,
    EXPERIENCE_FIELD_LABELS,
    EXPERIENCE_VALUE_LABELS,
    EXPERIENCE_FIELD_TIERS,
    STEPS,
    KEEP_CURRENT_ID,
    _detectMatchedPreset: detectMatchedPreset,
    computeExperienceDiff,
    openExperiencePresetDialog,
    applyExperiencePreset,
    undoLastExperiencePreset,
    getLastExperienceUndo,
  };
})();
