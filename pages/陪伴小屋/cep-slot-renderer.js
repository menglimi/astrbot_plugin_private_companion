/* CEP v2.5 Declarative Multi-Slot Settings Renderer & Honest Extension Diagnostics.
 * 100% protocol-driven: ZERO hardcoded plugin IDs, ZERO ghost settings when empty,
 * graceful 404/501 degradation on pre-v2.5 hosts, optimistic patch + clean rollback,
 * and honest ready / needs_authorization / error / incompatible diagnostics surfacing. */
"use strict";
(() => {
  const ROUTES = Object.freeze({
    manifest: "cep/manifest",
    contributions: "cep/contributions",
    patch: "cep/contributions/patch",
    diagnostics: "cep/diagnostics",
  });

  const PATCH_SCHEMA_VERSION = "cep.contribution_patch.v2.5";

  const ALLOWED_SLOTS = Object.freeze([
    "laya_center",
    "smart_upgrade",
    "performance_tuning",
    "maintenance",
    "cottage_furniture",
  ]);
  const ALLOWED_SLOT_SET = new Set(ALLOWED_SLOTS);

  const ALLOWED_FIELD_TYPES = new Set(["bool", "enum", "select", "number", "text", "tags"]);
  const FORBIDDEN_KEY_TOKENS = new Set([
    "apikey",
    "secret",
    "password",
    "passwd",
    "pwd",
    "authtoken",
    "accesstoken",
    "refreshtoken",
    "sessiontoken",
    "apitoken",
    "bearertoken",
    "bottoken",
    "oauthtoken",
    "csrftoken",
    "edittoken",
    "extensiontoken",
    "secrettoken",
    "tokensecret",
    "cookie",
    "cookies",
    "credential",
    "credentials",
    "cred",
    "creds",
    "privatekey",
    "accesskey",
    "key",
    "keys",
    "authheader",
    "bearer",
    "auth",
    "authorization",
    "cert",
    "pem",
    "path",
    "paths",
    "dir",
    "dirs",
    "proxy",
    "whitelist",
    "shell",
    "eval",
    "evaluate",
    "exec",
    "upload",
  ]);
  const FORBIDDEN_KEY_SUBSTRINGS = Object.freeze([
    "apikey",
    "api_key",
    "secret",
    "password",
    "passwd",
    "auth_token",
    "access_token",
    "refresh_token",
    "session_token",
    "api_token",
    "bearer_token",
    "bot_token",
    "oauth_token",
    "csrf_token",
    "edit_token",
    "extension_token",
    "secret_token",
    "token_secret",
    "private_key",
    "access_key",
    "auth_header",
    "bearer",
    "cookie",
    "credential",
    "proxy",
    "whitelist",
    "allowed_users",
    "binary_path",
    "executable_path",
    "admin_only",
    "enable_eval",
    "enable_evaluate",
    "enable_upload",
    "block_private_network",
    "shell_cmd",
  ]);
  const ALLOWED_TOKEN_METRIC_KEYS = new Set([
    "token_budget",
    "max_token",
    "max_tokens",
    "prompt_tokens",
    "completion_tokens",
    "cache_tokens",
    "input_tokens",
    "output_tokens",
    "context_tokens",
    "token_limit",
    "token_count",
  ]);
  const ALLOWED_TOKEN_METRIC_SUFFIXES = new Set(["budget", "limit", "count"]);
  const SAFE_ICON_RE = /^[a-z][a-z0-9-]{0,31}$/;

  function isForbiddenFieldKey(key) {
    if (typeof key !== "string" || !key.trim()) return true;
    const expanded = key.trim().replace(/([a-z0-9])([A-Z])/g, "$1_$2").toLowerCase();
    for (const sub of FORBIDDEN_KEY_SUBSTRINGS) {
      if (expanded.includes(sub)) return true;
    }
    const compact = expanded.replace(/[^a-z0-9]+/g, "");
    if (compact === "token" || FORBIDDEN_KEY_TOKENS.has(compact)) return true;
    const tokens = expanded.split(/[^a-z0-9]+/).filter(Boolean);
    if (tokens.some(tok => FORBIDDEN_KEY_TOKENS.has(tok))) return true;
    if (tokens.includes("token") || tokens.includes("tokens")) {
      const normalized = tokens.join("_");
      if (ALLOWED_TOKEN_METRIC_KEYS.has(normalized)) return false;
      if (ALLOWED_TOKEN_METRIC_SUFFIXES.has(tokens[tokens.length - 1])) return false;
      if (tokens.length >= 2 && tokens[tokens.length - 2] === "max" && (tokens[tokens.length - 1] === "token" || tokens[tokens.length - 1] === "tokens")) {
        return false;
      }
      return true;
    }
    return false;
  }

  function escapeAttrValue(value) {
    const raw = String(value ?? "");
    if (typeof CSS !== "undefined" && typeof CSS.escape === "function") {
      return CSS.escape(raw);
    }
    return raw.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
  }

  const SLOT_META = Object.freeze({
    laya_center: Object.freeze({
      eyebrow: "CEP v2.5 · 扩展决策联动",
      title: "已安装扩展的 Laya 语义决策",
      subtitle: "以下开关由当前已安装的扩展动态声明，改动后实时同步回对应扩展；未安装扩展时自动隐藏。",
      icon: "sparkles",
    }),
    smart_upgrade: Object.freeze({
      eyebrow: "CEP v2.5 · 扩展体验升级",
      title: "已安装扩展的聊天与陪伴升级",
      subtitle: "仅展示已安装扩展提供的聊天与陪伴体验增强项，按需调整即可实时生效。",
      icon: "wand-sparkles",
    }),
    performance_tuning: Object.freeze({
      eyebrow: "CEP v2.5 · 扩展性能微调",
      title: "已安装扩展的性能与资源调优",
      subtitle: "由已安装扩展声明的并发、缓存与延迟预算微调项，保存后即时同步。",
      icon: "sliders-horizontal",
    }),
    maintenance: Object.freeze({
      eyebrow: "CEP v2.5 · 扩展运维诊断",
      title: "已安装扩展的诊断与维护选项",
      subtitle: "由已安装扩展声明的运行诊断、缓存排查与维护控制项。",
      icon: "wrench",
    }),
    cottage_furniture: Object.freeze({
      eyebrow: "CEP v2.5 · 扩展场景能力",
      title: "已安装扩展的小屋场景交互",
      subtitle: "由已安装扩展声明的小屋家具与环境联动项。",
      icon: "home",
    }),
  });

  const CAPABILITY_LABELS = Object.freeze({
    "decision.infer": "统一 Laya 决策代理",
    "media.vision.read": "读取共享视觉摘要缓存",
    "media.vision.write": "写入共享视觉摘要缓存",
    "media.image.generate": "委托小屋生图",
    "activity.interaction": "互动活动事件总线",
    "role_identity.read": "角色公开资料与头像",
    "role_context.read": "生活、日程与实况天气",
    "external_state.write": "同步地图位置足迹",
    "external_state.read": "读取场景位置摘要",
    "room_state.sync": "双向同步室内房间",
    "role_activities.read": "读取角色活动进度",
    "scene_chat.reply": "回应地图随聊",
    "scene_chat.deliver": "把随聊发到真实私聊",
    "media_moment.submit": "分享媒体动态",
    "proactive.signal": "提交主动联系素材",
    "proactive.ability": "注册主动互动能力",
    "afterglow.record": "记录互动余温",
    "activity_lease.manage": "管理活动状态租约",
    "memory.sync": "同步长期记忆",
    "memory.propose": "提交记忆候选",
    "album.write": "保存到小屋相册",
    "device_context.read": "读取手机定位与设备近况",
    "image.generate": "委托小屋生图",
    "artifacts.read": "读取生成作品原图",
  });

  const DIAG_STATUS_ORDER = Object.freeze({
    incompatible: 0,
    error: 1,
    needs_authorization: 2,
    ready: 3,
  });

  const DIAG_STATUS_META = Object.freeze({
    ready: Object.freeze({ label: "已就绪", tone: "ok", fallbackMsg: "协议握手与能力授权均正常" }),
    needs_authorization: Object.freeze({ label: "待授权", tone: "warn", fallbackMsg: "仍有扩展能力尚未在此窗口授权" }),
    error: Object.freeze({ label: "运行异常", tone: "risk", fallbackMsg: "扩展联动调用失败，请检查日志与配置" }),
    incompatible: Object.freeze({ label: "协议不兼容", tone: "risk", fallbackMsg: "扩展接口签名或协议版本与当前小屋不兼容" }),
  });

  const CACHE_TTL_MS = 2500;
  const NUMBER_DEBOUNCE_MS = 360;
  const TEXT_DEBOUNCE_MS = 450;

  let cacheEpoch = 0;
  let diagEpoch = 0;
  const slotEpochs = new Map(); // slot -> number
  function createCacheStore() {
    return {
      epoch: cacheEpoch,
      diagEpoch,
      slotEpochs: new Map(slotEpochs),
      slotCache: new Map(), // slot -> { items: [], fetchedAt, unsupported }
      slotInFlight: new Map(), // slot -> Promise
      slotReqSeq: 0,
      slotLatestReq: new Map(), // slot -> number
      slotMutationGen: new Map(), // slot -> number
      diagCache: new Map(), // key -> { data, fetchedAt }
      diagInFlight: new Map(), // key -> Promise
      diagReqSeq: 0,
      diagLatestReq: new Map(), // key -> number
      hydratedSlots: new Set(), // slots already painted once in this session (suppress re-mount flash)
      diagUnsupported: false,
    };
  }
  function syncStoreEpochs(store) {
    if (store.diagEpoch !== diagEpoch) {
      store.diagCache.clear();
      store.diagInFlight.clear();
      store.diagLatestReq.clear();
      store.diagUnsupported = false;
      store.diagEpoch = diagEpoch;
    }
    for (const [slotName, expected] of slotEpochs.entries()) {
      if ((store.slotEpochs.get(slotName) || 0) !== expected) {
        store.slotCache.delete(slotName);
        store.slotInFlight.delete(slotName);
        store.slotLatestReq.delete(slotName);
        store.slotEpochs.set(slotName, expected);
      }
    }
    return store;
  }
  let globalCacheStore = createCacheStore();
  const apiCacheStores = typeof WeakMap === "function" ? new WeakMap() : null;

  function resolveCacheStore(options) {
    const customApi = typeof options?.api === "function" ? options.api : null;
    if (customApi && apiCacheStores) {
      let store = apiCacheStores.get(customApi);
      if (!store || store.epoch !== cacheEpoch) {
        store = createCacheStore();
        apiCacheStores.set(customApi, store);
      }
      return syncStoreEpochs(store);
    }
    if (globalCacheStore.epoch !== cacheEpoch) {
      globalCacheStore = createCacheStore();
    }
    return syncStoreEpochs(globalCacheStore);
  }

  function diagCacheKey(extensionId, validTarget) {
    return JSON.stringify([
      extensionId || "*",
      validTarget?.bot_id || "",
      validTarget?.target_id || "",
      validTarget?.role_id || "",
    ]);
  }

  const hostStates = new WeakMap(); // host -> { mountId, host, slot, abort, timers: Map, seq: Map, savingKeys: Set, errors: Map, statusText: Map, options, sourceCacheItems, items }
  const activeSlotHosts = new Set(); // live mounted slot host elements for cross-host value sync
  const idleWatchers = new Set(); // { container, onActivitySettle, cleanup }
  const diagStates = new WeakMap(); // host -> { abort, options, data }
  let nextMountId = 0;

  const NON_WINDOW_AUTH_CODES = new Set([
    "host_account_grant_required",
    "extension_credential_required",
    "extension_credential_mismatch",
  ]);
  function isNonWindowAuthCode(code) {
    return NON_WINDOW_AUTH_CODES.has(String(code || "").trim());
  }

  function scheduleIdleFrame(fn) {
    if (typeof requestAnimationFrame === "function") {
      return { type: "raf", id: requestAnimationFrame(fn) };
    }
    const id = setTimeout(fn, 0);
    id?.unref?.();
    return { type: "timeout", id };
  }

  function cancelIdleFrame(handle) {
    if (!handle) return;
    if (handle.type === "raf" && typeof cancelAnimationFrame === "function") {
      cancelAnimationFrame(handle.id);
    } else if (handle.type === "timeout") {
      clearTimeout(handle.id);
    }
  }

  function findSlotHosts(container) {
    if (!container) return [];
    const out = [];
    if (typeof container.matches === "function" && container.matches("[data-cep-contrib-slot]")) {
      out.push(container);
    }
    if (typeof container.querySelectorAll === "function") {
      for (const el of container.querySelectorAll("[data-cep-contrib-slot]")) {
        if (el && !out.includes(el)) out.push(el);
      }
    }
    return out;
  }

  function isSingleSlotBusy(slotHost) {
    if (!slotHost || slotHost.isConnected === false) return false;
    const hasFocus = Boolean(
      slotHost.querySelector?.(":focus")
      || (typeof document !== "undefined" && document.activeElement && slotHost.contains?.(document.activeElement))
    );
    if (hasFocus) return true;
    const state = hostStates.get(slotHost);
    if (!state || state.abort?.signal?.aborted) return false;
    return Boolean((state.inFlight && state.inFlight.size > 0) || (state.timers && state.timers.size > 0));
  }

  function isSlotBusy(container) {
    return findSlotHosts(container).some(isSingleSlotBusy);
  }

  function notifyIdleWatchers() {
    for (const entry of Array.from(idleWatchers)) {
      entry.onActivitySettle();
    }
  }

  function whenSlotIdle(container, cb) {
    if (!container || typeof cb !== "function") return () => {};
    let active = true;
    let frameHandle = null;

    const cleanup = () => {
      if (!active) return;
      active = false;
      cancelIdleFrame(frameHandle);
      frameHandle = null;
      idleWatchers.delete(entry);
      try {
        container.removeEventListener?.("focusout", onActivitySettle, true);
        container.removeEventListener?.("blur", onActivitySettle, true);
      } catch {}
    };

    const checkNow = () => {
      frameHandle = null;
      if (!active) return;
      if (container.isConnected === false) {
        cleanup();
        return;
      }
      if (isSlotBusy(container)) return;
      cleanup();
      try { cb(); } catch {}
    };

    const onActivitySettle = () => {
      if (!active || frameHandle) return;
      frameHandle = scheduleIdleFrame(checkNow);
    };

    const entry = { container, onActivitySettle, cleanup };
    idleWatchers.add(entry);
    try {
      container.addEventListener?.("focusout", onActivitySettle, true);
      container.addEventListener?.("blur", onActivitySettle, true);
    } catch {}
    if (!isSlotBusy(container)) {
      onActivitySettle();
    }
    return cleanup;
  }

  function cloneFieldRawValue(val) {
    return Array.isArray(val) ? [...val] : val;
  }

  function cloneContributionValues(values) {
    const out = {};
    if (values && typeof values === "object") {
      for (const [key, val] of Object.entries(values)) {
        out[key] = cloneFieldRawValue(val);
      }
    }
    return out;
  }

  function cloneContributionItems(items) {
    if (!Array.isArray(items)) return [];
    return items.map(item => ({
      ...item,
      values: cloneContributionValues(item.values),
    }));
  }

  function safeIcon(icon, fallback = "puzzle") {
    const clean = typeof icon === "string" ? icon.trim().toLowerCase() : "";
    return SAFE_ICON_RE.test(clean) ? clean : fallback;
  }

  function capabilityLabel(cap) {
    const key = String(cap || "").trim();
    return CAPABILITY_LABELS[key] || key || "未知能力";
  }

  function createEl(tag, className, textContent) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (textContent !== undefined && textContent !== null && textContent !== "") {
      node.textContent = String(textContent);
    }
    return node;
  }

  function hydrateIcons(scope) {
    if (typeof window === "undefined" || typeof window.lucide?.createIcons !== "function" || !scope?.querySelectorAll) {
      return;
    }
    const nodes = Array.from(scope.querySelectorAll("[data-lucide]:not(svg)"));
    if (!nodes.length) return;
    try {
      window.lucide.createIcons({
        nodes,
        root: { querySelectorAll: sel => (sel === "[data-lucide]" ? nodes : []) },
        attrs: { "aria-hidden": "true" },
      });
    } catch {
      /* Ignore synthetic DOM environments without full Lucide SVG support. */
    }
  }

  function emitToast(message, options) {
    const text = String(message || "").trim();
    if (!text) return;
    if (typeof options?.onToast === "function") {
      try {
        if (options.onToast(text) !== false) return;
      } catch {}
    }
    if (typeof window !== "undefined" && typeof window.CompanionToast === "function") {
      try { window.CompanionToast(text); return; } catch {}
    }
    if (typeof window !== "undefined" && typeof window.toast === "function") {
      try { window.toast(text); return; } catch {}
    }
    if (typeof document !== "undefined") {
      const toastEl = document.getElementById?.("toast");
      if (toastEl) {
        toastEl.textContent = text;
        toastEl.classList?.add?.("show");
      }
    }
  }

  function dispatchCustomEvent(name, detail) {
    if (typeof window === "undefined" || typeof window.dispatchEvent !== "function") return;
    try {
      const ev = typeof CustomEvent === "function"
        ? new CustomEvent(name, { detail })
        : Object.assign(new Event(name), { detail });
      window.dispatchEvent(ev);
    } catch {
      /* Ignore synthetic environments. */
    }
  }

  function resolveRequester(options) {
    if (typeof options?.api === "function") return options.api;
    if (typeof window !== "undefined") {
      const product = window.CompanionProduct;
      if (product && typeof product.request === "function") {
        if (typeof product.hosted !== "function" || product.hosted()) {
          return (method, route, payload, reqOpts) => product.request(method, route, payload, reqOpts);
        }
      }
      const bridge = window.AstrBotPluginPage;
      if (bridge && typeof bridge.apiGet === "function" && typeof bridge.apiPost === "function") {
        return async (method, route, payload) => {
          let timer;
          try {
            const call = String(method || "GET").toUpperCase() === "GET"
              ? (payload && Object.keys(payload).length ? bridge.apiGet(route, payload) : bridge.apiGet(route))
              : bridge.apiPost(route, payload);
            return await Promise.race([
              call,
              new Promise((_, reject) => {
                timer = setTimeout(() => reject(Object.assign(new Error("请求超时，请稍后重试。"), { code: "bridge_timeout" })), 15000);
                timer?.unref?.();
              }),
            ]);
          } finally {
            clearTimeout(timer);
          }
        };
      }
    }
    return null;
  }

  function isTransientBridgeError(err) {
    if (!err) return false;
    const code = String(err?.code || err?.data?.code || "").toLowerCase();
    return code === "bridge_unavailable";
  }

  function isRouteUnsupportedError(err) {
    if (!err) return false;
    if (isTransientBridgeError(err)) return false;
    const status = Number(err?.status ?? err?.statusCode ?? err?.data?.status_code);
    if (status === 404 || status === 501) return true;
    const code = String(err?.code || err?.data?.code || "").toLowerCase();
    if (code === "route_not_found" || code === "not_found" || code === "not_implemented") {
      return true;
    }
    const msg = String(err?.message || err?.reason || "").toLowerCase();
    return /\b(?:404|501)\b|route not found|no matching route|not implemented|未找到该路由/.test(msg);
  }

  const ERROR_CODE_MESSAGES = Object.freeze({
    bridge_timeout: "请求超时，未能确认保存结果，已自动恢复原值。",
    bridge_unavailable: "页面连接尚未就绪，已恢复原值，请稍后重试。",
    unauthorized: "当前扩展尚未获得此项授权，无法保存改动。",
    forbidden: "当前扩展尚未获得此项授权，无法保存改动。",
    extension_credential_required: "保存失败：缺少有效的扩展凭证或宿主权限。",
    extension_credential_mismatch: "保存失败：扩展凭证校验未通过。",
    validation_error: "参数值超出允许范围或格式无效，已恢复原值。",
    invalid_patch: "参数值超出允许范围或格式无效，已恢复原值。",
    invalid_contribution_patch: "配置修改内容格式无效，已恢复原值。",
    invalid_patch_payload: "配置修改内容格式无效，已恢复原值。",
    invalid_field_value: "参数值超出允许范围或格式无效，已恢复原值。",
    unknown_field: "目标配置项不受此扩展支持，已恢复原值。",
    readonly_field: "该配置项为只读，无法修改。",
    contribution_readonly: "该扩展配置面板为只读，无法保存修改。",
    contribution_not_found: "未找到对应的扩展配置项（扩展可能已卸载或未启用）。",
    contribution_patch_failed: "扩展未能保存本次修改，已自动恢复原值。",
    host_stopped: "陪伴宿主当前未运行，暂无法保存配置。",
    invalid_extension_id: "扩展标识格式无效。",
    invalid_contribution_slot: "目标配置槽位无效。",
    invalid_section_id: "配置分区标识无效。",
    dashboard_identity_required: "请先完成仪表盘管理员登录后再试。",
  });

  const READ_ERROR_CODE_MESSAGES = Object.freeze({
    bridge_timeout: "读取超时，未能刷新最新状态，请稍后重试。",
    bridge_unavailable: "页面连接尚未就绪，请稍后重试。",
    unauthorized: "当前暂无权读取扩展状态，请确认登录状态后重试。",
    forbidden: "当前暂无权读取扩展状态，请确认登录状态后重试。",
    host_stopped: "陪伴宿主当前未运行，暂无法读取扩展状态。",
    dashboard_identity_required: "请先完成仪表盘管理员登录后再试。",
  });

  function extractErrorMessage(err, fallback = "保存失败，已自动恢复原值。", { write = true } = {}) {
    if (!err) return fallback;
    const explicitCandidates = [
      err?.data?.message_zh,
      err?.details?.message_zh,
      err?.message_zh,
      err?.reason,
      err?.detail,
    ];
    for (const raw of explicitCandidates) {
      if (typeof raw === "string") {
        const clean = raw.trim();
        if (clean && !/^[a-z0-9_.-]+$/i.test(clean)) return clean;
      }
    }
    const rawMsg = typeof err?.message === "string" ? err.message.trim() : "";
    const rawReason = typeof err?.reason === "string" ? err.reason.trim() : "";
    const code = String(
      err?.code
      || err?.error
      || err?.data?.code
      || err?.data?.error
      || (/^[a-z0-9_.-]+$/i.test(rawMsg) ? rawMsg : "")
      || (/^[a-z0-9_.-]+$/i.test(rawReason) ? rawReason : "")
      || ""
    ).trim().toLowerCase();
    const codeMessages = write ? ERROR_CODE_MESSAGES : READ_ERROR_CODE_MESSAGES;
    if (code && Object.prototype.hasOwnProperty.call(codeMessages, code)) {
      return codeMessages[code];
    }
    if (rawMsg && !/^[a-z0-9_.-]+$/i.test(rawMsg)) {
      return rawMsg;
    }
    return fallback;
  }

  function unwrapEnvelope(raw, { write = true } = {}) {
    let cur = raw;
    for (let depth = 0; depth < 4; depth += 1) {
      if (!cur || typeof cur !== "object") return cur;
      if (cur.status === "error") {
        const msg = extractErrorMessage(cur, "请求失败，请稍后重试。", { write });
        const err = new Error(msg);
        err.code = cur.data?.code || cur.code || cur.message || "cep_request_failed";
        err.data = cur.data !== undefined ? cur.data : cur;
        err.reason = cur.reason;
        throw err;
      }
      if (cur.ok === false) {
        const msg = extractErrorMessage(cur, "操作未能完成，请稍后重试。", { write });
        const err = new Error(msg);
        err.code = cur.code || cur.error || cur.error_code || cur.data?.code || "cep_request_failed";
        err.data = cur;
        throw err;
      }
      if (cur.status === "ok" && cur.data !== undefined) {
        cur = cur.data;
        continue;
      }
      if (
        cur.data && typeof cur.data === "object"
        && cur.status === undefined && cur.ok === undefined
        && cur.contributions === undefined && cur.extensions === undefined
        && cur.diagnostics === undefined && cur.values === undefined
      ) {
        cur = cur.data;
        continue;
      }
      return cur;
    }
    return cur;
  }

  function normalizeOption(raw) {
    if (raw && typeof raw === "object") {
      if (raw.value === undefined || raw.value === null) return null;
      const val = String(raw.value);
      return {
        value: val,
        label: String(raw.label ?? val).trim() || val,
        description: String(raw.description || raw.help || "").trim(),
      };
    }
    if (raw === undefined || raw === null) return null;
    const val = String(raw);
    return { value: val, label: val, description: "" };
  }

  function normalizeField(raw) {
    if (!raw || typeof raw !== "object") return null;
    const key = String(raw.key || raw.name || "").trim();
    const type = String(raw.type || "").trim().toLowerCase();
    if (!key || isForbiddenFieldKey(key) || !ALLOWED_FIELD_TYPES.has(type)) return null;

    const options = (type === "enum" || type === "select") && Array.isArray(raw.options)
      ? raw.options.map(normalizeOption).filter(Boolean)
      : [];
    if ((type === "enum" || type === "select") && !options.length) return null;

    const minNum = raw.min !== null && raw.min !== undefined && raw.min !== "" && Number.isFinite(Number(raw.min))
      ? Number(raw.min) : null;
    const maxNum = raw.max !== null && raw.max !== undefined && raw.max !== "" && Number.isFinite(Number(raw.max))
      ? Number(raw.max) : null;
    const stepNum = raw.step !== null && raw.step !== undefined && raw.step !== "" && Number.isFinite(Number(raw.step)) && Number(raw.step) > 0
      ? Number(raw.step) : null;

    return {
      key,
      type,
      label: String(raw.label || key).trim(),
      description: String(raw.description || raw.help || "").trim(),
      default: raw.default,
      readonly: Boolean(raw.readonly),
      restart_required: Boolean(raw.restart_required),
      laya_head: String(raw.laya_head || "").trim(),
      badge: String(raw.badge || "").trim(),
      options,
      min: minNum,
      max: maxNum,
      step: stepNum,
      integer: Boolean(raw.integer),
      unit: String(raw.unit || "").trim(),
      max_length: Number.isFinite(Number(raw.max_length)) && Number(raw.max_length) > 0 ? Math.floor(Number(raw.max_length)) : null,
      placeholder: String(raw.placeholder || "").trim(),
      multiline: Boolean(raw.multiline),
      max_items: Number.isFinite(Number(raw.max_items)) && Number(raw.max_items) > 0 ? Math.floor(Number(raw.max_items)) : null,
      max_item_length: Number.isFinite(Number(raw.max_item_length)) && Number(raw.max_item_length) > 0 ? Math.floor(Number(raw.max_item_length)) : null,
      suggestions: Array.isArray(raw.suggestions)
        ? raw.suggestions.map(s => String(s ?? "").trim()).filter(Boolean)
        : [],
    };
  }

  function defaultValueForField(field) {
    if (field.default !== undefined && field.default !== null) {
      if (field.type === "bool") return Boolean(field.default);
      if (field.type === "number") {
        const n = Number(field.default);
        return Number.isFinite(n) ? n : (field.min !== null ? field.min : 0);
      }
      if (field.type === "tags") {
        return Array.isArray(field.default) ? field.default.map(x => String(x)).filter(Boolean) : [];
      }
      return String(field.default);
    }
    if (field.type === "bool") return false;
    if (field.type === "enum" || field.type === "select") return field.options[0]?.value ?? "";
    if (field.type === "number") {
      if (field.min !== null && field.max !== null) return (field.min > 0 || field.max < 0) ? field.min : 0;
      if (field.min !== null) return field.min;
      if (field.max !== null && field.max < 0) return field.max;
      return 0;
    }
    if (field.type === "tags") return [];
    return "";
  }

  function coerceFieldValue(field, rawValue) {
    if (rawValue === undefined || rawValue === null) return defaultValueForField(field);
    if (field.type === "bool") return Boolean(rawValue);
    if (field.type === "enum" || field.type === "select") return String(rawValue);
    if (field.type === "number") {
      const n = Number(rawValue);
      return Number.isFinite(n) ? n : defaultValueForField(field);
    }
    if (field.type === "tags") {
      return Array.isArray(rawValue) ? rawValue.map(v => String(v ?? "").trim()).filter(Boolean) : [];
    }
    return String(rawValue);
  }

  function normalizeContribution(raw, expectedSlot) {
    if (!raw || typeof raw !== "object") return null;
    const extensionId = String(raw.extension_id || "").trim();
    const slot = String(raw.slot || expectedSlot || "").trim();
    const sectionId = String(raw.section_id || "").trim();
    if (!extensionId || !sectionId || !ALLOWED_SLOT_SET.has(slot)) return null;
    if (expectedSlot && slot !== expectedSlot) return null;

    const rawFields = Array.isArray(raw.fields)
      ? raw.fields
      : (Array.isArray(raw.settings_schema) ? raw.settings_schema : []);
    const fields = rawFields.map(normalizeField).filter(Boolean);
    const valuesError = Boolean(raw.values_error);
    if (!fields.length && !valuesError) return null;

    const rawValues = raw.values && typeof raw.values === "object" ? raw.values : {};
    const values = {};
    for (const field of fields) {
      const present = Object.prototype.hasOwnProperty.call(rawValues, field.key);
      values[field.key] = present ? coerceFieldValue(field, rawValues[field.key]) : defaultValueForField(field);
    }

    const layaHeads = Array.isArray(raw.laya_heads)
      ? raw.laya_heads.map(h => String(h ?? "").trim()).filter(Boolean)
      : [];
    const tags = Array.isArray(raw.tags)
      ? raw.tags.map(t => String(t ?? "").trim()).filter(Boolean)
      : [];

    return {
      contribution_id: String(raw.contribution_id || `${extensionId}:${slot}:${sectionId}`),
      schema_version: String(raw.schema_version || ""),
      extension_id: extensionId,
      display_name: String(raw.display_name || extensionId).trim(),
      slot,
      section_id: sectionId,
      title: String(raw.title || raw.display_name || sectionId).trim(),
      description: String(raw.description || "").trim(),
      order: Number.isFinite(Number(raw.order)) ? Number(raw.order) : 100,
      version: String(raw.version || "").trim(),
      icon: safeIcon(raw.icon, SLOT_META[slot]?.icon || "puzzle"),
      laya_heads: layaHeads,
      tags,
      readonly: Boolean(raw.readonly),
      values_error: valuesError,
      error_message_zh: String(raw.error_message_zh || "").trim(),
      fields,
      values,
    };
  }

  function normalizeContributionsPayload(payload, expectedSlot) {
    const list = Array.isArray(payload?.contributions)
      ? payload.contributions
      : (Array.isArray(payload) ? payload : []);
    const items = list.map(item => normalizeContribution(item, expectedSlot)).filter(Boolean);
    items.sort((a, b) => (a.order - b.order) || a.display_name.localeCompare(b.display_name) || a.section_id.localeCompare(b.section_id));
    return items;
  }

  function normalizeDiagStatus(raw) {
    const clean = String(raw || "").trim().toLowerCase();
    return Object.prototype.hasOwnProperty.call(DIAG_STATUS_ORDER, clean) ? clean : "error";
  }

  const LEGACY_READY_MESSAGES = new Set([
    "扩展已注册并就绪",
    "扩展已接入并就绪",
    "拓展已注册并就绪",
    "拓展已接入并就绪",
  ]);

  function canonCap(cap) {
    const clean = String(cap ?? "").trim();
    if (!clean) return "";
    return clean === "media.image.generate" ? "image.generate" : clean;
  }

  function dedupCaps(list) {
    if (!Array.isArray(list)) return [];
    const seen = new Set();
    const out = [];
    for (const rawCap of list) {
      const c = canonCap(rawCap);
      if (!c || seen.has(c)) continue;
      seen.add(c);
      out.push(c);
    }
    return out;
  }

  function normalizeDiagnosticEntry(raw) {
    if (!raw || typeof raw !== "object") return null;
    const extensionId = String(raw.extension_id || "").trim();
    if (!extensionId) return null;
    const status = normalizeDiagStatus(raw.status);
    const missing = dedupCaps(raw.missing_capabilities);
    const issues = Array.isArray(raw.issues)
      ? raw.issues.filter(i => i && typeof i === "object").map(i => ({
          status: normalizeDiagStatus(i.status || status),
          code: String(i.code || "").trim(),
          message_zh: String(i.message_zh || "").trim(),
          method_name: String(i.method_name || "").trim(),
          missing_capabilities: dedupCaps(i.missing_capabilities),
        }))
      : [];
    const rawMsg = String(raw.message_zh || "").trim();
    const messageZh = status === "ready" && LEGACY_READY_MESSAGES.has(rawMsg)
      ? "扩展已注册并就绪"
      : (rawMsg || DIAG_STATUS_META[status].fallbackMsg);
    return {
      extension_id: extensionId,
      display_name: String(raw.display_name || extensionId).trim(),
      status,
      code: String(raw.code || "").trim(),
      message_zh: messageZh,
      missing_capabilities: missing,
      method_name: String(raw.method_name || "").trim(),
      protocol_version: String(raw.protocol_version || "").trim(),
      requires_window_grant: typeof raw.requires_window_grant === "boolean" ? raw.requires_window_grant : null,
      auth_scope: String(raw.auth_scope || "").trim(),
      updated_at: Number.isFinite(Number(raw.updated_at)) ? Number(raw.updated_at) : 0,
      updated_at_iso: String(raw.updated_at_iso || "").trim(),
      issues,
    };
  }

  function normalizeDiagnosticsPayload(payload) {
    const rawExtensions = Array.isArray(payload?.extensions) ? payload.extensions : null;
    const rawDiagnostics = Array.isArray(payload?.diagnostics) ? payload.diagnostics : [];
    let extensions = [];
    if (rawExtensions && rawExtensions.length) {
      extensions = rawExtensions.map(normalizeDiagnosticEntry).filter(Boolean);
    } else if (rawDiagnostics.length) {
      const byExt = new Map();
      for (const row of rawDiagnostics.map(normalizeDiagnosticEntry).filter(Boolean)) {
        const existing = byExt.get(row.extension_id);
        if (!existing) {
          byExt.set(row.extension_id, {
            ...row,
            issues: [{
              status: row.status,
              code: row.code,
              message_zh: row.message_zh,
              method_name: row.method_name,
              missing_capabilities: row.missing_capabilities,
            }],
          });
        } else {
          existing.issues.push({
            status: row.status,
            code: row.code,
            message_zh: row.message_zh,
            method_name: row.method_name,
            missing_capabilities: row.missing_capabilities,
          });
          for (const cap of row.missing_capabilities) {
            if (!existing.missing_capabilities.includes(cap)) existing.missing_capabilities.push(cap);
          }
          if (DIAG_STATUS_ORDER[row.status] < DIAG_STATUS_ORDER[existing.status]) {
            existing.status = row.status;
            existing.code = row.code;
            existing.message_zh = row.message_zh;
            existing.method_name = row.method_name;
          }
        }
      }
      extensions = Array.from(byExt.values());
    }
    extensions.sort((a, b) => (DIAG_STATUS_ORDER[a.status] - DIAG_STATUS_ORDER[b.status])
      || a.display_name.localeCompare(b.display_name));

    const summary = {
      total: extensions.length,
      ready: extensions.filter(e => e.status === "ready").length,
      needs_authorization: extensions.filter(e => e.status === "needs_authorization").length,
      error: extensions.filter(e => e.status === "error").length,
      incompatible: extensions.filter(e => e.status === "incompatible").length,
    };
    const rawSelErr = payload?.selection_error && typeof payload.selection_error === "object"
      ? {
          code: String(payload.selection_error.code || "").trim(),
          message: String(payload.selection_error.message || "").trim(),
        }
      : null;
    const selectionError = rawSelErr && (rawSelErr.code || rawSelErr.message) ? rawSelErr : null;
    return {
      protocol_version: String(payload?.protocol_version || "2.5"),
      scope: String(payload?.scope || "").trim(),
      selection_error: selectionError,
      extensions,
      summary,
    };
  }

  function normalizeDiagTarget(rawTarget) {
    if (!rawTarget || typeof rawTarget !== "object") return null;
    const botId = typeof rawTarget.bot_id === "string" ? rawTarget.bot_id.trim() : "";
    const targetId = typeof rawTarget.target_id === "string" ? rawTarget.target_id.trim() : "";
    const roleId = typeof rawTarget.role_id === "string" ? rawTarget.role_id.trim() : "";
    return botId && targetId && roleId ? { bot_id: botId, target_id: targetId, role_id: roleId } : null;
  }

  function reconcileDiagnosticsWithWindow(data, options = {}) {
    if (!data || !Array.isArray(data.extensions) || !data.extensions.length) return data;
    const target = normalizeDiagTarget(options?.target);
    const grantEntries = Array.isArray(options?.windowGrants?.extensions) ? options.windowGrants.extensions : null;
    if (!target || !grantEntries || !grantEntries.length) return data;
    const rawScope = String(data.scope || "").trim().toLowerCase();
    if (rawScope === "invalid_selection" || data.selection_error) return data;

    // When the backend already computed window-scoped diagnostics (`scope === "window"`),
    // treat server `needs_authorization` as authoritative and NEVER let a client-side
    // `windowGrants` snapshot upgrade it to false-green `ready`. Client `windowGrants`
    // may still downgrade `ready` -> `needs_authorization` fail-closed, or reconcile
    // legacy/global (`scope !== "window"`) diagnostics for the selected window.
    const serverWindowAuthoritative = String(data.scope || "").trim().toLowerCase() === "window";
    const grantsByExt = new Map(grantEntries.map(row => [row.extension_id, row]));
    const extensions = data.extensions.map(item => {
      const grant = grantsByExt.get(item.extension_id);
      if (!grant) return item;
      const requested = dedupCaps(grant.requested);
      const granted = new Set(dedupCaps(grant.granted));
      const missing = requested.filter(cap => !granted.has(cap));
      if (item.status === "ready" && requested.length > 0 && (grant.needs_review || granted.size === 0)) {
        return {
          ...item,
          status: "needs_authorization",
          code: "missing_window_authorization",
          requires_window_grant: true,
          auth_scope: "window",
          missing_capabilities: missing,
          message_zh: `当前私聊窗口尚未授权联动能力（待确认 ${missing.length} 项）`,
        };
      }
      if (item.status === "needs_authorization") {
        const remainingMissing = (item.missing_capabilities || []).filter(cap => !granted.has(canonCap(cap)));
        const hasNonWindowAuthIssue = isNonWindowAuthCode(item.code)
          || (Array.isArray(item.issues) && item.issues.some(
            iss => iss && iss.status === "needs_authorization" && isNonWindowAuthCode(iss.code)
          ));
        if (!serverWindowAuthoritative && !hasNonWindowAuthIssue && !remainingMissing.length && requested.length > 0 && !grant.needs_review && granted.size > 0) {
          return {
            ...item,
            status: "ready",
            code: "ok",
            requires_window_grant: true,
            auth_scope: "window",
            missing_capabilities: [],
            issues: (item.issues || []).filter(iss => iss && iss.status !== "needs_authorization"),
            message_zh: `当前私聊窗口已授权 ${granted.size}/${requested.length} 项能力，协议与调用正常`,
          };
        }
        const hasWindowMissingFromGrant = requested.length > 0 && (grant.needs_review || granted.size === 0) && missing.length > 0;
        const combinedMissing = serverWindowAuthoritative
          ? dedupCaps([
            ...(item.missing_capabilities || []),
            ...(hasWindowMissingFromGrant ? missing : []),
          ])
          : dedupCaps([
            ...remainingMissing,
            ...(hasWindowMissingFromGrant ? missing : []),
          ]);
        const nextIssues = Array.isArray(item.issues) ? [...item.issues] : [];
        if (hasWindowMissingFromGrant && !nextIssues.some(iss => iss && iss.status === "needs_authorization" && !isNonWindowAuthCode(iss.code))) {
          nextIssues.push({
            status: "needs_authorization",
            code: "missing_window_authorization",
            message_zh: `当前私聊窗口尚未授权联动能力（待确认 ${missing.length} 项）`,
            method_name: "",
            missing_capabilities: missing,
          });
        }
        return {
          ...item,
          missing_capabilities: combinedMissing,
          issues: nextIssues,
          requires_window_grant: requested.length > 0 ? true : item.requires_window_grant,
          auth_scope: requested.length > 0 ? "window" : item.auth_scope,
        };
      }
      return item;
    });

    extensions.sort((a, b) => (DIAG_STATUS_ORDER[a.status] - DIAG_STATUS_ORDER[b.status])
      || a.display_name.localeCompare(b.display_name));

    return {
      ...data,
      scope: "window",
      extensions,
      summary: {
        total: extensions.length,
        ready: extensions.filter(e => e.status === "ready").length,
        needs_authorization: extensions.filter(e => e.status === "needs_authorization").length,
        error: extensions.filter(e => e.status === "error").length,
        incompatible: extensions.filter(e => e.status === "incompatible").length,
      },
    };
  }

  async function fetchContributions(slot, options = {}) {
    if (!ALLOWED_SLOT_SET.has(slot)) return [];
    const force = Boolean(options.force);
    const store = resolveCacheStore(options);
    const cached = store.slotCache.get(slot);
    if (!force && cached) {
      if (cached.unsupported) return [];
      if ((Date.now() - cached.fetchedAt) < CACHE_TTL_MS) {
        return cached.items;
      }
    }
    const requester = resolveRequester(options);
    if (!requester) return cached?.items || [];

    if (!force && store.slotInFlight.has(slot)) {
      return store.slotInFlight.get(slot);
    }

    const startCacheEpoch = cacheEpoch;
    const startSlotEpoch = slotEpochs.get(slot) || 0;
    const startMutationGen = store.slotMutationGen.get(slot) || 0;
    const reqToken = (store.slotReqSeq += 1);
    store.slotLatestReq.set(slot, reqToken);
    const isFreshWrite = () => (
      store.slotLatestReq.get(slot) === reqToken
      && cacheEpoch === startCacheEpoch
      && (slotEpochs.get(slot) || 0) === startSlotEpoch
      && (store.slotMutationGen.get(slot) || 0) === startMutationGen
    );

    const task = (async () => {
      try {
        const raw = await requester("GET", ROUTES.contributions, { slot }, { bypassCache: force });
        const data = unwrapEnvelope(raw, { write: false });
        const items = normalizeContributionsPayload(data, slot);
        if (isFreshWrite()) {
          store.slotCache.set(slot, { items, fetchedAt: Date.now(), unsupported: false });
          return items;
        }
        const fresher = store.slotCache.get(slot);
        if (fresher && !fresher.unsupported && Array.isArray(fresher.items)) {
          return fresher.items;
        }
        return items;
      } catch (err) {
        if (isRouteUnsupportedError(err)) {
          if (isFreshWrite()) {
            store.slotCache.set(slot, { items: [], fetchedAt: Date.now(), unsupported: true });
            return [];
          }
          const fresher = store.slotCache.get(slot);
          if (fresher && !fresher.unsupported && Array.isArray(fresher.items)) {
            return fresher.items;
          }
          return [];
        }
        return cached?.items || [];
      } finally {
        if (store.slotInFlight.get(slot) === task) {
          store.slotInFlight.delete(slot);
        }
      }
    })();

    store.slotInFlight.set(slot, task);
    return task;
  }

  function invalidateDiagnosticsCache() {
    diagEpoch += 1;
    syncStoreEpochs(globalCacheStore);
  }

  async function patchContribution({ extension_id, slot, section_id, patch }, options = {}) {
    const requester = resolveRequester(options);
    if (!requester) {
      throw Object.assign(new Error("页面连接尚未就绪，无法保存。"), { code: "bridge_unavailable" });
    }
    const raw = await requester("POST", ROUTES.patch, {
      schema_version: PATCH_SCHEMA_VERSION,
      extension_id,
      slot,
      section_id,
      patch,
    });
    const unwrapped = unwrapEnvelope(raw);
    invalidateDiagnosticsCache();
    return unwrapped;
  }

  async function fetchDiagnostics(options = {}) {
    const force = Boolean(options.force);
    const extensionId = typeof options.extensionId === "string" ? options.extensionId.trim() : "";
    const validTarget = normalizeDiagTarget(options.target);
    const store = resolveCacheStore(options);
    const key = diagCacheKey(extensionId, validTarget);
    if (!force) {
      if (store.diagUnsupported) return normalizeDiagnosticsPayload({ extensions: [] });
      const cached = store.diagCache.get(key);
      if (cached && (Date.now() - cached.fetchedAt) < CACHE_TTL_MS) {
        return reconcileDiagnosticsWithWindow(cached.data, options);
      }
    }
    const requester = resolveRequester(options);
    if (!requester) return normalizeDiagnosticsPayload({ extensions: [] });

    if (!force && store.diagInFlight.has(key)) {
      const sharedBase = await store.diagInFlight.get(key);
      return reconcileDiagnosticsWithWindow(sharedBase, options);
    }

    const startCacheEpoch = cacheEpoch;
    const startDiagEpoch = diagEpoch;
    const reqToken = (store.diagReqSeq += 1);
    store.diagLatestReq.set(key, reqToken);
    const isFreshDiagWrite = () => (
      store.diagLatestReq.get(key) === reqToken
      && cacheEpoch === startCacheEpoch
      && diagEpoch === startDiagEpoch
    );

    const task = (async () => {
      try {
        const queryObj = {};
        if (extensionId) queryObj.extension_id = extensionId;
        if (validTarget) Object.assign(queryObj, validTarget);
        const query = Object.keys(queryObj).length ? queryObj : undefined;
        const raw = await requester("GET", ROUTES.diagnostics, query, { bypassCache: force });
        const data = unwrapEnvelope(raw, { write: false });
        const baseNormalized = normalizeDiagnosticsPayload(data);
        if (isFreshDiagWrite()) {
          store.diagUnsupported = false;
          store.diagCache.set(key, { data: baseNormalized, fetchedAt: Date.now() });
          return baseNormalized;
        }
        return store.diagCache.get(key)?.data || baseNormalized;
      } catch (err) {
        if (!isFreshDiagWrite()) {
          const fresher = store.diagCache.get(key)?.data;
          if (fresher) return fresher;
        }
        if (isRouteUnsupportedError(err)) {
          if (isFreshDiagWrite() && store.diagReqSeq === reqToken) {
            store.diagUnsupported = true;
            store.diagCache.clear();
          }
          return normalizeDiagnosticsPayload({ extensions: [] });
        }
        if (isTransientBridgeError(err)) {
          return normalizeDiagnosticsPayload({ extensions: [] });
        }
        const failed = normalizeDiagnosticsPayload({ extensions: [] });
        failed.fetch_error = extractErrorMessage(err, "获取扩展健康诊断失败，请稍后重试。", { write: false });
        return failed;
      } finally {
        if (store.diagInFlight.get(key) === task) store.diagInFlight.delete(key);
      }
    })();

    store.diagInFlight.set(key, task);
    const resolvedBase = await task;
    return reconcileDiagnosticsWithWindow(resolvedBase, options);
  }

  const MAX_NUMBER_ABS = 1e9;

  function validateFieldValue(field, rawValue) {
    if (field.type === "bool") return { ok: true, value: Boolean(rawValue) };
    if (field.type === "enum" || field.type === "select") {
      const str = String(rawValue ?? "");
      if (!field.options.some(o => o.value === str)) {
        return { ok: false, error: "请选择列表中的有效选项。" };
      }
      return { ok: true, value: str };
    }
    if (field.type === "number") {
      if (rawValue === "" || rawValue === null || rawValue === undefined || (typeof rawValue === "string" && rawValue.trim() === "")) {
        return { ok: false, error: "请输入有效数值。" };
      }
      const num = Number(rawValue);
      if (!Number.isFinite(num)) return { ok: false, error: "请输入有效数值。" };
      if (Math.abs(num) > MAX_NUMBER_ABS) return { ok: false, error: `数值绝对值不能超过 ${MAX_NUMBER_ABS}。` };
      if (field.integer && !Number.isInteger(num)) return { ok: false, error: "此项需要整数值。" };
      if (field.min !== null && num < field.min) {
        return { ok: false, error: `不能小于 ${field.min}${field.unit}` };
      }
      if (field.max !== null && num > field.max) {
        return { ok: false, error: `不能大于 ${field.max}${field.unit}` };
      }
      return { ok: true, value: field.integer ? Math.trunc(num) : num };
    }
    if (field.type === "text") {
      const str = String(rawValue ?? "");
      if (field.max_length !== null && str.length > field.max_length) {
        return { ok: false, error: `最多输入 ${field.max_length} 个字符。` };
      }
      return { ok: true, value: str };
    }
    if (field.type === "tags") {
      const list = Array.isArray(rawValue) ? rawValue.map(v => String(v ?? "").trim()).filter(Boolean) : [];
      if (field.max_items !== null && list.length > field.max_items) {
        return { ok: false, error: `最多保留 ${field.max_items} 个标签。` };
      }
      if (field.max_item_length !== null && list.some(v => v.length > field.max_item_length)) {
        return { ok: false, error: `单个标签不能超过 ${field.max_item_length} 个字符。` };
      }
      return { ok: true, value: list };
    }
    return { ok: true, value: rawValue };
  }

  function clearHostEmpty(host) {
    if (!host) return;
    host.hidden = true;
    if (typeof host.replaceChildren === "function") host.replaceChildren();
    else host.innerHTML = "";
    host.removeAttribute?.("data-cep-rendered");
  }

  function unmountSlot(host) {
    if (!host) return;
    activeSlotHosts.delete(host);
    const prev = hostStates.get(host);
    if (!prev) return;
    prev.renderAbort?.abort?.();
    prev.abort?.abort?.();
    for (const timer of prev.timers.values()) clearTimeout(timer);
    prev.timers.clear();
    for (const timer of prev.fadeTimers.values()) clearTimeout(timer);
    prev.fadeTimers.clear();
    hostStates.delete(host);
    notifyIdleWatchers();
  }

  function renderSlotContributions(host, state) {
    if (!host || state.abort.signal.aborted) return;
    state.renderAbort?.abort?.();
    state.renderAbort = null;
    const items = Array.isArray(state.items) ? state.items : [];
    // ZERO GHOST SETTINGS BY CONSTRUCTION: empty slot = hidden + empty innerHTML!
    if (!items.length) {
      clearHostEmpty(host);
      return;
    }
    state.renderAbort = new AbortController();

    const store = resolveCacheStore(state.options);
    const wasHydrated = store.hydratedSlots?.has(state.slot);
    if (wasHydrated) host.classList?.add?.("is-cep-warm");
    else host.classList?.remove?.("is-cep-warm");
    host.hidden = false;
    host.setAttribute("data-cep-rendered", "true");
    store.hydratedSlots?.add?.(state.slot);
    if (typeof host.replaceChildren === "function") host.replaceChildren();
    else host.innerHTML = "";

    const meta = SLOT_META[state.slot] || {
      eyebrow: "CEP v2.5 · 扩展配置",
      title: "已安装扩展设置",
      subtitle: "由当前已安装扩展动态注册。",
      icon: "puzzle",
    };

    const shell = createEl("section", "cep-v25-slot-shell");
    shell.setAttribute("aria-label", meta.title);
    shell.dataset.cepV25Slot = state.slot;

    const slotHead = createEl("header", "cep-v25-slot-head");
    const slotHeadCopy = createEl("div", "cep-v25-slot-head-copy");
    slotHeadCopy.append(
      createEl("span", "cep-v25-eyebrow", meta.eyebrow),
      createEl("h3", "cep-v25-slot-title", meta.title),
      createEl("p", "cep-v25-slot-subtitle", meta.subtitle),
    );
    const countChip = createEl("span", "cep-v25-slot-count", `${items.length} 组扩展能力`);
    slotHead.append(slotHeadCopy, countChip);
    shell.append(slotHead);

    const stack = createEl("div", "cep-v25-cards");
    for (const contrib of items) {
      stack.append(buildContributionCard(contrib, state));
    }
    shell.append(stack);
    host.append(shell);
    hydrateIcons(host);
  }

  function buildContributionCard(contrib, state) {
    const cid = contrib.contribution_id;
    const card = createEl("article", "cep-v25-card");
    card.dataset.cepContribution = cid;
    card.dataset.cepExtension = contrib.extension_id;
    card.dataset.cepSection = contrib.section_id;
    if (contrib.readonly) card.dataset.cepReadonly = "true";

    const head = createEl("header", "cep-v25-card-head");
    const identity = createEl("div", "cep-v25-identity");
    const iconBox = createEl("span", "cep-v25-icon");
    const iconNode = document.createElement("i");
    iconNode.setAttribute("data-lucide", contrib.icon);
    iconNode.setAttribute("aria-hidden", "true");
    iconBox.append(iconNode);

    const titleWrap = createEl("div", "cep-v25-title-wrap");
    const titleRow = createEl("div", "cep-v25-title-row");
    titleRow.append(createEl("h4", "cep-v25-card-title", contrib.title));
    titleRow.append(createEl("span", "cep-v25-ext-badge", contrib.display_name));
    if (contrib.version) {
      const verLabel = /^v/i.test(contrib.version) ? contrib.version : `v${contrib.version}`;
      titleRow.append(createEl("span", "cep-v25-version", verLabel));
    }
    if (contrib.readonly) {
      titleRow.append(createEl("span", "cep-v25-micro-badge", "只读"));
    }
    titleWrap.append(titleRow);
    if (contrib.description) {
      titleWrap.append(createEl("p", "cep-v25-card-desc", contrib.description));
    }

    if (contrib.laya_heads.length || contrib.tags.length) {
      const tagRow = createEl("div", "cep-v25-head-tags");
      for (const headId of contrib.laya_heads) {
        const tag = createEl("span", "cep-v25-head-tag", `Laya · ${headId}`);
        tag.dataset.cepLayaHead = headId;
        tagRow.append(tag);
      }
      for (const extraTag of contrib.tags) {
        tagRow.append(createEl("span", "cep-v25-meta-tag", extraTag));
      }
      titleWrap.append(tagRow);
    }

    identity.append(iconBox, titleWrap);

    const statusPill = createEl("span", "cep-v25-save-pill");
    statusPill.setAttribute("role", "status");
    statusPill.setAttribute("aria-live", "polite");
    statusPill.dataset.cepCardStatus = cid;
    statusPill.hidden = true;

    head.append(identity, statusPill);
    card.append(head);

    const cardAlert = createEl("div", "cep-v25-card-alert");
    cardAlert.setAttribute("role", "alert");
    cardAlert.dataset.cepCardAlert = cid;
    if (contrib.values_error) {
      cardAlert.hidden = false;
      cardAlert.textContent = contrib.error_message_zh || "未能读取该扩展当前配置值，请检查扩展运行状态。";
    } else {
      cardAlert.hidden = true;
    }
    card.append(cardAlert);

    if (contrib.fields.length) {
      const fieldsGrid = createEl("div", "cep-v25-fields");
      for (const field of contrib.fields) {
        fieldsGrid.append(buildFieldControl(contrib, field, state, card));
      }
      card.append(fieldsGrid);
    }

    return card;
  }

  function setCardStatus(card, state, cid, { text = "", tone = "neutral", autoClearMs = 0 } = {}) {
    const prevFade = state.fadeTimers.get(cid);
    if (prevFade) {
      clearTimeout(prevFade);
      state.fadeTimers.delete(cid);
    }
    const pill = card?.querySelector?.(`[data-cep-card-status="${escapeAttrValue(cid)}"]`)
      || card?.querySelector?.("[data-cep-card-status]");
    if (!pill) return;
    if (!text) {
      pill.hidden = true;
      pill.textContent = "";
      pill.dataset.tone = "neutral";
      return;
    }
    pill.hidden = false;
    pill.dataset.tone = tone;
    pill.textContent = text;
    if (autoClearMs > 0) {
      const tid = setTimeout(() => {
        state.fadeTimers.delete(cid);
        if (!state.abort.signal.aborted && pill.textContent === text) {
          pill.hidden = true;
        }
      }, autoClearMs);
      tid?.unref?.();
      state.fadeTimers.set(cid, tid);
    }
  }

  function countCardInFlight(state, cid) {
    if (!state?.inFlight || !cid) return 0;
    const prefix = `${cid}::`;
    let total = 0;
    for (const [fid, count] of state.inFlight.entries()) {
      if (fid.startsWith(prefix) && count > 0) total += count;
    }
    return total;
  }

  function clearStaleCardSavingPill(card, state, cid) {
    if (!card || !state || state.abort?.signal?.aborted) return;
    if (countCardInFlight(state, cid) > 0) return;
    const pill = card.querySelector?.(`[data-cep-card-status="${escapeAttrValue(cid)}"]`)
      || card.querySelector?.("[data-cep-card-status]");
    if (pill && !pill.hidden && pill.dataset.tone === "saving") {
      setCardStatus(card, state, cid, { text: "" });
    }
  }

  const BUFFERED_FIELD_TYPES = new Set(["text", "number"]);
  function hasActiveLocalDraft(rowEl, field) {
    if (!rowEl) return false;
    const fType = field?.type || rowEl.dataset?.cepFieldType || "";
    // Tags sync updates only the rendered chips list and never touches addInput.value or focus,
    // so tags should always converge to server-confirmed lists without dropping sibling changes.
    if (fType === "tags") return false;
    // Only client-side validation errors represent an unsaved local draft;
    // past server-rejection rollbacks already restored the DOM cleanly.
    if (rowEl.classList?.contains?.("is-error") && rowEl.dataset?.cepErrorSource !== "server") {
      return true;
    }
    if (!BUFFERED_FIELD_TYPES.has(fType)) {
      return false;
    }
    const focused = rowEl.querySelector?.(":focus")
      || (typeof document !== "undefined" && document.activeElement && rowEl.contains?.(document.activeElement)
        ? document.activeElement
        : null);
    if (!focused) return false;
    const tag = String(focused.tagName || "").toUpperCase();
    return tag === "INPUT" || tag === "TEXTAREA";
  }

  function readLiveBufferedDomValue(rowEl, field) {
    if (!rowEl || !field) return { available: false, value: undefined };
    if (field.type === "text") {
      const input = rowEl.querySelector?.("input, textarea");
      if (!input) return { available: false, value: undefined };
      if (input._cepComposing) return { available: true, invalid: true, value: String(input.value ?? "") };
      return { available: true, value: String(input.value ?? "") };
    }
    if (field.type === "number") {
      const numInput = rowEl.querySelector?.('input[type="number"]');
      if (!numInput) return { available: false, value: undefined };
      const check = validateFieldValue(field, numInput.value);
      return check.ok
        ? { available: true, value: check.value }
        : { available: true, invalid: true, value: numInput.value };
    }
    return { available: false, value: undefined };
  }

  function hasLiveDivergedDraft(state, rowEl, field, fieldId, attemptedValue) {
    if (state.timers.has(fieldId)) return true;
    if (rowEl?.classList?.contains?.("is-error") && rowEl.dataset?.cepErrorSource !== "server") {
      return true;
    }
    if (BUFFERED_FIELD_TYPES.has(field.type)) {
      const live = readLiveBufferedDomValue(rowEl, field);
      if (live.available) {
        if (live.invalid) return true;
        return !valuesEqual(field, live.value, attemptedValue);
      }
    }
    return false;
  }

  function setCardAlert(card, message) {
    const alertEl = card?.querySelector?.("[data-cep-card-alert]");
    if (!alertEl) return;
    const text = String(message || "").trim();
    alertEl.hidden = !text;
    alertEl.textContent = text;
  }

  function setFieldError(rowEl, message, source = "client") {
    const errEl = rowEl?.querySelector?.("[data-cep-field-error]");
    if (!errEl) return;
    const text = String(message || "").trim();
    errEl.hidden = !text;
    errEl.textContent = text;
    rowEl.classList?.toggle?.("is-error", Boolean(text));
    if (rowEl.dataset) {
      if (text) rowEl.dataset.cepErrorSource = source;
      else delete rowEl.dataset.cepErrorSource;
    }
  }

  function syncDomValue(rowEl, field, value) {
    if (!rowEl) return;
    if (field.type === "bool") {
      const btn = rowEl.querySelector('[role="switch"]');
      if (btn) {
        btn.setAttribute("aria-checked", String(Boolean(value)));
        const txt = btn.querySelector(".cep-v25-switch-state");
        if (txt) txt.textContent = value ? "已开启" : "已关闭";
      }
      return;
    }
    if (field.type === "enum") {
      const strVal = String(value ?? "");
      const btns = Array.from(rowEl.querySelectorAll('[role="radio"]'));
      const activeEl = typeof document !== "undefined" ? document.activeElement : null;
      const focusInsideRadioGroup = Boolean(activeEl && btns.includes(activeEl));
      let activeBtn = null;
      for (const btn of btns) {
        const active = btn.dataset.cepOptionValue === strVal;
        if (active) activeBtn = btn;
        btn.setAttribute("aria-checked", String(active));
        btn.classList.toggle("is-active", active);
        btn.tabIndex = active ? 0 : -1;
      }
      if (!activeBtn && btns.length) {
        activeBtn = btns[0];
        activeBtn.tabIndex = 0;
      }
      if (focusInsideRadioGroup && activeBtn && activeEl !== activeBtn) {
        activeBtn.focus?.({ preventScroll: true });
      }
      const descEl = rowEl.querySelector("[data-cep-enum-desc]");
      if (descEl) {
        const opt = field.options.find(o => o.value === strVal);
        descEl.textContent = opt?.description || "";
        descEl.hidden = !opt?.description;
      }
      return;
    }
    if (field.type === "select") {
      const sel = rowEl.querySelector("select");
      if (sel && sel.value !== String(value ?? "")) sel.value = String(value ?? "");
      return;
    }
    if (field.type === "number") {
      const strVal = String(value ?? "");
      const numInput = rowEl.querySelector('input[type="number"]');
      const rangeInput = rowEl.querySelector('input[type="range"]');
      if (numInput && numInput.value !== strVal) numInput.value = strVal;
      if (rangeInput && rangeInput.value !== strVal) rangeInput.value = strVal;
      return;
    }
    if (field.type === "text") {
      const strVal = String(value ?? "");
      const input = rowEl.querySelector("input, textarea");
      if (input && !input._cepComposing && input.value !== strVal) input.value = strVal;
      const counter = rowEl.querySelector("[data-cep-text-count]");
      if (counter && field.max_length !== null && !input?._cepComposing) {
        counter.textContent = `${strVal.length} / ${field.max_length}`;
      }
      return;
    }
    if (field.type === "tags") {
      const chipsWrap = rowEl.querySelector("[data-cep-tags-chips]");
      if (chipsWrap && typeof chipsWrap._renderTags === "function") {
        chipsWrap._renderTags(Array.isArray(value) ? value : []);
      }
    }
  }

  function valuesEqual(field, a, b) {
    if (field.type === "bool") return Boolean(a) === Boolean(b);
    if (field.type === "number") return Number(a) === Number(b);
    if (field.type === "tags") {
      const aa = Array.isArray(a) ? a : [];
      const bb = Array.isArray(b) ? b : [];
      return aa.length === bb.length && aa.every((v, i) => v === bb[i]);
    }
    return String(a ?? "") === String(b ?? "");
  }

  function updateCachedContributionValues(slot, cid, values, options) {
    const store = resolveCacheStore(options);
    store.slotMutationGen.set(slot, (store.slotMutationGen.get(slot) || 0) + 1);
    const cached = store.slotCache.get(slot);
    if (!cached || !Array.isArray(cached.items)) return;
    const target = cached.items.find(item => item.contribution_id === cid);
    if (target) {
      target.values = {
        ...cloneContributionValues(target.values),
        ...cloneContributionValues(values),
      };
    }
  }

  function syncSiblingSlotHosts(originHost, slot, cid, updatedValues, options) {
    if (!updatedValues || typeof updatedValues !== "object") return;
    const originStore = resolveCacheStore(options);
    for (const sibHost of Array.from(activeSlotHosts)) {
      if (!sibHost) {
        activeSlotHosts.delete(sibHost);
        continue;
      }
      if (sibHost.isConnected === false) {
        unmountSlot(sibHost);
        continue;
      }
      if (sibHost === originHost) continue;
      const sibState = hostStates.get(sibHost);
      if (!sibState || sibState.abort?.signal?.aborted) {
        activeSlotHosts.delete(sibHost);
        continue;
      }
      if (sibState.slot !== slot || resolveCacheStore(sibState.options) !== originStore) continue;
      const sibContrib = Array.isArray(sibState.items)
        ? sibState.items.find(item => item.contribution_id === cid)
        : null;
      if (!sibContrib) continue;
      const sibCard = sibHost.querySelector?.(`[data-cep-contribution="${escapeAttrValue(cid)}"]`) || null;
      if (!sibState.committedValues) sibState.committedValues = new Map();
      for (const f of sibContrib.fields) {
        if (!Object.prototype.hasOwnProperty.call(updatedValues, f.key)) continue;
        const sibFieldId = `${cid}::${f.key}`;
        const fVal = coerceFieldValue(f, updatedValues[f.key]);
        const clonedVal = f.type === "tags" ? [...(Array.isArray(fVal) ? fVal : [])] : fVal;
        // Always advance committedValues monotonically and bump fieldVersion so concurrent
        // other-field PATCHes cannot regress this field and any rollback/blur converges cleanly.
        sibState.committedValues.set(sibFieldId, f.type === "tags" ? [...clonedVal] : clonedVal);
        bumpFieldVersion(sibState, sibFieldId);
        if ((sibState.inFlight?.get(sibFieldId) || 0) > 0 || sibState.timers?.has(sibFieldId)) {
          if (!sibState.deferredSiblingSync) sibState.deferredSiblingSync = new Set();
          sibState.deferredSiblingSync.add(sibFieldId);
          continue;
        }
        const sibRow = sibCard?.querySelector?.(`[data-cep-field="${escapeAttrValue(f.key)}"]`);
        // Maintain strict lockstep between contrib.values[key] and DOM: if a sibling row holds an
        // active local draft (client validation error or focused buffered text/number input),
        // keep deferredSiblingSync marked so clean blur converges it.
        if (!sibRow || !hasActiveLocalDraft(sibRow, f)) {
          sibState.deferredSiblingSync?.delete?.(sibFieldId);
          sibContrib.values[f.key] = clonedVal;
          if (sibRow) {
            setFieldError(sibRow, "");
            syncDomValue(sibRow, f, clonedVal);
          }
        } else {
          if (!sibState.deferredSiblingSync) sibState.deferredSiblingSync = new Set();
          sibState.deferredSiblingSync.add(sibFieldId);
        }
      }
    }
  }

  function bumpFieldVersion(state, fieldId) {
    if (!state.fieldVersion) state.fieldVersion = new Map();
    const next = (state.fieldVersion.get(fieldId) || 0) + 1;
    state.fieldVersion.set(fieldId, next);
    return next;
  }

  function notifyIfSlotSettled(state) {
    if ((!state?.inFlight || state.inFlight.size === 0) && (!state?.timers || state.timers.size === 0)) {
      notifyIdleWatchers();
    }
  }

  function cancelDebouncedPatch(contrib, field, ctx) {
    const fieldId = `${contrib.contribution_id}::${field.key}`;
    const prevTimer = ctx.state.timers.get(fieldId);
    if (prevTimer) {
      clearTimeout(prevTimer);
      ctx.state.timers.delete(fieldId);
    }
    bumpFieldVersion(ctx.state, fieldId);
    clearStaleCardSavingPill(ctx.card, ctx.state, contrib.contribution_id);
    notifyIfSlotSettled(ctx.state);
  }

  async function commitFieldPatch(contrib, field, nextRaw, { state, card, rowEl }) {
    const cid = contrib.contribution_id;
    const fieldId = `${cid}::${field.key}`;
    const cloneValue = (f, val) => (f.type === "tags" ? [...(Array.isArray(val) ? val : [])] : val);
    if (!state.committedValues) state.committedValues = new Map();
    if (!state.committedSeq) state.committedSeq = new Map();
    if (!state.committedValues.has(fieldId)) {
      state.committedValues.set(fieldId, cloneValue(field, contrib.values[field.key]));
    }
    const currentValue = cloneValue(field, contrib.values[field.key]);

    const check = validateFieldValue(field, nextRaw);
    if (!check.ok) {
      setFieldError(rowEl, check.error);
      clearStaleCardSavingPill(card, state, cid);
      notifyIfSlotSettled(state);
      return false;
    }
    const nextValue = check.value;
    if (valuesEqual(field, currentValue, nextValue)) {
      if (state.deferredSiblingSync?.has(fieldId) && state.committedValues.has(fieldId) && !hasActiveLocalDraft(rowEl, field)) {
        state.deferredSiblingSync.delete(fieldId);
        const serverVal = cloneValue(field, state.committedValues.get(fieldId));
        contrib.values[field.key] = serverVal;
        setFieldError(rowEl, "");
        syncDomValue(rowEl, field, serverVal);
        if (!card?.querySelector?.(".cep-v25-field.is-error")) {
          setCardAlert(card, "");
        }
      } else {
        const keepServerError = rowEl?.classList?.contains?.("is-error")
          && rowEl?.dataset?.cepErrorSource === "server";
        if (!keepServerError) {
          setFieldError(rowEl, "");
          if (!card?.querySelector?.(".cep-v25-field.is-error")) {
            setCardAlert(card, "");
          }
        }
        syncDomValue(rowEl, field, nextValue);
      }
      clearStaleCardSavingPill(card, state, cid);
      notifyIfSlotSettled(state);
      return true;
    }
    setFieldError(rowEl, "");
    state.deferredSiblingSync?.delete?.(fieldId);

    // Optimistic update (never overwrite committedValues until the server confirms)
    if (!state.inFlight) state.inFlight = new Map();
    if (!state.fieldVersion) state.fieldVersion = new Map();
    const nextSeq = (state.seq.get(fieldId) || 0) + 1;
    state.seq.set(fieldId, nextSeq);
    bumpFieldVersion(state, fieldId);
    const startVersions = new Map();
    const startBusy = new Set();
    for (const f of contrib.fields) {
      const fid = `${cid}::${f.key}`;
      startVersions.set(fid, state.fieldVersion.get(fid) || 0);
      if (f.key !== field.key && ((state.inFlight.get(fid) || 0) > 0 || state.timers.has(fid))) {
        startBusy.add(fid);
      }
    }
    state.inFlight.set(fieldId, (state.inFlight.get(fieldId) || 0) + 1);
    contrib.values[field.key] = cloneValue(field, nextValue);
    syncDomValue(rowEl, field, nextValue);
    rowEl.classList?.add?.("is-saving");
    setCardAlert(card, "");
    setCardStatus(card, state, cid, { text: "正在保存…", tone: "saving" });

    try {
      const res = await patchContribution({
        extension_id: contrib.extension_id,
        slot: contrib.slot,
        section_id: contrib.section_id,
        patch: { [field.key]: nextValue },
      }, state.options);

      // Record server-confirmed values monotonically even if a newer optimistic edit is still in flight
      // or the originating host was unmounted mid-flight, so cache & live sibling hosts never snap back stale.
      const prevCommittedSeq = state.committedSeq.get(fieldId) || 0;
      let confirmedValForSelf = nextValue;
      if (nextSeq > prevCommittedSeq) {
        state.committedSeq.set(fieldId, nextSeq);
        confirmedValForSelf = (res && res.values && typeof res.values === "object"
          && Object.prototype.hasOwnProperty.call(res.values, field.key))
          ? coerceFieldValue(field, res.values[field.key])
          : nextValue;
        state.committedValues.set(fieldId, cloneValue(field, confirmedValForSelf));
        bumpFieldVersion(state, fieldId);
      }

      if (state.abort.signal.aborted) {
        if (nextSeq > prevCommittedSeq) {
          const syncedValues = { [field.key]: cloneValue(field, confirmedValForSelf) };
          updateCachedContributionValues(contrib.slot, cid, syncedValues, state.options);
          syncSiblingSlotHosts(state.host, contrib.slot, cid, syncedValues, state.options);
          invalidateDiagnosticsCache();
          dispatchCustomEvent("companion:cep-contribution-saved", {
            extension_id: contrib.extension_id,
            slot: contrib.slot,
            section_id: contrib.section_id,
            key: field.key,
            value: syncedValues[field.key],
          });
        }
        return true;
      }

      if (state.seq.get(fieldId) !== nextSeq) {
        if (nextSeq > prevCommittedSeq) {
          const syncedSelf = { [field.key]: cloneValue(field, confirmedValForSelf) };
          updateCachedContributionValues(contrib.slot, cid, syncedSelf, state.options);
          syncSiblingSlotHosts(state.host, contrib.slot, cid, syncedSelf, state.options);
          // If a newer edit already failed and rolled back while this earlier request was still in flight,
          // and no other edit for this field remains in flight, reconcile BOTH model and DOM in lockstep
          // unless the user has actively diverged from the current field value; otherwise enqueue
          // deferredSiblingSync so clean blur still converges to committedValues.
          if ((state.inFlight.get(fieldId) || 0) <= 1) {
            const hasDiverged = hasLiveDivergedDraft(state, rowEl, field, fieldId, contrib.values[field.key]);
            if (!hasDiverged) {
              state.deferredSiblingSync?.delete?.(fieldId);
              contrib.values[field.key] = cloneValue(field, confirmedValForSelf);
              setFieldError(rowEl, "");
              syncDomValue(rowEl, field, confirmedValForSelf);
              if (!card?.querySelector?.(".cep-v25-field.is-error")) {
                setCardAlert(card, "");
              }
            } else {
              if (!state.deferredSiblingSync) state.deferredSiblingSync = new Set();
              state.deferredSiblingSync.add(fieldId);
            }
          }
        }
        return true;
      }

      const selfHasLiveDraft = hasLiveDivergedDraft(state, rowEl, field, fieldId, nextValue);
      const otherCardInFlight = countCardInFlight(state, cid) > 1;

      contrib.values[field.key] = cloneValue(field, confirmedValForSelf);
      state.deferredSiblingSync?.delete?.(fieldId);
      const syncedValues = { [field.key]: cloneValue(field, confirmedValForSelf) };
      if (res && res.values && typeof res.values === "object") {
        for (const f of contrib.fields) {
          if (Object.prototype.hasOwnProperty.call(res.values, f.key)) {
            const otherFieldId = `${cid}::${f.key}`;
            const fRow = card.querySelector?.(`[data-cep-field="${escapeAttrValue(f.key)}"]`);
            if (f.key !== field.key) {
              const otherInFlight = (state.inFlight.get(otherFieldId) || 0) > 0;
              const otherPending = state.timers.has(otherFieldId);
              const otherMutated = (state.fieldVersion.get(otherFieldId) || 0) !== (startVersions.get(otherFieldId) || 0);
              if (startBusy.has(otherFieldId) || otherInFlight || otherPending || otherMutated) {
                continue;
              }
              const fVal = coerceFieldValue(f, res.values[f.key]);
              state.committedValues.set(otherFieldId, cloneValue(f, fVal));
              bumpFieldVersion(state, otherFieldId);
              syncedValues[f.key] = cloneValue(f, fVal);
              if (!fRow || !hasActiveLocalDraft(fRow, f)) {
                state.deferredSiblingSync?.delete?.(otherFieldId);
                contrib.values[f.key] = fVal;
                if (fRow) {
                  setFieldError(fRow, "");
                  syncDomValue(fRow, f, fVal);
                }
              } else {
                if (!state.deferredSiblingSync) state.deferredSiblingSync = new Set();
                state.deferredSiblingSync.add(otherFieldId);
              }
              continue;
            }
            const fVal = coerceFieldValue(f, res.values[f.key]);
            contrib.values[f.key] = fVal;
            state.committedValues.set(otherFieldId, cloneValue(f, fVal));
            syncedValues[f.key] = cloneValue(f, fVal);
            if (fRow && !selfHasLiveDraft) {
              setFieldError(fRow, "");
              syncDomValue(fRow, f, fVal);
            }
          }
        }
      }
      updateCachedContributionValues(contrib.slot, cid, syncedValues, state.options);
      syncSiblingSlotHosts(state.host, contrib.slot, cid, syncedValues, state.options);
      invalidateDiagnosticsCache();
      if (!otherCardInFlight) {
        if (!selfHasLiveDraft) {
          rowEl.classList?.remove?.("is-saving");
          setCardStatus(card, state, cid, {
            text: res?.message ? String(res.message) : "已同步",
            tone: "ok",
            autoClearMs: 2200,
          });
        } else {
          setCardStatus(card, state, cid, { text: "" });
        }
      }
      dispatchCustomEvent("companion:cep-contribution-saved", {
        extension_id: contrib.extension_id,
        slot: contrib.slot,
        section_id: contrib.section_id,
        key: field.key,
        value: contrib.values[field.key],
      });
      return true;
    } catch (err) {
      if (state.seq.get(fieldId) !== nextSeq) return false;
      const errMsg = extractErrorMessage(err, `未能保存「${field.label}」，已自动恢复原值。`);
      if (state.abort.signal.aborted) {
        emitToast(errMsg, state.options);
        return false;
      }
      // Clean rollback to the last server-confirmed committed value (never an intermediate rejected edit)
      const rollbackValue = state.committedValues.has(fieldId)
        ? cloneValue(field, state.committedValues.get(fieldId))
        : currentValue;
      const selfHasLiveDraft = hasLiveDivergedDraft(state, rowEl, field, fieldId, nextValue);
      const otherCardInFlight = countCardInFlight(state, cid) > 1;
      bumpFieldVersion(state, fieldId);
      contrib.values[field.key] = rollbackValue;
      rowEl.classList?.remove?.("is-saving");
      if (!selfHasLiveDraft) {
        state.deferredSiblingSync?.delete?.(fieldId);
        syncDomValue(rowEl, field, rollbackValue);
        setFieldError(rowEl, errMsg, "server");
        if (!otherCardInFlight) {
          setCardStatus(card, state, cid, { text: "已回滚", tone: "risk", autoClearMs: 3200 });
        }
      } else if (!otherCardInFlight) {
        setCardStatus(card, state, cid, { text: "保存失败", tone: "risk", autoClearMs: 3200 });
      }
      setCardAlert(card, errMsg);
      emitToast(errMsg, state.options);
      return false;
    } finally {
      const rem = (state.inFlight.get(fieldId) || 1) - 1;
      if (rem <= 0) {
        state.inFlight.delete(fieldId);
        if (!state.abort.signal.aborted) {
          rowEl.classList?.remove?.("is-saving");
          if (
            !state.timers.has(fieldId)
            && state.deferredSiblingSync?.has(fieldId)
            && state.committedValues?.has(fieldId)
            && !hasActiveLocalDraft(rowEl, field)
          ) {
            state.deferredSiblingSync.delete(fieldId);
            const committedVal = cloneValue(field, state.committedValues.get(fieldId));
            contrib.values[field.key] = committedVal;
            bumpFieldVersion(state, fieldId);
            setFieldError(rowEl, "");
            syncDomValue(rowEl, field, committedVal);
            if (!card?.querySelector?.(".cep-v25-field.is-error")) {
              setCardAlert(card, "");
            }
          }
        }
      } else {
        state.inFlight.set(fieldId, rem);
      }
      clearStaleCardSavingPill(card, state, cid);
      notifyIfSlotSettled(state);
    }
  }

  function scheduleDebouncedPatch(contrib, field, nextRaw, delayMs, ctx) {
    const fieldId = `${contrib.contribution_id}::${field.key}`;
    bumpFieldVersion(ctx.state, fieldId);
    const prevTimer = ctx.state.timers.get(fieldId);
    if (prevTimer) clearTimeout(prevTimer);
    const tid = setTimeout(() => {
      ctx.state.timers.delete(fieldId);
      void commitFieldPatch(contrib, field, nextRaw, ctx);
    }, delayMs);
    tid?.unref?.();
    ctx.state.timers.set(fieldId, tid);
  }

  function flushDebouncedPatch(contrib, field, nextRaw, ctx) {
    const fieldId = `${contrib.contribution_id}::${field.key}`;
    const prevTimer = ctx.state.timers.get(fieldId);
    if (prevTimer) {
      clearTimeout(prevTimer);
      ctx.state.timers.delete(fieldId);
    }
    return commitFieldPatch(contrib, field, nextRaw, ctx);
  }

  function buildFieldControl(contrib, field, state, card) {
    const disabled = Boolean(contrib.readonly || field.readonly || contrib.values_error);
    const row = createEl("div", `cep-v25-field cep-v25-field--${field.type}`);
    row.dataset.cepField = field.key;
    row.dataset.cepFieldType = field.type;
    if (disabled) row.classList.add("is-readonly");

    const copy = createEl("div", "cep-v25-field-copy");
    const labelRow = createEl("div", "cep-v25-field-label-row");
    const mountPrefix = state.mountId ? `m${state.mountId}-` : "";
    const labelId = `cep-v25-lbl-${mountPrefix}${contrib.extension_id}-${contrib.section_id}-${field.key}`.replace(/[^a-zA-Z0-9_-]/g, "_");
    const labelEl = createEl(field.type === "enum" ? "span" : "label", "cep-v25-field-label", field.label);
    labelEl.id = labelId;
    labelRow.append(labelEl);

    if (field.badge) {
      labelRow.append(createEl("span", "cep-v25-field-badge", field.badge));
    }
    if (field.laya_head) {
      labelRow.append(createEl("span", "cep-v25-head-tag", field.laya_head));
    }
    if (field.restart_required) {
      labelRow.append(createEl("span", "cep-v25-restart-tag", "重启后生效"));
    }
    copy.append(labelRow);

    if (field.description) {
      const descEl = createEl("p", "cep-v25-field-desc", field.description);
      descEl.id = `${labelId}-desc`;
      copy.append(descEl);
    }

    const controlWrap = createEl("div", "cep-v25-field-control");
    const currentValue = contrib.values[field.key];
    const ctx = { state, card, rowEl: row };
    const listenerSignal = state.renderAbort?.signal || state.abort.signal;
    const on = (el, type, fn) => el.addEventListener(type, fn, { signal: listenerSignal });

    if (field.type === "bool") {
      const sw = createEl("button", "cep-v25-switch-btn");
      sw.type = "button";
      sw.id = `${labelId}-input`;
      labelEl.htmlFor = sw.id;
      sw.setAttribute("role", "switch");
      sw.setAttribute("aria-checked", String(Boolean(currentValue)));
      sw.setAttribute("aria-labelledby", labelId);
      if (field.description) sw.setAttribute("aria-describedby", `${labelId}-desc`);
      sw.disabled = disabled;
      sw.dataset.cepInput = field.key;
      const stateText = createEl("span", "cep-v25-switch-state", currentValue ? "已开启" : "已关闭");
      const track = createEl("span", "cep-v25-switch-track");
      track.setAttribute("aria-hidden", "true");
      sw.append(stateText, track);
      on(sw, "click", () => {
        if (disabled) return;
        const nextVal = !Boolean(contrib.values[field.key]);
        void commitFieldPatch(contrib, field, nextVal, ctx);
      });
      controlWrap.append(sw);
    } else if (field.type === "enum") {
      const seg = createEl("div", "cep-v25-seg");
      seg.setAttribute("role", "radiogroup");
      seg.setAttribute("aria-labelledby", labelId);
      if (field.description) seg.setAttribute("aria-describedby", `${labelId}-desc`);
      const segBtns = [];
      const hasMatchedOpt = field.options.some(o => String(currentValue) === o.value);
      for (let idx = 0; idx < field.options.length; idx += 1) {
        const opt = field.options[idx];
        const active = String(currentValue) === opt.value;
        const btn = createEl("button", `cep-v25-seg-btn${active ? " is-active" : ""}`, opt.label);
        btn.type = "button";
        btn.setAttribute("role", "radio");
        btn.setAttribute("aria-checked", String(active));
        btn.tabIndex = (active || (!hasMatchedOpt && idx === 0)) ? 0 : -1;
        btn.dataset.cepInput = field.key;
        btn.dataset.cepOptionValue = opt.value;
        if (opt.description) btn.title = opt.description;
        btn.disabled = disabled;
        on(btn, "click", () => {
          if (disabled) return;
          void commitFieldPatch(contrib, field, opt.value, ctx);
        });
        segBtns.push(btn);
        seg.append(btn);
      }
      if (!disabled && segBtns.length > 1) {
        on(seg, "keydown", ev => {
          const idx = segBtns.indexOf(ev.target);
          if (idx < 0) return;
          let nextIdx = -1;
          if (ev.key === "ArrowRight" || ev.key === "ArrowDown") {
            nextIdx = (idx + 1) % segBtns.length;
          } else if (ev.key === "ArrowLeft" || ev.key === "ArrowUp") {
            nextIdx = (idx - 1 + segBtns.length) % segBtns.length;
          } else if (ev.key === "Home") {
            nextIdx = 0;
          } else if (ev.key === "End") {
            nextIdx = segBtns.length - 1;
          }
          if (nextIdx < 0) return;
          ev.preventDefault();
          const targetBtn = segBtns[nextIdx];
          targetBtn?.focus?.();
          const nextOptVal = targetBtn?.dataset?.cepOptionValue;
          if (typeof nextOptVal === "string") {
            void commitFieldPatch(contrib, field, nextOptVal, ctx);
          }
        });
      }
      controlWrap.append(seg);
      const activeOpt = field.options.find(o => o.value === String(currentValue));
      const enumDesc = createEl("p", "cep-v25-enum-desc", activeOpt?.description || "");
      enumDesc.dataset.cepEnumDesc = field.key;
      enumDesc.hidden = !activeOpt?.description;
      controlWrap.append(enumDesc);
    } else if (field.type === "select") {
      const selWrap = createEl("div", "cep-v25-select-wrap");
      const sel = createEl("select", "cep-v25-select");
      sel.id = `${labelId}-input`;
      labelEl.htmlFor = sel.id;
      sel.setAttribute("aria-labelledby", labelId);
      if (field.description) sel.setAttribute("aria-describedby", `${labelId}-desc`);
      sel.disabled = disabled;
      sel.dataset.cepInput = field.key;
      for (const opt of field.options) {
        const o = document.createElement("option");
        o.value = opt.value;
        o.textContent = opt.label;
        sel.append(o);
      }
      sel.value = String(currentValue ?? "");
      on(sel, "change", () => {
        if (disabled) return;
        void commitFieldPatch(contrib, field, sel.value, ctx);
      });
      selWrap.append(sel);
      controlWrap.append(selWrap);
    } else if (field.type === "number") {
      const numWrap = createEl("div", "cep-v25-number-wrap");
      const hasRange = field.min !== null && field.max !== null && field.max > field.min;
      const numInput = createEl("input", "cep-v25-input cep-v25-number-input");
      numInput.type = "number";
      numInput.id = `${labelId}-input`;
      labelEl.htmlFor = numInput.id;
      numInput.setAttribute("aria-labelledby", labelId);
      if (field.description) numInput.setAttribute("aria-describedby", `${labelId}-desc`);
      numInput.value = String(currentValue ?? "");
      if (field.min !== null) numInput.min = String(field.min);
      if (field.max !== null) numInput.max = String(field.max);
      numInput.step = field.step !== null ? String(field.step) : (field.integer ? "1" : "any");
      numInput.disabled = disabled;
      numInput.dataset.cepInput = field.key;

      let rangeInput = null;
      if (hasRange) {
        rangeInput = createEl("input", "cep-v25-range");
        rangeInput.type = "range";
        rangeInput.min = String(field.min);
        rangeInput.max = String(field.max);
        rangeInput.step = field.step !== null ? String(field.step) : (field.integer ? "1" : String(Number(((field.max - field.min) / 100).toPrecision(2)) || 0.1));
        rangeInput.value = String(currentValue ?? field.min);
        rangeInput.disabled = disabled;
        rangeInput.setAttribute("aria-label", `${field.label} 滑块`);
        if (field.description) rangeInput.setAttribute("aria-describedby", `${labelId}-desc`);
        rangeInput.dataset.cepRange = field.key;
        on(rangeInput, "input", () => {
          numInput.value = rangeInput.value;
          setFieldError(row, "");
          scheduleDebouncedPatch(contrib, field, rangeInput.value, NUMBER_DEBOUNCE_MS, ctx);
        });
        on(rangeInput, "change", () => {
          numInput.value = rangeInput.value;
          void flushDebouncedPatch(contrib, field, rangeInput.value, ctx);
        });
        on(rangeInput, "blur", () => {
          void flushDebouncedPatch(contrib, field, numInput.value, ctx);
        });
        numWrap.append(rangeInput);
      }

      const box = createEl("div", "cep-v25-number-box");
      box.append(numInput);
      if (field.unit) {
        box.append(createEl("span", "cep-v25-unit", field.unit));
      }
      numWrap.append(box);

      on(numInput, "input", () => {
        if (rangeInput && numInput.value !== "" && Number.isFinite(Number(numInput.value))) {
          rangeInput.value = numInput.value;
        }
        const check = validateFieldValue(field, numInput.value);
        if (!check.ok) {
          cancelDebouncedPatch(contrib, field, ctx);
          setFieldError(row, check.error);
          return;
        }
        setFieldError(row, "");
        scheduleDebouncedPatch(contrib, field, numInput.value, NUMBER_DEBOUNCE_MS, ctx);
      });
      on(numInput, "change", () => {
        void flushDebouncedPatch(contrib, field, numInput.value, ctx);
      });
      on(numInput, "blur", () => {
        void flushDebouncedPatch(contrib, field, numInput.value, ctx);
      });
      on(numInput, "keydown", ev => {
        if (ev.key === "Enter") {
          ev.preventDefault();
          void flushDebouncedPatch(contrib, field, numInput.value, ctx);
        }
      });

      controlWrap.append(numWrap);
      if (field.min !== null || field.max !== null) {
        const boundsText = field.min !== null && field.max !== null
          ? `范围 ${field.min} – ${field.max}${field.unit}`
          : field.min !== null
            ? `最小 ${field.min}${field.unit}`
            : `最大 ${field.max}${field.unit}`;
        controlWrap.append(createEl("span", "cep-v25-bounds-hint", boundsText));
      }
    } else if (field.type === "text") {
      const textWrap = createEl("div", "cep-v25-text-wrap");
      const input = createEl(field.multiline ? "textarea" : "input", `cep-v25-input${field.multiline ? " cep-v25-textarea" : ""}`);
      if (!field.multiline) input.type = "text";
      else input.rows = 3;
      input.id = `${labelId}-input`;
      labelEl.htmlFor = input.id;
      input.setAttribute("aria-labelledby", labelId);
      if (field.description) input.setAttribute("aria-describedby", `${labelId}-desc`);
      input.value = String(currentValue ?? "");
      if (field.placeholder) input.placeholder = field.placeholder;
      if (field.max_length !== null) input.maxLength = field.max_length;
      input.disabled = disabled;
      input.dataset.cepInput = field.key;
      textWrap.append(input);

      let counter = null;
      if (field.max_length !== null) {
        counter = createEl("span", "cep-v25-text-count", `${input.value.length} / ${field.max_length}`);
        counter.dataset.cepTextCount = field.key;
        textWrap.append(counter);
      }

      let textComposing = false;
      const handleTextInput = ev => {
        if (counter && field.max_length !== null) {
          counter.textContent = `${input.value.length} / ${field.max_length}`;
        }
        if (textComposing || ev?.isComposing) return;
        const check = validateFieldValue(field, input.value);
        if (!check.ok) {
          cancelDebouncedPatch(contrib, field, ctx);
          setFieldError(row, check.error);
          return;
        }
        setFieldError(row, "");
        scheduleDebouncedPatch(contrib, field, input.value, TEXT_DEBOUNCE_MS, ctx);
      };
      on(input, "compositionstart", () => {
        textComposing = true;
        input._cepComposing = true;
      });
      on(input, "compositionend", () => {
        textComposing = false;
        input._cepComposing = false;
        handleTextInput();
      });
      on(input, "input", handleTextInput);
      on(input, "blur", () => {
        textComposing = false;
        input._cepComposing = false;
        void flushDebouncedPatch(contrib, field, input.value, ctx);
      });
      if (!field.multiline) {
        on(input, "keydown", ev => {
          if (textComposing || ev.isComposing || ev.keyCode === 229) return;
          if (ev.key === "Enter") {
            ev.preventDefault();
            void flushDebouncedPatch(contrib, field, input.value, ctx);
          }
        });
      }
      controlWrap.append(textWrap);
    } else if (field.type === "tags") {
      const tagsWrap = createEl("div", "cep-v25-tags-wrap");
      const chipsWrap = createEl("div", "cep-v25-tags-chips");
      chipsWrap.dataset.cepTagsChips = field.key;

      if (!disabled) {
        on(chipsWrap, "click", ev => {
          const rm = ev.target?.closest?.(".cep-v25-tag-remove");
          if (!rm || !chipsWrap.contains(rm)) return;
          const tagText = rm.dataset?.cepTagValue;
          if (typeof tagText !== "string") return;
          const hadFocus = typeof document !== "undefined" && document.activeElement === rm;
          const prevButtons = Array.from(chipsWrap.querySelectorAll(".cep-v25-tag-remove"));
          const removedIdx = prevButtons.indexOf(rm);
          const cur = Array.isArray(contrib.values[field.key]) ? contrib.values[field.key] : [];
          const next = cur.filter(item => item !== tagText);
          void commitFieldPatch(contrib, field, next, ctx);
          if (hadFocus) {
            const nextButtons = Array.from(chipsWrap.querySelectorAll(".cep-v25-tag-remove"));
            const focusTarget = nextButtons[Math.min(Math.max(0, removedIdx), nextButtons.length - 1)]
              || row.querySelector(".cep-v25-tags-input");
            focusTarget?.focus?.({ preventScroll: true });
          }
        });
      }

      const renderTags = list => {
        if (typeof chipsWrap.replaceChildren === "function") chipsWrap.replaceChildren();
        else chipsWrap.innerHTML = "";
        for (const tagText of list) {
          const chip = createEl("span", "cep-v25-tag-chip");
          chip.append(createEl("span", "", tagText));
          if (!disabled) {
            const rm = createEl("button", "cep-v25-tag-remove", "×");
            rm.type = "button";
            rm.dataset.cepTagValue = tagText;
            rm.setAttribute("aria-label", `移除标签 ${tagText}`);
            chip.append(rm);
          }
          chipsWrap.append(chip);
        }
      };
      chipsWrap._renderTags = renderTags;
      renderTags(Array.isArray(currentValue) ? currentValue : []);
      tagsWrap.append(chipsWrap);

      if (!disabled) {
        const addRow = createEl("div", "cep-v25-tags-add");
        const addInput = createEl("input", "cep-v25-input cep-v25-tags-input");
        addInput.type = "text";
        addInput.id = `${labelId}-input`;
        labelEl.htmlFor = addInput.id;
        if (field.description) addInput.setAttribute("aria-describedby", `${labelId}-desc`);
        addInput.placeholder = field.placeholder || "输入标签后回车添加…";
        if (field.max_item_length !== null) addInput.maxLength = field.max_item_length;
        addInput.dataset.cepInput = field.key;
        const addBtn = createEl("button", "cep-v25-btn", "添加");
        addBtn.type = "button";
        const pushTag = (raw, { fromInput = true } = {}) => {
          const clean = String(raw ?? "").trim();
          if (!clean) return;
          const cur = Array.isArray(contrib.values[field.key]) ? contrib.values[field.key] : [];
          if (cur.includes(clean)) {
            setFieldError(row, "");
            if (fromInput) addInput.value = "";
            return;
          }
          const next = [...cur, clean];
          const check = validateFieldValue(field, next);
          if (!check.ok) {
            setFieldError(row, check.error);
            return;
          }
          setFieldError(row, "");
          if (fromInput) addInput.value = "";
          void commitFieldPatch(contrib, field, next, ctx);
        };
        let tagsComposing = false;
        on(addInput, "compositionstart", () => { tagsComposing = true; });
        on(addInput, "compositionend", () => { tagsComposing = false; });
        on(addInput, "blur", () => { tagsComposing = false; });
        on(addBtn, "click", () => pushTag(addInput.value, { fromInput: true }));
        on(addInput, "keydown", ev => {
          if (tagsComposing || ev.isComposing || ev.keyCode === 229) return;
          if (ev.key === "Enter") {
            ev.preventDefault();
            pushTag(addInput.value, { fromInput: true });
          }
        });
        addRow.append(addInput, addBtn);
        tagsWrap.append(addRow);

        if (field.suggestions.length) {
          const sugRow = createEl("div", "cep-v25-tags-suggestions");
          for (const sug of field.suggestions) {
            const sugBtn = createEl("button", "cep-v25-tag-sug", `+ ${sug}`);
            sugBtn.type = "button";
            on(sugBtn, "click", () => pushTag(sug, { fromInput: false }));
            sugRow.append(sugBtn);
          }
          tagsWrap.append(sugRow);
        }
      }
      controlWrap.append(tagsWrap);
    }

    const fieldError = createEl("p", "cep-v25-field-error");
    fieldError.setAttribute("role", "alert");
    fieldError.dataset.cepFieldError = field.key;
    fieldError.hidden = true;

    row.append(copy, controlWrap, fieldError);
    return row;
  }

  function contributionsRenderSignature(items) {
    if (!Array.isArray(items) || !items.length) return "";
    try {
      return JSON.stringify(items);
    } catch {
      return "";
    }
  }

  async function mountSlot(host, slot, options = {}) {
    if (!host || !ALLOWED_SLOT_SET.has(slot)) {
      if (host) clearHostEmpty(host);
      return [];
    }
    const store = resolveCacheStore(options);
    const prevState = hostStates.get(host);
    const canRefreshInPlace = Boolean(
      prevState
      && !prevState.abort?.signal?.aborted
      && prevState.slot === slot
      && resolveCacheStore(prevState.options) === store,
    );

    let state;
    let hadInitialRender = false;
    if (canRefreshInPlace) {
      state = prevState;
      state.options = options;
      state.refreshSeq = (state.refreshSeq || 0) + 1;
      hadInitialRender = Array.isArray(state.items) && state.items.length > 0 && host.childElementCount > 0;
    } else {
      unmountSlot(host);
      const abort = new AbortController();
      const cached = store.slotCache.get(slot);
      const cachedItems = cached && !cached.unsupported ? cached.items : null;
      const initialItems = cachedItems ? cloneContributionItems(cachedItems) : [];
      const mountId = (nextMountId += 1);
      state = {
        mountId,
        host,
        slot,
        abort,
        refreshSeq: 1,
        timers: new Map(),
        fadeTimers: new Map(),
        seq: new Map(),
        inFlight: new Map(),
        fieldVersion: new Map(),
        committedValues: new Map(),
        committedSeq: new Map(),
        deferredSiblingSync: new Set(),
        options,
        sourceCacheItems: cachedItems,
        items: initialItems,
      };
      hostStates.set(host, state);
      activeSlotHosts.add(host);

      // Paint cached items immediately without flicker (or remain completely hidden if empty)
      hadInitialRender = initialItems.length > 0;
      if (hadInitialRender) {
        renderSlotContributions(host, state);
      } else {
        clearHostEmpty(host);
      }
    }

    const abort = state.abort;
    const refreshToken = state.refreshSeq;
    const startMutationGen = store.slotMutationGen.get(slot) || 0;
    const startCacheEpoch = cacheEpoch;
    const startSlotEpoch = slotEpochs.get(slot) || 0;
    const items = await fetchContributions(slot, options);
    if (abort.signal.aborted || hostStates.get(host) !== state || state.refreshSeq !== refreshToken) {
      return items;
    }
    const mutatedWhileFetching = (store.slotMutationGen.get(slot) || 0) !== startMutationGen
      || cacheEpoch !== startCacheEpoch
      || (slotEpochs.get(slot) || 0) !== startSlotEpoch;
    const currentRenderedSig = hadInitialRender ? contributionsRenderSignature(state.items) : "";
    const sameRenderPayload = Boolean(currentRenderedSig && contributionsRenderSignature(items) === currentRenderedSig);
    if (hadInitialRender && (items === state.sourceCacheItems || sameRenderPayload || mutatedWhileFetching || isSingleSlotBusy(host))) {
      if (sameRenderPayload) state.sourceCacheItems = items;
      return items;
    }
    for (const tid of state.timers.values()) clearTimeout(tid);
    state.timers.clear();
    for (const tid of state.fadeTimers.values()) clearTimeout(tid);
    state.fadeTimers.clear();
    state.committedValues.clear();
    state.committedSeq.clear();
    state.deferredSiblingSync?.clear?.();
    state.sourceCacheItems = items;
    state.items = cloneContributionItems(items);
    renderSlotContributions(host, state);
    return items;
  }

  function unmountDiagnostics(host) {
    if (!host) return;
    const prev = diagStates.get(host);
    if (!prev) return;
    prev.renderAbort?.abort?.();
    prev.abort?.abort?.();
    diagStates.delete(host);
  }

  function renderDiagnostics(host, state) {
    if (!host || state.abort.signal.aborted) return;
    state.renderAbort?.abort?.();
    state.renderAbort = null;
    const extensions = Array.isArray(state.data?.extensions) ? state.data.extensions : [];
    const fetchError = String(state.data?.fetch_error || "").trim();
    if (!extensions.length && !fetchError) {
      clearHostEmpty(host);
      return;
    }
    state.renderAbort = new AbortController();
    const listenerSignal = state.renderAbort.signal;

    const store = resolveCacheStore(state.options);
    const wasHydrated = store.hydratedSlots?.has(state.slot);
    if (wasHydrated) host.classList?.add?.("is-cep-warm");
    else host.classList?.remove?.("is-cep-warm");
    host.hidden = false;
    host.setAttribute("data-cep-rendered", "true");
    store.hydratedSlots?.add?.(state.slot);
    if (typeof host.replaceChildren === "function") host.replaceChildren();
    else host.innerHTML = "";

    const summary = state.data.summary || {
      total: extensions.length,
      ready: extensions.filter(e => e.status === "ready").length,
      needs_authorization: extensions.filter(e => e.status === "needs_authorization").length,
      error: extensions.filter(e => e.status === "error").length,
      incompatible: extensions.filter(e => e.status === "incompatible").length,
    };
    const invalidSelection = state.data?.scope === "invalid_selection" || Boolean(state.data?.selection_error);
    const selErrCode = String(state.data?.selection_error?.code || "").trim();
    const selErrMsg = String(state.data?.selection_error?.message || "").trim();
    const invalidSelectionHint = (selErrCode === "target_not_found" || selErrCode === "persona_not_resolved")
      ? "当前所选私聊窗口暂无法确认角色（请先在该私聊完成一次对话后再试），以下仅反映全局协议健康。"
      : (selErrMsg && !/^[a-z0-9_.-]+$/i.test(selErrMsg)
        ? `${selErrMsg}（以下仅反映全局协议健康）`
        : "当前所选私聊窗口暂无法核验授权，以下仅反映全局协议健康；请确认窗口连接后重试。");
    const isAwaitingWindowItem = item => (
      item.status === "ready"
      && (
        item.auth_scope === "window_unselected"
        || (invalidSelection && item.requires_window_grant !== false)
        || (!state.validTarget && String(state.data?.scope || "").trim().toLowerCase() !== "window" && item.requires_window_grant !== false)
      )
    );
    const awaitingWindowCount = extensions.filter(isAwaitingWindowItem).length;
    const verifiedReadyCount = extensions.filter(e => e.status === "ready" && !isAwaitingWindowItem(e)).length;
    const errorTotal = (summary.error || 0) + (summary.incompatible || 0);

    const strip = createEl("section", "cep-diag-strip");
    strip.setAttribute("aria-label", "外部扩展健康与联动诊断");
    strip.dataset.cepDiagnosticsStrip = "true";
    if (state.data?.scope) strip.dataset.cepDiagnosticsScope = state.data.scope;
    if (fetchError) strip.dataset.cepDiagnosticsError = "true";

    const head = createEl("header", "cep-diag-head");
    const headCopy = createEl("div", "cep-diag-head-copy");
    headCopy.append(
      createEl("h4", "cep-diag-title", "扩展健康与联动诊断"),
      createEl(
        "p",
        "cep-diag-subtitle",
        fetchError
          ? "诊断接口返回异常，未能刷新最新状态，请稍后重试。"
          : invalidSelection
            ? invalidSelectionHint
            : awaitingWindowCount > 0 && verifiedReadyCount === 0
              ? "当前未选择私聊窗口，以下仅反映协议接入与全局健康；在顶部选择私聊窗口后将实时核验逐项授权。"
              : "实时反映各扩展的协议握手、能力授权与调用健康状态，异常与缺权绝不显示绿灯。",
      ),
    );

    const headRight = createEl("div", "cep-diag-head-right");
    const counts = createEl("div", "cep-diag-summary");
    if (!fetchError || extensions.length) {
      counts.append(createEl("span", "cep-diag-stat cep-diag-stat--neutral", `共 ${summary.total} 个`));
      if (verifiedReadyCount > 0) {
        counts.append(createEl("span", "cep-diag-stat cep-diag-stat--ok", `已就绪 ${verifiedReadyCount}`));
      }
      if (awaitingWindowCount > 0) {
        counts.append(createEl("span", "cep-diag-stat cep-diag-stat--neutral", `已接入 ${awaitingWindowCount}`));
      }
      if (summary.needs_authorization > 0) {
        counts.append(createEl("span", "cep-diag-stat cep-diag-stat--warn", `待授权 ${summary.needs_authorization}`));
      }
      if (errorTotal > 0) {
        counts.append(createEl("span", "cep-diag-stat cep-diag-stat--risk", `异常 ${errorTotal}`));
      }
    }

    const refreshBtn = createEl("button", "cep-v25-btn cep-diag-refresh", fetchError ? "重试诊断" : "刷新诊断");
    refreshBtn.type = "button";
    refreshBtn.dataset.cepDiagRefresh = "true";
    refreshBtn.addEventListener("click", async () => {
      const myRefreshSeq = (state.refreshSeq = (state.refreshSeq || 0) + 1);
      refreshBtn.disabled = true;
      refreshBtn.textContent = "正在检测…";
      try {
        if (typeof state.options?.onRefresh === "function") {
          try {
            await state.options.onRefresh();
          } catch {
            /* Continue fetching fresh diagnostics even if permissions sync fails. */
          }
          if (state.abort.signal.aborted || diagStates.get(host) !== state || state.refreshSeq !== myRefreshSeq) return;
        }
        const latestWindowGrants = typeof state.options?.getWindowGrants === "function"
          ? state.options.getWindowGrants()
          : null;
        const fresh = await fetchDiagnostics({
          ...state.options,
          force: true,
          windowGrants: latestWindowGrants,
        });
        if (state.abort.signal.aborted || diagStates.get(host) !== state || state.refreshSeq !== myRefreshSeq) return;
        state.data = fresh;
        renderDiagnostics(host, state);
      } finally {
        if (!state.abort.signal.aborted && diagStates.get(host) === state && state.refreshSeq === myRefreshSeq && refreshBtn.isConnected) {
          refreshBtn.disabled = false;
          refreshBtn.textContent = state.data?.fetch_error ? "重试诊断" : "刷新诊断";
        }
      }
    }, { signal: listenerSignal });

    headRight.append(counts, refreshBtn);
    head.append(headCopy, headRight);
    strip.append(head);

    if (fetchError) {
      const errBanner = createEl("div", "cep-diag-error-banner", fetchError);
      errBanner.setAttribute("role", "alert");
      errBanner.dataset.cepDiagErrorBanner = "true";
      strip.append(errBanner);
      if (!extensions.length) {
        host.append(strip);
        hydrateIcons(host);
        return;
      }
    }

    const list = createEl("div", "cep-diag-list");
    for (const item of extensions) {
      const awaitingWindow = isAwaitingWindowItem(item);
      const baseMeta = DIAG_STATUS_META[item.status] || DIAG_STATUS_META.error;
      const meta = awaitingWindow
        ? (invalidSelection
          ? { label: "已接入 · 窗口待核验", tone: "neutral", fallbackMsg: "当前所选窗口暂未完成角色核验，暂无法确认该窗口逐项授权状态" }
          : { label: "已接入 · 待选窗口", tone: "neutral", fallbackMsg: "协议已接入，请在顶部选择私聊窗口以核验该窗口授权" })
        : baseMeta;
      const card = createEl("article", `cep-diag-item cep-diag-item--${meta.tone}`);
      card.dataset.cepDiagExtension = item.extension_id;
      card.dataset.cepDiagStatus = item.status;
      if (awaitingWindow) card.dataset.cepDiagAwaitingWindow = "true";

      const top = createEl("div", "cep-diag-item-top");
      const nameWrap = createEl("div", "cep-diag-item-identity");
      nameWrap.append(createEl("strong", "cep-diag-item-name", item.display_name));
      if (item.protocol_version) {
        const protoLabel = /^v/i.test(item.protocol_version) ? `CEP ${item.protocol_version}` : `CEP v${item.protocol_version}`;
        nameWrap.append(createEl("span", "cep-v25-version", protoLabel));
      }

      const badge = createEl("span", `cep-diag-badge cep-diag-badge--${meta.tone}`);
      badge.dataset.cepDiagBadge = awaitingWindow ? "awaiting_window" : item.status;
      const dot = createEl("span", "cep-diag-dot");
      dot.setAttribute("aria-hidden", "true");
      badge.append(dot, createEl("span", "", meta.label));

      top.append(nameWrap, badge);
      card.append(top);

      const reasonText = awaitingWindow && (
        !item.message_zh
        || LEGACY_READY_MESSAGES.has(item.message_zh)
        || (invalidSelection && item.message_zh.includes("请在顶部选择私聊窗口"))
      )
        ? meta.fallbackMsg
        : (item.message_zh || meta.fallbackMsg);
      const reason = createEl("p", "cep-diag-reason", reasonText);
      card.append(reason);

      if (item.status === "needs_authorization" && item.missing_capabilities.length) {
        const missingWrap = createEl("div", "cep-diag-missing");
        missingWrap.append(createEl("span", "cep-diag-missing-label", "缺少以下能力授权："));
        const capsList = createEl("div", "cep-diag-missing-caps");
        for (const cap of item.missing_capabilities) {
          const capPill = createEl("span", "cep-diag-cap-pill", capabilityLabel(cap));
          capPill.dataset.cepMissingCap = cap;
          capsList.append(capPill);
        }
        missingWrap.append(capsList);
        card.append(missingWrap);
      }

      if ((item.status === "error" || item.status === "incompatible") && (item.method_name || item.code)) {
        const metaLine = createEl("div", "cep-diag-tech-meta");
        if (item.method_name) {
          metaLine.append(createEl("span", "cep-diag-meta-chip", `接口：${item.method_name}`));
        }
        if (item.code) {
          metaLine.append(createEl("span", "cep-diag-meta-chip", `错误码：${item.code}`));
        }
        card.append(metaLine);
      }

      if (Array.isArray(item.issues) && item.issues.length > 1) {
        const extraIssues = item.issues.filter(i => i.message_zh && i.message_zh !== item.message_zh);
        if (extraIssues.length) {
          const ul = createEl("ul", "cep-diag-subissues");
          for (const sub of extraIssues.slice(0, 4)) {
            ul.append(createEl("li", "", sub.message_zh));
          }
          card.append(ul);
        }
      }

      if (item.status === "needs_authorization") {
        const authIssues = Array.isArray(item.issues)
          ? item.issues.filter(iss => iss && iss.status === "needs_authorization")
          : [];
        const hasWindowGrantIssue = authIssues.length > 0
          ? authIssues.some(iss => !isNonWindowAuthCode(iss.code))
          : !isNonWindowAuthCode(item.code);
        if (hasWindowGrantIssue && typeof state.options?.onGrantAction === "function") {
          const foot = createEl("div", "cep-diag-item-foot");
          const grantBtn = createEl("button", "cep-v25-btn cep-v25-btn--warn", "一键前往授权");
          grantBtn.type = "button";
          grantBtn.dataset.cepDiagGrant = item.extension_id;
          grantBtn.addEventListener("click", () => {
            state.options.onGrantAction(item);
          }, { signal: listenerSignal });
          foot.append(grantBtn);
          card.append(foot);
        } else if (!hasWindowGrantIssue) {
          const foot = createEl("div", "cep-diag-item-foot");
          const hint = createEl("span", "cep-diag-meta-chip cep-diag-meta-chip--warn", "需在宿主账号或扩展凭据配置中完成授权");
          hint.dataset.cepDiagNonWindowAuth = item.code || "non_window_auth";
          foot.append(hint);
          card.append(foot);
        }
      }

      list.append(card);
    }

    strip.append(list);
    host.append(strip);
    hydrateIcons(host);
  }

  function diagnosticsRenderSignature(data, validTarget) {
    if (!data || typeof data !== "object") return "";
    return JSON.stringify({
      scope: data.scope || "",
      selErr: data.selection_error || null,
      fetchError: data.fetch_error || "",
      hasTarget: Boolean(validTarget),
      ext: Array.isArray(data.extensions)
        ? data.extensions.map(e => [
            e.extension_id,
            e.display_name,
            e.status,
            e.code,
            e.message_zh,
            e.method_name,
            e.protocol_version,
            e.auth_scope,
            e.requires_window_grant,
            e.missing_capabilities,
            e.issues,
          ])
        : [],
    });
  }

  async function mountDiagnostics(host, options = {}) {
    if (!host) return normalizeDiagnosticsPayload({ extensions: [] });
    unmountDiagnostics(host);
    const abort = new AbortController();
    const store = resolveCacheStore(options);
    const extensionId = typeof options.extensionId === "string" ? options.extensionId.trim() : "";
    const validTarget = normalizeDiagTarget(options.target);
    const cached = !store.diagUnsupported ? store.diagCache.get(diagCacheKey(extensionId, validTarget)) : null;
    const state = {
      abort,
      refreshSeq: 0,
      options,
      validTarget,
      data: cached?.data ? reconcileDiagnosticsWithWindow(cached.data, options) : null,
    };
    diagStates.set(host, state);

    let initialRenderedSig = "";
    if (state.data && state.data.extensions.length) {
      renderDiagnostics(host, state);
      initialRenderedSig = diagnosticsRenderSignature(state.data, validTarget);
    } else {
      clearHostEmpty(host);
    }

    const myRefreshSeq = (state.refreshSeq += 1);
    const fresh = await fetchDiagnostics(options);
    if (abort.signal.aborted || diagStates.get(host) !== state || state.refreshSeq !== myRefreshSeq) {
      return state.data || fresh;
    }
    state.data = fresh;
    const freshSig = diagnosticsRenderSignature(fresh, validTarget);
    if (!initialRenderedSig || freshSig !== initialRenderedSig) {
      renderDiagnostics(host, state);
    }
    return fresh;
  }

  function invalidateCache(slot) {
    if (typeof window !== "undefined") {
      try {
        window.CompanionProduct?.invalidateGetCache?.(slot === "diagnostics" ? "cep/diagnostics" : "cep/");
      } catch {}
    }
    if (!slot) {
      cacheEpoch += 1;
      diagEpoch += 1;
      slotEpochs.clear();
      globalCacheStore = createCacheStore();
      return;
    }
    if (slot === "diagnostics") {
      diagEpoch += 1;
      syncStoreEpochs(globalCacheStore);
      return;
    }
    const next = (slotEpochs.get(slot) || 0) + 1;
    slotEpochs.set(slot, next);
    syncStoreEpochs(globalCacheStore);
  }

  function resetForTesting() {
    for (const entry of Array.from(idleWatchers)) {
      entry.cleanup();
    }
    idleWatchers.clear();
    for (const host of Array.from(activeSlotHosts)) {
      unmountSlot(host);
    }
    activeSlotHosts.clear();
    nextMountId = 0;
    cacheEpoch += 1;
    diagEpoch += 1;
    slotEpochs.clear();
    globalCacheStore = createCacheStore();
  }

  const exported = Object.freeze({
    ROUTES,
    ALLOWED_SLOTS,
    SLOT_META,
    CAPABILITY_LABELS,
    mountSlot,
    unmountSlot,
    isSlotBusy,
    whenSlotIdle,
    mountDiagnostics,
    unmountDiagnostics,
    fetchContributions,
    patchContribution,
    fetchDiagnostics,
    invalidateCache,
    resetForTesting,
    capabilityLabel,
    _extractErrorMessage: extractErrorMessage,
    _isForbiddenFieldKey: isForbiddenFieldKey,
    _validateFieldValue: validateFieldValue,
    _normalizeContributionsPayload: normalizeContributionsPayload,
    _normalizeDiagnosticsPayload: normalizeDiagnosticsPayload,
  });

  if (typeof window !== "undefined") {
    window.CompanionCepSlotRenderer = exported;
  }
})();
