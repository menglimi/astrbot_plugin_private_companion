"use strict";
window.CompanionExpressionSignalsPage = (() => {
  const PREFIX = "/astrbot_plugin_private_companion/";
  const DIMENSION = {
    sentence_rhythm: "句读节奏", emoji: "表情符号", punctuation: "标点",
    directness: "直接程度", diction: "措辞", formatting: "排版", other: "其他",
  };
  const CHANNEL = {private:"私聊", group:"群聊", proactive:"主动消息", qzone:"QQ 空间", tts:"语音"};
  const RELATIONSHIP = {stranger:"陌生", familiar:"熟悉", close:"亲近", any:"不限"};
  const EMOTION = {normal:"常态", positive:"积极", low:"低落", guarded:"谨慎", any:"不限"};
  const INTENT = {acknowledgement:"确认接话", question:"提问", request:"请求", help:"求助", comfort:"安慰",
    play:"玩笑", tease:"打趣", intimacy:"亲昵", boundary:"边界", emotion:"情绪表达", casual:"闲聊",
    proactive:"主动联系", any:"不限"};
  const STATE_FILTERS = [["pending", "待审"], ["active", "已启用"], ["retired", "已停用"], ["rejected", "已拒绝"]];
  /* 学习库的主分类只有两类：情境表达和语法句式。dimension 是二级统计，
     只用于排查「这条规则偏向措辞还是句法」，不再当成页面主筛选。 */
  const KIND_FILTERS = [["all", "全部"], ["style", "情境表达"], ["grammar", "语法句式"]];
  const kindOf = item => item?.expression?.kind === "grammar" ? "grammar"
    : item?.expression?.kind === "style" ? "style"
      : item?.dimension === "sentence_rhythm" ? "grammar" : "style";
  const FILTERS = [
    ["all", "全部"], ...Object.entries(DIMENSION),
  ];
  const RETIRE_REASONS = {
    capacity_auto_evict: "规则库达上限时按低频低分软归档，点击「恢复启用」可随时找回。",
  };
  const ERRORS = {
    bridge_unavailable: "页面连接暂不可用，请重新读取。",
    bridge_timeout: "页面连接超时，请重新读取。",
    expression_query_invalid: "规则筛选条件无效，请重新读取。",
    expression_revision_invalid: "请填写适用情境、具体说法或句式及使用方式。",
    expression_capacity_reached: "规则库已满，可先停用暂时不用的规则。",
    expression_duplicate_rule: "已有相同情境与说法的规则，请先合并或停用其中一条。",
    expression_view_stale: "规则已有变化，请重新读取后再操作。",
    expression_sample_changed: "依据原文已不可读取，无法完成这个操作。",
    expression_rule_review_revoked: "样本审批已撤回或驳回，规则不再注入。",
    expression_rule_window_rotated: "该会话窗口已轮换，之后不再注入；停用后无法恢复。",
    expression_signal_unavailable: "表达规则已不在原数据来源内。",
    expression_decided: "规则状态已经改变，请重新读取。",
    expression_pack_invalid: "分享包格式无效或版本不受支持。",
    expression_import_stale: "导入目标或规则库已变化，请重新预览。",
    expression_export_limit: "单次最多导出 200 条规则，请选择部分规则。",
    expression_export_invalid: "请选择不超过 200 条有效规则。",
    expression_export_empty: "没有来源仍有效的已启用规则可导出。",
    expression_operation_conflict: "导入操作编号已用于其他分享包，请重新预览。",
    expression_group_context_required: "该群还没有可用于表达学习的对话，先在该群正常聊一次再读取。",
    role_binding_missing: "这个来源还没有绑定角色，先在对应会话里正常聊一次，或重新读取角色与会话。",
    group_reply_target_required: "这个群目标与当前账号或角色不匹配，请重新读取角色与会话。",
    staging_not_initialized: "角色数据尚未加载，请重新读取。",
    staging_host_terminated: "陪伴服务已停止，请重新读取。",
    dashboard_identity_required: "当前登录状态不可用，请重新打开陪伴小屋。",
  };
  const e = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
  const relative = value => typeof value === "string" && value.startsWith(PREFIX) ? value.slice(PREFIX.length) : "";
  const errorCode = value => typeof value === "string" && /^[a-z][a-z0-9_]{2,80}$/.test(value) ? value : "";
  const reason = value => ERRORS[errorCode(value)] || "原始依据已不可读取。";
  const formatTime = value => typeof value === "string" && Number.isFinite(Date.parse(value))
    ? new Date(value).toLocaleString("zh-CN", {hour12: false, month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit"})
    : "时间未知";
  const formatClock = (date = new Date()) => `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}:${String(date.getSeconds()).padStart(2, "0")}`;
  const operationKey = action => `expression-${action}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  const MAX_REFRESH_PAGES = 10;

  let root = null;
  let mountTicket = 0;
  let readTicket = 0;
  let apiBase = "";
  let scopeKey = "";
  let sources = [];
  let getSourcesFn = null;
  let importSourceKey = "";
  let filter = "all";
  let stateFilter = "active";
  let pages = {};
  let items = [];
  let capacity = null;
  let capacityBySource = {};
  let rotatedBySource = {};
  let rotatedRules = 0;
  let countsBySource = {};
  let kindCountsBySource = {};
  let busy = false;
  let refreshing = false;
  let refreshedAt = "";
  let writing = false;
  let notice = "";
  let error = false;
  let readIssues = [];
  let confirming = null;
  let transferOpen = false;
  let transferBusy = false;
  let transferNotice = "";
  let transferError = false;
  let dedupeOpen = false;
  let dedupeBusy = false;
  let dedupeAction = "";
  let dedupePreview = null;
  let dedupeNotice = "";
  let dedupeError = false;
  let importJSON = "";
  let importPreview = null;
  let exportPackage = null;
  let selectedExportIds = new Set();
  let editor = null;
  let kindFilter = "all";
  let sourceFilter = "all";
  let pendingUpdate = false;
  let autoLoader = null;
  let appendError = false;
  let lastVisibleCount = 0;
  let lastActiveTotal = 0;
  let lastRemainingCount = 0;
  function destroyAutoLoader() {
    try { autoLoader?.destroy?.(); } catch (_) {}
    autoLoader = null;
  }
  function syncAutoLoader(visibleCount, activeTotal, remainingCount) {
    lastVisibleCount = visibleCount;
    lastActiveTotal = activeTotal;
    lastRemainingCount = remainingCount;
    const host = root?.querySelector?.("[data-signal-autoscroll]");
    if (!host || !window.CompanionAutoScroll) { destroyAutoLoader(); return; }
    if (!autoLoader) {
      autoLoader = window.CompanionAutoScroll.mount({
        host,
        hasMore: () => hasMore(),
        isLoading: () => Boolean(busy || writing),
        hasError: () => appendError,
        errorMessage: () => appendError ? (notice || "加载更多失败，已保留当前规则。") : "",
        loadedCount: () => lastVisibleCount,
        totalCount: () => lastActiveTotal,
        cursor: () => Object.entries(pages).map(([sk, byState]) => [
          sk,
          Object.entries(byState || {}).map(([st, value]) => `${st}:${value.cursor || ""}:${value.done ? 1 : 0}`).sort(),
        ]).sort(),
        itemLabel: "条规则",
        manualButtonAttrs: () => ({"data-signal-more": "", ...(busy ? {disabled: ""} : {})}),
        manualButtonLabel: () => lastRemainingCount > 0 ? `加载更多（剩余 ${lastRemainingCount} 条）` : "加载更多",
        onLoadMore: () => read(mountTicket, "append"),
        onRetry: () => { appendError = false; return read(mountTicket, "append"); },
      });
    } else {
      autoLoader.refresh(host);
    }
  }

  function normalizeSources(candidates) {
    if (!Array.isArray(candidates)) return [];
    return candidates.map((source, index) => {
      const value = relative(source?.replyApi);
      return value ? {...source,
        key: String(source.key || source.scopeKey || value || index),
        scopeKey: source.scopeKey || source.key || "", apiBase: value} : null;
    }).filter(Boolean);
  }
  /* 每个 (来源, 状态) 一份分页记录：`pageCount` 记录已加载页数，刷新时沿实时游标
     从首页顺读回同一页数，完整成功时以服务端返回权威替换。 */
  function pageState(existingPages = {}) {
    const states = [stateFilter === "active" ? "adopted" : stateFilter];
    return Object.fromEntries(sources.map(source => [source.key,
      Object.fromEntries(states.map(state => {
        const previous = existingPages[source.key]?.[state];
        return [state, previous || {items: [], cursors: [""], pageCount: 1, cursor: "", done: false, loaded: false}];
      }))]));
  }
  function syncSources() {
    if (typeof getSourcesFn !== "function") return;
    try {
      const latest = normalizeSources(getSourcesFn());
      if (!latest.length && !sources.length) return;
      sources = latest;
      apiBase = sources[0]?.apiBase || "";
      scopeKey = sources[0]?.scopeKey || "";
      if (!sources.some(source => source.key === importSourceKey)) importSourceKey = sources[0]?.key || "";
      if (sourceFilter !== "all" && !sources.some(source => source.key === sourceFilter)) sourceFilter = "all";
      const activeKeys = new Set(sources.map(source => source.key));
      pages = pageState(pages);
      for (const map of [capacityBySource, rotatedBySource, countsBySource, kindCountsBySource]) {
        for (const key of Object.keys(map)) if (!activeKeys.has(key)) delete map[key];
      }
    } catch (_) {}
  }
  /* 仅用于部分读取失败（partial）时保留未成功续读的旧行；完整读取成功时直接以服务端结果替换。 */
  function mergeRows(previous, incoming) {
    const merged = previous.slice();
    const positions = new Map(merged.map((row, position) => [row._key, position]));
    incoming.forEach(row => {
      const position = positions.get(row._key);
      if (position === undefined) {positions.set(row._key, merged.length); merged.push(row);}
      else merged[position] = row;
    });
    return merged;
  }
  function dedupeRows(rows) {
    const seen = new Set();
    return rows.filter(row => {
      if (seen.has(row._key)) return false;
      seen.add(row._key); return true;
    });
  }
  /* 阅读位置：列表本身不滚动（整页滚），所以记住窗口位置，重读完成后复位。
     `#homeShell{overflow-anchor:none}` 关掉了浏览器的滚动锚定，页面得自己补。 */
  function rememberScroll() {
    return typeof window.scrollY === "number" && Number.isFinite(window.scrollY) ? window.scrollY : null;
  }
  function restoreScroll(value) {
    if (value === null || typeof window.scrollTo !== "function") return;
    if (Math.abs((Number(window.scrollY) || 0) - value) <= 1) return;
    window.scrollTo(0, value);
  }
  const sourceLabel = source => source?.label || "未命名范围";
  /* page bridge 只带 message 的旧形态也要能认出机器码；来源名优先用 broker
     回填的标签，它对应本次请求实际选择的目标与角色。 */
  const issueCode = problem => errorCode(problem?.code) || errorCode(problem?.message) || "";
  const issueLabel = (source, problem) => {
    const supplied = typeof problem?.sourceLabel === "string" ? problem.sourceLabel.trim() : "";
    return supplied.slice(0, 160) || sourceLabel(source);
  };
  const selectedImportSource = () => sources.find(source => source.key === importSourceKey) || sources[0] || null;
  function mounted(current = mountTicket) { return !!root?.isConnected && current === mountTicket; }
  async function bounded(promise) {
    let timer;
    try {
      return await Promise.race([promise, new Promise((_, reject) => {
        timer = setTimeout(() => reject(Object.assign(new Error("bridge_timeout"), {code: "bridge_timeout"})), 15000);
      })]);
    } finally { clearTimeout(timer); }
  }
  async function api(method, route, body) {
    const product = window.CompanionProduct;
    const bridge = product?.bridgeNow?.() || await product?.bridgeFor?.();
    if (!bridge?.apiGet) throw Object.assign(new Error("bridge_unavailable"), {code: "bridge_unavailable"});
    const response = await bounded(method === "GET" ? bridge.apiGet(route, body) : bridge.apiPost(route, body));
    if (response?.status === "error") {
      const detail = response.data && typeof response.data === "object" ? response.data : {};
      throw Object.assign(new Error(response.message || detail.code || "request_failed"), {code: errorCode(detail.code || response.code || response.message)});
    }
    let value = response;
    if (response?.status === "ok" && response.data !== undefined) value = response.data;
    else if (response?.data !== undefined && response?.status === undefined) value = response.data;
    value = product?.unwrap ? product.unwrap(value) : value;
    if (value?.status === "error") {
      const detail = value.data && typeof value.data === "object" ? value.data : {};
      throw Object.assign(new Error(value.message || detail.code || "request_failed"), {code: errorCode(detail.code || value.code || value.message)});
    }
    if (value?.status === "ok" && value.data !== undefined) value = value.data;
    if (!value || typeof value !== "object") throw Object.assign(new Error("invalid_response"), {code: "invalid_response"});
    return value;
  }
  function queryFor(state, cursor) {
    const query = {state, limit: 50};
    if (filter !== "all") query.dimension = filter;
    if (kindFilter !== "all") query.kind = kindFilter;
    if (cursor) query.after_id = cursor;
    return query;
  }
  function formatUnavailableNotice(unavailableIssues) {
    const labels = unavailableIssues.map(issue => `「${issue.label}」`);
    if (labels.length === 1) return `${labels[0]}还没有可读取的表达学习记录，已显示其他来源。`;
    if (labels.length === 2) return `${labels[0]}、${labels[1]}还没有可读取的表达学习记录，已显示其他来源。`;
    return `${labels[0]}、${labels[1]}等 ${labels.length} 个来源还没有可读取的表达学习记录，已显示其他来源。`;
  }
  function authoritativeKindCounts() {
    const activeSources = sourceFilter === "all" ? sources : sources.filter(source => source.key === sourceFilter);
    const hasServerCounts = activeSources.some(source => {
      const value = kindCountsBySource[source.key];
      return value && typeof value === "object";
    });
    if (!hasServerCounts) {
      return {
        all: items.length,
        style: items.filter(item => kindOf(item) === "style").length,
        grammar: items.filter(item => kindOf(item) === "grammar").length,
      };
    }
    let style = 0, grammar = 0;
    for (const source of activeSources) {
      const reported = kindCountsBySource[source.key];
      if (reported && typeof reported === "object") {
        style += Math.max(0, Number(reported.style) || 0);
        grammar += Math.max(0, Number(reported.grammar) || 0);
      } else {
        const fallbackRows = Object.values(pages[source.key] || {}).flatMap(entry => entry.items || []);
        style += fallbackRows.filter(item => kindOf(item) === "style").length;
        grammar += fallbackRows.filter(item => kindOf(item) === "grammar").length;
      }
    }
    return {all: style + grammar, style, grammar};
  }
  function rebuildItems() {
    const seen = new Set();
    /* 跨来源按 signal_id 去重：同一条规则可能被同一角色的多个窗口同时列出，并排两张
       一模一样的卡（各带一个可用按钮）只会让人以为规则重复了。
       但只对「全部来源」生效——筛到某个来源时必须保留该来源自己的那一份，
       否则幸存的总是来源顺序里的第一张，筛第二个来源会看到空列表。 */
    const crossSource = sourceFilter === "all";
    items = Object.values(pages).flatMap(page => Object.values(page).flatMap(state => state.items))
      .filter(item => sourceFilter === "all" || item._source.key === sourceFilter)
      .filter(item => {
        const id = crossSource ? String(item?.signal_id || item?._key || "") : String(item?._key || "");
        if (!id || seen.has(id)) return false;
        seen.add(id); return true;
      }).sort((left, right) => {
      const pinDiff = Number(Boolean(right.pinned)) - Number(Boolean(left.pinned));
      if (pinDiff) return pinDiff;
      const a = Date.parse(left.decided_at || left.created_at || "") || 0;
      const b = Date.parse(right.decided_at || right.created_at || "") || 0;
      return b - a || String(right.signal_id).localeCompare(String(left.signal_id));
    });
  }
  function hasMore() { return Object.values(pages).some(page => Object.values(page).some(value => value.cursor && !value.done)); }
  /* 同一条规则可能被两个来源重复列出；按 signal_id 去重后再相加，
     和卡片按规则身份展示的口径一致。 */
  function rotatedRuleCount() {
    const idsBySource = new Map();
    for (const [sourceKey, states] of Object.entries(pages)) {
      for (const value of Object.values(states)) {
        for (const item of value.items) {
          if (item.unavailable_reason !== "expression_rule_window_rotated") continue;
          const signal = String(item.signal_id || "");
          if (!signal) continue;
          if (!idsBySource.has(sourceKey)) idsBySource.set(sourceKey, new Set());
          idsBySource.get(sourceKey).add(signal);
        }
      }
    }
    const counted = new Set();
    let total = 0;
    for (const source of sources) {
      const reported = Number.isInteger(rotatedBySource[source.key]) ? rotatedBySource[source.key] : 0;
      const ids = idsBySource.get(source.key) || new Set();
      let duplicates = 0;
      for (const signal of ids) if (counted.has(signal)) duplicates += 1;
      total += Math.max(0, reported - duplicates);
      for (const signal of ids) counted.add(signal);
    }
    return total;
  }
  /* 需要读哪些页：
       reset   每个 (来源,状态) 只读第 1 页；
       append  只读「还有下一页」的那几页，游标各取各的；
       refresh 从首页沿实时游标重读已加载的页数（`pageCount`），不丢失已加载页也消除游标漂移。 */
  function pagesToRead(mode) {
    const wanted = [];
    sources.forEach(source => Object.entries(pages[source.key] || {}).forEach(([state, page]) => {
      if (mode === "reset") { wanted.push({source, state, append: false, startCursor: "", rounds: 1}); return; }
      if (mode === "append") {
        if (page.cursor && !page.done) wanted.push({source, state, append: true, startCursor: page.cursor, rounds: 1});
        return;
      }
      const rounds = page.loaded ? Math.max(1, Number(page.pageCount) || page.cursors.length || 1) : 1;
      wanted.push({source, state, append: false, startCursor: "", rounds});
    }));
    return wanted;
  }
  /* 按模式逐页读：refresh 从首页沿实时 next_cursor 续读 `rounds` 页；
     中途某页失败时停在该页并标记 failure，保留前缀与旧行。 */
  async function readChain(source, state, options = {}) {
    const append = options.append === true;
    const rounds = append ? 1 : Math.min(MAX_REFRESH_PAGES, Math.max(1, Number(options.rounds) || 1));
    const rows = [], used = [];
    let cursor = append ? (options.startCursor || "") : "";
    let next = "", meta = null, failure = null, unavailable = "";
    for (let round = 0; round < rounds; round += 1) {
      let page;
      try {
        page = await api("GET", source.apiBase + "/style", queryFor(state, cursor));
      } catch (problem) {
        const code = issueCode(problem);
        failure = {code, label: issueLabel(source, problem), detail: reason(code || problem?.message)};
        break;
      }
      if (!Array.isArray(page.items)) {
        failure = {code: "invalid_response", label: sourceLabel(source), detail: reason("invalid_response")};
        break;
      }
      if (!meta) meta = page;
      if (typeof page.unavailable_reason === "string" && page.unavailable_reason) {
        unavailable = page.unavailable_reason;
        break;
      }
      used.push(cursor);
      rows.push(...page.items.map(item => ({...item, _state: state, _source: source,
        _key: source.key + "::" + item.signal_id})));
      const nextCursor = typeof page.next_cursor === "string" && page.next_cursor ? page.next_cursor : "";
      next = nextCursor === cursor ? "" : nextCursor;
      if (!next) break;
      cursor = next;
    }
    return {source, state, rows, next, used, meta, failure, unavailable};
  }
  /* 读取有三种模式：
       reset   换筛选/状态/首次挂载：重建页记录，只读第 1 页；
       append  「加载更多」：往后读一页并追加；
       refresh 重新读取 / 写操作后 / 跨工作区通知：同步最新来源并沿实时游标重读已加载页数，
               完整读取成功时以服务端返回权威替换，部分失败时仅保留失败来源旧行并明示。 */
  async function read(current = mountTicket, options = {}) {
    const mode = typeof options === "string" ? options
      : options.append === true ? "append" : options.mode || "reset";
    const reset = mode === "reset";
    const manual = typeof options === "object" && options?.manual === true;
    if (!mounted(current) || writing || editor || (!reset && busy)) return false;
    if (mode === "refresh") syncSources();
    if (!sources.length) {
      busy = false; refreshing = false; items = []; rebuildItems();
      notice = "没有可读取的表达规则来源。"; error = true; render();
      return false;
    }
    const request = ++readTicket;
    const requestedFilter = filter;
    const requestedKindFilter = kindFilter;
    const requestedStateFilter = stateFilter;
    const anchor = reset ? null : rememberScroll();
    if (reset) {
      pages = pageState(); items = []; capacity = null; capacityBySource = {}; rotatedBySource = {};
      rotatedRules = 0; countsBySource = {}; kindCountsBySource = {}; confirming = null; notice = ""; error = false;
      readIssues = []; selectedExportIds = new Set(); refreshedAt = "";
    } else if (manual) {
      notice = ""; error = false;
    }
    const requestsToRead = pagesToRead(mode);
    if (!requestsToRead.length) { busy = false; refreshing = false; rebuildItems(); render(); return true; }
    busy = true; refreshing = mode === "refresh"; render();
    const results = await Promise.allSettled(requestsToRead.map(({source, state, append, startCursor, rounds}) =>
      readChain(source, state, {append, startCursor, rounds})));
    if (!mounted(current) || request !== readTicket || requestedFilter !== filter
        || requestedKindFilter !== kindFilter || requestedStateFilter !== stateFilter) return false;
    const discovered = [];
    results.forEach((result, index) => {
      const {source, state} = requestsToRead[index];
      const target = pages[source.key]?.[state];
      if (!target) return;
      if (result.status === "rejected") {
        const code = issueCode(result.reason);
        discovered.push({kind: "error", label: issueLabel(source, result.reason), code,
          detail: reason(code || result.reason?.message)});
        return;
      }
      const value = result.value;
      if (value.unavailable) {
        const code = errorCode(value.unavailable);
        discovered.push({kind: "unavailable", label: sourceLabel(source), code,
          detail: reason(code || value.unavailable)});
        if (reset || mode === "refresh") {
          target.items = []; target.cursors = [""]; target.pageCount = 1;
          target.cursor = ""; target.done = true; target.loaded = true;
        }
        return;
      }
      if (value.failure) {
        discovered.push({kind: "error", label: value.failure.label, code: value.failure.code,
          detail: value.failure.detail});
        /* 首页就没读到：旧行、旧游标与页数都不动，避免把已显示的列表清空。 */
        if (!value.used.length) return;
      }
      const page = value.meta;
      if(page?.counts && typeof page.counts==="object") countsBySource[source.key]=page.counts;
      if(page?.kind_counts && typeof page.kind_counts==="object") kindCountsBySource[source.key]=page.kind_counts;
      if (page?.capacity && Number.isInteger(page.capacity.active) && Number.isInteger(page.capacity.limit)) {
        capacityBySource[source.key] = page.capacity;
      }
      if (Number.isInteger(page?.rotated_rules)) {
        rotatedBySource[source.key] = page.rotated_rules;
      }
      if (Number.isInteger(page.legacy_orphan_count) && page.legacy_orphan_count > 0) {
        discovered.push({kind: "legacy", label: sourceLabel(source), code: "legacy_expression_scope",
          count: page.legacy_orphan_count,
          detail: `${page.legacy_orphan_count} 条旧版群规则保存在旧作用域，暂未生效；需要单独迁移后才能读取和生效。`});
      }
      if (reset) {
        target.items = dedupeRows(value.rows);
        target.cursors = value.used.length ? value.used.slice() : [""];
        target.pageCount = Math.max(1, target.cursors.length);
      } else if (mode === "append") {
        target.items = dedupeRows(target.items.concat(value.rows));
        target.cursors = target.cursors.concat(value.used);
        target.pageCount = Math.max(1, target.cursors.length);
      } else if (value.failure) {
        /* 链中某页失败时保留原有页数与未重读到的后页：下次刷新继续把所有已加载页补齐。 */
        target.items = mergeRows(target.items, value.rows);
      } else {
        /* 完整读取成功：以服务端返回权威替换，外部停用/删除的规则即时消失。 */
        target.items = dedupeRows(value.rows);
        target.cursors = value.used.length ? value.used.slice() : [""];
        target.pageCount = Math.max(1, target.cursors.length);
      }
      if (!value.failure) {
        target.cursor = value.next;
        target.done = !target.cursor;
      }
      target.loaded = true;
    });
    const capacities=Object.values(capacityBySource);
    capacity=capacities.length?capacities.reduce((total,value)=>({active:total.active+value.active,limit:total.limit+value.limit}),{active:0,limit:0}):null;
    rebuildItems();
    rotatedRules = rotatedRuleCount();
    busy = false;
    refreshing = false;
    readIssues = (reset || mode === "refresh") ? discovered : readIssues.concat(discovered.filter(issue =>
      !readIssues.some(existing => existing.kind === issue.kind && existing.label === issue.label)));
    /* 勾选与确认条跟着刷新走：状态已经变了的规则可能不再出现在当前列表里。 */
    if (!reset) {
      const present = new Set(items.map(item => item._key));
      if (selectedExportIds.size) selectedExportIds = new Set([...selectedExportIds].filter(key => present.has(key)));
      if (confirming && !present.has(confirming)) confirming = null;
    }
    const failedCount = readIssues.filter(issue => issue.kind === "error").length;
    const unavailableIssues = readIssues.filter(issue => issue.kind === "unavailable");
    const unavailableCount = unavailableIssues.length;
    const legacyRules = readIssues.filter(issue => issue.kind === "legacy")
      .reduce((total, issue) => total + (Number(issue.count) || 0), 0);
    const appendFailed = mode === "append" && discovered.some(issue => issue.kind === "error");
    if (failedCount) {
      notice = failedCount === sources.length
        ? "全部来源都没有读取成功，请检查来源配置后重新读取。"
        : `${sources.length} 个来源中 ${failedCount} 个读取失败，已显示可用记录。`;
      error = true;
      if (appendFailed) appendError = true;
    } else if (legacyRules) {
      notice = `${legacyRules} 条旧版群规则保存在旧作用域，暂未生效。`;
      error = false;
      appendError = false;
    } else if (unavailableCount) {
      /* 全部来源都不可读时没有「其他来源」可言，别给一句自相矛盾的提示。 */
      notice = unavailableCount === sources.length
        ? "全部来源都还没有可读取的表达学习记录。"
        : formatUnavailableNotice(unavailableIssues);
      error = false;
      appendError = false;
    } else if (!reset) {
      /* 刷新成功后把上一轮的失败提示收掉。 */
      notice = ""; error = false; appendError = false;
    } else {
      appendError = false;
    }
    if (manual && failedCount === 0) refreshedAt = formatClock();
    render();
    if (anchor !== null) restoreScroll(anchor);
    if (pendingUpdate && mounted(current)) { pendingUpdate = false; void read(current, "refresh"); }
    return failedCount < sources.length;
  }
  function renderEvidence(item) {
    const evidence = Array.isArray(item.evidence) ? item.evidence : [];
    if (!evidence.length || item.unavailable_reason) return "";
    const snapshot = item.evidence_snapshot
      ? '<p class="lh-signal-evidence-note">依据为学习时保存的摘录；原消息可能已被清理。</p>' : "";
    return `${snapshot}<details class="lh-signal-evidence"><summary>依据 · ${evidence.length} 条</summary><ol>${evidence.slice(0, 8).map(entry => `<li>${e(entry)}</li>`).join("")}</ol></details>`;
  }
/* 窗口轮换只结束这条规则的可注入范围，依据本身没有被撤回；按状态说明现在
     还能做什么，不承诺之后会恢复，也不把停用说成能释放容量。 */
  function rotatedNote(item) {
    if (item.state === "adopted") return "该会话窗口已轮换，之后不再注入；停用后无法恢复。";
    if (item.state === "pending") return "该会话窗口已轮换，这条候选无法采纳；可拒绝移除。";
    if (item.state === "retired") return "该会话窗口已轮换，之后不再注入，也无法恢复启用。";
    return "该会话窗口已轮换。";
  }
  /* 依据不可读不代表规则一定还会注入；后端给了 injectable 就按它分别说明继续
     生效或不会注入，还没给出这个字段时保持「依据不可读不影响规则生效」的旧措辞。 */
  function unavailableNote(item) {
    const actions = Array.isArray(item.actions) ? item.actions : [];
    if (item.injectable !== false) {
      if (item.state === "adopted") return "依据原文不可读取，不影响这条规则继续生效，仍可停用。";
      if (item.state === "pending") return "依据原文不可读取，这条候选只能拒绝。";
      if (item.state === "retired") return "依据原文不可读取，无法恢复启用。";
      return "依据原文不可读取，不影响这条规则继续生效。";
    }
    if (item.state === "adopted") {
      return actions.includes("retire")
        ? "依据原文不可读取，这条规则不会注入；可停用。"
        : "依据原文不可读取，这条规则不会注入。";
    }
    if (item.state === "pending") {
      return actions.includes("reject")
        ? "依据原文不可读取，这条候选不会注入，只能拒绝。"
        : "依据原文不可读取，这条候选不会注入。";
    }
    if (item.state === "retired") {
      return actions.includes("restore")
        ? "依据原文不可读取，这条规则不会注入；可恢复启用。"
        : "依据原文不可读取，这条规则不会注入，也无法恢复启用。";
    }
    return "依据原文不可读取，这条规则不会注入。";
  }
  /* 上下文重置只结束临时对话；更早记录的依据依然可读，只标注它早于重置。 */
  function renderResetNote(item) {
    const moment = item.evidence_reset_at;
    if (typeof moment !== "string" || !Number.isFinite(Date.parse(moment))) return "";
    return `<p class="lh-signal-evidence-note">依据早于 ${e(formatTime(moment))} 的上下文重置，原消息仍可读取。</p>`;
  }
  function renderApplicability(app) {
    if (!app || typeof app !== "object") return "";
    const list = (value, labels) => Array.isArray(value) && value.length
      ? value.map(item => labels[item] || item).join("、") : "不限";
    const conditions = [
      ["频道", list(app.channels, CHANNEL)],
      ["关系", list(app.relationship_stages, RELATIONSHIP)],
      ["情绪", list(app.emotion_gates, EMOTION)],
      ["意图", INTENT[app.intent] || app.intent || "不限"],
    ];
    if (Array.isArray(app.keywords) && app.keywords.length) {
      conditions.push(["关键词", app.keywords.join("、")]);
    }
    return `<div class="lh-signal-applicability" aria-label="适用条件"><span class="lh-signal-applicability-label">适用条件</span>${conditions.map(([label, value]) => `<span class="lh-signal-condition"><b>${e(label)}</b>${e(value)}</span>`).join("")}</div>`;
  }
  function autoRetireNote(item) {
    if (item.state !== "retired" || item.auto_retired !== true) return "";
    const code = errorCode(item.retire_reason);
    const text = RETIRE_REASONS[code] || "规则库达上限时按低频低分软归档，点击「恢复启用」可随时找回。";
    return `<p class="lh-signal-archive-note" data-signal-auto-retire-note><i data-lucide="archive"></i><span>${e(text)}</span></p>`;
  }
  function renderItem(item) {
    const adopted = item.state === "adopted";
    const pending = item.state === "pending";
    const retired = item.state === "retired";
    const pinned = adopted && item.pinned === true;
    const autoRetired = retired && item.auto_retired === true;
    const rotated = item.unavailable_reason === "expression_rule_window_rotated";
    const unavailable = !!item.unavailable_reason && !rotated;
    const actions = Array.isArray(item.actions) ? item.actions : [];
    const blocked = adopted && !rotated && !unavailable && item.injectable === false;
    const blockedNote = blocked
      ? `<p class="lh-signal-unavailable">${actions.includes("retire") ? "这条规则在当前会话不会注入；可停用。" : "这条规则在当前会话不会注入。"}</p>`
      : "";
    const confirmText = pinned ? "这条规则已置顶锁定，确定要停用吗？" : "停用这条规则？";
    const confirm = confirming === item._key ? `<div class="lh-signal-confirm" role="alertdialog">
      <span>${confirmText}</span><button type="button" data-signal-confirm="yes" data-id="${e(item._key)}">确认</button>
      <button type="button" data-signal-confirm="no">取消</button></div>` : "";
    const form = item.expression;
    const title = form?.pattern || item.proposal || item.observation || (unavailable ? "依据已失效" : "表达规则");
    const body = form?.situation || item.observation || "";
    const stateText = pending ? "待审" : adopted ? "已启用" : item.state === "rejected" ? "已拒绝" : "已停用";
    const exportChoice = adopted && !rotated ? `<label class="lh-signal-export-choice"><input type="checkbox" data-signal-export="${e(item._key)}"${selectedExportIds.has(item._key) ? " checked" : ""} ${transferBusy ? "disabled" : ""}><span>导出</span></label>` : "";
    const source = item.source_kind === "legacy_expression" ? "学习记录" : item.source_kind === "shared_pack" ? "分享包"
      : item.source_kind === "conversation_input" ? "对话表达" : "角色表达";
    const canPin = adopted && !rotated && !unavailable && !pinned && actions.includes("pin");
    const canUnpin = adopted && pinned && actions.includes("unpin");
    const pinAction = canUnpin
      ? `<button type="button" class="lh-command is-pin is-pinned" data-signal-action="unpin" data-id="${e(item._key)}" aria-pressed="true" ${busy ? "disabled" : ""}><i data-lucide="pin-off"></i><span>取消置顶</span></button>`
      : canPin
        ? `<button type="button" class="lh-command is-pin" data-signal-action="pin" data-id="${e(item._key)}" aria-pressed="false" ${busy ? "disabled" : ""}><i data-lucide="pin"></i><span>置顶</span></button>`
        : "";
    const pinBadge = pinned
      ? `<span class="lh-signal-pin-badge" data-signal-pinned="true"><i data-lucide="pin"></i>已置顶 · 免自动淘汰</span>`
      : "";
    const archiveBadge = autoRetired
      ? `<span class="lh-signal-archive-badge" data-signal-auto-retired="true"><i data-lucide="archive"></i>自动择优归档</span>`
      : "";
    const action = pending
      ? `${actions.includes("adopt") ? `<button type="button" class="lh-command is-primary" data-signal-action="adopt" data-id="${e(item._key)}" ${busy ? "disabled" : ""}>采纳</button>` : ""}${actions.includes("reject") ? `<button type="button" class="lh-command" data-signal-action="reject" data-id="${e(item._key)}" ${busy ? "disabled" : ""}>拒绝</button>` : ""}`
      : adopted && actions.includes("retire")
      ? `<button type="button" class="lh-command" data-signal-action="retire" data-id="${e(item._key)}" ${busy ? "disabled" : ""}>停用</button>`
      : !adopted && actions.includes("restore")
        ? `<button type="button" class="lh-command is-primary" data-signal-action="restore" data-id="${e(item._key)}" ${busy ? "disabled" : ""}><i data-lucide="rotate-ccw"></i><span>恢复启用</span></button>` : actions.includes("reconsider")
          ? `<button type="button" class="lh-command" data-signal-action="reconsider" data-id="${e(item._key)}" ${busy ? "disabled" : ""}>重新审阅</button>` : "";
    const positive = Number.isInteger(item.positive_feedback) ? item.positive_feedback : 0;
    const negative = Number.isInteger(item.negative_feedback) ? item.negative_feedback : 0;
    const feedback = positive || negative ? `<p class="lh-signal-feedback">明确反馈 · 认可 ${positive} / 不喜欢 ${negative}</p>` : "";
    return `<article class="lh-signal-card ${pending ? "is-pending" : adopted ? "is-adopted" : "is-retired"}${pinned ? " is-pinned" : ""}${autoRetired ? " is-auto-retired" : ""}${unavailable ? " is-unavailable" : ""}">
      <header class="lh-signal-card-head"><div class="lh-signal-card-meta"><span class="lh-signal-dimension">${e(DIMENSION[item.dimension] || item.dimension || "表达规则")}</span>
        <span class="lh-signal-source">${source}</span><span class="lh-signal-scope">记录来源 · ${e(sourceLabel(item._source))}</span>
        <span class="lh-signal-state">${e(stateText)}${rotated ? " · 仅原会话窗口" : ""}</span><span class="lh-signal-kind is-${kindOf(item)}">${kindOf(item) === "grammar" ? "语法句式" : "情境表达"}</span>${pinBadge}${archiveBadge}</div><div class="lh-signal-card-tools">${exportChoice}<span class="lh-signal-uses">${e(item.injections || 0)} 次注入</span></div></header>
      <h3>${e(title)}</h3>${body ? `<p class="lh-signal-observation">${e(body)}</p>` : ""}
      ${form ? `<dl class="lh-signal-usage"><dt>怎么用</dt><dd>${e(item.proposal)}</dd>${form.avoid ? `<dt>何时不用</dt><dd>${e(form.avoid)}</dd>` : ""}</dl>` : ""}
      ${renderApplicability(item.applicability)}
      ${item.source_kind === "shared_pack" ? `<p class="lh-signal-import-origin">分享包 · ${e(item.source_title || "导入规则")}</p>` : ""}
      ${feedback}
      ${rotated ? `<p class="lh-signal-unavailable">${e(rotatedNote(item))}</p>` : unavailable ? `<p class="lh-signal-unavailable">${e(unavailableNote(item))}</p>` : `${blockedNote}${autoRetireNote(item)}${renderEvidence(item)}${renderResetNote(item)}`}
      <footer class="lh-signal-card-foot"><div><span>${item.last_injected_at ? `最近注入 ${e(formatTime(item.last_injected_at))}` : "尚未注入"}</span>
        ${item.decided_at ? `<span>决定于 ${e(formatTime(item.decided_at))}</span>` : ""}</div><div class="lh-signal-actions">${pinAction}${item.can_revise ? `<button type="button" class="lh-command" data-signal-edit="${e(item._key)}">编辑</button>` : ""}${action}</div></footer>${confirm}</article>`;
  }
  function renderEditor() {
    if (!editor) return "";
    const draft = editor.changes;
    const field = (name, label, value, maximum) => `<label><span>${label}</span><textarea data-rule-field="${name}" maxlength="${maximum}" ${writing ? "disabled" : ""}>${e(value)}</textarea></label>`;
    const choices = (name, label, values, labels) => `<fieldset><legend>${label}</legend>${Object.entries(labels).map(([key,text])=>`<label><input type="checkbox" data-rule-condition="${name}" value="${e(key)}" ${values.includes(key)?"checked":""} ${writing?"disabled":""}>${e(text)}</label>`).join("")}</fieldset>`;
    return `<section class="lh-rule-editor" aria-label="编辑表达规则"><header><h3>编辑表达规则</h3><span>${e(sourceLabel(editor.item._source))}</span></header>
      <div class="lh-rule-editor-grid"><label><span>学习类型</span><select data-rule-field="kind"><option value="style" ${draft.expression.kind==="style"?"selected":""}>情境表达</option><option value="grammar" ${draft.expression.kind==="grammar"?"selected":""}>语法句式</option></select></label>
      <label><span>表达维度</span><select data-rule-field="dimension">${Object.entries(DIMENSION).map(([key,label])=>`<option value="${key}" ${key===draft.dimension?"selected":""}>${label}</option>`).join("")}</select></label>
      ${field("situation","适用情境",draft.expression.situation,240)}${field("pattern","具体说法或句式",draft.expression.pattern,500)}
      ${field("proposal","使用方式",draft.proposal,1200)}${field("avoid","何时不用",draft.expression.avoid,400)}</div>
      <details data-collapsible-id="expression-signals.rule-applicability"${window.CompanionCollapsibleState?.openAttr ? window.CompanionCollapsibleState.openAttr("expression-signals.rule-applicability", false) : ""}><summary>适用范围</summary><div class="lh-rule-editor-conditions">${choices("channels","使用频道",draft.applicability.channels,CHANNEL)}${choices("relationship_stages","关系阶段",draft.applicability.relationship_stages,RELATIONSHIP)}${choices("emotion_gates","对话氛围",draft.applicability.emotion_gates,EMOTION)}
      <label><span>回复意图</span><select data-rule-condition="intent">${Object.entries(INTENT).map(([key,label])=>`<option value="${key}" ${draft.applicability.intent===key?"selected":""}>${label}</option>`).join("")}</select></label>
      <label><span>情境提示词（逗号分隔）</span><input data-rule-condition="keywords" value="${e(draft.applicability.keywords.join("，"))}" maxlength="264"></label></div></details>
      <p class="lh-rule-editor-state">${editor.item.state==="adopted"?"保存后用于后续回复。":editor.item.state==="pending"?"保存后仍待审核。":"保存后保留当前状态。"}</p>
      ${editor.error ? `<p role="alert" class="lh-inline-status is-error">${e(editor.error)}</p>` : ""}
      <footer><button type="button" class="lh-command" data-rule-cancel ${writing?"disabled":""}>取消</button><button type="button" class="lh-command is-primary" data-rule-save ${writing?"disabled":""}>${writing?"正在保存…":"保存修改"}</button></footer></section>`;
  }
  function editRule(id) {
    const item = items.find(row=>row._key===id);
    if (!item?.can_revise || busy) return;
    editor = {item, changes: {dimension:item.dimension,proposal:item.proposal,
      expression: item.expression || {kind:item.dimension==="sentence_rhythm"?"grammar":"style",situation:item.observation||"",pattern:item.proposal||"",avoid:""},
      applicability:item.applicability || {channels:["private","group","proactive"],relationship_stages:["any"],emotion_gates:["any"],intent:"any",keywords:[]}}};
    editor.changes = JSON.parse(JSON.stringify(editor.changes));
    render(); root?.querySelector("[data-rule-field]")?.focus();
  }
  async function saveRule() {
    if (!editor || writing) return;
    const current = mountTicket, draft = editor;
    writing = true; render();
    try {
      await api("POST", draft.item._source.apiBase + "/style/revise", {signal_id:draft.item.signal_id,
        view_token:draft.item.view_token,operation_key:draft.operationKey || (draft.operationKey=operationKey("revise")),changes:draft.changes});
      if (!mounted(current)) return;
      editor = null; writing = false; await read(current, "refresh");
      notice = "表达规则已更新。"; error = false; render();
    } catch (problem) {
      if (!mounted(current)) return;
      writing = false; draft.error = ERRORS[errorCode(problem?.code)] || "保存结果未确认，可重试保存或取消后重新读取。"; render();
    }
  }
  function renderDedupePanel() {
    if (!dedupeOpen) return "";
    const stateLabel = {adopted: "已启用", pending: "待审", retired: "已停用", rejected: "已拒绝"};
    const preview = dedupePreview;
    const totalDuplicates = Number(preview?.duplicate_count || 0);
    const totalGroups = Number(preview?.group_count || 0);
    const byState = preview?.by_state || {};
    const stateChips = [["adopted", "已启用"], ["pending", "待审"], ["retired", "已停用"], ["rejected", "已拒绝"]]
      .filter(([key]) => Number(byState[key] || 0) > 0)
      .map(([key, label]) => `<span class="lh-expression-dedupe-chip">${label} <b>${e(byState[key])}</b> 条</span>`)
      .join("");
    const previewGroups = Array.isArray(preview?.groups) ? preview.groups.slice(0, 8) : [];
    const summaryHtml = preview
      ? totalDuplicates > 0
        ? `<div class="lh-expression-dedupe-summary" role="status">
            <div class="lh-expression-dedupe-metrics"><strong>发现 ${e(totalGroups)} 组 · ${e(totalDuplicates)} 条重复规则</strong><div class="lh-expression-dedupe-chips">${stateChips}</div></div>
            ${previewGroups.length ? `<ul class="lh-expression-dedupe-groups">${previewGroups.map(group => `<li>
              <div class="lh-expression-dedupe-group-head"><span class="lh-signal-state">${e(stateLabel[group.state] || group.state)}</span>
              <span class="lh-signal-kind is-${group.kind === "grammar" ? "grammar" : "style"}">${group.kind === "grammar" ? "语法句式" : "情境表达"}</span>
              ${group._sourceLabel ? `<span class="lh-signal-scope">${e(group._sourceLabel)}</span>` : ""}</div>
              <p><b>保留：</b>${e(group.survivor?.pattern || "主规则")}（${e(group.survivor?.injections || 0)} 次注入）</p>
              <small>将安全合并并归档 ${e((group.duplicates || []).length)} 条重复项：${e((group.duplicates || []).slice(0, 3).map(item => item.pattern).filter(Boolean).join(" / "))}</small>
            </li>`).join("")}</ul>` : ""}
          </div>`
        : `<p class="lh-expression-dedupe-empty" role="status">当前可读取来源没有发现内容重复的表达规则。</p>`
      : "";
    return `<section class="lh-expression-dedupe" aria-label="重复条目排查与安全合并">
      <div class="lh-expression-dedupe-head"><strong>排查与合并重复条目</strong><button type="button" class="lh-refresh" data-dedupe-close aria-label="收起" title="收起"><i data-lucide="chevron-up"></i></button></div>
      <p class="lh-expression-dedupe-desc">保留注入次数更多或更新的主规则，并把依据与注入次数合并过去；其余重复项仅归档标记，不会物理删除数据库记录。</p>
      <div class="lh-expression-dedupe-actions">
        <button type="button" class="lh-command" data-dedupe-scan ${dedupeBusy || busy || writing ? "disabled" : ""}>${dedupeBusy && dedupeAction === "scan" ? "正在扫描…" : "重新扫描"}</button>
        <button type="button" class="lh-command is-primary" data-dedupe-apply ${dedupeBusy || busy || writing || !totalDuplicates ? "disabled" : ""}>${dedupeBusy && dedupeAction === "apply" ? "正在合并…" : totalDuplicates ? `确认合并 ${totalDuplicates} 条重复` : "确认合并重复条目"}</button>
      </div>
      ${dedupeBusy && !preview ? `<p class="lh-expression-dedupe-empty" role="status">正在扫描各来源的重复表达规则…</p>` : ""}
      ${summaryHtml}
      ${dedupeNotice ? `<p class="lh-inline-status ${dedupeError ? "is-error" : "is-ok"}" role="status"><span>${e(dedupeNotice)}</span></p>` : ""}
    </section>`;
  }
  function render() {
    if (!root) return;
    const kindCounts = authoritativeKindCounts();
    const kindFilters = KIND_FILTERS.map(([key, label]) => `<button type="button" class="lh-signal-filter${kindFilter === key ? " is-active" : ""}" data-signal-kind="${key}" aria-pressed="${kindFilter === key}"${writing ? " disabled" : ""}>${label}<span>${kindCounts[key] || 0}</span></button>`).join("");
    const stateTabs = STATE_FILTERS.map(([key, label]) => {
      const state=key==="active"?"adopted":key;
      const known=Object.values(countsBySource);
      const count=known.length?known.reduce((sum,source)=>sum+(Number(source[state])||0),0):key===stateFilter?items.length:null;
      return `<button type="button" class="lh-signal-state-tab${stateFilter === key ? " is-active" : ""}" data-signal-state="${key}" aria-pressed="${stateFilter === key}"${writing ? " disabled" : ""}>${label}${count===null?"":`<span>${count}</span>`}</button>`;
    }).join("");
    const visible = items.filter(item=>(kindFilter==="all" || kindOf(item)===kindFilter)
      && (sourceFilter==="all" || item._source.key===sourceFilter));
    const activeTotal = Math.max(visible.length, Number(kindCounts[kindFilter]) || 0);
    const loadedHint = (hasMore() || activeTotal > visible.length)
      ? `<span class="lh-signal-loaded-hint">当前已加载 ${visible.length} / ${activeTotal} 条</span>` : "";
    const rows = visible.map(renderItem).join("");
    const unavailablePending = stateFilter === "pending"
      ? items.filter(item => item.unavailable_reason && item.unavailable_reason !== "expression_rule_window_rotated").length : 0;
    const cleanup = unavailablePending
      ? `<button type="button" class="lh-command" data-signal-cleanup ${busy || writing ? "disabled" : ""}>清理失效候选</button>` : "";
    const remainingCount = Math.max(0, activeTotal - visible.length);
    const more = window.CompanionAutoScroll
      ? (hasMore() || visible.length > 0 ? `<div data-signal-autoscroll></div>` : "")
      : (hasMore() ? `<button type="button" class="lh-signal-more lh-command" data-signal-more ${busy ? "disabled" : ""}>${remainingCount > 0 ? `加载更多（剩余 ${remainingCount} 条）` : "加载更多"}</button>` : "");
    const capacitySourceCount = Object.keys(capacityBySource).length;
    const capacityScopeNote = capacitySourceCount > 1 ? `（${capacitySourceCount} 个来源合计上限）` : "";
    const cap = capacity ? `待审与启用 ${capacity.active} / ${capacity.limit}${capacityScopeNote}${rotatedRules > 0 ? ` · 另有 ${rotatedRules} 条仅原会话窗口` : ""}` : `${items.length} 条`;
    const capacityHtml = capacity
      ? `<span class="lh-signal-capacity">${e(cap)} · <a class="lh-signal-capacity-link" href="#manage/learning/strategy">调整容量与自动归档</a></span>`
      : `<span class="lh-signal-capacity">${e(cap)}</span>`;
    const issueList = readIssues.length ? `<details class="lh-signal-evidence"><summary>查看读取明细 · ${readIssues.length} 个来源</summary><ol>${readIssues.map(issue => `<li data-code="${e(issue.code)}"><b>${e(issue.label)}</b>：${e(issue.detail)}</li>`).join("")}</ol></details>` : "";
    const importTargets=sources.length>1?`<label class="lh-expression-transfer-target"><span>导入目标</span><select data-share-target aria-label="规则导入目标">${sources.map(source=>`<option value="${e(source.key)}" ${source.key===importSourceKey?"selected":""}>${e(sourceLabel(source))}</option>`).join("")}</select></label>`:"";
    const transfer = transferOpen ? `<section class="lh-expression-transfer" aria-label="表达规则分享与导入">
      <div class="lh-expression-transfer-head"><strong>表达规则分享</strong><button type="button" class="lh-refresh" data-share-close aria-label="收起" title="收起"><i data-lucide="chevron-up"></i></button></div>
      <div class="lh-expression-transfer-export"><div class="lh-expression-transfer-actions">
        <button type="button" class="lh-command is-primary" data-share-export ${transferBusy ? "disabled" : ""}>${selectedExportIds.size ? `导出所选 ${selectedExportIds.size} 条` : "导出全部已启用规则"}</button>
        ${selectedExportIds.size ? `<button type="button" class="lh-command" data-share-clear-selection ${transferBusy ? "disabled" : ""}>清除所选</button>` : ""}
        ${exportPackage ? `<button type="button" class="lh-command" data-share-copy ${transferBusy ? "disabled" : ""}>复制 JSON</button><button type="button" class="lh-command" data-share-download ${transferBusy ? "disabled" : ""}>下载 JSON</button>` : ""}
      </div>${exportPackage ? `<p class="lh-expression-transfer-status" role="status">已生成 ${e(exportPackage.rule_count)} 条${exportPackage.excluded_count ? ` · ${e(exportPackage.excluded_count)} 条因原始依据失效而跳过` : ""}</p><textarea class="lh-expression-transfer-json" data-share-export-json readonly aria-label="导出的表达分享包">${e(JSON.stringify(exportPackage.package, null, 2))}</textarea>` : ""}</div>
      <div class="lh-expression-transfer-import">${importTargets}<label for="expressionShareFile">导入表达分享包</label><div class="lh-expression-transfer-file"><input id="expressionShareFile" type="file" accept=".json,application/json" data-share-file ${transferBusy ? "disabled" : ""}><span>JSON · 最大 250 KB</span></div>
        <textarea class="lh-expression-transfer-json" data-share-import-json placeholder="粘贴分享包 JSON" aria-label="待导入的表达分享包" ${transferBusy ? "disabled" : ""}>${e(importJSON)}</textarea>
        <div class="lh-expression-transfer-actions"><button type="button" class="lh-command" data-share-preview ${transferBusy || !importJSON.trim() ? "disabled" : ""}>预览导入</button><button type="button" class="lh-command is-primary" data-share-apply ${transferBusy || !importPreview?.importable_rule_count ? "disabled" : ""}>加入待审队列</button></div>
        ${importPreview ? `<div class="lh-expression-import-preview" role="status"><div><strong>${e(importPreview.title || "表达分享包")}</strong><span>${e(importPreview.importable_rule_count)} 条待导入 / ${e(importPreview.duplicate_rule_count)} 条重复 / ${e(importPreview.capacity_blocked_count)} 条超出容量</span></div>${importPreview.candidates?.length ? `<ul>${importPreview.candidates.slice(0, 6).map(item => `<li><b>${e(DIMENSION[item.dimension] || item.dimension)}</b><span>${e(item.observation)}</span><small>${e(item.proposal)}</small>${renderApplicability(item.applicability)}</li>`).join("")}</ul>` : ""}${importPreview.rejected_count ? `<details><summary>${e(importPreview.rejected_count)} 项未通过</summary><ul>${(importPreview.rejected || []).slice(0, 10).map(item => `<li>第 ${e(Number(item.group_index) + 1)} 组${item.rule_index == null ? "" : `第 ${e(Number(item.rule_index) + 1)} 条`}：${e(item.reason)}</li>`).join("")}</ul></details>` : ""}<small>确认后进入待审列表，采纳后才会用于回复。</small></div>` : ""}
      </div>${transferNotice ? `<p class="lh-inline-status ${transferError ? "is-error" : ""}" role="status">${e(transferNotice)}</p>` : ""}</section>` : "";
    root.innerHTML = `<section class="lh-signal-list" aria-label="表达规则库"><header class="lh-signal-head"><div><h3>表达规则库</h3>${capacityHtml}</div>
      <div class="lh-signal-head-tools"><a class="lh-command" href="#manage/learning/strategy">学习设置</a>${cleanup}<button type="button" class="lh-command" data-dedupe-toggle aria-expanded="${dedupeOpen}" ${busy || writing || transferBusy ? "disabled" : ""}>${dedupeOpen ? "收起查重" : "合并重复条目"}</button><button type="button" class="lh-command" data-share-toggle aria-expanded="${transferOpen}">${transferOpen ? "收起分享" : "分享 / 导入"}</button><span class="refresh-cluster">${refreshedAt ? `<span class="refresh-stamp" role="status">刚刚已刷新 ${e(refreshedAt)}</span>` : ""}<button type="button" class="lh-refresh${refreshing ? " is-refreshing" : ""}" data-signal-refresh aria-label="重新读取" title="重新读取" aria-busy="${refreshing ? "true" : "false"}" ${busy || transferBusy || dedupeBusy ? "disabled" : ""}><i data-lucide="refresh-cw"></i></button></span></div></header>
      <div class="lh-signal-state-filters" role="group" aria-label="规则状态">${stateTabs}</div>
      <div class="lh-signal-toolbar"><div class="lh-signal-filters" role="group" aria-label="表达学习类型">${kindFilters}</div>${loadedHint}</div>
      <div class="lh-signal-selects"><label>表达维度<select data-signal-dimension-filter><option value="all">全部维度</option>${Object.entries(DIMENSION).map(([key,label])=>`<option value="${key}" ${filter===key?"selected":""}>${label}</option>`).join("")}</select></label>
      ${sources.length>1?`<label>记录来源<select data-rule-source-filter><option value="all">全部来源</option>${sources.map(source=>`<option value="${e(source.key)}" ${sourceFilter===source.key?"selected":""}>${e(sourceLabel(source))}</option>`).join("")}</select></label>`:""}</div>
      ${renderDedupePanel()}
      ${transfer}
      ${renderEditor()}
      ${notice ? `<div class="lh-inline-status ${error ? "is-error" : ""}" role="status"><span>${e(notice)}</span>${issueList}</div>` : ""}
      ${rows || `<div class="lh-signal-empty">${busy ? "正在读取…" : kindFilter!=="all"||sourceFilter!=="all"?"当前筛选下没有表达规则":stateFilter === "pending" ? "还没有待审候选" : stateFilter === "retired" ? "还没有停用的表达规则" : stateFilter==="rejected"?"还没有拒绝的表达规则":"还没有已启用表达规则"}</div>`}${more}</section>`;
    syncAutoLoader(visible.length, activeTotal, remainingCount);
    { const _n = [...(root?.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; window.lucide?.createIcons({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
  }
  /* 乐观增量更新：动作成功后跨所有来源就地迁移或移出同 signal_id 副本并同步计数与容量，告别每次点击全源扇出 GET 刷新。 */
  function applyDecision(item, responseData = null) {
    const primarySourceKey = item._source?.key;
    const targetSignalId = String(item.signal_id || "");
    const prevState = item._state;
    const nextState = typeof responseData?.state === "string" && responseData.state ? responseData.state : "";
    const wasActive = prevState === "pending" || prevState === "adopted";
    const nowActive = nextState === "pending" || nextState === "adopted";
    const replayed = Boolean(responseData?.replayed);
    let capacityTouched = false;
    let rotatedTouched = false;
    const keptSelection = new Set(selectedExportIds);
    let selectionChanged = false;

    const matchedEntries = [];
    for (const [srcKey, stateMap] of Object.entries(pages)) {
      const bucket = stateMap?.[prevState];
      if (!bucket || !Array.isArray(bucket.items)) continue;
      const matched = bucket.items.find(row =>
        row._key === item._key || (targetSignalId && String(row.signal_id || "") === targetSignalId)
      );
      if (matched) matchedEntries.push([srcKey, stateMap, bucket, matched]);
    }
    if (!matchedEntries.length && primarySourceKey) {
      matchedEntries.push([primarySourceKey, pages[primarySourceKey] || {}, null, item]);
    }

    for (const [srcKey, stateMap, bucket, matched] of matchedEntries) {
      const isPrimary = srcKey === primarySourceKey;
      if (bucket) {
        bucket.items = bucket.items.filter(row =>
          row._key !== matched._key && !(targetSignalId && String(row.signal_id || "") === targetSignalId)
        );
      }
      const nextBucket = nextState && nextState !== prevState ? stateMap?.[nextState] : null;
      const staysInView = Boolean(nextBucket) || (Boolean(nextState) && nextState === prevState) || stateFilter === "all";
      const isRotated = matched.unavailable_reason === "expression_rule_window_rotated"
        || matched.unavailable_reason === "window_rotated";
      const hasReason = Boolean(matched.unavailable_reason);
      const wasUsable = wasActive && !isRotated && matched.injectable !== false;
      const nowUsable = nowActive && !isRotated && !hasReason;
      const nextCanPin = nextState === "adopted" && !hasReason;
      if (nextBucket) {
        const nextToken = isPrimary && typeof responseData?.view_token === "string" && responseData.view_token
          ? responseData.view_token : matched.view_token;
        const defaultActions = nextState === "adopted"
          ? (nextCanPin ? ["retire", "pin"] : ["retire"])
          : nextState === "pending" ? ["adopt", "reject"]
          : nextState === "retired" ? ["restore"]
          : nextState === "rejected" ? ["reconsider"] : [];
        const moved = {
          ...matched,
          state: nextState,
          _state: nextState,
          injectable: nowUsable,
          can_pin: nextCanPin,
          pinned: nextState === "adopted" ? Boolean(matched.pinned) : false,
          ...(nextState === "adopted" ? {auto_retired: false, retire_reason: ""} : {}),
          decided_at: new Date().toISOString(),
          view_token: nextToken,
          actions: (isPrimary && Array.isArray(responseData?.actions)) ? responseData.actions : defaultActions,
        };
        nextBucket.items = [moved, ...nextBucket.items.filter(row =>
          row._key !== matched._key && !(targetSignalId && String(row.signal_id || "") === targetSignalId)
        )];
      }
      if (keptSelection.has(matched._key) && !staysInView) {
        keptSelection.delete(matched._key);
        selectionChanged = true;
      }
      if (confirming === matched._key) confirming = null;
      if (!replayed && srcKey && countsBySource[srcKey]) {
        const prevCounted = !wasActive || wasUsable;
        const nextCounted = Boolean(nextState) && (!nowActive || nowUsable);
        const delta = isPrimary && responseData?.counts_delta && typeof responseData.counts_delta === "object"
          ? responseData.counts_delta : null;
        if (delta && Object.keys(delta).length) {
          for (const [bucketName, diff] of Object.entries(delta)) {
            const numericDiff = Number(diff || 0);
            if (!numericDiff) continue;
            if (bucketName === prevState && numericDiff < 0 && !prevCounted) continue;
            if (bucketName === nextState && numericDiff > 0 && !nextCounted) continue;
            countsBySource[srcKey][bucketName] = Math.max(0, (Number(countsBySource[srcKey][bucketName]) || 0) + numericDiff);
          }
        } else {
          if (prevCounted) {
            countsBySource[srcKey][prevState] = Math.max(0, (Number(countsBySource[srcKey][prevState]) || 0) - 1);
          }
          if (nextCounted && nextState !== prevState) {
            countsBySource[srcKey][nextState] = (Number(countsBySource[srcKey][nextState]) || 0) + 1;
          }
        }
      }
      if (!replayed && srcKey && kindCountsBySource[srcKey] && !staysInView) {
        const k = (isPrimary && responseData?.kind) || kindOf(matched);
        if (k === "style" || k === "grammar") {
          kindCountsBySource[srcKey][k] = Math.max(0, (Number(kindCountsBySource[srcKey][k]) || 0) - 1);
        }
      }
      const leavingCounts = wasUsable && !nowActive;
      const enteringCounts = !wasActive && nowUsable;
      if (srcKey && capacityBySource[srcKey] && nextState && !replayed && (leavingCounts || enteringCounts)) {
        capacityBySource[srcKey].active = Math.max(
          0,
          (Number(capacityBySource[srcKey].active) || 0) + (enteringCounts ? 1 : -1),
        );
        capacityTouched = true;
      }
      if (srcKey && nextState && !replayed && isRotated && wasActive && !nowActive && Number.isInteger(rotatedBySource[srcKey])) {
        rotatedBySource[srcKey] = Math.max(0, rotatedBySource[srcKey] - 1);
        rotatedTouched = true;
      }
    }
    if (selectionChanged) selectedExportIds = keptSelection;
    if (capacityTouched) {
      const caps = Object.values(capacityBySource);
      capacity = caps.length ? {
        active: caps.reduce((sum, c) => sum + (Number(c.active) || 0), 0),
        limit: caps.reduce((sum, c) => sum + (Number(c.limit) || 0), 0),
      } : capacity;
    }
    if (rotatedTouched) rotatedRules = rotatedRuleCount();
    rebuildItems();
  }
  function applyPinToggle(item, nextPinned, nextViewToken = null) {
    const primarySourceKey = item._source?.key;
    const targetSignalId = String(item.signal_id || "");
    for (const [srcKey, stateMap] of Object.entries(pages)) {
      const page = stateMap?.[item._state];
      if (!page || !Array.isArray(page.items)) continue;
      const isPrimary = srcKey === primarySourceKey;
      page.items = page.items.map(row => {
        if (row._key !== item._key && !(targetSignalId && String(row.signal_id || "") === targetSignalId)) {
          return row;
        }
        const nextActions = Array.isArray(row.actions)
          ? row.actions.filter(name => name !== "pin" && name !== "unpin").concat(nextPinned ? "unpin" : "pin")
          : [nextPinned ? "unpin" : "pin"];
        return {
          ...row,
          pinned: nextPinned,
          actions: nextActions,
          ...(isPrimary && nextViewToken ? {view_token: nextViewToken} : {}),
        };
      });
    }
    rebuildItems();
  }
  async function command(id, action) {
    const item = items.find(row => row._key === id);
    if (!item || !Array.isArray(item.actions) || !item.actions.includes(action) || busy) return;
    const current = mountTicket;
    const request = ++readTicket;
    busy = true; writing = true; notice = ""; error = false; render();
    let resultNotice = "", resultError = false, resultCode = "", responseData = null;
    try {
      responseData = await api("POST", item._source.apiBase + "/style/command", {
        signal_id: item.signal_id, action, view_token: item.view_token, operation_key: operationKey(action),
      });
      resultNotice = action === "pin" ? "规则已置顶锁定，将免于自动淘汰。"
        : action === "unpin" ? "已取消置顶锁定。"
          : action === "adopt" ? "规则已采纳并启用。" : action === "reject" ? "候选已拒绝。"
            : action === "retire" ? "规则已停用。" : action === "reconsider" ? "已放回待审队列。" : "规则已恢复启用。";
    } catch (problem) {
      resultCode = errorCode(problem?.code);
      resultNotice = ERRORS[resultCode] || "操作结果未确认，请重新读取。";
      resultError = true;
    }
    if (!mounted(current) || request !== readTicket) return;
    busy = false; writing = false; confirming = null;
    if (!resultError) {
      if (action === "pin" || action === "unpin") {
        const nextPinned = typeof responseData?.pinned === "boolean" ? responseData.pinned : action === "pin";
        applyPinToggle(item, nextPinned, responseData?.view_token || null);
      } else {
        applyDecision(item, responseData);
      }
      notice = resultNotice; error = false;
      if (resultNotice) window.CompanionToast?.(resultNotice);
      render();
      return;
    }
    // Refresh on stale-token or concurrent decision conflicts; normal clicks emit 0 GET fanout.
    if (resultCode === "expression_view_stale" || resultCode === "expression_decided") {
      await read(current, "refresh");
      if (!mounted(current)) return;
    }
    notice = resultNotice; error = true;
    render();
  }
  async function cleanupUnavailable() {
    if (busy || writing || !sources.length) return;
    const current = mountTicket;
    const endpoints = sources.map(source => source.apiBase);
    const confirmed = await window.CompanionConfirm?.({
      title: "清理失效候选",
      message: "清理后这些候选会进入「已拒绝」，不能再采纳。确定清理所有原文已失效的待审候选？",
      confirmText: "清理", cancelText: "取消", danger: true,
    });
    if (!mounted(current) || busy || writing) return;
    if (confirmed == null) { notice = "当前页面无法弹出确认框，未执行清理。"; error = true; render(); return; }
    if (confirmed !== true || sources.length !== endpoints.length
        || sources.some((source, index) => source.apiBase !== endpoints[index])) return;
    busy = true; writing = true; notice = ""; error = false; render();
    let rejected = 0, failed = false;
    try {
      for (const endpoint of endpoints) {
        if (!mounted(current)) return;
        try {
          const result = await api("POST", endpoint + "/style/cleanup", {
            operation_key: operationKey("cleanup"),
          });
          rejected += Number(result.rejected || 0);
        } catch (_) {
          failed = true;
        }
      }
    } catch (_) {
      failed = true;
    }
    if (!mounted(current)) return;
    writing = false;
    await read(current);
    busy = false;
    notice = failed ? "部分来源清理失败，请重新读取后再试。" : `已清理 ${rejected} 条原文失效的待审候选。`;
    error = failed;
    render();
  }
  async function exportRules() {
    if (transferBusy || busy || !sources.length) return;
    const current = mountTicket;
    transferBusy = true; transferNotice = ""; transferError = false; exportPackage = null; render();
    try {
      const grouped=new Map();
      if(selectedExportIds.size){
        for(const id of selectedExportIds){
          const item=items.find(row=>row._key===id);
          if(!item)continue;
          const group=grouped.get(item._source.key)||{source:item._source,ids:[]};
          group.ids.push(item.signal_id);grouped.set(item._source.key,group);
        }
      }else for(const source of sources)grouped.set(source.key,{source,ids:null});
      const requests=[...grouped.values()];
      if(requests.length>200)throw {code:"expression_export_limit"};
      const results=await Promise.allSettled(requests.map(({source,ids})=>api("POST",source.apiBase+"/style/export",ids?{signal_ids:ids}:{})));
      const valid=results.filter(result=>result.status==="fulfilled").map(result=>result.value);
      if(!valid.length)throw results.find(result=>result.status==="rejected")?.reason||{code:"expression_export_empty"};
      const groups=valid.flatMap(value=>Array.isArray(value.package?.rule_groups)?value.package.rule_groups:[]);
      if(groups.length>200)throw {code:"expression_export_limit"};
      groups.forEach((group,index)=>{group.id=`group-${String(index+1).padStart(3,"0")}`;});
      exportPackage={package:{...valid[0].package,title:"陪伴表达分享",exported_at:new Date().toISOString(),rule_groups:groups},
        rule_count:valid.reduce((sum,value)=>sum+Number(value.rule_count||0),0),
        excluded_count:valid.reduce((sum,value)=>sum+Number(value.excluded_count||0),0)};
      transferNotice=results.some(result=>result.status==="rejected")?"分享包已生成，部分来源没有可导出的规则。":"分享包已生成。";
    } catch (problem) {
      transferNotice = ERRORS[errorCode(problem?.code)] || "分享包生成失败，请重新读取。";
      transferError = true;
    }
    if (!mounted(current)) return;
    transferBusy = false; render();
  }
  async function previewImport() {
    const destination=selectedImportSource();
    if (transferBusy || busy || !destination || !importJSON.trim()) return;
    const current = mountTicket;
    try { JSON.parse(importJSON); } catch (_) { transferNotice = "JSON 格式无效。"; transferError = true; render(); return; }
    if (new TextEncoder().encode(importJSON).length > 250000) {
      transferNotice = "分享包超过 250 KB。"; transferError = true; render(); return;
    }
    transferBusy = true; transferNotice = ""; transferError = false; importPreview = null; render();
    try {
      importPreview = await api("POST", destination.apiBase + "/style/import/preview", {package_json: importJSON});
      transferNotice = "预览已更新；确认后将加入待审队列。";
    } catch (problem) {
      transferNotice = ERRORS[errorCode(problem?.code)] || "预览失败，请检查分享包。";
      transferError = true;
    }
    if (!mounted(current)) return;
    transferBusy = false; render();
  }
  async function applyImport() {
    const destination=selectedImportSource();
    if (transferBusy || busy || !destination || !importPreview?.preview_token || !importPreview.importable_rule_count) return;
    const current = mountTicket;
    transferBusy = true; transferNotice = ""; transferError = false; render();
    try {
      const result = await api("POST", destination.apiBase + "/style/import/apply", {
        package_json: importJSON, preview_token: importPreview.preview_token, operation_key: operationKey("import"),
      });
      const imported = Number(result.imported_count || 0);
      importPreview = null; importJSON = "";
      transferNotice = result.replayed ? `导入结果已核对：${imported} 条在待审队列。`
        : imported ? `${imported} 条已加入审阅中心，采纳后才会生效。` : "没有新增规则；目标中已有相同规则或容量已满。";
      transferError = false;
    } catch (problem) {
      transferNotice = ERRORS[errorCode(problem?.code)] || "导入结果未确认，请重新预览后核对。";
      transferError = true; importPreview = null;
    }
    if (!mounted(current)) return;
    transferBusy = false;
    if (!transferError) await read(current, "refresh");
    render();
  }
  async function copyExport() {
    if (!exportPackage) return;
    try {
      await navigator.clipboard.writeText(JSON.stringify(exportPackage.package, null, 2));
      transferNotice = "分享包已复制。"; transferError = false;
    } catch (_) { transferNotice = "无法访问剪贴板，请复制文本框中的 JSON。"; transferError = true; }
    render();
  }
  function downloadExport() {
    if (!exportPackage) return;
    const blob = new Blob([JSON.stringify(exportPackage.package, null, 2)], {type: "application/json;charset=utf-8"});
    const url = URL.createObjectURL(blob), anchor = document.createElement("a");
    anchor.href = url; anchor.download = "private-companion-expression-pack.json";
    document.body.append(anchor); anchor.click(); anchor.remove(); URL.revokeObjectURL(url);
  }
  async function scanDuplicates() {
    if (dedupeBusy || busy || writing || !sources.length) return;
    const current = mountTicket;
    dedupeBusy = true; dedupeAction = "scan"; dedupeNotice = ""; dedupeError = false; render();
    const targetSources = sourceFilter === "all" ? sources : sources.filter(source => source.key === sourceFilter);
    const results = await Promise.allSettled(targetSources.map(source =>
      api("POST", source.apiBase + "/style/dedupe", {dry_run: true}).then(value => ({source, value}))));
    if (!mounted(current)) return;
    const byState = {adopted: 0, pending: 0, retired: 0, rejected: 0};
    const groups = [];
    const actionableSources = [];
    let groupCount = 0, duplicateCount = 0, okCount = 0;
    for (const outcome of results) {
      if (outcome.status !== "fulfilled") continue;
      okCount += 1;
      const {source, value} = outcome.value;
      const sourceDup = Number(value?.duplicate_count || 0);
      groupCount += Number(value?.group_count || 0);
      duplicateCount += sourceDup;
      if (sourceDup > 0) actionableSources.push(source);
      const stateCounts = value?.by_state || {};
      for (const key of Object.keys(byState)) byState[key] += Number(stateCounts[key] || 0);
      if (Array.isArray(value?.groups)) {
        for (const group of value.groups) groups.push({...group, _sourceLabel: sourceLabel(source)});
      }
    }
    dedupeBusy = false; dedupeAction = "";
    if (!okCount) {
      dedupePreview = null;
      dedupeNotice = "当前来源暂无法完成重复条目扫描，请稍后重试。";
      dedupeError = true;
    } else {
      dedupePreview = {group_count: groupCount, duplicate_count: duplicateCount, by_state: byState, groups, sources: actionableSources};
      if (okCount < targetSources.length) {
        dedupeNotice = "部分来源暂不可扫描，已汇总可用来源的查重结果。";
        dedupeError = false;
      }
    }
    render();
  }
  async function applyDedupe() {
    if (dedupeBusy || busy || writing || !dedupePreview?.duplicate_count) return;
    const current = mountTicket;
    const targets = Array.isArray(dedupePreview.sources) && dedupePreview.sources.length ? dedupePreview.sources : sources;
    dedupeBusy = true; dedupeAction = "apply"; dedupeNotice = ""; dedupeError = false; render();
    let mergedTotal = 0, failed = 0;
    for (const source of targets) {
      try {
        const result = await api("POST", source.apiBase + "/style/dedupe", {
          dry_run: false, operation_key: operationKey("dedupe"),
        });
        mergedTotal += Number(result?.merged_count || 0);
      } catch (_) {
        failed += 1;
      }
    }
    if (!mounted(current)) return;
    dedupeBusy = false; dedupeAction = ""; dedupePreview = null;
    await read(current, "refresh");
    if (!mounted(current)) return;
    if (failed) {
      dedupeNotice = mergedTotal
        ? `已安全合并 ${mergedTotal} 条重复规则，另有 ${failed} 个来源未能完成，可重新扫描确认。`
        : "部分来源合并失败，请重新扫描后再试。";
      dedupeError = !mergedTotal;
    } else {
      dedupeNotice = mergedTotal
        ? `已安全合并并归档 ${mergedTotal} 条重复规则，主规则的注入次数与依据已合并保留。`
        : "当前已没有需要合并的重复条目。";
      dedupeError = false;
    }
    render();
  }
  function onClick(event) {
    if (writing || transferBusy || dedupeBusy) return;
    if (event.target.closest("[data-rule-save]")) { void saveRule(); return; }
    if (event.target.closest("[data-rule-cancel]")) { editor=null; render(); return; }
    if (editor) return;
    const edit = event.target.closest("[data-signal-edit]");
    if (edit) { editRule(edit.dataset.signalEdit); return; }
    if (event.target.closest("[data-dedupe-toggle]")) {
      dedupeOpen = !dedupeOpen;
      if (dedupeOpen) { transferOpen = false; dedupeNotice = ""; dedupeError = false; void scanDuplicates(); }
      else render();
      return;
    }
    if (event.target.closest("[data-dedupe-close]")) { dedupeOpen = false; render(); return; }
    if (event.target.closest("[data-dedupe-scan]")) { void scanDuplicates(); return; }
    if (event.target.closest("[data-dedupe-apply]")) { void applyDedupe(); return; }
    if (event.target.closest("[data-share-toggle]")) { transferOpen = !transferOpen; if (transferOpen) dedupeOpen = false; render(); return; }
    if (event.target.closest("[data-share-close]")) { transferOpen = false; render(); return; }
    if (event.target.closest("[data-share-export]")) { void exportRules(); return; }
    if (event.target.closest("[data-share-clear-selection]")) { selectedExportIds = new Set(); render(); return; }
    if (event.target.closest("[data-share-preview]")) { void previewImport(); return; }
    if (event.target.closest("[data-share-apply]")) { void applyImport(); return; }
    if (event.target.closest("[data-share-copy]")) { void copyExport(); return; }
    if (event.target.closest("[data-share-download]")) { downloadExport(); return; }
    const stateButton = event.target.closest("[data-signal-state]");
    if (stateButton) { const next = STATE_FILTERS.some(([key]) => key === stateButton.dataset.signalState) ? stateButton.dataset.signalState : "active"; if (next !== stateFilter) { stateFilter = next; appendError = false; autoLoader?.reset?.(); void read(mountTicket); } return; }
    const kindButton = event.target.closest("[data-signal-kind]");
    if (kindButton) { const next = KIND_FILTERS.some(([key]) => key === kindButton.dataset.signalKind) ? kindButton.dataset.signalKind : "all"; if (next !== kindFilter) { kindFilter = next; appendError = false; autoLoader?.reset?.(); void read(mountTicket); } return; }
    if (event.target.closest("[data-signal-refresh]")) { void read(mountTicket, {mode: "refresh", manual: true}); return; }
    if (event.target.closest("[data-signal-more]")) { void read(mountTicket, "append"); return; }
    if (event.target.closest("[data-signal-cleanup]")) { void cleanupUnavailable(); return; }
    const action = event.target.closest("[data-signal-action]");
    if (action) { if (action.dataset.signalAction === "retire") { confirming = action.dataset.id; render(); } else void command(action.dataset.id, action.dataset.signalAction); return; }
    const confirm = event.target.closest("[data-signal-confirm]");
    if (confirm) { if (confirm.dataset.signalConfirm === "no") { confirming = null; render(); } else void command(confirm.dataset.id, "retire"); }
  }
  function onChange(event) {
    if (writing || transferBusy) return;
    if (updateDraft(event.target)) return;
    const dimension = event.target.closest("[data-signal-dimension-filter]");
    if (dimension) { const next = FILTERS.some(([key]) => key === dimension.value) ? dimension.value : "all"; if (next !== filter) { filter = next; appendError = false; autoLoader?.reset?.(); void read(mountTicket); } return; }
    const source = event.target.closest("[data-rule-source-filter]");
    if (source) {sourceFilter=source.value;autoLoader?.reset?.();rebuildItems();render();return;}
    const destination=event.target.closest("[data-share-target]");
    if(destination){importSourceKey=destination.value;importPreview=null;transferNotice="";transferError=false;return;}
    const checkbox = event.target.closest("[data-signal-export]");
    if (checkbox) {
      if (checkbox.checked) selectedExportIds.add(checkbox.dataset.signalExport);
      else selectedExportIds.delete(checkbox.dataset.signalExport);
      exportPackage = null; render(); return;
    }
    const fileInput = event.target.closest("[data-share-file]");
    const file = fileInput?.files?.[0];
    if (!file) return;
    if (file.size > 250000) {
      transferNotice = "分享包超过 250 KB。"; transferError = true; importJSON = ""; importPreview = null; render(); return;
    }
    const current = mountTicket;
    void file.text().then(text => {
      if (!mounted(current)) return;
      importJSON = text; importPreview = null; transferNotice = ""; transferError = false; render();
    }).catch(() => {
      if (!mounted(current)) return;
      transferNotice = "文件读取失败。"; transferError = true; render();
    });
  }
  /* 分享面板两个按钮的就地同步。为什么不能只靠 render()：
     浏览器不会给 disabled 的按钮派发 click，而文本域在粘贴时并不重绘页面，
     如果只在 render() 里写 disabled，粘贴完「预览导入」会一直是灰的——粘贴这条路就整条走不通。
     也不整块重绘：重绘会重建 textarea，粘贴后的光标与焦点都会丢。 */
  function syncTransferButtons() {
    const preview = root?.querySelector("[data-share-preview]");
    if (preview) preview.disabled = transferBusy || !importJSON.trim();
    const apply = root?.querySelector("[data-share-apply]");
    if (apply) apply.disabled = transferBusy || !importPreview?.importable_rule_count;
  }
  function onInput(event) {
    if (updateDraft(event.target)) return;
    const textarea = event.target.closest("[data-share-import-json]");
    if (!textarea) return;
    importJSON = textarea.value; importPreview = null; transferNotice = ""; transferError = false;
    /* 粘贴/清空立刻同步按钮：有内容即可预览，清空回灰；改动内容后旧预览作废，提交按钮随之变灰。 */
    syncTransferButtons();
    const preview = root?.querySelector(".lh-expression-import-preview");
    if (preview) preview.remove();
  }
  function updateDraft(target) {
    if (!editor || writing) return false;
    const field=target.closest("[data-rule-field]");
    if (field) {
      const name=field.dataset.ruleField;
      if (name==="dimension"||name==="proposal") editor.changes[name]=field.value;
      else if (["kind","situation","pattern","avoid"].includes(name)) editor.changes.expression[name]=field.value;
      editor.operationKey=null; return true;
    }
    const condition=target.closest("[data-rule-condition]");
    if (!condition) return false;
    const name=condition.dataset.ruleCondition,app=editor.changes.applicability;
    if (name==="intent") app.intent=condition.value;
    else if (name==="keywords") app.keywords=condition.value.split(/[,，\n]/).map(value=>value.trim()).filter(Boolean);
    else if (["channels","relationship_stages","emotion_gates"].includes(name)) {
      let values=new Set(app[name]);
      if (condition.checked) {if (condition.value==="any") values=new Set();else values.delete("any");values.add(condition.value);}
      else values.delete(condition.value);
      app[name]=[...values];
      root?.querySelectorAll(`[data-rule-condition="${name}"]`).forEach(input=>{
        input.checked=values.has(input.value);
      });
    }
    editor.operationKey=null; return true;
  }
  /* 其他工作区（素材审核 / 学习完成）会把这件事广播过来。这里只做「原地刷新」：
     读取在途时先记下来，等这一轮读完再补一次，避免把并发读叠成两次全量重读。 */
  function onUpdated(event) {
    if (!sources.some(source=>source.scopeKey===event.detail?.scopeKey)) return;
    if (busy || writing) {pendingUpdate = true; return;}
    void read(mountTicket, "refresh");
  }
  function mount(host, options = {}) {
    unmount(); root = host;
    getSourcesFn = typeof options.getSources === "function" ? options.getSources : null;
    const candidates = Array.isArray(options.sources) ? options.sources
      : options.replyApi ? [{replyApi: options.replyApi, scopeKey: options.scopeKey, label: "当前来源"}]
        : getSourcesFn ? (() => { try { const list = getSourcesFn(); return Array.isArray(list) ? list : []; } catch (_) { return []; } })() : [];
    sources = normalizeSources(candidates);
    apiBase = sources[0]?.apiBase || ""; scopeKey = sources[0]?.scopeKey || ""; importSourceKey = sources[0]?.key || "";
    filter = FILTERS.some(([key]) => key === options.state) ? options.state : "all";
    items = []; pages = {}; capacity = null; rotatedBySource = {}; rotatedRules = 0; countsBySource = {}; kindCountsBySource = {}; notice = ""; busy = false; refreshing = false; refreshedAt = ""; writing = false; error = false; readIssues = []; confirming = null;
    transferOpen = false; transferBusy = false; transferNotice = ""; transferError = false; importJSON = ""; importPreview = null;
    dedupeOpen = false; dedupeBusy = false; dedupeAction = ""; dedupePreview = null; dedupeNotice = ""; dedupeError = false;
    exportPackage = null; selectedExportIds = new Set();
    editor = null; kindFilter = "all"; sourceFilter = "all"; stateFilter = "active"; pendingUpdate = false;
    root?.addEventListener("click", onClick); root?.addEventListener("change", onChange); root?.addEventListener("input", onInput);
    window.addEventListener?.("companion-expression-updated", onUpdated); const current = ++mountTicket;
    if (sources.length) void read(current); else { notice = "没有可读取的表达规则来源。"; error = true; render(); }
  }
  function unmount() { destroyAutoLoader(); appendError = false; lastVisibleCount = 0; lastActiveTotal = 0; lastRemainingCount = 0; mountTicket++; readTicket++; root?.removeEventListener("click", onClick); root?.removeEventListener("change", onChange); root?.removeEventListener("input", onInput); window.removeEventListener?.("companion-expression-updated", onUpdated); root = null; apiBase = ""; scopeKey = ""; sources = []; getSourcesFn = null; items = []; pages = {}; capacity = null; capacityBySource = {}; rotatedBySource = {}; rotatedRules = 0; countsBySource = {}; kindCountsBySource = {}; readIssues = []; busy = false; refreshing = false; refreshedAt = ""; writing = false; transferBusy = false; dedupeOpen = false; dedupeBusy = false; dedupeAction = ""; dedupePreview = null; dedupeNotice = ""; dedupeError = false; confirming = null; pendingUpdate = false; }
  /* 测试专用：页内行状态的只读快照（items 只留 key 字段），不要拿它回写页面状态。 */
  function snapshotPages() {
    return Object.fromEntries(Object.entries(pages).map(([sourceKey, byState]) => [sourceKey,
      Object.fromEntries(Object.entries(byState).map(([state, value]) => [state, {
        items: value.items.map(item => ({_key: item._key, signal_id: item.signal_id})),
        cursors: value.cursors.slice(), cursor: value.cursor, done: value.done, loaded: value.loaded,
      }]))]));
  }
  return {mount, unmount, get state() { return {items, busy, notice, scopeKey, filter, capacity, sources}; },
    _internals: {rows: snapshotPages}};
})();
