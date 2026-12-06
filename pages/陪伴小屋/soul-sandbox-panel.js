/* 陪伴小屋 · 灵性提示词对比沙盒（并排对比当前角色已保存提示词与候选方案的差异、Token 与缓存指纹）。 */
"use strict";
(function (rootScope) {
  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, ch => (
    {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]
  ));

  const ERROR_MESSAGES = {
    soul_sandbox_request_invalid: "对比参数无效，请检查所选场景或自定义文本后重试。",
    soul_sandbox_compare_failed: "提示词对比组装失败，请稍后重试。",
    dashboard_identity_required: "请从已登录的 AstrBot 管理界面打开陪伴小屋。",
    core_access_required: "当前管理账号没有使用灵性提示词沙盒的权限。",
    staging_host_terminated: "插件已停止运行，重新启用后再试。",
  };

  const FALLBACK_EDITABLE_ITEMS = [
    {key: "contact_compose", label: "单阶段主动联系", group: "主动联系"},
    {key: "reply_style", label: "自然表达", group: "普通聊天"},
    {key: "contact_write", label: "双阶段写作", group: "主动联系"},
    {key: "proactive_judge", label: "主动发送前自检", group: "主动联系"},
    {key: "journal_diary", label: "日记写作", group: "日记与梦境"},
    {key: "journal_dream", label: "梦境写作", group: "日记与梦境"},
  ];

  const FALLBACK_SCENE_KEYS = {
    reply: ["reply_style", "reply_time_style", "reply_policy", "reply_cycle"],
    contact: ["contact_compose", "contact_continuity", "contact_image", "contact_greeting", "contact_night_greeting"],
    "contact-plan": ["contact_plan", "contact_continuity"],
    "contact-write": ["contact_write", "contact_image", "contact_greeting", "contact_night_greeting"],
    "proactive-judge": ["proactive_judge", "contact_continuity"],
    state: ["state_maintenance", "state_expression", "state_cycle", "state_mood"],
    diary: ["journal_diary", "journal_common", "journal_derivatives"],
    dream: ["journal_dream", "journal_common", "journal_derivatives"],
    "journal-derivatives": ["journal_derivatives"],
  };

  function encodeConvKey(umo, cid) {
    return JSON.stringify([String(umo || ""), String(cid || "")]);
  }

  function decodeConvKey(key) {
    if (!key || typeof key !== "string") return {umo: "", cid: ""};
    try {
      const parsed = JSON.parse(key);
      if (Array.isArray(parsed) && parsed.length >= 2) {
        return {umo: String(parsed[0] || ""), cid: String(parsed[1] || "")};
      }
    } catch {}
    return {umo: "", cid: ""};
  }

  function describeError(error, fallback) {
    const code = typeof error?.code === "string" ? error.code : "";
    if (code && ERROR_MESSAGES[code]) return ERROR_MESSAGES[code];
    if (typeof error?.message === "string" && error.message.trim() && !/^[a-z0-9_]+$/.test(error.message.trim())) {
      return error.message.trim();
    }
    return fallback;
  }

  const formatDelta = (delta, unit) => {
    const num = Number(delta) || 0;
    if (num === 0) return `0 ${unit}`;
    return `${num > 0 ? "+" : ""}${num} ${unit}`;
  };

  function renderComparisonMarkup(data, dryRun) {
    if (!data || !data.variant_a || !data.variant_b || !data.diff) {
      return '<div class="sandbox-empty">点击「开始对比」查看方案 A 与方案 B 的完整提示词差异、Token 估算与缓存命中评估。</div>';
    }
    const va = data.variant_a;
    const vb = data.variant_b;
    const diff = data.diff;
    const kvOk = diff.kv_cache_status === "preserved";
    const deltaClass = diff.token_delta < 0 ? "is-ok" : diff.token_delta > 0 ? "is-warn" : "";

    const diffLinesHtml = Array.isArray(diff.diff_lines) && diff.diff_lines.length
      ? diff.diff_lines.map(item => {
          const cls = item.op === "add" ? "is-add" : item.op === "remove" ? "is-remove" : item.op === "fold" ? "is-fold" : "";
          const prefix = item.op === "add" ? "+ " : item.op === "remove" ? "- " : "  ";
          return `<div class="sandbox-diff-line ${cls}">${escapeHtml(prefix + String(item.text || ""))}</div>`;
        }).join("")
      : '<div class="sandbox-diff-line is-fold">两套方案组装结果完全一致，无行级差异。</div>';

    const dryRunHtml = dryRun
      ? `<div class="sandbox-status-bar is-ok" role="status">`
        + `<span><strong>静态拼装演练已完成（零副作用 · 不消耗真实模型额度）</strong>：未改动任何线上聊天记录，未触发消息投递（发送 ${Number(dryRun.deliveries_sent) || 0} 条）。`
        + ` ${escapeHtml(dryRun.variant_a_summary || "")} ${escapeHtml(dryRun.variant_b_summary || "")}</span>`
        + `<span class="sandbox-pill is-ok">线上历史零改动</span></div>`
      : "";

    return `
      ${dryRunHtml}
      <div class="sandbox-kpi-grid" aria-label="对比指标">
        <div class="sandbox-kpi-card">
          <span>方案 A 估算 Token</span>
          <strong>${escapeHtml(va.estimated_tokens)}</strong>
        </div>
        <div class="sandbox-kpi-card">
          <span>方案 B 估算 Token</span>
          <strong>${escapeHtml(vb.estimated_tokens)}</strong>
        </div>
        <div class="sandbox-kpi-card ${deltaClass}">
          <span>Token 变化</span>
          <strong>${escapeHtml(formatDelta(diff.token_delta, "Token"))} (${escapeHtml(diff.token_delta_pct)}%)</strong>
        </div>
        <div class="sandbox-kpi-card ${kvOk ? "is-ok" : "is-warn"}">
          <span>KV 缓存稳定性</span>
          <strong>${kvOk ? "前缀完全命中" : "前缀已变更"}</strong>
        </div>
      </div>
      <div class="sandbox-status-bar ${kvOk ? "is-ok" : "is-warn"}" role="note">
        <span>${escapeHtml(diff.kv_cache_summary || "")}</span>
        <span>历史窗口：${escapeHtml(data.history_turns || 0)} 条（仅进入本轮上下文，不破坏系统前缀缓存）</span>
      </div>
      <div class="sandbox-grid">
        <article class="sandbox-card" aria-label="方案 A 组装预览">
          <div class="sandbox-card-head">
            <h4>${escapeHtml(va.label || "方案 A · 当前角色提示词")}</h4>
            <span class="sandbox-hash" title="系统稳定前缀 SHA-256 指纹">前缀指纹 ${escapeHtml(va.system_hash_short || "—")}</span>
          </div>
          <div class="sandbox-meta">
            <span class="sandbox-pill">总字数 ${escapeHtml(va.total_chars)}</span>
            <span class="sandbox-pill is-accent">系统前缀 ${escapeHtml(va.system_tokens)} Token</span>
            <span class="sandbox-pill">本轮上下文 ${escapeHtml(va.user_tokens)} Token</span>
          </div>
          <pre class="sandbox-pre">${escapeHtml(va.full_text || "（空）")}</pre>
        </article>
        <article class="sandbox-card" aria-label="方案 B 组装预览">
          <div class="sandbox-card-head">
            <h4>${escapeHtml(vb.label || "方案 B · 候选提示词")}</h4>
            <span class="sandbox-hash" title="系统稳定前缀 SHA-256 指纹">前缀指纹 ${escapeHtml(vb.system_hash_short || "—")}</span>
          </div>
          <div class="sandbox-meta">
            <span class="sandbox-pill">总字数 ${escapeHtml(vb.total_chars)}</span>
            <span class="sandbox-pill is-accent">系统前缀 ${escapeHtml(vb.system_tokens)} Token</span>
            <span class="sandbox-pill">本轮上下文 ${escapeHtml(vb.user_tokens)} Token</span>
          </div>
          <pre class="sandbox-pre">${escapeHtml(vb.full_text || "（空）")}</pre>
        </article>
      </div>
      <section class="sandbox-diff-box" aria-label="逐行差异对比">
        <div class="sandbox-diff-head">
          <strong>提示词组装差异（方案 A → 方案 B）</strong>
          <span class="sandbox-pill">${Array.isArray(diff.changed_blocks) ? diff.changed_blocks.length : 0} 个段落变化</span>
        </div>
        <div class="sandbox-diff-lines">${diffLinesHtml}</div>
      </section>
    `;
  }

  let root = null;
  let state = null;
  let mountToken = 0;

  async function requestApi(method, path, payload, signal) {
    const product = rootScope.CompanionProduct;
    if (product && typeof product.request === "function") {
      const cleanPath = String(path || "").replace(/^\/+/, "");
      const opts = signal ? {signal} : undefined;
      return method === "GET"
        ? product.request("GET", cleanPath, payload || undefined, opts)
        : product.request("POST", cleanPath, payload || {}, opts);
    }
    throw new Error("页面接口桥尚未就绪，请刷新页面后重试。");
  }

  function resolveRoleConfigRelPath() {
    const product = rootScope.CompanionProduct;
    const role = typeof product?.role === "function" ? product.role() : null;
    const raw = typeof role?.config_api === "string" && role.config_api ? role.config_api : "";
    if (raw) {
      if (typeof product?.relative === "function") {
        try {
          return String(product.relative(raw)).replace(/^\/+/, "");
        } catch {}
      }
      if (raw.startsWith("/astrbot_plugin_private_companion/")) {
        return raw.slice("/astrbot_plugin_private_companion/".length).replace(/^\/+/, "");
      }
      return raw.replace(/^\/+/, "");
    }
    return "config";
  }

  function nextAbortSignal() {
    if (!state) return undefined;
    if (state.abortCtrl && typeof state.abortCtrl.abort === "function") {
      try { state.abortCtrl.abort(); } catch {}
    }
    const ctrl = typeof rootScope.AbortController === "function" ? new rootScope.AbortController() : null;
    state.abortCtrl = ctrl;
    return ctrl?.signal;
  }

  function sceneEditableItems() {
    const allItems = state?.editableItems?.length ? state.editableItems : FALLBACK_EDITABLE_ITEMS;
    const sceneKeys = (state?.sceneOverrideKeys && state.sceneOverrideKeys[state.sceneKey])
      || FALLBACK_SCENE_KEYS[state?.sceneKey]
      || [];
    if (!sceneKeys.length) return allItems;
    const byKey = new Map(allItems.map(item => [item.key, item]));
    const prioritized = sceneKeys.map(k => byKey.get(k)).filter(Boolean);
    const rest = allItems.filter(item => !sceneKeys.includes(item.key));
    return [...prioritized, ...rest];
  }

  function alignOverrideKeyForScene(sceneKey) {
    if (!state) return;
    const sceneKeys = (state.sceneOverrideKeys && state.sceneOverrideKeys[sceneKey])
      || FALLBACK_SCENE_KEYS[sceneKey]
      || [];
    if (sceneKeys.length && !sceneKeys.includes(state.overrideKey)) {
      state.overrideKey = sceneKeys[0];
    }
  }

  function variantASourceLabel() {
    if (!state) return "";
    if (state.variantASource === "role") {
      return state.customPromptCount > 0
        ? `方案 A 来源：当前角色已保存配置（含 ${state.customPromptCount} 项自定义修改）`
        : "方案 A 来源：当前角色已保存配置（全部为出厂默认）";
    }
    return "方案 A 来源：内置默认基线（尚未读取到当前角色配置）";
  }

  function render() {
    if (!root || !state) return;
    const scenes = state.scenes.length ? state.scenes : [
      {key: "contact", label: "主动联系 · 单阶段"},
      {key: "reply", label: "普通聊天"},
      {key: "proactive-judge", label: "主动联系 · 发送前自检"},
      {key: "state", label: "状态维护"},
      {key: "diary", label: "日记"},
      {key: "dream", label: "梦境"},
    ];
    const presets = state.presets.length ? state.presets : [
      {id: "director_compact", label: "精简导演版（高自然度 · 低 Token）"},
      {id: "builtin_default", label: "内置默认基线"},
    ];
    const sceneOptions = scenes.map(s =>
      `<option value="${escapeHtml(s.key)}"${s.key === state.sceneKey ? " selected" : ""}>${escapeHtml(s.label)}</option>`
    ).join("");
    const presetOptions = presets.map(p =>
      `<option value="${escapeHtml(p.id)}"${p.id === state.preset ? " selected" : ""}>${escapeHtml(p.label)}</option>`
    ).join("");
    const convOptions = '<option value="">不附带历史窗口（纯提示词对比）</option>'
      + state.conversations.map(c => {
        const val = encodeConvKey(c.umo, c.cid);
        return `<option value="${escapeHtml(val)}"${val === state.convKey ? " selected" : ""}>${escapeHtml(c.title || c.cid)}（${escapeHtml(c.message_count)} 条）</option>`;
      }).join("");

    const overrideItems = sceneEditableItems();
    const activeSceneKeys = new Set(
      (state.sceneOverrideKeys && state.sceneOverrideKeys[state.sceneKey]) || FALLBACK_SCENE_KEYS[state.sceneKey] || []
    );
    const overrideOptions = overrideItems.map(item => {
      const prefix = activeSceneKeys.has(item.key) ? "本场景 · " : `${item.group} · `;
      return `<option value="${escapeHtml(item.key)}"${item.key === state.overrideKey ? " selected" : ""}>${escapeHtml(prefix + item.label)}</option>`;
    }).join("");

    const notice = state.error
      ? `<div class="sandbox-status-bar is-error" role="alert">${escapeHtml(state.error)}</div>`
      : state.loading
        ? '<div class="sandbox-status-bar" role="status">正在组装对比方案……</div>'
        : "";

    root.innerHTML = `
      <div class="sandbox-panel">
        <header class="sandbox-panel-header">
          <div>
            <h3>灵性提示词对比沙盒</h3>
            <p>自动读取当前角色已保存的系统提示词作为方案 A，并排对比精简导演版或自定义候选方案的差异、Token 估算与缓存指纹；全部为静态拼装预览，零副作用且不消耗模型额度。</p>
          </div>
          <div class="sandbox-panel-actions">
            <button type="button" class="sandbox-btn" data-sandbox-dry-run>静态拼装演练（零副作用）</button>
            <button type="button" class="sandbox-btn is-primary" data-sandbox-compare>开始对比</button>
          </div>
        </header>
        <div class="sandbox-status-bar" role="note">
          <span>${escapeHtml(variantASourceLabel())}</span>
          <span class="sandbox-pill is-accent">静态拼装预览 · 不扣模型额度</span>
        </div>
        <section class="sandbox-toolbar" aria-label="沙盒对比参数">
          <div class="sandbox-field">
            <label for="sandboxScene">对比场景</label>
            <select id="sandboxScene" data-sandbox-scene>${sceneOptions}</select>
          </div>
          <div class="sandbox-field">
            <label for="sandboxPreset">方案 B 基线预设</label>
            <select id="sandboxPreset" data-sandbox-preset>${presetOptions}</select>
          </div>
          <div class="sandbox-field">
            <label for="sandboxConv">附带真实历史窗口</label>
            <select id="sandboxConv" data-sandbox-conv>${convOptions}</select>
          </div>
        </section>
        <section class="sandbox-toolbar" aria-label="方案 B 自定义覆盖">
          <div class="sandbox-field">
            <label for="sandboxOverrideKey">方案 B 自定义段落（可选）</label>
            <select id="sandboxOverrideKey" data-sandbox-override-key>${overrideOptions}</select>
          </div>
          <div class="sandbox-field is-wide">
            <label for="sandboxCustomText">方案 B 自定义文本（留空则直接使用所选预设）</label>
            <textarea id="sandboxCustomText" rows="3" data-sandbox-custom-text placeholder="输入候选提示词微调文本，测试差异与 Token 影响……">${escapeHtml(state.customText)}</textarea>
          </div>
        </section>
        ${notice}
        ${renderComparisonMarkup(state.comparison, state.dryRun)}
      </div>
    `;
  }

  function buildPayload() {
    const {umo, cid} = decodeConvKey(state.convKey);
    const payload = {
      scene_key: state.sceneKey,
      variant_b_preset: state.preset,
      variant_a_label: state.variantASource === "role" && state.customPromptCount > 0
        ? `方案 A · 当前角色已保存配置（${state.customPromptCount} 项自定义）`
        : "方案 A · 当前角色提示词",
      umo,
      cid,
      window_turns: 12,
    };
    if (state.variantAPrompts && typeof state.variantAPrompts === "object" && Object.keys(state.variantAPrompts).length) {
      payload.variant_a_prompts = {...state.variantAPrompts};
    }
    if (state.customText.trim()) {
      payload.variant_b_prompts = {[state.overrideKey]: state.customText.trim()};
    }
    return payload;
  }

  async function loadCurrentRolePrompts(signal) {
    const relPath = resolveRoleConfigRelPath();
    try {
      const data = await requestApi("GET", relPath, {sections: "system.prompts"}, signal);
      const section = data?.sections?.["system.prompts"];
      if (!section || typeof section.settings !== "object" || !section.settings) {
        return {prompts: null, customCount: 0, source: "fallback"};
      }
      const prompts = {};
      let customCount = 0;
      const fields = section.fields || {};
      for (const [key, value] of Object.entries(section.settings)) {
        if (typeof value === "string") {
          prompts[key] = value;
          const defVal = typeof fields?.[key]?.default === "string" ? fields[key].default : "";
          if (value.trim() !== defVal.trim()) customCount += 1;
        }
      }
      return {prompts, customCount, source: "role"};
    } catch {
      return {prompts: null, customCount: 0, source: "fallback"};
    }
  }

  async function runCompare(isDryRun) {
    if (!state) return;
    const myToken = mountToken;
    const mySeq = ++state.reqSeq;
    const signal = nextAbortSignal();
    state.loading = true;
    state.error = "";
    render();
    try {
      const endpoint = isDryRun ? "soul-sandbox/dry-run" : "soul-sandbox/compare";
      const data = await requestApi("POST", endpoint, buildPayload(), signal);
      if (!state || myToken !== mountToken || mySeq !== state.reqSeq) return;
      if (isDryRun) {
        state.comparison = data?.comparison || null;
        state.dryRun = data?.dry_run || null;
      } else {
        state.comparison = data || null;
        state.dryRun = null;
      }
    } catch (error) {
      if (!state || myToken !== mountToken || mySeq !== state.reqSeq) return;
      if (error?.name === "AbortError") return;
      state.error = describeError(error, "对比请求失败，请稍后重试。");
    } finally {
      if (state && myToken === mountToken && mySeq === state.reqSeq) {
        state.loading = false;
        render();
      }
    }
  }

  async function bootstrap() {
    if (!state) return;
    const myToken = mountToken;
    const mySeq = ++state.reqSeq;
    const signal = nextAbortSignal();
    state.loading = true;
    state.error = "";
    render();
    let ok = false;
    try {
      const [presetData, rolePromptInfo] = await Promise.all([
        requestApi("GET", "soul-sandbox/presets", undefined, signal),
        loadCurrentRolePrompts(signal),
      ]);
      if (!state || myToken !== mountToken || mySeq !== state.reqSeq) return;
      state.presets = Array.isArray(presetData?.presets) ? presetData.presets : [];
      state.scenes = Array.isArray(presetData?.scenes) ? presetData.scenes : [];
      state.conversations = Array.isArray(presetData?.conversations) ? presetData.conversations : [];
      state.editableItems = Array.isArray(presetData?.editable_items) ? presetData.editable_items : [];
      state.sceneOverrideKeys = (presetData?.scene_override_keys && typeof presetData.scene_override_keys === "object")
        ? presetData.scene_override_keys
        : {};
      state.variantAPrompts = rolePromptInfo.prompts;
      state.customPromptCount = rolePromptInfo.customCount;
      state.variantASource = rolePromptInfo.source;
      alignOverrideKeyForScene(state.sceneKey);
      ok = true;
    } catch (error) {
      if (!state || myToken !== mountToken || mySeq !== state.reqSeq) return;
      if (error?.name === "AbortError") return;
      state.error = describeError(error, "加载沙盒预设失败，请刷新重试。");
    } finally {
      if (state && myToken === mountToken && mySeq === state.reqSeq) {
        state.loading = false;
        render();
      }
    }
    if (ok && state && myToken === mountToken && mySeq === state.reqSeq) {
      await runCompare(false);
    }
  }

  function onClick(event) {
    if (!state) return;
    if (event.target.closest("[data-sandbox-compare]")) {
      void runCompare(false);
    } else if (event.target.closest("[data-sandbox-dry-run]")) {
      void runCompare(true);
    }
  }

  function onChange(event) {
    if (!state) return;
    const el = event.target;
    if (el.matches("[data-sandbox-scene]")) {
      state.sceneKey = el.value;
      alignOverrideKeyForScene(state.sceneKey);
      void runCompare(false);
    } else if (el.matches("[data-sandbox-preset]")) {
      state.preset = el.value;
      void runCompare(false);
    } else if (el.matches("[data-sandbox-conv]")) {
      state.convKey = el.value;
      void runCompare(false);
    } else if (el.matches("[data-sandbox-override-key]")) {
      state.overrideKey = el.value;
    }
  }

  function onInput(event) {
    if (!state) return;
    if (event.target.matches("[data-sandbox-custom-text]")) {
      state.customText = event.target.value;
    }
  }

  function unmount() {
    mountToken += 1;
    if (state?.abortCtrl && typeof state.abortCtrl.abort === "function") {
      try { state.abortCtrl.abort(); } catch {}
    }
    if (root) {
      root.removeEventListener("click", onClick);
      root.removeEventListener("change", onChange);
      root.removeEventListener("input", onInput);
    }
    root = null;
    state = null;
  }

  function mount(element) {
    if (!element) return;
    if (root === element && state) return;
    unmount();
    mountToken += 1;
    root = element;
    state = {
      loading: false,
      error: "",
      presets: [],
      scenes: [],
      conversations: [],
      editableItems: [],
      sceneOverrideKeys: {},
      variantAPrompts: null,
      customPromptCount: 0,
      variantASource: "fallback",
      sceneKey: "contact",
      preset: "director_compact",
      convKey: "",
      overrideKey: "contact_compose",
      customText: "",
      comparison: null,
      dryRun: null,
      reqSeq: 0,
      abortCtrl: null,
    };
    root.addEventListener("click", onClick);
    root.addEventListener("change", onChange);
    root.addEventListener("input", onInput);
    void bootstrap();
  }

  const api = {
    mount,
    unmount,
    renderComparisonMarkup,
    encodeConvKey,
    decodeConvKey,
  };
  rootScope.CompanionSoulSandboxPanel = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
