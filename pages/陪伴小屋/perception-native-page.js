/* V2-owned perception settings for the selected private target and role. */
"use strict";
window.CompanionNativePerceptionPage = (() => {
  const product = window.CompanionProduct;
  const prefix = "/astrbot_plugin_private_companion/";
  const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]));
  function formatLocalTimestamp(value) {
    const raw = String(value || "").trim();
    if (!raw) return "";
    if (!/T\d{2}:\d{2}|(?:Z|[+-]\d{2}:?\d{2})$/i.test(raw)) return raw;
    const date = new Date(raw);
    if (Number.isNaN(date.getTime())) return raw;
    const tz = status?.timezone_policy?.effective_role_timezone
      || status?.model?.settings?.calendar_timezone
      || status?.environment?.settings?.planning_timezone
      || "";
    try {
      const opts = {
        year:"numeric", month:"2-digit", day:"2-digit",
        hour:"2-digit", minute:"2-digit", hourCycle:"h23",
      };
      if (tz) opts.timeZone = tz;
      const parts = Object.fromEntries(new Intl.DateTimeFormat("zh-CN", opts)
        .formatToParts(date).filter(part => part.type !== "literal").map(part => [part.type, part.value]));
      if (parts.year && parts.month && parts.day && parts.hour && parts.minute) {
        return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
      }
    } catch (_) {}
    const pad = n => String(n).padStart(2, "0");
    return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }
  const timestampMarkup = value => {
    const raw = String(value || "").trim();
    return raw ? `<time title="${esc(raw)}">${esc(formatLocalTimestamp(raw))}</time>` : "";
  };
  const errors = {
    configuration_revision_conflict:"配置已变化，草稿仍在。刷新后核对，再采用最新版本保存。",
    idempotency_key_conflict:"原请求与当前内容不一致，请刷新后核对。",
    core_access_required:"当前账号没有管理权限。",
    dashboard_identity_required:"请从已登录的管理界面打开陪伴小屋。",
    contact_private_required:"这项设置只适用于私聊对象。",
    staging_not_initialized:"角色数据尚未就绪，请在「账号与会话」保存角色映射；已保存可重新读取状态。",
    staging_host_terminated:"插件已停止，请重新打开插件页面。",
    bridge_timeout:"连接超时，原请求可能已保存；请核对后重试。",
    invalid_response:"配置数据不完整，请刷新核对。",
    news_bilibili_uid_invalid:"请填写有效的 B 站 UID。",
  };
  /* 后端把机器码放在信封的 message 上（页面桥只转发 message），取码要同时看
     data.code 与 message，不能只认前者。 */
  const CODE = /^[a-z][a-z0-9_]{2,60}$/;
  const codeOf = wrapped => wrapped?.data?.code
    || (CODE.test(wrapped?.message || "") ? wrapped.message : "") || "";
  const newsSourceOptions = [
    ["host", "默认数据源"],
    ["disabled", "停用资讯源"],
    ["bilibili", "B 站动态"],
    ["rss", "RSS / Atom"],
    ["json", "HTTPS JSON"],
    ["search", "网络搜索"],
    ["hot", "热榜"],
  ];
  const journalContextModes = [
    ["auto", "优先已有摘要"], ["summary", "仅已有摘要"], ["body", "原文"], ["excerpt", "原文摘录"],
    ["on_demand", "按需读取"],
  ];
  const contextBudgetFields = [
    ["private_reply_before_turns","输入前私聊时序轮数","number","最多 24 轮。设为 0 可省略输入前时序。"],
    ["private_reply_after_turns","输入后私聊时序轮数","number","最多 12 轮。设为 0 可省略输入后时序。"],
    ["private_reply_before_chars","输入前私聊历史字数","number","原生历史正文最多 3600 字符。主动消息正文使用上方的主动消息预算。"],
    ["private_reply_after_chars","输入后私聊历史字数","number","原生历史正文最多 1800 字符。设为 0 可省略输入后时序。"],
    ...[
      ["relationship_context","关系理解",8,8192],
      ["growth_context","成长材料",8,10000],
      ["self_review_context","自我提醒",6,4000],
      ["open_items_context","未完成事项",3,8192],
      ["awareness_context","跨窗口近况",8,4096],
      ["inspirations_context","主动灵感",8,8192],
    ].flatMap(([key,label,limit,chars]) => [
      [key+"_limit",label+"条数","number",`最多 ${limit} 条。设为 0 可省略。`],
      [key+"_max_chars",label+"字符数","number",`最多 ${chars} 字符。设为 0 可省略。`],
    ]),
  ];
  const contextBudgetNames = new Set(contextBudgetFields.map(([name]) => name));
  const budgetSpecsMeta = {
    sent_history_round_limit: {hardCap: 64, min: 0, unit: "轮", zeroLabel: "停用"},
    sent_history_max_chars: {hardCap: 8192, min: 0, unit: "字", zeroLabel: "停用"},
    sent_history_lookback_hours: {hardCap: 720, min: 0, unit: "小时", zeroLabel: "不限时长"},
    life_activity_limit: {hardCap: 6, min: 0, unit: "条", zeroLabel: "停用"},
    life_diary_limit: {hardCap: 4, min: 0, unit: "条", zeroLabel: "停用", parentLimit: "life_journal_limit"},
    life_dream_limit: {hardCap: 4, min: 0, unit: "条", zeroLabel: "停用", parentLimit: "life_journal_limit"},
    life_journal_limit: {hardCap: 8, min: 0, unit: "条", zeroLabel: "停用"},
    life_max_chars: {hardCap: 12000, min: 0, unit: "字", zeroLabel: "停用"},
    life_activity_max_chars: {hardCap: 12000, min: 0, unit: "字", zeroLabel: "停用", parentChars: "life_max_chars"},
    life_activity_lookback_days: {hardCap: 365, min: 0, unit: "天", zeroLabel: "不限天数"},
    life_diary_max_chars: {hardCap: 12000, min: 0, unit: "字", zeroLabel: "停用", parentChars: "life_max_chars"},
    life_diary_lookback_days: {hardCap: 365, min: 0, unit: "天", zeroLabel: "不限天数"},
    life_dream_max_chars: {hardCap: 12000, min: 0, unit: "字", zeroLabel: "停用", parentChars: "life_max_chars"},
    life_dream_lookback_days: {hardCap: 365, min: 0, unit: "天", zeroLabel: "不限天数"},
    private_reply_before_turns: {hardCap: 24, min: 0, unit: "轮", zeroLabel: "省略"},
    private_reply_after_turns: {hardCap: 12, min: 0, unit: "轮", zeroLabel: "省略"},
    private_reply_before_chars: {hardCap: 3600, min: 0, unit: "字", zeroLabel: "仅保留主动消息"},
    private_reply_after_chars: {hardCap: 1800, min: 0, unit: "字", zeroLabel: "省略"},
    relationship_context_limit: {hardCap: 8, min: 0, unit: "条", zeroLabel: "省略"},
    relationship_context_max_chars: {hardCap: 8192, min: 0, unit: "字", zeroLabel: "省略"},
    growth_context_limit: {hardCap: 8, min: 0, unit: "条", zeroLabel: "省略"},
    growth_context_max_chars: {hardCap: 10000, min: 0, unit: "字", zeroLabel: "省略"},
    self_review_context_limit: {hardCap: 6, min: 0, unit: "条", zeroLabel: "省略"},
    self_review_context_max_chars: {hardCap: 4000, min: 0, unit: "字", zeroLabel: "省略"},
    open_items_context_limit: {hardCap: 3, min: 0, unit: "条", zeroLabel: "省略"},
    open_items_context_max_chars: {hardCap: 8192, min: 0, unit: "字", zeroLabel: "省略"},
    awareness_context_limit: {hardCap: 8, min: 0, unit: "条", zeroLabel: "省略"},
    awareness_context_max_chars: {hardCap: 4096, min: 0, unit: "字", zeroLabel: "省略"},
    inspirations_context_limit: {hardCap: 8, min: 0, unit: "条", zeroLabel: "省略"},
    inspirations_context_max_chars: {hardCap: 8192, min: 0, unit: "字", zeroLabel: "省略"},
  };
  function resolveBudgetMeta(name, values) {
    const spec = budgetSpecsMeta[name];
    if (!spec) return null;
    const raw = values?.[name];
    const parsed = raw === "" || raw === null || raw === undefined ? NaN : Number(raw);
    const configured = Number.isFinite(parsed) ? Math.trunc(parsed) : 0;
    const hardCap = spec.hardCap;
    const min = spec.min ?? 0;
    let effective = configured;
    let clamped = false;
    let reason = "";
    if (effective < min) {
      effective = min;
      clamped = true;
      reason = `低于下限，按 ${min} 生效`;
    } else if (effective > hardCap) {
      effective = hardCap;
      clamped = true;
      reason = "超出安全上限，已收敛";
    }
    const parentField = spec.parentChars || spec.parentLimit;
    if (parentField && values && Object.hasOwn(values, parentField)) {
      const parentRaw = Number(values[parentField]);
      const parentSpec = budgetSpecsMeta[parentField];
      const parentEff = Number.isFinite(parentRaw)
        ? Math.max(parentSpec?.min ?? 0, Math.min(Math.trunc(parentRaw), parentSpec?.hardCap ?? parentRaw))
        : null;
      if (parentEff !== null && effective > parentEff) {
        effective = parentEff;
        clamped = true;
        reason = parentField === "life_max_chars" ? "受生活总字符预算约束" : "受日记与梦境合计条数约束";
      }
    }
    return {
      configured,
      hardCap,
      effective,
      unit: spec.unit,
      clamped,
      reason,
      zeroNote: effective === 0 && spec.zeroLabel ? spec.zeroLabel : "",
    };
  }
  function budgetStripMarkup(name, values) {
    const info = resolveBudgetMeta(name, values);
    if (!info) return "";
    const statusText = info.clamped
      ? `<span class="native-budget-pill is-clamped">${esc(info.reason)}</span>`
      : info.zeroNote
        ? `<span class="native-budget-pill is-zero">0 = ${esc(info.zeroNote)}</span>`
        : "";
    return `<span class="native-budget-strip${info.clamped ? " is-clamped" : ""}" data-budget-resolution="${esc(name)}">`
      + `<span>你的设置 <b>${esc(info.configured)}</b> ${esc(info.unit)}</span>`
      + `<span>安全上限 <b>${esc(info.hardCap)}</b> ${esc(info.unit)}</span>`
      + `<span class="is-effective">实际生效 <b>${esc(info.effective)}</b> ${esc(info.unit)}</span>`
      + `${statusText}</span>`;
  }
  function syncBudgetStrips(node, draft) {
    if (!node || !draft?.values) return;
    for (const el of node.querySelectorAll?.("[data-budget-resolution]") || []) {
      const key = el.dataset?.budgetResolution;
      if (!key) continue;
      const html = budgetStripMarkup(key, draft.values);
      if (!html) continue;
      const info = resolveBudgetMeta(key, draft.values);
      el.classList.toggle("is-clamped", Boolean(info?.clamped));
      const statusHtml = info?.clamped
        ? `<span class="native-budget-pill is-clamped">${esc(info.reason)}</span>`
        : info?.zeroNote
          ? `<span class="native-budget-pill is-zero">0 = ${esc(info.zeroNote)}</span>`
          : "";
      el.innerHTML = `<span>你的设置 <b>${esc(info.configured)}</b> ${esc(info.unit)}</span>`
        + `<span>安全上限 <b>${esc(info.hardCap)}</b> ${esc(info.unit)}</span>`
        + `<span class="is-effective">实际生效 <b>${esc(info.effective)}</b> ${esc(info.unit)}</span>`
        + statusHtml;
    }
  }
  const fields = {
    environment:[],
    model:[
      ["calendar_enabled","提供当前日期信息","bool","只提供日期背景，不修改角色日程。"],
      ["calendar_timezone","对话日期时区","text","使用 IANA 时区名，例如 Asia/Shanghai。开启同频陪伴后，按用户时区提供日期背景。"],
      ["holiday_enabled","提供节假日与工作日","bool","识别节假日与调休；无日历库时按周末判断。"],
      ["holiday_country","节假日识别地区","select","",[["CN","中国大陆"],["WEEKEND_ONLY","仅按周末识别"]]],
      ["lunar_enabled","提供农历日期","bool","本地换算，无需联网。"],
      ["automatic_solar_terms_enabled","提供节气日期","bool","需要已安装节气表。"],
      ["almanac_enabled","提供黄历宜忌","bool","仅提供历法数据中的宜忌。"],
      ["current_time_enabled","提供当前时间与时段","bool","为聊天提供配置时区下的当前时间。历法独立生效。"],
      ["platform_enabled","标明当前平台","bool",""],
      ["model_route_enabled","标明模型路由","bool",""],
      ["configured_modalities_enabled","标明已配置的输入模态","bool","不授予图像、语音或视频权限。"],
      ["screen_context_enabled","私聊注入近期屏幕摘要","bool","仅在已授权同一主人私聊中注入 15 分钟内最近 1 条脱敏屏幕解读摘要，群聊与其他用户严格隔离。"],
      ["guidance","感知表达偏好","textarea","最多 2 KiB。"],
      ["sent_history_round_limit","已送达主动消息","number","最多 64 轮，同轮气泡合并计数。设为 0 可停用。"],
      ["sent_history_max_chars","已送达主动消息字数","number","最多 8192 字。设为 0 可停用。"],
      ["sent_history_lookback_hours","已送达主动消息回看小时","number","最多 720 小时。设为 0 使用轮数和字数预算回看。"],
      ["life_activity_limit","生活活动条数","number","最多 6 条。设为 0 可停用私聊中的生活活动和阅读摘要。"],
      ["life_diary_limit","日记条数","number","最多 4 条。设为 0 可停用自动引用。"],
      ["life_diary_mode","日记引用方式","select","按需读取时只在查询时读取日记。",journalContextModes],
      ["life_dream_limit","梦境条数","number","最多 4 条。设为 0 可停用自动引用。"],
      ["life_dream_mode","梦境引用方式","select","仅已有摘要时，缺少摘要的记录会跳过。",journalContextModes],
      ["life_journal_limit","日记与梦境合计条数","number","默认 4 条，可按需要调整至 8 条。"],
      ["life_max_chars","生活记录总字符数","number","最多 12000 字符。设为 0 可停用私聊中的生活记录。"],
      ...[["activity","生活活动"], ["diary","日记"], ["dream","梦境"]].flatMap(([kind,label]) => [
        ["life_"+kind+"_max_chars",label+"字符数","number","最多 12000 字符，同时受总预算约束。"],
        ["life_"+kind+"_lookback_days",label+"回看天数","number","按记录更新时间回看，最多 365 天。设为 0 时仅按条数和字符预算取用。"],
      ]),
      ...contextBudgetFields,
    ],
    news:[
      ["news_share_enabled","允许分享外部资讯","bool","只会考虑有来源、时间和链接的实际条目。"],
      ["news.enabled","允许资讯作为联系契机","bool","仍受主动联系总开关与免打扰约束。"],
      ["news_check_interval_minutes","资讯检查间隔（分钟）","number","15 至 1440 分钟。"],
      ["news_source_kind","资讯来源","select","B 站动态使用发布者动态；RSS / JSON 必须是 HTTPS 订阅地址；可与「网络探索」同时启用，互不冲突。",newsSourceOptions],
      ["news_source_uid","B 站 UID","text","仅在来源选择 B 站动态时填写十进制 UID。"],
      ["news_source_url","RSS / JSON 地址","text","仅在来源选择 RSS / Atom 或 HTTPS JSON 时填写地址。"],
    ],
  };
  const calendarFieldCount = 8;
  const CALENDAR_FIELDS = Object.freeze(fields.model.slice(0, calendarFieldCount).map(([name]) => name));
  const optionalModelFields = new Set([
    "health_enabled", "health_proactive_enabled", "screen_context_enabled", "current_time_enabled",
    "sent_history_round_limit", "sent_history_max_chars", "sent_history_lookback_hours",
    ...fields.model.filter(([name]) => name.startsWith("life_")).map(([name]) => name),
    ...contextBudgetNames,
  ]);
  let nodes = null, path = "", scope = "", status = null, drafts = {}, notices = {}, busy = false, loading = false, refreshing = false, refreshedAt = "";
  let generation = 0, abort = null;
  let refreshTimer = null;
  let sectionMarkupCache = {};
  const subscribers = new Set();
  const expandedFeedItems = new Set();
  const formatClock = (date = new Date()) => `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}:${String(date.getSeconds()).padStart(2, "0")}`;
  const createOperationKey = () => (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function")
    ? crypto.randomUUID()
    : `native-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
  const anyConnected = () => Boolean(nodes && Object.values(nodes).some(node => node?.isConnected));
  /* 工作区会随路由卸载，已读取的配置与未提交的普通字段草稿按角色范围
     留在当前页面内存。这里不写 localStorage，也不缓存天气凭据（本页没有
     凭据字段）；宿主返回新 revision 后 merge 会自然替换对应快照。 */
  const stateByScope = new Map();
  const cacheKey = () => `${scope}:${path}`;
  function selectedWindowRole() {
    const selected=product.selection?.(),target=product.target?.();
    if(!selected?.target_id||target?.scope_kind!=="private"||target.target_id!==selected.target_id
      ||target.bot_id!==selected.bot_id||target.participant_id==="*")return null;
    const role=product.windowRole?.();
    return role?.role_id===selected.role_id?role:null;
  }
  const selectedLayer = () => (selectedWindowRole() ? "window" : "role");
  function rememberState() {
    if (status) {
      stateByScope.set(cacheKey(), {
        status, drafts,
        hydratedAt: Date.now(),
        mutationEpoch: product.getMutationEpoch?.() || 0,
      });
    }
  }
  const active = ticket => ticket === generation && nodes?.environment?.isConnected && scope === product.scopeKey();
  const error = (code, confirmed = false) => Object.assign(new Error(errors[code] || "操作未完成，请刷新核对。"), {code, confirmed});

  /* 同 memory-page.js / state-page.js：桥要插件相对路径，切掉插件目录名。 */
  function relative(value) {
    if (typeof value !== "string" || !value.startsWith(prefix)) throw error("invalid_response");
    const route = value.slice(prefix.length);
    if (!route || /[?#%\\:]/.test(route) || route.split("/").some(part => !part || part === "." || part === "..")) throw error("invalid_response");
    return route;
  }
  async function api(method, body) {
    let timer;
    try {
    /* 等桥就绪，而不是当场读 window.AstrBotPluginPage。
       主页面此前不引页面桥 SDK，桥是在 product.connect() 里动态补上的；
       这一页若在它补好之前就发请求，读到的是 undefined，用户看到的是
       「未连接」——一个只在几百毫秒窗口里出现的假故障。 */
      const bridge = window.CompanionProduct.bridgeNow() || await window.CompanionProduct.bridgeFor();
      const suffix = arguments.length > 2 ? arguments[2] : (method === "GET" ? "" : "/configure");
      const query = arguments.length > 3 ? arguments[3] : undefined;
      const call = method === "GET"
        ? (query ? bridge.apiGet(path + suffix, query) : bridge.apiGet(path + suffix))
        : bridge.apiPost(path + suffix, body);
      const response = await Promise.race([call, new Promise((_, reject) => {
        timer = setTimeout(() => reject(error("bridge_timeout")), 15000);
      })]);
      const wrapped = ["ok","error"].includes(response?.status) && response?.data !== undefined ? response
        : ["ok","error"].includes(response?.data?.status) && response?.data?.data !== undefined ? response.data : null;
      if (wrapped?.status === "error") throw error(codeOf(wrapped) || "invalid_response", true);
      const value = wrapped ? wrapped.data : response;
      if (!value || typeof value !== "object" || Array.isArray(value)) throw error("invalid_response");
      if (method !== "GET") {
        window.CompanionProduct?.invalidateGetCache?.();
      }
      return value;
    } finally { clearTimeout(timer); }
  }
  function checked(value) {
    const environmentFields=["planning_timezone","planning_annual_calendars","planning_weather_enabled",
      "planning_weather_location","planning_weather_max_age_minutes"];
    return environmentFields.every(name=>typeof value?.environment?.settings?.[name]
        ===(name==="planning_weather_enabled"?"boolean":name==="planning_weather_max_age_minutes"?"number":"string"))
      &&value?.environment?.sources&&["model","news"].every(section => value?.[section]?.settings
      &&(value.environment.sources.weather_provider === undefined
        || typeof value.environment.sources.weather_provider === "string")
      && typeof value[section].edit_token === "string"
      && fields[section].every(([name, , type]) =>
        (section === "model" && optionalModelFields.has(name) && value[section].settings[name] === undefined)
        || typeof value[section].settings[name] === (type === "bool" ? "boolean" : type === "number" ? "number" : "string")));
  }
  function publicSnapshot() {
    if (!status) return {ready:false, loading:!notices.load, error:notices.load || ""};
    const environment = status.environment.settings || {}, model = status.model.settings || {};
    const windowSelected=!!selectedWindowRole();
    const contactStatus = windowSelected?status.contact||{}:{};
    const contact = contactStatus.settings || {};
    let locationName = "";
    try { locationName = JSON.parse(environment.planning_weather_location || "{}").name || ""; } catch (_) {}
    return {
      ready:true,windowRequired:!windowSelected,
      environment:{weatherReady:!!status.environment.sources?.weather_ready,
        alertsReady:!!status.environment.sources?.alerts_ready, locationName,
        weatherEnabled:environment.planning_weather_enabled === true,
        timezone:environment.planning_timezone || ""},
      model:{calendarEnabled:model.calendar_enabled === true, timezone:model.calendar_timezone || "",
        healthEnabled:model.health_enabled === true,
        lunarEnabled:model.lunar_enabled === true, solarTermsEnabled:model.automatic_solar_terms_enabled === true,
        almanacEnabled:model.almanac_enabled === true, platformEnabled:model.platform_enabled === true,
        routeEnabled:model.model_route_enabled === true, modalitiesEnabled:model.configured_modalities_enabled === true,
        screenContextEnabled:model.screen_context_enabled !== false},
      contact:windowSelected?{dateCheckinEnabled:contact.date_checkin_enabled === true,
        dates:typeof contactStatus.dates === "string" ? contactStatus.dates
          : typeof contact.important_dates === "string" ? contact.important_dates : "[]",
        lookaheadDays:Number.isInteger(contactStatus.lookaheadDays)
          ? contactStatus.lookaheadDays : Number.isInteger(contact.important_date_lookahead_days)
            ? contact.important_date_lookahead_days : 0,
        lookahead_days:Number.isInteger(contactStatus.lookahead_days)
          ? contactStatus.lookahead_days
          : Number.isInteger(contactStatus.lookaheadDays)
            ? contactStatus.lookaheadDays
            : Number.isInteger(contact.important_date_lookahead_days)
              ? contact.important_date_lookahead_days : 0,
        configured_count:Number.isInteger(contactStatus.configured_count) ? contactStatus.configured_count : null,
        configured_items:Array.isArray(contactStatus.configured_items) ? contactStatus.configured_items : null,
        next_upcoming:contactStatus.next_upcoming && typeof contactStatus.next_upcoming === "object"
          ? contactStatus.next_upcoming : null,
        timezone:contact.quiet_timezone || "",
        balanceAwarenessEnabled:contact.balance_awareness_enabled === true,
        automaticAllowed:status.contact?.effective?.automatic_allowed === true}:{},
      news:windowSelected?{ready:!!status.news.source?.ready, assembled:!!(status.news.source?.assembled ?? status.news.source?.ready),
        label:status.news.source?.label || "",
        sourceKind:status.news.source?.kind || contact.news_source_kind || "",
        networkStatus:status.news.diagnostic?.network_status || "not_checked",
        itemCount:Number(status.news.diagnostic?.item_count) || 0,
        feedItems:Array.isArray(status.news.diagnostic?.items) ? status.news.diagnostic.items.slice(0, 32) : [],
        explorationEnabled:contact.web_exploration_enabled === true,
        explorationInterests:contact.web_exploration_interests || "",
        explorationIntervalHours:contact.web_exploration_min_interval_hours ?? null,
        explorationResultCount:contact.web_exploration_result_count ?? null,
        explorationSearchReady:typeof status.news.exploration?.search_ready === "boolean" ? status.news.exploration.search_ready : null,
        explorationSearchLabel:status.news.exploration?.search_label || "",
        explorationNoteCount:Number(status.news.exploration?.note_count) || 0,
        externalSelfLinkEnabled:contact.external_event_self_link_enabled === true,
        lastAttemptAt:status.news.diagnostic?.last_attempt_at || "",
        lastCheckedAt:status.news.diagnostic?.last_checked_at || "",
        lastSuccessAt:status.news.diagnostic?.last_success_at || status.news.diagnostic?.last_checked_at || "",
        failureCode:status.news.diagnostic?.failure?.code || "",
        failureMessage:status.news.diagnostic?.failure?.message || ""}:{},
    };
  }
  function publishStatus() {
    const snapshot = publicSnapshot();
    for (const listener of [...subscribers]) {
      try { listener(snapshot); } catch (_) {}
    }
  }
  function values(_section, data) { return {...data.settings}; }
  function merge(next, force = "") {
    if (!checked(next)) throw error("invalid_response");
    if (next.model?.settings && typeof next.model.settings.health_enabled !== "boolean")
      next.model.settings.health_enabled = false;
    if (next.model?.settings && typeof next.model.settings.health_proactive_enabled !== "boolean")
      next.model.settings.health_proactive_enabled = false;
    if (next.model?.settings && typeof next.model.settings.screen_context_enabled !== "boolean")
      next.model.settings.screen_context_enabled = true;
    status = next;
    for (const section of Object.keys(fields)) {
      const current = drafts[section], entry = next[section], latest = values(section, entry);
      if (!current || section === force || (!current.touched.size && !current.pending)) {
        drafts[section] = {values:{...latest}, original:latest, token:entry.edit_token,
          touched:new Set(), stale:false, pending:null};
      } else if (current.token !== entry.edit_token) {
        current.stale = true;
      }
    }
    rememberState();
    publishStatus();
  }
  function modelProvenanceMeta(name) {
    const model = status?.model || {};
    const scopeLayer = model.configuration_layer || model.scope || selectedLayer();
    const prov = model.provenance?.[name] || {};
    const overridden = scopeLayer === "window" && prov.explicit === true && prov.layer === "window";
    const inherited = scopeLayer === "window" && prov.explicit === false && prov.layer === "role";
    const shadowed = scopeLayer === "role" && Array.isArray(model.shadowed_window_fields)
      && model.shadowed_window_fields.includes(name);
    const badge = overridden
      ? '<span class="native-prov-badge is-override" data-native-provenance="override">本会话覆盖</span>'
      : inherited
        ? '<span class="native-prov-badge is-inherit" data-native-provenance="role">跟随角色</span>'
        : shadowed
          ? '<span class="native-prov-badge is-shadowed" data-native-provenance="shadowed" title="已有私聊会话单独覆盖此项">已被会话覆盖</span>'
          : "";
    const resetBtn = overridden
      ? `<button type="button" class="native-reset-btn" data-native-reset-field="${esc(name)}" ${busy ? "disabled" : ""}>恢复跟随角色</button>`
      : "";
    return {overridden, badge, resetBtn};
  }
  function modelLayerBanner(section) {
    const model = status?.model || {};
    const scopeLayer = model.configuration_layer || model.scope || selectedLayer();
    const sectionNames = new Set((section === "calendar"
      ? fields.model.slice(0, calendarFieldCount) : fields.model.slice(calendarFieldCount)).map(([n]) => n));
    if (scopeLayer === "role") {
      const shadowed = (Array.isArray(model.shadowed_window_fields) ? model.shadowed_window_fields : [])
        .filter(n => sectionNames.has(n));
      if (!shadowed.length) return "";
      const windows = Array.isArray(model.shadowed_windows) ? model.shadowed_windows : [];
      const canResetCurrent = windows.some(item => item && item.is_current_window);
      return `<div class="native-layer-banner is-shadowed" role="status" data-native-layer-banner="shadowed">`
        + `<span>当前分组有 ${shadowed.length} 项被具体会话单独覆盖，这些会话会优先使用会话覆盖值。</span>`
        + (canResetCurrent
          ? `<button class="button small" type="button" data-native-action="reset-window" ${busy ? "disabled" : ""}>清除当前会话覆盖</button>`
          : "")
        + `</div>`;
    }
    const overrides = (Array.isArray(model.window_override_fields) ? model.window_override_fields : [])
      .filter(n => sectionNames.has(n));
    if (!overrides.length) return "";
    return `<div class="native-layer-banner is-window" role="status" data-native-layer-banner="window">`
      + `<span>当前会话已单独覆盖 ${overrides.length} 项设置，其余项跟随角色通用默认。</span>`
      + `<button class="button small" type="button" data-native-action="reset-window" ${busy ? "disabled" : ""}>全部恢复跟随角色</button>`
      + `</div>`;
  }
  function field(section, spec, draft) {
    const [name, label, type, hint, options] = spec, value = draft.values[name];
    const id = "native-" + section + "-" + name.replaceAll(".", "-");
    const common = `id="${id}" data-native-field="${esc(name)}"`;
    const meta = section === "model" ? modelProvenanceMeta(name) : {overridden:false, badge:"", resetBtn:""};
    const isFollowUserPaused = section === "model" && name === "calendar_timezone"
      && status?.timezone_policy?.timezone_mode === "follow_user";
    const pausedBadge = isFollowUserPaused
      ? '<span class="native-prov-badge is-paused" data-native-policy-paused="true">同频暂停生效</span>' : "";
    const effectiveHint = isFollowUserPaused
      ? "当前处于「同频陪伴」模式，对话日期自动跟随用户时区；下方独立城市时区暂停生效（原值已保留）。" : hint;
    const overClass = (meta.overridden ? " is-window-override" : "")
      + (isFollowUserPaused ? " is-policy-paused" : "");
    const titleRow = `<span class="native-setting-head"><strong>${label}</strong>${meta.badge}${pausedBadge}${meta.resetBtn}</span>`;
    if (type === "bool") return `<div class="perception-setting perception-setting-toggle${overClass}"><span>${titleRow}${effectiveHint ? `<small>${effectiveHint}</small>` : ""}</span><label class="model-switch"><input ${common} type="checkbox" ${value ? "checked" : ""}><i></i></label></div>`;
    if (type === "select") return `<label class="perception-setting${overClass}" for="${id}">${titleRow}<select ${common}>${(options || []).map(([option, text]) => `<option value="${esc(option)}" ${value === option ? "selected" : ""}>${esc(text)}</option>`).join("")}</select>${effectiveHint ? `<small>${effectiveHint}</small>` : ""}</label>`;
    const control = type === "textarea"
      ? `<textarea ${common} rows="3" spellcheck="false">${esc(value)}</textarea>`
      /* 只有纬度经度容忍小数；其余整数字段必须 step=1，
         否则浏览器会放过 12.5 这类值，到后端才被拒。 */
      : `<input ${common} type="${type === "number" ? "number" : "text"}" value="${esc(value)}" ${type === "number" ? `step="${name.startsWith("location_") ? "any" : "1"}"` : 'autocomplete="off"'}${isFollowUserPaused ? " disabled" : ""}>`;
    const budgetStrip = section === "model" && type === "number" ? budgetStripMarkup(name, draft.values) : "";
    return `<label class="perception-setting${overClass}" for="${id}"${isFollowUserPaused ? ' data-native-policy-paused-row="calendar_timezone"' : ""}>${titleRow}${control}${budgetStrip}${effectiveHint ? `<small>${effectiveHint}</small>` : ""}</label>`;
  }
  function context(section) {
    if (section === "environment") {
      const sources = status.environment.sources || {};
      const providers = {qweather:"和风天气", "open-meteo":"Open-Meteo"};
      const provider = providers[sources.weather_provider] || "自动选择";
      return `<div class="native-perception-meta"><span>${sources.weather_ready ? `当前实况来源 · ${provider}` : "实况天气源尚未就绪"}</span><span>${sources.alerts_ready ? "官方预警源已就绪 · 和风天气" : "官方预警源尚未就绪 · 需和风凭据"}</span></div>`;
    }
    if (section === "model" || section === "calendar") return "";
    const news = status.news, source = news.source || {};
    const diagnostic = news.diagnostic || {}, failure = diagnostic.failure || {};
    const assembled = source.assembled ?? source.ready;
    const networkStatus = diagnostic.network_status || (failure.code ? "failed"
      : diagnostic.last_checked_at ? "succeeded" : assembled ? "not_checked" : "not_configured");
    const paused = networkStatus === "configuration_error";
    const sourceText = paused ? `${esc(source.label || "资讯源")}已暂停`
      : assembled ? `资讯源已装配 · ${esc(source.label || "未命名")}` : "资讯源未装配";
    const checkText = paused ? esc(failure.message || errors[failure.code])
      : networkStatus === "succeeded"
      ? `网络检查通过${diagnostic.last_checked_at ? ` · ${timestampMarkup(diagnostic.last_checked_at)}` : ""} · ${Number(diagnostic.item_count) || 0} 条`
      : networkStatus === "failed" ? `最近尝试失败${diagnostic.last_attempt_at ? ` · ${esc(diagnostic.last_attempt_at)}` : ""}`
      : networkStatus === "not_configured" ? "网络状态：未配置资讯源" : "后台维护：等待首次同步 · 网络状态：尚未检查";
    const successText = paused ? "" : networkStatus === "failed" && diagnostic.last_checked_at
      ? `上次成功检查 ${esc(diagnostic.last_checked_at)}`
      : failure.code ? "最近检查未完成，请核对资讯来源与连接。" : "";
    return `<div class="native-perception-meta"><span>${sourceText}</span><span>${checkText}</span>${successText ? `<span>${successText}</span>` : ""}<span>${news.contact_enabled ? "主动联系总开关已开启" : "主动联系总开关已关闭"}</span><span>${news.automatic_enabled ? "后台联系已开启" : "后台联系已关闭"}</span></div><p class="perception-note">检查来源不会发送消息。</p><button class="button small" type="button" data-native-action="diagnose" data-native-section="news" ${busy ? "disabled" : ""}>检查来源</button>`;
  }
  function feedMarkup(news) {
    const diagnostic = news?.diagnostic || {}, items = Array.isArray(diagnostic.items) ? diagnostic.items.slice(0, 8) : [];
    const paused = diagnostic.network_status === "configuration_error";
    const label = news?.source?.label || "外部资讯源";
    const isDaily = /AI\s*(早报|日报)|橘鸦/i.test(label);
    const last = diagnostic.last_success_at || diagnostic.last_checked_at || "";
    const lastText = paused ? "配置待修复" : last ? `最近同步 ${timestampMarkup(last)}` : "等待后台首次同步";
    const emptyText = paused ? "配置生效后恢复同步。"
      : diagnostic.network_status === "failed" ? "最近同步失败；后台会按间隔自动重试。"
        : "后台正在维护来源，首次同步完成后会在这里显示。";
    const itemMarkup = items.length ? `<ol class="native-news-feed-list">${items.map((item, idx) => {
      const publishedRaw = typeof item.published_at === "string" ? item.published_at.trim() : "";
      const publishedHtml = publishedRaw
        ? (/T\d{2}:\d{2}|(?:Z|[+-]\d{2}:?\d{2})$/i.test(publishedRaw)
            ? timestampMarkup(publishedRaw)
            : esc(publishedRaw.slice(0, 16).replace("T", " ")))
        : "日期待核对";
      const safeUrl = typeof item.url === "string" && /^https?:\/\//i.test(item.url.trim()) ? item.url.trim() : "";
      const summary = String(item.summary || "").trim();
      const fullText = String(item.full_text || item.body || "").trim();
      const hasRicherFull = Boolean(fullText && (fullText.length > summary.length || fullText.includes("\n")));
      const hasRemoteFull = item.has_full_text === true && !fullText;
      const canExpand = hasRicherFull || hasRemoteFull || summary.length > 90;
      const key = String(item.url || `${item.title || "item"}:${idx}`);
      const expanded = canExpand && expandedFeedItems.has(key);
      const titleInner = `<strong>${esc(item.title || "未命名资讯")}</strong>`;
      const titleHtml = safeUrl
        ? `<a class="native-news-feed-title" href="${esc(safeUrl)}" target="_blank" rel="noopener noreferrer">${titleInner}</a>`
        : `<div class="native-news-feed-title">${titleInner}</div>`;
      const bodyHtml = expanded
        ? `<div class="native-news-feed-full">${esc(hasRicherFull ? fullText : summary)}</div>`
        : `<p class="native-news-feed-summary">${esc(summary || "暂无摘要")}</p>`;
      const actionBits = [];
      if (canExpand) {
        actionBits.push(`<button type="button" class="native-news-feed-toggle" data-native-feed-toggle="${esc(key)}" aria-expanded="${expanded ? "true" : "false"}">${expanded ? "收起 ▴" : "展开全文 ▾"}</button>`);
      }
      if (safeUrl) {
        const extLabel = !hasRicherFull && /(\.\.\.|…)$/.test(summary) ? "查看原文 ↗" : "原文链接 ↗";
        actionBits.push(`<a class="native-news-feed-ext" href="${esc(safeUrl)}" target="_blank" rel="noopener noreferrer">${extLabel}</a>`);
      }
      const actionsHtml = actionBits.length ? `<div class="native-news-feed-actions">${actionBits.join("")}</div>` : "";
      return `<li class="native-news-feed-item${expanded ? " is-expanded" : ""}"><div class="native-news-feed-item-head">${titleHtml}<span class="native-news-feed-meta">${esc(item.source || label)} · ${publishedHtml}</span></div>${bodyHtml}${actionsHtml}</li>`;
    }).join("")}</ol>` : `<p class="memory-notice native-news-feed-empty">${emptyText}</p>`;
    return `<section class="native-news-feed" aria-label="已获取资讯"><header><div><span class="perception-section-index">PERSISTED FEED</span><h4>${isDaily ? "AI 日报" : "已获取资讯"}</h4><p>${esc(label)} · ${lastText} · 已保留 ${items.length} 条</p></div><span class="native-news-feed-state">${paused ? "已暂停" : "后台自动维护"}</span></header>${itemMarkup}</section>`;
  }
  function setSectionMarkup(section, node, html) {
    if (sectionMarkupCache[section] === html && node.childElementCount > 0) return;
    sectionMarkupCache[section] = html;
    node.innerHTML = html;
  }
  function renderSection(section, options = {}) {
    const node = nodes?.[section]; if (!node) return;
    if (options.background && status && (section === "calendar" || section === "model")
        && typeof document !== "undefined" && document.activeElement && node.contains?.(document.activeElement)) {
      return;
    }
    if (!product.hosted()) { setSectionMarkup(section, node, '<p class="memory-notice" role="status">角色与会话目录暂未读到。</p><div class="native-perception-actions"><button class="button small" type="button" data-workspace-retry>重新读取</button></div>'); return; }
    if(section==="news"&&!selectedWindowRole()){setSectionMarkup(section, node, '<p class="memory-notice">请先选择当前角色的私聊窗口，再查看资讯与联系状态。</p>');return;}
    if (!path) { setSectionMarkup(section, node, '<p class="memory-notice">请选择有管理权限的私聊对象和角色。</p>'); return; }
    const refreshButton = label => `<span class="refresh-cluster">${refreshedAt ? `<span class="refresh-stamp" role="status">刚刚已刷新 ${esc(refreshedAt)}</span>` : ""}<button class="button small${refreshing ? " is-refreshing" : ""}" type="button" data-native-action="refresh" aria-busy="${refreshing ? "true" : "false"}" ${busy || refreshing ? "disabled" : ""}>${refreshing ? "读取中…" : label}</button></span>`;
    if (!status) {
      setSectionMarkup(section, node, `<p class="memory-notice" role="status">${esc(notices.load || "正在读取当前配置…")}</p>${refreshButton("重新读取")}`);
      return;
    }
    if (section === "environment") {
      const settings=status.environment.settings||{};
      let location={};
      try {location=JSON.parse(settings.planning_weather_location||"{}");} catch (_) {}
      if(!location||typeof location!=="object"||Array.isArray(location))location={};
      setSectionMarkup(section, node, `${context(section)}<div class="native-environment-summary"><dl>
        <div><dt>角色所在地</dt><dd>${esc(location.name||"尚未设置")}</dd></div>
        <div><dt>角色天气</dt><dd>${settings.planning_weather_enabled?"已开启":"已关闭"} · 同一角色的私聊共用</dd></div>
        <div><dt>天气信息时效</dt><dd>${esc(settings.planning_weather_max_age_minutes)} 分钟</dd></div>
      </dl>
        <div class="native-perception-actions"><button class="button small" type="button" data-shell-furniture="calendar">打开日程与规划</button>${refreshButton("刷新状态")}</div></div>`);
      return;
    }
    const sourceSection=section==="calendar"?"model":section;
    const draft = drafts[sourceSection], pending = !!draft.pending;
    const message = draft.stale ? errors.configuration_revision_conflict : notices[sourceSection] || "";
    if (section === "news") {
      setSectionMarkup(section, node, `${context(section)}${feedMarkup(status.news)}<div class="native-perception-actions">${refreshButton("刷新状态")}</div><p class="perception-save-status" role="status" aria-live="polite">${esc(message)}</p>`);
      return;
    }
    const specs=sourceSection==="model"?(section==="calendar"?fields.model.slice(0,calendarFieldCount):fields.model.slice(calendarFieldCount)):fields[section];
    const title=section==="calendar"?"日期与历法":({model:"来源标识与表达偏好"})[section];
    const budgetSpecs = section === "model"
      ? contextBudgetFields.filter(([name]) => Object.hasOwn(draft.values, name)) : [];
    const budgetsOpen = Boolean(node.querySelector?.("[data-native-context-budgets]")?.open
      || window.CompanionCollapsibleState?.isOpen?.("perception-native.context-budgets", false));
    const disabled = pending || busy ? "disabled" : "";
    const followUserBanner = section === "calendar" && status?.timezone_policy?.timezone_mode === "follow_user"
      ? `<div class="native-tz-callout" role="status" data-native-tz-callout="follow_user">`
        + `<span class="native-tz-callout-dot" aria-hidden="true"></span>`
        + `<span><strong>当前有效时区：${esc(status.timezone_policy.effective_role_timezone || status.timezone_policy.user_timezone || "Asia/Shanghai")}</strong>（跟随用户自动同步，下方独立城市时区暂停生效）</span></div>`
      : "";
    const formMarkup=`<form class="perception-settings-form native-perception-form" data-native-section="${sourceSection}">
      <div class="perception-settings-heading"><div><h4>${title}</h4></div>
        <div class="perception-settings-heading-actions">${refreshButton("刷新")}${draft.stale ? `<button class="button small" type="button" data-native-action="rebase" data-native-section="${sourceSection}" ${busy ? "disabled" : ""}>采用最新版本</button>` : ""}<button class="button primary small" type="submit" ${busy ? "disabled" : ""}>${pending ? "核对原保存" : "保存设置"}</button></div></div>
      ${sourceSection === "model" ? modelLayerBanner(section) : ""}${followUserBanner}
      <fieldset class="perception-settings-grid native-perception-fieldset" ${disabled}>${specs.filter(([name]) => !contextBudgetNames.has(name)).map(spec => field(sourceSection, spec, draft)).join("")}</fieldset>
      ${budgetSpecs.length ? `<details data-native-context-budgets data-collapsible-id="perception-native.context-budgets" ${budgetsOpen ? "open" : ""}><summary>私聊上下文取量（12 模块统一受安全上限约束）</summary>
        <p class="native-budget-caption">策略值与安全上限分离：你的设置会在超过安全上限或父级总预算时自动收敛，下方实时显示「你的设置 / 安全上限 / 实际生效」。</p>
        <fieldset class="perception-settings-grid native-perception-fieldset" ${disabled}>${budgetSpecs.map(spec => field(sourceSection, spec, draft)).join("")}</fieldset></details>` : ""}
      <p class="perception-save-status ${draft.stale ? "native-perception-warning" : ""}" role="status" aria-live="polite">${esc(message)}</p>
    </form>`;
    const disclosureOpenAttr = window.CompanionCollapsibleState?.openAttr?.(`perception-native.section:${section}`, true) ?? " open";
    setSectionMarkup(section, node, `${context(section)}<details class="perception-settings-disclosure" data-collapsible-id="perception-native.section:${esc(section)}"${disclosureOpenAttr}><summary><span>${title}</span></summary>${formMarkup}</details>`);
  }
  function render(options) { for (const section of ["environment","calendar","model","news"]) renderSection(section, options); }
  async function load(options = {}) {
    if (!anyConnected()) { unmount(); return; }
    const manual = options?.manual === true;
    if (!path || busy) return;
    if (loading) {
      if (manual && !refreshing) {
        refreshing = true;
        notices.load = "";
        for (const section of Object.keys(fields)) notices[section] = "";
        render();
      }
      return;
    }
    const ticket = ++generation;
    loading = true;
    refreshing = manual;
    notices.load = "";
    if (manual) {
      for (const section of Object.keys(fields)) notices[section] = "";
    }
    if (manual || !status) render();
    try {
      const layer = selectedLayer();
      const next = await api("GET", null, "", layer === "window" ? {layer: "window"} : undefined);
      if (active(ticket)) {
        merge(next);
        notices.load = "";
        for (const section of Object.keys(fields)) notices[section] = "";
        if (manual || refreshing) refreshedAt = formatClock();
      }
    } catch (failure) {
      if (active(ticket)) {
        notices.load = errors[failure.code || failure.message] || "读取失败，请重试。";
        const isBackgroundPoll = !manual && !refreshing && Boolean(status);
        if (isBackgroundPoll) {
          // Retain the last good snapshot on transient background poll failure so 4 sections never flash blank.
          for (const section of Object.keys(fields)) {
            notices[section] = `后台同步暂时失败，已保留上次显示：${notices.load}`;
          }
        } else {
          /* 手动刷新或首屏读取失败时清掉旧状态，避免把上一份环境、模型和资讯配置继续画成
             当前生效值。输入过但尚未保存的草稿留在内存，并在下一次成功读取时由
             merge() 按令牌核对；没有 status 时 publicSnapshot() 也会明确 ready:false。 */
          status = null;
          stateByScope.delete(cacheKey());
          for (const draft of Object.values(drafts)) {
            if (draft && (draft.touched?.size || draft.pending)) draft.stale = true;
          }
          for (const section of Object.keys(fields)) notices[section] = notices.load;
          publishStatus();
        }
      }
    } finally {
      if (active(ticket)) {
        const foreground = manual || refreshing;
        loading = false;
        refreshing = false;
        render({background: !foreground});
      }
    }
  }
  function timezone(value) {
    try { new Intl.DateTimeFormat("zh-CN", {timeZone:value}).format(); return true; } catch (_) { return false; }
  }
  function patch(section, draft) {
    const changes = {};
    for (const [name, , type] of fields[section]) {
      if (!draft.touched.has(name)) continue;
      let value = draft.values[name];
      if (type === "number") value = Number(value);
      if (value !== draft.original[name]) changes[name] = value;
    }
    if (section === "model") {
      if (changes.calendar_timezone && !timezone(changes.calendar_timezone)) throw new Error("请填写有效的对话日期时区。");
      if (typeof changes.guidance === "string" && new TextEncoder().encode(changes.guidance).length > 2048)
        throw new Error("感知表达偏好不能超过 2 KiB。");
    }
    if (section === "news" && Object.hasOwn(changes, "news_check_interval_minutes")
        && (!Number.isInteger(changes.news_check_interval_minutes) || changes.news_check_interval_minutes < 15
            || changes.news_check_interval_minutes > 1440)) throw new Error("资讯检查间隔应为 15 至 1440 分钟的整数。");
    if (section === "news") {
      const kind = changes.news_source_kind ?? draft.original.news_source_kind;
      const uid = String(changes.news_source_uid ?? draft.values.news_source_uid ?? "").trim();
      const url = String(changes.news_source_url ?? draft.values.news_source_url ?? "").trim();
      if (kind === "bilibili" && !/^[1-9][0-9]{0,19}$/.test(uid)) throw new Error("B 站来源需要填写十进制 UID。");
      if ((kind === "rss" || kind === "json") && !/^https:\/\/[^\s#]+$/i.test(url)) throw new Error("RSS / JSON 来源需要填写 HTTPS 地址。");
    }
    return changes;
  }
  async function save(section) {
    if (!path || !status || busy) return;
    if(section==="news"&&!selectedWindowRole())return;
    const draft = drafts[section];
    if (draft.stale) { notices[section] = errors.configuration_revision_conflict; renderSection(section); return; }
    if (!draft.pending) {
      let changes;
      try { changes = patch(section, draft); } catch (failure) { notices[section] = failure.message; renderSection(section); return; }
      if (!Object.keys(changes).length) { notices[section] = "没有待保存的修改。"; renderSection(section); return; }
      draft.pending = {operation_key:createOperationKey(), edit_token:draft.token, changes};
    }
    const ticket = ++generation;
    loading = false;
    refreshing = false;
    busy = true; notices[section] = "正在保存…"; render();
    try {
      const layer = selectedLayer();
      const payload = section === "model" && layer === "window"
        ? {section, layer: "window", command:draft.pending}
        : {section, command:draft.pending};
      const response = await api("POST", payload);
      if (!active(ticket)) return;
      if (!response.status || !checked(response.status)) throw error("invalid_response");
      merge(response.status, section);
      const setup = response.result?.health_setup;
      notices[section] = setup?.state === "warning"
        ? "已保存；" + (setup.message || "健康感知尚未完全就绪。")
        : setup?.enabled === true ? "已保存，健康感知已开启。" : "已保存。";
    } catch (failure) {
      if (!active(ticket)) return;
      if (failure.confirmed) {
        draft.pending = null;
        if (failure.code === "configuration_revision_conflict") draft.stale = true;
      }
      notices[section] = errors[failure.code || failure.message] || "保存未完成，请核对原请求。";
    } finally { if (active(ticket)) { busy = false; render(); } }
  }
  async function resetWindow(fieldNames = null) {
    if (!path || !status || busy) return;
    const ticket = ++generation;
    busy = true;
    notices.model = fieldNames ? "正在恢复跟随角色默认…" : "正在清除当前会话覆盖…";
    render();
    try {
      const body = {
        operation_key: createOperationKey(),
        ...(Array.isArray(fieldNames) && fieldNames.length ? {fields: fieldNames} : {}),
        layer: selectedLayer(),
      };
      const response = await api("POST", body, "/reset-window");
      if (!active(ticket)) return;
      if (!response.status || !checked(response.status)) throw error("invalid_response");
      merge(response.status, "model");
      const count = Array.isArray(response.result?.reset_fields) ? response.result.reset_fields.length : 0;
      notices.model = fieldNames && fieldNames.length === 1
        ? "已恢复跟随角色默认。"
        : count ? `已清除 ${count} 项会话覆盖并恢复跟随角色默认。` : "当前会话已与角色通用默认一致。";
    } catch (failure) {
      if (active(ticket)) notices.model = errors[failure.code || failure.message] || "恢复跟随角色失败，请刷新核对。";
    } finally { if (active(ticket)) { busy = false; render(); } }
  }
  async function diagnose() {
    if (!path || !status || busy || !selectedWindowRole()) return;
    const ticket = generation;
    busy = true; notices.news = "正在检查资讯源…"; render();
    try {
      const response = await api("POST", {}, "/news-diagnostic");
      if (!active(ticket)) return;
      if (!response.status || !checked(response.status)) throw error("invalid_response");
      merge(response.status);
      notices.news = response.diagnostic?.network_status === "configuration_error" ? "配置待修复。"
        : response.diagnostic?.failure ? "检查完成，来源返回错误。" : "检查完成。";
    } catch (failure) {
      if (active(ticket)) notices.news = errors[failure.code || failure.message] || "来源检查失败，请重试。";
    } finally { if (active(ticket)) { busy = false; render(); } }
  }
  function rebase(section) {
    const draft = drafts[section], latest = values(section, status[section]);
    for (const [name] of fields[section]) if (!draft.touched.has(name)) draft.values[name] = latest[name];
    draft.original = latest;
    draft.token = status[section].edit_token;
    draft.stale = false;
    draft.pending = null;
    notices[section] = "草稿仍在；请核对后保存。";
    renderSection(section);
  }
  function mount(places) {
    unmount({silent:true}); nodes = places; scope = product.scopeKey();
    abort = new AbortController();
    try {const role=selectedWindowRole()||product.role();path = product.hosted() && role?.perception_native_api
      ? relative(role.perception_native_api) : ""; }
    catch (failure) { path = ""; notices.load = failure.message; }
    const cached = path ? stateByScope.get(cacheKey()) : null;
    const currentEpoch = product.getMutationEpoch?.() || 0;
    const freshHydrated = Boolean(
      cached?.status
      && cached?.hydratedAt
      && (Date.now() - cached.hydratedAt < 15000)
      && (cached.mutationEpoch ?? 0) === currentEpoch
    );
    if (cached?.status && cached?.drafts) {
      status = cached.status;
      drafts = cached.drafts;
      publishStatus();
    }
    for (const [nodeName, section] of [["environment","environment"],["calendar","model"],["model","model"],["news","news"]]) {
      const node = nodes?.[nodeName]; if (!node) continue;
      node.addEventListener("input", event => {
        const input = event.target.closest("[data-native-field]");
        if (!input || !drafts[section]) return;
        const name = input.dataset.nativeField;
        drafts[section].values[name] = input.type === "checkbox" ? input.checked : input.value;
        drafts[section].touched.add(name);
        notices[section] = "";
        if (section === "model" && Object.hasOwn(budgetSpecsMeta, name)) {
          syncBudgetStrips(node, drafts[section]);
        }
      }, {signal:abort.signal});
      node.addEventListener("change", event => {
        const input = event.target.closest("[data-native-field]");
        if (!input || !drafts[section]) return;
        drafts[section].values[input.dataset.nativeField] = input.type === "checkbox" ? input.checked : input.value;
        drafts[section].touched.add(input.dataset.nativeField);
      }, {signal:abort.signal});
      node.addEventListener("submit", event => { event.preventDefault(); save(section); }, {signal:abort.signal});
      node.addEventListener("click", event => {
        const resetField = event.target.closest("[data-native-reset-field]")?.dataset.nativeResetField;
        if (resetField && section === "model") { event.preventDefault(); resetWindow([resetField]); return; }
        const feedToggleKey = event.target?.closest?.("[data-native-feed-toggle]")?.dataset?.nativeFeedToggle || "";
        if (feedToggleKey && section === "news") {
          if (expandedFeedItems.has(feedToggleKey)) expandedFeedItems.delete(feedToggleKey);
          else {
            expandedFeedItems.add(feedToggleKey);
            const items = Array.isArray(status?.news?.diagnostic?.items) ? status.news.diagnostic.items : [];
            const needsFull = items.some((it, idx) => String(it?.url || `${it?.title || "item"}:${idx}`) === feedToggleKey
              && it?.has_full_text === true && !String(it?.full_text || it?.body || "").trim());
            if (needsFull && !loading && !refreshing) void load({manual: true});
          }
          renderSection("news");
          const safeKey = feedToggleKey.replace(/\\/g, "\\\\").replace(/"/g, '\\"');
          node.querySelector?.(`[data-native-feed-toggle="${safeKey}"]`)?.focus?.({preventScroll:true});
          return;
        }
        const action = event.target.closest("[data-native-action]")?.dataset.nativeAction;
        if (action === "refresh") load({manual: true});
        if (action === "rebase") rebase(section);
        if (action === "reset-window" && section === "model") resetWindow(null);
        if (action === "diagnose" && section === "news") diagnose();
      }, {signal:abort.signal});
    }
    render();
    if (!freshHydrated) load();
    /* 后台同步独立于页面操作：来源抓取完成后，当前打开的页面也应自动看到
       最新日报/资讯，不能要求用户手动刷新整个拓展页。页面隐藏时暂停轮询，
       重新回到前台后立即读取一次。 */
    const schedule = typeof window.setInterval === "function" ? window.setInterval.bind(window)
      : (typeof setInterval === "function" ? setInterval : null);
    if (schedule && typeof document !== "undefined") refreshTimer = schedule(() => {
      if (!anyConnected()) { unmount(); return; }
      if (typeof document !== "undefined" && document.visibilityState === "hidden") return;
      if (busy || loading) return;
      load();
    }, 30000);
    const onVisibility = () => {
      if (!anyConnected()) { unmount(); return; }
      if (document.visibilityState === "visible" && !busy && !loading) load();
    };
    if (typeof document !== "undefined" && typeof document.addEventListener === "function")
      document.addEventListener("visibilitychange", onVisibility, {signal:abort.signal});
  }
  function unmount(options = {}) {
    generation++; abort?.abort(); abort = null;
    if (refreshTimer !== null) {
      const cancel = typeof window.clearInterval === "function" ? window.clearInterval.bind(window)
        : (typeof clearInterval === "function" ? clearInterval : null);
      if (cancel) cancel(refreshTimer);
      refreshTimer = null;
    }
    nodes = null; path = ""; scope = ""; status = null; drafts = {}; notices = {}; busy = false; loading = false; refreshing = false; refreshedAt = "";
    sectionMarkupCache = {};
    expandedFeedItems.clear();
    if (!options?.silent) publishStatus();
  }
  /* 页面级未保存守卫（page-guards.js）用：只要有一段还有改过但没提交的字段就算脏。
     感知页的草稿按分段存在内存里，切分段能留住，切页就会随工作区卸载——
     所以离开前必须问一声。 */
  function isDirty() {
    return Object.values(drafts || {}).some(draft => {
      if (!draft || !draft.touched || !draft.touched.size) return false;
      return [...draft.touched].some(name => String(draft.values?.[name]) !== String(draft.original?.[name]));
    });
  }
  function changedFields() {
    return Object.entries(drafts).flatMap(([section, draft]) => (fields[section] || [])
      .filter(([name]) => draft.touched?.has(name) && String(draft.values?.[name]) !== String(draft.original?.[name]))
      .map(([, label]) => label));
  }
  async function saveBeforeLeave() {
    for (const [section, draft] of Object.entries(drafts)) {
      if (![...(draft.touched || [])].some(name => String(draft.values[name]) !== String(draft.original[name]))) continue;
      if (draft.pending) return {error:'上次保存结果待核对，请在感知配置中核对原请求。'};
      await save(section);
      if (drafts[section]?.pending || drafts[section]?.stale) return {error:notices[section] || '保存尚未确认。'};
    }
    return !isDirty() ? true : {error:Object.values(notices).find(Boolean) || '感知配置未保存，请回到配置中检查。'};
  }
  function discardChanges() {
    if (busy) return {error:'感知配置正在处理，请稍后切换。'};
    for (const draft of Object.values(drafts)) {
      draft.values = {...draft.original}; draft.touched = new Set();
    }
    rememberState(); render();
    return true;
  }
  /* 全局搜索用：感知页自己的字段表（日期、节假日、农历、黄历、平台标识等）。
     这一组不在 config-editor 的 spec 里，此前整组搜不到。
     日历字段落在「时空与环境 / 日期与历法」（#nativeCalendarWorkspace），
     后 4 项落在「模型能力 / 对话感知与表达偏好」（#nativeModelWorkspace），搜索分区必须与真实 DOM 一致。
     「资讯」段的字段其实是主动联系的 news.*，spec 里已经能搜到，这里不再重复索引。 */
  const calendarFieldNames = new Set(fields.model.slice(0, calendarFieldCount).map(([name]) => name));
  function routeForField(field = "", section = "") {
    const name = String(field || "");
    const isCalendar = section === "environment" || calendarFieldNames.has(name);
    return isCalendar
      ? Object.freeze({
          next: "manage", tab: "perception",
          perceptionTab: "config-environment:perception-detail-calendar",
          perceptionSection: "environment", perceptionField: name,
          root: "#nativeCalendarWorkspace", fieldAttr: "data-native-field",
        })
      : Object.freeze({
          next: "manage", tab: "perception",
          perceptionTab: "config-models:perception-detail-context",
          perceptionSection: "models", perceptionField: name,
          root: "#nativeModelWorkspace", fieldAttr: "data-native-field",
        });
  }
  function searchEntries() {
    return (fields.model || []).map(([field, label, , help]) => {
      const isCalendar = calendarFieldNames.has(field);
      return {
        group: "conversation.perception", groupTitle: "感知", field,
        label: label || field, help: help || "",
        aliases: field === "calendar_timezone" ? ["日历时区", "历法时区", "节气时区"] : [],
        section: isCalendar ? "environment" : "models",
        sectionTitle: isCalendar ? "日期与历法" : "模型与表达",
        sectionCount: 2,
      };
    });
  }
  function hydrate(nextStatus, expectedPath = "") {
    if (!nextStatus || !checked(nextStatus)) return null;
    const prevScope = scope, prevPath = path;
    const resolvedScope = scope || product.scopeKey?.() || "";
    const role = selectedWindowRole() || product.role?.();
    let resolvedPath = expectedPath || path;
    if (!resolvedPath && role?.perception_native_api) {
      try { resolvedPath = relative(role.perception_native_api); } catch (_) {}
    }
    scope = resolvedScope;
    path = resolvedPath;
    merge(nextStatus);
    if (anyConnected()) render({background: true});
    const snap = publicSnapshot();
    if (!anyConnected()) {
      scope = prevScope;
      path = prevPath;
    }
    return snap;
  }
  function cachedStatus(expectedPath = "") {
    const currentScope = product.scopeKey?.() || "";
    if (status && (!scope || scope === currentScope) && (!expectedPath || expectedPath === path)) return status;
    const candidatePath = expectedPath || path;
    if (!candidatePath) return null;
    const keyScope = scope || currentScope;
    return stateByScope.get(`${keyScope}:${candidatePath}`)?.status || null;
  }
  return {mount, unmount, refresh:load, hydrate, cachedStatus, searchEntries, routeForField, isDirty, changedFields, saveBeforeLeave, discardChanges, CALENDAR_FIELDS, subscribe(listener) {
    if (typeof listener !== "function") return () => {};
    subscribers.add(listener); listener(publicSnapshot());
    return () => subscribers.delete(listener);
  }};
})();
