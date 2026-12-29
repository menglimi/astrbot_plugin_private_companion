/* Settings and lifecycle for capability services owned by the V2 plugin. */
"use strict";
window.CompanionNativeExtensionPanel = (() => {
  const names = {reality:"现实触及", together:"一起房间", live:"直播与表演"};
  const descriptions = {
    reality:"连接手机、摄像头和家居设备；在当前会话中按授权使用。",
    together:"配置实时房间、语音、一起看和一起阅读。",
    live:"连接 VTube Studio、直播间、OBS 和字幕，调整角色的表演。",
  };
  /* mobile config groups */
  const MOBILE_SETTING_GROUPS = [
    {id:"gateway", title:"网关与访问", summary:"监听地址、端口、外部地址", keys:["enabled","host","port","public_base_url"]},
    {id:"pairing", title:"配对与身份", summary:"配对令牌、绑定用户与会话有效期", keys:["pairing_token","allowed_user_id","session_ttl_hours"]},
    {id:"location", title:"位置与地图", summary:"位置有效期、高德逆地理编码与请求参数", keys:["location_ttl_seconds","allow_prompt_coordinates","amap_reverse_geocode_enabled","amap_api_key","amap_cache_ttl_seconds","amap_request_timeout_seconds"]},
    {id:"activity", title:"身体数据与活动摘要", summary:"健康数据、前台活动上报与缓存时效", keys:["telemetry_enabled","telemetry_ttl_seconds","activity_enabled","activity_ttl_seconds"]},
    {id:"rooms", title:"房间与屏幕", summary:"统一房间代理与屏幕共享状态", keys:["proxy_rooms","screen_upload_enabled"]},
  ];
  const MOBILE_TOP_SEARCH_CARDS = [
    {
      id: "qr_pairing",
      title: "手机扫码配对（二维码）",
      summary: "生成 120 秒一次性配对二维码，支持 Tailscale / 局域网切换、防截屏遮罩与 30 天续签",
      selector: "[data-mobile-qr-section], #mobilePairingTitle",
      keywords: ["二维码", "扫码", "扫一扫", "扫码配对", "二维码配对", "配对二维码", "手机扫码", "手机配对", "连接手机", "tailscale", "局域网", "组网地址", "companion://pair", "qr", "防截屏", "固定外部地址"],
    },
    {
      id: "paired_devices",
      title: "已连接设备与持久会话",
      summary: "查看已配对 Android 手机在线状态、30 天刷新令牌有效期并支持单设备吊销",
      selector: "[data-mobile-devices-section], #mobileGatewayTitle",
      keywords: ["已连接设备", "已配对设备", "吊销设备", "断开手机", "踢掉设备", "30天刷新令牌", "刷新令牌", "持久会话", "重启掉配对", "在线设备", "设备管理"],
    },
    {
      id: "manual_token",
      title: "手动配对令牌与轮换",
      summary: "生成、复制或轮换主配对令牌（轮换将立即作废旧二维码与已连接会话）",
      selector: "[data-mobile-manual-token], #mobilePairingTitle",
      keywords: ["配对令牌", "手动配对", "轮换配对令牌", "轮换令牌", "主令牌", "pairing_token"],
    },
  ];
  function parseMobileGatewayUrl(raw) {
    const text = String(raw || "").trim();
    if (!text) return {ok:false, empty:true, error:"empty"};
    const match = /^(https?):\/\/(\[[^\]]+\]|[^\/:?#\s]+)(?::(\d+))?(\/[^?#\s]*)?$/i.exec(text);
    if (!match) return {ok:false, empty:false, error:"invalid_format"};
    const protocol = match[1].toLowerCase();
    const rawHost = match[2];
    const hostname = rawHost.startsWith("[") && rawHost.endsWith("]")
      ? rawHost.slice(1, -1).toLowerCase()
      : rawHost.toLowerCase();
    const explicitPort = match[3] ? Number(match[3]) : null;
    if (explicitPort !== null && (!Number.isInteger(explicitPort) || explicitPort < 1 || explicitPort > 65535)) {
      return {ok:false, empty:false, error:"invalid_port"};
    }
    const port = explicitPort ?? (protocol === "https" ? 443 : 80);
    const pathname = (match[4] || "").replace(/\/+$/, "");
    const normalized = `${protocol}://${rawHost}${explicitPort !== null ? `:${explicitPort}` : ""}${pathname}`;
    return {ok:true, normalized, protocol, hostname, port, explicitPort, isHttps:protocol === "https"};
  }
  function isLoopbackGatewayHost(hostname) {
    const h = String(hostname || "").trim().toLowerCase().replace(/^\[|\]$/g, "");
    return h === "localhost" || h === "localhost.localdomain" || h === "0.0.0.0"
      || h === "::" || h === "::1" || /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(h);
  }
  function isPrivateOrTailscaleHost(hostname) {
    const h = String(hostname || "").trim().toLowerCase().replace(/^\[|\]$/g, "");
    if (!h) return false;
    if (h.endsWith(".local")) return true;
    const parts = h.split(".");
    if (parts.length !== 4 || parts.some(p => !/^\d+$/.test(p))) return false;
    const nums = parts.map(Number);
    if (nums.some(n => n < 0 || n > 255)) return false;
    const [a, b] = nums;
    return a === 10
      || (a === 192 && b === 168)
      || (a === 172 && b >= 16 && b <= 31)
      || (a === 100 && b >= 64 && b <= 127)
      || (a === 169 && b === 254);
  }
  function mobilePlatformLabel(platform) {
    const key = String(platform || "").trim().toLowerCase();
    if (key === "ios") return "iOS";
    if (key === "android") return "Android";
    if (key === "desktop") return "桌面端";
    if (key === "web") return "网页端";
    return "";
  }
  function evaluateMobileQrUrlWarning(raw, boundPort = 6322) {
    const text = String(raw || "").trim();
    if (!text) {
      return {level:"error", block:true, text:"请先选择或填写电脑的 Tailscale 或局域网地址。"};
    }
    const parsed = parseMobileGatewayUrl(text);
    if (!parsed.ok) {
      return {level:"error", block:true, text:"地址格式无效，请以 http:// 或 https:// 开头（例如 http://100.x.x.x:6322）。"};
    }
    if (isLoopbackGatewayHost(parsed.hostname)) {
      return {level:"error", block:true, text:"手机无法访问 127.0.0.1 / localhost / 0.0.0.0，请改选上方 Tailscale 或局域网地址。"};
    }
    const expectedPort = Number(boundPort) || 6322;
    if (parsed.port === 6185 && expectedPort !== 6185) {
      return {level:"error", block:true, text:`检测到端口 6185（AstrBot 管理面板端口），手机端应连接移动网关端口 ${expectedPort}。`};
    }
    if (!parsed.isHttps && !isPrivateOrTailscaleHost(parsed.hostname)) {
      return {level:"warn", block:false, text:"检测到公网 HTTP 地址：Android 可直连，但 iOS 受系统 ATS 限制要求公网地址使用 https://（frp 隧道开启自动 HTTPS 并关闭「反代至 HTTPS」即可）。"};
    }
    if (parsed.explicitPort !== null && !parsed.isHttps && expectedPort > 0 && parsed.explicitPort !== expectedPort) {
      return {level:"warn", block:false, text:`当前地址端口（${parsed.explicitPort}）与移动网关监听端口（${expectedPort}）不一致；若未配置反代或端口映射请核对。`};
    }
    return null;
  }
  function resolveMobileGatewayNetworkInfo(statusMobile, boundPort) {
    const port = Number(boundPort || statusMobile?.bound_port || statusMobile?.port || 6322) || 6322;
    const configuredPublicUrl = String(statusMobile?.public_base_url || "").trim().replace(/\/+$/, "");
    const rawSuggestions = Array.isArray(statusMobile?.suggested_urls) ? statusMobile.suggested_urls : [];
    const seen = new Set();
    const suggestions = [];
    const pushUnique = item => {
      const url = String(item?.url || "").trim().replace(/\/+$/, "");
      if (!url || seen.has(url)) return;
      seen.add(url);
      suggestions.push({
        url,
        ip: String(item?.ip || "").trim(),
        kind: String(item?.kind || "lan").trim(),
        label: String(item?.label || "").trim(),
        priority: Number.isFinite(Number(item?.priority)) ? Number(item.priority) : 50,
      });
    };
    if (configuredPublicUrl) {
      pushUnique({url:configuredPublicUrl, kind:"public", label:"固定外部地址", priority:0});
    }
    for (const item of rawSuggestions) pushUnique(item);
    const host = String(statusMobile?.host || "").trim();
    const hostUrl = host && !isLoopbackGatewayHost(host) ? `http://${host}:${port}` : "";
    const backendDefault = String(statusMobile?.default_url || "").trim().replace(/\/+$/, "");
    const firstSuggested = suggestions.find(item => item.kind !== "public")?.url || suggestions[0]?.url || "";
    const defaultUrl = configuredPublicUrl || backendDefault || hostUrl || firstSuggested || "";
    const isAutoDetected = !configuredPublicUrl && Boolean(defaultUrl);
    return {configuredPublicUrl, suggestions, defaultUrl, isAutoDetected};
  }
  function mobileQrChipCaption(item) {
    if (item?.kind === "public") return "固定地址";
    if (item?.kind === "tailscale") return "Tailscale";
    if (item?.kind === "lan") return "局域网";
    return item?.label || "推荐地址";
  }
  function formatRefreshRemaining(expiresAt, nowSec = Date.now() / 1000) {
    const ts = Number(expiresAt);
    if (!Number.isFinite(ts) || ts <= 0) return "";
    const diff = Math.max(0, Math.floor(ts - nowSec));
    if (diff <= 0) return "刷新令牌已过期";
    if (diff >= 86400) {
      const days = Math.max(1, Math.ceil(diff / 86400));
      return `30天续签 · 剩余 ${days} 天`;
    }
    if (diff >= 3600) {
      const hours = Math.max(1, Math.ceil(diff / 3600));
      return `30天续签 · 剩余 ${hours} 小时`;
    }
    return "30天续签 · 即将过期";
  }
  function mobileActionErrorText(error) {
    const detail = typeof error?.message === "string" ? error.message.trim()
      : typeof error?.detail === "string" ? error.detail.trim() : "";
    if (detail && /[\u4e00-\u9fff]/.test(detail) && detail.length <= 160) return detail;
    return errorText(error);
  }
  function mobileSettingGroups(field) {
    const entries = Object.entries(field?.items || {});
    const used = new Set();
    const groups = MOBILE_SETTING_GROUPS.map(group => {
      const fields = entries.filter(([key]) => group.keys.includes(key));
      fields.forEach(([key]) => used.add(key));
      return {...group, fields};
    }).filter(group => group.fields.length);
    const rest = entries.filter(([key]) => !used.has(key));
    if (rest.length) groups.push({id:"more", title:"更多设置", summary:"其他手机连接选项", fields:rest});
    return groups;
  }
  const sessions = new Map(), operations = new Map();
  const EXTENSIONS_CACHE_TTL_MS = 2000;
  let extensionsInflight = null, extensionsCache = null, extensionsCacheAt = 0;
  function invalidateExtensionsCache() { extensionsCache = null; extensionsCacheAt = 0; extensionsInflight = null; }
  function fetchExtensions({force = false} = {}) {
    const now = Date.now();
    if (!force && extensionsCache && (now - extensionsCacheAt) < EXTENSIONS_CACHE_TTL_MS) {
      return Promise.resolve(extensionsCache);
    }
    if (!force && extensionsInflight) return extensionsInflight;
    const promise = window.CompanionProduct.request("GET", "extensions").then(result => {
      if (promise !== extensionsInflight) return result;
      extensionsCache = result;
      extensionsCacheAt = Date.now();
      return result;
    }).finally(() => {
      if (extensionsInflight === promise) extensionsInflight = null;
    });
    extensionsInflight = promise;
    return promise;
  }
  /* 从外面跳到「现实触及」时，先把「本机语音与叫醒」展开再滚动过去；
     只用于一次性定位，不改变面板自己的展开状态。 */
  let audioFocusPending = false;
  let pendingFieldFocus = null;
  const NATIVE_EYE_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/></svg>';
  const NATIVE_EYE_OFF_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/><path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/></svg>';
  const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const clone = value => value === undefined ? undefined : JSON.parse(JSON.stringify(value));
  const secret = name => /token|secret|password|cookie|api_key|access_key|sessdata|auth_code/i.test(name);
  const keyOf = path => JSON.stringify(path);
  const at = (value, path) => path.reduce((item, key) => item?.[key], value);
  /* settings-schema.json 用 condition 描述字段可见性，形如
     {"enabled": true} 或 {"enabled": true, "amap_reverse_geocode_enabled": true}。
     只用到了「同级字段严格等于期望值」这一种结构，所以这里按 AND 求值；
     没有 condition 或值缺失时，前者视为可见、后者视为不满足。 */
  function conditionMet(condition, values) {
    if (condition == null) return true;
    if (typeof condition !== "object" || Array.isArray(condition)) return false;
    return Object.entries(condition).every(([key, expected]) => values?.[key] === expected);
  }
  function put(value, path, item) {
    let target = value;
    path.forEach((key, index) => {
      if (index === path.length - 1) target[key] = item;
      else target = target[key] ??= typeof path[index + 1] === "number" ? [] : {};
    });
  }
  function merge(base, updates) {
    for (const [key, value] of Object.entries(updates)) {
      if (value && typeof value === "object" && !Array.isArray(value)) base[key] = merge(base[key] || {}, value);
      else base[key] = clone(value);
    }
    return base;
  }
  function defaults(schema) {
    return Object.fromEntries(Object.entries(schema).map(([key, field]) => [key,
      field.type === "object" ? defaults(field.items || {}) : clone(field.default ??
        ({bool:false, int:0, float:0, list:[], template_list:[]}[field.type] ?? ""))]));
  }
  function label(field, key) { return field.description || field.title || key; }
  function groupsFor(name, schema) {
    const groups = new Map();
    const liveGroup = key => {
      if (/^subtitle_/.test(key)) return ["subtitle", "字幕与显示"];
      if (/^mouth_/.test(key)) return ["mouth", "语音嘴型"];
      if (/^soullink_/.test(key)) return ["soullink", "实时表演"];
      if (/^(autonomous_l2d|l2d_)/.test(key)) return ["l2d", "Live2D 表情"];
      if (/^twitch_/.test(key)) return ["twitch", "Twitch 直播"];
      if (/^(obs_|l2dstudio_)/.test(key)) return ["obs", "OBS 与推流"];
      if (/^(private_companion_|live_memory_)/.test(key)) return ["memory", "关系与直播记忆"];
      if (/^(bilibili_|bili_live_|laplace_|part_id$|area_id$)/.test(key)) return ["bilibili", "B站直播"];
      return ["connection", "连接与基本设置"];
    };
    for (const [key, field] of Object.entries(schema)) {
      const [id, title] = field.type === "object" ? [key, label(field, key)]
        : name === "live" ? liveGroup(key) : ["general", "基本设置"];
      if (!groups.has(id)) groups.set(id, {id, title, fields:[], hint:field.type === "object" ? field.hint : ""});
      groups.get(id).fields.push([key, field]);
    }
    if (name === "live" && groups.has("connection")) {
      const connection = groups.get("connection");
      groups.delete("connection");
      return [connection, ...groups.values()];
    }
    return [...groups.values()];
  }
  function errorText(error) {
    const messages = {
      native_settings_revision_conflict:"设置已在其他窗口更新。请重新读取后再保存。",
      native_settings_conflict:"设置已在其他窗口更新。请重新读取后再保存。",
      native_settings_apply_failed:"设置已保存，功能重启失败。请检查连接设置并重新读取状态。",
      native_settings_unavailable:"此模块尚未加载，请确认 V2 已启用后重新读取。",
      capability_revision_conflict:"模块状态已经变化，请重新读取后再操作。",
    };
    return messages[error?.code] || window.CompanionProduct?.errorLabel?.(error?.code)
      || "操作没有完成，请重新读取状态后再试。";
  }
  function runtimeCopy(record, extension) {
    if (extension?.desired_state === "paused") return ["已暂停", "idle"];
    if (extension?.desired_state === "discarded" || extension?.assembled === false) return ["未装配", "idle"];
    const state = record?.runtime?.state;
    return ({running:["运行中", "ready"], starting:["正在启动", "pending"],
      inactive:["未运行", "idle"], failed:["启动失败", "error"]})[state]
      || [extension?.runtime_ready === true ? "已就绪" : "状态待读取", "idle"];
  }
  function validRecord(record) {
    return record && typeof record.settings === "object" && record.settings !== null
      && typeof record.schema === "object" && record.schema !== null && typeof record.revision === "string";
  }
  // 单项页只投影实际生效的字段。输入、条件、密钥和差量提交仍由同一个 Panel 处理。
  const deviceSections = {
    camera: [
      ["camera", "本机摄像头", "camera", ["enabled", "index", "min_interval_seconds", "capture_timeout_seconds", "analysis_timeout_seconds"]],
      ["eye", "主动观察", "camera", ["proactive_curiosity_enabled", "proactive_min_tier", "proactive_max_daily", "proactive_cooldown_minutes"]],
    ],
    location: [
      ["map-pin", "位置与精度", "mobile", ["location_ttl_seconds", "allow_prompt_coordinates"]],
      ["map", "地点解析", "mobile", ["amap_reverse_geocode_enabled", "amap_api_key", "amap_cache_ttl_seconds", "amap_request_timeout_seconds"]],
    ],
    phone: [
      ["smartphone", "应用活动", "mobile", ["activity_enabled", "activity_ttl_seconds"]],
      ["monitor-smartphone", "屏幕共享状态", "mobile", ["screen_upload_enabled"]],
    ],
    health: [
      ["heart-pulse", "健康数据接收", "health", ["enabled", "ttl_seconds"]],
      ["activity", "手机身体与活动数据", "mobile", ["telemetry_enabled", "telemetry_ttl_seconds"]],
    ],
    mihome: [
      ["house", "米家与只读查询", "mihome", ["enabled", "enable_readonly_tool"]],
      ["toggle-right", "设备控制", "mihome.control_tool", ["enable", "admin_only", "allowed_devices"]],
    ],
  };
  const deviceHints = {
    allow_prompt_coordinates:"仅限主人私聊。开启后可把精确坐标与轨迹传入对话。",
    amap_reverse_geocode_enabled:"将手机坐标发送给高德，获取所在城市和城区。",
    amap_api_key:"从高德开放平台申请，用于服务端地点解析。",
    amap_cache_ttl_seconds:"复用附近地点的解析结果。",
    amap_request_timeout_seconds:"超时后使用手机上报的地点。",
    activity_enabled:"手机端也需开启。仅接收应用类别和脱敏名称。",
    activity_ttl_seconds:"",
    screen_upload_enabled:"仅上报共享状态。画面解读由识屏权限控制。",
    telemetry_enabled:"接收手机上报的身体指标和活动状态。",
    telemetry_ttl_seconds:"",
  };
  class Panel {
    constructor(root, name, options) {
      this.root = root; this.name = name; this.options = options;
      this.device = name === "reality" && Object.hasOwn(deviceSections, options.device) ? options.device : "";
      this.scope = window.CompanionProduct.scopeKey?.();
      this.alive = true; this.ticket = 0; this.busy = false; this.dirty = false;
      this.mobileTokenNotice = "";
      this.mobileQr = null;
      this.mobileQrBaseUrl = "";
      this.mobileQrUrlTouched = false;
      this.mobileQrCustomMode = false;
      this.mobileQrMasked = false;
      this.mobileQrNotice = "";
      this.mobileQrTimer = null;
      this.mobileDeviceNotice = "";
      this.mobileQuickPinNotice = "";
      this.mobileOpen = new Set(["gateway", "pairing"]);
      this.clearSecrets = new Set();
      this.revealedSecrets = new Set();
      this.group = ""; this.query = ""; this.record = null; this.fields = [];
      this.composing = false; this.searchTimer = null; this.preparedSearch = null;
      /* 只挂一组时（手机连接页复用现实触及的 mobile 分组），不显示分组栏，
         否则同一份设置会出现两条导航。 */
      this.onlyGroup = typeof options?.onlyGroup === "string" ? options.onlyGroup : "";
      this.click = event => this.onClick(event);
      this.input = event => this.onInput(event);
      this.keydown = event => this.onKeydown(event);
      this.compositionStart = event => {
        if (event.target?.hasAttribute?.("data-native-search")) this.composing = true;
      };
      this.compositionEnd = event => {
        if (!event.target?.hasAttribute?.("data-native-search")) return;
        this.composing = false;
        this.query = event.target.value;
        this.flushSearchFilter();
      };
      this.toggle = event => {
        const section = event.target.closest?.("[data-mobile-config-section]");
        if (!section) return;
        if (section.open) this.mobileOpen.add(section.dataset.mobileConfigSection);
        else this.mobileOpen.delete(section.dataset.mobileConfigSection);
      };
      this.submit = event => { event.preventDefault(); this.save(); };
      root.addEventListener("click", this.click);
      root.addEventListener("input", this.input);
      root.addEventListener("change", this.input);
      root.addEventListener("keydown", this.keydown);
      root.addEventListener("compositionstart", this.compositionStart);
      root.addEventListener("compositionend", this.compositionEnd);
      root.addEventListener("toggle", this.toggle, true);
      root.addEventListener("submit", this.submit);
      this.load();
    }
    current(ticket = this.ticket) {
      return this.alive && this.root.isConnected !== false && this.ticket === ticket
        && (!this.device || this.scope === window.CompanionProduct.scopeKey?.());
    }
    stop() {
      this.alive = false; this.ticket++;
      this.management?.stop();
      clearTimeout(this.statusTimer); this.statusTimer = null;
      clearTimeout(this.searchTimer); this.searchTimer = null;
      this.stopMobileQrCountdown();
      this.root.removeEventListener("click", this.click);
      this.root.removeEventListener("input", this.input);
      this.root.removeEventListener("change", this.input);
      this.root.removeEventListener("keydown", this.keydown);
      this.root.removeEventListener("compositionstart", this.compositionStart);
      this.root.removeEventListener("compositionend", this.compositionEnd);
      this.root.removeEventListener("toggle", this.toggle, true);
      this.root.removeEventListener("submit", this.submit);
    }
    async load({force = false} = {}) {
      if (this.busy) return;
      this.managementState = null;
      clearTimeout(this.statusTimer); this.statusTimer = null; this.statusReads = 0;
      const ticket = ++this.ticket;
      const title = this.device ? deviceSections[this.device][0][1] : this.onlyGroup === "mobile" ? "手机端连接" : names[this.name];
      this.root.innerHTML = `<div class="native-extension-empty" role="status"><span class="native-extension-loading"></span>正在读取${escape(title)}设置…</div>`;
      try {
        const result = await fetchExtensions({force});
        if (!this.current(ticket)) return;
        const record = result?.extensions?.[this.name];
        if (!validRecord(record)) throw {code:"native_settings_unavailable"};
        this.record = {...record}; this.draft = clone(record.settings); this.dirty = false;
        this.clearSecrets.clear(); this.revealedSecrets.clear();
        this.render();
      } catch (error) {
        if (!this.current(ticket)) return;
        this.root.innerHTML = `<div class="native-extension-empty"><strong>暂时读取不到设置</strong><p role="status">${escape(errorText(error))}</p><button class="button small" type="button" data-native-reload>重新读取</button></div>`;
      }
    }
    field(key, field, value, path, parent, scope = this.draft) {
      /* condition 不满足的字段不渲染：值仍留在 draft 里（collect 从 draft 复制），
         用户为「暂时关掉开关」而填过的令牌、地址不会被保存时清空。 */
      if (!conditionMet(field.condition, scope)) return "";
      const title = label(field, key), kind = field.type, hint = field.hint || "";
      if (kind === "object") return `<fieldset class="native-extension-nested"><legend>${escape(title)}</legend>${hint ? `<p class="native-extension-hint">${escape(hint)}</p>` : ""}${Object.entries(field.items || {}).map(([child, descriptor]) =>
        this.field(child, descriptor, value?.[child], [...path, child], parent, value)).join("")}</fieldset>`;
      if (kind === "template_list") {
        const templateNames = Object.keys(field.templates || {}), rows = Array.isArray(value) ? value : [];
        const templateSelector = templateNames.length > 1 ? `<select aria-label="新增条目类型" data-native-template-kind="${escape(keyOf(path))}">${templateNames.map(name => `<option value="${escape(name)}">${escape(field.templates[name].name || name)}</option>`).join("")}</select>` : "";
        return `<fieldset class="native-extension-templates" data-native-field-label="${escape(title)}" data-field="${escape(path.join("."))}"><legend>${escape(title)}</legend>${hint ? `<p class="native-extension-hint">${escape(hint)}</p>` : ""}<div data-native-template-list="${escape(keyOf(path))}">${rows.map((row, index) => {
          const templateName = field.templates?.[row.__template_key] ? row.__template_key : templateNames[0];
          const template = field.templates?.[templateName] || {items:{}};
          return `<section class="native-extension-template"><header><strong>${escape(row.name || template.name || "条目")} <span>${index + 1}</span></strong><button class="button small" type="button" data-native-remove="${escape(keyOf([...path, index]))}" aria-label="移除第 ${index + 1} 个${escape(title)}">移除</button></header>${Object.entries(template.items || {}).map(([child, descriptor]) =>
            this.field(child, descriptor, row[child] ?? descriptor.default, [...path, index, child], parent, row)).join("")}</section>`;
        }).join("") || `<p class="native-extension-hint">还没有条目，添加后即可逐项配置。</p>`}</div><div class="native-extension-template-actions">${templateSelector}<button class="button small" type="button" data-native-add="${escape(keyOf(path))}">添加${escape(title)}</button></div></fieldset>`;
      }
      const index = this.fields.length, id = `native-${this.name}-${this.instance}-${index}`;
      const isSecret = secret(key), resolved = value ?? clone(field.default);
      this.fields.push({path, field, key, parent, secret:isSecret, id, original:resolved});
      const attrs = `id="${id}" data-native-field="${index}" aria-describedby="${id}-hint"`;
      if (isSecret) {
        const draftVal = typeof resolved === "string" ? resolved : "";
        const pathKey = keyOf(path);
        const backendSaved = this.isBackendConfigured(path);
        const hintStr = this.secretHint(path);
        const isCleared = backendSaved && this.clearSecrets.has(pathKey);
        const hasDraft = draftVal.length > 0;
        const revealed = this.revealedSecrets.has(pathKey) && hasDraft && !isCleared;
        const st = this.secretPillState(path, draftVal);
        const placeholder = backendSaved
          ? (hintStr ? `已保存（${hintStr}）· 留空保留` : "已配置，留空保持不变")
          : "尚未配置";
        const notes = [hint, backendSaved ? "留空保留已有密钥，填写新值才会替换。" : "填写后点击下方「保存并应用」生效。"].filter(Boolean).join(" ");
        const eyeBtn = `<button type="button" class="native-secret-eye" data-native-secret-eye="${index}" aria-label="${revealed ? "隐藏刚输入的密钥" : "显示刚输入的密钥"}" aria-pressed="${revealed ? "true" : "false"}" title="${revealed ? "隐藏草稿" : "核对刚输入的密钥"}"${!hasDraft || isCleared ? " hidden" : ""}>${revealed ? NATIVE_EYE_OFF_ICON : NATIVE_EYE_ICON}</button>`;
        const clearRow = backendSaved
          ? `<label class="native-secret-clear-row"><input type="checkbox" data-native-secret-clear="${index}"${isCleared ? " checked" : ""}><span>保存后清除已保存密钥</span></label>`
          : "";
        return `<div class="native-extension-field is-secret" data-native-field-label="${escape(title)}" data-field="${escape(path.join("."))}"><span class="native-secret-label-row"><label for="${id}">${escape(title)}</label><span class="native-secret-pill ${st.cls}" data-native-secret-pill="${index}">${escape(st.text)}</span></span><div class="native-secret-input-wrap"><input type="${revealed ? "text" : "password"}" ${attrs} value="${escape(draftVal)}" autocomplete="new-password" placeholder="${escape(placeholder)}" spellcheck="false"${isCleared ? " disabled" : ""}>${eyeBtn}</div>${clearRow}<small id="${id}-hint">${escape(notes)}</small></div>`;
      }
      let control;
      if (kind === "bool") control = `<input type="checkbox" ${attrs} ${resolved === true ? "checked" : ""}><span class="native-extension-switch-track" aria-hidden="true"></span>`;
      else if (Array.isArray(field.options)) control = `<select ${attrs}>${field.options.map((option, i) => `<option value="${i}" ${option === resolved ? "selected" : ""}>${escape(field.labels?.[i] || option)}</option>`).join("")}</select>`;
      else if (kind === "list") control = `<textarea ${attrs} rows="3" spellcheck="false">${escape(Array.isArray(resolved) ? resolved.join("\n") : "")}</textarea>`;
      else if (kind === "text") control = `<textarea ${attrs} rows="${String(resolved || "").length > 200 ? 5 : 3}">${escape(resolved || "")}</textarea>`;
      else if (["int", "float"].includes(kind)) {
        const bounds = field.slider || field;
        control = `<input type="number" ${attrs} value="${escape(resolved ?? "")}" step="${escape(bounds.step ?? (kind === "int" ? 1 : "any"))}"${Number.isFinite(bounds.min) ? ` min="${bounds.min}"` : ""}${Number.isFinite(bounds.max) ? ` max="${bounds.max}"` : ""}>`;
      } else control = `<input type="text" ${attrs} value="${escape(resolved || "")}" ${field.placeholder ? `placeholder="${escape(field.placeholder)}"` : ""} spellcheck="false">`;
      const notes = [hint, kind === "list" ? "每行一项；清空可移除所有条目。" : ""].filter(Boolean).join(" ");
      return `<div class="native-extension-field ${kind === "bool" ? "is-switch" : ""}" data-native-field-label="${escape(title)}" data-field="${escape(path.join("."))}"><label for="${id}">${escape(title)}</label>${kind === "bool" ? `<label class="native-extension-switch" for="${id}" aria-label="${escape(title)}">${control}</label>` : control}<small id="${id}-hint">${escape(notes)}</small></div>`;
    }
    isBackendConfigured(path) {
      return at(this.record?.settings, [...path.slice(0, -1), path.at(-1) + "_configured"]) === true;
    }
    secretHint(path) {
      const hint = at(this.record?.settings, [...path.slice(0, -1), path.at(-1) + "_hint"]);
      return typeof hint === "string" ? hint.trim() : "";
    }
    secretPillState(path, draftVal) {
      const pathKey = keyOf(path);
      const saved = this.isBackendConfigured(path);
      const hint = this.secretHint(path);
      if (saved && this.clearSecrets.has(pathKey)) {
        return { cls: "is-warn", text: "⚠ 保存后清除" };
      }
      if (String(draftVal || "").trim()) {
        return { cls: "is-pending", text: "● 待保存新密钥 · 点击保存生效" };
      }
      if (saved) {
        return { cls: "is-saved", text: hint ? `✓ 已保存 · ${hint}` : "✓ 已保存" };
      }
      return { cls: "is-empty", text: "未配置" };
    }
    syncSecretFieldUi(index, inputNode = null) {
      const item = this.fields[index];
      if (!item?.secret) return;
      const inputEl = inputNode || this.root.querySelector(`#${item.id}`);
      const pathKey = keyOf(item.path);
      const backendSaved = this.isBackendConfigured(item.path);
      const isCleared = backendSaved && this.clearSecrets.has(pathKey);
      const draftVal = isCleared ? "" : String(inputEl?.value ?? "");
      const hasDraft = draftVal.length > 0;
      if (!hasDraft && this.revealedSecrets.has(pathKey)) {
        this.revealedSecrets.delete(pathKey);
        if (inputEl && inputEl.type !== "password") inputEl.type = "password";
      }
      if (inputEl) inputEl.disabled = Boolean(this.busy || this.actionBusy || isCleared);
      const st = this.secretPillState(item.path, draftVal);
      const pill = this.root.querySelector(`[data-native-secret-pill="${index}"]`);
      if (pill) {
        pill.classList.remove("is-empty", "is-saved", "is-pending", "is-warn");
        pill.classList.add(st.cls);
        pill.textContent = st.text;
      }
      const eye = this.root.querySelector(`[data-native-secret-eye="${index}"]`);
      if (eye) {
        const shown = Boolean(this.revealedSecrets.has(pathKey) && hasDraft && !isCleared && !this.busy && !this.actionBusy);
        eye.hidden = !hasDraft || isCleared;
        eye.disabled = Boolean(this.busy || this.actionBusy || isCleared);
        const nextFlag = String(shown);
        if (eye.dataset.eyeShown !== nextFlag) {
          eye.dataset.eyeShown = nextFlag;
          eye.setAttribute("aria-pressed", nextFlag);
          eye.setAttribute("aria-label", shown ? "隐藏刚输入的密钥" : "显示刚输入的密钥");
          eye.title = shown ? "隐藏草稿" : "核对刚输入的密钥";
          eye.innerHTML = shown ? NATIVE_EYE_OFF_ICON : NATIVE_EYE_ICON;
        }
      }
    }
    isConfigured(path) {
      return this.isBackendConfigured(path);
    }
    deviceMarkup() {
      const mobile = ["location", "phone", "health"].includes(this.device);
      const camera = this.device === "camera";
      const management = camera || this.device === "mihome";
      const gateway = this.draft.mobile?.enabled === true;
      const links = [
        mobile ? `<button class="button small" type="button" data-go="manage" data-manage="mobile">手机端连接与配对</button>` : "",
        camera ? `<button class="button small" type="button" data-perception-focus="config-models:perception-detail-model-route" data-model-task-focus="screen.interpretation">视觉模型</button>` : "",
        `<button class="button small" type="button" data-perception-focus="config-screen:perception-detail-providers">设备与终端</button>`,
      ].join("");
      const sections = deviceSections[this.device].map(([icon, title, group, keys]) => {
        const path = group.split(".");
        const values = at(this.draft, path);
        const fields = this.templateField(path)?.items;
        if (!fields || !values) return "";
        if (camera && !values.enabled && !keys.includes("enabled")) return "";
        // 单项页允许离线预设上报规则。网关的开关、监听和配对只在连接页改动。
        const visibility = group === "mobile" ? {...values, enabled:true} : values;
        const content = keys.map(key => {
          let field = fields[key];
          if (!field) return "";
          if (Object.hasOwn(deviceHints, key)) field = {...field, hint:deviceHints[key]};
          if (key === "index") field = {...field, min:0, max:100000};
          if (key === "proactive_min_tier") field = {...field, description:"直接读取的最低陪伴档位",
            options:[1,2,3,4,5], labels:["1 · 克制","2 · 轻陪伴","3 · 稳定陪伴","4 · 亲密陪伴","5 · 持续在线"]};
          const control = this.field(key, field, values[key], [...path, key], group, visibility);
          if (camera && key === "index" && control) {
            return control + `<div class="device-camera-picker" data-camera-picker>${this.cameraPicker()}</div>`;
          }
          return control;
        }).join("");
        if (!content) return "";
        const screenLink = keys.includes("screen_upload_enabled")
          ? '<button type="button" class="button small" data-perception-focus="config-screen:perception-detail-screen">屏幕解读与观察设置</button>' : "";
        return `<section class="device-policy-block">
          <h4><i data-lucide="${icon}" aria-hidden="true"></i>${title}</h4>
          <div class="device-policy-fields">${content}${screenLink}</div>
        </section>`;
      }).join("");
      const notes = [];
      if (this.draft.enabled === false) notes.push("现实触及总开关已关闭，可在「设备与终端」中启用。");
      if (mobile && !gateway) notes.push("手机网关已关闭。可先保存规则，再到「手机端连接与配对」启用网关。");
      if (this.device === "health") notes.push("任一来源开启即可接收手机健康数据。两项同时开启时，取较长的有效期。");
      if (this.device === "mihome") {
        const disabled = this.draft.enabled === false || this.draft.mihome?.enabled === false;
        return `<div class="native-extension-panel device-policy-panel is-mihome">
          <details class="mihome-settings" ${disabled || this.dirty ? "open" : ""}>
            <summary><i data-lucide="settings-2" aria-hidden="true"></i>权限设置<span data-native-runtime></span><i data-lucide="chevron-down" aria-hidden="true"></i></summary>
            ${notes.map(note => `<p class="device-policy-note">${note}</p>`).join("")}
            <div class="device-policy-layout"><form data-native-form>${sections}${this.saveBar()}</form></div>
            <div class="device-policy-toolbar">${links}</div>
          </details>
          <div data-native-management></div>
        </div>`;
      }
      return `<div class="native-extension-panel device-policy-panel is-${this.device}">
        <header class="device-policy-toolbar"><strong>全局设置</strong><span data-native-runtime></span><div>${links}</div></header>
        ${notes.map(note => `<p class="device-policy-note">${note}</p>`).join("")}
        <div class="device-policy-layout">
          ${sections ? `<form data-native-form>${sections}${this.saveBar()}</form>` : ""}
          ${management ? '<div data-native-management></div>' : ""}
        </div></div>`;
    }
    cameraPicker() {
      const camera = this.record.management?.camera;
      const devices = Array.isArray(camera?.devices) ? camera.devices : [];
      const choices = devices.map(device => {
        const index = device.index ?? device.camera_index;
        if (!Number.isInteger(index) || index < 0 || index > 100000) return "";
        const title = [device.name || device.label || `摄像头 ${index}`, device.backend].filter(Boolean).join(" · ");
        return `<button type="button" class="button small" data-use-camera="${index}" aria-pressed="${index === this.draft.camera.index}">${escape(title)}</button>`;
      }).join("");
      return `<button type="button" class="button small" data-scan-camera>${camera?.devices_scanned_at ? "重新扫描" : "扫描摄像头"}</button>
        ${choices}${camera?.devices_error ? `<small role="status">${escape(camera.devices_error)}</small>` : ""}`;
    }
    saveBar() {
      return `<footer class="native-extension-savebar"><p role="status" aria-live="polite" data-native-notice></p><div>
        <button class="button small" type="button" data-native-reload>重新读取</button>
        <button class="button small primary" type="submit" data-native-save ${this.dirty ? "" : "disabled"}>${this.device ? "保存全局设置" : "保存并应用"}</button>
      </div></footer>`;
    }
    render() {
      this.management?.stop();
      this.stopMobileQrCountdown();
      this.fields = []; this.preparedSearch = null; this.instance = ++instance;
      if (this.device) {
        this.root.innerHTML = this.deviceMarkup();
        this.bindPanel();
        return;
      }
      this.groups = groupsFor(this.name, this.record.schema);
      if (this.onlyGroup) this.groups = this.groups.filter(group => group.id === this.onlyGroup);
      else if (this.name === "reality") this.groups = this.groups.filter(group => group.id !== "mobile");
      if (!this.groups.some(group => group.id === this.group)) this.group = this.groups[0]?.id || "";
      const controls = this.groups.map(group => {
        const content = group.fields.map(([key, field]) => {
          if (field.type === "object" && !conditionMet(field.condition, this.draft)) return "";
          if (field.type === "object" && this.onlyGroup === "mobile" && group.id === "mobile") {
            return this.mobileConfiguration(key, field, this.draft[key], group.id);
          }
          return field.type === "object"
            ? Object.entries(field.items || {}).map(([child, descriptor]) => this.field(child, descriptor, this.draft[key]?.[child], [key, child], group.id, this.draft[key])).join("")
            : this.field(key, field, this.draft[key], [key], group.id);
        }).join("");
        return `<section class="native-extension-group" data-native-group-panel="${escape(group.id)}" ${group.id !== this.group ? "hidden" : ""}><h3>${escape(group.title)}</h3>${group.hint ? `<p class="native-extension-hint">${escape(group.hint)}</p>` : ""}${content}</section>`;
      }).join("");
      const mobileOnly = this.onlyGroup === "mobile";
      const mobile = mobileOnly ? this.mobileConnectionMarkup() : null;
      const focusAudio = this.name === "reality" && !mobileOnly && audioFocusPending;
      if (focusAudio) audioFocusPending = false;
      if (focusAudio) this.managementState = {...(this.managementState || {}), audioOpen:true};
      const heading = mobileOnly ? ""
        : `<header class="native-extension-head"><div><span class="native-extension-kicker">V2 内置能力</span><h3>${escape(names[this.name])}</h3><p>${escape(descriptions[this.name])}</p></div><div data-native-runtime></div></header><div class="native-extension-lifecycle" data-native-lifecycle></div>`;
      const deviceLinks = this.name === "reality" && !mobileOnly
        ? `<div class="native-extension-device-links">
            ${this.record.schema.mobile ? `<button class="button small" type="button" data-go="manage" data-manage="mobile"><i data-lucide="smartphone" aria-hidden="true"></i>手机端连接</button>` : ""}
            <button class="button small" type="button" data-go="manage" data-manage="perception" data-perception-tab-target="config-screen:perception-detail-reality-access"><i data-lucide="shield-check" aria-hidden="true"></i>手机与摄像头授权</button>
          </div>` : "";
      const management = !mobileOnly && ["reality", "live"].includes(this.name)
        ? '<div data-native-management></div>' : "";
      const searchLabel = mobileOnly ? "查找手机端连接设置项" : `查找${names[this.name]}设置项`;
      const search = mobileOnly
        ? `<label class="native-extension-search is-mobile-search"><i data-lucide="search" aria-hidden="true"></i><input type="search" placeholder="查找设置项" aria-label="${escape(searchLabel)}" data-native-search value="${escape(this.query)}"><button type="button" class="mobile-search-clear" data-mobile-search-clear aria-label="清空搜索" ${this.query ? "" : "hidden"}><i data-lucide="x" aria-hidden="true"></i></button></label>`
        : `<label class="native-extension-search"><input type="search" placeholder="查找设置项" aria-label="${escape(searchLabel)}" data-native-search value="${escape(this.query)}"></label>`;
      const navigation = this.onlyGroup ? "" : `<nav class="native-extension-nav" aria-label="${escape(names[this.name])}设置分组">${this.groups.map(group => `<button type="button" data-native-group="${escape(group.id)}" aria-pressed="${group.id === this.group}">${escape(group.title)}</button>`).join("")}</nav>`;
      this.root.innerHTML = `<div class="native-extension-panel${mobileOnly ? " is-mobile-connection" : ""}">
        ${mobile?.overview || ""}${mobile?.devices || ""}${heading}${deviceLinks}${management}
        <form data-native-form>
          ${mobileOnly ? `<header class="mobile-config-heading"><div class="mobile-config-heading-copy"><h3>连接设置</h3></div>${search}</header><div class="mobile-search-top-matches" data-mobile-search-top-matches hidden></div>` : search}
          <div class="native-extension-workspace${this.onlyGroup ? " is-single" : ""}">${navigation}<div class="native-extension-settings">${controls}<p class="native-extension-no-results" hidden>没有匹配的设置项，换个关键词试试。</p></div></div>
          ${this.saveBar()}
        </form>${mobile?.reports || ""}</div>`;
      if (mobileOnly && this.mobileQr) this.startMobileQrCountdown();
      this.bindPanel(focusAudio);
    }
    bindPanel(focusAudio = false) {
      { const _n = [...(this.root?.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; if (_n.length) window.lucide?.createIcons({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
      const managementRoot = this.root.querySelector("[data-native-management]");
      this.management = managementRoot ? window.CompanionNativeExtensionManagement?.mount(managementRoot, {
        extensionId:this.name, record:this.record, instance:this.instance, device:this.device,
        isCurrent:() => this.current(),
        hasSettingsDraft:() => this.dirty,
        onRead:record => {
          this.record.management = record.management; this.record.runtime = record.runtime;
          this.updateStatus(); this.refreshCameraPicker();
        },
        onRecord:record => this.receiveManagement(record),
        onBusy:value => {
          this.actionBusy = value;
          this.setBusy(this.busy);
        },
        getState:() => this.managementState,
        onState:state => { this.managementState = state; },
        onUseHotkey:hotkey => this.useHotkey(hotkey),
      }) : null;
      if (focusAudio && managementRoot) {
        const audio = managementRoot.querySelector("[data-native-audio-details]");
        if (audio) {
          audio.open = true;
          setTimeout(() => audio.scrollIntoView?.({block:"center"}), 0);
        }
      }
      if (!this.device) this.filter();
      this.setBusy(this.busy);
      if (this.device) return;
      if (pendingFieldFocus && pendingFieldFocus.extensionId === this.name) {
        const expectedGroup = pendingFieldFocus.onlyGroup || "";
        const actualGroup = this.onlyGroup || "";
        if (expectedGroup === actualGroup) {
          const targetField = pendingFieldFocus.fieldPath;
          pendingFieldFocus = null;
          this.applyFieldFocus(targetField);
        }
      }
    }
    resolveConditionalParent(fieldPath) {
      const schema = this.record?.schema;
      if (!schema || typeof schema !== "object" || !fieldPath) return null;
      const parts = String(fieldPath).split(".").filter(Boolean);
      if (!parts.length) return null;
      let schemaCursor = schema;
      let valueCursor = this.draft || this.record?.settings || {};
      const prefix = [];
      let firstBlocker = null;
      let targetNode = null;
      for (let i = 0; i < parts.length; i += 1) {
        const part = parts[i];
        const node = schemaCursor?.[part];
        if (!node || typeof node !== "object") break;
        if (i === parts.length - 1) targetNode = node;
        if (!firstBlocker && node.condition && !conditionMet(node.condition, valueCursor)) {
          for (const [condKey, expected] of Object.entries(node.condition)) {
            if (valueCursor?.[condKey] !== expected) {
              const condNode = schemaCursor?.[condKey];
              firstBlocker = {
                parentPath: [...prefix, condKey].join("."),
                parentLabel: condNode ? label(condNode, condKey) : condKey,
                expected,
              };
              break;
            }
          }
        }
        if (node.type === "object" && node.items && typeof node.items === "object") {
          prefix.push(part);
          schemaCursor = node.items;
          valueCursor = valueCursor?.[part] || {};
        } else {
          break;
        }
      }
      if (!firstBlocker) return null;
      const leafKey = parts[parts.length - 1];
      return {
        ...firstBlocker,
        targetLabel: targetNode ? label(targetNode, leafKey) : leafKey,
      };
    }
    focusRowElement(row) {
      if (!row || !this.root) return false;
      const groupPanel = row.closest?.("[data-native-group-panel]");
      if (groupPanel?.dataset?.nativeGroupPanel) {
        this.group = groupPanel.dataset.nativeGroupPanel;
        this.root.querySelectorAll("[data-native-group]").forEach(btn => {
          btn.setAttribute("aria-pressed", String(btn.dataset.nativeGroup === this.group));
        });
        this.root.querySelectorAll("[data-native-group-panel]").forEach(panel => {
          panel.hidden = panel.dataset.nativeGroupPanel !== this.group;
        });
      }
      for (let parent = row.parentElement; parent; parent = parent.parentElement) {
        if (parent.tagName === "DETAILS") {
          parent.open = true;
          if (parent.dataset?.mobileConfigSection) this.mobileOpen.add(parent.dataset.mobileConfigSection);
        }
      }
      row.hidden = false;
      const focusable = row.querySelector?.("input, select, textarea, button");
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
        || ["low", "off"].includes(document.documentElement?.dataset?.motion);
      const timer = setTimeout(() => {
        row.scrollIntoView?.({behavior: reduced ? "instant" : "smooth", block: "center"});
        focusable?.focus?.({preventScroll: true});
        window.CompanionSearchHighlight?.(row);
      }, 40);
      timer?.unref?.();
      return true;
    }
    applyFieldFocus(fieldPath) {
      if (!fieldPath || !this.root) return false;
      if (this.query) {
        clearTimeout(this.searchTimer);
        this.searchTimer = null;
        this.query = "";
        const searchInput = this.root.querySelector("[data-native-search]");
        if (searchInput) searchInput.value = "";
        this.filter();
      }
      const queryRow = pathStr => {
        const safe = globalThis.CSS?.escape?.(pathStr) || String(pathStr).replace(/["\\]/g, "\\$&");
        return this.root.querySelector(`[data-field="${safe}"]`);
      };
      const row = queryRow(fieldPath);
      if (row) return this.focusRowElement(row);
      /* 条件字段在父开关关闭时未渲染：回溯条件链，定位到依赖开关并给出明确引导提示。 */
      let cursor = fieldPath;
      let targetLabel = "";
      let blocker = null;
      for (let depth = 0; depth < 6; depth += 1) {
        const resolved = this.resolveConditionalParent(cursor);
        if (!resolved?.parentPath || resolved.parentPath === cursor) break;
        if (!targetLabel) targetLabel = resolved.targetLabel;
        blocker = resolved;
        const parentRow = queryRow(resolved.parentPath);
        if (parentRow) {
          this.focusRowElement(parentRow);
          const hint = `请先开启「${resolved.parentLabel}」后即可编辑「${targetLabel || fieldPath}」。`;
          this.notice(hint);
          window.CompanionToast?.(hint);
          return true;
        }
        cursor = resolved.parentPath;
      }
      if (blocker) {
        const hint = `请先开启「${blocker.parentLabel}」后即可编辑「${targetLabel || fieldPath}」。`;
        this.notice(hint);
        window.CompanionToast?.(hint);
        return true;
      }
      return false;
    }
    mobileConfiguration(key, field, value, parent) {
      const groups = mobileSettingGroups(field);
      return `<div class="mobile-config-sections">${groups.map(group => {
        const collapsibleId = `native-ext.mobile.${group.id}`;
        const open = this.mobileOpen.has(group.id) || window.CompanionCollapsibleState?.isOpen?.(collapsibleId, false);
        const rendered = group.fields.map(([child, descriptor]) =>
          this.field(child, descriptor, value?.[child], [key, child], parent, value)).filter(Boolean);
        /* 整组字段都被 condition 隐藏时连折叠壳一起收起来，免得留下空分组。 */
        if (!rendered.length) return "";
        return `<details class="mobile-config-section" data-collapsible-id="${escape(collapsibleId)}" data-mobile-config-section="${escape(group.id)}"${open ? " open" : ""}>`
          + `<summary><span class="mobile-config-summary-copy"><strong>${escape(group.title)}</strong><small>${escape(group.summary)}</small></span>`
          + `<span class="mobile-config-summary-meta"><span class="mobile-config-count">${rendered.length} 项</span><span class="mobile-config-chevron" aria-hidden="true"></span></span></summary>`
          + `<div class="mobile-config-section-body">${rendered.join("")}</div></details>`;
      }).join("")}</div>`;
    }
    mobileConnectionMarkup() {
      const mobile = this.record?.settings?.mobile || {};
      const runtimeMobile = this.record?.management?.configuration?.mobile || {};
      const statusMobile = {...mobile, ...runtimeMobile};
      const allowedUser = String(runtimeMobile.allowed_user_id || mobile.allowed_user_id || "").trim();
      const coreUser = String(runtimeMobile.core_user_id || "").trim();
      const coreTarget = Boolean(allowedUser && coreUser && allowedUser === coreUser);
      const observation = (this.record?.management?.mobile_observations || [])
        .find(row => String(row?.user_id || "") === allowedUser) || {};
      const connections = Array.isArray(observation.connections) ? observation.connections : [];
      const latestConnection = [...connections].sort((a, b) => Number(b?.last_seen_at || 0) - Number(a?.last_seen_at || 0))[0];
      const formatTime = value => {
        const timestamp = Number(value);
        if (!Number.isFinite(timestamp) || timestamp <= 0) return "尚无记录";
        try { return new Intl.DateTimeFormat("zh-CN", {month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit"}).format(new Date(timestamp * 1000)); }
        catch (_) { return "时间不可用"; }
      };
      const host = String(statusMobile.host || "").trim();
      const port = Number(statusMobile.port || 6322);
      const configured = statusMobile.pairing_token_configured === true;
      const running = statusMobile.running === true;
      const bound = Number(statusMobile.bound_port || port);
      const activeSessions = Math.max(0, Number(statusMobile.active_sessions) || 0);
      const netInfo = resolveMobileGatewayNetworkInfo(statusMobile, bound);
      if (!this.mobileQrUrlTouched || !this.mobileQrBaseUrl) {
        if (netInfo.defaultUrl && !this.mobileQrUrlTouched) this.mobileQrBaseUrl = netInfo.defaultUrl;
      }
      const qrBaseUrl = String(this.mobileQrBaseUrl || netInfo.defaultUrl || "").trim();
      const address = netInfo.configuredPublicUrl
        || (host && host !== "0.0.0.0" ? `http://${host}:${bound}` : netInfo.defaultUrl || "填写电脑内网或组网地址");
      const canPinDetectedAddress = Boolean(netInfo.isAutoDetected && netInfo.defaultUrl);
      const state = !statusMobile.enabled ? ["未启用", "idle"] : !configured ? ["缺少配对令牌", "error"]
        : !running ? ["等待启动", "pending"]
        : latestConnection ? [latestConnection.online ? "手机已配对" : "手机已配对 · 暂无心跳", latestConnection.online ? "ready" : "pending"]
        : activeSessions ? ["会话未匹配当前对象", "error"] : ["等待手机配对", "pending"];
      const issued = this.mobileTokenNotice && typeof this.mobileTokenNotice === "object" ? this.mobileTokenNotice : null;
      const notice = issued ? (issued.running ? "网关已启动。请复制令牌，在手机端完成配对。" : "令牌已保存，网关启动失败。请检查端口占用和模块状态。")
        : !configured ? "生成令牌会同时启用手机网关。"
          : !running ? "网关尚未运行。"
            : latestConnection ? "已启用扫码配对与 30 天续签。轮换令牌后，已配对手机需要重新扫码。"
              : activeSessions ? "存在活动会话，请核对手机与插件使用的私聊账号。"
                : "等待手机配对。健康检查成功只代表网关在线。";
      const token = issued?.token ? `<div class="mobile-pairing-token"><input type="text" readonly aria-label="本次生成的手机配对令牌" value="${escape(issued.token)}"><button class="button small" type="button" data-mobile-copy-token><i data-lucide="copy" aria-hidden="true"></i>复制令牌</button></div>` : "";
      const action = configured
        ? `<button class="button small" type="button" data-mobile-token-action="rotate"><i data-lucide="refresh-cw" aria-hidden="true"></i>轮换配对令牌</button>`
        : `<button class="button small primary" type="button" data-mobile-token-action="generate"><i data-lucide="key-round" aria-hidden="true"></i>生成并启用网关</button>`;
      const recentItems = [];
      const device = observation.device || {};
      if (device.available) {
        const appState = ({foreground:"前台运行", background:"后台运行", unknown:"状态未知"})[device.app_state] || "状态未知";
        const battery = device.battery_percent == null ? "" : ` · 电量 ${Math.round(Number(device.battery_percent))}%${device.charging ? " · 充电中" : ""}`;
        recentItems.push({title:"设备状态", body:`${device.device_name || "Android 设备"} · ${appState}${battery}`, time:device.last_report_at || device.captured_at});
      }
      const location = observation.location || {};
      if (location.available) recentItems.push({title:"最近位置", body:location.area || "已收到地点上报", time:location.captured_at});
      const activity = observation.activity || {};
      if (activity.available) {
        const music = activity.music?.playing ? ` · 正在播放${activity.music.source ? ` ${activity.music.source}` : "音乐"}` : "";
        recentItems.push({title:"前台活动", body:`${activity.display_title || activity.app_label || "正在使用手机"}${music}`, time:activity.last_report_at || activity.captured_at});
      }
      const telemetry = observation.telemetry || {};
      if (telemetry.available) recentItems.push({title:"健康摘要", body:telemetry.summary || "已收到健康数据", time:telemetry.received_at || telemetry.captured_at});
      recentItems.sort((a, b) => Number(b.time || 0) - Number(a.time || 0));
      const recentMarkup = recentItems.length ? `<ul class="mobile-recent-list">${recentItems.map(item => `<li><div><strong>${escape(item.title)}</strong><p>${escape(item.body)}</p></div><time>${escape(formatTime(item.time))}</time></li>`).join("")}</ul>`
        : `<p class="mobile-recent-empty">尚未收到这台手机的近期上报。</p>`;
      const targetLabel = allowedUser ? `${coreTarget ? "核心管理员" : "指定用户"} · ${allowedUser}`
        : coreUser ? `核心管理员 · ${coreUser}` : "尚未确认核心管理员私聊";
      const pairedDevice = latestConnection
        ? `${latestConnection.device_name || "Android 设备"} · ${latestConnection.online ? "在线" : "最近已离线"}`
        : activeSessions ? "检测到活动会话，但未匹配当前连接对象" : "尚无有效手机配对";
      const lastSeen = latestConnection ? formatTime(latestConnection.last_seen_at) : "尚无心跳";
      const healthAddress = address === "填写电脑内网或组网地址" ? "等待配置 /health 地址" : `${address.replace(/\/+$/, "")}/health`;
      const statusFeedbackParts = [];
      if (this.mobileQuickPinNotice) statusFeedbackParts.push(this.mobileQuickPinNotice);
      if (statusMobile.state_disk_protected === true) {
        statusFeedbackParts.push("检测到历史或高版本配对状态文件，已自动保护磁盘数据未做清除。");
      }
      const addressPinMarkup = canPinDetectedAddress
        ? `<div class="mobile-address-inline-meta"><span class="mobile-auto-badge">自动探测</span><button class="mobile-pin-url-btn" type="button" data-mobile-pin-url="${escape(netInfo.defaultUrl)}">设为固定外部地址</button></div>`
        : "";
      const qrWarning = evaluateMobileQrUrlWarning(qrBaseUrl, bound);
      const qrUrlParsed = parseMobileGatewayUrl(qrBaseUrl);
      const canPinQrUrl = Boolean(qrUrlParsed.ok && !qrWarning?.block && qrUrlParsed.normalized !== netInfo.configuredPublicUrl);
      const nowMs = Date.now();
      const qrActive = Boolean(this.mobileQr && this.mobileQr.qr_uri);
      const qrRemainingSec = qrActive ? Math.max(0, Math.ceil((Number(this.mobileQr.expiresAtMs || 0) - nowMs) / 1000)) : 0;
      const qrTotalSec = qrActive ? Math.max(1, Number(this.mobileQr.expires_in) || 120) : 120;
      const qrExpired = qrActive && qrRemainingSec <= 0;
      const qrPercent = qrActive ? Math.max(0, Math.min(100, Math.round((qrRemainingSec / qrTotalSec) * 100))) : 0;
      let qrSvgMarkup = "";
      if (qrActive) {
        try {
          qrSvgMarkup = window.CompanionLocalQr?.renderSvg?.(this.mobileQr.qr_uri, {ariaLabel:"手机扫码配对二维码"}) || "";
        } catch (_) { qrSvgMarkup = ""; }
        if (!qrSvgMarkup && typeof this.mobileQr.qr_data_uri === "string" && this.mobileQr.qr_data_uri.startsWith("data:image/")) {
          qrSvgMarkup = `<img class="mobile-qr-svg" src="${escape(this.mobileQr.qr_data_uri)}" alt="手机扫码配对二维码" width="220" height="220">`;
        }
      }
      const qrChipsMarkup = netInfo.suggestions.length
        ? `<div class="mobile-qr-chips" role="group" aria-label="快速切换手机访问地址">${netInfo.suggestions.map(item => {
            const active = !this.mobileQrCustomMode && qrBaseUrl.replace(/\/+$/, "") === item.url;
            return `<button class="mobile-qr-chip${active ? " is-active" : ""}" type="button" data-mobile-qr-chip-url="${escape(item.url)}" title="${escape(item.url)}"><span>${escape(mobileQrChipCaption(item))}</span><small>${escape(item.ip || item.url.replace(/^https?:\/\//, ""))}</small></button>`;
          }).join("")}<button class="mobile-qr-chip${this.mobileQrCustomMode ? " is-active" : ""}" type="button" data-mobile-qr-chip-custom><span>自定义</span></button></div>`
        : "";
      const qrStageMarkup = qrActive
        ? `<div class="mobile-qr-stage${qrExpired ? " is-expired" : ""}${this.mobileQrMasked ? " is-masked" : ""}" data-mobile-qr-stage>
            <div class="mobile-qr-code-frame">
              ${qrSvgMarkup || `<p class="mobile-qr-fallback">二维码渲染组件暂不可用，请点击「复制配对链接」。</p>`}
              ${qrExpired ? `<div class="mobile-qr-overlay"><strong>二维码已过期</strong><span>一次性配对码已失效，请重新生成</span></div>`
                : this.mobileQrMasked ? `<button class="mobile-qr-overlay is-mask-overlay" type="button" data-mobile-qr-mask-toggle><strong>防截屏遮罩已开启</strong><span>点击临时显示二维码</span></button>` : ""}
            </div>
            <div class="mobile-qr-meta">
              <div class="mobile-qr-countdown-row">
                <span data-mobile-qr-countdown-label>${qrExpired ? "已过期（一次性有效）" : `剩余 ${qrRemainingSec} 秒 · 扫一次即作废`}</span>
                <span class="mobile-qr-target-host is-mono">${escape(this.mobileQr.base_url || qrBaseUrl)}</span>
              </div>
              <div class="mobile-qr-progress"><span data-mobile-qr-countdown-bar style="width:${qrPercent}%"></span></div>
              <div class="mobile-qr-stage-actions">
                <button class="button small" type="button" data-mobile-qr-mask-toggle aria-pressed="${this.mobileQrMasked ? "true" : "false"}" ${qrExpired ? "disabled" : ""}><i data-lucide="${this.mobileQrMasked ? "eye" : "eye-off"}" aria-hidden="true"></i>${this.mobileQrMasked ? "显示二维码" : "防截屏遮罩"}</button>
                <button class="button small" type="button" data-mobile-copy-qr-uri ${qrExpired ? "disabled" : ""}><i data-lucide="copy" aria-hidden="true"></i>复制配对链接</button>
              </div>
            </div>
          </div>`
        : "";
      const qrSectionMarkup = `<div class="mobile-qr-section" data-mobile-qr-section id="mobileQrPairingTitle">
        ${qrChipsMarkup}
        <div class="mobile-qr-url-row">
          <input type="text" class="mobile-qr-url-input" data-mobile-qr-url value="${escape(qrBaseUrl)}" placeholder="http://100.x.x.x:${escape(String(bound))} 或局域网 IP" aria-label="手机扫码访问地址" spellcheck="false">
          <button class="button small mobile-qr-pin-inline" type="button" data-mobile-pin-url="${escape(qrUrlParsed.ok ? qrUrlParsed.normalized : "")}" ${canPinQrUrl ? "" : "hidden"}>设为固定地址</button>
        </div>
        <p class="mobile-qr-warning${qrWarning ? ` is-${qrWarning.level}` : ""}" data-mobile-qr-warning-box role="status" ${qrWarning ? "" : "hidden"}>${escape(qrWarning?.text || "")}</p>
        <div class="mobile-gateway-actions">
          <button class="button small primary" type="button" data-mobile-qr-generate ${(!running || qrWarning?.block) ? "disabled" : ""}><i data-lucide="qr-code" aria-hidden="true"></i>${qrActive ? "重新生成二维码" : "生成配对二维码"}</button>
        </div>
        <p class="mobile-qr-notice" data-mobile-qr-notice role="status">${escape(this.mobileQrNotice || "")}</p>
        ${qrStageMarkup}
      </div>`;
      const rightCardMarkup = configured
        ? `<section class="mobile-pairing-card is-qr-first" aria-labelledby="mobilePairingTitle">
            <header class="mobile-pairing-head">
              <h3 id="mobilePairingTitle">手机扫码配对</h3>
              <span class="mobile-pairing-chip is-ready">${running ? "扫码就绪 · 30天续签" : "已配置"}</span>
            </header>
            <p class="mobile-pairing-desc" data-mobile-token-result role="status">${escape(notice)}</p>
            ${qrSectionMarkup}
            <details class="mobile-manual-token-fold" data-mobile-manual-token data-collapsible-id="native-ext.mobile-manual-token" ${(issued?.token || window.CompanionCollapsibleState?.isOpen?.("native-ext.mobile-manual-token", false)) ? "open" : ""}>
              <summary><span>手动配对令牌与轮换</span><small>${issued?.token ? "已生成明文令牌" : "低频备用"}</small></summary>
              <div class="mobile-manual-token-body">
                ${token}
                <div class="mobile-gateway-actions">${action}</div>
                <p class="mobile-manual-token-hint">轮换主配对令牌会立即吊销旧二维码与全部已连接设备；重启 AstrBot 不会丢失正常配对。</p>
              </div>
            </details>
            <div class="mobile-gateway-lifecycle" data-native-lifecycle></div>
          </section>`
        : `<section class="mobile-pairing-card" aria-labelledby="mobilePairingTitle">
            <header class="mobile-pairing-head">
              <h3 id="mobilePairingTitle">配对令牌</h3>
              <span class="mobile-pairing-chip ">待生成</span>
            </header>
            <p class="mobile-pairing-desc" data-mobile-token-result role="status">${escape(notice)}</p>
            ${token}
            <div class="mobile-gateway-actions">${action}</div>
            <div class="mobile-gateway-lifecycle" data-native-lifecycle></div>
          </section>`;
      const rawDevices = Array.isArray(statusMobile.devices) && statusMobile.devices.length
        ? statusMobile.devices
        : connections.map(conn => ({
            device_id: conn.device_id || "",
            device_name: conn.device_name || "Android 设备",
            user_id: allowedUser,
            online: conn.online === true,
            last_seen_at: conn.last_seen_at,
            active_refresh_tokens: 0,
            refresh_expires_at: 0,
            pending_host_validation: false,
          }));
      const devicesListMarkup = rawDevices.length
        ? `<ul class="mobile-devices-list">${rawDevices.map(item => {
            const platformBadge = mobilePlatformLabel(item.platform);
            const fallbackName = platformBadge ? `${platformBadge} 设备` : "移动端设备";
            const devName = String(item.device_name || fallbackName).trim() || fallbackName;
            const devId = String(item.device_id || "").trim();
            const isOnline = item.online === true;
            const isPending = item.pending_host_validation === true;
            const badgeText = isPending ? "等待宿主确认" : isOnline ? "在线" : "已离线";
            const badgeTone = isPending ? "pending" : isOnline ? "ready" : "idle";
            const refreshText = formatRefreshRemaining(item.refresh_expires_at);
            const metaParts = [
              `最近心跳：${formatTime(item.last_seen_at)}`,
              refreshText || ((item.has_refresh_token === true || Number(item.active_refresh_tokens) > 0) ? "30天刷新令牌有效" : ""),
              item.user_id ? `绑定对象：${item.user_id}` : "",
            ].filter(Boolean);
            return `<li class="mobile-device-row">
              <div class="mobile-device-main">
                <div class="mobile-device-title-row">
                  <strong>${escape(devName)}</strong>
                  ${platformBadge ? `<span class="mobile-scope-pill">${escape(platformBadge)}</span>` : ""}
                  <span class="native-extension-status ${badgeTone}">${escape(badgeText)}</span>
                </div>
                <p class="mobile-device-meta">${escape(metaParts.join(" · "))}</p>
              </div>
              ${devId ? `<button class="button small" type="button" data-mobile-revoke-device="${escape(devId)}" data-mobile-revoke-name="${escape(devName)}">吊销设备</button>` : ""}
            </li>`;
          }).join("")}</ul>`
        : `<p class="mobile-recent-empty">${configured ? "还没有已配对的手机设备。点击上方「生成配对二维码」用手机扫一扫，即可自动绑定并享受 30 天无感续签。" : "启用移动网关并生成配对令牌后，即可在此管理已配对的手机设备与 30 天刷新会话。"}</p>`;
      const devices = `<section class="mobile-devices-card" data-mobile-devices-section aria-labelledby="mobilePairedDevicesTitle">
        <header class="mobile-devices-head">
          <div class="mobile-gateway-head-main">
            <h3 id="mobilePairedDevicesTitle">已连接设备</h3>
            <span class="mobile-config-count">${rawDevices.length} 台</span>
            <span class="mobile-scope-pill">重启不掉配对 · 30天续签</span>
          </div>
        </header>
        <p class="mobile-devices-feedback" role="status" data-mobile-device-notice>${escape(this.mobileDeviceNotice || "")}</p>
        ${devicesListMarkup}
      </section>`;
      const overview = `<div class="mobile-connection-overview">
        <section class="mobile-gateway-card" aria-labelledby="mobileGatewayTitle">
          <header class="mobile-gateway-head">
            <div class="mobile-gateway-head-main">
              <h3 id="mobileGatewayTitle">连接状态</h3>
              <span class="mobile-scope-pill">全局</span>
              <span class="native-extension-status ${state[1]}">${escape(state[0])}</span>
            </div>
            <button class="button small" type="button" data-mobile-refresh><i data-lucide="refresh-cw" aria-hidden="true"></i>刷新状态</button>
          </header>
          <p class="mobile-gateway-feedback" role="status" data-mobile-status-notice>${escape(statusFeedbackParts.join(" "))}</p>
          <dl class="mobile-gateway-facts mobile-gateway-status">
            <div class="mobile-gateway-tile is-wide"><dt>连接地址</dt><dd class="is-mono"><span class="mobile-address-value">${escape(address)}</span>${addressPinMarkup}</dd></div>
            <div class="mobile-gateway-tile"><dt>监听端口</dt><dd class="is-mono">${escape(String(bound))}</dd></div>
            <div class="mobile-gateway-tile"><dt>默认连接对象</dt><dd>${escape(targetLabel)}</dd></div>
            <div class="mobile-gateway-tile"><dt>已配对终端</dt><dd>${escape(pairedDevice)}</dd></div>
            <div class="mobile-gateway-tile"><dt>最近心跳</dt><dd>${escape(lastSeen)}</dd></div>
            <div class="mobile-gateway-tile is-full mobile-gateway-address"><dt>健康检查</dt><dd class="is-mono">${escape(healthAddress)}</dd></div>
          </dl>
        </section>
        ${rightCardMarkup}
      </div>`;
      const reports = `<section class="mobile-recent-card" aria-labelledby="mobileRecentTitle"><header class="mobile-recent-head"><h3 id="mobileRecentTitle">最近上报</h3>${recentItems.length ? `<span class="mobile-config-count">${recentItems.length} 项</span>` : ""}</header>${recentMarkup}</section>`;
      return {overview, devices, reports};
    }
    async refreshMobileStatus(button) {
      if (this.busy || this.actionBusy || !this.record) return;
      const ticket = this.ticket;
      const restoreFocus = document.activeElement === button;
      this.actionBusy = true; this.updateDirty();
      if (button) button.disabled = true;
      const feedback = report => {
        const node = this.root.querySelector("[data-mobile-status-notice]");
        if (node) node.textContent = report;
      };
      feedback("正在读取…");
      try {
        const result = await fetchExtensions({force: true});
        if (!this.current(ticket)) return;
        const record = result?.extensions?.[this.name];
        if (!validRecord(record)) throw {code:"native_settings_unavailable"};
        const edits = this.changes(this.collect());
        this.record = record;
        this.draft = merge(clone(record.settings), edits);
        this.render();
        feedback("状态已刷新。");
        if (restoreFocus && document.activeElement === document.body) this.root.querySelector("[data-mobile-refresh]")?.focus();
      } catch (error) {
        if (this.current(ticket)) {
          feedback(error.field ? error.message : errorText(error));
          error.field?.focus();
        }
      } finally {
        if (this.current(ticket)) {
          this.actionBusy = false;
          this.updateStatus(); this.updateDirty();
          if (button) button.disabled = false;
        }
      }
    }
    refreshCameraPicker() {
      const picker = this.root.querySelector("[data-camera-picker]");
      if (picker) picker.innerHTML = this.cameraPicker();
      this.syncCameraChoice();
    }
    syncCameraChoice() {
      const input = this.root.querySelector('[data-field="camera.index"] input');
      if (!input) return;
      this.root.querySelectorAll("[data-use-camera]").forEach(button => {
        button.setAttribute("aria-pressed", String(input.value === button.dataset.useCamera));
        button.disabled = this.busy || this.actionBusy;
      });
    }
    shareRealityRecord(record) {
      if (this.name !== "reality") return;
      const {settings, schema, revision, runtime, management} = record;
      for (const panel of sessions.values()) {
        if (panel === this || panel.name !== this.name || !panel.current() || !panel.record || panel.busy || panel.actionBusy) continue;
        if (panel.record.revision === revision) {
          if (management) {
            panel.record = {...panel.record, management, runtime};
            panel.management?.update(panel.record);
            panel.refreshCameraPicker();
          }
          continue;
        }
        // A sibling may have edited a different slice of this revision.
        let edits = {};
        if (panel.dirty) {
          try {
            edits = panel.changes(panel.collect());
            if (conflictingFields(edits, panel.record.settings, settings)) {
              panel.notice("其他页面修改了相同的设置，请重新读取后核对。", true);
              continue;
            }
          } catch (_) {
            panel.notice("其他页面已更新设置，请核对输入后重新读取。", true);
            continue;
          }
        }
        panel.record = {settings, schema, revision, runtime, management};
        panel.draft = merge(clone(settings), edits);
        panel.render();
        if (panel.dirty) panel.notice("已同步其他设置，当前修改尚未保存。");
      }
    }
    receiveManagement(record) {
      invalidateExtensionsCache();
      if (!validRecord(record)) return;
      this.shareRealityRecord(record);
      this.options.onApplied?.(this.name);
      const changed = JSON.stringify(this.record.settings) !== JSON.stringify(record.settings);
      let edits = {};
      try { edits = this.changes(this.collect()); } catch (_) {}
      this.record = record;
      if (changed) {
        this.draft = merge(clone(record.settings), edits); this.actionBusy = false;
        this.render();
        if (this.device === "mihome") this.management?.notice("设备设置已保存。");
        else this.notice("管理操作已完成，未保存的设置修改已保留。");
      } else { this.refreshCameraPicker(); this.updateStatus(); this.updateDirty(); }
    }
    useHotkey(hotkey) {
      const id = hotkey?.hotkeyID || hotkey?.hotkey_id || hotkey?.id;
      if (!id || !this.record.schema.l2d_hotkeys) return;
      try { this.draft = this.collect(); }
      catch (error) { this.notice(error.message, true); error.field?.focus(); return; }
      const field = this.record.schema.l2d_hotkeys, template = Object.keys(field.templates)[0];
      const rows = this.draft.l2d_hotkeys || [];
      if (!rows.some(row => row.hotkey_id === id)) rows.push({...defaults(field.templates[template].items),
        __template_key:template, name:hotkey.name || "表情", tag:hotkey.name || "表情", hotkey_id:id});
      this.draft.l2d_hotkeys = rows; this.group = "l2d"; this.query = "";
      this.render(); this.notice("热键已填入表情配置，保存后生效。");
    }
    updateStatus() {
      const product = window.CompanionProduct;
      const extension = product.extension?.(this.name) || product.capability?.(this.name)
        || product.provider?.(this.name);
      const [text, tone] = runtimeCopy(this.record, extension);
      const status = this.root.querySelector("[data-native-runtime]");
      if (status) status.innerHTML = `<span class="native-extension-status ${tone}">${escape(text)}</span>`;
      const lifecycle = this.root.querySelector("[data-native-lifecycle]");
      if (!lifecycle) return;
      const assembled = extension?.assembled === true && extension.desired_state !== "discarded";
      const paused = extension?.desired_state === "paused";
      const command = (action, caption) => `<button class="button small" type="button" data-native-lifecycle-action="${action}" ${this.busy || this.actionBusy ? "disabled" : ""}>${caption}</button>`;
      const buttons = extension?.owner === "companion_v2" ? (assembled
        ? (paused ? command("resume", "启用模块") : command("pause", "暂停模块")) + (extension.update_available ? command("update", "应用内置更新") : "")
        : command("assemble", "启用模块")) : "";
      const note = this.record.runtime?.state === "failed"
        ? "启动失败，请检查连接配置后重新启用模块。"
        : paused ? "模块已暂停，可继续编辑设置；保存后保持暂停。" : "模块启停作用于整个能力；下方开关控制各项功能。";
      lifecycle.innerHTML = `<p>${escape(note)}</p><div>${buttons}</div>`;
      if (this.record.runtime?.state === "starting" && !this.statusTimer && (this.statusReads || 0) < 20) {
        const ticket = this.ticket;
        this.statusTimer = setTimeout(async () => {
          this.statusTimer = null;
          this.statusReads = (this.statusReads || 0) + 1;
          try {
            const result = await window.CompanionProduct.request("GET", "extensions");
            if (!this.current(ticket)) return;
            const record = result?.extensions?.[this.name];
            if (!validRecord(record)) return;
            this.record.runtime = record.runtime;
            if (record.management) this.record.management = record.management;
            if (record.runtime?.state === "failed") this.notice("模块启动失败，请检查连接设置。", true);
            if (record.runtime?.state !== "starting") {
              try { await window.CompanionProduct.refreshIntegrations?.(); } catch (_) {}
            }
            if (this.current(ticket)) this.updateStatus();
          } catch (_) {
            if (this.current(ticket)) this.notice("运行状态暂时读取不到，可点击重新读取。", true);
          }
        }, 1500);
      } else if (this.record.runtime?.state !== "starting") {
        clearTimeout(this.statusTimer); this.statusTimer = null;
      }
    }
    collect() {
      const value = clone(this.draft);
      for (const item of this.fields) {
        const node = this.root.querySelector(`#${item.id}`);
        if (!node) continue;
        let result;
        if (item.secret) {
          const pathKey = keyOf(item.path);
          result = this.clearSecrets.has(pathKey) ? "" : node.value;
          put(value, item.path, result);
          continue;
        }
        if (item.field.type === "bool") result = node.checked;
        else if (Array.isArray(item.field.options)) result = item.field.options[Number(node.value)];
        else if (["int", "float"].includes(item.field.type)) {
          result = node.value.trim() === "" ? NaN : Number(node.value);
          if (!Number.isFinite(result) || item.field.type === "int" && !Number.isInteger(result)) {
            const error = new Error(`${label(item.field, item.key)}需要填写${item.field.type === "int" ? "整数" : "数字"}。`);
            error.field = node; throw error;
          }
        } else if (item.field.type === "list") {
          const lines = node.value.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
          result = lines.map(line => {
            const existing = Array.isArray(item.original) ? item.original.find(entry => String(entry) === line) : undefined;
            return existing !== undefined ? existing : line;
          });
        }
        else result = node.value;
        put(value, item.path, result);
      }
      return value;
    }
    changes(value) {
      const diff = (schema, current, original, prefix = []) => {
        const result = {};
        for (const [key, field] of Object.entries(schema)) {
          const path = [...prefix, key];
          if (field.type === "object") {
            const nested = diff(field.items || {}, current?.[key], original?.[key], path);
            if (Object.keys(nested).length) result[key] = nested;
          } else if (secret(key)) {
            const currentVal = typeof current?.[key] === "string" ? current[key] : "";
            if (currentVal.trim()) result[key] = currentVal;
            else if (this.clearSecrets.has(keyOf(path)) && this.isBackendConfigured(path)) {
              result["clear_" + key] = true;
            }
          } else {
            const fallback = field.default ?? ({bool:false, int:0, float:0, list:[], template_list:[]}[field.type] ?? "");
            const originalValue = original?.[key] ?? clone(fallback), currentValue = current?.[key] ?? clone(fallback);
            if (JSON.stringify(currentValue) !== JSON.stringify(originalValue)) result[key] = currentValue;
          }
        }
        return result;
      };
      return diff(this.record.schema, value, this.record.settings);
    }
    updateDirty() {
      if (!this.record) return;
      try { this.dirty = Object.keys(this.changes(this.collect())).length > 0; }
      catch (_) { this.dirty = true; }
      if (this.device === "camera") {
        this.syncCameraChoice();
        this.management?.updateButtons();
      }
      const save = this.root.querySelector("[data-native-save]");
      if (save) save.disabled = this.busy || this.actionBusy || !this.dirty;
      const reload = this.root.querySelector("[data-native-reload]");
      if (reload) { reload.disabled = this.busy || this.actionBusy; reload.textContent = this.dirty ? "放弃修改并重读" : "重新读取"; }
    }
    notice(message, failed = false) {
      const node = this.root.querySelector("[data-native-notice]");
      if (node) { node.textContent = message; node.classList.toggle("is-error", failed); }
    }
    setBusy(value) {
      this.busy = value;
      const blocked = value || Boolean(this.actionBusy);
      this.root.querySelectorAll("[data-native-field], [data-native-secret-clear], [data-native-secret-eye], [data-native-add], [data-native-remove], [data-scan-camera]").forEach(node => { node.disabled = blocked; });
      if (!blocked) {
        for (let idx = 0; idx < this.fields.length; idx++) {
          if (this.fields[idx]?.secret) this.syncSecretFieldUi(idx);
        }
      }
      this.root.setAttribute("aria-busy", String(blocked));
      this.management?.setBlocked(value);
      this.updateStatus(); this.updateDirty();
    }
    async save() {
      if (this.busy || this.actionBusy || !this.record || !this.current()) return;
      let updates;
      try { updates = this.changes(this.collect()); }
      catch (error) { this.notice(error.message, true); error.field?.focus(); return; }
      if (!Object.keys(updates).length) { this.notice("设置没有变化。"); return; }
      const ticket = this.ticket;
      this.statusReads = 0;
      this.setBusy(true); this.notice("正在保存并应用…");
      try {
        let record = await window.CompanionProduct.request("POST", "extensions/configure", {
          extension_id:this.name, updates, revision:this.record.revision,
        }, {timeoutMs:60000});
        invalidateExtensionsCache();
        if (!validRecord(record)) throw {code:"invalid_response"};
        // configure 返回配置回执，摄像头授权与米家目录来自独立管理快照。
        if (this.name === "reality" && !record.management) {
          try {
            const latest = (await fetchExtensions())?.extensions?.reality;
            if (validRecord(latest)) record = latest;
          } catch (_) { /* 保存已成功，管理区可独立重读。 */ }
        }
        if (!this.current(ticket)) return;
        this.shareRealityRecord(record);
        this.record = {...record}; this.draft = clone(record.settings); this.dirty = false;
        this.clearSecrets.clear(); this.revealedSecrets.clear();
        this.render();
        this.notice(record.runtime?.state === "failed" ? "设置已保存，模块启动失败，请检查连接设置。" : "设置已保存并应用。", record.runtime?.state === "failed");
        this.options.onApplied?.(this.name);
        try { await window.CompanionProduct.refreshIntegrations?.(); } catch (_) {}
        if (this.current(ticket)) this.updateStatus();
      } catch (error) { if (this.current(ticket)) this.notice(errorText(error), true); }
      finally { if (this.current(ticket)) this.setBusy(false); }
    }
    async lifecycle(action) {
      if (this.busy || this.actionBusy) return;
      const product = window.CompanionProduct;
      const extension = product.extension?.(this.name) || product.capability?.(this.name)
        || product.provider?.(this.name);
      if (extension?.owner !== "companion_v2") return;
      const revision = Number.isInteger(extension.installed_revision) ? extension.installed_revision : 0;
      const signature = `${this.name}:${action}:${revision}`;
      if (!operations.has(signature)) operations.set(signature, window.crypto?.randomUUID?.() || `extension-${Date.now()}-${Math.random().toString(16).slice(2)}`);
      const ticket = this.ticket;
      this.statusReads = 0;
      this.setBusy(true); this.notice(action === "pause" ? "正在暂停模块…" : "正在启用模块…");
      try {
        await product.manageExtension(this.name, action, revision, operations.get(signature));
        invalidateExtensionsCache();
        operations.delete(signature);
        const result = await product.request("GET", "extensions");
        if (!this.current(ticket)) return;
        const latest = result?.extensions?.[this.name];
        if (validRecord(latest)) {
          this.record.runtime = latest.runtime;
          if (latest.management) {
            this.record.management = latest.management;
            this.management?.update?.(this.record);
          }
        }
        this.updateStatus();
        this.notice(this.record.runtime?.state === "failed" ? "模块启动失败，请检查连接设置后重试。" : action === "pause" ? "模块已暂停。" : "模块已启用。", this.record.runtime?.state === "failed");
      } catch (error) {
        if (error?.code === "capability_revision_conflict") operations.delete(signature);
        if (this.current(ticket)) this.notice(errorText(error), true);
      } finally { if (this.current(ticket)) this.setBusy(false); }
    }
    templateField(path) {
      let schema = this.record.schema, field;
      for (const key of path) { field = schema[key]; schema = field?.items || {}; }
      return field;
    }
    onClick(event) {
      const button = event.target.closest?.("button");
      if (!button || !this.root.contains(button) || button.disabled) return;
      if (button.hasAttribute("data-native-secret-eye")) {
        const index = Number(button.dataset.nativeSecretEye);
        const item = this.fields[index];
        if (!item?.secret) return;
        const inputEl = this.root.querySelector(`#${item.id}`);
        if (!inputEl || !inputEl.value || inputEl.disabled) return;
        const pathKey = keyOf(item.path);
        const nextShown = !this.revealedSecrets.has(pathKey);
        if (nextShown) this.revealedSecrets.add(pathKey);
        else this.revealedSecrets.delete(pathKey);
        inputEl.type = nextShown ? "text" : "password";
        this.syncSecretFieldUi(index, inputEl);
        inputEl.focus?.({preventScroll:true});
        return;
      }
      if (button.hasAttribute("data-scan-camera")) {
        this.management?.run("scan_camera", {});
        return;
      }
      if (button.hasAttribute("data-use-camera")) {
        const input = this.root.querySelector('[data-field="camera.index"] input');
        if (input) {
          input.value = button.dataset.useCamera;
          this.updateDirty();
          this.notice(this.dirty ? "已选用该设备，保存全局设置后生效。" : "当前正在使用该设备。");
        }
        return;
      }
      if (button.hasAttribute("data-native-reload")) { this.load({force: true}); return; }
      if (button.dataset.nativeGroup) {
        this.group = button.dataset.nativeGroup;
        this.filter();
        // 长分组滚到底再切页时，把新分组的开头带回视野。
        const settings = this.root.querySelector(".native-extension-settings");
        const nav = button.closest(".native-extension-nav");
        if (nav && settings) {
          const menu = nav.getBoundingClientRect();
          const panel = settings.getBoundingClientRect();
          const visibleTop = menu.right <= panel.left ? menu.top : menu.bottom;
          if (panel.top < visibleTop) settings.scrollIntoView({block:"start"});
        }
        return;
      }
      if (button.dataset.nativeLifecycleAction) { this.lifecycle(button.dataset.nativeLifecycleAction); return; }
      if (button.dataset.mobileTokenAction) { this.mobileToken(button.dataset.mobileTokenAction); return; }
      if (button.hasAttribute("data-mobile-refresh")) { this.refreshMobileStatus(button); return; }
      if (button.hasAttribute("data-mobile-copy-token")) { this.copyMobileToken(); return; }
      if (button.hasAttribute("data-mobile-qr-generate")) { this.generateMobileQr(button); return; }
      if (button.hasAttribute("data-mobile-qr-mask-toggle")) { this.toggleMobileQrMask(); return; }
      if (button.hasAttribute("data-mobile-copy-qr-uri")) { this.copyMobileQrUri(); return; }
      if (button.dataset.mobileQrChipUrl) {
        this.mobileQrBaseUrl = button.dataset.mobileQrChipUrl;
        this.mobileQrUrlTouched = true;
        this.mobileQrCustomMode = false;
        this.syncMobileQrControls();
        return;
      }
      if (button.hasAttribute("data-mobile-qr-chip-custom")) {
        this.mobileQrCustomMode = true;
        this.mobileQrUrlTouched = true;
        this.syncMobileQrControls();
        const input = this.root.querySelector("[data-mobile-qr-url]");
        input?.focus?.(); input?.select?.();
        return;
      }
      if (button.dataset.mobilePinUrl) { this.pinMobilePublicBaseUrl(button.dataset.mobilePinUrl, button); return; }
      if (button.dataset.mobileRevokeDevice) {
        this.revokeMobileDevice(button.dataset.mobileRevokeDevice, button.dataset.mobileRevokeName || "Android 设备");
        return;
      }
      if (button.dataset.mobileSearchJump) { this.jumpMobileSearchTarget(button.dataset.mobileSearchJump); return; }
      if (button.hasAttribute("data-mobile-search-clear")) {
        this.query = "";
        const searchInput = this.root.querySelector("[data-native-search]");
        if (searchInput) { searchInput.value = ""; searchInput.focus?.(); }
        this.filter();
        return;
      }
      if (button.dataset.nativeAdd || button.dataset.nativeRemove) {
        try { this.draft = this.collect(); }
        catch (error) { this.notice(error.message, true); error.field?.focus(); return; }
        if (button.dataset.nativeRemove) {
          const path = JSON.parse(button.dataset.nativeRemove);
          at(this.draft, path.slice(0, -1)).splice(path.at(-1), 1);
        } else {
          const path = JSON.parse(button.dataset.nativeAdd), field = this.templateField(path);
          const selector = [...this.root.querySelectorAll("[data-native-template-kind]")].find(node => node.dataset.nativeTemplateKind === keyOf(path));
          const template = selector?.value || Object.keys(field.templates || {})[0];
          const rows = at(this.draft, path) || [];
          rows.push({...defaults(field.templates[template].items || {}), __template_key:template});
          put(this.draft, path, rows);
        }
        this.dirty = true; this.render(); this.notice("修改尚未保存。");
      }
    }
    async mobileToken(action) {
      if (this.busy || this.actionBusy || this.name !== "reality") return;
      const node = this.root.querySelector("[data-mobile-token-result]");
      const configured = this.record?.settings?.mobile?.pairing_token_configured === true;
      const rotate = action === "rotate";
      this.actionBusy = true; this.updateStatus();
      try {
        if (rotate) {
          if (typeof window.CompanionConfirm !== "function") {
            if (node) node.textContent = "确认窗口暂不可用，请刷新页面后重试。";
            return;
          }
          const confirmed = await window.CompanionConfirm({
            title:"轮换手机配对令牌？",
            message:"轮换后，已连接的手机会话将失效，手机需要重新配对。",
            confirmText:"轮换令牌",
            danger:true,
          });
          if (!confirmed) return;
        }
        if (node) node.textContent = rotate ? "正在轮换令牌…" : "正在生成令牌…";
        const result = await window.CompanionProduct.request("POST", "extensions/action", {
          extension_id:"reality", action:"mobile_pairing_token", payload:{rotate},
        }, {timeoutMs:60000});
        invalidateExtensionsCache();
        const value = result?.result?.pairing_token;
        if (configured && !value) throw {code:"native_management_failed"};
        if (rotate) {
          this.stopMobileQrCountdown();
          this.mobileQr = null;
          this.mobileQrMasked = false;
          this.mobileQrNotice = "主配对令牌已轮换，旧二维码与已配对设备均已失效，请重新生成二维码。";
        }
        this.mobileTokenNotice = value ? {token:value, running:result?.result?.running === true} : null;
        await this.load({force: true});
        if (!value) {
          const notice = this.root.querySelector("[data-mobile-token-result]");
          if (notice) notice.textContent = result?.result?.running
            ? "网关已启用；令牌不会回显。如需在新手机配对，请轮换令牌。"
            : "网关未能启动，请检查端口占用和模块状态。";
        }
      } catch (error) { if (node) node.textContent = errorText(error); }
      finally { this.actionBusy = false; this.updateStatus(); }
    }
    async copyMobileToken() {
      const input = this.root.querySelector(".mobile-pairing-token input");
      if (!input) return;
      input.select(); input.setSelectionRange(0, input.value.length);
      try {
        await navigator.clipboard.writeText(input.value);
        const notice = this.root.querySelector("[data-mobile-token-result]");
        if (notice) notice.textContent = "令牌已复制，可粘贴到 Android 配对页面。";
      } catch (_) {
        const notice = this.root.querySelector("[data-mobile-token-result]");
        if (notice) notice.textContent = "令牌已选中，请复制后粘贴到 Android 配对页面。";
      }
    }
    stopMobileQrCountdown() {
      if (this.mobileQrTimer) {
        clearTimeout(this.mobileQrTimer);
        this.mobileQrTimer = null;
      }
    }
    async pollMobileQrStatus(qr) {
      if (!qr.qrId || qr.polling || (qr.nextPollAt || 0) > Date.now() ||
          document.hidden || this.busy || this.actionBusy) return;
      const ticket = this.ticket;
      qr.polling = true;
      try {
        const response = await window.CompanionProduct.request("POST", "extensions/action", {
          extension_id: "reality",
          action: "mobile_qr_status",
          payload: {qr_id: qr.qrId},
        }, {timeoutMs: 5000});
        if (!this.current(ticket) || this.mobileQr !== qr || this.busy || this.actionBusy) return;
        const state = response?.result?.state;
        if (!["claimed", "expired", "invalidated", "not_found"].includes(state)) return;
        this.stopMobileQrCountdown();
        this.mobileQr = null;
        this.mobileQrMasked = false;
        this.mobileQrNotice = state === "claimed"
          ? "手机已完成扫码配对。"
          : "二维码已失效，请重新生成。";
        const stage = this.root.querySelector(".mobile-qr-stage");
        if (stage) stage.hidden = true;
        const notice = this.root.querySelector("[data-mobile-qr-notice]");
        if (notice) notice.textContent = this.mobileQrNotice;
        if (state === "claimed") {
          await this.refreshMobileStatus();
        }
      } catch (_) {
        // A temporary status failure leaves the countdown and code usable.
      } finally {
        qr.polling = false;
        qr.nextPollAt = Date.now() + 3000;
      }
    }
    startMobileQrCountdown() {
      this.stopMobileQrCountdown();
      if (!this.alive || !this.mobileQr || !this.mobileQr.expiresAtMs) return;
      const tick = () => {
        this.mobileQrTimer = null;
        if (!this.alive || !this.mobileQr) return;
        const remaining = Math.max(0, Math.ceil((Number(this.mobileQr.expiresAtMs) - Date.now()) / 1000));
        const total = Math.max(1, Number(this.mobileQr.expires_in) || 120);
        const labelNode = this.root.querySelector("[data-mobile-qr-countdown-label]");
        const barNode = this.root.querySelector("[data-mobile-qr-countdown-bar]");
        if (labelNode) labelNode.textContent = remaining > 0 ? `剩余 ${remaining} 秒 · 扫一次即作废` : "已过期（一次性有效）";
        if (barNode && barNode.style) barNode.style.width = `${Math.max(0, Math.min(100, Math.round((remaining / total) * 100)))}%`;
        if (remaining <= 0) {
          this.mobileQrNotice = "二维码已过期，请点击「重新生成二维码」。";
          this.render();
          return;
        }
        void this.pollMobileQrStatus(this.mobileQr);
        const timer = setTimeout(tick, 1000);
        timer?.unref?.();
        this.mobileQrTimer = timer;
      };
      const remaining = Math.max(0, Math.ceil((Number(this.mobileQr.expiresAtMs) - Date.now()) / 1000));
      if (remaining > 0) {
        const timer = setTimeout(tick, 1000);
        timer?.unref?.();
        this.mobileQrTimer = timer;
      }
    }
    syncMobileQrControls() {
      const runtimeMobile = this.record?.management?.configuration?.mobile || {};
      const statusMobile = {...(this.record?.settings?.mobile || {}), ...runtimeMobile};
      const bound = Number(statusMobile.bound_port || statusMobile.port || 6322);
      const running = statusMobile.running === true;
      const netInfo = resolveMobileGatewayNetworkInfo(statusMobile, bound);
      const rawUrl = String(this.mobileQrBaseUrl || "").trim();
      const warning = evaluateMobileQrUrlWarning(rawUrl, bound);
      const parsed = parseMobileGatewayUrl(rawUrl);
      const input = this.root.querySelector("[data-mobile-qr-url]");
      if (input && input.value !== this.mobileQrBaseUrl) input.value = this.mobileQrBaseUrl;
      const warnNode = this.root.querySelector("[data-mobile-qr-warning-box]");
      if (warnNode) {
        warnNode.hidden = !warning;
        warnNode.textContent = warning?.text || "";
        if (warnNode.classList) {
          warnNode.classList.toggle("is-error", warning?.level === "error");
          warnNode.classList.toggle("is-warn", warning?.level === "warn");
        }
      }
      const genBtn = this.root.querySelector("[data-mobile-qr-generate]");
      if (genBtn) genBtn.disabled = Boolean(this.busy || this.actionBusy || !running || warning?.block);
      const pinBtn = this.root.querySelector(".mobile-qr-pin-inline");
      if (pinBtn) {
        const canPin = Boolean(parsed.ok && !warning?.block && parsed.normalized !== netInfo.configuredPublicUrl);
        pinBtn.hidden = !canPin;
        if (pinBtn.dataset) pinBtn.dataset.mobilePinUrl = parsed.ok ? parsed.normalized : "";
      }
      const normCurrent = rawUrl.replace(/\/+$/, "");
      this.root.querySelectorAll("[data-mobile-qr-chip-url]").forEach(chip => {
        const match = !this.mobileQrCustomMode && normCurrent === String(chip.dataset?.mobileQrChipUrl || "").replace(/\/+$/, "");
        chip.classList?.toggle?.("is-active", match);
      });
      const customChip = this.root.querySelector("[data-mobile-qr-chip-custom]");
      customChip?.classList?.toggle?.("is-active", Boolean(this.mobileQrCustomMode));
    }
    async generateMobileQr(button) {
      if (this.busy || this.actionBusy || this.name !== "reality") return;
      const runtimeMobile = this.record?.management?.configuration?.mobile || {};
      const statusMobile = {...(this.record?.settings?.mobile || {}), ...runtimeMobile};
      const bound = Number(statusMobile.bound_port || statusMobile.port || 6322);
      const warning = evaluateMobileQrUrlWarning(this.mobileQrBaseUrl, bound);
      if (warning?.block) {
        this.mobileQrNotice = warning.text;
        const noticeNode = this.root.querySelector("[data-mobile-qr-notice]");
        if (noticeNode) noticeNode.textContent = warning.text;
        return;
      }
      const parsed = parseMobileGatewayUrl(this.mobileQrBaseUrl);
      const targetUrl = parsed.ok ? parsed.normalized : String(this.mobileQrBaseUrl || "").trim();
      const ticket = this.ticket;
      this.actionBusy = true;
      if (button) button.disabled = true;
      const noticeNode = this.root.querySelector("[data-mobile-qr-notice]");
      if (noticeNode) noticeNode.textContent = "正在生成一次性配对二维码…";
      try {
        const resp = await window.CompanionProduct.request("POST", "extensions/action", {
          extension_id:"reality",
          action:"mobile_qr_code",
          payload:{base_url:targetUrl},
        }, {timeoutMs:30000});
        if (!this.current(ticket)) return;
        const data = resp?.result || {};
        const qrUri = String(data.uri || data.qr_uri || "");
        if (!qrUri) throw {code:"native_management_failed"};
        const ttl = Number(data.ttl_seconds || data.expires_in) || 120;
        const expiresAtMs = Number(data.expires_at) > 0 ? Number(data.expires_at) * 1000 : Date.now() + ttl * 1000;
        this.mobileQr = {
          qrId: String(data.qr_id || ""),
          qr_uri: qrUri,
          qr_code: String(data.code || data.qr_code || ""),
          base_url: String(data.gateway_url || data.base_url || targetUrl),
          expires_in: ttl,
          expiresAtMs,
        };
        this.mobileQrMasked = false;
        this.mobileQrNotice = `二维码已生成（${ttl} 秒内一次性有效），请打开手机 App 扫一扫完成配对。`;
        this.actionBusy = false;
        this.render();
      } catch (error) {
        if (this.current(ticket)) {
          this.mobileQrNotice = mobileActionErrorText(error);
          if (noticeNode) noticeNode.textContent = this.mobileQrNotice;
        }
      } finally {
        if (this.current(ticket)) {
          this.actionBusy = false;
          if (button) button.disabled = false;
          this.syncMobileQrControls();
        }
      }
    }
    toggleMobileQrMask() {
      if (!this.mobileQr) return;
      this.mobileQrMasked = !this.mobileQrMasked;
      this.render();
    }
    async copyMobileQrUri() {
      const uri = this.mobileQr?.qr_uri;
      if (!uri) return;
      const noticeNode = this.root.querySelector("[data-mobile-qr-notice]");
      try {
        await navigator.clipboard.writeText(uri);
        this.mobileQrNotice = "配对链接已复制，可直接粘贴到 Android 客户端完成配对。";
      } catch (_) {
        this.mobileQrNotice = `剪贴板不可用，请手动复制：${uri}`;
      }
      if (noticeNode) noticeNode.textContent = this.mobileQrNotice;
    }
    async pinMobilePublicBaseUrl(rawUrl, button) {
      if (this.busy || this.actionBusy || !this.record) return;
      const runtimeMobile = this.record?.management?.configuration?.mobile || {};
      const statusMobile = {...(this.record?.settings?.mobile || {}), ...runtimeMobile};
      const bound = Number(statusMobile.bound_port || statusMobile.port || 6322);
      const warning = evaluateMobileQrUrlWarning(rawUrl, bound);
      const parsed = parseMobileGatewayUrl(rawUrl);
      if (!parsed.ok || warning?.block) {
        const msg = warning?.text || "无法保存该外部地址，请检查格式。";
        this.mobileQuickPinNotice = msg;
        const feedback = this.root.querySelector("[data-mobile-status-notice]");
        if (feedback) feedback.textContent = msg;
        return;
      }
      const ticket = this.ticket;
      let pendingEdits = {};
      try { pendingEdits = this.changes(this.collect()); } catch (_) {}
      this.actionBusy = true;
      if (button) button.disabled = true;
      try {
        const record = await window.CompanionProduct.request("POST", "extensions/configure", {
          extension_id: this.name,
          updates: {mobile: {public_base_url: parsed.normalized}},
          revision: this.record.revision,
        }, {timeoutMs:60000});
        if (!this.current(ticket)) return;
        if (!validRecord(record)) throw {code:"invalid_response"};
        if (pendingEdits.mobile) delete pendingEdits.mobile.public_base_url;
        this.record = record;
        this.draft = merge(clone(record.settings), pendingEdits);
        this.mobileQrBaseUrl = parsed.normalized;
        this.mobileQrUrlTouched = true;
        this.mobileQrCustomMode = false;
        this.mobileQuickPinNotice = `已设为固定外部地址：${parsed.normalized}`;
        this.actionBusy = false;
        this.render();
        this.updateDirty();
        this.options.onApplied?.(this.name);
      } catch (error) {
        if (this.current(ticket)) {
          this.mobileQuickPinNotice = mobileActionErrorText(error);
          const feedback = this.root.querySelector("[data-mobile-status-notice]");
          if (feedback) feedback.textContent = this.mobileQuickPinNotice;
        }
      } finally {
        if (this.current(ticket)) {
          this.actionBusy = false;
          if (button) button.disabled = false;
          this.updateDirty();
        }
      }
    }
    async revokeMobileDevice(deviceId, deviceName) {
      if (this.busy || this.actionBusy || !deviceId || this.name !== "reality") return;
      const noticeNode = this.root.querySelector("[data-mobile-device-notice]");
      if (typeof window.CompanionConfirm === "function") {
        const confirmed = await window.CompanionConfirm({
          title: "吊销已连接设备？",
          message: `吊销「${deviceName}」后，该设备的短期会话与 30 天刷新令牌将立即失效，需重新扫码配对。`,
          confirmText: "吊销设备",
          danger: true,
        });
        if (!confirmed) return;
      }
      const ticket = this.ticket;
      this.actionBusy = true;
      if (noticeNode) noticeNode.textContent = `正在吊销设备「${deviceName}」…`;
      try {
        await window.CompanionProduct.request("POST", "extensions/action", {
          extension_id: "reality",
          action: "mobile_revoke_device",
          payload: {device_id: deviceId},
        }, {timeoutMs:30000});
        if (!this.current(ticket)) return;
        this.mobileDeviceNotice = `已吊销设备「${deviceName}」，该设备需重新扫码配对。`;
        this.actionBusy = false;
        await this.load();
      } catch (error) {
        if (this.current(ticket)) {
          this.mobileDeviceNotice = mobileActionErrorText(error);
          if (noticeNode) noticeNode.textContent = this.mobileDeviceNotice;
        }
      } finally {
        if (this.current(ticket)) {
          this.actionBusy = false;
          this.updateStatus();
        }
      }
    }
    jumpMobileSearchTarget(selector) {
      if (!selector || !this.root) return;
      const target = this.root.querySelector(selector);
      if (!target) return;
      if (target.tagName === "DETAILS") target.open = true;
      for (let parent = target.parentElement; parent; parent = parent.parentElement) {
        if (parent.tagName === "DETAILS") parent.open = true;
      }
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
        || ["low", "off"].includes(document.documentElement?.dataset?.motion);
      target.scrollIntoView?.({behavior: reduced ? "instant" : "smooth", block: "center"});
      window.CompanionSearchHighlight?.(target);
    }
    onKeydown(event) {
      if (!event.target?.hasAttribute?.("data-native-search")) return;
      if (event.isComposing || event.keyCode === 229 || this.composing) return;
      if (event.key === "Enter") {
        event.preventDefault();
        this.query = event.target.value;
        this.flushSearchFilter();
      } else if (event.key === "Escape" && event.target.value) {
        event.preventDefault();
        event.stopPropagation?.();
        event.target.value = "";
        this.query = "";
        this.flushSearchFilter();
      }
    }
    scheduleSearchFilter() {
      clearTimeout(this.searchTimer);
      this.searchTimer = setTimeout(() => {
        this.searchTimer = null;
        this.filter();
      }, 120);
      this.searchTimer?.unref?.();
    }
    flushSearchFilter() {
      clearTimeout(this.searchTimer);
      this.searchTimer = null;
      this.filter();
    }
    onInput(event) {
      if (event.target.hasAttribute?.("data-mobile-qr-url")) {
        this.mobileQrBaseUrl = event.target.value;
        this.mobileQrUrlTouched = true;
        this.syncMobileQrControls();
        return;
      }
      if (event.target.hasAttribute?.("data-native-search")) {
        this.query = event.target.value;
        const clearButton = this.root.querySelector("[data-mobile-search-clear]");
        if (clearButton) clearButton.hidden = !this.query.trim();
        if (event.isComposing || this.composing) return;
        this.scheduleSearchFilter();
        return;
      }
      if (event.target.hasAttribute?.("data-native-secret-clear")) {
        const index = Number(event.target.dataset.nativeSecretClear);
        const item = this.fields[index];
        if (!item?.secret) return;
        const pathKey = keyOf(item.path);
        const inputEl = this.root.querySelector(`#${item.id}`);
        if (event.target.checked) {
          this.clearSecrets.add(pathKey);
          this.revealedSecrets.delete(pathKey);
          put(this.draft, item.path, "");
          if (inputEl) { inputEl.value = ""; inputEl.type = "password"; }
        } else {
          this.clearSecrets.delete(pathKey);
        }
        this.syncSecretFieldUi(index, inputEl);
        this.updateDirty();
        this.notice(this.dirty ? "修改尚未保存。" : "");
        return;
      }
      if (event.target.hasAttribute?.("data-native-field")) {
        const index = Number(event.target.dataset.nativeField);
        const item = this.fields[index];
        if (item?.secret) {
          const pathKey = keyOf(item.path);
          if (String(event.target.value || "").trim()) {
            this.clearSecrets.delete(pathKey);
            const clearBox = this.root.querySelector(`[data-native-secret-clear="${index}"]`);
            if (clearBox) clearBox.checked = false;
          }
          put(this.draft, item.path, event.target.value);
          this.syncSecretFieldUi(index, event.target);
          this.updateDirty();
          this.notice(this.dirty ? "修改尚未保存。" : "");
          return;
        }
        const siblings = item?.path.length === 2 ? this.record.schema[item.path[0]]?.items : null;
        const controlsFields = siblings && Object.values(siblings).some(field => Object.hasOwn(field.condition || {}, item.key));
        if (item?.field?.type === "bool" && (this.onlyGroup === "mobile" || controlsFields)) {
          const pathKey = keyOf(item.path);
          const checked = event.target.checked;
          if (at(this.draft, item.path) === checked) {
            this.updateDirty();
            this.notice(this.dirty ? "修改尚未保存。" : "");
            return;
          }
          try { this.draft = this.collect(); }
          catch (error) {
            event.target.checked = !checked;
            this.notice(error.message, true);
            error.field?.focus();
            return;
          }
          if (item.path.join(".") === "mobile.enabled" && checked) {
            this.mobileOpen.add("gateway");
            this.mobileOpen.add("pairing");
          }
          this.render();
          this.notice(this.dirty ? "修改尚未保存。" : "");
          const restored = this.fields.find(candidate => keyOf(candidate.path) === pathKey);
          if (restored) this.root.querySelector(`#${restored.id}`)?.focus?.();
          return;
        }
        this.updateDirty();
        this.notice(this.dirty ? "修改尚未保存。" : "");
      }
    }
    ensurePreparedSearch() {
      if (this.preparedSearch) return this.preparedSearch;
      const engine = window.CompanionSearchEngine;
      if (!engine || typeof engine.prepare !== "function" || typeof engine.search !== "function") return null;
      const records = [];
      for (const panel of this.root.querySelectorAll("[data-native-group-panel]")) {
        const groupId = panel.dataset.nativeGroupPanel || "";
        const groupTitle = this.groups.find(item => item.id === groupId)?.title || groupId;
        for (const row of panel.querySelectorAll("[data-native-field-label]")) {
          const section = row.closest?.("[data-mobile-config-section]");
          const sectionTitle = section?.querySelector?.("summary")?.textContent?.trim?.() || "";
          records.push({
            row,
            title: row.dataset?.nativeFieldLabel || "",
            key: row.dataset?.field || "",
            group: `${groupTitle} ${sectionTitle}`.trim(),
            desc: row.textContent || "",
          });
        }
      }
      this.preparedSearch = engine.prepare(records, {
        getTitle: r => r.title,
        getKey: r => r.key,
        getGroup: r => r.group,
        getDesc: r => r.desc,
      });
      return this.preparedSearch;
    }
    matchMobileTopCards(rawQuery) {
      if (this.onlyGroup !== "mobile" || !rawQuery) return [];
      const query = String(rawQuery).trim().toLocaleLowerCase();
      if (!query) return [];
      const terms = query.split(/[\s,，;；、/|]+/).filter(Boolean);
      const engine = window.CompanionSearchEngine;
      if (engine && typeof engine.prepare === "function" && typeof engine.search === "function") {
        if (!this.preparedTopCards) {
          this.preparedTopCards = engine.prepare(MOBILE_TOP_SEARCH_CARDS, {
            getTitle: c => c.title,
            getKey: c => c.id,
            getAliases: c => c.keywords,
            getDesc: c => c.summary,
          });
        }
        const hits = engine.search(this.preparedTopCards, rawQuery).map(hit => hit.item);
        if (hits.length) return hits;
      }
      return MOBILE_TOP_SEARCH_CARDS.filter(card => {
        const corpus = `${card.title} ${card.summary} ${card.keywords.join(" ")}`.toLocaleLowerCase();
        return terms.every(term => corpus.includes(term));
      });
    }
    filter() {
      const clearButton = this.root.querySelector("[data-mobile-search-clear]");
      if (clearButton) clearButton.hidden = !this.query.trim();
      const rawQuery = this.query.trim();
      const query = rawQuery.toLocaleLowerCase(), matched = [];
      const engine = window.CompanionSearchEngine;
      let engineMatchedRows = null;
      if (rawQuery && engine && typeof engine.search === "function") {
        const prepared = this.ensurePreparedSearch();
        if (prepared) {
          engineMatchedRows = new Set(engine.search(prepared, rawQuery).map(hit => hit.item.row));
        }
      }
      for (const panel of this.root.querySelectorAll("[data-native-group-panel]")) {
        const group = this.groups.find(item => item.id === panel.dataset.nativeGroupPanel);
        const groupMatch = Boolean(group && group.title.toLocaleLowerCase().includes(query));
        const sections = [...panel.querySelectorAll("[data-mobile-config-section]")];
        let count = 0;
        for (const row of panel.querySelectorAll("[data-native-field-label]")) {
          const section = row.closest?.("[data-mobile-config-section]");
          const sectionMatch = Boolean(query && section
            && section.querySelector?.("summary")?.textContent.toLocaleLowerCase().includes(query));
          const keyMatch = Boolean(query && (row.dataset?.field || "").toLocaleLowerCase().includes(query));
          const match = !query || groupMatch || sectionMatch || keyMatch
            || (engineMatchedRows ? engineMatchedRows.has(row) : row.textContent.toLocaleLowerCase().includes(query));
          row.hidden = !match;
          if (match) {
            count++;
            if (query && section) section.open = true;
          }
        }
        for (const section of sections) {
          const visible = [...section.querySelectorAll("[data-native-field-label]")].some(row => !row.hidden);
          section.hidden = Boolean(query) && !visible;
        }
        if (count || !query) matched.push(group.id);
      }
      const topMatchedCards = this.matchMobileTopCards(rawQuery);
      const topBanner = this.root.querySelector("[data-mobile-search-top-matches]");
      if (topBanner) {
        if (topMatchedCards.length) {
          topBanner.hidden = false;
          topBanner.innerHTML = `<span class="mobile-search-top-label">顶部功能卡匹配：</span><div class="mobile-search-jump-list">${topMatchedCards.map(card =>
            `<button type="button" class="mobile-search-jump-pill" data-mobile-search-jump="${escape(card.selector)}"><i data-lucide="arrow-up-right" aria-hidden="true"></i><span>${escape(card.title)}</span><small>${escape(card.summary)}</small></button>`
          ).join("")}</div>`;
          { const _n = [...(topBanner.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; if (_n.length) window.lucide?.createIcons({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
        } else {
          topBanner.hidden = true;
          topBanner.innerHTML = "";
        }
      }
      if (!matched.includes(this.group)) this.group = matched[0] || "";
      this.root.querySelectorAll("[data-native-group]").forEach(button => {
        button.hidden = !matched.includes(button.dataset.nativeGroup);
        button.setAttribute("aria-pressed", String(button.dataset.nativeGroup === this.group));
      });
      this.root.querySelectorAll("[data-native-group-panel]").forEach(panel => { panel.hidden = panel.dataset.nativeGroupPanel !== this.group; });
      const empty = this.root.querySelector(".native-extension-no-results");
      if (empty) empty.hidden = matched.length > 0 || topMatchedCards.length > 0;
    }
  }
  let instance = 0;
  function conflictingFields(changes, before, after) {
    return Object.entries(changes).some(([field, value]) => {
      if (value && typeof value === "object" && !Array.isArray(value)) {
        return conflictingFields(value, before?.[field], after?.[field]);
      }
      return JSON.stringify(before?.[field]) !== JSON.stringify(after?.[field]);
    });
  }
  function prune() {
    for (const [root, panel] of sessions) if (root.isConnected === false) { panel.stop(); sessions.delete(root); }
  }
  function refreshStatus() { prune(); for (const panel of sessions.values()) if (panel.record) panel.updateStatus(); }
  function syncRuntime(name, runtime) {
    prune();
    for (const panel of sessions.values()) {
      if (panel.name !== name || !panel.record) continue;
      if (runtime && typeof runtime === "object") panel.record.runtime = clone(runtime);
      panel.updateStatus();
      if (!panel.busy && !panel.actionBusy) panel.management?.read?.({quiet:true});
    }
  }
  function mount(root, {extensionId, ...options} = {}) {
    prune();
    if (!root || !names[extensionId]) return null;
    const existing = sessions.get(root);
    if (existing?.name === extensionId && existing.device === (options.device || "") && existing.current()) return existing;
    unmount(root);
    const panel = new Panel(root, extensionId, options); sessions.set(root, panel); return panel;
  }
  function leaveDevice(root) {
    sessions.get(root)?.management?.clearPreview?.();
  }
  function unmount(root) {
    if (root) { sessions.get(root)?.stop(); sessions.delete(root); return; }
    for (const panel of sessions.values()) panel.stop();
    sessions.clear();
  }
  function focusField(extensionId, fieldPath, options = {}) {
    if (!extensionId || !fieldPath) return false;
    prune();
    const inferredGroup = extensionId === "reality" && String(fieldPath).startsWith("mobile.") ? "mobile" : "";
    const targetOnlyGroup = options && Object.prototype.hasOwnProperty.call(options, "onlyGroup")
      ? String(options.onlyGroup || "")
      : inferredGroup;
    for (const panel of sessions.values()) {
      const panelGroup = panel.onlyGroup || "";
      if (!panel.device && panel.name === extensionId && panelGroup === targetOnlyGroup && panel.record && panel.applyFieldFocus(fieldPath)) {
        return true;
      }
    }
    pendingFieldFocus = {extensionId, fieldPath, onlyGroup: targetOnlyGroup};
    return true;
  }
  return {mount, unmount, leaveDevice, prune, refreshStatus, syncRuntime, conditionMet, focusField, fetchExtensions, invalidateExtensionsCache,
    /* 打开「现实触及」设置时把「本机语音与叫醒」展开并滚到视线内。 */
    focusAudio: () => { audioFocusPending = true; }};
})();
