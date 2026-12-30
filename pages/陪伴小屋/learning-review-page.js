"use strict";
window.CompanionLearningReviewPage = (() => {
  const PREFIX = "/astrbot_plugin_private_companion/";
  const DIMENSION = {
    sentence_rhythm: "句读节奏",
    emoji: "表情符号",
    punctuation: "标点",
    directness: "直接程度",
    diction: "措辞",
    formatting: "排版",
    other: "其他",
  };
  const ACTION = {accept:"确认申报",reject:"驳回",adopt:"采纳建议"};
  const FILTERS = [["all","全部"],["growth","进展核实"],["style","风格采纳"],["self","复盘确认"]];
  const CHANNEL = {private:"私聊",group:"群聊",proactive:"主动消息",qzone:"QQ 空间",tts:"语音"};
  const RELATIONSHIP = {stranger:"陌生",familiar:"熟悉",close:"亲近",any:"不限"};
  const EMOTION = {normal:"常态",positive:"积极",low:"低落",guarded:"谨慎",any:"不限"};
  const INTENT = {acknowledgement:"确认接话",question:"提问",request:"请求",help:"求助",comfort:"安慰",
    play:"玩笑",tease:"打趣",intimacy:"亲昵",boundary:"边界",emotion:"情绪表达",casual:"闲聊",
    proactive:"主动联系",any:"不限"};
  const ERRORS = {growth_view_stale:"记录已变化，请重新读取。",growth_progress_decided:"这条进展已经处理。",
    growth_revision_conflict:"该成长目标已更新至新版本，请重新读取后驳回这条旧进展建议。",
    growth_progress_receipt_changed:"这条进展对应的原始经历记录已变更或撤回，请重新读取后驳回。",
    growth_progress_review_unavailable:"这条进展审阅记录已失效，请重新读取列表。",
    growth_record_unavailable:"对应的成长目标已不存在或不在当前授权范围内，请重新读取。",
    source_scope_mismatch:"原始依据所属会话范围与当前视图不一致，无法采纳。",
    source_revoked:"关联的原始依据已撤回，无法采纳。",source_expired:"关联的原始依据已过期，无法采纳。",
    expression_view_stale:"候选已变化，请重新读取。",expression_decided:"这条规则已经处理。",
    self_review_view_stale:"指导已变化，请重新读取。",self_review_decided:"这条指导已经处理。",
    bridge_unavailable:"连接暂不可用，请重新读取。",staging_not_initialized:"角色数据尚未加载，请重新读取。"};
  const UNAVAILABLE_REASONS = {
    expression_rule_window_rotated: "该条目所属会话窗口已轮换，无法在当前窗口采纳。",
    expression_rule_review_revoked: "相关样本审批已撤回或驳回，无法采纳。",
    expression_sample_changed: "依据原文已不可读取，无法采纳，只能驳回。",
    expression_applicability_invalid: "适用条件格式无效，无法采纳，只能驳回。",
    growth_revision_conflict: "该成长目标已更新至新版本，这条基于旧版本的进展建议已过期，直接驳回清理即可。",
    growth_progress_receipt_changed: "这条进展对应的原始经历记录已变更或撤回，无法再采纳，只能驳回。",
    growth_progress_review_unavailable: "这条进展审阅记录已失效，请刷新列表或驳回清理。",
    growth_record_unavailable: "对应的成长目标已不存在或不在当前授权范围内，无法采纳，只能驳回。",
    growth_management_invalid: "对应的成长目标标识无效，无法采纳，只能驳回。",
    source_scope_mismatch: "原始依据所属会话范围与当前视图不一致，无法采纳，只能驳回。",
    source_revoked: "关联的原始依据已撤回，无法采纳，只能驳回。",
    source_expired: "关联的原始依据已过期，无法采纳，只能驳回。",
    source_not_found: "关联的原始依据已不存在，无法采纳，只能驳回。",
    source_not_active: "关联的原始依据尚未生效，暂时无法采纳，只能驳回。",
    source_reference_mismatch: "关联的原始依据版本已变化，无法采纳，只能驳回。",
    source_reference_invalid: "关联的原始依据标识无效，无法采纳，只能驳回。",
    source_audience_denied: "当前对象无权读取关联的原始依据，无法采纳，只能驳回。",
    source_content_changed: "关联的原始依据内容已变更，无法采纳，只能驳回。",
    source_dependency_unavailable: "关联的上游依据已不可读取，无法采纳，只能驳回。",
    source_dependency_expired: "关联的上游依据已过期，无法采纳，只能驳回。",
    source_dependency_cycle: "关联的依据链存在异常循环，无法采纳，只能驳回。",
    source_owner_unavailable: "关联的原始依据来源暂不可用，无法采纳，只能驳回。",
    source_owner_invalid: "关联的原始依据校验未通过，无法采纳，只能驳回。",
    source_unavailable: "关联的原始依据已不可读取，无法采纳，只能驳回。",
    memory_activity_receipt_invalid: "这条进展对应的原始活动记录无效，无法采纳，只能驳回。",
    memory_activity_receipt_unavailable: "这条进展对应的原始活动记录已不可读取，无法采纳，只能驳回。",
    memory_activity_receipt_unconfirmed: "这条进展对应的原始活动尚未确认完成，无法采纳，只能驳回。",
    memory_activity_receipt_changed: "这条进展对应的原始活动记录已变更，无法采纳，只能驳回。",
    journal_dependency_changed: "这条进展对应的日记记录已修改或撤回，无法采纳，只能驳回。",
    journal_unavailable: "这条进展对应的日记记录已不可读取，无法采纳，只能驳回。",
    life_context_scope: "原始经历记录所属会话范围与当前视图不一致，无法采纳，只能驳回。",
    life_context_not_active: "原始经历记录当前尚未生效，无法采纳，只能驳回。",
    self_review_evidence_changed: "这条复盘对应的原始依据已变更或重置，无法采纳，只能驳回。",
    self_review_item_unavailable: "这条复盘指导已失效，请刷新列表或驳回清理。",
  };
  const e = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const norm = value => typeof value === "string" ? value.trim() : "";
  const positiveInt = value => Number.isInteger(value) && value > 0 ? value : null;
  function growthRevisionConflictNotice(item) {
    const base = positiveInt(item?.base_revision);
    const current = positiveInt(item?.current_revision);
    const state = norm(item?.current_state);
    const fromBase = base ? `这条基于第 ${base} 版的进展建议已过期，直接驳回清理即可。`
      : "这条基于旧版本的进展建议已过期，直接驳回清理即可。";
    if (state === "achieved") {
      return `${current ? `该成长目标已达成（当前第 ${current} 版）` : "该成长目标已达成"}，${fromBase}`;
    }
    if (state === "retired") {
      return `${current ? `该成长目标已归档（当前第 ${current} 版）` : "该成长目标已归档"}，${fromBase}`;
    }
    if (state === "proposed") {
      return `${current ? `该成长目标已修订至第 ${current} 版（待重新确认）` : "该成长目标已修订并等待重新确认"}，${fromBase}`;
    }
    if (current && (!base || current !== base)) {
      return `该成长目标已更新至第 ${current} 版，${fromBase}`;
    }
    return UNAVAILABLE_REASONS.growth_revision_conflict;
  }
  function unavailableNotice(reasonOrItem) {
    const item = reasonOrItem && typeof reasonOrItem === "object" ? reasonOrItem : null;
    const code = norm(item ? item.unavailable_reason : reasonOrItem);
    if (code === "growth_revision_conflict") return growthRevisionConflictNotice(item);
    return UNAVAILABLE_REASONS[code] || "依据已不可读取，只能驳回。";
  }
  const sameText = (left, right) => Boolean(left && right && left === right);
  const when = value => typeof value === "string" && Number.isFinite(Date.parse(value))
    ? new Date(value).toLocaleString("zh-CN",{hour12:false,month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"}) : "时间未知";
  const formatClock = (date = new Date()) => `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}:${String(date.getSeconds()).padStart(2, "0")}`;
  const relative = value => typeof value === "string" && value.startsWith(PREFIX) ? value.slice(PREFIX.length) : "";
  const MAX_REFRESH_PAGES = 10;
  let root = null, ticket = 0, readTicket = 0, sources = [], getSourcesFn = null, pages = [], data = null, lastRenderedSelected = "";
  let autoLoader = null, appendError = false;
  function destroyAutoLoader() {
    try { autoLoader?.destroy?.(); } catch (_) {}
    autoLoader = null;
  }
  function hasMoreReviews() {
    return pages.some(page => Boolean(page.next));
  }
  function syncAutoLoader() {
    const host = root?.querySelector?.("[data-review-autoscroll]");
    if (!host || !window.CompanionAutoScroll || !data) { destroyAutoLoader(); return; }
    if (!autoLoader) {
      autoLoader = window.CompanionAutoScroll.mount({
        host,
        hasMore: hasMoreReviews,
        isLoading: () => Boolean(data?.loading || data?.writing),
        hasError: () => appendError,
        errorMessage: () => appendError ? "加载更多待批阅记录失败，已保留已加载记录。" : "",
        loadedCount: () => (data?.items || []).length,
        cursor: () => pages.map(page => `${page.source?.key || ""}:${page.type}:${page.next || ""}`).sort(),
        itemLabel: "条待批阅",
        manualButtonAttrs: () => ({"data-review-more": "", ...(data?.loading || data?.writing ? {disabled: ""} : {})}),
        manualButtonLabel: "加载更多",
        scrollTopTarget: () => root?.querySelector?.(".lh-review-queue"),
        onLoadMore: () => read(ticket, "append"),
        onRetry: () => { appendError = false; return read(ticket, "append"); },
      });
    } else {
      autoLoader.refresh(host);
    }
  }
  const live = current => root?.isConnected && current === ticket;
  function routeFor(source, base, suffix) {
    return base + suffix;
  }

  async function api(method, route, value) {
    const product = window.CompanionProduct;
    const bridge = product?.bridgeNow?.() || await product?.bridgeFor?.();
    if (!bridge?.apiGet) throw Object.assign(new Error("bridge_unavailable"), {code:"bridge_unavailable"});
    let timer,response;
    try{
      response=await Promise.race([method === "GET" ? bridge.apiGet(route, value) : bridge.apiPost(route, value),
        new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error("bridge_timeout")),15000);})]);
    }finally{clearTimeout(timer);}
    if (response?.status === "error") throw Object.assign(new Error(response.message || "request_failed"), {code:response.data?.code || response.code || response.message});
    if (response?.status === "ok" && response.data !== undefined) return response.data;
    return product?.unwrap ? product.unwrap(response) : response?.data ?? response;
  }

  /* 每页记下已加载页数（`pageCount`）：刷新时从首页沿服务端返回的 live cursor
     顺读回同一页数，完整成功时以服务端返回为准替换，避免游标漂移或已撤回条目滞留。 */
  const pageKey = (sourceKey, type) => `${sourceKey}::${type}`;
  function buildPages(previousPages = []) {
    const previousByKey = new Map(previousPages.map(page => [pageKey(page.source.key, page.type), page]));
    return sources.flatMap(source => {
      const growth = relative(source.growthApi || source.api), reply = relative(source.replyApi);
      return [
        growth && {source,type:"growth",path:routeFor(source,growth,"/progress"),query:{limit:20}},
        reply && {source,type:"style",path:routeFor(source,reply,"/style"),query:{state:"pending",limit:20}},
        growth && {source,type:"self",path:routeFor(source,growth,"/self-review"),query:{state:"pending",limit:20}},
      ].filter(Boolean).map(entry => {
        const existing = previousByKey.get(pageKey(entry.source.key, entry.type));
        if (existing) {
          existing.source = entry.source;
          existing.path = entry.path;
          return existing;
        }
        return {...entry,items:[],cursors:[""],pageCount:1,next:"",loaded:false};
      });
    });
  }
  function syncSources() {
    if (typeof getSourcesFn !== "function") return;
    try {
      const latest = getSourcesFn();
      if (!Array.isArray(latest)) return;
      sources = latest.slice();
      pages = buildPages(pages);
    } catch (_) {}
  }
  const ID_FIELD = {growth:"review_id",style:"signal_id",self:"item_id"};
  /* 仅用于部分读取失败（partial）时保留未成功续读的旧行；完整读取成功时直接以服务端结果替换。 */
  function mergeRows(previous, incoming) {
    const merged = previous.slice();
    const positions = new Map(merged.map((row, position) => [keyFor(row), position]));
    incoming.forEach(row => {
      const position = positions.get(keyFor(row));
      if (position === undefined) {positions.set(keyFor(row), merged.length); merged.push(row);}
      else merged[position] = row;
    });
    return merged;
  }
  function dedupeRows(rows) {
    const seen = new Set();
    return rows.filter(row => {
      const key = keyFor(row);
      if (seen.has(key)) return false;
      seen.add(key); return true;
    });
  }
  /* 待批阅队列自身是滚动容器（`.lh-review-queue-list`，兼容回退 `.lh-review-queue`），重绘前记位置、重绘后复位。 */
  function queueNode() {
    try {
      return root?.querySelector?.(".lh-review-queue-list")
        || root?.querySelector?.(".lh-review-queue")
        || null;
    } catch (_) { return null; }
  }
  /* 按模式逐页读取：refresh 从首页沿实时 next_cursor 重读已加载页数，消除游标漂移；
     中途某页失败时标记 failed=true 并停在该页，保留前缀与旧行。 */
  async function readChain(page, options = {}) {
    const append = options.append === true;
    const rounds = append ? 1 : Math.min(MAX_REFRESH_PAGES, Math.max(1, Number(options.rounds) || 1));
    const rows = [], used = [];
    let cursor = append ? (options.startCursor || "") : "";
    let next = "", failed = false;
    for (let round = 0; round < rounds; round += 1) {
      let value;
      try {
        value = await api("GET", page.path, {...page.query, ...(cursor ? {after_id: cursor} : {})});
      } catch (_) { failed = true; break; }
      if (!Array.isArray(value?.items)) { failed = true; break; }
      used.push(cursor);
      rows.push(...value.items.filter(item => page.type !== "self" || item.kind === "ask_user")
        .map(item => ({...item, _type: page.type, _source: page.source, _id: item[ID_FIELD[page.type]]})));
      const nextCursor = typeof value.next_cursor === "string" && value.next_cursor ? value.next_cursor : "";
      next = nextCursor === cursor ? "" : nextCursor;
      if (!next) break;
      cursor = next;
    }
    return {rows, next, used, failed};
  }
  /* 读取有三种模式：
       reset   首次挂载：重建页记录，只读第 1 页；
       append  「加载更多」：往后读一页并追加；
       refresh 重新读取 / 裁决后：同步最新来源并沿实时游标重读已加载页数，完整成功时
               以服务端结果权威替换（保留滚动、选中与仍在列表里的勾选）；部分失败时
               仅保留失败来源的旧行并提示失败来源。 */
  async function read(current, modeOrOptions = "reset") {
    const opts = typeof modeOrOptions === "object" && modeOrOptions !== null
      ? modeOrOptions
      : {mode: modeOrOptions === true ? "append" : String(modeOrOptions || "reset")};
    const mode = opts.mode || "reset";
    const append = mode === "append";
    const refresh = mode === "refresh";
    const manual = opts.manual === true;
    if (!live(current) || !data || data.writing || ((append || refresh) && data.loading)) return;
    if (refresh) syncSources();
    const request = ++readTicket;
    const scrollTop = append || refresh ? queueNode()?.scrollTop : undefined;
    if (!append && !refresh) {
      const previousNotice = data?.notice || "";
      const previousError = !!data?.error;
      appendError = false;
      autoLoader?.reset?.();
      data = {loading:true, refreshing:false, writing:false, items:[], selected:"", checked:new Set(), filter:data?.filter || "all",
        notice:previousNotice, error:previousError, confirming:null, errors:0, failedLabels:[], refreshedAt:""};
      pages = buildPages();
    } else {
      data.loading = true;
      data.refreshing = refresh;
      appendError = false;
      if (manual) { data.notice = ""; data.error = false; }
    }
    render({resetScroll: !append && !refresh});
    const wanted = pages
      .filter(page => (append ? Boolean(page.next) : true))
      .map(page => ({page, append, startCursor: append ? page.next : "",
        rounds: !append && !refresh ? 1 : append ? 1 : (page.loaded ? Math.max(1, page.pageCount || page.cursors.length || 1) : 1)}));
    const fetched = await Promise.allSettled(wanted.map(({page, append: isAppend, startCursor, rounds}) =>
      readChain(page, {append: isAppend, startCursor, rounds})));
    if (!live(current) || request !== readTicket) return;
    data.errors = 0;
    const failedLabels = new Set();
    fetched.forEach((result, index) => {
      const {page, append: isAppend} = wanted[index];
      if (result.status === "rejected") {
        data.errors++;
        if (page.source?.label) failedLabels.add(page.source.label);
        return;
      }
      const value = result.value;
      if (value.failed) {
        data.errors++;
        if (page.source?.label) failedLabels.add(page.source.label);
      }
      /* 一页都没读到：旧行与旧游标原地不动，避免覆盖已加载内容。 */
      if (value.failed && !value.used.length) return;
      if (!append && !refresh) {
        page.items = dedupeRows(value.rows);
        page.cursors = value.used.length ? value.used.slice() : [""];
        page.pageCount = Math.max(1, page.cursors.length);
      } else if (isAppend) {
        page.items = dedupeRows(page.items.concat(value.rows));
        page.cursors = page.cursors.concat(value.used);
        page.pageCount = Math.max(1, page.cursors.length);
      } else if (value.failed) {
        /* 仅部分失败（partial）时保留旧行与原页数，下次刷新继续补读。 */
        page.items = mergeRows(page.items, value.rows);
      } else {
        /* 完整读取成功：以服务端结果权威替换，已外部处理或撤回的记录立即移除。 */
        page.items = dedupeRows(value.rows);
        page.cursors = value.used.length ? value.used.slice() : [""];
        page.pageCount = Math.max(1, page.cursors.length);
      }
      if (!value.failed) {
        page.next = value.next;
      }
      page.loaded = true;
    });
    data.failedLabels = [...failedLabels];
    appendError = append && data.errors > 0;
    const seen = new Set();
    data.items = pages.flatMap(page => page.items).filter(item => {
      const key = keyFor(item); if (seen.has(key)) return false; seen.add(key); return true;
    });
    data.items.sort((a,b) => (Date.parse(b.created_at || "") || 0) - (Date.parse(a.created_at || "") || 0));
    data.items.forEach(keyFor);
    /* 选中与勾选按 key 保留：刷新不该把用户正在看/正在挑的那几条换掉。 */
    const present = new Set(data.items.map(item => keyFor(item)));
    data.checked = new Set([...data.checked].filter(key => present.has(key)));
    if (data.confirming?.key && !present.has(data.confirming.key)) data.confirming = null;
    if (data.confirming?.bulk) {
      const bulkAction = data.confirming.action;
      const visible = data.items.filter(item => data.filter === "all" || item._type === data.filter);
      const hasEligible = data.checked.size > 0 && visible.some(item => data.checked.has(keyFor(item))
        && actions(item).includes(bulkAction === "accept" ? (item._type === "style" ? "adopt" : "accept") : "reject"));
      if (!hasEligible) data.confirming = null;
    }
    if (!present.has(data.selected)) data.selected = data.items[0]?._key || "";
    data.loading = false;
    data.refreshing = false;
    if (manual && data.errors === 0) data.refreshedAt = formatClock();
    render({resetScroll: !append && !refresh});
    const node = queueNode();
    if (node && Number.isFinite(scrollTop)) node.scrollTop = scrollTop;
  }

  function keyFor(item) { return item._key || (item._key = `${item._source.key}::${item._type}::${item._id}`); }
  function selectedItem() { return data?.items.find(item => keyFor(item) === data.selected) || null; }
  function title(item) {
    if (item._type === "growth") return norm(item.growth_title) || "目标已不可读取";
    if (item._type === "style") {
      const pattern = norm(item.expression?.pattern);
      if (pattern && !/^[-_—\s[\]()（）]+$/.test(pattern)) return pattern;
      return norm(item.proposal) || norm(item.observation) || "表达候选";
    }
    return norm(item.observation) || "需要确认的指导";
  }
  function typeFor(item) {
    if (item._type === "growth") return "进展核实";
    if (item._type === "self") return "复盘确认";
    if (item.expression?.kind === "grammar") return "语法句式";
    if (item.dimension === "sentence_rhythm") return "局部节奏";
    return "情境表达";
  }
  function sourceKindLabel(item) {
    if (item._type === "growth") return "成长记录";
    if (item._type === "self") return "每日复盘";
    if (item.source_kind === "shared_pack") return "分享包";
    if (item.source_kind === "legacy_expression") return "旧版表达";
    if (item.source_kind === "conversation_input") return "学习记录";
    return "角色表达";
  }
  function styleMetricLabel(item) {
    if (item._type !== "style") return "";
    const bits = [];
    if (item.dimension) bits.push(DIMENSION[item.dimension] || item.dimension);
    if (typeof item.confidence === "number" && Number.isFinite(item.confidence)) {
      bits.push(`${Math.round(item.confidence * 100)}%`);
    }
    return bits.join(" · ");
  }
  function subtitleFor(item) {
    if (item._type === "style") return norm(item.expression?.situation);
    if (item._type === "growth") {
      if (norm(item.unavailable_reason) === "growth_revision_conflict") {
        return "该成长目标已更新，这条旧版进展建议已过期";
      }
      return "成长记录中提出的进展，等待你核实";
    }
    return "每日复盘中整理出的建议，等待你确认";
  }
  function quoteFor(item, itemTitle, itemSubtitle) {
    const raw = item._type === "growth" ? norm(item.progress_note)
      : item._type === "style" ? norm(item.proposal)
        : norm(item.next_action);
    if (!raw || sameText(raw, itemTitle) || sameText(raw, itemSubtitle)) return "";
    return raw;
  }
  function observationFor(item, itemTitle, itemSubtitle, itemQuote) {
    const raw = norm(item.observation);
    if (!raw || sameText(raw, itemTitle) || sameText(raw, itemSubtitle) || sameText(raw, itemQuote)) return "";
    return raw;
  }
  function conditionChips(item) {
    const applicability = item.applicability;
    if (!applicability || typeof applicability !== "object") return [];
    const values = value => (Array.isArray(value) ? value : []).filter(entry => typeof entry === "string" && entry);
    const labels = (entries, map) => entries.map(entry => map[entry] || entry).join("、");
    const chips = [];
    const channels = values(applicability.channels);
    if (channels.length) chips.push(["频道", labels(channels, CHANNEL)]);
    const relationships = values(applicability.relationship_stages);
    if (relationships.length) chips.push(["关系", labels(relationships, RELATIONSHIP)]);
    const emotions = values(applicability.emotion_gates);
    if (emotions.length) chips.push(["情绪", labels(emotions, EMOTION)]);
    const intent = typeof applicability.intent === "string" ? applicability.intent : "";
    if (intent) chips.push(["意图", INTENT[intent] || intent]);
    const keywords = values(applicability.keywords);
    if (keywords.length) chips.push(["关键词", keywords.join("、")]);
    return chips;
  }
  function evidence(item) {
    if (Array.isArray(item.evidence)) return item.evidence;
    return [];
  }
  function actions(item) {
    if (item._type === "growth") return item.actions || [];
    if (item._type === "style") return item.actions || [];
    return item.actions || [];
  }
  function labelAction(item, action) {
    if (item._type === "self" && action === "accept") return "采纳指导";
    return ACTION[action] || "处理";
  }
  function detailBodyNode() {
    return root?.querySelector?.(".lh-review-detail-body") || null;
  }
  function render(options = {}) {
    if (!root || !data) return;
    const savedScroll = options.resetScroll ? undefined : queueNode()?.scrollTop;
    const prevDetailScroll = options.resetScroll ? undefined : detailBodyNode()?.scrollTop;
    const prevSelected = lastRenderedSelected;
    const visible = data.items.filter(item => data.filter === "all" || item._type === data.filter);
    if(!visible.some(item=>keyFor(item)===data.selected))data.selected=visible[0]?._key||"";
    const savedDetailScroll = (!options.resetScroll && prevSelected && prevSelected === data.selected)
      ? prevDetailScroll
      : undefined;
    lastRenderedSelected = data.selected;
    const current = selectedItem();
    const currentIndex = current ? visible.findIndex(item => keyFor(item) === keyFor(current)) : -1;
    const position = currentIndex + 1;
    const counts = {all:data.items.length,growth:data.items.filter(item=>item._type==="growth").length,
      style:data.items.filter(item=>item._type==="style").length,self:data.items.filter(item=>item._type==="self").length};
    const selectedVisible=visible.filter(item=>data.checked.has(keyFor(item)));
    const bulkAccept=selectedVisible.filter(item=>actions(item).includes(item._type==="style"?"adopt":"accept")).length;
    const bulkReject=selectedVisible.filter(item=>actions(item).includes("reject")).length;
    const list = visible.length ? visible.map((item,index) => {
      const key = keyFor(item);
      const itemTitle = title(item);
      const selected = key === data.selected;
      return `<div class="lh-review-row-wrap${selected?" is-selected":""}">
        <input class="lh-review-check" type="checkbox" data-review-check="${e(key)}" aria-label="选择${e(itemTitle)}"${data.checked.has(key)?" checked":""}${data.writing?" disabled":""}>
        <span class="lh-review-index">${String(index+1).padStart(2,"0")}</span>
        <button type="button" class="lh-review-row${selected?" is-selected":""}"
          data-review-select="${e(key)}" aria-pressed="${selected}">
          <span class="lh-review-row-top">
            <span class="lh-review-type is-${item._type}">${typeFor(item)}</span>
            <time class="lh-review-row-time">${e(when(item.created_at))}</time>
          </span>
          <strong class="lh-review-row-title">${e(itemTitle)}</strong>
          <small class="lh-review-row-source">${e(item._source.label)} · ${e(sourceKindLabel(item))}</small>
        </button></div>`;
    }).join("")
      : `<div class="lh-review-empty">${data.loading?"正在读取…":"没有待处理记录"}</div>`;
    let detail = `<div class="lh-review-detail-empty">选择一条记录</div>`;
    if (current) {
      const currentKey = keyFor(current);
      const itemTitle = title(current);
      const subtitle = subtitleFor(current);
      const quote = quoteFor(current, itemTitle, subtitle);
      const observation = observationFor(current, itemTitle, subtitle, quote);
      const metric = styleMetricLabel(current);
      const proof = evidence(current);
      const conditions = conditionChips(current);
      const avoid = current._type === "style" ? norm(current.expression?.avoid) : "";
      const confirmation = data.confirming?.key === currentKey
        ? `<div class="lh-review-confirm" role="alertdialog"><span>确认${e(labelAction(current,data.confirming.action))}？</span>
          <button type="button" data-review-confirm="yes"${data.writing?" disabled":""}>确认</button><button type="button" data-review-confirm="no">取消</button></div>` : "";
      const detailActions = [...actions(current)].sort((left,right)=>(left==="reject"?0:1)-(right==="reject"?0:1))
        .map(action => action === "reject"
          ? `<button type="button" class="lh-review-reject" data-review-stage="reject" data-review-key="${e(currentKey)}" ${data.writing?"disabled":""}>${labelAction(current,action)}</button>`
          : `<button type="button" class="lh-command is-primary"
          data-review-stage="${e(action)}" data-review-key="${e(currentKey)}" ${data.writing?"disabled":""}>${labelAction(current,action)}</button>`).join("");
      const metaBits = [];
      if (current.last_injected_at) metaBits.push(`最近注入 ${when(current.last_injected_at)}`);
      if (current.decided_at) metaBits.push(`决定于 ${when(current.decided_at)}`);
      if (Number(current.injections) > 0) metaBits.push(`注入 ${Number(current.injections)} 次`);
      const meta = metaBits.join(" · ");
      const source = current._source.label;
      const canPrev = currentIndex > 0;
      const canNext = currentIndex >= 0 && currentIndex < visible.length - 1;
      detail = `<article class="lh-review-detail">
        <div class="lh-review-detail-top">
          <header class="lh-review-detail-head">
            <div class="lh-review-detail-chips">
              <span class="lh-review-chip is-pending"><i></i>待批阅</span>
              <span class="lh-review-chip is-type is-${current._type}">${typeFor(current)}</span>
              ${metric?`<span class="lh-review-chip is-metric">${e(metric)}</span>`:""}
            </div>
            <div class="lh-review-detail-head-meta">
              <span class="lh-review-position">第 ${String(position).padStart(2,"0")} / ${String(visible.length).padStart(2,"0")} 条</span>
              <button type="button" class="lh-review-back-queue" data-review-back-queue aria-label="返回待批阅队列">↑ 返回队列</button>
            </div>
          </header>
          <dl class="lh-review-meta-grid">
            <div><dt>归属</dt><dd>${e(source)}</dd></div>
            <div><dt>来源</dt><dd>${e(sourceKindLabel(current))}</dd></div>
            <div><dt>记录于</dt><dd>${e(when(current.created_at))}</dd></div>
          </dl>
        </div>
        <div class="lh-review-detail-body">
          <div class="lh-review-detail-title"><h2>${e(itemTitle)}</h2>${subtitle?`<p>${e(subtitle)}</p>`:""}</div>
          ${quote?`<blockquote class="lh-review-quote"><p>${e(quote)}</p></blockquote>`:""}
          ${observation?`<section class="lh-review-observation"><span>观察</span><p>${e(observation)}</p></section>`:""}
          ${avoid?`<div class="lh-review-avoid"><span>何时不用</span><p>${e(avoid)}</p></div>`:""}
          ${conditions.length?`<div class="lh-review-conditions"><span>适用条件</span><div>${conditions.map(([label,value])=>`<span class="lh-review-condition"><em>${label}</em>${e(value)}</span>`).join("")}</div></div>`:""}
          ${current._type==="style"&&current.source_kind==="shared_pack"?`<p class="lh-review-meta">分享包 · ${e(current.source_title||"导入规则")}</p>`:""}
          ${current._type==="style"&&(current.positive_feedback||current.negative_feedback)?`<p class="lh-review-meta">明确反馈 · 认可 ${e(current.positive_feedback||0)} / 不喜欢 ${e(current.negative_feedback||0)}</p>`:""}
          ${current._type==="style"&&current.review_reason?`<p class="lh-review-feedback-reason">${e(current.review_reason)}</p>`:""}
          ${current.unavailable_reason?`<p class="lh-review-unavailable">${e(unavailableNotice(current))}</p>`:""}
          ${proof.length?`<details class="lh-review-evidence"${proof.length<=3?" open":""}><summary>依据 · ${proof.length} 条</summary><ol>${proof.map(text=>`<li>${e(text)}</li>`).join("")}</ol></details>`:""}
        </div>
        <div class="lh-review-detail-bottom">
          ${confirmation}
          <footer class="lh-review-detail-foot">
            <div class="lh-review-detail-meta">${e(meta)}</div>
            <div class="lh-review-detail-actions">
              <button type="button" class="lh-review-nav-btn" data-review-prev${canPrev?"":" disabled"}><kbd>K</kbd> 上一条</button>
              <button type="button" class="lh-review-nav-btn" data-review-next${canNext?"":" disabled"}><kbd>J</kbd> 下一条</button>
              ${detailActions}
            </div>
          </footer>
        </div></article>`;
    }
    const bulkConfirm=data.confirming?.bulk?`<div class="lh-review-confirm lh-review-bulk-confirm" role="alertdialog">
      <span>确认${data.confirming.action==="accept"?"批量采纳":"批量驳回"} ${data.confirming.action==="accept"?bulkAccept:bulkReject} 条记录？</span>
      <button type="button" data-review-confirm="yes"${data.writing?" disabled":""}>确认</button><button type="button" data-review-confirm="no">取消</button></div>`:"";
    const partialMessage = data.failedLabels?.length
      ? `部分记录归属暂时无法读取（${data.failedLabels.join("、")}），已保留之前显示的记录`
      : "部分记录归属暂时无法读取，已保留之前显示的记录";
    const emptyBody = !data.loading && !visible.length
      ? (hasMoreReviews()
        ? `<div class="lh-review-layout"><section class="lh-review-queue">
            <header class="lh-review-queue-head"><div><h3>待批阅</h3><p>本页已处理完毕，还有更多待批阅记录</p></div><span>0 / ${data.items.length}</span></header>
            <footer class="lh-review-queue-foot"><span>还有更多待批阅记录</span>
              ${window.CompanionAutoScroll
                ? `<div class="lh-review-autoscroll" data-review-autoscroll></div>`
                : `<button type="button" class="lh-command" data-review-more${data.loading||data.writing?" disabled":""}>加载更多</button>`}</footer>
          </section>${detail}</div>`
        : `<section class="lh-review-empty-state" role="status">
          <span class="lh-review-empty-icon" aria-hidden="true"><i data-lucide="${data.items.length ? "filter" : "check-circle-2"}"></i></span>
          <h3>${data.items.length ? "该分类下暂无待批阅记录" : "当前没有待批阅记录"}</h3>
          <p>${data.items.length ? "其他分类中仍有待处理条目，可切回「全部」查看。" : "陪伴中整理出的成长进展、表达候选与每日复盘会出现在这里，随时回来核实与裁决。"}</p>
          <div class="lh-review-empty-actions">
            ${data.filter !== "all" && data.items.length ? `<button type="button" class="lh-review-empty-btn is-primary" data-review-filter="all">查看全部（${data.items.length}）</button>` : ""}
            <a class="lh-review-empty-btn" href="#manage/learning/chain">成长链路</a>
            <a class="lh-review-empty-btn" href="#manage/learning/expression">表达学习</a>
            <a class="lh-review-empty-btn" href="#manage/learning/reflection">每日复盘</a>
          </div>
        </section>`)
      : `<div class="lh-review-layout"><section class="lh-review-queue">
        <header class="lh-review-queue-head"><div><h3>待批阅</h3><p>按记录时间排列 · 逐条读，逐条定</p></div><span>${visible.length} / ${data.items.length}</span></header>
        <div class="lh-review-queue-list">${list}</div>
        <footer class="lh-review-queue-foot"><span>显示 ${visible.length} / ${data.items.length} 条</span>
          ${window.CompanionAutoScroll
            ? (hasMoreReviews() || visible.length ? `<div class="lh-review-autoscroll" data-review-autoscroll></div>` : "")
            : (hasMoreReviews() ? `<button type="button" class="lh-command" data-review-more${data.loading||data.writing?" disabled":""}>加载更多</button>` : "")}</footer></section>
        ${detail}</div>`;
    root.innerHTML = `<header class="lh-review-head"><div class="lh-review-head-copy">
        <h2>审阅中心</h2>
        <p>把陪伴里学到的分寸与进展整理成手稿，逐条核实与裁决。</p></div>
      <div class="refresh-cluster">${data.refreshedAt?`<span class="refresh-stamp" role="status">刚刚已刷新 ${e(data.refreshedAt)}</span>`:""}<button type="button" class="lh-review-refresh${data.refreshing?" is-refreshing":""}" data-review-refresh aria-label="重新读取" title="重新读取" aria-busy="${data.refreshing?"true":"false"}" ${data.loading||data.writing?"disabled":""}><i data-lucide="refresh-cw" aria-hidden="true"></i><span>${data.refreshing?"刷新中…":"刷新"}</span></button></div></header>
      <div class="lh-review-toolbar"><div class="lh-review-filters" role="group" aria-label="审阅类型">
        ${FILTERS.map(([id,label])=>
          `<button type="button" data-review-filter="${id}" aria-pressed="${data.filter===id}">${label}<span>${counts[id]}</span></button>`).join("")}</div>
        <div class="lh-review-selection"><label class="lh-review-select-all"><input type="checkbox" data-review-check-all${visible.length&&selectedVisible.length===visible.length?" checked":""}${!visible.length||data.writing?" disabled":""}>全选</label>
          <span class="lh-review-selected-count">已选 ${selectedVisible.length}</span>
          <button type="button" class="lh-review-bulk-accept" data-review-bulk="accept"${!bulkAccept||data.writing?" disabled":""}>批量采纳${bulkAccept?` · ${bulkAccept}`:""}</button>
          <button type="button" class="lh-review-bulk-reject" data-review-bulk="reject"${!bulkReject||data.writing?" disabled":""}>批量驳回${bulkReject?` · ${bulkReject}`:""}</button></div></div>
      ${data.notice?`<p class="lh-inline-status ${data.error?"is-error":""}" role="status">${e(data.notice)}</p>`:""}
      ${data.errors?`<p class="lh-inline-status" role="status">${e(partialMessage)}</p>`:""}
      ${bulkConfirm}${emptyBody}`;
    if (Number.isFinite(savedScroll)) {
      const node = queueNode();
      if (node) node.scrollTop = savedScroll;
    }
    if (Number.isFinite(savedDetailScroll)) {
      const detailNode = detailBodyNode();
      if (detailNode) detailNode.scrollTop = savedDetailScroll;
    }
    syncAutoLoader();
    { const _n = [...(root?.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; window.lucide?.createIcons({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
  }

  /* 裁决成功后就地跨来源摘除该条及其同 signal_id 兄弟副本，并平滑衔接相邻条目，告别每次点击 10–30 次 GET 扇出。 */
  function dropItem(item) {
    const key = keyFor(item);
    const sharedStyleId = item?._type === "style" && item.signal_id ? String(item.signal_id) : "";
    const matchesItem = row =>
      keyFor(row) === key
      || (sharedStyleId && row._type === "style" && String(row.signal_id || "") === sharedStyleId);
    const visibleBefore = data.items.filter(row => data.filter === "all" || row._type === data.filter);
    const idx = visibleBefore.findIndex(row => keyFor(row) === key);
    let nextCandidate = null;
    if (idx >= 0) {
      for (let i = idx + 1; i < visibleBefore.length; i += 1) {
        if (!matchesItem(visibleBefore[i])) { nextCandidate = visibleBefore[i]; break; }
      }
      if (!nextCandidate) {
        for (let i = idx - 1; i >= 0; i -= 1) {
          if (!matchesItem(visibleBefore[i])) { nextCandidate = visibleBefore[i]; break; }
        }
      }
    }
    const droppedKeys = new Set([key]);
    for (const row of data.items) if (matchesItem(row)) droppedKeys.add(keyFor(row));
    pages.forEach(page => {
      page.items = page.items.filter(row => {
        if (matchesItem(row)) { droppedKeys.add(keyFor(row)); return false; }
        return true;
      });
    });
    data.items = data.items.filter(row => !matchesItem(row));
    const checked = new Set(data.checked);
    droppedKeys.forEach(k => checked.delete(k));
    data.checked = checked;
    if (droppedKeys.has(data.selected)) data.selected = nextCandidate ? keyFor(nextCandidate) : "";
    if (data.confirming?.key && droppedKeys.has(data.confirming.key)) data.confirming = null;
  }
  async function decide(item, action) {
    if (data.writing || !item || !actions(item).includes(action)) return;
    const current = ticket;
    data.writing = true; data.confirming = null; data.notice = ""; data.error = false; render();
    try {
      const base = item._type === "style" ? relative(item._source.replyApi) : relative(item._source.growthApi || item._source.api);
      let path, body;
      const operation_key = `learning-review-${Date.now()}-${Math.random().toString(36).slice(2,10)}`;
      if (item._type === "growth") {
        path = base + "/progress/command";
        body = {review_id:item.review_id,action,expected_revision:item.base_revision,view_token:item.view_token,operation_key};
      } else if (item._type === "style") {
        path = base + "/style/command";
        body = {signal_id:item.signal_id,action,view_token:item.view_token,operation_key};
      } else {
        path = base + "/self-review/command";
        body = {item_id:item.item_id,action,view_token:item.view_token,operation_key};
      }
      await api("POST",routeFor(item._source,"",path),body);
      if (!live(current)) return;
      /* 乐观增量更新：取消在途旧读取、直接从本地移除该条并平滑切到下一条，不再扇出全源 GET 刷新。 */
      readTicket += 1; data.loading = false;
      dropItem(item);
      data.writing = false;
      data.notice = action === "reject" ? "已驳回。" : item._type === "growth" ? "已确认申报。" : "已采纳。";
      window.CompanionToast?.(data.notice);
      render();
      const remainingVisible = data.items.filter(row => data.filter === "all" || row._type === data.filter);
      if (!remainingVisible.length && hasMoreReviews()) {
        void read(current, {mode: "append"});
      }
    } catch (error) {
      if (!live(current)) return;
      data.writing = false; data.error = true; data.notice = ERRORS[error?.code] || "操作未完成，请重新读取。";
      render();
      if (error?.code === "expression_view_stale") {
        void read(current, {mode: "refresh"});
      }
    }
  }

  async function decideBatch(action) {
    if(data.writing)return;
    const visible=data.items.filter(item=>data.filter==="all"||item._type===data.filter);
    const selected=visible.filter(item=>data.checked.has(keyFor(item)));
    const requests=selected.map(item=>({item,command:item._type==="style"?(action==="accept"?"adopt":"reject"):action}))
      .filter(({item,command})=>actions(item).includes(command));
    if(!requests.length){data.notice="所选记录没有可用的对应操作。";data.error=true;render();return;}
    const current=ticket;
    data.writing=true;data.confirming=null;data.notice="";render();
    let completed=0,failed=null;
    const decided=[];

    // Group style items by source (deduping shared signal_id across sibling sources)
    // so each source executes ONE atomic POST /style/command/batch transaction!
    const styleGroups = new Map();
    const seenStyleSignals = new Set();
    const otherRequests = [];
    for (const req of requests) {
      if (req.item._type === "style") {
        const sigId = String(req.item.signal_id || "");
        if (sigId && seenStyleSignals.has(sigId)) continue;
        if (sigId) seenStyleSignals.add(sigId);
        const sKey = req.item._source?.key || req.item._source?.replyApi || "default";
        if (!styleGroups.has(sKey)) styleGroups.set(sKey, {source: req.item._source, entries: []});
        styleGroups.get(sKey).entries.push(req);
      } else {
        otherRequests.push(req);
      }
    }

    const STYLE_BATCH_CHUNK = 100;
    for (const {source, entries} of styleGroups.values()) {
      if (!live(current)) return;
      const base = relative(source.replyApi);
      for (let offset = 0; offset < entries.length; offset += STYLE_BATCH_CHUNK) {
        if (!live(current)) return;
        const chunk = entries.slice(offset, offset + STYLE_BATCH_CHUNK);
        const batchOpKey = `learning-review-batch-${Date.now()}-${offset}-${Math.random().toString(36).slice(2,10)}`;
        let usedBatch = false;
        if (chunk.length > 1) {
          try {
            const resp = await api("POST", routeFor(source, base, "/style/command/batch"), {
              items: chunk.map(({item, command}) => ({
                signal_id: item.signal_id, action: command, view_token: item.view_token,
              })),
              operation_key: batchOpKey,
            });
            if (Array.isArray(resp?.results)) {
              usedBatch = true;
              const byId = new Map(chunk.map(e => [e.item.signal_id, e.item]));
              for (const row of resp.results) {
                if (row?.ok && byId.has(row.signal_id)) {
                  decided.push(byId.get(row.signal_id));
                  completed += 1;
                } else if (!row?.ok && !failed) {
                  failed = {code: row?.code || "request_failed"};
                }
              }
            }
          } catch (err) {
            // Graceful fallback to single-item command ONLY if backend doesn't support /batch yet.
            if (err?.code && !["not_found", "invalid_response", "request_failed"].includes(err.code)) {
              failed = err;
              usedBatch = true;
            }
          }
        }
        if (!usedBatch) {
          for (const {item, command} of chunk) {
            if (!live(current)) return;
            try {
              const operation_key = `learning-review-batch-${Date.now()}-${Math.random().toString(36).slice(2,10)}`;
              await api("POST", routeFor(item._source, base, "/style/command"), {
                signal_id: item.signal_id, action: command, view_token: item.view_token, operation_key,
              });
              decided.push(item);
              completed += 1;
            } catch (error) { failed = error; break; }
          }
        }
        if (failed) break;
      }
    }

    for (const {item, command} of otherRequests) {
      if (!live(current)) return;
      try {
        const base = relative(item._source.growthApi || item._source.api);
        const operation_key = `learning-review-batch-${Date.now()}-${Math.random().toString(36).slice(2,10)}`;
        if (item._type === "growth") {
          await api("POST", routeFor(item._source, base, "/progress/command"), {
            review_id: item.review_id, action: command, expected_revision: item.base_revision,
            view_token: item.view_token, operation_key,
          });
        } else {
          await api("POST", routeFor(item._source, base, "/self-review/command"), {
            item_id: item.item_id, action: command, view_token: item.view_token, operation_key,
          });
        }
        decided.push(item);
        completed += 1;
      } catch (error) { failed = error; break; }
    }
    if (!live(current)) return;
    data.writing = false; data.checked.clear(); data.confirming = null;
    readTicket += 1; data.loading = false;
    decided.forEach(dropItem);
    data.notice = failed ? `已处理 ${completed} 条，其余未提交。${ERRORS[failed?.code] || "请刷新后核对。"}` : `已处理 ${completed} 条。`;
    data.error = !!failed;
    if (!failed && completed > 0) window.CompanionToast?.(data.notice);
    render();
    if (failed?.code === "expression_view_stale") {
      void read(current, {mode: "refresh"});
    } else {
      const remainingVisible = data.items.filter(row => data.filter === "all" || row._type === data.filter);
      if (!remainingVisible.length && hasMoreReviews()) {
        void read(current, {mode: "append"});
      }
    }
  }

  function isStackedLayout() {
    try {
      if (typeof window?.matchMedia === "function" && window.matchMedia("(max-width: 820px)").matches) return true;
      const width = Number(root?.getBoundingClientRect?.().width || root?.clientWidth || 0);
      if (width > 0 && width <= 820) return true;
    } catch (_) {}
    return false;
  }
  function prefersReducedMotion() {
    try {
      if (root?.ownerDocument?.documentElement?.dataset?.motion === "off") return true;
      if (typeof window?.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return true;
    } catch (_) {}
    return false;
  }
  function scrollTargetIntoView(selector) {
    if (!root?.querySelector) return;
    try {
      const node = root.querySelector(selector);
      node?.scrollIntoView?.({behavior: prefersReducedMotion() ? "auto" : "smooth", block: "start"});
    } catch (_) { /* 精简测试 DOM 无需滚动 */ }
  }
  function scrollSelectedIntoView() {
    if (!root?.querySelectorAll || !data?.selected) return;
    try {
      const rows = root.querySelectorAll("[data-review-select]");
      for (const row of rows) {
        if (row?.dataset?.reviewSelect === data.selected) {
          const target = row.closest?.(".lh-review-row-wrap") || row;
          target.scrollIntoView?.({block:"nearest"});
          break;
        }
      }
    } catch (_) { /* 精简测试 DOM 无需滚动 */ }
  }
  function selectStep(delta) {
    if (!data) return;
    const visible = data.items.filter(item => data.filter === "all" || item._type === data.filter);
    const index = visible.findIndex(item => keyFor(item) === data.selected);
    const nextIndex = index + delta;
    if (index < 0 || nextIndex < 0 || nextIndex >= visible.length) return;
    data.selected = keyFor(visible[nextIndex]);
    data.confirming = null;
    render();
    scrollSelectedIntoView();
  }
  function isEditableTarget(target) {
    if (!target) return false;
    const tag = String(target.tagName || "").toUpperCase();
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
    if (target.isContentEditable) return true;
    const editable = target.getAttribute?.("contenteditable");
    if (editable === "" || editable === "true") return true;
    if (target.closest?.("input, textarea, select, [contenteditable=''], [contenteditable='true']")) return true;
    return false;
  }
  function onKeydown(event) {
    if (!root?.isConnected || !data || data.writing) return;
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.altKey) return;
    if (isEditableTarget(event.target)) return;
    if (root.ownerDocument?.querySelector?.("dialog[open]")) return;
    const key = String(event.key || "").toLowerCase();
    if (key === "j") {
      event.preventDefault?.();
      selectStep(1);
    } else if (key === "k") {
      event.preventDefault?.();
      selectStep(-1);
    } else if (key === "a") {
      const item = selectedItem();
      const acceptAction = item?._type === "style" ? "adopt" : "accept";
      if (item && actions(item).includes(acceptAction)) {
        event.preventDefault?.();
        void decide(item, acceptAction);
      }
    } else if (key === "d") {
      const item = selectedItem();
      if (item && actions(item).includes("reject")) {
        event.preventDefault?.();
        void decide(item, "reject");
      }
    } else if (key === "escape" && data.confirming) {
      event.preventDefault?.();
      data.confirming = null;
      render();
    }
  }
  function onClick(event) {
    if(!data||data.writing)return;
    const filter = event.target.closest("[data-review-filter]");
    if (filter) { data.filter=filter.dataset.reviewFilter; data.confirming=null; autoLoader?.reset?.(); render({resetScroll:true}); return; }
    if (event.target.closest("[data-review-refresh]")) { void read(ticket, {mode: "refresh", manual: true}); return; }
    if (event.target.closest("[data-review-more]")) { void read(ticket, "append"); return; }
    if (event.target.closest("[data-review-prev]")) { selectStep(-1); return; }
    if (event.target.closest("[data-review-next]")) { selectStep(1); return; }
    if (event.target.closest("[data-review-back-queue]")) { scrollTargetIntoView(".lh-review-queue"); return; }
    const bulk=event.target.closest("[data-review-bulk]");
    if(bulk){
      const action=bulk.dataset.reviewBulk;
      const visible=data.items.filter(item=>data.filter==="all"||item._type===data.filter);
      const eligible=visible.filter(item=>data.checked.has(keyFor(item))
        &&actions(item).includes(action==="accept"?(item._type==="style"?"adopt":"accept"):"reject"));
      if(!eligible.length)return;
      data.confirming={bulk:true,action};render();return;
    }
    const select = event.target.closest("[data-review-select]");
    if (select) {
      data.selected=select.dataset.reviewSelect;
      data.confirming=null;
      render();
      if (isStackedLayout()) scrollTargetIntoView(".lh-review-detail");
      return;
    }
    const staged = event.target.closest("[data-review-stage]");
    if (staged) { data.confirming={key:staged.dataset.reviewKey,action:staged.dataset.reviewStage}; render(); return; }
    const confirm = event.target.closest("[data-review-confirm]");
    if (confirm) {
      if (confirm.dataset.reviewConfirm==="no") { data.confirming=null; render(); return; }
      if(data.confirming?.bulk){void decideBatch(data.confirming.action);return;}
      const item=selectedItem(), action=data.confirming?.action;
      if (item) void decide(item,action);
    }
  }
  function onChange(event){
    if(!data||data.writing)return;
    const checkbox=event.target.closest("[data-review-check]");
    if(checkbox){checkbox.checked?data.checked.add(checkbox.dataset.reviewCheck):data.checked.delete(checkbox.dataset.reviewCheck);if(data.confirming?.bulk)data.confirming=null;render();return;}
    if(event.target.closest("[data-review-check-all]")){
      const visible=data.items.filter(item=>data.filter==="all"||item._type===data.filter);
      data.checked.clear();if(event.target.checked)visible.forEach(item=>data.checked.add(keyFor(item)));if(data.confirming?.bulk)data.confirming=null;render();
    }
  }
  function mount(host, options = {}) {
    unmount(); root=host; getSourcesFn=typeof options.getSources==="function"?options.getSources:null;
    sources=Array.isArray(options.sources)?options.sources.slice():(getSourcesFn?(()=>{try{const list=getSourcesFn();return Array.isArray(list)?list.slice():[];}catch(_){return [];}})():[]);
    root?.addEventListener("click",onClick);root?.addEventListener("change",onChange);window.addEventListener?.("keydown",onKeydown);
    data={loading:false,refreshing:false,writing:false,items:[],selected:"",checked:new Set(),filter:"all",notice:"",error:false,confirming:null,errors:0,failedLabels:[],refreshedAt:""};
    const current=++ticket;
    if (sources.length) void read(current); else render();
  }
  function unmount() { destroyAutoLoader(); appendError=false; ticket++;readTicket++; root?.removeEventListener("click",onClick);root?.removeEventListener("change",onChange);window.removeEventListener?.("keydown",onKeydown);root=null;sources=[];getSourcesFn=null;pages=[];data=null;lastRenderedSelected=""; }
  return {mount,unmount,get state(){return data;}};
})();
