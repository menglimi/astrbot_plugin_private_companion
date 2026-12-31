/* Multi-station quota dashboard & 2-step smart setup wizard workbench.
 * Mounted as the 7th tab ("额度看板") under 模型与连接 (CompanionModelsPage).
 *
 * Rendering architecture:
 * - Decouples persistent `.qw-main` and sibling `.qw-modal-host` so background refreshes,
 *   logo hydration, and card updates NEVER touch or re-animate an open modal.
 * - Mounts `.qw-modal-backdrop` and `.qw-modal` ONCE per open session (entrance keyframes
 *   play once via `.is-entering` and are never re-triggered).
 * - Patches test/save/detect/login/error/step slots in place with zero scroll jump or focus loss.
 * - Preserves full string-HTML `renderPane()` fallback for non-DOM test harnesses. */
"use strict";
window.CompanionQuotaWorkbench = (() => {
  const PENDING_TAB_KEY = "companion-models-pending-tab.v1";

  const ERRORS = {
    quota_config_conflict: "站点配置已在别处更新，请刷新后再保存。",
    quota_config_invalid: "站点参数未通过校验，请核对地址、令牌、阈值或代理格式。",
    quota_config_unreadable: "额度看板配置文件无法读取。",
    quota_http_not_allowed: "默认仅允许 HTTPS 站点；如为内网自建站，请勾选「允许局域网 HTTP」。",
    quota_station_not_found: "未找到指定的站点，请刷新列表。",
    quota_legacy_readonly: "旧版单站投影请前往「感知 → 余额感知」移除，或先点「编辑」保存迁移后再管理。",
    quota_provider_missing: "所选 AstrBot 供应商不存在或未配置接口地址。",
    quota_request_invalid: "额度看板请求参数无效，请刷新后重试。",
    login_2fa_required: "该站点开启了两步验证 (2FA)，请在浏览器登录后手动复制系统访问令牌。",
    login_failed: "站点账号或密码登录失败，请检查后重试。",
    token_exchange_failed: "换取系统访问令牌失败，请手动从站点个人设置复制。",
    ssrf_blocked: "安全策略拦截了该目标地址。",
  };

  const HEALTH_META = {
    normal: { label: "正常", cls: "ok" },
    low: { label: "偏低", cls: "warn" },
    critical: { label: "告急", cls: "risk" },
    error: { label: "异常", cls: "risk" },
    disabled: { label: "停用", cls: "" },
    pending: { label: "待刷新", cls: "" },
  };

  const AWARENESS_MODE_LABELS = {
    primary: "指定主站",
    aggregate_sum: "多站折算汇总",
    any_low: "任一偏低触发",
  };

  const WALLET_ONLY_ADAPTER_IDS = new Set([
    "newapi",
    "newapi_user_id",
    "deepseek",
    "siliconflow",
    "moonshot",
  ]);
  const CAPPED_ONLY_ADAPTER_IDS = new Set(["openai_billing"]);
  const SUBSCRIPTION_SCROLL_THRESHOLD = 3;

  const DEFAULT_SCRIPT_TEMPLATE =
    '({\n' +
    '  request: {\n' +
    '    url: "{{baseUrl}}/user/balance",\n' +
    '    method: "GET",\n' +
    '    headers: {\n' +
    '      "Authorization": "Bearer {{apiKey}}",\n' +
    '      "User-Agent": "astrbot_plugin_private_companion"\n' +
    '    }\n' +
    '  },\n' +
    '  extractor: function(response) {\n' +
    '    return {\n' +
    '      isValid: response.is_active !== false,\n' +
    '      remaining: Number(response.balance),\n' +
    '      unit: "USD"\n' +
    '    };\n' +
    '  }\n' +
    '})';

  const esc = value => String(value ?? "").replace(/[&<>"']/g, ch => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[ch]));

  const SAFE_ICON_DATA_URL_RE = /^data:image\/(png|jpeg|webp|x-icon|gif|svg\+xml);base64,[A-Za-z0-9+/=]+$/i;
  const isSafeIconDataUrl = url => typeof url === "string" && SAFE_ICON_DATA_URL_RE.test(url);
  const iconCache = new Map(); // `${id}:${version}` -> verified raster or sanitized static-SVG data_url (NEVER stores empty/false!)
  const iconBackoff = new Map(); // stationId -> retryAfterTimestampMs (short cooldown on transient miss)
  const iconInflight = new Map(); // `${id}:${version}` -> Promise<string>
  const ICON_BACKOFF_MS = 30_000;
  const BG_SYNC_DELAY_MS = 2500;
  const LOGO_STORE_PREFIX = "companion-qw-logo.v1:";
  const LOGO_STORE_INDEX_KEY = "companion-qw-logo.v1:index";
  const LOGO_STORE_MAX_ENTRIES = 32;
  const LOGO_STORE_MAX_BYTES = 2 * 1024 * 1024;
  const LOGO_STORE_SINGLE_MAX_BYTES = 1_536 * 1024;

  function safeStorage() {
    try {
      if (typeof localStorage !== "undefined" && localStorage && typeof localStorage.getItem === "function") {
        return localStorage;
      }
    } catch {}
    return null;
  }

  function readLogoIndex(storage) {
    try {
      const raw = storage.getItem(LOGO_STORE_INDEX_KEY);
      if (!raw) return [];
      const parsed = JSON.parse(raw);
      return Array.isArray(parsed)
        ? parsed.filter(item => item && typeof item.id === "string" && item.id)
        : [];
    } catch {
      return [];
    }
  }

  function writeLogoIndex(storage, entries) {
    try {
      storage.setItem(LOGO_STORE_INDEX_KEY, JSON.stringify(entries));
    } catch {}
  }

  function readStoredLogo(stationId, version) {
    if (!stationId || !version) return "";
    const storage = safeStorage();
    if (!storage) return "";
    try {
      const raw = storage.getItem(LOGO_STORE_PREFIX + stationId);
      if (!raw) return "";
      const parsed = JSON.parse(raw);
      if (!parsed || parsed.v !== version || !isSafeIconDataUrl(parsed.dataUrl)) return "";
      return parsed.dataUrl;
    } catch {
      return "";
    }
  }

  function writeStoredLogo(stationId, version, dataUrl) {
    if (!stationId || !version || !isSafeIconDataUrl(dataUrl)) return;
    const storage = safeStorage();
    if (!storage) return;
    const payload = JSON.stringify({ v: version, dataUrl, ts: Date.now() });
    if (payload.length > LOGO_STORE_SINGLE_MAX_BYTES) return;
    try {
      let index = readLogoIndex(storage).filter(item => item.id !== stationId);
      const entry = { id: stationId, bytes: payload.length, ts: Date.now() };
      index.push(entry);
      index.sort((a, b) => (Number(a.ts) || 0) - (Number(b.ts) || 0));
      let totalBytes = index.reduce((sum, item) => sum + (Number(item.bytes) || 0), 0);
      while (index.length > 1 && (index.length > LOGO_STORE_MAX_ENTRIES || totalBytes > LOGO_STORE_MAX_BYTES)) {
        const evicted = index.shift();
        if (evicted && evicted.id !== stationId) {
          totalBytes -= Number(evicted.bytes) || 0;
          try { storage.removeItem(LOGO_STORE_PREFIX + evicted.id); } catch {}
        }
      }
      storage.setItem(LOGO_STORE_PREFIX + stationId, payload);
      writeLogoIndex(storage, index);
    } catch {
      // QuotaExceededError or sandbox restriction: silently degrade to in-memory cache.
    }
  }

  function removeStoredLogo(stationId) {
    if (!stationId) return;
    const storage = safeStorage();
    if (!storage) return;
    try {
      storage.removeItem(LOGO_STORE_PREFIX + stationId);
      const index = readLogoIndex(storage).filter(item => item.id !== stationId);
      writeLogoIndex(storage, index);
    } catch {}
  }

  function resolveCachedLogo(stationId, version) {
    if (!stationId || !version) return "";
    const cacheKey = `${stationId}:${version}`;
    const mem = iconCache.get(cacheKey);
    if (isSafeIconDataUrl(mem)) return mem;
    const persisted = readStoredLogo(stationId, version);
    if (persisted) {
      iconCache.set(cacheKey, persisted);
      return persisted;
    }
    return "";
  }

  /* Theme-adapted monochrome vector emblems (100% currentColor, zero hardcoded colors)
   * used as graceful fallbacks when an official station's remote icon is offline/unavailable. */
  const OFFICIAL_BRAND_SVGS = {
    deepseek:
      '<svg class="qw-brand-svg" viewBox="0 0 24 24" fill="none" aria-hidden="true">' +
      '<path d="M4.2 14.4c1.3 2.7 4.4 4.4 8 4.4 4.8 0 8.1-2.9 8.6-6.9.2-1.8-.8-3.4-2.5-3.9-1.1-.3-2.1.1-2.9.9-1.2-2.2-3.9-3.6-6.9-3.1-3.1.5-5.3 3-5.3 5.9 0 1 .3 1.9 1 2.7Z" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round"/>' +
      '<circle cx="13.6" cy="11.2" r="1.15" fill="currentColor"/>' +
      '<path d="M3.2 10.6c.8-.9 1.9-1.3 3-1.1" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/>' +
      "</svg>",
    openrouter:
      '<svg class="qw-brand-svg" viewBox="0 0 24 24" fill="none" aria-hidden="true">' +
      '<circle cx="5.5" cy="12" r="2.2" stroke="currentColor" stroke-width="1.8"/>' +
      '<circle cx="18.2" cy="6.5" r="2.1" stroke="currentColor" stroke-width="1.8"/>' +
      '<circle cx="18.2" cy="17.5" r="2.1" stroke="currentColor" stroke-width="1.8"/>' +
      '<path d="M7.7 11.2 16 7.4M7.7 12.8 16 16.6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>' +
      "</svg>",
    siliconflow:
      '<svg class="qw-brand-svg" viewBox="0 0 24 24" fill="none" aria-hidden="true">' +
      '<path d="M5 8.5c2.2-2.2 5.2-2.2 7 0s4.8 2.2 7 0" stroke="currentColor" stroke-width="1.85" stroke-linecap="round"/>' +
      '<path d="M5 12.5c2.2-2.2 5.2-2.2 7 0s4.8 2.2 7 0" stroke="currentColor" stroke-width="1.85" stroke-linecap="round"/>' +
      '<path d="M5 16.5c2.2-2.2 5.2-2.2 7 0s4.8 2.2 7 0" stroke="currentColor" stroke-width="1.85" stroke-linecap="round"/>' +
      "</svg>",
    moonshot:
      '<svg class="qw-brand-svg" viewBox="0 0 24 24" fill="none" aria-hidden="true">' +
      '<path d="M18.6 14.6A7.3 7.3 0 0 1 9.4 5.4a7.4 7.4 0 1 0 9.2 9.2Z" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>' +
      '<path d="M16.8 5.2v3.2M15.2 6.8h3.2" stroke="currentColor" stroke-width="1.65" stroke-linecap="round"/>' +
      "</svg>",
  };
  let wizardOpenSeq = 0;

  function isReducedMotion() {
    if (typeof document === "undefined") return true;
    const motion = document.documentElement?.dataset?.motion;
    if (motion === "off") return true;
    if (motion !== "low" && document.body?.classList?.contains?.("reduce-motion")) return true;
    return typeof matchMedia === "function" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  function supportsCssExitAnimation() {
    return !isReducedMotion() && typeof getComputedStyle === "function";
  }

  function formatMoney(value, displayType, symbol) {
    const n = Number(value);
    if (!Number.isFinite(n)) return { num: "—", unit: "" };
    const dt = String(displayType || "CREDIT").toUpperCase();
    if (dt === "TOKENS") return { num: Math.round(n).toLocaleString("zh-CN"), unit: "tokens" };
    if (dt === "CREDIT") {
      return {
        num: n.toLocaleString("zh-CN", { maximumFractionDigits: 2 }),
        unit: symbol || "credit",
      };
    }
    const sym = symbol || (dt === "USD" ? "$" : "¥");
    return {
      num: n.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }),
      unit: sym,
    };
  }

  function formatSmallCost(value, displayType, symbol) {
    const n = Number(value);
    if (!Number.isFinite(n) || n < 0) return "";
    const dt = String(displayType || "CREDIT").toUpperCase();
    if (dt === "TOKENS") return `${Math.round(n).toLocaleString("zh-CN")} tokens`;
    if (dt === "CREDIT") return `${n.toLocaleString("zh-CN", { maximumFractionDigits: 4 })} ${symbol || "credit"}`;
    const sym = symbol || (dt === "USD" ? "$" : "¥");
    if (n === 0) return `${sym}0`;
    if (n < 0.01) return sym + n.toFixed(6).replace(/0+$/, "").replace(/\.$/, "");
    return sym + n.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 4 });
  }

  function formatShortTime(iso) {
    if (!iso || typeof iso !== "string") return "尚未检查";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso.slice(11, 19) || iso;
    const hh = String(d.getHours()).padStart(2, "0");
    const mm = String(d.getMinutes()).padStart(2, "0");
    const ss = String(d.getSeconds()).padStart(2, "0");
    return `${hh}:${mm}:${ss}`;
  }

  function formatAgo(iso) {
    if (!iso) return "";
    const ms = new Date(iso).getTime();
    if (!Number.isFinite(ms)) return "";
    const diff = Date.now() - ms;
    if (diff < 60_000) return "刚刚";
    const min = Math.floor(diff / 60_000);
    if (min < 60) return `${min} 分钟前`;
    const hr = Math.floor(min / 60);
    if (hr < 24) return `${hr} 小时前`;
    return `${Math.floor(hr / 24)} 天前`;
  }

  function initials(name) {
    const s = String(name || "?").trim();
    if (!s) return "?";
    if (/[\u4e00-\u9fa5]/.test(s[0])) return s.slice(0, 1);
    return s.replace(/[^A-Za-z0-9]/g, "").slice(0, 2).toUpperCase() || "?";
  }

  function consumePendingTab() {
    try {
      if (typeof sessionStorage === "undefined") return false;
      if (sessionStorage.getItem(PENDING_TAB_KEY) === "quota") {
        sessionStorage.removeItem(PENDING_TAB_KEY);
        return true;
      }
    } catch {}
    return false;
  }

  function emptyDraft(overrides = {}) {
    return {
      id: "",
      name: "",
      adapter_id: "newapi",
      enabled: true,
      source_mode: "manual",
      astrbot_provider_id: "",
      base_url: "",
      allow_http: false,
      auth_token: "",
      has_token: false,
      token_hint: "",
      clear_auth_token: false,
      user_id: "",
      user_id_header: "New-Api-User",
      custom_script: DEFAULT_SCRIPT_TEMPLATE,
      proxy_url: "",
      has_proxy: false,
      proxy_hint: "",
      clear_proxy_url: false,
      display_type: "",
      quota_per_unit: "",
      fiat_currency: "",
      fiat_per_base_unit: "",
      conv_units_per_fiat: "",
      conv_discount: "",
      conv_touched: false,
      display_unit_mode: "native",
      interval_sec: 300,
      low_threshold: "",
      low_percent: 10,
      critical_threshold: "",
      participate_in_awareness: false,
      ...overrides,
    };
  }

  function createState() {
    return {
      loaded: false,
      loading: false,
      busy: false,
      refreshingAll: false,
      refreshingId: "",
      autoRefresh: true,
      autoTimer: null,
      bgSyncTimer: null,
      data: null,
      heroCurrency: "",
      heroUnitAnim: false,
      notice: "",
      noticeTone: "", // ok | warn | error | ""
      deleteConfirmId: "",
      awarenessOpen: false,
      awarenessDraft: null,
      awarenessSaving: false,
      expandedSubsIds: new Set(),
      thresholdEdit: null,
      pendingFocus: "",
      wizard: null,
      _dom: null,
      _unitSyncHandler: null,
    };
  }

  function tabBadge(q) {
    const summary = q?.data?.summary;
    if (!summary) return "";
    if (summary.critical_count > 0 || summary.error_count > 0) {
      return `${summary.ok_count}/${summary.total_stations}`;
    }
    return summary.total_stations ? String(summary.total_stations) : "";
  }

  function adapterById(q, id) {
    const list = q?.data?.adapters || [];
    return list.find(item => item.id === id) || list[0] || null;
  }

  function clearBgSyncTimer(q) {
    if (q?.bgSyncTimer) {
      clearTimeout(q.bgSyncTimer);
      q.bgSyncTimer = null;
    }
  }

  function clearAutoTimer(q) {
    if (q?.autoTimer) {
      clearTimeout(q.autoTimer);
      q.autoTimer = null;
    }
    clearBgSyncTimer(q);
  }

  function clearDomTimers(dom) {
    if (!dom) return;
    if (dom.closeTimer) { clearTimeout(dom.closeTimer); dom.closeTimer = null; }
    if (dom.enterTimer) { clearTimeout(dom.enterTimer); dom.enterTimer = null; }
    if (dom.switchTimer) { clearTimeout(dom.switchTimer); dom.switchTimer = null; }
  }

  function detachDom(q) {
    if (!q?._dom) return;
    clearDomTimers(q._dom);
    q._dom = null;
  }

  function getLiveDom(ctx) {
    const dom = ctx?.q?._dom;
    if (!dom || !dom.mountEl || !dom.rootEl) return null;
    if (dom.rootEl.parentNode !== dom.mountEl) {
      clearDomTimers(dom);
      ctx.q._dom = null;
      return null;
    }
    return dom;
  }

  function ensureLiveShell(ctx, mountEl, externalModalHost = null) {
    const q = ctx.q;
    if (
      q._dom
      && q._dom.mountEl === mountEl
      && q._dom.rootEl?.parentNode === mountEl
      && (!externalModalHost || q._dom.modalHost === externalModalHost)
    ) {
      return q._dom;
    }
    detachDom(q);
    mountEl.innerHTML = "";

    const rootEl = document.createElement("div");
    rootEl.className = "qw-root";
    rootEl.setAttribute("data-qw-root", "");

    const mainEl = document.createElement("div");
    mainEl.className = "qw-main";
    mainEl.setAttribute("data-qw-main", "");

    const heroSlot = document.createElement("div");
    heroSlot.className = "qw-hero-slot";
    heroSlot.setAttribute("data-qw-hero-slot", "");

    const gridEl = document.createElement("section");
    gridEl.className = "qw-grid";
    gridEl.setAttribute("data-qw-grid", "");
    gridEl.setAttribute("aria-label", "额度站点列表");

    mainEl.appendChild(heroSlot);
    mainEl.appendChild(gridEl);
    rootEl.appendChild(mainEl);

    let modalHost = externalModalHost;
    if (!modalHost) {
      modalHost = document.createElement("div");
      modalHost.className = "qw-modal-host";
      modalHost.setAttribute("data-qw-modal-host", "");
      modalHost.setAttribute("aria-hidden", "true");
      rootEl.appendChild(modalHost);
    }

    mountEl.appendChild(rootEl);

    q._dom = {
      mountEl,
      rootEl,
      mainEl,
      heroSlot,
      gridEl,
      modalHost,
      modal: null,
      closeTimer: null,
      enterTimer: null,
      switchTimer: null,
    };
    return q._dom;
  }

  /* ---------- Pure Markup Renderers (shared by live DOM patchers & string fallback) ---------- */

  function balanceStations(data) {
    return (data?.stations || []).filter(station => !station.key_check_only);
  }

  function resolveEffectivePrimary(data) {
    const aw = data?.awareness || { mode: "primary", primary_station_id: "" };
    if (aw.mode !== "primary") return { station: null, explicit: false };
    const enabled = balanceStations(data).filter(s => s.enabled);
    if (aw.primary_station_id) {
      const explicitMatch = enabled.find(s => s.id === aw.primary_station_id);
      if (explicitMatch) return { station: explicitMatch, explicit: true };
    }
    const autoMatch = enabled.find(s => s.participate_in_awareness) || null;
    return { station: autoMatch, explicit: false };
  }

  function currencyHelper() {
    return typeof window !== "undefined" ? window.CompanionQuotaCurrency || null : null;
  }

  function convertFiatFallback(amount, fromCur, toCur, rate) {
    const n = Number(amount);
    if (!Number.isFinite(n)) return null;
    const src = String(fromCur || "").toUpperCase();
    const dst = String(toCur || "").toUpperCase();
    if ((src !== "CNY" && src !== "USD") || (dst !== "CNY" && dst !== "USD")) return null;
    if (src === dst) return n;
    const r = Number.isFinite(Number(rate)) && Number(rate) >= 1 && Number(rate) <= 30 ? Number(rate) : 7.2;
    return src === "USD" ? n * r : n / r;
  }

  function resolveStationCurrency(station, snap, summary) {
    const rate = Number(summary?.usd_cny_rate || 7.2);
    const helper = currencyHelper();
    if (helper) {
      const views = helper.buildStationViews(station, snap, rate);
      if (!views) return null;
      const activeUnit = helper.normalizeUnit(
        station?.display_unit_mode || views.preferred_unit,
        views.available_units,
        views.inferred_fiat_currency,
        views.display_type
      );
      return { views, activeUnit, helper };
    }
    if (!snap || !snap.ok) return null;
    const dtype = String(snap.display_type || "CREDIT").toUpperCase();
    const inferred = dtype === "CNY" || dtype === "USD"
      ? dtype
      : String(station?.fiat_currency || snap.inferred_fiat_currency || snap.fiat_currency || "").toUpperCase();
    const validFiat = inferred === "CNY" || inferred === "USD";
    const nativeSymbol = snap.symbol || (dtype === "USD" ? "$" : dtype === "CNY" ? "¥" : dtype === "TOKENS" ? "tokens" : "credit");
    const rem = snap.remaining != null ? Number(snap.remaining) : null;
    const fiatRem = snap.fiat_remaining != null ? Number(snap.fiat_remaining) : null;
    let cnyAmount = null;
    let usdAmount = null;
    let availableUnits = ["native"];
    if (dtype === "CNY" && rem != null) {
      cnyAmount = rem;
      usdAmount = convertFiatFallback(rem, "CNY", "USD", rate);
      availableUnits = ["cny", "usd"];
    } else if (dtype === "USD" && rem != null) {
      usdAmount = rem;
      cnyAmount = convertFiatFallback(rem, "USD", "CNY", rate);
      availableUnits = ["cny", "usd"];
    } else if (dtype === "CREDIT" && validFiat && fiatRem != null) {
      cnyAmount = inferred === "CNY" ? fiatRem : convertFiatFallback(fiatRem, "USD", "CNY", rate);
      usdAmount = inferred === "USD" ? fiatRem : convertFiatFallback(fiatRem, "CNY", "USD", rate);
      availableUnits = ["native", "cny", "usd"];
    }
    const rawMode = String(station?.display_unit_mode || "native").toLowerCase();
    let activeUnit = availableUnits[0];
    if (rawMode === "fiat") activeUnit = inferred === "USD" ? "usd" : "cny";
    else if (availableUnits.includes(rawMode)) activeUnit = rawMode;
    else if (dtype === "CNY") activeUnit = "cny";
    else if (dtype === "USD") activeUnit = "usd";
    const views = {
      scope_key: station?.id ? `station:${station.id}` : "",
      station_id: String(station?.id || ""),
      display_type: dtype,
      native_symbol: nativeSymbol,
      native_label: "站内原值",
      native_amount: rem,
      cny_amount: cnyAmount,
      usd_amount: usdAmount,
      usd_cny_rate: rate,
      inferred_fiat_currency: validFiat ? inferred : "",
      rate_caption: "",
      preferred_unit: activeUnit,
      available_units: availableUnits,
    };
    return { views, activeUnit, helper: null };
  }

  function formatStationValueForUnit(amount, unit, views, { small = false } = {}) {
    const helper = currencyHelper();
    if (helper) return helper.formatAmount(amount, unit, views, { small });
    const dt = unit === "usd" ? "USD" : unit === "cny" ? "CNY" : (views?.display_type || "CREDIT");
    const sym = unit === "usd" ? "$" : unit === "cny" ? "¥" : (views?.native_symbol || "");
    if (small) {
      const txt = formatSmallCost(amount, dt, sym);
      return { text: txt, num: txt, symbol: sym, prefix: sym === "¥" || sym === "$", unit };
    }
    const m = formatMoney(amount, dt, sym);
    const prefix = m.unit === "¥" || m.unit === "$";
    return { text: prefix ? m.unit + m.num : (m.unit ? `${m.num} ${m.unit}` : m.num), num: m.num, symbol: m.unit, prefix, unit };
  }

  function convertStationSecondary(nativeVal, fiatVal, views, activeUnit) {
    const helper = currencyHelper();
    if (helper) return helper.convertSecondaryAmount(nativeVal, fiatVal, views, activeUnit);
    if (!views || activeUnit === "native") return nativeVal;
    const targetCur = activeUnit === "usd" ? "USD" : "CNY";
    if (views.display_type === "CNY" || views.display_type === "USD") {
      return convertFiatFallback(nativeVal, views.display_type, targetCur, views.usd_cny_rate);
    }
    if (views.display_type === "CREDIT" && fiatVal != null && (views.inferred_fiat_currency === "CNY" || views.inferred_fiat_currency === "USD")) {
      return convertFiatFallback(fiatVal, views.inferred_fiat_currency, targetCur, views.usd_cny_rate);
    }
    return nativeVal;
  }

  function unitButtonMetaFor(unit, views) {
    const helper = currencyHelper();
    if (helper) return helper.unitButtonMeta(unit, views);
    if (unit === "cny") return { unit: "cny", label: "¥", title: "人民币 (CNY)", ariaLabel: "人民币 CNY" };
    if (unit === "usd") return { unit: "usd", label: "$", title: "美元 (USD)", ariaLabel: "美元 USD" };
    const sym = views?.native_symbol || "原值";
    return { unit: "native", label: sym, title: `站内原值 (${sym})`, ariaLabel: `站内原值 (${sym})` };
  }

  function buildStationSubline(views, activeUnit) {
    const helper = currencyHelper();
    if (helper) return helper.buildSubline(views, activeUnit);
    return { text: "", title: "" };
  }

  function resolveStationQuotaModel(station, snap, summary) {
    const fromSummary = summary?.quota_model_by_id?.[station?.id];
    if (fromSummary === "wallet" || fromSummary === "capped") return fromSummary;
    if (snap?.quota_model === "wallet" || snap?.quota_model === "capped") return snap.quota_model;
    if (WALLET_ONLY_ADAPTER_IDS.has(station?.adapter_id) && !snap?.is_key_scoped) return "wallet";
    if (snap?.is_key_scoped || CAPPED_ONLY_ADAPTER_IDS.has(station?.adapter_id)) return "capped";
    if (snap && snap.total != null && Number(snap.total) > 0) return "capped";
    return "wallet";
  }

  function isKeyCheckDraft(q, draft) {
    if (draft.adapter_id !== "siliconflow") return false;
    const url = draft.source_mode === "astrbot_provider"
      ? q.data?.astrbot_providers?.find(p => p.id === draft.astrbot_provider_id)?.api_origin
      : draft.base_url;
    try {
      return new URL(url).hostname.replace(/\.$/, "") === "api.siliconflow.cn";
    } catch {
      return false;
    }
  }

  function isWalletDraft(q, draft) {
    if (!draft) return true;
    const summaryModel = draft.id ? q?.data?.summary?.quota_model_by_id?.[draft.id] : "";
    if (summaryModel === "wallet" || summaryModel === "capped") return summaryModel === "wallet";
    const snap = draft.id ? q?.data?.snapshots?.[draft.id] : null;
    if (snap?.quota_model === "wallet" || snap?.quota_model === "capped") return snap.quota_model === "wallet";
    if (WALLET_ONLY_ADAPTER_IDS.has(draft.adapter_id)) return true;
    if (CAPPED_ONLY_ADAPTER_IDS.has(draft.adapter_id) || snap?.is_key_scoped) return false;
    if (snap && snap.total != null && Number(snap.total) > 0) return false;
    return draft.adapter_id !== "sub2api";
  }

  function formatCompactMoneyValue(value, displayType, symbol) {
    const n = Number(value);
    if (!Number.isFinite(n)) return "";
    const dt = String(displayType || "CREDIT").toUpperCase();
    const isWhole = Math.abs(n - Math.round(n)) < 1e-6;
    if (dt === "TOKENS") return `${Math.round(n).toLocaleString("zh-CN")} tokens`;
    if (dt === "CNY" || dt === "USD") {
      const sym = symbol || (dt === "USD" ? "$" : "¥");
      const num = isWhole
        ? Math.round(n).toLocaleString("zh-CN")
        : n.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      return `${sym}${num}`;
    }
    const num = isWhole
      ? Math.round(n).toLocaleString("zh-CN")
      : n.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
    return `${num}${symbol ? " " + symbol : ""}`.trim();
  }

  function formatMoneyText(value, displayType, symbol) {
    const m = formatMoney(value, displayType, symbol);
    if (m.num === "—") return "—";
    return m.unit === "¥" || m.unit === "$" ? `${m.unit}${m.num}` : `${m.num}${m.unit ? " " + m.unit : ""}`.trim();
  }

  function convertFiatValue(value, fromCur, toCur, rate) {
    const n = Number(value);
    if (!Number.isFinite(n)) return null;
    const src = String(fromCur || "").toUpperCase();
    const dst = String(toCur || "").toUpperCase();
    if (src === dst) return n;
    const fx = Number(rate) > 0 ? Number(rate) : 7.2;
    if (src === "USD" && dst === "CNY") return n * fx;
    if (src === "CNY" && dst === "USD") return n / fx;
    return null;
  }

  function thresholdPresetsFor(unit, symbol, fiatPerNative = null) {
    const dt = String(unit || "").toUpperCase();
    if (dt === "CNY") {
      return [
        { label: "关闭", low: 0, critical: 0 },
        { label: "¥5", low: 5, critical: 1.5 },
        { label: "¥10", low: 10, critical: 3 },
        { label: "¥20", low: 20, critical: 5 },
        { label: "¥50", low: 50, critical: 10 },
      ];
    }
    if (dt === "USD") {
      return [
        { label: "关闭", low: 0, critical: 0 },
        { label: "$1", low: 1, critical: 0.3 },
        { label: "$2", low: 2, critical: 0.5 },
        { label: "$5", low: 5, critical: 1.5 },
        { label: "$10", low: 10, critical: 3 },
      ];
    }
    const sym = symbol || "credit";
    const scale = Number(fiatPerNative) > 0 ? (1 / Number(fiatPerNative)) : 10;
    const base = [5, 10, 20, 50].map(v => Math.round(v * scale));
    return [
      { label: "关闭", low: 0, critical: 0 },
      ...base.map(v => ({ label: `${v.toLocaleString("zh-CN")} ${sym}`, low: v, critical: Math.round(v * 0.3) })),
    ];
  }

  function resolveEffectiveThresholdView(station, snap, summary, currency) {
    const rate = Number(summary?.usd_cny_rate) || 7.2;
    const serverEff = summary?.effective_thresholds_by_id?.[station?.id] || null;
    const quotaModel = serverEff?.quota_model || resolveStationQuotaModel(station, snap, summary);
    const nativeUnit = serverEff?.unit
      || snap?.display_type
      || station?.display_type
      || (station?.adapter_id === "deepseek" || station?.adapter_id === "siliconflow" || station?.adapter_id === "moonshot" ? "CNY" : "USD");
    const nativeSymbol = serverEff?.symbol || snap?.symbol || (nativeUnit === "CNY" ? "¥" : nativeUnit === "USD" ? "$" : "");
    const fiatCur = serverEff?.fiat_currency
      || (nativeUnit === "CNY" || nativeUnit === "USD" ? nativeUnit : String(station?.fiat_currency || snap?.inferred_fiat_currency || "").toUpperCase());
    const fiatPerNative = serverEff?.fiat_per_native != null
      ? Number(serverEff.fiat_per_native)
      : (nativeUnit === "CNY" || nativeUnit === "USD"
          ? 1
          : (snap?.remaining > 0 && snap?.fiat_remaining != null ? snap.fiat_remaining / snap.remaining : null));

    let source = serverEff?.source || "none";
    let nativeLow = serverEff ? serverEff.low : null;
    let nativeCrit = serverEff ? serverEff.critical : null;

    if (!serverEff) {
      if (station?.low_threshold != null || station?.critical_threshold != null) {
        const l = station.low_threshold != null ? Number(station.low_threshold) : null;
        const c = station.critical_threshold != null ? Number(station.critical_threshold) : null;
        if (l === 0 && (c == null || c === 0)) {
          source = "disabled";
          nativeLow = 0;
          nativeCrit = 0;
        } else {
          source = "custom";
          nativeLow = l;
          nativeCrit = c;
        }
      } else if (quotaModel === "wallet" && (fiatCur === "CNY" || fiatCur === "USD") && fiatPerNative > 0) {
        source = "default";
        const defLow = fiatCur === "CNY" ? 10 : 2;
        const defCrit = fiatCur === "CNY" ? 3 : 0.5;
        nativeLow = defLow / fiatPerNative;
        nativeCrit = defCrit / fiatPerNative;
      }
    }

    const activeMode = currency?.activeUnit || "native";
    let displayUnit = nativeUnit;
    let displaySymbol = nativeSymbol;
    let editCurrency = ""; // "" means native unit; "CNY"/"USD" when editing in converted fiat
    let dispLow = nativeLow;
    let dispCrit = nativeCrit;

    if (activeMode === "cny") {
      const convertedLow = serverEff?.cny_low != null
        ? serverEff.cny_low
        : (nativeLow != null && fiatPerNative > 0 ? convertFiatValue(nativeLow * fiatPerNative, fiatCur, "CNY", rate) : null);
      const convertedCrit = serverEff?.cny_critical != null
        ? serverEff.cny_critical
        : (nativeCrit != null && fiatPerNative > 0 ? convertFiatValue(nativeCrit * fiatPerNative, fiatCur, "CNY", rate) : null);
      if (convertedLow != null || nativeLow == null || source === "disabled") {
        displayUnit = "CNY";
        displaySymbol = "¥";
        editCurrency = "CNY";
        dispLow = source === "disabled" ? 0 : convertedLow;
        dispCrit = source === "disabled" ? 0 : convertedCrit;
      }
    } else if (activeMode === "usd") {
      const convertedLow = serverEff?.usd_low != null
        ? serverEff.usd_low
        : (nativeLow != null && fiatPerNative > 0 ? convertFiatValue(nativeLow * fiatPerNative, fiatCur, "USD", rate) : null);
      const convertedCrit = serverEff?.usd_critical != null
        ? serverEff.usd_critical
        : (nativeCrit != null && fiatPerNative > 0 ? convertFiatValue(nativeCrit * fiatPerNative, fiatCur, "USD", rate) : null);
      if (convertedLow != null || nativeLow == null || source === "disabled") {
        displayUnit = "USD";
        displaySymbol = "$";
        editCurrency = "USD";
        dispLow = source === "disabled" ? 0 : convertedLow;
        dispCrit = source === "disabled" ? 0 : convertedCrit;
      }
    }

    let label = "设置预警线";
    let title = "点击按站自定义偏低与告急预警金额（填 0 关闭告警）";
    if (source === "disabled") {
      label = "预警线已关闭";
      title = "已关闭此站余额告警 · 点击重新设置";
    } else if (dispLow != null && dispLow > 0) {
      const lowTxt = formatCompactMoneyValue(dispLow, displayUnit, displaySymbol);
      const critTxt = dispCrit != null && dispCrit > 0 ? formatCompactMoneyValue(dispCrit, displayUnit, displaySymbol) : "";
      label = `预警线 ${lowTxt}`;
      const srcNote = source === "default" ? "默认预警线" : "自定义预警线";
      title = `${srcNote}：偏低 ${lowTxt}${critTxt ? ` · 告急 ${critTxt}` : ""}（点击调整）`;
    }

    return {
      quotaModel,
      source,
      nativeUnit,
      nativeSymbol,
      fiatCurrency: fiatCur,
      fiatPerNative,
      displayUnit,
      displaySymbol,
      editCurrency,
      low: dispLow,
      critical: dispCrit,
      label,
      title,
      presets: thresholdPresetsFor(displayUnit, displaySymbol, fiatPerNative),
    };
  }

  function formatExpiryCountdown(iso) {
    if (!iso || typeof iso !== "string") return null;
    const ms = new Date(iso).getTime();
    if (!Number.isFinite(ms)) return null;
    const diffMs = ms - Date.now();
    const dt = new Date(ms);
    const dateTitle = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")} ${String(dt.getHours()).padStart(2, "0")}:${String(dt.getMinutes()).padStart(2, "0")}`;
    if (diffMs <= 0) return { text: "已到期", cls: "is-risk", title: `到期时间：${dateTitle}` };
    const totalHours = Math.floor(diffMs / 3_600_000);
    const days = Math.floor(totalHours / 24);
    if (days === 0 && totalHours < 1) return { text: "即将到期", cls: "is-risk", title: `到期时间：${dateTitle}` };
    if (days === 0) return { text: `剩 ${totalHours} 小时`, cls: "is-warn", title: `到期时间：${dateTitle}` };
    if (days <= 3) return { text: `剩 ${days} 天`, cls: "is-warn", title: `到期时间：${dateTitle}` };
    return { text: `剩 ${days} 天`, cls: "", title: `到期时间：${dateTitle}` };
  }

  function formatResetCountdown(iso) {
    if (!iso || typeof iso !== "string") return null;
    const ms = new Date(iso).getTime();
    if (!Number.isFinite(ms)) return null;
    const diffMs = ms - Date.now();
    const dt = new Date(ms);
    const dateTitle = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")} ${String(dt.getHours()).padStart(2, "0")}:${String(dt.getMinutes()).padStart(2, "0")}`;
    if (diffMs <= 0) {
      return { text: "即将重置", compact: "即将重置", title: `预计重置时间：${dateTitle}` };
    }
    const totalMins = Math.max(1, Math.floor(diffMs / 60_000));
    if (totalMins < 60) {
      return { text: `${totalMins}分钟后重置`, compact: `${totalMins}分后重置`, title: `预计重置时间：${dateTitle}` };
    }
    const totalHours = Math.floor(totalMins / 60);
    const remMins = totalMins % 60;
    if (totalHours < 24) {
      const text = remMins ? `${totalHours}小时${remMins}分后重置` : `${totalHours}小时后重置`;
      return { text, compact: `${totalHours}小时后重置`, title: `预计重置时间：${dateTitle}` };
    }
    const days = Math.floor(totalHours / 24);
    const remHours = totalHours % 24;
    const text = remHours ? `${days}天${remHours}小时后重置` : `${days}天后重置`;
    return { text, compact: `${days}天后重置`, title: `预计重置时间：${dateTitle}` };
  }

  function formatSubscriptionItem(sub, snap, summary, currency) {
    const rate = Number(summary?.usd_cny_rate) || 7.2;
    const subDt = String(sub.display_type || sub.currency || snap?.display_type || "CREDIT").toUpperCase();
    const subSym = sub.symbol || (subDt === snap?.display_type ? snap?.symbol : "") || (subDt === "CNY" ? "¥" : subDt === "USD" ? "$" : "");
    const fiatCur = String(
      sub.fiat_currency
      || (subDt === "CNY" || subDt === "USD" ? subDt : "")
      || currency?.views.inferred_fiat_currency
      || ""
    ).toUpperCase();
    const fiatSym = fiatCur === "USD" ? "$" : fiatCur === "CNY" ? "¥" : "";
    const activeMode = currency?.activeUnit || "native";

    const rawRem = sub.remaining != null ? Number(sub.remaining) : null;
    const rawTotal = sub.total != null ? Number(sub.total) : null;
    const rawUsed = sub.used != null
      ? Number(sub.used)
      : (rawTotal != null && rawRem != null ? Math.max(0, rawTotal - rawRem) : null);

    let pct = sub.remaining_percent != null && Number.isFinite(Number(sub.remaining_percent))
      ? Math.max(0, Math.min(100, Number(sub.remaining_percent)))
      : (rawRem != null && rawTotal != null && rawTotal > 0
          ? Math.max(0, Math.min(100, (rawRem / rawTotal) * 100))
          : null);

    const inferredFiatRatio = (
      subDt === "CREDIT"
      && sub.fiat_total != null
      && rawTotal != null
      && rawTotal > 0
    )
      ? Number(sub.fiat_total) / rawTotal
      : (
          subDt === "CREDIT"
          && sub.fiat_remaining != null
          && rawRem != null
          && rawRem > 0
            ? Number(sub.fiat_remaining) / rawRem
            : (
                subDt === "CREDIT"
                && snap?.remaining > 0
                && snap?.fiat_remaining != null
                  ? Number(snap.fiat_remaining) / Number(snap.remaining)
                  : null
              )
        );

    const resolveMetric = (nativeVal, fiatVal) => {
      if (nativeVal == null && fiatVal == null) return "";
      const derivedFiat = fiatVal != null
        ? Number(fiatVal)
        : (subDt === "CNY" || subDt === "USD"
            ? Number(nativeVal)
            : (nativeVal != null && inferredFiatRatio != null ? Number(nativeVal) * inferredFiatRatio : null));
      if (activeMode === "cny" && derivedFiat != null && (fiatCur === "CNY" || fiatCur === "USD")) {
        const v = convertFiatValue(derivedFiat, fiatCur, "CNY", rate);
        if (v != null) return formatMoneyText(v, "CNY", "¥");
      }
      if (activeMode === "usd" && derivedFiat != null && (fiatCur === "CNY" || fiatCur === "USD")) {
        const v = convertFiatValue(derivedFiat, fiatCur, "USD", rate);
        if (v != null) return formatMoneyText(v, "USD", "$");
      }
      return formatMoneyText(nativeVal, subDt, subSym);
    };

    const resolveAltHint = (nativeVal, fiatVal) => {
      if (subDt !== "CREDIT" || !(fiatCur === "CNY" || fiatCur === "USD")) return "";
      const effFiat = fiatVal != null
        ? Number(fiatVal)
        : (nativeVal != null && inferredFiatRatio != null ? Number(nativeVal) * inferredFiatRatio : null);
      if (effFiat == null) return "";
      if (activeMode === "native") return `≈ ${formatMoneyText(effFiat, fiatCur, fiatSym)}`;
      if (nativeVal != null) return formatMoneyText(nativeVal, "CREDIT", subSym);
      return "";
    };

    const fiatUsed = sub.fiat_used != null
      ? Number(sub.fiat_used)
      : (sub.fiat_total != null && sub.fiat_remaining != null ? Math.max(0, Number(sub.fiat_total) - Number(sub.fiat_remaining)) : null);

    const remText = resolveMetric(rawRem, sub.fiat_remaining);
    const totalText = resolveMetric(rawTotal, sub.fiat_total);
    const usedText = resolveMetric(rawUsed, fiatUsed);
    const altHint = resolveAltHint(rawRem, sub.fiat_remaining);

    const rawWindows = Array.isArray(sub.windows) ? sub.windows : [];
    const windows = rawWindows
      .filter(win => win && typeof win === "object" && (win.total != null || win.remaining != null))
      .map(win => {
        const wTotal = win.total != null && Number.isFinite(Number(win.total)) ? Number(win.total) : null;
        const wUsed = win.used != null && Number.isFinite(Number(win.used)) ? Number(win.used) : null;
        let wRem = win.remaining != null && Number.isFinite(Number(win.remaining))
          ? Number(win.remaining)
          : (wTotal != null && wUsed != null ? Math.max(0, wTotal - wUsed) : null);
        const wExhausted = Boolean(
          win.exhausted === true
          || (wTotal != null && wTotal > 0 && ((wRem != null && wRem <= 0) || (wUsed != null && wUsed >= wTotal)))
        );
        if (wExhausted && wTotal != null && wTotal > 0) wRem = 0;

        const wPctRaw = win.remaining_percent != null ? win.remaining_percent : win.percent;
        const wPct = wExhausted
          ? 0
          : (wPctRaw != null && Number.isFinite(Number(wPctRaw))
              ? Math.max(0, Math.min(100, Number(wPctRaw)))
              : (wRem != null && wTotal != null && wTotal > 0 ? Math.max(0, Math.min(100, (wRem / wTotal) * 100)) : null));
        const wUsedPct = wExhausted
          ? 100
          : (win.used_percent != null && Number.isFinite(Number(win.used_percent))
              ? Math.max(0, Math.min(100, Number(win.used_percent)))
              : (wPct != null ? Math.max(0, Math.min(100, 100 - wPct)) : null));

        const wFiatUsed = win.fiat_used != null
          ? Number(win.fiat_used)
          : (win.fiat_total != null && win.fiat_remaining != null ? Math.max(0, Number(win.fiat_total) - Number(win.fiat_remaining)) : null);
        const wBarCls = wExhausted
          ? "is-exhausted"
          : (wPct != null && wPct <= 10 ? "is-critical" : (wPct != null && wPct <= 25 ? "is-low" : ""));

        return {
          label: String(win.label || win.name || "周期额度").trim() || "周期额度",
          pct: wPct,
          usedPct: wUsedPct,
          exhausted: wExhausted,
          barCls: wBarCls,
          remText: resolveMetric(wRem, win.fiat_remaining),
          totalText: resolveMetric(wTotal, win.fiat_total),
          usedText: resolveMetric(wUsed, wFiatUsed),
          altHint: wExhausted
            ? resolveAltHint(wUsed != null ? wUsed : wTotal, wFiatUsed != null ? wFiatUsed : win.fiat_total)
            : resolveAltHint(wRem, win.fiat_remaining),
          reset: formatResetCountdown(win.reset_at),
        };
      });

    const status = String(sub.status || "").toLowerCase();
    const totalExhausted = Boolean(
      status === "exhausted"
      || (rawRem != null && rawRem <= 0 && (rawTotal == null || rawTotal > 0))
    );
    const windowExhausted = Boolean(
      sub.window_exhausted === true
      || status === "window_exhausted"
      || windows.some(w => w.exhausted)
    );

    let barCls = "";
    if (totalExhausted || status === "expired" || status === "critical" || (pct != null && pct <= 5)) {
      barCls = "is-critical";
    } else if (status === "low" || (pct != null && pct <= 20)) {
      barCls = "is-low";
    }

    const expiry = formatExpiryCountdown(sub.expires_at);
    return {
      name: String(sub.name || sub.title || "订阅套餐").trim() || "订阅套餐",
      pct,
      barCls,
      status,
      totalExhausted,
      windowExhausted,
      windows,
      remText,
      totalText,
      usedText,
      altHint,
      expiry,
    };
  }

  function formatSummaryExpiry(subs) {
    let minMs = Infinity;
    for (const item of subs) {
      const iso = item?.expires_at;
      if (!iso || typeof iso !== "string") continue;
      const ms = new Date(iso).getTime();
      if (Number.isFinite(ms) && ms < minMs) minMs = ms;
    }
    if (!Number.isFinite(minMs)) return null;
    const diffMs = minMs - Date.now();
    const dt = new Date(minMs);
    const dateTitle = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")} ${String(dt.getHours()).padStart(2, "0")}:${String(dt.getMinutes()).padStart(2, "0")}`;
    const multi = subs.length > 1;
    if (diffMs <= 0) {
      return { text: multi ? "有套餐已到期" : "已到期", cls: "is-risk", title: `最早到期：${dateTitle}` };
    }
    const totalHours = Math.floor(diffMs / 3_600_000);
    const days = Math.floor(totalHours / 24);
    if (days === 0 && totalHours < 1) {
      return { text: multi ? "最早即将到期" : "即将到期", cls: "is-risk", title: `最早到期：${dateTitle}` };
    }
    if (days === 0) {
      return { text: `${multi ? "最早 " : ""}${totalHours} 小时后到期`, cls: "is-warn", title: `最早到期：${dateTitle}` };
    }
    if (days <= 3) {
      return { text: `${multi ? "最早 " : ""}${days} 天后到期`, cls: "is-warn", title: `最早到期：${dateTitle}` };
    }
    return { text: `${multi ? "最早 " : ""}${days} 天后到期`, cls: "", title: `最早到期：${dateTitle}` };
  }

  function formatSubscriptionSummary(subs, snap, summary, currency) {
    const rate = Number(summary?.usd_cny_rate) || 7.2;
    const activeMode = currency?.activeUnit || "native";
    const targetFiat = activeMode === "native" ? "" : activeMode.toUpperCase();

    const itemViews = subs.map(item => formatSubscriptionItem(item, snap, summary, currency));
    const exhaustedWindowEntries = [];
    let exhaustedPlanOnlyCount = 0;
    for (const view of itemViews) {
      const exWin = view.windows.find(w => w.exhausted);
      if (exWin) {
        exhaustedWindowEntries.push({
          planName: view.name,
          windowLabel: exWin.label,
          reset: exWin.reset,
        });
      } else if (view.windowExhausted) {
        exhaustedWindowEntries.push({
          planName: view.name,
          windowLabel: "周期额度",
          reset: null,
        });
      } else if (view.totalExhausted) {
        exhaustedPlanOnlyCount += 1;
      }
    }
    const alertBadge = exhaustedWindowEntries.length > 0
      ? `${exhaustedWindowEntries.length} 项周期已用尽`
      : (exhaustedPlanOnlyCount > 0 ? `${exhaustedPlanOnlyCount} 项套餐已用尽` : "");
    const hasWindowAlert = Boolean(alertBadge);

    const metas = subs.map(item => {
      const dt = String(item.display_type || item.currency || snap?.display_type || "CREDIT").toUpperCase();
      const sym = item.symbol || (dt === snap?.display_type ? snap?.symbol : "") || (dt === "CNY" ? "¥" : dt === "USD" ? "$" : "");
      const fiatCur = String(
        item.fiat_currency
        || (dt === "CNY" || dt === "USD" ? dt : "")
        || currency?.views.inferred_fiat_currency
        || ""
      ).toUpperCase();
      const rawTotal = item.total != null && Number.isFinite(Number(item.total)) && Number(item.total) > 0
        ? Number(item.total)
        : null;
      const rawUsed = item.used != null && Number.isFinite(Number(item.used)) ? Number(item.used) : null;
      const rem = item.remaining != null && Number.isFinite(Number(item.remaining))
        ? Number(item.remaining)
        : (rawTotal != null && rawUsed != null ? Math.max(0, rawTotal - rawUsed) : null);
      const baseFiatRem = item.fiat_remaining != null && Number.isFinite(Number(item.fiat_remaining))
        ? Number(item.fiat_remaining)
        : ((dt === "CNY" || dt === "USD") && rem != null ? rem : null);
      const baseFiatTotal = item.fiat_total != null && Number.isFinite(Number(item.fiat_total)) && Number(item.fiat_total) > 0
        ? Number(item.fiat_total)
        : ((dt === "CNY" || dt === "USD") && rawTotal != null ? rawTotal : null);
      const status = String(item.status || "").toLowerCase();
      return { dt, sym, fiatCur, rem, total: rawTotal, baseFiatRem, baseFiatTotal, status };
    }).filter(m => m.rem != null || m.baseFiatRem != null || m.total != null);

    const singleName = subs.length === 1 ? String(subs[0]?.name || subs[0]?.title || "").trim() : "";
    const countBadge = subs.length === 1
      ? (singleName && singleName !== "订阅套餐" ? singleName : "1 个套餐")
      : `${subs.length} 个套餐`;
    const earliestExpiry = formatSummaryExpiry(subs);

    if (!metas.length) {
      return {
        mainText: "—",
        weightedPct: null,
        barCls: earliestExpiry?.cls === "is-risk" ? "is-critical" : earliestExpiry?.cls === "is-warn" ? "is-low" : "",
        earliestExpiry,
        countBadge,
        alertBadge,
        hasWindowAlert,
        itemViews,
        sublineParts: earliestExpiry ? [{ text: earliestExpiry.text, cls: earliestExpiry.cls }] : [],
      };
    }

    const toFiatVal = (val, fiatCur, dstCur) => {
      if (val == null || (fiatCur !== "CNY" && fiatCur !== "USD")) return null;
      return convertFiatValue(val, fiatCur, dstCur, rate);
    };
    const remMetas = metas.filter(m => m.rem != null || m.baseFiatRem != null);
    const firstDt = remMetas[0]?.dt || metas[0].dt;
    const firstSym = remMetas[0]?.sym || metas[0].sym;
    const sameNative = remMetas.length > 0 && remMetas.every(m => m.dt === firstDt && m.sym === firstSym && m.rem != null);
    const nativeRemSum = sameNative ? remMetas.reduce((acc, m) => acc + m.rem, 0) : null;
    const nativeSumStr = sameNative ? formatMoneyText(nativeRemSum, firstDt, firstSym) : "";
    const summaryCur = String(summary?.display_currency || "CNY").toUpperCase();

    let mainText = "—";
    let displayCurrency = "";
    if (remMetas.length) {
      if (targetFiat && remMetas.every(m => toFiatVal(m.baseFiatRem, m.fiatCur, targetFiat) != null)) {
        const convSum = remMetas.reduce((acc, m) => acc + toFiatVal(m.baseFiatRem, m.fiatCur, targetFiat), 0);
        const dstSym = targetFiat === "USD" ? "$" : "¥";
        const dstText = `${dstSym}${convSum.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
        mainText = sameNative ? (firstDt === "CREDIT" ? `${dstText}（${nativeSumStr}）` : dstText) : `折合 ${dstText}`;
        displayCurrency = targetFiat;
      } else if (sameNative) {
        if (firstDt === "CREDIT") {
          const sharedFiatCur = remMetas[0].fiatCur;
          if ((sharedFiatCur === "CNY" || sharedFiatCur === "USD")
            && remMetas.every(m => m.baseFiatRem != null && m.fiatCur === sharedFiatCur)) {
            const fiatSum = remMetas.reduce((acc, m) => acc + m.baseFiatRem, 0);
            const fiatSym = sharedFiatCur === "USD" ? "$" : "¥";
            mainText = `${nativeSumStr} ≈ ${formatMoneyText(fiatSum, sharedFiatCur, fiatSym)}`;
          } else {
            mainText = nativeSumStr;
          }
        } else {
          mainText = nativeSumStr;
        }
      } else if ((summaryCur === "CNY" || summaryCur === "USD")
        && remMetas.every(m => toFiatVal(m.baseFiatRem, m.fiatCur, summaryCur) != null)) {
        const convSum = remMetas.reduce((acc, m) => acc + toFiatVal(m.baseFiatRem, m.fiatCur, summaryCur), 0);
        const sSym = summaryCur === "USD" ? "$" : "¥";
        mainText = `折合 ${sSym}${convSum.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
        displayCurrency = summaryCur;
      } else {
        mainText = "多币种";
      }
    }

    // Weighted remaining ratio + paired remaining/total across capped plans
    const capped = metas.filter(m => m.total != null && m.total > 0 && (m.rem != null || m.baseFiatRem != null));
    let weightedPct = null;
    let ratioText = "";
    if (capped.length) {
      const capDt = capped[0].dt;
      const capSym = capped[0].sym;
      const sameCapNative = capped.every(m => m.dt === capDt && m.sym === capSym && m.rem != null && m.total != null);
      const fiatGoal = displayCurrency || targetFiat || (summaryCur === "CNY" || summaryCur === "USD" ? summaryCur : "");
      const allCapFiat = Boolean(
        fiatGoal
        && capped.every(m => toFiatVal(m.baseFiatRem, m.fiatCur, fiatGoal) != null && toFiatVal(m.baseFiatTotal, m.fiatCur, fiatGoal) != null)
      );

      if (allCapFiat && (displayCurrency || targetFiat || !sameCapNative)) {
        const fRem = capped.reduce((acc, m) => acc + toFiatVal(m.baseFiatRem, m.fiatCur, fiatGoal), 0);
        const fTot = capped.reduce((acc, m) => acc + toFiatVal(m.baseFiatTotal, m.fiatCur, fiatGoal), 0);
        if (fTot > 0) {
          weightedPct = Math.max(0, Math.min(100, (fRem / fTot) * 100));
          const sym = fiatGoal === "USD" ? "$" : "¥";
          if (capped.length === subs.length) {
            ratioText = `${formatMoneyText(fRem, fiatGoal, sym)} / ${formatMoneyText(fTot, fiatGoal, sym)}`;
          }
        }
      } else if (sameCapNative) {
        const nRem = capped.reduce((acc, m) => acc + m.rem, 0);
        const nTot = capped.reduce((acc, m) => acc + m.total, 0);
        if (nTot > 0) {
          weightedPct = Math.max(0, Math.min(100, (nRem / nTot) * 100));
          if (capped.length === subs.length) {
            ratioText = `${formatMoneyText(nRem, capDt, capSym)} / ${formatMoneyText(nTot, capDt, capSym)}`;
          }
        }
      }
    }

    const allCritical = metas.every(m => m.status === "exhausted" || m.status === "expired" || m.status === "critical");
    const anyWarn = metas.some(m => m.status === "low" || m.status === "critical" || m.status === "exhausted" || m.status === "expired");
    let barCls = "";
    if (allCritical || (weightedPct != null && weightedPct <= 5) || earliestExpiry?.cls === "is-risk") {
      barCls = "is-critical";
    } else if (anyWarn || (weightedPct != null && weightedPct <= 20) || earliestExpiry?.cls === "is-warn") {
      barCls = "is-low";
    }

    const sublineParts = [];
    if (ratioText) {
      sublineParts.push({ text: ratioText, cls: "" });
    } else if (capped.length > 0 && capped.length < subs.length) {
      sublineParts.push({ text: `含 ${capped.length} 个定额套餐`, cls: "" });
    } else if (capped.length === 0) {
      sublineParts.push({ text: earliestExpiry ? "不限上限" : "不限上限套餐", cls: "" });
    }
    if (earliestExpiry) {
      sublineParts.push({ text: earliestExpiry.text, cls: earliestExpiry.cls });
    }
    if (exhaustedWindowEntries.length > 0) {
      const firstEx = exhaustedWindowEntries[0];
      const prefix = firstEx.planName && firstEx.planName !== "订阅套餐" ? `${firstEx.planName} ` : "";
      const alertLine = firstEx.reset
        ? `${prefix}${firstEx.windowLabel} ${firstEx.reset.compact}`
        : `${prefix}${firstEx.windowLabel}已用尽`;
      sublineParts.push({ text: alertLine, cls: "is-risk" });
    } else if (subs.length === 1 && itemViews[0]?.windows?.length > 0) {
      const w0 = itemViews[0].windows[0];
      if (w0.remText) {
        sublineParts.push({
          text: `${w0.label} 剩 ${w0.remText}${w0.totalText ? ` / ${w0.totalText}` : ""}`,
          cls: w0.barCls === "is-critical" ? "is-risk" : (w0.barCls === "is-low" ? "is-warn" : ""),
        });
      }
    }

    if (snap?.subscriptions_stale) {
      sublineParts.push({
        text: "沿用上次缓存（订阅暂未刷新）",
        cls: "is-warn",
        stale: true,
      });
    }

    return {
      mainText,
      weightedPct,
      barCls,
      earliestExpiry,
      countBadge,
      alertBadge,
      hasWindowAlert,
      itemViews,
      sublineParts,
    };
  }

  function renderInlineThresholdEditor(station, thView, editState) {
    if (!editState || editState.stationId !== station.id) return "";
    const unitTag = editState.symbol || editState.unit || "额度";
    return `
      <div class="qw-threshold-editor" data-qw-threshold-editor="${esc(station.id)}">
        <div class="qw-threshold-editor-head">
          <strong>调整预警线（${esc(unitTag)}）</strong>
          <button type="button" class="qw-threshold-close" data-qw-th-cancel aria-label="关闭预警线调整">✕</button>
        </div>
        <div class="qw-threshold-presets" role="group" aria-label="预警线快捷预设">
          ${thView.presets.map(p => {
            const isMatch = String(editState.low).trim() === String(p.low);
            return `<button type="button" class="qw-preset-chip qw-th-preset${isMatch ? " is-active" : ""}" data-qw-th-preset-low="${esc(p.low)}" data-qw-th-preset-crit="${esc(p.critical)}">${esc(p.label)}</button>`;
          }).join("")}
        </div>
        <div class="qw-threshold-inputs">
          <label class="qw-field">
            <span>偏低预警线（${esc(unitTag)}）</span>
            <input type="number" min="0" step="any" data-qw-th-input="low" placeholder="留空恢复默认 · 0 关闭" value="${esc(editState.low)}">
          </label>
          <label class="qw-field">
            <span>告急预警线（${esc(unitTag)}）</span>
            <input type="number" min="0" step="any" data-qw-th-input="critical" placeholder="低于此值标红告急" value="${esc(editState.critical)}">
          </label>
        </div>
        ${editState.error ? `<div class="qw-threshold-err" role="alert">${esc(editState.error)}</div>` : ""}
        <div class="qw-threshold-actions">
          <button type="button" class="qw-btn small" data-qw-th-reset ${editState.saving ? "disabled" : ""}>恢复默认</button>
          <div class="qw-threshold-actions-right">
            <button type="button" class="qw-btn small" data-qw-th-cancel ${editState.saving ? "disabled" : ""}>取消</button>
            <button type="button" class="qw-btn small primary" data-qw-th-save ${editState.saving ? "disabled" : ""}>${editState.saving ? "保存中…" : "保存预警线"}</button>
          </div>
        </div>
      </div>
    `;
  }

  function renderHeroCore(ctx) {
    const q = ctx.q;
    const data = q.data || {};
    const summary = data.summary || {
      display_currency: "CNY",
      display_symbol: "¥",
      usd_cny_rate: 7.2,
      total_stations: 0,
      ok_count: 0,
      low_count: 0,
      critical_count: 0,
      error_count: 0,
      fiat_remaining: 0,
      cny_remaining: 0,
      usd_remaining: 0,
      cny_station_count: 0,
      usd_station_count: 0,
      non_fiat_station_count: 0,
    };
    const aw = data.awareness || { mode: "primary", primary_station_id: "", target_currency: "" };
    const stations = data.stations || [];
    const participatingCount = balanceStations(data).filter(s => s.enabled && s.participate_in_awareness).length;
    const noBalance = stations.some(s => s.enabled && s.key_check_only)
      && !summary.cny_station_count && !summary.usd_station_count && !summary.non_fiat_station_count;
    const usageValues = Object.values(data.provider_usage || {});
    const totalCalls = usageValues.reduce((acc, row) => acc + (Number(row?.calls) || 0), 0);
    const totalTokens = usageValues.reduce((acc, row) => acc + (Number(row?.total_tokens) || 0), 0);

    const baseCur = String(summary.display_currency || "CNY").toUpperCase() === "USD" ? "USD" : "CNY";
    const heroCur = (q.heroCurrency === "CNY" || q.heroCurrency === "USD") ? q.heroCurrency : baseCur;
    const heroSym = heroCur === "USD" ? "$" : "¥";
    const fxRate = Number(summary.usd_cny_rate || 7.2);
    const convertHero = val => {
      const n = Number(val);
      if (!Number.isFinite(n)) return 0;
      const helper = currencyHelper();
      const conv = helper ? helper.convertFiat(n, baseCur, heroCur, fxRate) : convertFiatFallback(n, baseCur, heroCur, fxRate);
      return conv != null ? conv : n;
    };
    const heroFiatRem = convertHero(summary.fiat_remaining);
    const heroInclCustom = summary.fiat_remaining_including_custom != null
      ? convertHero(summary.fiat_remaining_including_custom)
      : null;

    const fiatParts = [];
    if (summary.cny_station_count > 0) fiatParts.push(`CNY ¥${Number(summary.cny_remaining).toFixed(2)}`);
    if (summary.usd_station_count > 0) fiatParts.push(`USD $${Number(summary.usd_remaining).toFixed(2)}`);
    if (summary.non_fiat_station_count > 0) {
      const inclNote = summary.custom_converted_count > 0 && heroInclCustom != null
        ? `（含折合共 ${heroSym}${Number(heroInclCustom).toFixed(2)}）`
        : "";
      fiatParts.push(`另含 ${summary.non_fiat_station_count} 站非现金积分${inclNote}`);
    }
    const rateNote = `汇率 1 USD ≈ ¥${fxRate.toFixed(2)}`;
    const totalMoney = noBalance ? { unit: "", num: "—" } : formatMoney(heroFiatRem, heroCur, heroSym);
    const altHeroCur = heroCur === "CNY" ? "USD" : "CNY";
    const altHeroSym = altHeroCur === "USD" ? "$" : "¥";
    const altHeroVal = convertHero(summary.fiat_remaining);
    const altHeroConverted = (currencyHelper()?.convertFiat || convertFiatFallback)(altHeroVal, heroCur, altHeroCur, fxRate);
    const heroSubline = !noBalance && altHeroConverted != null && Number.isFinite(altHeroConverted)
      ? `≈ ${altHeroSym}${altHeroConverted.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
      : "";

    const healthDetails = [];
    if (summary.low_count > 0) healthDetails.push(`${summary.low_count} 偏低`);
    if (summary.critical_count > 0) healthDetails.push(`${summary.critical_count} 告急`);
    if (summary.error_count > 0) healthDetails.push(`${summary.error_count} 异常`);

    const effPrimary = resolveEffectivePrimary(data);
    const awModeLabel = AWARENESS_MODE_LABELS[aw.mode] || "指定主站";
    const awHeadline = aw.mode === "primary" && effPrimary.station
      ? `${effPrimary.explicit ? "主站" : "自动主站"} · ${effPrimary.station.name}`
      : awModeLabel;
    const awMetaText = aw.mode === "primary" && effPrimary.station
      ? `${effPrimary.explicit ? "已手动指定主站" : "未手动指定，自动取首个启用感知站"}${participatingCount ? ` · 已接入 ${participatingCount} 站` : ""}`
      : (participatingCount ? `已接入 ${participatingCount} 个启用站点` : "尚未勾选参与感知的站点");
    const heroAnimCls = q.heroUnitAnim ? " is-unit-updated" : "";

    return `
      <div class="qw-hero-head">
        <div class="qw-hero-copy">
          <span class="qw-eyebrow">多站点额度看板 · 实时汇总</span>
          <h3>额度看板</h3>
          <p class="qw-subtitle">统一监测中转站与官方 API 剩余额度，按「计价与汇率」实时汇率折算，并可无缝反哺陪伴人格的余额感知。</p>
        </div>
        <div class="qw-toolbar">
          <button type="button" class="qw-btn primary" data-qw-open-wizard="manual">+ 添加站点</button>
          <button type="button" class="qw-btn soft" data-qw-open-wizard="astrbot_provider">从 AstrBot 导入</button>
          <button type="button" class="qw-btn" data-qw-refresh-all ${q.refreshingAll || q.loading ? "disabled" : ""}>${q.refreshingAll ? "刷新中…" : "立即刷新"}</button>
          <label class="qw-toggle-pill">
            <input type="checkbox" data-qw-auto-toggle ${q.autoRefresh ? "checked" : ""}>
            <span>自动刷新</span>
          </label>
          ${data.updated_at ? `<span class="qw-updated qw-num">更新于 ${esc(formatShortTime(data.updated_at))}</span>` : ""}
        </div>
      </div>

      ${data.legacy_projected ? `<div class="qw-notice is-warn">
        <span>已自动展示你在「感知 → 余额感知」中原先配置的单站余额源；点「+ 添加站点」即可平滑升级为多站点管理，原配置不会丢失。</span>
      </div>` : ""}

      ${q.notice ? `<div class="qw-notice ${q.noticeTone ? "is-" + q.noticeTone : ""}" role="status" aria-live="polite"><span>${esc(q.notice)}</span></div>` : ""}

      <div class="qw-kpis">
        <article class="qw-kpi is-accent">
          <span class="qw-kpi-label">
            <span>折合总余额（${esc(heroCur)}）</span>
            <span class="qw-unit-switch qw-kpi-unit-switch" role="radiogroup" aria-label="折合总余额显示币种">
              <button type="button" role="radio" aria-checked="${heroCur === "CNY"}" class="${heroCur === "CNY" ? "is-active" : ""}" data-qw-hero-currency="CNY" title="人民币 (CNY)" aria-label="人民币 CNY">¥</button>
              <button type="button" role="radio" aria-checked="${heroCur === "USD"}" class="${heroCur === "USD" ? "is-active" : ""}" data-qw-hero-currency="USD" title="美元 (USD)" aria-label="美元 USD">$</button>
            </span>
          </span>
          <strong class="qw-kpi-value qw-num${heroAnimCls}">${esc(totalMoney.unit)}${esc(totalMoney.num)}</strong>
          ${heroSubline ? `<span class="qw-kpi-subline qw-num">${esc(heroSubline)}</span>` : ""}
          <span class="qw-kpi-meta">${esc(fiatParts.length ? `${fiatParts.join(" · ")} · ${rateNote}` : rateNote)}</span>
        </article>
        <article class="qw-kpi">
          <span class="qw-kpi-label"><span>站点健康</span></span>
          <strong class="qw-kpi-value qw-num">${summary.ok_count} / ${summary.total_stations}</strong>
          <span class="qw-kpi-meta">${esc(healthDetails.length ? healthDetails.join(" · ") : summary.total_stations ? "全部启用站点正常" : "尚未添加监测站点")}</span>
        </article>
        <article class="qw-kpi">
          <span class="qw-kpi-label"><span>关联供应商近期调用</span></span>
          <strong class="qw-kpi-value qw-num">${totalCalls.toLocaleString("zh-CN")} 次</strong>
          <span class="qw-kpi-meta qw-num">累计 ${totalTokens.toLocaleString("zh-CN")} Tokens</span>
          <button type="button" class="qw-btn small qw-kpi-action" data-model-tab="pricing">查看计价与汇率</button>
        </article>
        <article class="qw-kpi">
          <span class="qw-kpi-label"><span>陪伴余额感知联动</span></span>
          <strong class="qw-kpi-value" title="${esc(awHeadline)}">${esc(awHeadline)}</strong>
          <span class="qw-kpi-meta">${esc(awMetaText)}</span>
          <button type="button" class="qw-btn small qw-kpi-action" data-qw-toggle-awareness>${q.awarenessOpen ? "收起策略设置" : "配置感知策略"}</button>
        </article>
      </div>
    `;
  }

  function renderAwarenessPanel(ctx) {
    const q = ctx.q;
    const draft = q.awarenessDraft || { mode: "primary", primary_station_id: "", target_currency: "", participating_station_ids: [] };
    const stations = balanceStations(q.data);
    const selectedSet = new Set(draft.participating_station_ids || []);
    return `
      <section class="qw-awareness-panel" aria-label="陪伴余额感知联动策略">
        <div class="qw-awareness-head">
          <div>
            <strong>陪伴余额感知联动策略</strong>
            <small>决定角色在「主动低余额提醒」与「私聊被问余额」时如何读取多站点数据。</small>
          </div>
          <div class="qw-toolbar">
            <button type="button" class="qw-btn small" data-qw-toggle-awareness>取消</button>
            <button type="button" class="qw-btn small primary" data-qw-save-awareness ${q.awarenessSaving ? "disabled" : ""}>${q.awarenessSaving ? "保存中…" : "保存策略"}</button>
          </div>
        </div>
        <div class="qw-awareness-grid">
          <label class="qw-field">
            <span>聚合模式</span>
            <select data-qw-aw-field="mode">
              <option value="primary" ${draft.mode === "primary" ? "selected" : ""}>指定单个主站点（兼容经典模式）</option>
              <option value="aggregate_sum" ${draft.mode === "aggregate_sum" ? "selected" : ""}>勾选站点按汇率折算汇总</option>
              <option value="any_low" ${draft.mode === "any_low" ? "selected" : ""}>任一勾选站点偏低即提醒</option>
            </select>
          </label>
          <label class="qw-field">
            <span>${draft.mode === "primary" ? "指定主站点" : "汇总折算币种"}</span>
            ${draft.mode === "primary"
              ? `<select data-qw-aw-field="primary_station_id">
                  <option value="">自动取首个参与感知的启用站点</option>
                  ${stations.map(st => `<option value="${esc(st.id)}" ${draft.primary_station_id === st.id ? "selected" : ""}>${esc(st.name)}${st.enabled ? "" : "（已停用）"}</option>`).join("")}
                </select>`
              : `<select data-qw-aw-field="target_currency">
                  <option value="" ${!draft.target_currency ? "selected" : ""}>跟随「计价与汇率」展示币种</option>
                  <option value="CNY" ${draft.target_currency === "CNY" ? "selected" : ""}>人民币 (CNY)</option>
                  <option value="USD" ${draft.target_currency === "USD" ? "selected" : ""}>美元 (USD)</option>
                </select>`}
          </label>
          <div class="qw-field">
            <span>主动联系开关</span>
            <button type="button" class="qw-btn small" data-go="manage" data-manage="contact" data-contact-view="sources">前往主动联系 · 外部触发源</button>
          </div>
        </div>
        ${stations.length ? `
          <div class="qw-field">
            <span>参与余额感知的站点</span>
            <div class="qw-awareness-chips">
              ${stations.map(st => {
                const checked = selectedSet.has(st.id);
                return `<label class="qw-chip-check ${checked ? "is-checked" : ""}">
                  <input type="checkbox" data-qw-aw-station="${esc(st.id)}" ${checked ? "checked" : ""}>
                  <span>${esc(st.name)}</span>
                </label>`;
              }).join("")}
            </div>
          </div>
        ` : ""}
      </section>
    `;
  }

  function renderHero(ctx) {
    const q = ctx.q;
    return `
      <section class="qw-hero" aria-label="多站点额度概览">
        <div class="qw-hero-core" data-qw-hero-core>${renderHeroCore(ctx)}</div>
        <div class="qw-awareness-slot" data-qw-awareness-slot>${q.awarenessOpen ? renderAwarenessPanel(ctx) : ""}</div>
      </section>
    `;
  }

  function renderRepairButton(station, snap) {
    if (!snap || snap.ok || !station.enabled) return "";
    if (station.adapter_id === "siliconflow" && station.source_mode === "astrbot_provider") return "";
    if (snap.error_code === "requires_user_id") {
      return `<button type="button" class="qw-btn small primary" data-qw-repair="uid" data-qw-station="${esc(station.id)}">一键补充用户 ID</button>`;
    }
    if (snap.error_code === "sk_key_rejected" || snap.error_code === "auth_failed" || snap.error_code === "missing_credentials") {
      return `<button type="button" class="qw-btn small soft" data-qw-repair="token" data-qw-station="${esc(station.id)}">更新访问令牌</button>`;
    }
    if (snap.error_code === "unsupported_official") {
      return `<button type="button" class="qw-btn small" data-model-tab="pricing">查看计价与汇率估算</button>`;
    }
    return `<button type="button" class="qw-btn small" data-qw-refresh-one="${esc(station.id)}">重试刷新</button>`;
  }

  function avatarMarkupFor(station, snap) {
    const logoUrl = snap?.logo_version ? resolveCachedLogo(station.id, snap.logo_version) : "";
    if (logoUrl) {
      return { hasLogo: true, isBrand: false, title: station.name, html: `<img src="${esc(logoUrl)}" alt="" loading="lazy" decoding="async">` };
    }
    const brandSvg = OFFICIAL_BRAND_SVGS[String(station?.adapter_id || "").toLowerCase()] || "";
    if (brandSvg) {
      return {
        hasLogo: false,
        isBrand: true,
        title: snap?.logo_error ? `${station.name}（内置品牌徽标）` : station.name,
        html: brandSvg,
      };
    }
    return {
      hasLogo: false,
      isBrand: false,
      title: snap?.logo_error ? "图标未加载：" + snap.logo_error : station.name,
      html: esc(initials(station.name)),
    };
  }

  function renderStationCardParts(ctx, station, { animateUnit = false } = {}) {
    const q = ctx.q;
    const data = q.data || {};
    const snap = data.snapshots?.[station.id] || null;
    const summary = data.summary || {};
    const health = summary.health_by_id?.[station.id] || (station.enabled ? "pending" : "disabled");
    const hMeta = HEALTH_META[health] || HEALTH_META.pending;
    const adapter = adapterById(q, station.adapter_id);
    const providerInfo = station.astrbot_provider_id
      ? (data.astrbot_providers || []).find(p => p.id === station.astrbot_provider_id)
      : null;
    const usage = station.astrbot_provider_id ? data.provider_usage?.[station.astrbot_provider_id] : null;
    const isRefreshing = q.refreshingId === station.id || (q.refreshingAll && station.enabled);
    const confirmingDelete = q.deleteConfirmId === station.id;

    const isLegacyProjected = Boolean(data.legacy_projected && station.id === "legacy-default");
    const aw = data.awareness || { mode: "primary", primary_station_id: "" };
    const effPrimary = resolveEffectivePrimary(data);
    const isEffectivePrimary = effPrimary.station?.id === station.id;
    const isExplicitPrimary = isEffectivePrimary && effPrimary.explicit;
    const showSetPrimary = station.enabled && !station.key_check_only && !isLegacyProjected && !(aw.mode === "primary" && isExplicitPrimary);

    const avatar = avatarMarkupFor(station, snap);
    const avatarCls = `qw-avatar${avatar.hasLogo ? " has-logo" : ""}${avatar.isBrand ? " is-brand" : ""}`;
    const avatarHtml = `<div class="${avatarCls}" data-qw-avatar="${esc(station.id)}" title="${esc(avatar.title)}">${avatar.html}</div>`;

    const cur = resolveStationCurrency(station, snap, summary);
    const views = cur?.views || null;
    const activeUnit = cur?.activeUnit || "native";
    const unitAnimCls = animateUnit ? " is-unit-updated" : "";
    const quotaModel = resolveStationQuotaModel(station, snap, summary);
    const thView = resolveEffectiveThresholdView(station, snap, summary, cur);

    let balanceHtml = "";
    if (snap && snap.ok) {
      if (snap.remaining != null && views) {
        const mainVal = activeUnit === "cny"
          ? views.cny_amount
          : activeUnit === "usd"
            ? views.usd_amount
            : views.native_amount;
        const m = formatStationValueForUnit(mainVal, activeUnit, views, { small: false });
        const valCls = health === "critical" ? "is-critical" : health === "low" ? "is-low" : "";
        const displayUsed = snap.used != null ? convertStationSecondary(snap.used, snap.fiat_used, views, activeUnit) : null;
        const displayTotal = snap.total != null ? convertStationSecondary(snap.total, snap.fiat_total, views, activeUnit) : null;
        const usedM = displayUsed != null ? formatStationValueForUnit(displayUsed, activeUnit, views, { small: false }) : null;
        const totalM = displayTotal != null ? formatStationValueForUnit(displayTotal, activeUnit, views, { small: false }) : null;

        let unitSwitchHtml = "";
        if (views.available_units.length > 1) {
          const btns = views.available_units.map(u => {
            const meta = unitButtonMetaFor(u, views);
            const active = u === activeUnit;
            return `<button type="button" role="radio" aria-checked="${active}" class="${active ? "is-active" : ""}" data-qw-set-unit="${esc(station.id)}" data-qw-unit="${esc(u)}" title="${esc(meta.title)}" aria-label="${esc(meta.ariaLabel)}">${esc(meta.label)}</button>`;
          }).join("");
          unitSwitchHtml = `<div class="qw-unit-switch" role="radiogroup" aria-label="${esc(station.name)} 显示单位">${btns}</div>`;
        }

        const subline = buildStationSubline(views, activeUnit);
        const rateCaption = views.available_units.length > 1 ? views.rate_caption : "";
        const rateHtml = rateCaption
          ? ` <span class="qw-balance-rate qw-num">${subline.text ? "· " : ""}${esc(rateCaption)}</span>`
          : "";
        const sublineHtml = subline.text || rateHtml
          ? `<div class="qw-balance-subline qw-num${unitAnimCls}"${subline.title ? ` title="${esc(subline.title)}"` : ""}>${esc(subline.text)}${rateHtml}</div>`
          : "";
        const extraText = rateCaption ? "" : snap.extra;

        let meterOrLedgerHtml = "";
        if (quotaModel === "wallet") {
          // Pay-as-you-go wallet omits misleading progress bar & fabricated total/%;
          // renders a crisp ledger reference row with lifetime cumulative spend + 1-click threshold trigger.
          const thBtnCls = `qw-threshold-trigger${thView.source === "disabled" ? " is-muted" : ""}${health === "low" ? " is-warn" : health === "critical" ? " is-risk" : ""}`;
          meterOrLedgerHtml = `
            <div class="qw-ledger-row" data-qw-ledger-row="${esc(station.id)}">
              ${usedM?.text
                ? `<span class="qw-ledger-spent qw-num" title="历史累计消费，仅作账本参考，不参与健康度告警">累计消费 ${esc(usedM.text)}</span>`
                : `<span class="qw-ledger-spent">按量计费钱包</span>`}
              <button type="button" class="${thBtnCls}" data-qw-threshold-open="${esc(station.id)}" aria-expanded="${q.thresholdEdit?.stationId === station.id}" title="${esc(thView.title)}">${esc(thView.label)}</button>
            </div>
            ${renderInlineThresholdEditor(station, thView, q.thresholdEdit)}
          `;
        } else {
          const pct = snap.remaining_percent != null
            ? Math.max(0, Math.min(100, Number(snap.remaining_percent)))
            : (snap.total > 0 ? Math.max(0, Math.min(100, (snap.remaining / snap.total) * 100)) : null);
          const usedLabel = snap.is_key_scoped ? "Key 已用" : "已用";
          const totalLabel = snap.is_key_scoped ? "限额" : "总额";
          meterOrLedgerHtml = pct !== null ? `
            <div class="qw-progress-wrap">
              <div class="qw-progress-track" role="progressbar" aria-valuenow="${pct.toFixed(0)}" aria-valuemin="0" aria-valuemax="100">
                <div class="qw-progress-fill ${valCls}" style="width:${pct.toFixed(1)}%"></div>
              </div>
              <div class="qw-progress-meta qw-num">
                <span>${usedM?.text ? `${usedLabel} ${esc(usedM.text)}` : ""}</span>
                <span>${totalM?.text ? `${totalLabel} ${esc(totalM.text)} · ` : ""}剩 ${pct.toFixed(1)}%</span>
              </div>
            </div>
          ` : "";
        }

        balanceHtml = `
          <div class="qw-balance-block">
            <div class="qw-balance-row">
              <span class="qw-balance-value qw-num ${valCls}${unitAnimCls}">${esc(m.prefix ? m.symbol + m.num : m.num)}</span>
              ${!m.prefix && m.symbol ? `<span class="qw-balance-unit">${esc(m.symbol)}</span>` : ""}
              ${unitSwitchHtml}
            </div>
            ${sublineHtml}
            ${meterOrLedgerHtml}
            ${extraText ? `<div class="qw-extra-line">${esc(extraText)}</div>` : ""}
          </div>
        `;
      } else {
        const usedM = snap.used != null ? formatMoney(snap.used, snap.display_type, snap.symbol) : null;
        const usedStr = usedM ? (usedM.unit === "¥" || usedM.unit === "$" ? usedM.unit + usedM.num : `${usedM.num} ${usedM.unit}`.trim()) : "";
        balanceHtml = `
          <div class="qw-balance-block">
            <div class="qw-balance-row">
              <span class="qw-balance-value">${station.key_check_only ? "密钥可用" : "不限额"}</span>
              ${usedStr ? `<span class="qw-balance-conv qw-num">已用 ${esc(usedStr)}</span>` : ""}
            </div>
            ${snap.extra ? `<div class="qw-extra-line">${esc(snap.extra)}</div>` : ""}
          </div>
        `;
      }
    } else if (!station.enabled) {
      balanceHtml = `<div class="qw-balance-block"><span class="qw-balance-value qw-num">—</span><div class="qw-extra-line">已暂停监测</div></div>`;
    } else if (!snap) {
      balanceHtml = `<div class="qw-balance-block"><span class="qw-balance-value qw-num">—</span><div class="qw-extra-line">等待首次刷新…</div></div>`;
    } else {
      balanceHtml = `<div class="qw-balance-block"><span class="qw-balance-value is-error qw-num">—</span></div>`;
    }

    const subs = Array.isArray(snap?.subscriptions)
      ? snap.subscriptions.filter(item => item && (item.remaining != null || item.total != null || (Array.isArray(item.windows) && item.windows.length > 0)))
      : [];
    let subscriptionHtml = "";
    if (subs.length) {
      const subNames = subs.map(item => item.name || item.title).filter(Boolean).join(" / ");
      const subSummary = formatSubscriptionSummary(subs, snap, summary, cur);
      const isExpanded = Boolean(q.expandedSubsIds?.has?.(station.id));
      const drawerId = `qw-subs-drawer-${String(station.id).replace(/[^a-zA-Z0-9_-]/g, "_")}`;
      const itemsHtml = subSummary.itemViews.map(view => {
        if (view.windows.length > 0) {
          const planAlertCls = view.windowExhausted || view.totalExhausted ? " is-alert" : "";
          const windowsHtml = view.windows.map(win => `
            <div class="qw-sub-window${win.exhausted ? " is-exhausted" : ""}" data-qw-sub-window>
              <div class="qw-sub-window-head">
                <span class="qw-sub-window-label-group">
                  <span class="qw-sub-window-label">${esc(win.label)}</span>
                  ${win.exhausted ? `<span class="qw-sub-exhausted-pill is-compact" data-qw-sub-exhausted>已用尽</span>` : ""}
                </span>
                <span class="qw-sub-window-meta qw-num">
                  ${win.exhausted
                    ? `<span class="qw-sub-pct is-critical">已用 100%</span>`
                    : (win.pct != null ? `<span class="qw-sub-pct ${win.barCls}">剩 ${win.pct.toFixed(1)}%</span>` : "")}
                  ${win.reset ? `<span class="qw-sub-reset${win.exhausted ? " is-risk" : ""}" title="${esc(win.reset.title)}">⏱ ${esc(win.reset.text)}</span>` : ""}
                </span>
              </div>
              ${win.pct != null || win.exhausted ? `
                <div class="qw-sub-bar-track${win.exhausted ? " is-exhausted" : ""}" role="progressbar" aria-label="${esc(view.name)} ${esc(win.label)}${win.exhausted ? " 已用尽" : " 剩余额度比例"}" aria-valuenow="${win.exhausted ? "0" : win.pct.toFixed(0)}" aria-valuemin="0" aria-valuemax="100">
                  <div class="qw-sub-bar-fill ${win.exhausted ? "is-exhausted" : win.barCls}" style="width:${win.exhausted ? "100" : win.pct.toFixed(1)}%"></div>
                </div>
              ` : ""}
              <div class="qw-sub-item-foot qw-num">
                ${win.exhausted
                  ? `<span>已用 ${esc(win.usedText || win.totalText)}${win.totalText ? ` / ${esc(win.totalText)}` : ""}${win.altHint ? ` · ${esc(win.altHint)}` : ""}</span><span>等待周期重置</span>`
                  : `<span>${win.remText ? `剩余 ${esc(win.remText)}` : ""}${win.totalText ? ` / ${esc(win.totalText)}` : ""}${win.altHint ? ` · ${esc(win.altHint)}` : ""}</span>${win.usedText ? `<span>已用 ${esc(win.usedText)}</span>` : ""}`}
              </div>
            </div>
          `).join("");

          const totalSectionHtml = view.remText || view.totalText
            ? `
              <div class="qw-sub-total-section" data-qw-sub-total>
                <div class="qw-sub-total-head">
                  <span class="qw-sub-total-label">总额度</span>
                  ${view.totalExhausted
                    ? `<span class="qw-sub-pct qw-num is-critical">已用尽</span>`
                    : (view.pct != null ? `<span class="qw-sub-pct qw-num ${view.barCls}">剩 ${view.pct.toFixed(1)}%</span>` : "")}
                </div>
                ${view.pct != null || view.totalExhausted ? `
                  <div class="qw-sub-bar-track is-secondary${view.totalExhausted ? " is-exhausted" : ""}" role="progressbar" aria-label="${esc(view.name)} 总额度剩余比例" aria-valuenow="${view.totalExhausted ? "0" : view.pct.toFixed(0)}" aria-valuemin="0" aria-valuemax="100">
                    <div class="qw-sub-bar-fill ${view.totalExhausted ? "is-exhausted" : view.barCls}" style="width:${view.totalExhausted ? "100" : view.pct.toFixed(1)}%"></div>
                  </div>
                ` : ""}
                <div class="qw-sub-item-foot qw-num">
                  <span>${view.remText ? `剩余 ${esc(view.remText)}` : ""}${view.totalText ? ` / ${esc(view.totalText)}` : ""}${view.altHint ? ` · ${esc(view.altHint)}` : ""}</span>
                  ${view.usedText ? `<span>已用 ${esc(view.usedText)}</span>` : ""}
                </div>
              </div>
            `
            : "";

          return `
            <div class="qw-sub-item has-windows${planAlertCls}" data-qw-sub-item>
              <div class="qw-sub-item-head">
                <span class="qw-sub-item-title-group">
                  <span class="qw-sub-item-name" title="${esc(view.name)}">${esc(view.name)}</span>
                  ${view.totalExhausted
                    ? `<span class="qw-sub-exhausted-pill" data-qw-sub-exhausted>总额已用尽</span>`
                    : (view.windowExhausted ? `<span class="qw-sub-exhausted-pill">暂不可用</span>` : "")}
                </span>
                <span class="qw-sub-item-tags">
                  ${view.expiry ? `<span class="qw-sub-expiry ${view.expiry.cls}" title="${esc(view.expiry.title)}">${esc(view.expiry.text)}</span>` : ""}
                </span>
              </div>
              <div class="qw-sub-windows" data-qw-sub-windows>${windowsHtml}</div>
              ${totalSectionHtml}
            </div>
          `;
        }

        const pctLabel = view.totalExhausted ? "" : (view.pct != null ? `剩 ${view.pct.toFixed(1)}%` : "");
        return `
          <div class="qw-sub-item${view.totalExhausted ? " is-alert" : ""}" data-qw-sub-item>
            <div class="qw-sub-item-head">
              <span class="qw-sub-item-title-group">
                <span class="qw-sub-item-name" title="${esc(view.name)}">${esc(view.name)}</span>
                ${view.totalExhausted ? `<span class="qw-sub-exhausted-pill is-compact" data-qw-sub-exhausted>已用尽</span>` : ""}
              </span>
              <span class="qw-sub-item-tags">
                ${view.expiry ? `<span class="qw-sub-expiry ${view.expiry.cls}" title="${esc(view.expiry.title)}">${esc(view.expiry.text)}</span>` : ""}
                ${pctLabel ? `<span class="qw-sub-pct qw-num ${view.barCls}">${esc(pctLabel)}</span>` : ""}
              </span>
            </div>
            ${view.pct != null || view.totalExhausted ? `
              <div class="qw-sub-bar-track${view.totalExhausted ? " is-exhausted" : ""}" role="progressbar" aria-label="${esc(view.name)} 剩余额度比例" aria-valuenow="${view.totalExhausted ? "0" : view.pct.toFixed(0)}" aria-valuemin="0" aria-valuemax="100">
                <div class="qw-sub-bar-fill ${view.totalExhausted ? "is-exhausted" : view.barCls}" style="width:${view.totalExhausted ? "100" : view.pct.toFixed(1)}%"></div>
              </div>
            ` : ""}
            <div class="qw-sub-item-foot qw-num">
              <span>${view.remText ? `剩余 ${esc(view.remText)}` : ""}${view.totalText ? ` / ${esc(view.totalText)}` : ""}${view.altHint ? ` · ${esc(view.altHint)}` : ""}</span>
              ${view.usedText ? `<span>已用 ${esc(view.usedText)}</span>` : ""}
            </div>
          </div>
        `;
      }).join("");

      const summaryMetaHtml = subSummary.sublineParts.length
        ? `<span class="qw-subs-summary-meta qw-num">${subSummary.sublineParts.map(part =>
            `<span${part.cls ? ` class="${part.cls}"` : ""}${part.stale ? " data-qw-subs-stale" : ""}>${esc(part.text)}</span>`
          ).join('<span class="qw-subs-dot" aria-hidden="true">·</span>')}</span>`
        : "";
      const subsBaseTitle = subNames ? `活跃订阅套餐：${subNames}` : "站点活跃订阅套餐余量";
      const subsTitle = snap?.subscriptions_stale && snap?.subscriptions_error
        ? `${subsBaseTitle}（${snap.subscriptions_error}）`
        : subsBaseTitle;

      subscriptionHtml = `
        <div class="qw-sub-strip qw-subs-panel${isExpanded ? " is-expanded" : ""}${subSummary.hasWindowAlert ? " has-window-alert" : ""}" data-qw-subscriptions="${esc(station.id)}" title="${esc(subsTitle)}">
          <button type="button" class="qw-subs-head qw-subs-summary-btn" data-qw-subs-toggle="${esc(station.id)}" aria-expanded="${isExpanded}" aria-controls="${esc(drawerId)}">
            <span class="qw-subs-head-top">
              <span class="qw-subs-head-left">
                <span class="qw-sub-label">订阅余量</span>
                <span class="qw-sub-count-pill">${esc(subSummary.countBadge)}</span>
                ${subSummary.alertBadge ? `<span class="qw-sub-alert-pill" data-qw-subs-alert>${esc(subSummary.alertBadge)}</span>` : ""}
              </span>
              <span class="qw-subs-head-right">
                <strong class="qw-num">${esc(subSummary.mainText)}</strong>
                ${subSummary.weightedPct != null ? `<span class="qw-sub-pct qw-num ${subSummary.barCls}">剩 ${subSummary.weightedPct.toFixed(1)}%</span>` : ""}
                <span class="qw-subs-chevron" aria-hidden="true"><span data-qw-subs-chevron-text>${isExpanded ? "收起" : "明细"}</span><svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 4.5 6 8l3.5-3.5"/></svg></span>
              </span>
            </span>
            ${subSummary.weightedPct != null ? `
              <span class="qw-sub-bar-track qw-subs-summary-bar" role="progressbar" aria-label="订阅套餐综合剩余额度比例" aria-valuenow="${subSummary.weightedPct.toFixed(0)}" aria-valuemin="0" aria-valuemax="100">
                <span class="qw-sub-bar-fill ${subSummary.barCls}" style="width:${subSummary.weightedPct.toFixed(1)}%"></span>
              </span>
            ` : ""}
            ${summaryMetaHtml}
          </button>
          <div id="${esc(drawerId)}" class="qw-subs-drawer" data-qw-subs-drawer="${esc(station.id)}"${isExpanded ? "" : " inert"}>
            <div class="qw-subs-drawer-inner">
              <div class="qw-subs-list${subs.length >= SUBSCRIPTION_SCROLL_THRESHOLD ? " is-scrollable" : ""}">${itemsHtml}</div>
            </div>
          </div>
        </div>
      `;
    } else if (snap?.ok && snap?.subscriptions_stale && snap?.subscriptions_error) {
      subscriptionHtml = `<div class="qw-extra-line" data-qw-subs-stale-empty>${esc(snap.subscriptions_error)}，稍后自动重试</div>`;
    }

    const lastCostVal = snap && views && (snap.last_used_cost != null || snap.fiat_last_used_cost != null)
      ? convertStationSecondary(snap.last_used_cost, snap.fiat_last_used_cost, views, activeUnit)
      : snap?.last_used_cost;
    const lastCostText = lastCostVal != null
      ? (views ? formatStationValueForUnit(lastCostVal, activeUnit, views, { small: true }).text : formatSmallCost(lastCostVal, snap?.display_type, snap?.symbol))
      : "";
    const lastUseHtml = snap && (snap.last_used_at || snap.last_used_error)
      ? `<div class="qw-lastuse" title="${esc(snap.last_used_error ? "日志接口：" + snap.last_used_error : "来自站点自身消费日志")}">
          <span class="qw-lastuse-label">最近消费</span>
          ${snap.last_used_at
            ? `<span class="qw-num">${esc(formatShortTime(snap.last_used_at))}</span>
               <span>· ${esc(formatAgo(snap.last_used_at))}</span>
               ${snap.last_used_model ? `<span>·</span><span class="qw-lastuse-model" title="${esc(snap.last_used_model)}">${esc(snap.last_used_model)}</span>` : ""}
               ${lastCostText ? `<span>·</span><span class="qw-lastuse-cost qw-num">${esc(lastCostText)}</span>` : ""}`
            : `<span>读取失败（${esc(String(snap.last_used_error).slice(0, 42))}）</span>`}
        </div>`
      : "";

    const providerHtml = station.source_mode === "astrbot_provider"
      ? `<div class="qw-provider-strip">
          <span>复用 AstrBot：<strong>${esc(providerInfo?.label || station.astrbot_provider_id)}</strong></span>
          ${usage?.calls ? `<span class="qw-num">近期 ${usage.calls} 次调用</span>` : ""}
        </div>`
      : "";

    const errorHtml = snap && !snap.ok && station.enabled
      ? `<div class="qw-error-box ${snap.error_code === "unsupported_official" ? "is-info" : ""}">
          <p><strong>${esc(snap.error || "查询失败")}</strong></p>
          ${snap.repair_hint ? `<p>${esc(snap.repair_hint)}</p>` : ""}
          <div class="qw-error-actions">${renderRepairButton(station, snap)}</div>
        </div>`
      : "";

    const subtitleUrl = station.base_url || providerInfo?.api_origin || (station.source_mode === "astrbot_provider" ? `AstrBot · ${station.astrbot_provider_id}` : "自定义脚本");

    const innerHtml = `
      <header class="qw-card-head">
        ${avatarHtml}
        <div class="qw-card-title-wrap">
          <h4 class="qw-card-title" title="${esc(station.name)}">${esc(station.name)}</h4>
          <div class="qw-card-url qw-mono" title="${esc(subtitleUrl)}">${esc(subtitleUrl)}</div>
          <div class="qw-badges">
            <span class="qw-pill">${esc(adapter?.short_name || station.adapter_id)}</span>
            ${isEffectivePrimary ? `<span class="qw-pill accent" data-qw-primary-badge>${isExplicitPrimary ? "★ 主站" : "默认主站"}</span>` : ""}
            ${isLegacyProjected ? `<span class="qw-pill warn">旧版投影</span>` : ""}
            ${snap?.group_name ? `<span class="qw-pill accent">${esc(snap.group_name)}</span>` : ""}
            ${snap?.is_key_scoped ? `<span class="qw-pill warn">单 Key 限额</span>` : ""}
            ${!station.key_check_only && station.participate_in_awareness ? `<span class="qw-pill ok">余额感知</span>` : ""}
          </div>
        </div>
        <span class="qw-status-pill ${hMeta.cls}">${esc(hMeta.label)}</span>
      </header>

      ${balanceHtml}
      ${subscriptionHtml}
      ${errorHtml}
      ${lastUseHtml}
      ${providerHtml}

      <footer class="qw-card-foot">
        <span class="qw-foot-meta qw-num">${snap?.checked_at ? `${esc(formatShortTime(snap.checked_at))}${snap.latency_ms ? ` · ${snap.latency_ms} ms` : ""}` : "未检查"}</span>
        <div class="qw-foot-actions">
          ${showSetPrimary ? `<button type="button" class="qw-btn small soft" data-qw-set-primary="${esc(station.id)}" ${q.awarenessSaving ? "disabled" : ""}>设为主站</button>` : ""}
          <button type="button" class="qw-btn small" data-qw-refresh-one="${esc(station.id)}" ${isRefreshing || !station.enabled ? "disabled" : ""}>${isRefreshing ? "刷新中…" : station.key_check_only ? "重新验证" : "刷新"}</button>
          <button type="button" class="qw-btn small" data-qw-edit="${esc(station.id)}">${isLegacyProjected ? "编辑并迁移" : "编辑"}</button>
          ${isLegacyProjected
            ? ""
            : (confirmingDelete
                ? `<button type="button" class="qw-btn small danger" data-qw-delete-confirm="${esc(station.id)}" ${q.busy ? "disabled" : ""}>确认删除</button>
                   <button type="button" class="qw-btn small" data-qw-delete-cancel>取消</button>`
                : `<button type="button" class="qw-btn small" data-qw-delete-arm="${esc(station.id)}">删除</button>`)}
        </div>
      </footer>
    `;
    return { className: `qw-card is-${health}`, innerHtml };
  }

  function renderStationCard(ctx, station) {
    const parts = renderStationCardParts(ctx, station);
    return `<article class="${esc(parts.className)}" data-qw-card="${esc(station.id)}">${parts.innerHtml}</article>`;
  }

  function renderGridContent(ctx) {
    const stations = ctx.q.data?.stations || [];
    if (!stations.length) {
      return `<div class="qw-empty">
        <h4>还没有监测中的额度站点</h4>
        <p>支持一键复用 AstrBot 已有官方供应商（DeepSeek / OpenRouter / 硅基流动 / Moonshot 免填密钥），也支持自动识别 NewAPI / OneAPI / 神人站等中转站与自定义脚本。</p>
        <div class="qw-empty-actions">
          <button type="button" class="qw-btn primary" data-qw-open-wizard="astrbot_provider">从 AstrBot 供应商一键导入</button>
          <button type="button" class="qw-btn" data-qw-open-wizard="manual">手动添加中转站</button>
        </div>
      </div>`;
    }
    return stations.map(st => renderStationCard(ctx, st)).join("");
  }

  function renderWizardStep1Source(ctx) {
    const q = ctx.q;
    const w = q.wizard;
    const d = w.draft;
    const providers = q.data?.astrbot_providers || [];
    if (d.source_mode === "astrbot_provider") {
      return `
        <div class="qw-field">
          <span>选择已配置的 AstrBot 供应商（后端直读最新地址、Key 与代理，绝不复制密钥）</span>
          ${providers.length ? `
            <div class="qw-provider-list">
              ${providers.map(p => `
                <button type="button" class="qw-provider-option ${d.astrbot_provider_id === p.id ? "is-selected" : ""}" data-qw-pick-provider="${esc(p.id)}">
                  <strong>${esc(p.label)}${p.enabled ? "" : "（已停用）"}</strong>
                  <small class="qw-mono">${esc(p.api_origin || "未配置地址")}</small>
                  ${p.model_count ? `<small>${p.model_count} 个模型${p.models_preview?.length ? " · " + esc(p.models_preview.slice(0, 2).join(", ")) : ""}</small>` : ""}
                </button>
              `).join("")}
            </div>
          ` : `<div class="qw-notice"><span>当前未发现可用的 AstrBot 供应商，请切到「手动填写站点地址」。</span></div>`}
        </div>
      `;
    }
    return `
      <div class="qw-field">
        <label for="qw-step1-base-url">站点根地址</label>
        <div class="qw-detect-row">
          <input id="qw-step1-base-url" type="url" data-qw-field="base_url" placeholder="https://api.example.com" value="${esc(d.base_url)}" autocomplete="url">
          <button type="button" class="qw-btn soft" data-qw-detect ${w.detecting ? "disabled" : ""}>${w.detecting ? "识别中…" : "智能识别"}</button>
        </div>
        <span class="qw-field-hint">只需填根地址（带不带 /v1 均可），系统会自动探测站点类型、币种与是否需要用户 ID。</span>
      </div>
      <label class="qw-check-row">
        <input type="checkbox" data-qw-check="allow_http" ${d.allow_http ? "checked" : ""}>
        <span>允许局域网 HTTP / 内网地址（仅限内网自建中转站）</span>
      </label>
    `;
  }

  function renderWizardDetectNotice(w) {
    const det = w?.detectResult;
    if (!det) return "";
    return `
      <div class="qw-notice ${det.ok ? (det.confidence === "high" ? "is-ok" : "is-warn") : "is-error"}">
        <div>
          <strong>${esc(det.reason || "识别结果")}</strong>
          ${det.auth_hint ? `<div class="qw-field-hint">${esc(det.auth_hint)}</div>` : ""}
          ${(det.warnings || []).map(warn => `<div class="qw-field-hint">⚠ ${esc(warn)}</div>`).join("")}
        </div>
      </div>
    `;
  }

  function renderWizardStep1(ctx) {
    const q = ctx.q;
    const w = q.wizard;
    const d = w.draft;
    const adapters = (q.data?.adapters || []).filter(a => a.id !== "unsupported_official" || d.adapter_id === "unsupported_official");

    return `
      <div class="qw-segment" role="tablist" aria-label="站点连接来源">
        <button type="button" role="tab" aria-selected="${d.source_mode === "astrbot_provider"}" class="${d.source_mode === "astrbot_provider" ? "is-active" : ""}" data-qw-source-mode="astrbot_provider">复用 AstrBot 供应商（推荐）</button>
        <button type="button" role="tab" aria-selected="${d.source_mode === "manual"}" class="${d.source_mode === "manual" ? "is-active" : ""}" data-qw-source-mode="manual">手动填写站点地址</button>
      </div>

      <div class="qw-source-slot" data-qw-source-slot>${renderWizardStep1Source(ctx)}</div>

      <div class="qw-detect-slot" data-qw-detect-slot>${renderWizardDetectNotice(w)}</div>

      <div class="qw-field">
        <span>站点协议类型（已自动选中，也可手动点选预设）</span>
        <div class="qw-presets" role="radiogroup" aria-label="站点协议预设">
          ${adapters.map(a => `
            <button type="button" class="qw-preset-chip ${d.adapter_id === a.id ? "is-active" : ""}" data-qw-pick-adapter="${esc(a.id)}" title="${esc(a.summary)}">${esc(a.short_name)}</button>
          `).join("")}
        </div>
        <span class="qw-field-hint" data-qw-adapter-summary>${esc(adapterById(q, d.adapter_id)?.summary || "")}</span>
      </div>
    `;
  }

  function qwSecretPillState({ saved = false, hint = "", draft = "", clear = false, kind = "key" } = {}) {
    if (clear) return { cls: "is-warn", text: kind === "proxy" ? "⚠ 保存后清除代理" : "⚠ 保存后清除" };
    if (String(draft || "").trim()) return { cls: "is-pending", text: kind === "proxy" ? "● 待保存新配置 · 点击保存生效" : "● 待保存新密钥 · 点击保存生效" };
    if (saved) return { cls: "is-saved", text: hint ? `✓ 已保存 · ${hint}` : "✓ 已保存" };
    return { cls: "is-empty", text: "未配置" };
  }
  function qwSecretPillMarkup(name, opts) {
    const st = qwSecretPillState(opts);
    return `<span class="qw-secret-pill ${st.cls}" data-qw-secret-pill="${esc(name)}">${esc(st.text)}</span>`;
  }
  function syncQwSecretPill(ctx, name) {
    const w = ctx.q.wizard;
    const dom = getLiveDom(ctx);
    if (!w || !dom?.content) return;
    const d = w.draft;
    const isProxy = name === "proxy_url";
    const opts = isProxy
      ? { saved: d.has_proxy, hint: d.proxy_hint || "", draft: d.proxy_url, clear: d.clear_proxy_url, kind: "proxy" }
      : { saved: d.has_token, hint: d.token_hint || "", draft: d.auth_token, clear: d.clear_auth_token, kind: "key" };
    const st = qwSecretPillState(opts);
    for (const pill of dom.content.querySelectorAll(`[data-qw-secret-pill="${name}"]`)) {
      pill.classList.remove("is-empty", "is-saved", "is-pending", "is-warn");
      pill.classList.add(st.cls);
      pill.textContent = st.text;
    }
  }

  function renderDynamicField(field, d, w) {
    const val = d[field.name] ?? field.default ?? "";
    const isHighlight = w.highlightField === field.name;
    const reqMark = field.required ? " *" : "";

    if (field.name === "auth_token") {
      const adapter = w._adapter;
      if (d.source_mode === "astrbot_provider" && adapter?.capabilities?.supports_provider_reuse && !field.required) {
        return `<div class="qw-notice is-ok">
          <span>已绑定 AstrBot 供应商，后端查询时自动读取最新 API Key 与代理，无需重复填写密钥。</span>
        </div>`;
      }
      const placeholder = d.has_token
        ? (d.token_hint ? `已保存（${d.token_hint}）· 留空保留` : "已保存密钥；留空保留当前值，输入新值可更换")
        : field.placeholder;
      return `
        <label class="qw-field ${isHighlight ? "is-highlight" : ""}" data-qw-field-wrap="auth_token">
          <span class="qw-secret-label-row"><span>${esc(field.label)}${reqMark}</span>${qwSecretPillMarkup("auth_token", { saved: d.has_token, hint: d.token_hint || "", draft: d.auth_token, clear: d.clear_auth_token })}</span>
          <input type="password" data-qw-field="auth_token" autocomplete="new-password"
            placeholder="${esc(placeholder)}"
            value="${esc(d.auth_token)}"${d.clear_auth_token ? " disabled" : ""}>
          ${field.hint ? `<span class="qw-field-hint">${esc(field.hint)}</span>` : ""}
        </label>
        ${d.has_token ? `<label class="qw-check-row"><input type="checkbox" data-qw-check="clear_auth_token" ${d.clear_auth_token ? "checked" : ""}><span>清除已保存的令牌 / 密钥</span></label>` : ""}
      `;
    }

    if (field.kind === "select") {
      return `
        <label class="qw-field ${isHighlight ? "is-highlight" : ""}" data-qw-field-wrap="${esc(field.name)}">
          <span>${esc(field.label)}${reqMark}</span>
          <select data-qw-field="${esc(field.name)}">
            ${(field.options || []).map(opt => `<option value="${esc(opt.value)}" ${String(val) === String(opt.value) ? "selected" : ""}>${esc(opt.label)}</option>`).join("")}
          </select>
          ${field.hint ? `<span class="qw-field-hint">${esc(field.hint)}</span>` : ""}
        </label>
      `;
    }

    if (field.kind === "textarea") {
      return `
        <label class="qw-field ${isHighlight ? "is-highlight" : ""}" data-qw-field-wrap="${esc(field.name)}">
          <span>${esc(field.label)}${reqMark}</span>
          <textarea data-qw-field="${esc(field.name)}" spellcheck="false" placeholder="${esc(field.placeholder)}">${esc(val)}</textarea>
          ${field.hint ? `<span class="qw-field-hint">${esc(field.hint)}</span>` : ""}
        </label>
      `;
    }

    return `
      <label class="qw-field ${isHighlight ? "is-highlight" : ""}" data-qw-field-wrap="${esc(field.name)}">
        <span>${esc(field.label)}${reqMark}</span>
        <input type="${field.kind === "number" ? "number" : "text"}" step="any" data-qw-field="${esc(field.name)}"
          placeholder="${esc(field.placeholder)}" value="${esc(val)}" autocomplete="off">
        ${field.hint ? `<span class="qw-field-hint">${esc(field.hint)}</span>` : ""}
      </label>
    `;
  }

  function renderTestResultMarkup(w, { fresh = false } = {}) {
    if (!w) return "";
    if (w.testing) {
      return `<div class="qw-notice" role="status" aria-live="polite"><span>正在测试站点连通性…</span></div>`;
    }
    const snap = w.testResult;
    if (!snap) return "";
    const freshCls = fresh ? " is-fresh" : "";
    if (snap.ok) {
      let previewAmount = w.draft.adapter_id === "siliconflow" ? "密钥可用" : "不限额";
      if (snap.remaining != null) {
        const m = formatMoney(snap.remaining, snap.display_type, snap.symbol);
        previewAmount = m.unit === "¥" || m.unit === "$" ? m.unit + m.num : `${m.num} ${m.unit}`.trim();
      } else if (snap.used != null) {
        const usedM = formatMoney(snap.used, snap.display_type, snap.symbol);
        const usedStr = usedM.unit === "¥" || usedM.unit === "$" ? usedM.unit + usedM.num : `${usedM.num} ${usedM.unit}`.trim();
        previewAmount = `不限额（已用 ${usedStr}）`;
      }
      return `
        <div class="qw-test-preview${freshCls}" role="status" aria-live="polite">
          <div><strong>连通性测试通过</strong>${snap.latency_ms ? ` · <span class="qw-num">${snap.latency_ms} ms</span>` : ""}</div>
          <div class="qw-test-preview-amount qw-num">${esc(previewAmount)}</div>
          <div>${[snap.group_name ? `分组/套餐：${snap.group_name}` : "", snap.account_name ? `账号：${snap.account_name}` : "", snap.extra || ""].filter(Boolean).map(esc).join(" · ")}</div>
          ${snap.last_used_at ? `<div class="qw-num">最近消费：${esc(formatShortTime(snap.last_used_at))}${snap.last_used_model ? " · " + esc(snap.last_used_model) : ""}</div>` : ""}
        </div>
      `;
    }
    const isSelfHealed = snap.error_code === "requires_user_id";
    return `
      <div class="qw-test-preview ${isSelfHealed ? "is-warn" : "is-fail"}${freshCls}" role="alert">
        <strong>${esc(isSelfHealed ? `检测到该站点要求携带 ${snap.detected_header || "New-Api-User"}，已为您展开「站点用户 ID」` : (snap.error || "测试未通过"))}</strong>
        ${snap.repair_hint ? `<div>${esc(snap.repair_hint)}</div>` : ""}
      </div>
    `;
  }

  function renderLoginNoticeMarkup(w) {
    if (!w?.loginMsg) return "";
    return `<div class="qw-notice ${w.loginBad ? "is-error" : "is-ok"}" role="status"><span>${esc(w.loginMsg)}</span></div>`;
  }

  function renderProtocolBannerMarkup(adapter, adapterId) {
    return `
      <div class="qw-notice">
        <span>当前协议：<strong>${esc(adapter?.name || adapterId)}</strong></span>
        <button type="button" class="qw-btn small" data-qw-step="1">修改类型 / 来源</button>
      </div>
      ${adapter?.auth_guide ? `<div class="qw-field-hint">${esc(adapter.auth_guide)}</div>` : ""}
    `;
  }

  const PROTOCOL_OVERRIDE_FIELD_NAMES = new Set(["display_type", "quota_per_unit"]);

  function formatCompactRateNum(value) {
    const n = Number(value);
    if (!Number.isFinite(n) || n <= 0) return "";
    if (Math.abs(n - Math.round(n)) < 1e-6) return String(Math.round(n));
    return String(Number(n.toFixed(4)));
  }

  function formatDiscountZh(disc) {
    const n = Number(disc);
    if (!Number.isFinite(n) || n <= 0) return "";
    if (n > 0 && n < 1) {
      const zhe = Number((n * 10).toFixed(2));
      return `${zhe} 折`;
    }
    return `×${formatCompactRateNum(n)}`;
  }

  function isNewApiAdapterId(adapterId) {
    return adapterId === "newapi" || adapterId === "newapi_user_id";
  }

  function resolveStationAutoMeta(ctx, draft) {
    const q = ctx.q;
    const w = q.wizard;
    const testSnap = w?.testResult?.ok ? w.testResult : null;
    const cachedSnap = draft?.id ? (q.data?.snapshots?.[draft.id] || null) : null;
    const snap = testSnap || (cachedSnap?.ok ? cachedSnap : null);
    const det = w?.detectResult?.ok ? w.detectResult : null;
    const fxRate = Number(q.data?.summary?.usd_cny_rate) || 7.2;

    const autoDisplayType = String(snap?.display_type || det?.display_type || "").trim().toUpperCase();
    const overrideDisplayType = String(draft?.display_type || "").trim().toUpperCase();
    const effectiveDisplayType = overrideDisplayType || autoDisplayType;

    const rawSym = snap?.symbol || det?.symbol || "";
    const symbol = effectiveDisplayType === "CNY"
      ? "¥"
      : (effectiveDisplayType === "USD"
          ? "$"
          : (effectiveDisplayType === "TOKENS" ? "tokens" : (rawSym || "")));
    const unitLabel = symbol || (effectiveDisplayType === "CREDIT" ? "站内单位" : "站内单位");

    const customRateRaw = snap?.custom_exchange_rate ?? det?.custom_exchange_rate ?? null;
    const customRate = customRateRaw != null && Number.isFinite(Number(customRateRaw)) && Number(customRateRaw) > 0
      ? Number(customRateRaw)
      : null;

    const sitePriceRaw = snap?.site_recharge_price ?? det?.site_price ?? null;
    const sitePrice = sitePriceRaw != null && Number.isFinite(Number(sitePriceRaw)) && Number(sitePriceRaw) > 0
      ? Number(sitePriceRaw)
      : null;

    const perUnitRaw = Number(draft?.quota_per_unit) > 0
      ? Number(draft.quota_per_unit)
      : (Number(snap?.quota_per_unit) > 0 ? Number(snap.quota_per_unit) : (Number(det?.quota_per_unit) > 0 ? Number(det.quota_per_unit) : 500000));

    const autoInferredFiat = autoDisplayType === "CNY" || autoDisplayType === "USD"
      ? autoDisplayType
      : String(snap?.inferred_fiat_currency || snap?.fiat_currency || "").trim().toUpperCase();
    const validAutoFiat = autoInferredFiat === "CNY" || autoInferredFiat === "USD" ? autoInferredFiat : "";
    const overrideFiat = String(draft?.fiat_currency || "").trim().toUpperCase();
    const effectiveFiatCur = (overrideFiat === "CNY" || overrideFiat === "USD")
      ? overrideFiat
      : (validAutoFiat || "CNY");

    let autoUnitsPerCny = null;
    if (effectiveDisplayType === "CREDIT" && customRate && sitePrice && (validAutoFiat === "CNY" || (!validAutoFiat && sitePrice < 4.5))) {
      autoUnitsPerCny = customRate / sitePrice;
    }
    const autoUnitsPerFiat = effectiveFiatCur === "CNY" ? autoUnitsPerCny : null;

    const balanceNative = snap?.ok && snap?.remaining != null && Number.isFinite(Number(snap.remaining))
      ? Number(snap.remaining)
      : null;
    const hasAuto = Boolean(autoDisplayType);
    const hasProtocolOverride = Boolean(overrideDisplayType || (String(draft?.quota_per_unit ?? "").trim() && Number(draft.quota_per_unit) > 0));
    const hasConvOverride = Boolean(
      overrideFiat
      || String(draft?.fiat_per_base_unit ?? "").trim()
      || String(draft?.conv_units_per_fiat ?? "").trim()
      || String(draft?.conv_discount ?? "").trim()
    );

    let summaryLine = "尚未读取站点币种 · 保存或点「测试连通性」后将自动识别";
    if (effectiveDisplayType === "CNY") {
      summaryLine = overrideDisplayType
        ? "已手动覆写为 人民币 (¥) 计价"
        : "已自动识别：站内直接以 人民币 (¥) 计价 · 默认无需换算";
    } else if (effectiveDisplayType === "USD") {
      summaryLine = overrideDisplayType
        ? "已手动覆写为 美元 ($) 计价"
        : "已自动识别：站内直接以 美元 ($) 计价 · 默认无需换算";
    } else if (effectiveDisplayType === "TOKENS") {
      summaryLine = overrideDisplayType
        ? "已手动覆写为 原始 Token 计价"
        : "已自动识别：站内按 原始 Token 计价";
    } else if (effectiveDisplayType === "CREDIT") {
      const symText = symbol || "自定义单位";
      if (autoUnitsPerCny != null && autoUnitsPerCny > 0) {
        const rateTxt = formatCompactRateNum(autoUnitsPerCny);
        summaryLine = `已自动识别：站内单位 ${symText} · 默认 ${rateTxt} ${symText} = ¥1`;
      } else {
        summaryLine = `已自动识别：站内单位 ${symText} · 可在下方设置法币折算比例`;
      }
    }

    return {
      hasAuto,
      autoDisplayType,
      effectiveDisplayType,
      symbol,
      unitLabel,
      customRate,
      sitePrice,
      perUnit: perUnitRaw,
      autoInferredFiat: validAutoFiat,
      effectiveFiatCur,
      autoUnitsPerCny,
      autoUnitsPerFiat,
      balanceNative,
      fxRate,
      hasProtocolOverride,
      hasConvOverride,
      summaryLine,
    };
  }

  function conversionUnitsPlaceholder(meta) {
    if (meta.autoUnitsPerFiat != null) {
      return `留空自动（默认 ${formatCompactRateNum(meta.autoUnitsPerFiat)}）`;
    }
    const fiatSym = meta.effectiveFiatCur === "USD" ? "$" : "¥";
    return meta.effectiveFiatCur === "USD"
      ? `请填写（例：10 表示 10 单位 = ${fiatSym}1）`
      : `留空自动（例：10 表示 10 单位 = ${fiatSym}1）`;
  }

  function initConversionInputsFromDraft(ctx, draft) {
    if (!draft || !isNewApiAdapterId(draft.adapter_id)) return;
    const rawPbu = String(draft.fiat_per_base_unit ?? "").trim();
    if (!rawPbu) {
      draft.conv_units_per_fiat = "";
      draft.conv_discount = "";
      draft.conv_touched = false;
      return;
    }
    const pbu = Number(rawPbu);
    if (!Number.isFinite(pbu) || pbu <= 0) {
      draft.conv_units_per_fiat = "";
      draft.conv_discount = "";
      draft.conv_touched = false;
      return;
    }
    const meta = resolveStationAutoMeta(ctx, draft);
    if (meta.customRate && meta.sitePrice && meta.autoInferredFiat === "CNY") {
      const ratio = pbu / meta.sitePrice;
      if (ratio >= 0.45 && ratio < 1 && Math.abs(ratio * 100 - Math.round(ratio * 100)) < 1e-3) {
        draft.conv_units_per_fiat = "";
        draft.conv_discount = formatCompactRateNum(ratio);
      } else {
        draft.conv_units_per_fiat = formatCompactRateNum(meta.customRate / pbu);
        draft.conv_discount = "";
      }
    } else if (meta.customRate) {
      draft.conv_units_per_fiat = formatCompactRateNum(meta.customRate / pbu);
      draft.conv_discount = "";
    } else if (pbu >= 0.45 && pbu < 1) {
      draft.conv_units_per_fiat = "";
      draft.conv_discount = formatCompactRateNum(pbu);
    } else {
      draft.conv_units_per_fiat = formatCompactRateNum(1 / pbu);
      draft.conv_discount = "";
    }
    draft.conv_touched = false;
  }

  function recomputeFiatPerBaseUnit(ctx) {
    const w = ctx.q.wizard;
    if (!w) return;
    const d = w.draft;
    const unitsRaw = String(d.conv_units_per_fiat ?? "").trim();
    const discRaw = String(d.conv_discount ?? "").trim();
    if (!unitsRaw && !discRaw) {
      d.fiat_per_base_unit = "";
      return;
    }
    const unitsNum = unitsRaw ? Number(unitsRaw) : null;
    const discNum = discRaw ? Number(discRaw) : null;
    if ((unitsRaw && (!Number.isFinite(unitsNum) || unitsNum <= 0))
      || (discRaw && (!Number.isFinite(discNum) || discNum <= 0))) {
      return;
    }
    const meta = resolveStationAutoMeta(ctx, d);
    const cRate = meta.customRate || 1;
    const baseUnits = unitsNum != null ? unitsNum : (meta.autoUnitsPerFiat || cRate);
    const mult = discNum != null ? discNum : 1;
    const pbu = (cRate / baseUnits) * mult;
    if (Number.isFinite(pbu) && pbu > 0) {
      d.fiat_per_base_unit = String(Number(pbu.toFixed(6)));
    }
  }

  function renderConversionSummaryMarkup(ctx, d) {
    const meta = resolveStationAutoMeta(ctx, d);
    const canReset = meta.hasConvOverride || meta.hasProtocolOverride;
    const facts = [];
    if (meta.balanceNative != null) {
      const balTxt = formatMoneyText(meta.balanceNative, meta.effectiveDisplayType || "CREDIT", meta.symbol);
      facts.push(`当前站内余额 ${balTxt}`);
    }
    if (meta.hasAuto && meta.perUnit > 0 && meta.effectiveDisplayType !== "TOKENS") {
      facts.push(`除数 ${Math.round(meta.perUnit).toLocaleString("zh-CN")}`);
    }
    if (meta.hasProtocolOverride) {
      facts.push("已启用底层覆写");
    }
    return `
      <div class="qw-conv-summary-top">
        <div class="qw-conv-summary-copy">
          <span class="qw-pill ${meta.hasAuto ? "ok" : ""}">${meta.hasAuto ? "自动识别" : "待识别"}</span>
          <strong class="qw-conv-summary-title">${esc(meta.summaryLine)}</strong>
        </div>
        ${canReset ? `<button type="button" class="qw-btn small" data-qw-conv-reset>恢复自动识别</button>` : ""}
      </div>
      ${facts.length ? `<div class="qw-conv-summary-facts qw-num">${facts.map(esc).join(" · ")}</div>` : ""}
    `;
  }

  function renderConversionPreviewMarkup(ctx, d) {
    const meta = resolveStationAutoMeta(ctx, d);
    const unitsRaw = String(d.conv_units_per_fiat ?? "").trim();
    const discRaw = String(d.conv_discount ?? "").trim();
    const unitsNum = unitsRaw ? Number(unitsRaw) : null;
    const discNum = discRaw ? Number(discRaw) : null;

    if ((unitsRaw && (!Number.isFinite(unitsNum) || unitsNum <= 0))
      || (discRaw && (!Number.isFinite(discNum) || discNum <= 0))) {
      return `<div class="qw-conv-preview-line is-warn">请输入大于 0 的数字（例如「10」或 8 折填「0.8」）。</div>`;
    }

    const fiatCur = meta.effectiveFiatCur;
    const fiatSym = fiatCur === "USD" ? "$" : "¥";
    const altCur = fiatCur === "USD" ? "CNY" : "USD";
    const altSym = altCur === "USD" ? "$" : "¥";
    const unitLbl = meta.symbol || "单位";

    let effUnitsPerFiat = null;
    if (unitsNum != null || discNum != null) {
      const baseUnits = unitsNum != null ? unitsNum : (meta.autoUnitsPerFiat || meta.customRate || 1);
      const mult = discNum != null ? discNum : 1;
      effUnitsPerFiat = baseUnits / mult;
    } else if (String(d.fiat_per_base_unit ?? "").trim()) {
      const pbu = Number(d.fiat_per_base_unit);
      if (Number.isFinite(pbu) && pbu > 0) effUnitsPerFiat = (meta.customRate || 1) / pbu;
    } else if (meta.autoUnitsPerFiat != null && meta.autoUnitsPerFiat > 0) {
      effUnitsPerFiat = meta.autoUnitsPerFiat;
    }

    if (!effUnitsPerFiat || !Number.isFinite(effUnitsPerFiat) || effUnitsPerFiat <= 0) {
      const emptyHint = fiatCur === "USD"
        ? "预览：已选美元 ($) 结算，请在上方填写「1 美元 = 多少站内单位」后即可实时折算。"
        : "预览：留空将自动跟随站点换算比例；填写上方任意一项即可实时预览折算结果。";
      return `<div class="qw-conv-preview-line">${emptyHint}</div>`;
    }

    const sampleNative = 100;
    const sampleFiat = sampleNative / effUnitsPerFiat;
    const sampleAlt = convertFiatValue(sampleFiat, fiatCur, altCur, meta.fxRate);
    const sampleFiatTxt = `${fiatSym}${sampleFiat.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
    const sampleAltTxt = sampleAlt != null
      ? `（约 ${altSym}${sampleAlt.toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}）`
      : "";
    const discNote = discNum != null && Math.abs(discNum - 1) > 1e-6
      ? ` · 已按 ${formatDiscountZh(discNum)} 计`
      : "";
    const balanceLine = meta.balanceNative != null
      ? `<div class="qw-conv-preview-sub qw-num">当前余额 ${esc(meta.balanceNative.toLocaleString("zh-CN", { maximumFractionDigits: 2 }))} ${esc(unitLbl)} → 卡片将显示 <strong>${esc(fiatSym)}${esc((meta.balanceNative / effUnitsPerFiat).toLocaleString("zh-CN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }))}</strong></div>`
      : "";

    return `
      <div class="qw-conv-preview-line qw-num">
        <span class="qw-conv-preview-tag">预览</span>
        <span>站内 100 ${esc(unitLbl)} → 折合 <strong>${esc(sampleFiatTxt)}</strong>${esc(sampleAltTxt)}${esc(discNote)}</span>
      </div>
      ${balanceLine}
    `;
  }

  function renderNewApiConversionCardInner(ctx, d) {
    const meta = resolveStationAutoMeta(ctx, d);
    const showInputs = (
      meta.effectiveDisplayType === "CREDIT"
      || !meta.hasAuto
      || meta.hasConvOverride
    );
    const fiatLabel = meta.effectiveFiatCur === "USD" ? "1 美元" : "1 元人民币";
    const unitsPlaceholder = conversionUnitsPlaceholder(meta);
    const unitSuffix = meta.symbol ? `（${meta.symbol}）` : "";

    return `
        <div class="qw-conv-summary" data-qw-conv-summary>${renderConversionSummaryMarkup(ctx, d)}</div>
        ${showInputs ? `
          <div class="qw-conv-controls" data-qw-conv-controls>
            <div class="qw-conv-fiat-row">
              <span class="qw-conv-row-label">折合结算币种</span>
              <div class="qw-conv-segment" role="radiogroup" aria-label="折合结算币种">
                <button type="button" role="radio" aria-checked="${!d.fiat_currency}" class="${!d.fiat_currency ? "is-active" : ""}" data-qw-fiat-cur="">自动识别</button>
                <button type="button" role="radio" aria-checked="${d.fiat_currency === "CNY"}" class="${d.fiat_currency === "CNY" ? "is-active" : ""}" data-qw-fiat-cur="CNY">人民币 ¥</button>
                <button type="button" role="radio" aria-checked="${d.fiat_currency === "USD"}" class="${d.fiat_currency === "USD" ? "is-active" : ""}" data-qw-fiat-cur="USD">美元 $</button>
              </div>
            </div>
            <div class="qw-field-grid">
              <label class="qw-field">
                <span data-qw-conv-units-label>${esc(fiatLabel)} = 多少站内单位${esc(unitSuffix)}</span>
                <input type="number" min="0" step="any" data-qw-conv-input="conv_units_per_fiat" placeholder="${esc(unitsPlaceholder)}" value="${esc(d.conv_units_per_fiat)}">
                <span class="qw-field-hint">按站点官方标价换算；正常站点留空自动即可。</span>
              </label>
              <label class="qw-field">
                <span>充值折扣（可选）</span>
                <input type="number" min="0" step="any" data-qw-conv-input="conv_discount" placeholder="原价留空，如 8 折填 0.8" value="${esc(d.conv_discount)}">
                <span class="qw-field-hint">按实付折后价估算余额，如 95 折填 0.95。</span>
              </label>
            </div>
            <div class="qw-conv-preview" data-qw-conv-preview>${renderConversionPreviewMarkup(ctx, d)}</div>
          </div>
        ` : ""}
    `;
  }

  function renderNewApiConversionCard(ctx, d) {
    if (!isNewApiAdapterId(d.adapter_id)) return "";
    return `
      <section class="qw-conv-card" data-qw-conv-card aria-label="币种与法币换算">
        ${renderNewApiConversionCardInner(ctx, d)}
      </section>
    `;
  }

  function patchConversionSlots(ctx, { syncInputs = false } = {}) {
    const dom = getLiveDom(ctx);
    const w = ctx.q.wizard;
    if (!dom?.modal || !w) {
      if (!dom) ctx.render();
      return;
    }
    const content = dom.modal.stepContent;
    const d = w.draft;
    const meta = resolveStationAutoMeta(ctx, d);
    const cardEl = content.querySelector?.("[data-qw-conv-card]");
    const shouldShowControls = Boolean(meta.effectiveDisplayType === "CREDIT" || !meta.hasAuto || meta.hasConvOverride);
    const hasControls = Boolean(cardEl?.querySelector?.("[data-qw-conv-controls]"));
    if (cardEl && hasControls !== shouldShowControls) {
      cardEl.innerHTML = renderNewApiConversionCardInner(ctx, d);
    } else {
      const summaryEl = content.querySelector?.("[data-qw-conv-summary]");
      if (summaryEl) summaryEl.innerHTML = renderConversionSummaryMarkup(ctx, d);
      const previewEl = content.querySelector?.("[data-qw-conv-preview]");
      if (previewEl) previewEl.innerHTML = renderConversionPreviewMarkup(ctx, d);
      const unitsLblEl = content.querySelector?.("[data-qw-conv-units-label]");
      if (unitsLblEl) {
        const fiatLabel = meta.effectiveFiatCur === "USD" ? "1 美元" : "1 元人民币";
        const unitSuffix = meta.symbol ? `（${meta.symbol}）` : "";
        unitsLblEl.textContent = `${fiatLabel} = 多少站内单位${unitSuffix}`;
      }
      const unitsInputEl = content.querySelector?.('[data-qw-conv-input="conv_units_per_fiat"]');
      if (unitsInputEl) {
        unitsInputEl.setAttribute?.("placeholder", conversionUnitsPlaceholder(meta));
      }
      content.querySelectorAll?.("[data-qw-fiat-cur]").forEach(btn => {
        const active = (btn.dataset.qwFiatCur || "") === (d.fiat_currency || "");
        btn.classList.toggle("is-active", active);
        btn.setAttribute("aria-checked", String(active));
      });
      if (syncInputs) {
        if (unitsInputEl) unitsInputEl.value = d.conv_units_per_fiat;
        const discInput = content.querySelector?.('[data-qw-conv-input="conv_discount"]');
        if (discInput) discInput.value = d.conv_discount;
      }
    }
    const protoBadge = content.querySelector?.("[data-qw-protocol-override-badge]");
    if (protoBadge) {
      protoBadge.textContent = meta.hasProtocolOverride ? "已覆写" : "仅站点识别异常时使用";
      protoBadge.className = meta.hasProtocolOverride ? "qw-pill warn" : "qw-details-meta";
    }
    if (syncInputs) {
      const dtSelect = content.querySelector?.('[data-qw-field="display_type"]');
      if (dtSelect) dtSelect.value = d.display_type;
      const qpuInput = content.querySelector?.('[data-qw-field="quota_per_unit"]');
      if (qpuInput) qpuInput.value = d.quota_per_unit;
    }
  }

  function renderWizardStep2(ctx) {
    const q = ctx.q;
    const w = q.wizard;
    const d = w.draft;
    const adapter = adapterById(q, d.adapter_id);
    w._adapter = adapter;
    const allFields = adapter?.fields || [];
    const primaryFields = allFields.filter(f => f.group !== "advanced");
    const advancedFields = allFields.filter(f => f.group === "advanced");
    const isNewApi = isNewApiAdapterId(d.adapter_id);
    const regularAdvancedFields = isNewApi
      ? advancedFields.filter(f => !PROTOCOL_OVERRIDE_FIELD_NAMES.has(f.name))
      : advancedFields;
    const protocolOverrideFields = isNewApi
      ? advancedFields.filter(f => PROTOCOL_OVERRIDE_FIELD_NAMES.has(f.name))
      : [];
    const supportsLogin = Boolean(adapter?.capabilities?.supports_one_time_login);
    const checkOnly = isKeyCheckDraft(q, d);
    const walletMode = checkOnly || isWalletDraft(q, d);
    const autoMeta = isNewApi ? resolveStationAutoMeta(ctx, d) : null;

    return `
      <div data-qw-protocol-banner>${renderProtocolBannerMarkup(adapter, d.adapter_id)}</div>

      <label class="qw-field" data-qw-field-wrap="name">
        <span>站点名称 *</span>
        <input type="text" data-qw-field="name" maxlength="64" placeholder="例如：主力中转站 / DeepSeek 官方" value="${esc(d.name)}">
      </label>

      ${d.source_mode === "manual" && d.adapter_id !== "custom_script" ? `
        <label class="qw-field" data-qw-field-wrap="base_url">
          <span>站点地址 *</span>
          <input type="url" data-qw-field="base_url" maxlength="2048" placeholder="https://api.example.com" value="${esc(d.base_url)}">
        </label>
      ` : ""}

      <div data-qw-primary-fields>${primaryFields.map(f => renderDynamicField(f, d, w)).join("")}</div>

      ${supportsLogin ? `
        <details class="qw-details" data-qw-login-details ${w.loginOpen ? "open" : ""}>
          <summary data-qw-toggle-login>没有手动找令牌？用账号密码一次性获取（密码绝不保存）</summary>
          <div class="qw-details-body">
            <div class="qw-field-grid">
              <label class="qw-field">
                <span>站点用户名</span>
                <input type="text" data-qw-login-field="loginUser" value="${esc(w.loginUser)}" autocomplete="off" placeholder="登录用户名">
              </label>
              <label class="qw-field">
                <span>站点密码（仅内存使用一次）</span>
                <input type="password" data-qw-login-field="loginPass" value="${esc(w.loginPass)}" autocomplete="new-password" placeholder="换取后立即销毁">
              </label>
            </div>
            <div class="qw-toolbar">
              <button type="button" class="qw-btn small soft" data-qw-exchange-token ${w.loginBusy ? "disabled" : ""}>${w.loginBusy ? "正在登录换取…" : "一次性换取令牌并读取 UID"}</button>
              <span class="qw-field-hint">若站点开启了 2FA 或 Turnstile，请手动复制系统访问令牌。</span>
            </div>
          </div>
        </details>
      ` : ""}
      <div class="qw-login-slot" data-qw-login-slot>${renderLoginNoticeMarkup(w)}</div>

      ${(() => {
        const snap = d.id ? q.data?.snapshots?.[d.id] : null;
        const eff = d.id ? q.data?.summary?.effective_thresholds_by_id?.[d.id] : null;
        const draftUnit = eff?.unit || snap?.display_type || d.display_type || (d.adapter_id === "deepseek" || d.adapter_id === "siliconflow" || d.adapter_id === "moonshot" ? "CNY" : (d.adapter_id === "openrouter" || d.adapter_id === "sub2api" || d.adapter_id === "openai_billing" ? "USD" : "CNY"));
        const draftSym = eff?.symbol || snap?.symbol || (draftUnit === "CNY" ? "¥" : draftUnit === "USD" ? "$" : "");
        const unitLabel = draftSym && draftSym !== draftUnit ? `${draftSym} ${draftUnit}` : (draftUnit || "站内单位");
        const presets = thresholdPresetsFor(draftUnit, draftSym, eff?.fiat_per_native || null);
        if (checkOnly || !walletMode) return "";
        const defHint = draftUnit === "USD" ? "留空默认 $2 / $0.5" : draftUnit === "CNY" ? "留空默认 ¥10 / ¥3" : "留空按折合法币默认预警";
        return `
          <section class="qw-threshold-card" data-qw-wallet-thresholds aria-label="余额预警线设置">
            <div class="qw-threshold-card-head">
              <strong>余额预警线（${esc(unitLabel)}）</strong>
              <span class="qw-field-hint">按量钱包按绝对余额告警 · 填 0 关闭</span>
            </div>
            <div class="qw-threshold-presets" role="group" aria-label="预警线快捷预设">
              ${presets.map(p => `<button type="button" class="qw-preset-chip qw-th-preset${String(d.low_threshold).trim() === String(p.low) ? " is-active" : ""}" data-qw-draft-th-low="${esc(p.low)}" data-qw-draft-th-crit="${esc(p.critical)}">${esc(p.label)}</button>`).join("")}
            </div>
            <div class="qw-field-grid">
              <label class="qw-field">
                <span>偏低预警金额（${esc(unitLabel)}）</span>
                <input type="number" min="0" step="any" data-qw-field="low_threshold" placeholder="${esc(defHint)}" value="${esc(d.low_threshold)}">
              </label>
              <label class="qw-field">
                <span>告急预警金额（${esc(unitLabel)}）</span>
                <input type="number" min="0" step="any" data-qw-field="critical_threshold" placeholder="低于此值标红告急（可选）" value="${esc(d.critical_threshold)}">
              </label>
            </div>
          </section>
        `;
      })()}

      ${renderNewApiConversionCard(ctx, d)}

      <details class="qw-details" data-qw-advanced-details ${w.advancedOpen ? "open" : ""}>
        <summary data-qw-toggle-advanced>高级与连接设置（刷新间隔 / 代理${checkOnly ? "" : " / 余额感知"}${protocolOverrideFields.length ? " / 底层覆写" : ""}）</summary>
        <div class="qw-details-body">
          <div data-qw-advanced-fields>${regularAdvancedFields.map(f => renderDynamicField(f, d, w)).join("")}</div>
          ${walletMode ? `
            <div class="qw-field-grid">
              <label class="qw-field">
                <span>自动刷新间隔（秒）</span>
                <input type="number" min="60" max="86400" step="1" data-qw-field="interval_sec" value="${esc(d.interval_sec)}">
                <span class="qw-field-hint">建议 180–600 秒，避免触发站点频控。</span>
              </label>
              <label class="qw-field">
                <span class="qw-secret-label-row"><span>站点专用代理（可选）</span>${qwSecretPillMarkup("proxy_url", { saved: d.has_proxy, hint: d.proxy_hint || "", draft: d.proxy_url, clear: d.clear_proxy_url, kind: "proxy" })}</span>
                <input type="password" data-qw-field="proxy_url" autocomplete="new-password"
                  placeholder="${esc(d.has_proxy ? (d.proxy_hint ? `已保存（${d.proxy_hint}）· 留空保留` : "已保存代理；留空保留，输入可更换") : "http://host:port 或 socks5://...")}"
                  value="${esc(d.proxy_url)}"${d.clear_proxy_url ? " disabled" : ""}>
                <span class="qw-field-hint">留空自动沿用 AstrBot 全局代理或直连。</span>
              </label>
            </div>
          ` : `
            <div class="qw-field-grid">
              <label class="qw-field">
                <span>自动刷新间隔（秒）</span>
                <input type="number" min="60" max="86400" step="1" data-qw-field="interval_sec" value="${esc(d.interval_sec)}">
              </label>
              <label class="qw-field">
                <span>偏低比例阈值（%）</span>
                <input type="number" min="0" max="100" step="1" data-qw-field="low_percent" value="${esc(d.low_percent)}">
              </label>
              <label class="qw-field">
                <span>偏低金额阈值（可选）</span>
                <input type="number" min="0" step="any" data-qw-field="low_threshold" placeholder="留空按比例判定" value="${esc(d.low_threshold)}">
              </label>
              <label class="qw-field">
                <span>告急金额阈值（可选）</span>
                <input type="number" min="0" step="any" data-qw-field="critical_threshold" placeholder="低于此值标红告急" value="${esc(d.critical_threshold)}">
              </label>
            </div>
            <label class="qw-field">
              <span class="qw-secret-label-row"><span>站点专用代理（可选）</span>${qwSecretPillMarkup("proxy_url", { saved: d.has_proxy, hint: d.proxy_hint || "", draft: d.proxy_url, clear: d.clear_proxy_url, kind: "proxy" })}</span>
              <input type="password" data-qw-field="proxy_url" autocomplete="new-password"
                placeholder="${esc(d.has_proxy ? (d.proxy_hint ? `已保存（${d.proxy_hint}）· 留空保留` : "已保存代理；留空保留，输入可更换") : "http://host:port 或 socks5://user:pass@host:port")}"
                value="${esc(d.proxy_url)}"${d.clear_proxy_url ? " disabled" : ""}>
            </label>
          `}
          ${d.has_proxy ? `<label class="qw-check-row"><input type="checkbox" data-qw-check="clear_proxy_url" ${d.clear_proxy_url ? "checked" : ""}><span>清除已保存代理，改为直连</span></label>` : ""}
          <label class="qw-check-row">
            <input type="checkbox" data-qw-check="allow_http" ${d.allow_http ? "checked" : ""}>
            <span>允许局域网 HTTP / 内网地址</span>
          </label>
          <label class="qw-check-row">
            <input type="checkbox" data-qw-check="enabled" ${d.enabled ? "checked" : ""}>
            <span>${checkOnly ? "定期验证 API Key" : "启用该站点额度监测"}</span>
          </label>
          ${checkOnly ? "" : `<label class="qw-check-row">
            <input type="checkbox" data-qw-check="participate_in_awareness" ${d.participate_in_awareness ? "checked" : ""}>
            <span>参与陪伴人格「余额感知」（低余额主动温柔提醒 / 私聊查询）</span>
          </label>`}
          ${protocolOverrideFields.length ? `
            <details class="qw-details qw-details-nested" data-qw-protocol-override-details ${w.protocolOverrideOpen ? "open" : ""}>
              <summary class="qw-details-summary-row" data-qw-toggle-protocol-override>
                <span>高级 · 底层协议覆写</span>
                <span class="${autoMeta?.hasProtocolOverride ? "qw-pill warn" : "qw-details-meta"}" data-qw-protocol-override-badge>${autoMeta?.hasProtocolOverride ? "已覆写" : "仅站点识别异常时使用"}</span>
              </summary>
              <div class="qw-details-body">
                <span class="qw-field-hint">正常站点会自动读取 /api/status 返回的币种与除数，无需修改此处；强制覆写币种类型将关闭自动汇率识别。</span>
                <div class="qw-field-grid" data-qw-protocol-override-fields>${protocolOverrideFields.map(f => renderDynamicField(f, d, w)).join("")}</div>
              </div>
            </details>
          ` : ""}
        </div>
      </details>

      <div class="qw-test-result-slot" data-qw-test-result-slot>${renderTestResultMarkup(w)}</div>
    `;
  }

  function renderWizardFooterMarkup(w) {
    if (w.step === 1) {
      return `
        <button type="button" class="qw-btn" data-qw-close-wizard>取消</button>
        <div class="qw-modal-foot-right">
          <button type="button" class="qw-btn primary" data-qw-step="2">下一步：填写配置 →</button>
        </div>
      `;
    }
    const busy = Boolean(w.testing || w.saving);
    return `
      <button type="button" class="qw-btn" data-qw-step="1" ${w.saving ? "disabled" : ""}>← 上一步</button>
      <div class="qw-modal-foot-right">
        <button type="button" class="qw-btn soft" data-qw-test-draft ${busy ? "disabled" : ""}>${w.testing ? "测试中…" : "测试连通性"}</button>
        <button type="button" class="qw-btn primary" data-qw-save-station ${busy ? "disabled" : ""}>${w.saving ? "保存并刷新中…" : "保存站点"}</button>
      </div>
    `;
  }

  function renderWizardErrorMarkup(w) {
    if (!w?.error) return "";
    return `<div class="qw-notice is-error" role="alert"><span>${esc(w.error)}</span></div>`;
  }

  function wizardTitleFor(w) {
    return w.mode === "edit" ? `编辑站点 · ${w.draft.name || w.draft.id}` : "添加监测站点";
  }

  function renderWizardModal(ctx) {
    const w = ctx.q.wizard;
    if (!w) return "";
    const title = wizardTitleFor(w);
    return `
      <div class="qw-modal-backdrop" data-qw-modal-backdrop>
        <section class="qw-modal" role="dialog" aria-modal="true" aria-label="${esc(title)}">
          <header class="qw-modal-head">
            <h4 data-qw-modal-title>${esc(title)}</h4>
            <button type="button" class="qw-btn small" data-qw-close-wizard aria-label="关闭">关闭</button>
          </header>
          <div class="qw-steps" aria-label="配置步骤">
            <span class="qw-step ${w.step === 1 ? "is-active" : "is-done"}" data-qw-step-ind="1"><span class="qw-step-num">1</span>选站与智能识别</span>
            <span class="qw-step-sep"></span>
            <span class="qw-step ${w.step === 2 ? "is-active" : ""}" data-qw-step-ind="2"><span class="qw-step-num">2</span>精简配置与连通测试</span>
          </div>
          <div class="qw-modal-body" data-qw-modal-body>
            <div class="qw-error-slot" data-qw-modal-error>${renderWizardErrorMarkup(w)}</div>
            <div class="qw-step-content" data-qw-step-content>${w.step === 1 ? renderWizardStep1(ctx) : renderWizardStep2(ctx)}</div>
          </div>
          <footer class="qw-modal-foot" data-qw-modal-foot>${renderWizardFooterMarkup(w)}</footer>
        </section>
      </div>
    `;
  }

  /* String-HTML fallback for lightweight non-DOM test harnesses */
  function renderPane(ctx) {
    const q = ctx.q;
    if (q.loading && !q.loaded) {
      return `<div class="qw-root"><div class="qw-main"><section class="qw-hero"><p class="qw-subtitle">正在读取多站点额度看板…</p></section></div><div class="qw-modal-host" aria-hidden="true"></div></div>`;
    }
    return `
      <div class="qw-root">
        <div class="qw-main">
          ${renderHero(ctx)}
          <section class="qw-grid" aria-label="额度站点列表">${renderGridContent(ctx)}</section>
        </div>
        <div class="qw-modal-host" aria-hidden="${q.wizard ? "false" : "true"}">${renderWizardModal(ctx)}</div>
      </div>
    `;
  }

  /* ---------- Persistent Live DOM Patchers (ZERO Flicker / ZERO Modal Rebuild) ---------- */
  const domSigCache = new WeakMap();

  function patchInnerIfChanged(el, html) {
    if (!el) return false;
    if (domSigCache.get(el) === html) return false;
    domSigCache.set(el, html);
    el.innerHTML = html;
    return true;
  }

  function syncMainDom(ctx, { includeAwareness = true } = {}) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const q = ctx.q;
    if (q.loading && !q.loaded) {
      dom.heroSlot.innerHTML = `<section class="qw-hero"><p class="qw-subtitle">正在读取多站点额度看板…</p></section>`;
      dom.gridEl.innerHTML = "";
      ctx.syncTabBadge?.();
      return;
    }

    // Preserve awareness slot DOM if open and only data refreshed!
    let coreEl = dom.heroSlot.querySelector?.("[data-qw-hero-core]");
    let awSlotEl = dom.heroSlot.querySelector?.("[data-qw-awareness-slot]");
    if (!coreEl || !awSlotEl) {
      const heroCoreHtml = renderHeroCore(ctx);
      const awHtml = q.awarenessOpen ? renderAwarenessPanel(ctx) : "";
      dom.heroSlot.innerHTML = `<section class="qw-hero" aria-label="多站点额度概览"><div class="qw-hero-core" data-qw-hero-core>${heroCoreHtml}</div><div class="qw-awareness-slot" data-qw-awareness-slot>${awHtml}</div></section>`;
      coreEl = dom.heroSlot.querySelector?.("[data-qw-hero-core]");
      awSlotEl = dom.heroSlot.querySelector?.("[data-qw-awareness-slot]");
      if (coreEl) domSigCache.set(coreEl, heroCoreHtml);
      if (awSlotEl) domSigCache.set(awSlotEl, awHtml);
    } else {
      patchInnerIfChanged(coreEl, renderHeroCore(ctx));
      if (includeAwareness) {
        const awHtml = q.awarenessOpen ? renderAwarenessPanel(ctx) : "";
        patchInnerIfChanged(awSlotEl, awHtml);
      }
    }

    // Reconcile station cards in place by ID when list order matches (zero reflow flicker!)
    const stations = q.data?.stations || [];
    const existingCards = [...(dom.gridEl.children || [])].filter(el => el.dataset?.qwCard);
    const sameList = stations.length > 0
      && existingCards.length === stations.length
      && stations.every((st, idx) => existingCards[idx].dataset.qwCard === st.id);

    if (sameList) {
      for (let i = 0; i < stations.length; i++) {
        const parts = renderStationCardParts(ctx, stations[i]);
        const cardEl = existingCards[i];
        if (cardEl.className !== parts.className) cardEl.className = parts.className;
        patchInnerIfChanged(cardEl, parts.innerHtml);
      }
    } else {
      dom.gridEl.innerHTML = renderGridContent(ctx);
      for (const el of [...(dom.gridEl.children || [])].filter(n => n.dataset?.qwCard)) {
        const st = stations.find(s => s.id === el.dataset.qwCard);
        if (st) domSigCache.set(el, renderStationCardParts(ctx, st).innerHtml);
      }
    }

    ctx.syncTabBadge?.();
  }

  function patchAwarenessDom(ctx) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const q = ctx.q;
    const awSlotEl = dom.heroSlot.querySelector?.("[data-qw-awareness-slot]");
    if (!awSlotEl) {
      syncMainDom(ctx, { includeAwareness: true });
      return;
    }
    const awHtml = q.awarenessOpen ? renderAwarenessPanel(ctx) : "";
    patchInnerIfChanged(awSlotEl, awHtml);
    const toggleBtn = dom.heroSlot.querySelector?.("[data-qw-toggle-awareness]");
    if (toggleBtn) toggleBtn.textContent = q.awarenessOpen ? "收起策略设置" : "配置感知策略";
  }

  function patchRefreshButtons(ctx, stationId = "") {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const q = ctx.q;
    const allBtn = dom.heroSlot.querySelector?.("[data-qw-refresh-all]");
    if (allBtn) {
      allBtn.disabled = Boolean(q.refreshingAll || q.loading);
      allBtn.textContent = q.refreshingAll ? "刷新中…" : "立即刷新";
    }
    for (const st of q.data?.stations || []) {
      if (stationId && st.id !== stationId) continue;
      const btn = dom.gridEl.querySelector?.(`[data-qw-refresh-one="${st.id}"]`);
      if (!btn) continue;
      const busy = q.refreshingId === st.id || (q.refreshingAll && st.enabled);
      btn.disabled = Boolean(busy || !st.enabled);
      btn.textContent = busy ? "刷新中…" : st.key_check_only ? "重新验证" : "刷新";
    }
  }

  function patchSingleCardDom(ctx, stationId, { animateUnit = false } = {}) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const st = (ctx.q.data?.stations || []).find(item => item.id === stationId);
    const cardEl = dom.gridEl.querySelector?.(`[data-qw-card="${stationId}"]`);
    if (!st || !cardEl) {
      syncMainDom(ctx, { includeAwareness: false });
      return;
    }
    const parts = renderStationCardParts(ctx, st, { animateUnit });
    cardEl.className = parts.className;
    cardEl.innerHTML = parts.innerHtml;
  }

  function patchHydratedLogos(ctx, updatedIds) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const q = ctx.q;
    const snaps = q.data?.snapshots || {};
    for (const sid of updatedIds) {
      const st = (q.data?.stations || []).find(item => item.id === sid);
      const avatarEl = dom.gridEl.querySelector?.(`[data-qw-avatar="${sid}"]`);
      if (!st || !avatarEl) continue;
      const hadLogo = Boolean(avatarEl.classList?.contains?.("has-logo"));
      const av = avatarMarkupFor(st, snaps[sid]);
      avatarEl.classList?.toggle?.("has-logo", av.hasLogo);
      avatarEl.classList?.toggle?.("is-brand", av.isBrand);
      avatarEl.classList?.toggle?.("is-hydrated", Boolean(av.hasLogo && !hadLogo));
      avatarEl.title = av.title;
      avatarEl.innerHTML = av.html;
    }
  }

  function clearModalHostNow(dom) {
    if (!dom) return;
    clearDomTimers(dom);
    dom.modal = null;
    dom.modalHost.innerHTML = "";
    dom.modalHost.setAttribute("aria-hidden", "true");
  }

  function closeModalDom(ctx) {
    const q = ctx.q;
    q.wizard = null;
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    if (!dom.modal) {
      clearModalHostNow(dom);
      return;
    }
    const { backdropEl, modalEl } = dom.modal;
    if (typeof document !== "undefined" && backdropEl.contains?.(document.activeElement)) {
      try { document.activeElement.blur?.(); } catch {}
    }
    dom.modalHost.setAttribute("aria-hidden", "true");
    if (!supportsCssExitAnimation()) {
      clearModalHostNow(dom);
      return;
    }
    clearDomTimers(dom);
    backdropEl.classList.remove("is-entering");
    modalEl.classList.remove("is-entering");
    backdropEl.classList.add("is-leaving");
    modalEl.classList.add("is-leaving");
    dom.modal = null;
    dom.closeTimer = setTimeout(() => {
      dom.closeTimer = null;
      if (!ctx.q.wizard) {
        dom.modalHost.innerHTML = "";
      }
    }, 170);
  }

  function syncModalStepIndicators(m, step) {
    m.step1Ind.className = `qw-step ${step === 1 ? "is-active" : "is-done"}`;
    m.step2Ind.className = `qw-step ${step === 2 ? "is-active" : ""}`;
  }

  function mountFreshModalDom(ctx, dom) {
    const w = ctx.q.wizard;
    clearDomTimers(dom);
    dom.modalHost.innerHTML = "";

    const title = wizardTitleFor(w);
    const backdropEl = document.createElement("div");
    backdropEl.className = isReducedMotion() ? "qw-modal-backdrop" : "qw-modal-backdrop is-entering";
    backdropEl.setAttribute("data-qw-modal-backdrop", "");

    const modalEl = document.createElement("section");
    modalEl.className = isReducedMotion() ? "qw-modal" : "qw-modal is-entering";
    modalEl.setAttribute("role", "dialog");
    modalEl.setAttribute("aria-modal", "true");
    modalEl.setAttribute("aria-label", title);

    const headEl = document.createElement("header");
    headEl.className = "qw-modal-head";
    const titleEl = document.createElement("h4");
    titleEl.setAttribute("data-qw-modal-title", "");
    titleEl.textContent = title;
    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "qw-btn small";
    closeBtn.setAttribute("data-qw-close-wizard", "");
    closeBtn.setAttribute("aria-label", "关闭");
    closeBtn.textContent = "关闭";
    headEl.appendChild(titleEl);
    headEl.appendChild(closeBtn);

    const stepsEl = document.createElement("div");
    stepsEl.className = "qw-steps";
    stepsEl.setAttribute("aria-label", "配置步骤");
    const step1Ind = document.createElement("span");
    step1Ind.setAttribute("data-qw-step-ind", "1");
    step1Ind.innerHTML = `<span class="qw-step-num">1</span>选站与智能识别`;
    const stepSep = document.createElement("span");
    stepSep.className = "qw-step-sep";
    const step2Ind = document.createElement("span");
    step2Ind.setAttribute("data-qw-step-ind", "2");
    step2Ind.innerHTML = `<span class="qw-step-num">2</span>精简配置与连通测试`;
    stepsEl.appendChild(step1Ind);
    stepsEl.appendChild(stepSep);
    stepsEl.appendChild(step2Ind);

    const bodyEl = document.createElement("div");
    bodyEl.className = "qw-modal-body";
    bodyEl.setAttribute("data-qw-modal-body", "");

    const errorSlot = document.createElement("div");
    errorSlot.className = "qw-error-slot";
    errorSlot.setAttribute("data-qw-modal-error", "");
    errorSlot.innerHTML = renderWizardErrorMarkup(w);

    const stepContent = document.createElement("div");
    stepContent.className = "qw-step-content";
    stepContent.setAttribute("data-qw-step-content", "");
    stepContent.innerHTML = w.step === 1 ? renderWizardStep1(ctx) : renderWizardStep2(ctx);

    bodyEl.appendChild(errorSlot);
    bodyEl.appendChild(stepContent);

    const footEl = document.createElement("footer");
    footEl.className = "qw-modal-foot";
    footEl.setAttribute("data-qw-modal-foot", "");
    footEl.innerHTML = renderWizardFooterMarkup(w);

    modalEl.appendChild(headEl);
    modalEl.appendChild(stepsEl);
    modalEl.appendChild(bodyEl);
    modalEl.appendChild(footEl);
    backdropEl.appendChild(modalEl);
    dom.modalHost.appendChild(backdropEl);
    dom.modalHost.setAttribute("aria-hidden", "false");

    const m = {
      openId: w.openId,
      backdropEl,
      modalEl,
      titleEl,
      stepsEl,
      step1Ind,
      step2Ind,
      bodyEl,
      errorSlot,
      stepContent,
      footEl,
      renderedStep: w.step,
      renderedAdapterId: w.draft.adapter_id,
    };
    syncModalStepIndicators(m, w.step);
    dom.modal = m;

    if (!isReducedMotion()) {
      const clearEnter = () => {
        if (dom.enterTimer) { clearTimeout(dom.enterTimer); dom.enterTimer = null; }
        backdropEl.classList.remove("is-entering");
        modalEl.classList.remove("is-entering");
      };
      modalEl.addEventListener?.("animationend", clearEnter, { once: true });
      dom.enterTimer = setTimeout(clearEnter, 280);
    }
  }

  function syncModalDom(ctx) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const w = ctx.q.wizard;
    if (!w) {
      if (dom.modal) closeModalDom(ctx);
      return;
    }
    if (!dom.modal || dom.modal.openId !== w.openId) {
      mountFreshModalDom(ctx, dom);
    }
  }

  function patchModalTitle(ctx) {
    const dom = getLiveDom(ctx);
    const w = ctx.q.wizard;
    if (!dom?.modal || !w) return;
    const title = wizardTitleFor(w);
    dom.modal.titleEl.textContent = title;
    dom.modal.modalEl.setAttribute("aria-label", title);
  }

  function patchModalError(ctx) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    if (!dom.modal || !ctx.q.wizard) return;
    dom.modal.errorSlot.innerHTML = renderWizardErrorMarkup(ctx.q.wizard);
  }

  function patchModalFooterButtons(ctx) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const w = ctx.q.wizard;
    if (!dom.modal || !w) return;
    const foot = dom.modal.footEl;
    if (w.step === 2) {
      const busy = Boolean(w.testing || w.saving);
      const backBtn = foot.querySelector?.('[data-qw-step="1"]');
      const testBtn = foot.querySelector?.("[data-qw-test-draft]");
      const saveBtn = foot.querySelector?.("[data-qw-save-station]");
      if (backBtn) backBtn.disabled = Boolean(w.saving);
      if (testBtn) {
        testBtn.disabled = busy;
        testBtn.textContent = w.testing ? "测试中…" : "测试连通性";
      }
      if (saveBtn) {
        saveBtn.disabled = busy;
        saveBtn.textContent = w.saving ? "保存并刷新中…" : "保存站点";
      }
    }
  }

  function patchModalStep(ctx) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const w = ctx.q.wizard;
    if (!dom.modal || !w) return;
    const m = dom.modal;
    syncModalStepIndicators(m, w.step);
    m.errorSlot.innerHTML = renderWizardErrorMarkup(w);
    m.stepContent.innerHTML = w.step === 1 ? renderWizardStep1(ctx) : renderWizardStep2(ctx);
    m.footEl.innerHTML = renderWizardFooterMarkup(w);
    m.bodyEl.scrollTop = 0;
    m.renderedStep = w.step;
    m.renderedAdapterId = w.draft.adapter_id;
    if (!isReducedMotion()) {
      m.stepContent.classList.remove("is-switching");
      void m.stepContent.offsetWidth;
      m.stepContent.classList.add("is-switching");
      if (dom.switchTimer) clearTimeout(dom.switchTimer);
      dom.switchTimer = setTimeout(() => {
        dom.switchTimer = null;
        m.stepContent.classList.remove("is-switching");
      }, 220);
    }
  }

  function patchStep1Source(ctx) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const w = ctx.q.wizard;
    if (!dom.modal || !w) return;
    const content = dom.modal.stepContent;
    content.querySelectorAll?.("[data-qw-source-mode]").forEach(btn => {
      const active = btn.dataset.qwSourceMode === w.draft.source_mode;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });
    const sourceSlot = content.querySelector?.("[data-qw-source-slot]");
    if (sourceSlot) sourceSlot.innerHTML = renderWizardStep1Source(ctx);
    const detectSlot = content.querySelector?.("[data-qw-detect-slot]");
    if (detectSlot) detectSlot.innerHTML = renderWizardDetectNotice(w);
    dom.modal.errorSlot.innerHTML = renderWizardErrorMarkup(w);
  }

  function patchAdapterSelection(ctx) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const q = ctx.q;
    const w = q.wizard;
    if (!dom.modal || !w) return;
    const content = dom.modal.stepContent;
    content.querySelectorAll?.("[data-qw-pick-adapter]").forEach(chip => {
      chip.classList.toggle("is-active", chip.dataset.qwPickAdapter === w.draft.adapter_id);
    });
    const summaryEl = content.querySelector?.("[data-qw-adapter-summary]");
    if (summaryEl) summaryEl.textContent = adapterById(q, w.draft.adapter_id)?.summary || "";
    dom.modal.errorSlot.innerHTML = renderWizardErrorMarkup(w);
  }

  function patchDetectSlot(ctx) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const q = ctx.q;
    const w = q.wizard;
    if (!dom.modal || !w) return;
    const content = dom.modal.stepContent;
    const detectBtn = content.querySelector?.("[data-qw-detect]");
    if (detectBtn) {
      detectBtn.disabled = Boolean(w.detecting);
      detectBtn.textContent = w.detecting ? "识别中…" : "智能识别";
    }
    const detectSlot = content.querySelector?.("[data-qw-detect-slot]");
    if (detectSlot) detectSlot.innerHTML = renderWizardDetectNotice(w);
    const urlInput = content.querySelector?.('[data-qw-field="base_url"]');
    if (urlInput && w.draft.source_mode === "manual" && urlInput.value !== w.draft.base_url) {
      urlInput.value = w.draft.base_url;
    }
    patchAdapterSelection(ctx);
  }

  function patchFieldHighlights(ctx) {
    const dom = getLiveDom(ctx);
    const w = ctx.q.wizard;
    if (!dom?.modal || !w) return;
    dom.modal.stepContent.querySelectorAll?.("[data-qw-field-wrap]").forEach(wrap => {
      wrap.classList.toggle("is-highlight", Boolean(w.highlightField && wrap.dataset.qwFieldWrap === w.highlightField));
    });
  }

  function patchTestResultSlot(ctx, { fresh = false } = {}) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const w = ctx.q.wizard;
    if (!dom.modal || !w) return;
    const slot = dom.modal.stepContent.querySelector?.("[data-qw-test-result-slot]");
    if (slot) slot.innerHTML = renderTestResultMarkup(w, { fresh });
    patchFieldHighlights(ctx);
  }

  function patchDynamicFieldsAfterSelfHeal(ctx) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const q = ctx.q;
    const w = q.wizard;
    if (!dom.modal || !w) return;
    const prevScroll = dom.modal.bodyEl.scrollTop;
    const d = w.draft;
    const adapter = adapterById(q, d.adapter_id);
    w._adapter = adapter;
    const allFields = adapter?.fields || [];
    const primaryFields = allFields.filter(f => f.group !== "advanced");
    const advancedFields = allFields.filter(f => f.group === "advanced");
    const isNewApi = isNewApiAdapterId(d.adapter_id);
    const regularAdvancedFields = isNewApi
      ? advancedFields.filter(f => !PROTOCOL_OVERRIDE_FIELD_NAMES.has(f.name))
      : advancedFields;
    const protocolOverrideFields = isNewApi
      ? advancedFields.filter(f => PROTOCOL_OVERRIDE_FIELD_NAMES.has(f.name))
      : [];

    const bannerEl = dom.modal.stepContent.querySelector?.("[data-qw-protocol-banner]");
    if (bannerEl) bannerEl.innerHTML = renderProtocolBannerMarkup(adapter, d.adapter_id);
    const primarySlot = dom.modal.stepContent.querySelector?.("[data-qw-primary-fields]");
    if (primarySlot) primarySlot.innerHTML = primaryFields.map(f => renderDynamicField(f, d, w)).join("");
    const advSlot = dom.modal.stepContent.querySelector?.("[data-qw-advanced-fields]");
    if (advSlot) advSlot.innerHTML = regularAdvancedFields.map(f => renderDynamicField(f, d, w)).join("");
    const protoSlot = dom.modal.stepContent.querySelector?.("[data-qw-protocol-override-fields]");
    if (protoSlot) protoSlot.innerHTML = protocolOverrideFields.map(f => renderDynamicField(f, d, w)).join("");
    dom.modal.renderedAdapterId = d.adapter_id;
    dom.modal.bodyEl.scrollTop = prevScroll;
  }

  function patchLoginSlot(ctx) {
    const dom = getLiveDom(ctx);
    if (!dom) {
      ctx.render();
      return;
    }
    const w = ctx.q.wizard;
    if (!dom.modal || !w) return;
    const content = dom.modal.stepContent;
    const exchBtn = content.querySelector?.("[data-qw-exchange-token]");
    if (exchBtn) {
      exchBtn.disabled = Boolean(w.loginBusy);
      exchBtn.textContent = w.loginBusy ? "正在登录换取…" : "一次性换取令牌并读取 UID";
    }
    const slot = content.querySelector?.("[data-qw-login-slot]");
    if (slot) slot.innerHTML = renderLoginNoticeMarkup(w);
    const passInput = content.querySelector?.('[data-qw-login-field="loginPass"]');
    if (passInput && passInput.value !== w.loginPass) passInput.value = w.loginPass;
    const tokenInput = content.querySelector?.('[data-qw-field="auth_token"]');
    if (tokenInput && w.draft.auth_token && tokenInput.value !== w.draft.auth_token) {
      tokenInput.value = w.draft.auth_token;
    }
    const uidInput = content.querySelector?.('[data-qw-field="user_id"]');
    if (uidInput && w.draft.user_id && uidInput.value !== w.draft.user_id) {
      uidInput.value = w.draft.user_id;
    }
    const clearTokenCk = content.querySelector?.('[data-qw-check="clear_auth_token"]');
    if (clearTokenCk) clearTokenCk.checked = Boolean(w.draft.clear_auth_token);
    const detailsEl = content.querySelector?.("[data-qw-login-details]");
    if (detailsEl && !w.loginOpen) {
      detailsEl.open = false;
      detailsEl.removeAttribute?.("open");
    }
  }

  function bindUnitSyncListener(ctx) {
    const q = ctx.q;
    if (typeof window === "undefined" || typeof window.addEventListener !== "function") return;
    if (q._unitSyncHandler) return;
    const handler = ev => {
      const detail = ev?.detail;
      if (!detail || detail.source === "quota-workbench" || !q.data) return;
      const sid = String(detail.stationId || "").trim();
      if (!sid) return;
      const st = (q.data.stations || []).find(item => item.id === sid);
      if (!st) return;
      const nextUnit = String(detail.unit || "").trim().toLowerCase();
      if (!["native", "fiat", "cny", "usd"].includes(nextUnit) || st.display_unit_mode === nextUnit) return;
      st.display_unit_mode = nextUnit;
      patchSingleCardDom(ctx, sid, { animateUnit: true });
    };
    q._unitSyncHandler = handler;
    window.addEventListener("companion:balance-unit-change", handler);
  }

  function unbindUnitSyncListener(q) {
    if (!q?._unitSyncHandler) return;
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("companion:balance-unit-change", q._unitSyncHandler);
    }
    q._unitSyncHandler = null;
  }

  function syncDom(ctx, mountEl, externalModalHost = null) {
    bindUnitSyncListener(ctx);
    ensureLiveShell(ctx, mountEl, externalModalHost);
    syncMainDom(ctx, { includeAwareness: true });
    syncModalDom(ctx);
  }

  /* ---------- Async Workflows ---------- */

  function scheduleAutoRefresh(ctx) {
    const q = ctx.q;
    clearAutoTimer(q);
    if (!q.autoRefresh || !q.data) return;
    const enabled = (q.data.stations || []).filter(s => s.enabled);
    if (!enabled.length) return;
    const minSec = Math.max(60, Math.min(...enabled.map(s => Number(s.interval_sec) || 300)));
    const ticket = ctx.ticket();
    q.autoTimer = setTimeout(() => {
      if (!ctx.isCurrent(ticket) || !q.autoRefresh) return;
      if (ctx.state?.tab !== "quota" || (typeof document !== "undefined" && document.hidden)) {
        scheduleAutoRefresh(ctx);
        return;
      }
      void refreshStations(ctx, "", false);
    }, minSec * 1000);
  }

  function scheduleBgSync(ctx) {
    const q = ctx.q;
    clearBgSyncTimer(q);
    const ticket = ctx.ticket();
    q.bgSyncTimer = setTimeout(async () => {
      q.bgSyncTimer = null;
      if (!ctx.isCurrent(ticket)) return;
      if (ctx.state?.tab !== "quota" || q.loading || q.refreshingAll) return;
      try {
        const fresh = await ctx.api("GET", `${ctx.path}/quota`, undefined, 15000);
        if (!ctx.isCurrent(ticket) || !fresh) return;
        q.data = fresh;
        q.loaded = true;
        scheduleAutoRefresh(ctx);
        syncMainDom(ctx, { includeAwareness: false });
        void hydrateLogos(ctx);
      } catch {}
    }, BG_SYNC_DELAY_MS);
  }

  async function hydrateLogos(ctx, { ignoreBackoff = false } = {}) {
    const q = ctx.q;
    const snaps = q.data?.snapshots || {};
    const ticket = ctx.ticket();
    const now = Date.now();
    const pending = [];
    for (const st of q.data?.stations || []) {
      const snap = snaps[st.id];
      if (!snap) continue;
      const declaredVer = String(snap.logo_version || "").trim();
      if (!declaredVer) {
        if (!snap.ok || st.enabled === false) continue;
        const adapter = adapterById(q, st.adapter_id);
        if (adapter?.capabilities && adapter.capabilities.supports_logo === false) continue;
      }
      const cacheKey = `${st.id}:${declaredVer || "_ondemand"}`;
      if (declaredVer && resolveCachedLogo(st.id, declaredVer)) continue;
      if (!ignoreBackoff) {
        const retryAfter = iconBackoff.get(st.id) || 0;
        if (retryAfter > now) continue;
      }
      let req = iconInflight.get(cacheKey);
      if (!req) {
        const query = declaredVer ? { id: st.id, v: declaredVer } : { id: st.id };
        req = ctx.api("GET", `${ctx.path}/quota/icon`, query, 8000)
          .then(res => {
            if (res?.available && isSafeIconDataUrl(res?.data_url)) {
              const actualVer = String(res.version || declaredVer || "v1");
              iconCache.set(cacheKey, res.data_url);
              if (actualVer !== declaredVer) {
                iconCache.set(`${st.id}:${actualVer}`, res.data_url);
                snap.logo_version = actualVer;
              }
              snap.logo_error = "";
              // Write ONLY once under actualVer so single-key localStorage is never overwritten back to stale version.
              writeStoredLogo(st.id, actualVer, res.data_url);
              iconBackoff.delete(st.id);
              return res.data_url;
            }
            // NEVER poison iconCache with empty strings on transient misses; use short backoff instead.
            iconBackoff.set(st.id, Date.now() + ICON_BACKOFF_MS);
            return "";
          })
          .catch(() => {
            iconBackoff.set(st.id, Date.now() + ICON_BACKOFF_MS);
            return "";
          })
          .finally(() => {
            if (iconInflight.get(cacheKey) === req) iconInflight.delete(cacheKey);
          });
        iconInflight.set(cacheKey, req);
      }
      pending.push(
        req.then(url => {
          if (url && ctx.isCurrent(ticket)) patchHydratedLogos(ctx, [st.id]);
        })
      );
    }
    if (pending.length) {
      await Promise.all(pending);
    }
  }

  async function refresh(ctx) {
    const q = ctx.q;
    if (q.loading) return;
    const ticket = ctx.ticket();
    clearBgSyncTimer(q);
    q.loading = true;
    q.notice = "";
    q.noticeTone = "";
    syncMainDom(ctx, { includeAwareness: false });
    try {
      const data = await ctx.api("GET", `${ctx.path}/quota`, undefined, 15000);
      if (!ctx.isCurrent(ticket)) return;
      q.data = data;
      q.loaded = true;
      q.loading = false;
      bindUnitSyncListener(ctx);
      syncAwarenessDraft(q);
      const pending = q.pendingFocus;
      let pendingAwarenessField = "";
      if (pending === "awareness" || (pending && typeof pending === "object" && pending.section === "awareness")) {
        q.awarenessOpen = true;
        pendingAwarenessField = typeof pending === "object" ? String(pending.field || "") : "";
        q.pendingFocus = "";
      }
      scheduleAutoRefresh(ctx);
      if (data?.background_refresh_scheduled) scheduleBgSync(ctx);
      syncMainDom(ctx, { includeAwareness: true });
      if (pending) focusAwarenessTarget(ctx, pendingAwarenessField);
      void hydrateLogos(ctx);
    } catch (err) {
      if (!ctx.isCurrent(ticket)) return;
      q.loading = false;
      q.notice = ctx.fail(err, "读取多站点额度看板失败，请刷新重试。");
      q.noticeTone = "error";
      syncMainDom(ctx, { includeAwareness: false });
    }
  }

  async function refreshStations(ctx, stationId = "", force = true) {
    const q = ctx.q;
    if (stationId ? q.refreshingId === stationId : q.refreshingAll) return;
    const ticket = ctx.ticket();
    clearBgSyncTimer(q);
    if (force) {
      if (stationId) iconBackoff.delete(stationId);
      else iconBackoff.clear();
    }
    if (stationId) q.refreshingId = stationId;
    else q.refreshingAll = true;
    // Patch ONLY refresh button states — never rebuild cards or touch open modal!
    patchRefreshButtons(ctx, stationId);
    try {
      const data = await ctx.api("POST", `${ctx.path}/quota/refresh`, { station_id: stationId, force }, 25000);
      if (!ctx.isCurrent(ticket)) return;
      q.data = data;
      q.loaded = true;
      if (force) {
        q.notice = stationId ? "已刷新该站点额度。" : "已刷新全部启用站点额度。";
        q.noticeTone = "ok";
      }
      scheduleAutoRefresh(ctx);
      void hydrateLogos(ctx, { ignoreBackoff: Boolean(force) });
    } catch (err) {
      if (!ctx.isCurrent(ticket)) return;
      if (force) {
        q.notice = ctx.fail(err, "刷新站点额度失败。");
        q.noticeTone = "error";
      }
    } finally {
      if (ctx.isCurrent(ticket)) {
        if (stationId) q.refreshingId = "";
        else q.refreshingAll = false;
        // Update ONLY .qw-main (never touches .qw-modal-host or open awareness form!)
        syncMainDom(ctx, { includeAwareness: false });
      }
    }
  }

  function syncAwarenessDraft(q) {
    const aw = q.data?.awareness || { mode: "primary", primary_station_id: "", target_currency: "" };
    const stations = balanceStations(q.data);
    const participating = stations.filter(s => s.participate_in_awareness).map(s => s.id);
    q.awarenessDraft = {
      mode: aw.mode || "primary",
      primary_station_id: stations.some(s => s.id === aw.primary_station_id) ? aw.primary_station_id : "",
      target_currency: aw.target_currency || "",
      participating_station_ids: participating,
    };
  }

  async function saveAwareness(ctx) {
    const q = ctx.q;
    if (!q.data || !q.awarenessDraft || q.awarenessSaving) return;
    const ticket = ctx.ticket();
    q.awarenessSaving = true;
    const dom = getLiveDom(ctx);
    if (dom) {
      const btn = dom.heroSlot.querySelector?.("[data-qw-save-awareness]");
      if (btn) { btn.disabled = true; btn.textContent = "保存中…"; }
    } else {
      ctx.render();
    }
    try {
      const data = await ctx.api("POST", `${ctx.path}/quota/awareness`, {
        edit_token: q.data.edit_token,
        awareness: q.awarenessDraft,
      }, 15000);
      if (!ctx.isCurrent(ticket)) return;
      q.data = data;
      syncAwarenessDraft(q);
      q.awarenessOpen = false;
      q.notice = "已保存陪伴余额感知联动策略并立即生效。";
      q.noticeTone = "ok";
    } catch (err) {
      if (!ctx.isCurrent(ticket)) return;
      q.notice = ctx.fail(err, "保存余额感知策略失败。");
      q.noticeTone = "error";
    } finally {
      if (ctx.isCurrent(ticket)) {
        q.awarenessSaving = false;
        syncMainDom(ctx, { includeAwareness: true });
      }
    }
  }

  function focusAwarenessTarget(ctx, focusField = "") {
    const q = ctx.q;
    const run = () => {
      const container = getLiveDom(ctx)?.heroSlot || ctx.root();
      const draftMode = q.awarenessDraft?.mode || "primary";
      const wantsPrimary = focusField === "primary_station_id";
      let target = null;
      if (focusField) {
        const safe = globalThis.CSS?.escape?.(focusField) || String(focusField).replace(/["\\]/g, "\\$&");
        target = container?.querySelector?.(`[data-qw-aw-field="${safe}"]`) || null;
      }
      if (!target && wantsPrimary && draftMode !== "primary") {
        target = container?.querySelector?.('[data-qw-aw-field="mode"]') || container?.querySelector?.(".qw-awareness-panel");
        const modeLabel = draftMode === "aggregate_sum" ? "按汇率折算汇总" : draftMode === "any_low" ? "任一站点偏低提醒" : draftMode;
        const hint = `当前余额感知模式为「${modeLabel}」；请先切换为「指定单个主站点」后即可选择指定主站。`;
        if (typeof window.CompanionToast === "function") window.CompanionToast(hint);
        else {
          q.notice = hint;
          q.noticeTone = "";
          patchNoticeDom(ctx);
        }
      }
      if (!target) {
        target = container?.querySelector?.('[data-qw-aw-field="primary_station_id"]') || container?.querySelector?.(".qw-awareness-panel");
      }
      if (!target) return;
      target.scrollIntoView?.({ behavior: isReducedMotion() ? "auto" : "smooth", block: "center" });
      if (typeof target.focus === "function") target.focus({ preventScroll: true });
      window.CompanionSearchHighlight?.(target.closest?.(".qw-field, .qw-awareness-panel") || target);
    };
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(run);
    else run();
  }

  function openAwareness(ctx, focusField = "") {
    const q = ctx.q;
    if (!q.data) {
      q.pendingFocus = focusField ? { section: "awareness", field: focusField } : "awareness";
      return;
    }
    q.awarenessOpen = true;
    syncAwarenessDraft(q);
    patchAwarenessDom(ctx);
    focusAwarenessTarget(ctx, focusField);
  }

  async function setPrimaryStation(ctx, stationId) {
    const q = ctx.q;
    if (!q.data || q.awarenessSaving) return;
    const st = (q.data.stations || []).find(item => item.id === stationId);
    if (!st || !st.enabled) return;
    const ticket = ctx.ticket();
    q.awarenessSaving = true;
    const aw = q.data.awareness || {};
    const participating = [...new Set([
      ...balanceStations(q.data).filter(item => item.participate_in_awareness).map(item => item.id),
      stationId,
    ])];
    try {
      const data = await ctx.api("POST", `${ctx.path}/quota/awareness`, {
        edit_token: q.data.edit_token,
        awareness: {
          mode: "primary",
          primary_station_id: stationId,
          target_currency: aw.target_currency || "",
          participating_station_ids: participating,
        },
      }, 15000);
      if (!ctx.isCurrent(ticket)) return;
      q.data = data;
      syncAwarenessDraft(q);
      q.notice = `已将「${st.name}」设为陪伴余额感知主站。`;
      q.noticeTone = "ok";
    } catch (err) {
      if (!ctx.isCurrent(ticket)) return;
      q.notice = ctx.fail(err, "设置主站失败。");
      q.noticeTone = "error";
    } finally {
      if (ctx.isCurrent(ticket)) {
        q.awarenessSaving = false;
        syncMainDom(ctx, { includeAwareness: true });
      }
    }
  }

  async function switchHeroCurrency(ctx, nextCurrency) {
    const q = ctx.q;
    if (!q.data) return;
    const cur = String(nextCurrency || "").toUpperCase();
    if (cur !== "CNY" && cur !== "USD") return;
    const currentHero = (q.heroCurrency === "CNY" || q.heroCurrency === "USD")
      ? q.heroCurrency
      : (String(q.data.summary?.display_currency || "CNY").toUpperCase() === "USD" ? "USD" : "CNY");
    if (cur === currentHero) return;
    q.heroCurrency = cur;
    q.heroUnitAnim = true;
    const dom = getLiveDom(ctx);
    if (dom) {
      const coreEl = dom.heroSlot.querySelector?.("[data-qw-hero-core]");
      if (coreEl) coreEl.innerHTML = renderHeroCore(ctx);
      else syncMainDom(ctx, { includeAwareness: false });
    } else {
      ctx.render();
    }
    q.heroUnitAnim = false;
    try {
      if (typeof localStorage !== "undefined") {
        localStorage.setItem("companion-pricing-display.v1", JSON.stringify({
          currency: cur,
          usd_cny_rate: Number(q.data.summary?.usd_cny_rate || 7.2),
        }));
      }
    } catch {}
    const ticket = ctx.ticket();
    try {
      const pricingDoc = await ctx.api("GET", `${ctx.path}/pricing`, undefined, 8000);
      if (!ctx.isCurrent(ticket) || !pricingDoc?.revision) return;
      await ctx.api("POST", `${ctx.path}/pricing`, {
        revision: pricingDoc.revision,
        changes: { display_currency: cur },
      }, 10000);
    } catch {
      /* Local Hero currency remains active even if global pricing persistence is unavailable. */
    }
  }

  async function setStationUnitMode(ctx, stationId, targetUnit) {
    const q = ctx.q;
    if (!q.data) return;
    const st = (q.data.stations || []).find(item => item.id === stationId);
    if (!st) return;
    const snap = q.data.snapshots?.[stationId] || null;
    const cur = resolveStationCurrency(st, snap, q.data.summary);
    const desired = String(targetUnit || "").trim().toLowerCase();
    const nextMode = cur
      ? (cur.helper
          ? cur.helper.normalizeUnit(desired, cur.views.available_units, cur.views.inferred_fiat_currency, cur.views.display_type)
          : (cur.views.available_units.includes(desired) ? desired : cur.activeUnit))
      : desired;
    if (!["native", "fiat", "cny", "usd"].includes(nextMode)) return;
    const prevMode = cur ? cur.activeUnit : (st.display_unit_mode || "native");
    if (nextMode === prevMode && st.display_unit_mode === nextMode) return;

    q.unitSavingIds ||= new Set();
    q.unitPendingModes ||= new Map();
    st.display_unit_mode = nextMode;
    patchSingleCardDom(ctx, stationId, { animateUnit: true });
    currencyHelper()?.broadcastUnitChange({
      scopeKey: `station:${stationId}`,
      stationId,
      unit: nextMode,
      source: "quota-workbench",
    });

    q.unitPendingModes.set(stationId, nextMode);
    if (q.unitSavingIds.has(stationId)) return;

    const ticket = ctx.ticket();
    let committedMode = prevMode;
    q.unitSavingIds.add(stationId);
    try {
      while (q.unitPendingModes.has(stationId)) {
        const modeToSave = q.unitPendingModes.get(stationId);
        q.unitPendingModes.delete(stationId);
        const data = await ctx.api(
          "POST",
          `${ctx.path}/quota/stations/${encodeURIComponent(stationId)}/display-unit`,
          { display_unit_mode: modeToSave },
          10000
        );
        if (!ctx.isCurrent(ticket)) return;
        committedMode = modeToSave;
        if (data?.edit_token && q.data) q.data.edit_token = data.edit_token;
      }
    } catch {
      q.unitPendingModes.delete(stationId);
      if (!ctx.isCurrent(ticket)) return;
      const curSt = (q.data?.stations || []).find(item => item.id === stationId);
      if (curSt) curSt.display_unit_mode = committedMode;
      patchSingleCardDom(ctx, stationId, { animateUnit: false });
      currencyHelper()?.broadcastUnitChange({
        scopeKey: `station:${stationId}`,
        stationId,
        unit: committedMode,
        source: "quota-workbench",
      });
    } finally {
      q.unitSavingIds.delete(stationId);
    }
  }

  function openThresholdEditor(ctx, stationId) {
    const q = ctx.q;
    const prevId = q.thresholdEdit?.stationId || "";
    if (prevId === stationId) {
      q.thresholdEdit = null;
      patchSingleCardDom(ctx, stationId);
      return;
    }
    const st = (q.data?.stations || []).find(item => item.id === stationId);
    if (!st) return;
    const snap = q.data?.snapshots?.[stationId] || null;
    const summary = q.data?.summary || {};
    const currency = resolveStationCurrency(st, snap, summary);
    const thView = resolveEffectiveThresholdView(st, snap, summary, currency);
    const fmtInput = val => {
      if (val == null || !Number.isFinite(Number(val))) return "";
      const n = Number(val);
      return Math.abs(n - Math.round(n)) < 1e-6 ? String(Math.round(n)) : String(Number(n.toFixed(2)));
    };
    q.thresholdEdit = {
      stationId,
      low: thView.source === "disabled" ? "0" : (st.low_threshold != null || thView.source === "default" ? fmtInput(thView.low) : ""),
      critical: thView.source === "disabled" ? "0" : (st.critical_threshold != null || thView.source === "default" ? fmtInput(thView.critical) : ""),
      unit: thView.displayUnit,
      symbol: thView.displaySymbol,
      currency: thView.editCurrency,
      saving: false,
      error: "",
    };
    if (prevId && prevId !== stationId) patchSingleCardDom(ctx, prevId);
    patchSingleCardDom(ctx, stationId);
  }

  async function saveInlineThresholds(ctx, { resetToDefault = false } = {}) {
    const q = ctx.q;
    const ed = q.thresholdEdit;
    if (!ed || ed.saving || !q.data) return;
    const stationId = ed.stationId;
    const parseOpt = raw => {
      const s = String(raw ?? "").trim();
      if (!s) return null;
      const n = Number(s);
      if (!Number.isFinite(n) || n < 0) return NaN;
      return n;
    };
    const lowVal = resetToDefault ? null : parseOpt(ed.low);
    const critVal = resetToDefault ? null : parseOpt(ed.critical);
    if (Number.isNaN(lowVal) || Number.isNaN(critVal)) {
      ed.error = "预警金额必须为非负数字。";
      patchSingleCardDom(ctx, stationId);
      return;
    }
    if (lowVal != null && critVal != null && critVal > lowVal) {
      ed.error = "告急预警线不能高于偏低预警线。";
      patchSingleCardDom(ctx, stationId);
      return;
    }
    const ticket = ctx.ticket();
    ed.saving = true;
    ed.error = "";
    patchSingleCardDom(ctx, stationId);
    try {
      const data = await ctx.api(
        "POST",
        `${ctx.path}/quota/stations/${encodeURIComponent(stationId)}/thresholds`,
        {
          low_threshold: lowVal,
          critical_threshold: critVal,
          threshold_currency: resetToDefault ? "" : (ed.currency || ""),
        },
        15000
      );
      if (!ctx.isCurrent(ticket)) return;
      q.data = data;
      q.thresholdEdit = null;
      q.notice = resetToDefault ? "已恢复该站点默认预警线。" : (lowVal === 0 ? "已关闭该站点余额告警。" : "已更新站点预警线。");
      q.noticeTone = "ok";
      syncMainDom(ctx, { includeAwareness: false });
    } catch (err) {
      if (!ctx.isCurrent(ticket)) return;
      ed.saving = false;
      ed.error = ctx.fail(err, "保存预警线失败，请检查输入。");
      patchSingleCardDom(ctx, stationId);
    }
  }

  function openWizard(ctx, { mode = "add", station = null, sourceMode = "manual", step = 1, focusField = "", highlightField = "", overrideAdapter = "", overrideHeader = "" } = {}) {
    const q = ctx.q;
    const draft = station
      ? emptyDraft({
          id: station.id,
          name: station.name,
          adapter_id: overrideAdapter || station.adapter_id || "newapi",
          enabled: station.enabled !== false,
          source_mode: station.source_mode || "manual",
          astrbot_provider_id: station.astrbot_provider_id || "",
          base_url: station.base_url || "",
          allow_http: station.allow_http === true,
          auth_token: "",
          has_token: station.has_token === true,
          token_hint: station.token_hint || "",
          clear_auth_token: false,
          user_id: station.user_id || "",
          user_id_header: overrideHeader || station.user_id_header || "New-Api-User",
          custom_script: station.custom_script || DEFAULT_SCRIPT_TEMPLATE,
          proxy_url: "",
          has_proxy: station.has_proxy === true,
          proxy_hint: station.proxy_hint || "",
          clear_proxy_url: false,
          display_type: station.display_type || "",
          quota_per_unit: station.quota_per_unit ? String(station.quota_per_unit) : "",
          fiat_currency: station.fiat_currency || "",
          fiat_per_base_unit: station.fiat_per_base_unit != null ? String(station.fiat_per_base_unit) : "",
          display_unit_mode: station.display_unit_mode || "native",
          interval_sec: station.interval_sec || 300,
          low_threshold: station.low_threshold != null ? String(station.low_threshold) : "",
          low_percent: station.low_percent != null ? station.low_percent : 10,
          critical_threshold: station.critical_threshold != null ? String(station.critical_threshold) : "",
          participate_in_awareness: station.participate_in_awareness === true,
        })
      : emptyDraft({
          source_mode: sourceMode,
          participate_in_awareness: !balanceStations(q.data).length,
        });

    q.wizard = {
      openId: ++wizardOpenSeq,
      mode,
      step: station ? step : 1,
      draft,
      detecting: false,
      detectResult: null,
      testing: false,
      testResult: null,
      saving: false,
      error: "",
      focusField,
      highlightField,
      advancedOpen: false,
      protocolOverrideOpen: false,
      loginOpen: false,
      loginUser: "",
      loginPass: "",
      loginBusy: false,
      loginMsg: "",
      loginBad: false,
    };
    initConversionInputsFromDraft(ctx, draft);
    syncModalDom(ctx);
    applyWizardFocus(ctx);
  }

  function applyWizardFocus(ctx) {
    const w = ctx.q.wizard;
    if (!w?.focusField) return;
    const fieldName = w.focusField;
    w.focusField = "";
    const run = () => {
      const container = getLiveDom(ctx)?.modal?.modalEl || ctx.root();
      const el = container?.querySelector?.(`[data-qw-field="${fieldName}"]`);
      if (el && typeof el.focus === "function") el.focus();
    };
    if (typeof requestAnimationFrame === "function") requestAnimationFrame(run);
    else run();
  }

  async function runDetect(ctx) {
    const w = ctx.q.wizard;
    if (!w || w.detecting) return;
    const d = w.draft;
    if (d.source_mode === "astrbot_provider" && !d.astrbot_provider_id) {
      w.error = "请先选择一个 AstrBot 供应商。";
      patchModalError(ctx);
      return;
    }
    if (d.source_mode === "manual" && !d.base_url.trim()) {
      w.error = "请先填写站点地址（例如 https://api.example.com）。";
      patchModalError(ctx);
      return;
    }
    const ticket = ctx.ticket();
    const openId = w.openId;
    w.detecting = true;
    w.error = "";
    w.detectResult = null;
    patchDetectSlot(ctx);
    try {
      const res = await ctx.api("POST", `${ctx.path}/quota/detect`, {
        base_url: d.source_mode === "manual" ? d.base_url.trim() : "",
        astrbot_provider_id: d.source_mode === "astrbot_provider" ? d.astrbot_provider_id : "",
        allow_http: d.allow_http === true,
        proxy_url: d.proxy_url.trim(),
      }, 10000);
      if (!ctx.isCurrent(ticket) || ctx.q.wizard?.openId !== openId) return;
      w.detectResult = res;
      if (res.ok) {
        d.adapter_id = res.adapter_id || d.adapter_id;
        if (res.normalized_url && d.source_mode === "manual") d.base_url = res.normalized_url;
        if (!d.name.trim() && res.suggested_name) d.name = res.suggested_name;
        if (res.user_id_header) d.user_id_header = res.user_id_header;
        if (res.display_type && !d.display_type) d.display_type = "";
      } else {
        w.error = res.reason || "未能完成站点识别。";
      }
    } catch (err) {
      if (!ctx.isCurrent(ticket) || ctx.q.wizard?.openId !== openId) return;
      w.error = ctx.fail(err, "站点智能识别失败，可直接从下方选择预设类型。");
    } finally {
      if (ctx.isCurrent(ticket) && ctx.q.wizard?.openId === openId) {
        w.detecting = false;
        patchDetectSlot(ctx);
      }
    }
  }

  function buildStationPayload(q, d) {
    const boundSiliconFlow = d.adapter_id === "siliconflow" && d.source_mode === "astrbot_provider";
    const toOptNum = v => {
      const s = String(v ?? "").trim();
      if (!s) return null;
      const n = Number(s);
      return Number.isFinite(n) ? n : s;
    };
    return {
      id: d.id || "",
      name: d.name.trim(),
      adapter_id: d.adapter_id,
      enabled: d.enabled !== false,
      source_mode: d.source_mode,
      astrbot_provider_id: d.source_mode === "astrbot_provider" ? d.astrbot_provider_id : "",
      base_url: d.source_mode === "manual" ? d.base_url.trim() : "",
      allow_http: d.allow_http === true,
      auth_token: boundSiliconFlow ? "" : d.auth_token.trim(),
      clear_auth_token: d.clear_auth_token === true,
      user_id: d.user_id.trim(),
      user_id_header: d.user_id_header || "New-Api-User",
      custom_script: d.adapter_id === "custom_script" ? d.custom_script : "",
      proxy_url: d.proxy_url.trim(),
      clear_proxy_url: d.clear_proxy_url === true,
      display_type: d.display_type || "",
      quota_per_unit: String(d.quota_per_unit ?? "").trim() ? Number(d.quota_per_unit) : 0,
      fiat_currency: d.fiat_currency || "",
      fiat_per_base_unit: toOptNum(d.fiat_per_base_unit),
      display_unit_mode: d.display_unit_mode || "native",
      interval_sec: Number(d.interval_sec) || 300,
      low_threshold: toOptNum(d.low_threshold),
      low_percent: Number(d.low_percent ?? 10),
      critical_threshold: toOptNum(d.critical_threshold),
      participate_in_awareness: !isKeyCheckDraft(q, d) && d.participate_in_awareness === true,
    };
  }

  async function runDraftTest(ctx) {
    const w = ctx.q.wizard;
    if (!w || w.testing || w.saving) return;
    const ticket = ctx.ticket();
    const openId = w.openId;
    const prevAdapterId = w.draft.adapter_id;
    w.testing = true;
    w.error = "";
    w.testResult = null;
    w.highlightField = "";
    // Surgical in-place pending state: ZERO modal/form rebuild, ZERO scroll jump, ZERO focus loss!
    if (getLiveDom(ctx)) {
      patchModalError(ctx);
      patchModalFooterButtons(ctx);
      patchTestResultSlot(ctx);
    } else {
      ctx.render();
    }
    try {
      const res = await ctx.api("POST", `${ctx.path}/quota/test`, {
        station: buildStationPayload(ctx.q, w.draft),
      }, 15000);
      if (!ctx.isCurrent(ticket) || ctx.q.wizard?.openId !== openId) return;
      const snap = res?.snapshot || null;
      w.testResult = snap;
      // Self-healing UX: if upstream demands New-Api-User / Rix-Api-User / Veloera-User, auto-expand & focus user_id!
      if (snap && !snap.ok && snap.error_code === "requires_user_id") {
        w.draft.adapter_id = "newapi_user_id";
        if (snap.detected_header) w.draft.user_id_header = snap.detected_header;
        w.highlightField = "user_id";
        w.focusField = "user_id";
      } else if (snap && !snap.ok && (snap.error_code === "sk_key_rejected" || snap.error_code === "missing_credentials")) {
        w.highlightField = "auth_token";
        w.focusField = "auth_token";
      }
    } catch (err) {
      if (!ctx.isCurrent(ticket) || ctx.q.wizard?.openId !== openId) return;
      w.error = ctx.fail(err, "连通性测试失败，请检查配置。");
    } finally {
      if (ctx.isCurrent(ticket) && ctx.q.wizard?.openId === openId) {
        w.testing = false;
        if (getLiveDom(ctx)) {
          patchModalFooterButtons(ctx);
          patchModalError(ctx);
          if (w.draft.adapter_id !== prevAdapterId) {
            patchDynamicFieldsAfterSelfHeal(ctx);
          }
          if (w.testResult?.ok && isNewApiAdapterId(w.draft.adapter_id)) {
            if (!w.draft.conv_touched) initConversionInputsFromDraft(ctx, w.draft);
            patchConversionSlots(ctx, { syncInputs: !w.draft.conv_touched });
          }
          patchTestResultSlot(ctx, { fresh: true });
        } else {
          ctx.render();
        }
        applyWizardFocus(ctx);
      }
    }
  }

  async function runOneTimeLogin(ctx) {
    const w = ctx.q.wizard;
    if (!w || w.loginBusy) return;
    if (!w.loginUser.trim() || !w.loginPass) {
      w.loginMsg = "请输入站点用户名与密码。";
      w.loginBad = true;
      patchLoginSlot(ctx);
      return;
    }
    const ticket = ctx.ticket();
    const openId = w.openId;
    w.loginBusy = true;
    w.loginMsg = "";
    w.loginBad = false;
    patchLoginSlot(ctx);
    try {
      const res = await ctx.api("POST", `${ctx.path}/quota/exchange-token`, {
        base_url: w.draft.source_mode === "manual" ? w.draft.base_url.trim() : "",
        astrbot_provider_id: w.draft.source_mode === "astrbot_provider" ? w.draft.astrbot_provider_id : "",
        username: w.loginUser.trim(),
        password: w.loginPass,
        user_id_header: w.draft.user_id_header || "New-Api-User",
        allow_http: w.draft.allow_http === true,
        proxy_url: w.draft.proxy_url.trim(),
      }, 15000);
      if (!ctx.isCurrent(ticket) || ctx.q.wizard?.openId !== openId) return;
      if (res?.access_token) {
        w.draft.auth_token = res.access_token;
        w.draft.clear_auth_token = false;
      }
      if (res?.user_id) {
        w.draft.user_id = String(res.user_id);
      }
      // Immediately clear ephemeral password from memory!
      w.loginPass = "";
      w.loginOpen = false;
      w.loginMsg = `已获取系统访问令牌${res?.user_id ? `并自动填入用户 ID（${res.user_id}）` : ""}，密码未保存。`;
      w.loginBad = false;
    } catch (err) {
      if (!ctx.isCurrent(ticket) || ctx.q.wizard?.openId !== openId) return;
      w.loginPass = "";
      w.loginMsg = ctx.fail(err, "登录换取令牌失败，请手动复制系统访问令牌。");
      w.loginBad = true;
    } finally {
      if (ctx.isCurrent(ticket) && ctx.q.wizard?.openId === openId) {
        w.loginBusy = false;
        patchLoginSlot(ctx);
      }
    }
  }

  async function saveWizardStation(ctx) {
    const q = ctx.q;
    const w = q.wizard;
    if (!w || !q.data || w.saving) return;
    if (!w.draft.name.trim()) {
      w.error = "请填写站点名称。";
      w.focusField = "name";
      patchModalError(ctx);
      applyWizardFocus(ctx);
      return;
    }
    if (isNewApiAdapterId(w.draft.adapter_id)) {
      const unitsRaw = String(w.draft.conv_units_per_fiat ?? "").trim();
      const discRaw = String(w.draft.conv_discount ?? "").trim();
      if ((unitsRaw && (!Number.isFinite(Number(unitsRaw)) || Number(unitsRaw) <= 0))
        || (discRaw && (!Number.isFinite(Number(discRaw)) || Number(discRaw) <= 0))) {
        w.error = "换算比例与充值折扣必须为大于 0 的有效数字。";
        patchModalError(ctx);
        return;
      }
      if (w.draft.conv_touched) recomputeFiatPerBaseUnit(ctx);
    }
    const ticket = ctx.ticket();
    const openId = w.openId;
    w.saving = true;
    w.error = "";
    // Surgical in-place saving state: ONLY button & error slot update!
    if (getLiveDom(ctx)) {
      patchModalError(ctx);
      patchModalFooterButtons(ctx);
    } else {
      ctx.render();
    }
    try {
      const data = await ctx.api("POST", `${ctx.path}/quota/stations`, {
        edit_token: q.data.edit_token,
        station: buildStationPayload(q, w.draft),
        probe_after_save: true,
      }, 25000);
      if (!ctx.isCurrent(ticket) || ctx.q.wizard?.openId !== openId) return;
      q.data = data;
      q.loaded = true;
      syncAwarenessDraft(q);
      q.notice = "站点已保存并完成实时刷新。";
      q.noticeTone = "ok";
      scheduleAutoRefresh(ctx);
      closeModalDom(ctx);
      if (getLiveDom(ctx)) {
        syncMainDom(ctx, { includeAwareness: true });
      } else {
        ctx.render();
      }
      void hydrateLogos(ctx);
    } catch (err) {
      if (!ctx.isCurrent(ticket) || ctx.q.wizard?.openId !== openId) return;
      w.saving = false;
      w.error = ctx.fail(err, "保存站点失败，请核对表单项。");
      if (getLiveDom(ctx)) {
        patchModalFooterButtons(ctx);
        patchModalError(ctx);
      } else {
        ctx.render();
      }
    }
  }

  async function deleteStation(ctx, stationId) {
    const q = ctx.q;
    if (!q.data || q.busy) return;
    const ticket = ctx.ticket();
    q.busy = true;
    patchSingleCardDom(ctx, stationId);
    try {
      const data = await ctx.api("POST", `${ctx.path}/quota/stations/delete`, {
        edit_token: q.data.edit_token,
        station_id: stationId,
      }, 15000);
      if (!ctx.isCurrent(ticket)) return;
      q.data = data;
      q.deleteConfirmId = "";
      iconBackoff.delete(stationId);
      removeStoredLogo(stationId);
      syncAwarenessDraft(q);
      q.notice = "已删除该站点。";
      q.noticeTone = "ok";
      scheduleAutoRefresh(ctx);
    } catch (err) {
      if (!ctx.isCurrent(ticket)) return;
      q.notice = ctx.fail(err, "删除站点失败。");
      q.noticeTone = "error";
    } finally {
      if (ctx.isCurrent(ticket)) {
        q.busy = false;
        syncMainDom(ctx, { includeAwareness: true });
      }
    }
  }

  /* ---------- Event Delegation ---------- */

  function handleInput(ctx, event) {
    const q = ctx.q;
    const t = event.target;
    if (!t) return;

    if (t.matches("[data-qw-auto-toggle]")) {
      q.autoRefresh = t.checked === true;
      scheduleAutoRefresh(ctx);
      return;
    }

    if (t.matches("[data-qw-aw-field]") && q.awarenessDraft) {
      const fieldName = t.dataset.qwAwField;
      q.awarenessDraft[fieldName] = t.value;
      if (fieldName === "mode") patchAwarenessDom(ctx);
      return;
    }
    if (t.matches("[data-qw-aw-station]") && q.awarenessDraft) {
      const sid = t.dataset.qwAwStation;
      const set = new Set(q.awarenessDraft.participating_station_ids || []);
      if (t.checked) set.add(sid);
      else set.delete(sid);
      q.awarenessDraft.participating_station_ids = [...set];
      const chip = t.closest?.(".qw-chip-check");
      if (chip) chip.classList?.toggle?.("is-checked", Boolean(t.checked));
      else if (!getLiveDom(ctx)) ctx.render();
      return;
    }
    if (t.matches("[data-qw-th-input]") && q.thresholdEdit) {
      const key = t.dataset.qwThInput;
      q.thresholdEdit[key] = t.value;
      q.thresholdEdit.error = "";
      return;
    }

    const w = q.wizard;
    if (!w) return;
    if (t.matches("[data-qw-conv-input]")) {
      const key = t.dataset.qwConvInput;
      w.draft[key] = t.value;
      w.draft.conv_touched = true;
      recomputeFiatPerBaseUnit(ctx);
      patchConversionSlots(ctx);
      return;
    }
    if (t.matches("[data-qw-field]")) {
      const name = t.dataset.qwField;
      w.draft[name] = t.value;
      if (name === "auth_token" || name === "proxy_url") {
        if (String(t.value || "").trim()) w.draft["clear_" + name] = false;
        syncQwSecretPill(ctx, name);
      }
      if (w.highlightField === name) {
        w.highlightField = "";
        patchFieldHighlights(ctx);
      }
      if (name === "name" && w.mode === "edit") {
        patchModalTitle(ctx);
      }
      if (isNewApiAdapterId(w.draft.adapter_id) && (name === "display_type" || name === "quota_per_unit")) {
        if (w.draft.conv_touched) recomputeFiatPerBaseUnit(ctx);
        patchConversionSlots(ctx);
      }
      return;
    }
    if (t.matches("[data-qw-check]")) {
      const checkName = t.dataset.qwCheck;
      w.draft[checkName] = t.checked === true;
      if (checkName === "clear_auth_token" || checkName === "clear_proxy_url") {
        const targetField = checkName.slice(6);
        const dom = getLiveDom(ctx);
        const targetInput = dom?.content?.querySelector?.(`[data-qw-field="${targetField}"]`);
        if (w.draft[checkName]) {
          w.draft[targetField] = "";
          if (targetInput) targetInput.value = "";
        }
        if (targetInput) targetInput.disabled = w.draft[checkName];
        syncQwSecretPill(ctx, targetField);
      }
      // Native checkbox already updated visually; only re-render in string-only mock harness!
      if (!getLiveDom(ctx)) ctx.render();
      return;
    }
    if (t.matches("[data-qw-login-field]")) {
      w[t.dataset.qwLoginField] = t.value;
    }
  }

  function handleClick(ctx, event) {
    const q = ctx.q;
    const t = event.target;
    if (!t) return;

    const openWiz = t.closest("[data-qw-open-wizard]");
    if (openWiz) {
      openWizard(ctx, { mode: "add", sourceMode: openWiz.dataset.qwOpenWizard || "manual" });
      return;
    }
    if (t.closest("[data-qw-refresh-all]")) {
      void refreshStations(ctx, "", true);
      return;
    }
    const refreshOne = t.closest("[data-qw-refresh-one]");
    if (refreshOne) {
      void refreshStations(ctx, refreshOne.dataset.qwRefreshOne, true);
      return;
    }
    if (t.closest("[data-qw-toggle-awareness]")) {
      q.awarenessOpen = !q.awarenessOpen;
      if (q.awarenessOpen) syncAwarenessDraft(q);
      patchAwarenessDom(ctx);
      return;
    }
    if (t.closest("[data-qw-save-awareness]")) {
      void saveAwareness(ctx);
      return;
    }
    const setPrimaryBtn = t.closest("[data-qw-set-primary]");
    if (setPrimaryBtn) {
      void setPrimaryStation(ctx, setPrimaryBtn.dataset.qwSetPrimary);
      return;
    }
    const heroCurBtn = t.closest("[data-qw-hero-currency]");
    if (heroCurBtn) {
      event.stopPropagation?.();
      void switchHeroCurrency(ctx, heroCurBtn.dataset.qwHeroCurrency);
      return;
    }
    const setUnitBtn = t.closest("[data-qw-set-unit]");
    if (setUnitBtn) {
      event.stopPropagation?.();
      void setStationUnitMode(ctx, setUnitBtn.dataset.qwSetUnit, setUnitBtn.dataset.qwUnit);
      return;
    }
    const subsToggleBtn = t.closest("[data-qw-subs-toggle]");
    if (subsToggleBtn) {
      const sid = subsToggleBtn.dataset.qwSubsToggle;
      q.expandedSubsIds ||= new Set();
      const willExpand = !q.expandedSubsIds.has(sid);
      if (willExpand) q.expandedSubsIds.add(sid);
      else q.expandedSubsIds.delete(sid);
      const dom = getLiveDom(ctx);
      const panelEl = dom?.gridEl?.querySelector?.(`[data-qw-subscriptions="${sid}"]`);
      if (panelEl) {
        panelEl.classList?.toggle?.("is-expanded", willExpand);
        const btnEl = panelEl.querySelector?.(`[data-qw-subs-toggle="${sid}"]`);
        if (btnEl) btnEl.setAttribute?.("aria-expanded", String(willExpand));
        const chevronTxt = panelEl.querySelector?.("[data-qw-subs-chevron-text]");
        if (chevronTxt) chevronTxt.textContent = willExpand ? "收起" : "明细";
        const drawerEl = panelEl.querySelector?.(`[data-qw-subs-drawer="${sid}"]`);
        if (drawerEl) {
          if (willExpand) {
            drawerEl.inert = false;
            drawerEl.removeAttribute?.("inert");
          } else {
            drawerEl.inert = true;
            drawerEl.setAttribute?.("inert", "");
          }
        }
      } else {
        patchSingleCardDom(ctx, sid);
      }
      return;
    }
    const thOpenBtn = t.closest("[data-qw-threshold-open]");
    if (thOpenBtn) {
      openThresholdEditor(ctx, thOpenBtn.dataset.qwThresholdOpen);
      return;
    }
    const thPresetBtn = t.closest("[data-qw-th-preset-low]");
    if (thPresetBtn && q.thresholdEdit) {
      q.thresholdEdit.low = String(thPresetBtn.dataset.qwThPresetLow ?? "");
      q.thresholdEdit.critical = String(thPresetBtn.dataset.qwThPresetCrit ?? "");
      q.thresholdEdit.error = "";
      patchSingleCardDom(ctx, q.thresholdEdit.stationId);
      return;
    }
    if (t.closest("[data-qw-th-cancel]") && q.thresholdEdit) {
      const sid = q.thresholdEdit.stationId;
      q.thresholdEdit = null;
      patchSingleCardDom(ctx, sid);
      return;
    }
    if (t.closest("[data-qw-th-reset]") && q.thresholdEdit) {
      void saveInlineThresholds(ctx, { resetToDefault: true });
      return;
    }
    if (t.closest("[data-qw-th-save]") && q.thresholdEdit) {
      void saveInlineThresholds(ctx, { resetToDefault: false });
      return;
    }
    const editBtn = t.closest("[data-qw-edit]");
    if (editBtn) {
      const st = (q.data?.stations || []).find(s => s.id === editBtn.dataset.qwEdit);
      if (st) openWizard(ctx, { mode: "edit", station: st, step: 2 });
      return;
    }
    const repairBtn = t.closest("[data-qw-repair]");
    if (repairBtn) {
      const st = (q.data?.stations || []).find(s => s.id === repairBtn.dataset.qwStation);
      const snap = q.data?.snapshots?.[repairBtn.dataset.qwStation];
      if (st) {
        if (repairBtn.dataset.qwRepair === "uid") {
          openWizard(ctx, {
            mode: "edit",
            station: st,
            step: 2,
            overrideAdapter: "newapi_user_id",
            overrideHeader: snap?.detected_header || "New-Api-User",
            focusField: "user_id",
            highlightField: "user_id",
          });
        } else {
          openWizard(ctx, {
            mode: "edit",
            station: st,
            step: 2,
            focusField: "auth_token",
            highlightField: "auth_token",
          });
        }
      }
      return;
    }
    const delArm = t.closest("[data-qw-delete-arm]");
    if (delArm) {
      const prevId = q.deleteConfirmId;
      q.deleteConfirmId = delArm.dataset.qwDeleteArm;
      if (prevId && prevId !== q.deleteConfirmId) patchSingleCardDom(ctx, prevId);
      patchSingleCardDom(ctx, q.deleteConfirmId);
      return;
    }
    if (t.closest("[data-qw-delete-cancel]")) {
      const prevId = q.deleteConfirmId;
      q.deleteConfirmId = "";
      if (prevId) patchSingleCardDom(ctx, prevId);
      return;
    }
    const delConfirm = t.closest("[data-qw-delete-confirm]");
    if (delConfirm) {
      void deleteStation(ctx, delConfirm.dataset.qwDeleteConfirm);
      return;
    }

    // Wizard modal interactions
    const w = q.wizard;
    if (!w) return;
    if (t.closest("[data-qw-close-wizard]") || (t === event.target && t.matches("[data-qw-modal-backdrop]"))) {
      closeModalDom(ctx);
      return;
    }
    const srcBtn = t.closest("[data-qw-source-mode]");
    if (srcBtn) {
      w.draft.source_mode = srcBtn.dataset.qwSourceMode;
      w.detectResult = null;
      w.error = "";
      patchStep1Source(ctx);
      return;
    }
    const pickProv = t.closest("[data-qw-pick-provider]");
    if (pickProv) {
      const pid = pickProv.dataset.qwPickProvider;
      const prov = (q.data?.astrbot_providers || []).find(p => p.id === pid);
      w.draft.astrbot_provider_id = pid;
      if (prov && !w.draft.name.trim()) w.draft.name = prov.label || pid;
      w.error = "";
      const dom = getLiveDom(ctx);
      if (dom?.modal) {
        dom.modal.stepContent.querySelectorAll?.("[data-qw-pick-provider]").forEach(el => {
          el.classList.toggle("is-selected", el.dataset.qwPickProvider === pid);
        });
        patchModalError(ctx);
      } else {
        ctx.render();
      }
      void runDetect(ctx);
      return;
    }
    if (t.closest("[data-qw-detect]")) {
      void runDetect(ctx);
      return;
    }
    const pickAdapter = t.closest("[data-qw-pick-adapter]");
    if (pickAdapter) {
      w.draft.adapter_id = pickAdapter.dataset.qwPickAdapter;
      w.error = "";
      patchAdapterSelection(ctx);
      return;
    }
    const stepBtn = t.closest("[data-qw-step]");
    if (stepBtn) {
      const nextStep = Number(stepBtn.dataset.qwStep);
      if (nextStep === 2) {
        if (w.draft.source_mode === "astrbot_provider" && !w.draft.astrbot_provider_id) {
          w.error = "请先选择一个 AstrBot 供应商。";
          patchModalError(ctx);
          return;
        }
        if (w.draft.source_mode === "manual" && w.draft.adapter_id !== "custom_script" && !w.draft.base_url.trim()) {
          w.error = "请先填写站点地址。";
          patchModalError(ctx);
          return;
        }
        if (!w.draft.name.trim()) {
          const prov = (q.data?.astrbot_providers || []).find(p => p.id === w.draft.astrbot_provider_id);
          w.draft.name = prov?.label || w.detectResult?.suggested_name || w.draft.base_url.replace(/^https?:\/\//i, "").split("/")[0] || "新建站点";
        }
      }
      w.step = nextStep;
      w.error = "";
      patchModalStep(ctx);
      return;
    }
    const draftThPreset = t.closest("[data-qw-draft-th-low]");
    if (draftThPreset) {
      w.draft.low_threshold = String(draftThPreset.dataset.qwDraftThLow ?? "");
      w.draft.critical_threshold = String(draftThPreset.dataset.qwDraftThCrit ?? "");
      const dom = getLiveDom(ctx);
      if (dom?.modal) {
        const lowEl = dom.modal.stepContent.querySelector?.('[data-qw-field="low_threshold"]');
        const critEl = dom.modal.stepContent.querySelector?.('[data-qw-field="critical_threshold"]');
        if (lowEl) lowEl.value = w.draft.low_threshold;
        if (critEl) critEl.value = w.draft.critical_threshold;
        dom.modal.stepContent.querySelectorAll?.("[data-qw-draft-th-low]").forEach(btn => {
          btn.classList.toggle("is-active", String(btn.dataset.qwDraftThLow) === w.draft.low_threshold);
        });
      } else {
        ctx.render();
      }
      return;
    }
    if (t.closest("[data-qw-toggle-login]")) {
      w.loginOpen = !w.loginOpen;
      return;
    }
    if (t.closest("[data-qw-toggle-advanced]")) {
      w.advancedOpen = !w.advancedOpen;
      return;
    }
    if (t.closest("[data-qw-toggle-protocol-override]")) {
      w.protocolOverrideOpen = !w.protocolOverrideOpen;
      return;
    }
    const fiatCurBtn = t.closest("[data-qw-fiat-cur]");
    if (fiatCurBtn) {
      w.draft.fiat_currency = fiatCurBtn.dataset.qwFiatCur || "";
      if (w.draft.conv_touched) recomputeFiatPerBaseUnit(ctx);
      patchConversionSlots(ctx);
      return;
    }
    if (t.closest("[data-qw-conv-reset]")) {
      w.draft.fiat_currency = "";
      w.draft.fiat_per_base_unit = "";
      w.draft.conv_units_per_fiat = "";
      w.draft.conv_discount = "";
      w.draft.conv_touched = true;
      w.draft.display_type = "";
      w.draft.quota_per_unit = "";
      patchConversionSlots(ctx, { syncInputs: true });
      return;
    }
    if (t.closest("[data-qw-exchange-token]")) {
      void runOneTimeLogin(ctx);
      return;
    }
    if (t.closest("[data-qw-test-draft]")) {
      void runDraftTest(ctx);
      return;
    }
    if (t.closest("[data-qw-save-station]")) {
      void saveWizardStation(ctx);
    }
  }

  function handleKeydown(ctx, event) {
    if (event.key === "Escape" && ctx.q.wizard) {
      closeModalDom(ctx);
      return true;
    }
    if (event.key === "Escape" && ctx.q.thresholdEdit) {
      const sid = ctx.q.thresholdEdit.stationId;
      ctx.q.thresholdEdit = null;
      patchSingleCardDom(ctx, sid);
      return true;
    }
    return false;
  }

  function unmount(q) {
    clearAutoTimer(q);
    unbindUnitSyncListener(q);
    detachDom(q);
  }

  const isDirty = q => Boolean(q?.wizard && (q.wizard.draft.name || q.wizard.draft.base_url || q.wizard.draft.auth_token));
  const isBusy = q => Boolean(q && (q.loading || q.busy || q.refreshingAll || q.refreshingId || q.awarenessSaving || q.wizard?.saving || q.wizard?.testing || q.wizard?.detecting));
  const changedFields = q => (isDirty(q) ? ["额度看板 · 未保存站点草稿"] : []);

  window.CompanionSearchRegistry?.register?.("module.quotaWorkbench", () => [
    {
      group: "quota.workbench",
      groupTitle: "模型与连接 · 额度看板",
      section: "awareness",
      sectionTitle: "余额感知联动",
      field: "target_currency",
      label: "余额感知目标货币（USD / CNY 等）",
      help: "指定多站点余额汇总与陪伴余额感知联动使用的结算显示币种。",
      aliases: ["余额目标货币", "额度币种", "target_currency", "quota.target_currency"],
      location: { next: "manage", tab: "models", modelsTab: "quota", root: "#modelWorkspace", selector: '[data-qw-aw-field="target_currency"], #modelWorkspace' },
    },
    {
      group: "quota.workbench",
      groupTitle: "模型与连接 · 额度看板",
      section: "station",
      sectionTitle: "站点告警阈值",
      field: "low_threshold",
      label: "站点余额偏低告警阈值",
      help: "中转站或服务商剩余额度低于此数值时标黄提醒。",
      aliases: ["偏低告警阈值", "余额偏低阈值", "low_threshold", "quota.low_threshold"],
      location: { next: "manage", tab: "models", modelsTab: "quota", root: "#modelWorkspace", selector: '[data-qw-field="low_threshold"], #modelWorkspace' },
    },
    {
      group: "quota.workbench",
      groupTitle: "模型与连接 · 额度看板",
      section: "station",
      sectionTitle: "站点告警阈值",
      field: "critical_threshold",
      label: "站点余额告急标红阈值",
      help: "中转站或服务商剩余额度低于此数值时标红告急提醒。",
      aliases: ["告急阈值", "余额标红阈值", "critical_threshold", "quota.critical_threshold"],
      location: { next: "manage", tab: "models", modelsTab: "quota", root: "#modelWorkspace", selector: '[data-qw-field="critical_threshold"], #modelWorkspace' },
    },
    {
      group: "quota.workbench",
      groupTitle: "模型与连接 · 额度看板",
      section: "station",
      sectionTitle: "站点告警阈值",
      field: "low_percent",
      label: "站点剩余比例告警阈值（%）",
      help: "按剩余额度百分比触发偏低提醒（0–100%）。",
      aliases: ["比例告警阈值", "剩余百分比阈值", "low_percent", "quota.low_percent"],
      location: { next: "manage", tab: "models", modelsTab: "quota", root: "#modelWorkspace", selector: '[data-qw-field="low_percent"], #modelWorkspace' },
    },
    {
      group: "quota.workbench",
      groupTitle: "模型与连接 · 额度看板",
      section: "station",
      sectionTitle: "站点轮询与网络",
      field: "interval_sec",
      label: "站点余额刷新轮询间隔（秒）",
      help: "自动拉取各站点余额与订阅窗口状态的时间间隔（60–86400 秒）。",
      aliases: ["余额轮询间隔", "额度刷新间隔", "interval_sec", "quota.interval_sec"],
      location: { next: "manage", tab: "models", modelsTab: "quota", root: "#modelWorkspace", selector: '[data-qw-field="interval_sec"], #modelWorkspace' },
    },
    {
      group: "quota.workbench",
      groupTitle: "模型与连接 · 额度看板",
      section: "station",
      sectionTitle: "站点轮询与网络",
      field: "proxy_url",
      label: "站点余额查询代理地址",
      help: "查询海外中转站或服务商余额接口时使用的独立 HTTP / SOCKS 代理。",
      aliases: ["额度代理", "余额查询代理", "proxy_url", "quota.proxy_url"],
      location: { next: "manage", tab: "models", modelsTab: "quota", root: "#modelWorkspace", selector: '[data-qw-field="proxy_url"], #modelWorkspace' },
    },
    {
      group: "quota.workbench",
      groupTitle: "模型与连接 · 额度看板",
      section: "station",
      sectionTitle: "站点额度换算",
      field: "quota_per_unit",
      label: "站点单单位额度换算率（quota_per_unit）",
      help: "NewAPI / OneAPI 等站点将内部 Quota 数值换算为美元或元时的比率（如 500000）。",
      aliases: ["额度换算率", "Quota换算", "quota_per_unit", "quota.quota_per_unit"],
      location: { next: "manage", tab: "models", modelsTab: "quota", root: "#modelWorkspace", selector: '[data-qw-field="quota_per_unit"], #modelWorkspace' },
    },
    {
      group: "quota.workbench",
      groupTitle: "模型与连接 · 额度看板",
      section: "station",
      sectionTitle: "站点额度换算",
      field: "display_type",
      label: "站点额度显示类型（法币 / 积分）",
      help: "选择站点额度卡片的显示单位样式（法币金额或原始积分）。",
      aliases: ["额度显示类型", "显示单位样式", "display_type", "quota.display_type"],
      location: { next: "manage", tab: "models", modelsTab: "quota", root: "#modelWorkspace", selector: '[data-qw-field="display_type"], #modelWorkspace' },
    },
  ]);

  return {
    ERRORS,
    createState,
    tabBadge,
    consumePendingTab,
    refresh,
    syncDom,
    detachDom,
    renderPane,
    handleInput,
    handleClick,
    handleKeydown,
    unmount,
    isDirty,
    isBusy,
    changedFields,
    save: saveWizardStation,
    openWizard,
    openAwareness,
  };
})();
