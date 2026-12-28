/* Generic CEP v2 Capability Slots Renderer & Service Grants Live Sync.
 * 100% protocol-driven: zero plugin-ID hardcoding, zero-footprint degradation
 * when empty or on older hosts, dynamic CompanionSearchRegistry integration. */
"use strict";
(() => {
  const ALLOWED_SLOTS = new Set([
    "understanding.web",
    "understanding.voice",
    "understanding.image",
    "understanding.video",
    "understanding.file",
    "models.search",
    "models.voice",
    "action.capabilities",
    "perception.external",
  ]);

  const ALLOWED_FIELD_TYPES = new Set(["bool", "int", "float", "select", "text_readonly"]);
  const SECRET_FIELD_RE = /(?:^|[._-])(?:secret|password|passwd|pwd|token|api[_-]?key|access[_-]?key|private[_-]?key|cookie|auth[_-]?header|credential)(?:$|[._-])/i;
  const SAFE_ICON_RE = /^[a-z][a-z0-9-]{0,31}$/;

  const SLOT_ROUTES = Object.freeze({
    "understanding.web": { next: "manage", tab: "understanding", understandingTab: "web", root: "#understandingPage", label: "理解 · 网页理解" },
    "understanding.voice": { next: "manage", tab: "understanding", understandingTab: "voice", root: "#understandingPage", label: "理解 · 语音理解" },
    "understanding.image": { next: "manage", tab: "understanding", understandingTab: "image", root: "#understandingPage", label: "理解 · 图片理解" },
    "understanding.video": { next: "manage", tab: "understanding", understandingTab: "video", root: "#understandingPage", label: "理解 · 视频理解" },
    "understanding.file": { next: "manage", tab: "understanding", understandingTab: "file", root: "#understandingPage", label: "理解 · 文件理解" },
    "models.search": { next: "manage", tab: "models", modelsTab: "search", root: "#modelWorkspace", label: "模型与连接 · 搜索服务" },
    "models.voice": { next: "manage", tab: "models", modelsTab: "voice", root: "#modelWorkspace", label: "模型与连接 · 语音模型" },
    "action.capabilities": { next: "manage", tab: "action", root: ".action-capabilities", label: "行动 · 行动能力" },
    "perception.external": { next: "manage", tab: "perception", root: ".perception-page", label: "感知 · 外部能力" },
  });

  const SERVICE_TYPE_LABELS = Object.freeze({
    "web.fetch_article": "网页正文读取",
    "audio.transcribe": "音频转写",
  });

  const STATE_LABELS = Object.freeze({
    ready: "已就绪",
    degraded: "运行受限",
    disabled: "已停用",
    unavailable: "不可用",
  });

  const STATE_TONES = Object.freeze({
    ready: "ready",
    degraded: "degraded",
    disabled: "neutral",
    unavailable: "unavailable",
  });

  const CACHE_TTL_MS = 2500;
  const MAX_METRICS = 6;
  const MAX_BADGES = 6;
  const MAX_WARNINGS = 4;
  const MAX_SCHEMA = 12;
  const MAX_ACTIONS = 4;

  let snapshot = { panels: [], services: [], loaded: false, fetchedAt: 0 };
  let endpointUnsupported = false;
  let inFlightFetch = null;
  let activeOptions = {};
  const mountedContainers = new Set();
  const drafts = new Map(); // panel_id -> { baseRevision, values, dirtyKeys: Set, saving, actionBusy, confirmActionId, statusMsg, statusTone, fieldErrors: {} }

  function safeIcon(icon) {
    const raw = typeof icon === "string" ? icon.trim().toLowerCase() : "";
    return SAFE_ICON_RE.test(raw) ? raw : "blocks";
  }

  function safeConfigRoute(route) {
    const raw = typeof route === "string" ? route.trim() : "";
    if (!raw) return "";
    if (raw.startsWith("/#") || raw.startsWith("#/") || (raw.startsWith("/") && !raw.startsWith("//"))) {
      return raw;
    }
    return "";
  }

  function serviceTypeLabel(serviceType) {
    const key = String(serviceType || "").trim();
    return SERVICE_TYPE_LABELS[key] || key || "能力服务";
  }

  function serviceKey(serviceType, providerId) {
    return `${String(serviceType || "")}::${String(providerId || "")}`;
  }

  function normalizeService(raw) {
    if (!raw || typeof raw !== "object") return null;
    const serviceType = String(raw.service_type || "").trim();
    const providerId = String(raw.provider_id || "").trim();
    if (!serviceType || !providerId) return null;
    return {
      service_type: serviceType,
      provider_id: providerId,
      plugin_id: String(raw.plugin_id || "").trim(),
      display_name: String(raw.display_name || providerId).trim(),
      priority: Number.isFinite(Number(raw.priority)) ? Number(raw.priority) : 0,
      enabled: raw.enabled !== false,
      active: raw.active !== false,
      metadata: raw.metadata && typeof raw.metadata === "object" ? { ...raw.metadata } : {},
    };
  }

  function normalizeSchemaItem(raw) {
    if (!raw || typeof raw !== "object") return null;
    const key = String(raw.key || raw.name || "").trim();
    const type = String(raw.type || "").trim().toLowerCase();
    if (!key || !ALLOWED_FIELD_TYPES.has(type) || SECRET_FIELD_RE.test(key)) return null;
    const item = {
      key,
      type,
      label: String(raw.label || key).trim(),
      description: String(raw.description || raw.help || "").trim(),
      unit: String(raw.unit || "").trim(),
      min: Number.isFinite(Number(raw.min)) ? Number(raw.min) : null,
      max: Number.isFinite(Number(raw.max)) ? Number(raw.max) : null,
      step: Number.isFinite(Number(raw.step)) ? Number(raw.step) : null,
      options: [],
    };
    if (type === "select" && Array.isArray(raw.options)) {
      item.options = raw.options
        .map(opt => {
          if (opt && typeof opt === "object") {
            const val = opt.value !== undefined ? String(opt.value) : "";
            return val ? { value: val, label: String(opt.label || val) } : null;
          }
          const val = String(opt ?? "");
          return val ? { value: val, label: val } : null;
        })
        .filter(Boolean);
    }
    return item;
  }

  function normalizePanel(raw, allServices) {
    if (!raw || typeof raw !== "object") return null;
    const panelId = String(raw.panel_id || "").trim();
    const slot = String(raw.slot || "").trim();
    if (!panelId || !ALLOWED_SLOTS.has(slot)) return null;
    const secondarySlots = Array.isArray(raw.secondary_slots)
      ? raw.secondary_slots.map(s => String(s || "").trim()).filter(s => ALLOWED_SLOTS.has(s) && s !== slot).slice(0, 2)
      : [];
    const rawSchema = Array.isArray(raw.schema)
      ? raw.schema
      : (Array.isArray(raw.settings_schema) ? raw.settings_schema : []);
    const schema = rawSchema.map(normalizeSchemaItem).filter(Boolean).slice(0, MAX_SCHEMA);
    const rawValues = raw.values && typeof raw.values === "object" ? raw.values : {};
    const values = {};
    for (const item of schema) {
      if (Object.prototype.hasOwnProperty.call(rawValues, item.key)) {
        values[item.key] = rawValues[item.key];
      }
    }
    const serviceTypes = Array.isArray(raw.service_types)
      ? raw.service_types.map(s => String(s || "").trim()).filter(Boolean)
      : [];
    let panelServices = Array.isArray(raw.services)
      ? raw.services.map(normalizeService).filter(Boolean)
      : [];
    if (!panelServices.length && serviceTypes.length && Array.isArray(allServices)) {
      const pluginId = String(raw.plugin_id || "").trim();
      panelServices = allServices.filter(svc =>
        serviceTypes.includes(svc.service_type) && (!pluginId || !svc.plugin_id || svc.plugin_id === pluginId)
      );
    }
    const rawMetrics = Array.isArray(raw.metrics) ? raw.metrics.slice(0, MAX_METRICS) : [];
    const metrics = rawMetrics
      .filter(m => m && typeof m === "object" && (m.label || m.value !== undefined))
      .map(m => ({
        label: String(m.label || "").trim(),
        value: m.value === undefined || m.value === null ? "—" : String(m.value),
        detail: String(m.detail || "").trim(),
        tone: ["ok", "warn", "risk", "neutral"].includes(m.tone) ? m.tone : "neutral",
      }));
    const rawBadges = Array.isArray(raw.badges) ? raw.badges.slice(0, MAX_BADGES) : [];
    const badges = rawBadges
      .filter(b => b && (typeof b === "string" || typeof b === "object"))
      .map(b => typeof b === "string"
        ? { label: b.trim(), tone: "neutral" }
        : { label: String(b.label || "").trim(), tone: ["ok", "warn", "risk", "neutral"].includes(b.tone) ? b.tone : "neutral" })
      .filter(b => b.label);
    const warnings = Array.isArray(raw.warnings)
      ? raw.warnings.map(w => String(w || "").trim()).filter(Boolean).slice(0, MAX_WARNINGS)
      : [];
    const rawActions = Array.isArray(raw.actions) ? raw.actions.slice(0, MAX_ACTIONS) : [];
    const actions = rawActions
      .filter(a => a && typeof a === "object" && a.id && a.label)
      .map(a => ({
        id: String(a.id).trim(),
        label: String(a.label).trim(),
        icon: a.icon ? safeIcon(a.icon) : "",
        tone: ["primary", "warn", "risk", "neutral"].includes(a.tone) ? a.tone : "neutral",
        confirm: String(a.confirm || "").trim(),
      }));
    const state = ["ready", "degraded", "disabled", "unavailable"].includes(raw.state) ? raw.state : "ready";
    return {
      panel_id: panelId,
      plugin_id: String(raw.plugin_id || "").trim(),
      slot,
      secondary_slots: secondarySlots,
      title: String(raw.title || panelId).trim(),
      subtitle: String(raw.subtitle || "").trim(),
      icon: safeIcon(raw.icon),
      priority: Number.isFinite(Number(raw.priority)) ? Number(raw.priority) : 0,
      state,
      state_label: String(raw.state_label || STATE_LABELS[state] || "已就绪").trim(),
      summary: String(raw.summary || "").trim(),
      version: String(raw.version || "").trim(),
      metrics,
      badges,
      warnings,
      schema,
      values,
      revision: String(raw.revision || "").trim(),
      actions,
      service_types: serviceTypes,
      services: panelServices,
      config_route: safeConfigRoute(raw.config_route),
    };
  }

  function normalizePayload(data) {
    const rawServices = Array.isArray(data?.services) ? data.services : [];
    const services = rawServices.map(normalizeService).filter(Boolean);
    const rawPanels = Array.isArray(data?.panels) ? data.panels : [];
    const panels = rawPanels.map(p => normalizePanel(p, services)).filter(Boolean);
    panels.sort((a, b) => (b.priority - a.priority) || a.panel_id.localeCompare(b.panel_id));
    return { panels, services };
  }

  function resolveApi(options) {
    if (typeof options?.api === "function") return options.api;
    if (typeof activeOptions?.api === "function") return activeOptions.api;
    const product = typeof window !== "undefined" ? window.CompanionProduct : null;
    if (product && typeof product.request === "function") {
      if (typeof product.hosted === "function" && !product.hosted()) return null;
      return (method, path, body, reqOpts) => product.request(method, path, body, reqOpts);
    }
    return null;
  }

  function isRouteUnavailableError(err) {
    const code = String(err?.code || "").toLowerCase();
    const msg = String(err?.message || "").toLowerCase();
    return code === "route_not_found"
      || code === "not_found"
      || code === "bridge_unavailable"
      || err?.status === 404
      || /\b404\b|not found|未找到该路由/.test(msg);
  }

  function emitServicesUpdated() {
    if (typeof window === "undefined" || typeof window.dispatchEvent !== "function") return;
    const detail = { services: snapshot.services.map(s => ({ ...s })) };
    try {
      const event = typeof CustomEvent === "function"
        ? new CustomEvent("companion:cep-services-updated", { detail })
        : Object.assign(new Event("companion:cep-services-updated"), { detail });
      window.dispatchEvent(event);
    } catch {}
  }

  function notifySearchRegistry() {
    if (typeof window === "undefined") return;
    window.CompanionSearchRegistry?.register?.("module.cepCapabilitySlots", searchEntries);
  }

  function syncDynamicVoiceTab() {
    if (typeof window === "undefined") return;
    const hasVoice = panelsForSlot("understanding.voice").length > 0;
    window.CompanionUnderstandingPage?.setVoiceTabVisible?.(hasVoice);
  }

  function getOrInitDraft(panel, { resetIfClean = true } = {}) {
    let draft = drafts.get(panel.panel_id);
    if (!draft) {
      draft = {
        baseRevision: panel.revision,
        values: { ...panel.values },
        dirtyKeys: new Set(),
        saving: false,
        revisionConflict: false,
        actionBusy: false,
        activeActionId: "",
        confirmActionId: "",
        statusMsg: "",
        statusTone: "neutral",
        actionStatusMsg: "",
        actionStatusTone: "neutral",
        fieldErrors: {},
      };
      drafts.set(panel.panel_id, draft);
      return draft;
    }
    if (resetIfClean && draft.dirtyKeys.size === 0 && !draft.saving) {
      draft.baseRevision = panel.revision;
      draft.values = { ...panel.values };
      draft.fieldErrors = {};
      draft.revisionConflict = false;
    }
    return draft;
  }

  function valuesEqual(a, b, type) {
    if (type === "bool") return Boolean(a) === Boolean(b);
    if (type === "int" || type === "float") return Number(a) === Number(b);
    return String(a ?? "") === String(b ?? "");
  }

  function validateField(field, rawValue) {
    if (field.type === "bool" || field.type === "text_readonly") return { ok: true, value: field.type === "bool" ? Boolean(rawValue) : rawValue };
    if (field.type === "select") {
      const str = String(rawValue ?? "");
      if (field.options.length && !field.options.some(opt => opt.value === str)) {
        return { ok: false, error: "请选择有效选项" };
      }
      return { ok: true, value: str };
    }
    if (field.type === "int" || field.type === "float") {
      if (rawValue === "" || rawValue === null || rawValue === undefined) {
        return { ok: false, error: "请输入有效数值" };
      }
      const num = Number(rawValue);
      if (!Number.isFinite(num)) return { ok: false, error: "请输入有效数值" };
      if (field.type === "int" && !Number.isInteger(num)) return { ok: false, error: "请输入整数" };
      if (field.min !== null && num < field.min) return { ok: false, error: `不能小于 ${field.min}${field.unit}` };
      if (field.max !== null && num > field.max) return { ok: false, error: `不能大于 ${field.max}${field.unit}` };
      return { ok: true, value: num };
    }
    return { ok: true, value: rawValue };
  }

  function applySnapshot(data) {
    const normalized = normalizePayload(data);
    snapshot = {
      panels: normalized.panels,
      services: normalized.services,
      loaded: true,
      fetchedAt: Date.now(),
    };
    const liveIds = new Set(snapshot.panels.map(p => p.panel_id));
    for (const id of drafts.keys()) {
      if (!liveIds.has(id)) drafts.delete(id);
    }
    for (const panel of snapshot.panels) {
      getOrInitDraft(panel, { resetIfClean: true });
    }
    syncDynamicVoiceTab();
    notifySearchRegistry();
    emitServicesUpdated();
  }

  function upsertPanel(rawPanel) {
    const updated = normalizePanel(rawPanel, snapshot.services);
    if (!updated) return null;
    const idx = snapshot.panels.findIndex(p => p.panel_id === updated.panel_id);
    if (idx >= 0) snapshot.panels[idx] = updated;
    else snapshot.panels.push(updated);
    snapshot.panels.sort((a, b) => (b.priority - a.priority) || a.panel_id.localeCompare(b.panel_id));
    snapshot.fetchedAt = Date.now();
    if (updated.services.length) {
      for (const svc of updated.services) {
        mergeServiceRecord(svc, { emit: false });
      }
    }
    syncDynamicVoiceTab();
    notifySearchRegistry();
    return updated;
  }

  function mergeServiceRecord(rawSvc, { emit = true } = {}) {
    const svc = normalizeService(rawSvc);
    if (!svc) return;
    const key = serviceKey(svc.service_type, svc.provider_id);
    const idx = snapshot.services.findIndex(item => serviceKey(item.service_type, item.provider_id) === key);
    if (idx >= 0) snapshot.services[idx] = { ...snapshot.services[idx], ...svc };
    else snapshot.services.push(svc);
    for (const panel of snapshot.panels) {
      for (let i = 0; i < panel.services.length; i += 1) {
        if (serviceKey(panel.services[i].service_type, panel.services[i].provider_id) === key) {
          panel.services[i] = { ...panel.services[i], ...svc };
        }
      }
    }
    if (emit) emitServicesUpdated();
  }

  async function fetchPanels({ force = false, api } = {}) {
    if (endpointUnsupported && !force) return snapshot;
    const now = Date.now();
    if (!force && snapshot.loaded && (now - snapshot.fetchedAt) < CACHE_TTL_MS) {
      return snapshot;
    }
    const requester = resolveApi({ api });
    if (!requester) {
      return snapshot;
    }
    if (inFlightFetch && !force) return inFlightFetch;
    const task = (async () => {
      try {
        const query = force ? { refresh: "1" } : undefined;
        const res = await requester("GET", "integration/panels", query, { bypassCache: true });
        endpointUnsupported = false;
        applySnapshot(res || { panels: [], services: [] });
      } catch (err) {
        if (isRouteUnavailableError(err)) {
          endpointUnsupported = true;
        }
        if (!snapshot.loaded) {
          snapshot = { panels: [], services: [], loaded: true, fetchedAt: Date.now() };
          syncDynamicVoiceTab();
        }
      } finally {
        if (inFlightFetch === task) inFlightFetch = null;
      }
      return snapshot;
    })();
    inFlightFetch = task;
    return task;
  }

  function panelsForSlot(slot) {
    const out = [];
    for (const panel of snapshot.panels) {
      if (panel.slot === slot) {
        out.push({ panel, mode: "primary" });
      } else if (panel.secondary_slots.includes(slot)) {
        out.push({ panel, mode: "secondary" });
      }
    }
    return out;
  }

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null && text !== "") node.textContent = String(text);
    return node;
  }

  function iconEl(name) {
    const icon = document.createElement("i");
    icon.setAttribute("data-lucide", safeIcon(name));
    icon.setAttribute("aria-hidden", "true");
    return icon;
  }

  function hydrateIcons(container) {
    if (typeof window === "undefined") return;
    try {
      if (typeof window.lucide?.createIcons === "function") {
        const scope = container || document;
        const pending = scope?.querySelectorAll?.("i[data-lucide], span[data-lucide]");
        if (pending && !pending.length && scope?.querySelectorAll?.("svg[data-lucide]")?.length) return;
        const hasRendered = Boolean(scope?.querySelectorAll?.("svg[data-lucide]")?.length);
        if (hasRendered && pending?.length) {
          window.lucide.createIcons({
            root: { querySelectorAll: sel => (sel === "[data-lucide]" ? pending : []) },
            attrs: { "aria-hidden": "true" },
          });
          return;
        }
        window.lucide.createIcons({ root: scope, attrs: { "aria-hidden": "true" } });
      }
    } catch {}
  }

  function buildServiceToggle(svc, panel, options) {
    const btn = el("button", "cep-cap-service-toggle");
    btn.type = "button";
    btn.setAttribute("role", "switch");
    btn.setAttribute("aria-checked", String(svc.enabled));
    const labelText = panel.services.length > 1
      ? `${serviceTypeLabel(svc.service_type)}`
      : "宿主联动";
    btn.setAttribute("aria-label", `${panel.title} · ${serviceTypeLabel(svc.service_type)}宿主联动`);
    btn.dataset.cepServiceToggle = serviceKey(svc.service_type, svc.provider_id);
    btn.dataset.cepServiceType = svc.service_type;
    btn.dataset.cepProviderId = svc.provider_id;
    const labelSpan = el("span", "cep-cap-service-toggle-label", labelText);
    const track = el("span", "cep-cap-switch-track");
    track.setAttribute("aria-hidden", "true");
    btn.append(labelSpan, track);
    if (!svc.active) {
      btn.disabled = true;
      btn.setAttribute("aria-disabled", "true");
      btn.title = "服务当前未激活";
    }
    btn.addEventListener("click", () => {
      void toggleService(svc, btn, panel, options);
    });
    return btn;
  }

  async function toggleService(svc, triggerBtn, panel, options) {
    const requester = resolveApi(options);
    if (!requester || triggerBtn.disabled) return;
    const nextEnabled = !svc.enabled;
    triggerBtn.disabled = true;
    try {
      const res = await requester("POST", "integration/services", {
        service_type: svc.service_type,
        provider_id: svc.provider_id,
        enabled: nextEnabled,
      });
      if (Array.isArray(res?.services)) {
        for (const item of res.services) mergeServiceRecord(item, { emit: false });
      }
      const updatedSvc = res?.service || { ...svc, enabled: nextEnabled };
      mergeServiceRecord(updatedSvc, { emit: true });
      const msg = `${serviceTypeLabel(svc.service_type)}宿主联动已${updatedSvc.enabled ? "开启" : "暂停"}`;
      const draft = panel ? drafts.get(panel.panel_id) : null;
      if (draft) {
        draft.actionStatusMsg = msg;
        draft.actionStatusTone = updatedSvc.enabled ? "ok" : "warn";
      }
      options?.onNotify?.(msg);
      renderAllMounted();
    } catch (err) {
      triggerBtn.disabled = false;
      const msg = err?.message || "更新服务联动状态未完成，请稍后重试。";
      const draft = panel ? drafts.get(panel.panel_id) : null;
      if (draft) {
        draft.actionStatusMsg = msg;
        draft.actionStatusTone = "risk";
      }
      renderAllMounted();
    }
  }

  function updateFormFooterDom(card, panel, draft) {
    const noteEl = card.querySelector("[data-cep-form-note]");
    const saveBtn = card.querySelector("[data-cep-form-save]");
    const resetBtn = card.querySelector("[data-cep-form-reset]");
    const reloadBtn = card.querySelector("[data-cep-form-reload]");
    const hasErrors = Object.keys(draft.fieldErrors).length > 0;
    const dirtyCount = draft.dirtyKeys.size;
    if (noteEl) {
      if (draft.saving) {
        noteEl.dataset.tone = "neutral";
        noteEl.textContent = "正在保存配置…";
      } else if (draft.revisionConflict) {
        noteEl.dataset.tone = "warn";
        noteEl.textContent = draft.statusMsg || "配置已在别处更新，草稿已保留；请重新读取后再核对保存。";
      } else if (hasErrors) {
        noteEl.dataset.tone = "risk";
        noteEl.textContent = "请先修正标红字段的输入范围。";
      } else if (dirtyCount > 0) {
        noteEl.dataset.tone = "accent";
        noteEl.textContent = `已改动 ${dirtyCount} 项，尚未保存`;
      } else if (draft.statusMsg) {
        noteEl.dataset.tone = draft.statusTone || "neutral";
        noteEl.textContent = draft.statusMsg;
      } else {
        noteEl.dataset.tone = "neutral";
        noteEl.textContent = "仅包含安全运行参数，修改后点击保存立即生效。";
      }
    }
    if (saveBtn) {
      saveBtn.disabled = draft.saving || draft.revisionConflict || dirtyCount === 0 || hasErrors;
      saveBtn.textContent = draft.saving ? "保存中…" : "保存设置";
    }
    if (resetBtn) {
      resetBtn.disabled = draft.saving || dirtyCount === 0;
    }
    if (reloadBtn) {
      reloadBtn.hidden = !draft.revisionConflict;
      reloadBtn.disabled = draft.saving;
    }
  }

  function applyFieldDraftChange(card, panel, field, rawValue, fieldNode) {
    const draft = getOrInitDraft(panel, { resetIfClean: false });
    const check = validateField(field, rawValue);
    draft.values[field.key] = check.ok ? check.value : rawValue;
    if (!check.ok) {
      draft.fieldErrors[field.key] = check.error;
    } else {
      delete draft.fieldErrors[field.key];
    }
    const baseValue = panel.values[field.key];
    const isDirty = !check.ok || !valuesEqual(draft.values[field.key], baseValue, field.type);
    if (isDirty) draft.dirtyKeys.add(field.key);
    else draft.dirtyKeys.delete(field.key);
    draft.statusMsg = "";

    if (fieldNode) {
      fieldNode.classList.toggle("is-changed", isDirty);
      fieldNode.classList.toggle("is-invalid", !check.ok);
      const errNode = fieldNode.querySelector("[data-cep-field-error]");
      if (errNode) {
        errNode.textContent = check.ok ? "" : check.error;
        errNode.hidden = check.ok;
      }
      if (field.type === "bool") {
        fieldNode.setAttribute("aria-checked", String(Boolean(draft.values[field.key])));
      }
    }
    updateFormFooterDom(card, panel, draft);
  }

  async function savePanelSettings(card, panel, options) {
    const requester = resolveApi(options);
    const draft = getOrInitDraft(panel, { resetIfClean: false });
    if (!requester || draft.saving || draft.dirtyKeys.size === 0) return;

    const changes = {};
    for (const field of panel.schema) {
      if (!draft.dirtyKeys.has(field.key) || field.type === "text_readonly") continue;
      const check = validateField(field, draft.values[field.key]);
      if (!check.ok) {
        draft.fieldErrors[field.key] = check.error;
        updateFormFooterDom(card, panel, draft);
        return;
      }
      changes[field.key] = check.value;
    }
    if (!Object.keys(changes).length) return;

    draft.saving = true;
    updateFormFooterDom(card, panel, draft);
    try {
      const res = await requester("POST", "integration/panels/settings", {
        panel_id: panel.panel_id,
        revision: draft.baseRevision || panel.revision,
        changes,
      });
      const updatedRaw = res?.panel || (res?.panel_id ? res : null);
      if (updatedRaw) {
        const updated = upsertPanel(updatedRaw);
        if (updated) {
          draft.baseRevision = updated.revision;
          draft.values = { ...updated.values };
        }
      } else {
        await fetchPanels({ force: true, api: requester });
        const refreshed = snapshot.panels.find(p => p.panel_id === panel.panel_id);
        if (refreshed) {
          draft.baseRevision = refreshed.revision;
          draft.values = { ...refreshed.values };
        }
      }
      draft.dirtyKeys.clear();
      draft.fieldErrors = {};
      draft.saving = false;
      draft.revisionConflict = false;
      draft.statusMsg = res?.message || "配置已保存并热生效。";
      draft.statusTone = "ok";
      options?.onNotify?.(draft.statusMsg);
      renderAllMounted();
    } catch (err) {
      draft.saving = false;
      const code = String(err?.code || "");
      const isConflict = code === "panel_revision_conflict" || code.includes("conflict") || code.includes("revision");
      draft.revisionConflict = isConflict;
      draft.statusTone = isConflict ? "warn" : "risk";
      draft.statusMsg = isConflict
        ? "配置已在别处更新，草稿已保留；请点击「重新读取」后再核对保存。"
        : (err?.message || "保存设置未完成，草稿已保留。");
      updateFormFooterDom(card, panel, draft);
    }
  }

  async function executePanelAction(panel, action, options) {
    const requester = resolveApi(options);
    const draft = getOrInitDraft(panel, { resetIfClean: false });
    if (!requester || draft.actionBusy) return;
    draft.confirmActionId = "";
    draft.actionBusy = true;
    draft.activeActionId = action.id;
    draft.actionStatusMsg = "";
    renderAllMounted();
    try {
      const res = await requester("POST", "integration/panels/action", {
        panel_id: panel.panel_id,
        action_id: action.id,
      });
      draft.actionBusy = false;
      draft.activeActionId = "";
      const ok = res?.ok !== false;
      draft.actionStatusTone = ok ? "ok" : "warn";
      draft.actionStatusMsg = String(res?.message || (ok ? `${action.label}已完成。` : `${action.label}未完成。`));
      if (res?.panel) {
        upsertPanel(res.panel);
      } else {
        await fetchPanels({ force: true, api: requester });
      }
      options?.onNotify?.(draft.actionStatusMsg);
      renderAllMounted();
    } catch (err) {
      draft.actionBusy = false;
      draft.activeActionId = "";
      draft.actionStatusTone = "risk";
      draft.actionStatusMsg = err?.message || `${action.label}执行失败，请稍后重试。`;
      renderAllMounted();
    }
  }

  function triggerPrimaryJump(panel, options) {
    const route = SLOT_ROUTES[panel.slot];
    if (typeof options?.onNavigateSlot === "function") {
      options.onNavigateSlot(panel.slot, panel.panel_id, route);
      return;
    }
    if (typeof activeOptions?.onNavigateSlot === "function") {
      activeOptions.onNavigateSlot(panel.slot, panel.panel_id, route);
      return;
    }
    if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
      try {
        const detail = { slot: panel.slot, panelId: panel.panel_id, route };
        const ev = typeof CustomEvent === "function"
          ? new CustomEvent("companion:cep-navigate-slot", { detail })
          : Object.assign(new Event("companion:cep-navigate-slot"), { detail });
        window.dispatchEvent(ev);
      } catch {}
    }
  }

  function triggerConfigRoute(panel, triggerEl, options) {
    if (!panel.config_route) return;
    if (typeof options?.onOpenConfigRoute === "function") {
      options.onOpenConfigRoute(panel.config_route, panel, triggerEl);
      return;
    }
    if (typeof activeOptions?.onOpenConfigRoute === "function") {
      activeOptions.onOpenConfigRoute(panel.config_route, panel, triggerEl);
      return;
    }
    if (typeof window !== "undefined") {
      try {
        if (window.top && window.top !== window && window.top.location?.origin === window.location.origin) {
          window.top.location.hash = panel.config_route.startsWith("/#")
            ? panel.config_route.slice(1)
            : panel.config_route;
          return;
        }
      } catch {}
      if (panel.config_route.startsWith("/#") || panel.config_route.startsWith("#")) {
        window.location.hash = panel.config_route.startsWith("/#")
          ? panel.config_route.slice(1)
          : panel.config_route;
      }
    }
  }

  function buildPrimaryCard(panel, options) {
    const draft = getOrInitDraft(panel, { resetIfClean: false });
    const card = el("article", "cep-cap-card");
    card.dataset.cepPanel = panel.panel_id;
    card.dataset.cepSlotMode = "primary";
    card.dataset.cepSlotName = panel.slot;
    card.dataset.state = panel.state;
    card.setAttribute("aria-label", panel.title);

    // 1. Header
    const head = el("header", "cep-cap-head");
    const identity = el("div", "cep-cap-identity");
    const iconBox = el("span", "cep-cap-icon");
    iconBox.append(iconEl(panel.icon));
    const titleGroup = el("div", "cep-cap-title-group");
    const titleRow = el("div", "cep-cap-title-row");
    titleRow.append(el("h4", "cep-cap-title", panel.title));
    if (panel.version) {
      titleRow.append(el("span", "cep-cap-version", panel.version));
    }
    const statePill = el("span", "cep-cap-state");
    statePill.dataset.tone = STATE_TONES[panel.state] || "neutral";
    statePill.append(el("span", "cep-cap-dot"), document.createTextNode(panel.state_label));
    titleRow.append(statePill);
    titleGroup.append(titleRow);
    if (panel.subtitle) {
      titleGroup.append(el("p", "cep-cap-subtitle", panel.subtitle));
    }
    identity.append(iconBox, titleGroup);
    head.append(identity);

    if (panel.services.length || panel.config_route) {
      const headActions = el("div", "cep-cap-head-actions");
      for (const svc of panel.services) {
        headActions.append(buildServiceToggle(svc, panel, options));
      }
      if (panel.config_route) {
        const cfgBtn = el("button", "cep-cap-config-link");
        cfgBtn.type = "button";
        cfgBtn.dataset.cepConfigRoute = panel.config_route;
        cfgBtn.append(el("span", "", "前往完整配置"), iconEl("arrow-up-right"));
        cfgBtn.addEventListener("click", () => triggerConfigRoute(panel, cfgBtn, options));
        headActions.append(cfgBtn);
      }
      head.append(headActions);
    }
    card.append(head);

    // 2. Summary
    if (panel.summary && panel.summary !== panel.subtitle) {
      card.append(el("p", "cep-cap-summary", panel.summary));
    }

    // 3. Read-only Badges
    if (panel.badges.length) {
      const badgesRow = el("div", "cep-cap-badges");
      badgesRow.setAttribute("aria-label", "状态与安全态势");
      for (const b of panel.badges) {
        const badge = el("span", "cep-cap-badge", b.label);
        badge.dataset.tone = b.tone;
        badgesRow.append(badge);
      }
      card.append(badgesRow);
    }

    // 4. Warnings Banner
    if (panel.warnings.length) {
      const warnBox = el("div", "cep-cap-warnings");
      warnBox.setAttribute("role", "alert");
      for (const text of panel.warnings) {
        const item = el("div", "cep-cap-warning-item");
        item.append(iconEl("alert-triangle"), el("span", "", text));
        warnBox.append(item);
      }
      card.append(warnBox);
    }

    // 5. KPI Metrics Grid
    if (panel.metrics.length) {
      const grid = el("div", "cep-cap-metrics");
      grid.setAttribute("aria-label", "运行指标");
      for (const metric of panel.metrics) {
        const tile = el("div", "cep-cap-metric");
        tile.dataset.tone = metric.tone;
        tile.append(
          el("span", "cep-cap-metric-label", metric.label),
          el("strong", "cep-cap-metric-value", metric.value),
        );
        if (metric.detail) {
          tile.append(el("small", "cep-cap-metric-detail", metric.detail));
        }
        grid.append(tile);
      }
      card.append(grid);
    }

    // 6. Declarative Safe Settings Form
    if (panel.schema.length) {
      const settingsBox = el("section", "cep-cap-settings");
      settingsBox.setAttribute("aria-label", `${panel.title} 快捷运行设置`);
      const sHead = el("div", "cep-cap-settings-head");
      sHead.append(el("h5", "cep-cap-settings-title", "运行设置"));
      settingsBox.append(sHead);

      const fieldsGrid = el("div", "cep-cap-settings-grid");
      let hasEditable = false;
      for (const field of panel.schema) {
        const currentVal = Object.prototype.hasOwnProperty.call(draft.values, field.key)
          ? draft.values[field.key]
          : panel.values[field.key];
        const isDirty = draft.dirtyKeys.has(field.key);
        const fieldError = draft.fieldErrors[field.key] || "";

        if (field.type === "bool") {
          hasEditable = true;
          const sw = el("button", "cep-cap-field-switch");
          sw.type = "button";
          sw.setAttribute("role", "switch");
          sw.setAttribute("aria-checked", String(Boolean(currentVal)));
          sw.setAttribute("aria-label", field.label);
          sw.dataset.cepSetting = `${panel.panel_id}:${field.key}`;
          sw.dataset.cepFieldKey = field.key;
          sw.classList.toggle("is-changed", isDirty);
          sw.disabled = draft.saving;
          const copy = el("span", "cep-cap-field-copy");
          copy.append(el("span", "cep-cap-field-label", field.label));
          if (field.description) copy.append(el("span", "cep-cap-field-help", field.description));
          const track = el("span", "cep-cap-switch-track");
          track.setAttribute("aria-hidden", "true");
          sw.append(copy, track);
          sw.addEventListener("click", () => {
            if (draft.saving) return;
            const nextVal = !Boolean(draft.values[field.key]);
            applyFieldDraftChange(card, panel, field, nextVal, sw);
          });
          fieldsGrid.append(sw);
          continue;
        }

        const fieldWrap = el("div", "cep-cap-field");
        fieldWrap.dataset.cepSetting = `${panel.panel_id}:${field.key}`;
        fieldWrap.dataset.cepFieldKey = field.key;
        fieldWrap.classList.toggle("is-changed", isDirty);
        fieldWrap.classList.toggle("is-invalid", Boolean(fieldError));

        const inputId = `cep-field-${panel.panel_id.replace(/[^a-zA-Z0-9_-]/g, "-")}-${field.key.replace(/[^a-zA-Z0-9_-]/g, "-")}`;
        const copy = el("div", "cep-cap-field-copy");
        const labelEl = el("label", "cep-cap-field-label", field.label);
        if (field.type !== "text_readonly") labelEl.htmlFor = inputId;
        copy.append(labelEl);
        if (field.description) copy.append(el("span", "cep-cap-field-help", field.description));
        fieldWrap.append(copy);

        if (field.type === "text_readonly") {
          fieldWrap.append(el("div", "cep-cap-readonly", currentVal === undefined || currentVal === null || currentVal === "" ? "—" : String(currentVal)));
        } else if (field.type === "select") {
          hasEditable = true;
          const select = el("select", "cep-cap-select");
          select.id = inputId;
          select.disabled = draft.saving;
          for (const opt of field.options) {
            const optionEl = document.createElement("option");
            optionEl.value = opt.value;
            optionEl.textContent = opt.label;
            if (String(currentVal ?? "") === opt.value) optionEl.selected = true;
            select.append(optionEl);
          }
          select.addEventListener("change", () => {
            applyFieldDraftChange(card, panel, field, select.value, fieldWrap);
          });
          fieldWrap.append(select);
          if (typeof window !== "undefined" && typeof window.CompanionEntityPicker?.enhanceSelect === "function") {
            window.CompanionEntityPicker.enhanceSelect(select, {
              block: true,
              title: field.label || "选择选项",
              subtitle: field.description || "",
            });
          }
        } else {
          hasEditable = true;
          const inputWrap = el("div", "cep-cap-input-wrap");
          const input = el("input", "cep-cap-input");
          input.id = inputId;
          input.type = "number";
          if (field.min !== null) input.min = String(field.min);
          if (field.max !== null) input.max = String(field.max);
          input.step = field.step !== null ? String(field.step) : (field.type === "int" ? "1" : "any");
          input.value = currentVal === undefined || currentVal === null ? "" : String(currentVal);
          input.disabled = draft.saving;
          input.addEventListener("input", () => {
            applyFieldDraftChange(card, panel, field, input.value, fieldWrap);
          });
          inputWrap.append(input);
          if (field.unit) inputWrap.append(el("span", "cep-cap-unit", field.unit));
          fieldWrap.append(inputWrap);
        }

        const errEl = el("span", "cep-cap-field-error", fieldError);
        errEl.dataset.cepFieldError = "";
        errEl.setAttribute("role", "alert");
        errEl.hidden = !fieldError;
        fieldWrap.append(errEl);
        fieldsGrid.append(fieldWrap);
      }
      settingsBox.append(fieldsGrid);

      if (hasEditable) {
        const footer = el("div", "cep-cap-form-footer");
        const note = el("span", "cep-cap-form-note");
        note.dataset.cepFormNote = "";
        note.setAttribute("role", "status");
        note.setAttribute("aria-live", "polite");

        const formActions = el("div", "cep-cap-form-actions");
        const reloadBtn = el("button", "cep-cap-form-btn", "重新读取");
        reloadBtn.type = "button";
        reloadBtn.dataset.cepFormReload = "";
        reloadBtn.hidden = !draft.revisionConflict;
        reloadBtn.addEventListener("click", () => {
          draft.dirtyKeys.clear();
          draft.fieldErrors = {};
          draft.revisionConflict = false;
          draft.statusMsg = "";
          void refresh(options);
        });

        const resetBtn = el("button", "cep-cap-form-btn", "还原");
        resetBtn.type = "button";
        resetBtn.dataset.cepFormReset = "";
        resetBtn.addEventListener("click", () => {
          draft.values = { ...panel.values };
          draft.dirtyKeys.clear();
          draft.fieldErrors = {};
          draft.revisionConflict = false;
          draft.statusMsg = "";
          renderAllMounted();
        });

        const saveBtn = el("button", "cep-cap-form-btn cep-cap-form-btn--primary", "保存设置");
        saveBtn.type = "button";
        saveBtn.dataset.cepFormSave = "";
        saveBtn.addEventListener("click", () => {
          void savePanelSettings(card, panel, options);
        });

        formActions.append(reloadBtn, resetBtn, saveBtn);
        footer.append(note, formActions);
        settingsBox.append(footer);
      }
      card.append(settingsBox);
      if (hasEditable) updateFormFooterDom(card, panel, draft);
    }

    // 7. Safe Actions Bar + Inline Confirmation Dialog
    if (panel.actions.length) {
      const actionsWrap = el("div", "cep-cap-actions-wrap");
      const actionsBar = el("div", "cep-cap-actions");
      for (const action of panel.actions) {
        const isRunning = draft.actionBusy && draft.activeActionId === action.id;
        const btn = el("button", "cep-cap-action-btn");
        btn.type = "button";
        btn.dataset.cepActionId = action.id;
        btn.dataset.tone = action.tone;
        btn.disabled = draft.actionBusy || draft.saving;
        if (isRunning) {
          btn.append(el("span", "cep-cap-spinner"), el("span", "", "执行中…"));
        } else {
          if (action.icon) btn.append(iconEl(action.icon));
          btn.append(el("span", "", action.label));
        }
        btn.addEventListener("click", () => {
          if (draft.actionBusy) return;
          if (action.confirm) {
            draft.confirmActionId = action.id;
            renderAllMounted();
            const targetPanelId = panel.panel_id;
            if (typeof requestAnimationFrame === "function") {
              requestAnimationFrame(() => {
                const selector = `[data-cep-panel="${typeof CSS !== "undefined" && typeof CSS.escape === "function" ? CSS.escape(targetPanelId) : targetPanelId}"] .cep-cap-confirm`;
                const confirmBox = document.querySelector?.(selector) || document.querySelector?.(".cep-cap-confirm");
                if (!confirmBox) return;
                const reduced = document.documentElement?.dataset?.motion === "off"
                  || document.body?.classList?.contains?.("reduce-motion")
                  || Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
                confirmBox.scrollIntoView?.({ behavior: reduced ? "auto" : "smooth", block: "nearest" });
                const focusTarget = confirmBox.querySelector?.("[data-cep-confirm-cancel], button");
                focusTarget?.focus?.({ preventScroll: true });
              });
            }
            return;
          }
          void executePanelAction(panel, action, options);
        });
        actionsBar.append(btn);
      }
      actionsWrap.append(actionsBar);

      if (draft.confirmActionId) {
        const pendingAction = panel.actions.find(a => a.id === draft.confirmActionId);
        if (pendingAction) {
          const confirmBox = el("div", "cep-cap-confirm");
          confirmBox.setAttribute("role", "alertdialog");
          confirmBox.setAttribute("aria-label", `确认执行 ${pendingAction.label}`);
          confirmBox.append(el("p", "cep-cap-confirm-text", pendingAction.confirm));
          const cActions = el("div", "cep-cap-confirm-actions");
          const cancelBtn = el("button", "cep-cap-form-btn", "取消");
          cancelBtn.type = "button";
          cancelBtn.dataset.cepConfirmCancel = "";
          cancelBtn.addEventListener("click", () => {
            draft.confirmActionId = "";
            renderAllMounted();
          });
          const okBtn = el("button", "cep-cap-action-btn", `确认${pendingAction.label}`);
          okBtn.type = "button";
          okBtn.dataset.tone = pendingAction.tone === "risk" ? "risk" : "warn";
          okBtn.dataset.cepConfirmAccept = pendingAction.id;
          okBtn.addEventListener("click", () => {
            void executePanelAction(panel, pendingAction, options);
          });
          cActions.append(cancelBtn, okBtn);
          confirmBox.append(cActions);
          actionsWrap.append(confirmBox);
        }
      }
      card.append(actionsWrap);
    }

    // 8. Inline Action / Service Status Banner
    if (draft.actionStatusMsg) {
      const statusEl = el("div", "cep-cap-status", draft.actionStatusMsg);
      statusEl.setAttribute("role", "status");
      statusEl.setAttribute("aria-live", "polite");
      statusEl.dataset.tone = draft.actionStatusTone || "neutral";
      card.append(statusEl);
    }

    return card;
  }

  function buildSecondaryStrip(panel, slotName, options) {
    const strip = el("aside", "cep-cap-strip");
    strip.dataset.cepPanel = panel.panel_id;
    strip.dataset.cepSlotMode = "secondary";
    strip.dataset.cepSlotName = slotName;
    strip.dataset.state = panel.state;
    strip.setAttribute("aria-label", `${panel.title} 联动状态`);

    const main = el("div", "cep-cap-strip-main");
    const iconBox = el("span", "cep-cap-strip-icon");
    iconBox.append(iconEl(panel.icon));

    const copy = el("div", "cep-cap-strip-copy");
    const head = el("div", "cep-cap-strip-head");
    head.append(el("strong", "cep-cap-strip-title", panel.title));
    const statePill = el("span", "cep-cap-state");
    statePill.dataset.tone = STATE_TONES[panel.state] || "neutral";
    statePill.append(el("span", "cep-cap-dot"), document.createTextNode(panel.state_label));
    head.append(statePill);
    copy.append(head);

    const line = panel.summary || panel.subtitle;
    if (line) {
      copy.append(el("span", "cep-cap-strip-summary", line));
    }
    main.append(iconBox, copy);
    strip.append(main);

    const actions = el("div", "cep-cap-strip-actions");
    if (panel.services.length) {
      actions.append(buildServiceToggle(panel.services[0], panel, options));
    }
    const jumpBtn = el("button", "cep-cap-jump-btn");
    jumpBtn.type = "button";
    jumpBtn.dataset.cepJumpSlot = panel.slot;
    jumpBtn.dataset.cepJumpPanel = panel.panel_id;
    jumpBtn.append(el("span", "", "前往查看"), iconEl("arrow-up-right"));
    jumpBtn.addEventListener("click", () => triggerPrimaryJump(panel, options));
    actions.append(jumpBtn);
    strip.append(actions);

    return strip;
  }

  function renderSlotNode(node, options) {
    if (!node || !node.isConnected) return;
    const slot = String(node.dataset?.cepSlot || node.getAttribute?.("data-cep-slot") || "").trim();
    if (!ALLOWED_SLOTS.has(slot)) {
      node.hidden = true;
      node.replaceChildren();
      return;
    }
    const entries = panelsForSlot(slot);
    if (!entries.length) {
      node.hidden = true;
      node.replaceChildren();
      return;
    }
    const forceCompact = node.dataset?.cepCompact === "1" || node.getAttribute?.("data-cep-compact") === "1";
    const stack = el("div", "cep-cap-stack");
    for (const { panel, mode } of entries) {
      if (forceCompact || mode === "secondary") {
        stack.append(buildSecondaryStrip(panel, slot, options));
      } else {
        stack.append(buildPrimaryCard(panel, options));
      }
    }
    node.hidden = false;
    node.replaceChildren(stack);
    hydrateIcons(node);
  }

  function renderContainer(container, options = activeOptions) {
    if (!container || !container.isConnected) return;
    const slots = container.matches?.("[data-cep-slot]")
      ? [container]
      : [...(container.querySelectorAll?.("[data-cep-slot]") || [])];
    for (const slotNode of slots) {
      renderSlotNode(slotNode, options);
    }
  }

  function renderAllMounted() {
    for (const container of [...mountedContainers]) {
      if (!container || !container.isConnected) {
        mountedContainers.delete(container);
        continue;
      }
      renderContainer(container, activeOptions);
    }
  }

  async function mountIn(container, options = {}) {
    if (!container) return;
    if (options && Object.keys(options).length) {
      activeOptions = { ...activeOptions, ...options };
    }
    const slots = container.matches?.("[data-cep-slot]")
      ? [container]
      : [...(container.querySelectorAll?.("[data-cep-slot]") || [])];
    if (!slots.length) return;
    mountedContainers.add(container);
    if (snapshot.loaded) {
      renderContainer(container, activeOptions);
    }
    await fetchPanels({ force: Boolean(options.force), api: options.api });
    renderContainer(container, activeOptions);
  }

  function hydrate(container, options = {}) {
    return mountIn(container, options);
  }

  function unmount(container) {
    if (container) {
      mountedContainers.delete(container);
    } else {
      mountedContainers.clear();
    }
  }

  async function refresh(options = {}) {
    if (options && Object.keys(options).length) {
      activeOptions = { ...activeOptions, ...options };
    }
    await fetchPanels({ force: true, api: options.api });
    renderAllMounted();
    return snapshot;
  }

  async function warmSearch(options = {}) {
    if (snapshot.loaded || endpointUnsupported) return snapshot;
    return fetchPanels({ force: false, api: options.api });
  }

  function searchEntries() {
    if (!snapshot.panels.length) return [];
    const entries = [];
    for (const panel of snapshot.panels) {
      const route = SLOT_ROUTES[panel.slot];
      if (!route) continue;
      const panelSelector = `[data-cep-panel="${panel.panel_id}"]`;
      entries.push({
        group: "cep.panels",
        groupTitle: "能力面板",
        section: panel.slot,
        sectionTitle: route.label,
        field: panel.panel_id,
        path: `cep.panel.${panel.panel_id}`,
        label: panel.title,
        help: panel.subtitle || panel.summary || route.label,
        aliases: [
          panel.panel_id,
          panel.plugin_id,
          route.label,
          ...panel.badges.map(b => b.label),
          ...panel.service_types.map(serviceTypeLabel),
        ].filter(Boolean),
        location: {
          next: route.next,
          tab: route.tab,
          ...(route.understandingTab ? { understandingTab: route.understandingTab } : {}),
          ...(route.modelsTab ? { modelsTab: route.modelsTab } : {}),
          root: route.root,
          selector: panelSelector,
        },
      });
      for (const field of panel.schema) {
        if (field.type === "text_readonly") continue;
        entries.push({
          group: "cep.panels",
          groupTitle: `能力面板 · ${panel.title}`,
          section: panel.panel_id,
          sectionTitle: panel.title,
          field: `${panel.panel_id}.${field.key}`,
          path: `cep.panel.${panel.panel_id}.${field.key}`,
          label: field.label,
          help: field.description || `${panel.title} · ${route.label}`,
          aliases: [panel.title, field.key, panel.panel_id, route.label].filter(Boolean),
          location: {
            next: route.next,
            tab: route.tab,
            ...(route.understandingTab ? { understandingTab: route.understandingTab } : {}),
            ...(route.modelsTab ? { modelsTab: route.modelsTab } : {}),
            root: route.root,
            selector: `[data-cep-setting="${panel.panel_id}:${field.key}"]`,
          },
        });
      }
    }
    return entries;
  }

  function syncServicesFromExternal(services) {
    if (!Array.isArray(services)) return;
    for (const raw of services) {
      mergeServiceRecord(raw, { emit: false });
    }
    renderAllMounted();
  }

  function resetForTest() {
    snapshot = { panels: [], services: [], loaded: false, fetchedAt: 0 };
    endpointUnsupported = false;
    inFlightFetch = null;
    activeOptions = {};
    mountedContainers.clear();
    drafts.clear();
    syncDynamicVoiceTab();
    notifySearchRegistry();
  }

  if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
    window.addEventListener("companion:cep-services-updated", event => {
      const list = event?.detail?.services;
      if (Array.isArray(list)) {
        syncServicesFromExternal(list);
      }
    });
  }

  const apiExport = Object.freeze({
    ALLOWED_SLOTS,
    SLOT_ROUTES,
    serviceTypeLabel,
    mountIn,
    hydrate,
    unmount,
    refresh,
    warmSearch,
    searchEntries,
    panelsForSlot,
    getSnapshot: () => ({
      loaded: snapshot.loaded,
      panels: snapshot.panels.map(p => ({ ...p })),
      services: snapshot.services.map(s => ({ ...s })),
    }),
    getPanels: () => snapshot.panels.map(p => ({ ...p })),
    getServices: () => snapshot.services.map(s => ({ ...s })),
    _resetForTest: resetForTest,
  });

  if (typeof window !== "undefined") {
    window.CompanionCepCapabilitySlots = apiExport;
    window.CompanionSearchRegistry?.register?.("module.cepCapabilitySlots", searchEntries);
  }
})();
