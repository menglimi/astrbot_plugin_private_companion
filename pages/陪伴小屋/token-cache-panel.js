/* 陪伴小屋 · 原生零配置「Token 与缓存诊断仪表盘」
   挂接于「陪伴小屋 → 管理 → 治理与维护 → 缓存诊断（#manage/maintenance/cache）」。
   展示四协议真实 KV-Cache 命中率、任务与模型拆解、一键中文缓存体检与近期调用明细。 */
"use strict";
(function (rootScope) {
  const RING_RADIUS = 62;
  const RING_CIRCUMFERENCE = Number((2 * Math.PI * RING_RADIUS).toFixed(2));
  const RECENT_DISPLAY_LIMIT = 15;

  const RANGES = [
    ["24h", "今日 24h"],
    ["7d", "近 7 天"],
    ["30d", "近 30 天"],
  ];

  const TASK_ORDER = [
    "main_chat",
    "decision_laya",
    "vision",
    "proactive",
    "memory",
    "background",
  ];

  const TASK_LABELS = {
    main_chat: "主对话聊天",
    decision_laya: "Laya 判断决策",
    vision: "视觉看图理解",
    proactive: "主动联系与生活",
    memory: "记忆整理与检索",
    background: "后台任务",
  };

  const PROTOCOL_LABELS = {
    openai: "OpenAI",
    anthropic: "Anthropic",
    deepseek: "DeepSeek",
    gemini: "Gemini",
    normalized: "标准回执",
    unknown: "未知协议",
  };

  const ERROR_MESSAGES = {
    token_cache_request_invalid: "查询参数无效，请切换时间范围后重试。",
    token_cache_unavailable: "Token 与缓存遥测服务暂不可用，请稍后刷新重试。",
    dashboard_identity_required: "请从已登录的 AstrBot 管理界面打开陪伴小屋。",
    core_access_required: "当前管理账号没有查看 Token 与缓存诊断的权限。",
    staging_host_terminated: "插件已停止运行，重新启用后再查看。",
  };

  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, ch => (
    {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]
  ));

  function formatNumber(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return "0";
    return new Intl.NumberFormat("zh-CN", {maximumFractionDigits: 0}).format(n);
  }

  function formatCompactTokens(value) {
    const n = Number(value);
    if (!Number.isFinite(n) || n <= 0) return "0";
    if (n >= 1000000) return (n / 1000000).toFixed(2) + "M";
    if (n >= 10000) return (n / 1000).toFixed(1) + "K";
    return formatNumber(n);
  }

  function formatPercent(value) {
    if (value == null || !Number.isFinite(Number(value))) return "—";
    return Math.max(0, Math.min(100, Number(value))).toFixed(1) + "%";
  }

  function formatMs(value) {
    if (value == null || !Number.isFinite(Number(value))) return "—";
    const ms = Number(value);
    if (ms < 1000) return Math.round(ms) + " ms";
    return (ms / 1000).toFixed(2) + " s";
  }

  function formatTime(iso) {
    if (!iso || typeof iso !== "string") return "—";
    const ts = Date.parse(iso);
    if (!Number.isFinite(ts)) return iso.slice(0, 19);
    const d = new Date(ts);
    const pad = n => String(n).padStart(2, "0");
    return `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }

  function resolveModelLabel(modelId, providerId) {
    const cleanModel = String(modelId || "").trim();
    if (cleanModel && cleanModel !== "未标注模型") return cleanModel;
    const cleanProvider = String(providerId || "").trim();
    if (cleanProvider.includes("/")) {
      const tail = cleanProvider.split("/").pop().trim();
      if (tail) return tail;
    }
    return cleanProvider || "默认模型";
  }

  function formatProviderModelPair(providerId, modelId) {
    const prov = String(providerId || "").trim();
    const model = resolveModelLabel(modelId, prov);
    if (!prov) return model;
    if (prov === model || prov.endsWith("/" + model)) return prov;
    return `${prov} / ${model}`;
  }

  function hitRateTier(rate) {
    if (rate == null || !Number.isFinite(Number(rate))) return "idle";
    const n = Number(rate);
    if (n >= 70) return "high";
    if (n >= 40) return "medium";
    return "low";
  }

  function tierLabel(tier) {
    if (tier === "high") return "缓存命中优秀";
    if (tier === "medium") return "缓存命中一般";
    if (tier === "low") return "缓存命中偏低";
    return "等待缓存回执";
  }

  function describeError(error, fallback) {
    const code = typeof error?.code === "string" ? error.code : "";
    if (code && ERROR_MESSAGES[code]) return ERROR_MESSAGES[code];
    if (typeof error?.message === "string" && error.message.trim() && !/^[a-z0-9_]+$/.test(error.message.trim())) {
      return error.message.trim();
    }
    return fallback;
  }

  function ringOffsetFor(rate) {
    if (rate == null || !Number.isFinite(Number(rate))) return RING_CIRCUMFERENCE;
    const clamped = Math.max(0, Math.min(100, Number(rate)));
    return Number((RING_CIRCUMFERENCE * (1 - clamped / 100)).toFixed(2));
  }

  function buildTaskCountMap(summary, recentData) {
    const counts = {all: 0};
    for (const key of TASK_ORDER) counts[key] = 0;
    const hasSummary = Boolean(summary && Array.isArray(summary.by_task));
    const byTask = hasSummary ? summary.by_task : [];
    let sumCalls = 0;
    for (const row of byTask) {
      const k = String(row?.task_kind || "");
      const c = Number(row?.calls) || 0;
      if (k) counts[k] = (counts[k] || 0) + c;
      sumCalls += c;
    }
    if (hasSummary) {
      const totalFromSummary = Number(summary?.totals?.calls);
      counts.all = Number.isFinite(totalFromSummary) ? Math.max(0, totalFromSummary) : sumCalls;
      return counts;
    }
    if (recentData && Number.isFinite(Number(recentData.total))) {
      counts.all = Math.max(0, Number(recentData.total));
    }
    return counts;
  }

  function renderHeroMarkup(summary) {
    const totals = summary?.totals || {};
    const calls = Number(totals.calls) || 0;
    if (calls === 0) {
      return `
        <div class="tcd-empty" data-tcd-empty role="status">
          <span class="tcd-empty-emblem" aria-hidden="true"><i data-lucide="sparkles"></i></span>
          <strong>还没有新的调用记录，发一条消息后这里会自动亮起</strong>
          <p>零配置自动采集 OpenAI / Anthropic / DeepSeek / Gemini 四协议真实缓存回执与首字延迟，无需额外安装费用统计插件。</p>
        </div>
      `;
    }

    const hitRate = totals.reported_cache_hit_rate != null ? totals.reported_cache_hit_rate : totals.cache_hit_rate;
    const tier = hitRateTier(hitRate);
    const dashOffset = ringOffsetFor(hitRate);
    const coverage = Number(totals.cache_telemetry_coverage);
    const hasCoverage = Number.isFinite(coverage);
    const unreportedShare = hasCoverage && coverage < 100
      ? Math.max(0, Number((100 - coverage).toFixed(1)))
      : 0;
    const coverageNote = unreportedShare > 0
      ? `实报覆盖 ${formatPercent(coverage)}（未上报 ${formatPercent(unreportedShare)}）`
      : `回执覆盖 ${formatPercent(totals.cache_telemetry_coverage)}`;
    const protocols = Array.isArray(summary?.protocols) ? summary.protocols : [];
    const protoHtml = protocols.length
      ? `<div class="tcd-proto-row">${protocols.map(p => (
        `<span class="tcd-proto-tag">${escapeHtml(PROTOCOL_LABELS[p.protocol] || p.label || p.protocol)} · ${escapeHtml(formatNumber(p.calls))}</span>`
      )).join("")}</div>`
      : "";

    return `
      <div class="tcd-hero" data-tcd-hero>
        <div class="tcd-ring-card" data-tier="${escapeHtml(tier)}" data-tcd-ring-card>
          <div class="tcd-ring-wrap" role="img" aria-label="真实缓存命中率 ${escapeHtml(formatPercent(hitRate))}">
            <svg class="tcd-ring-svg" viewBox="0 0 156 156" aria-hidden="true">
              <circle class="tcd-ring-hairline" cx="78" cy="78" r="51"></circle>
              <circle class="tcd-ring-track" cx="78" cy="78" r="${RING_RADIUS}"></circle>
              <circle class="tcd-ring-arc" cx="78" cy="78" r="${RING_RADIUS}"
                stroke-dasharray="${RING_CIRCUMFERENCE}"
                stroke-dashoffset="${dashOffset}"></circle>
            </svg>
            <div class="tcd-ring-center">
              <strong class="tcd-ring-value" data-tcd-hit-rate>${escapeHtml(formatPercent(hitRate))}</strong>
              <span class="tcd-ring-label">真实缓存命中率</span>
            </div>
          </div>
          <div class="tcd-ring-meta">
            <span class="tcd-tier-pill" data-tier="${escapeHtml(tier)}">${escapeHtml(tierLabel(tier))}</span>
            <span class="tcd-ring-footnote" data-tcd-coverage-note>已节省输入 ${escapeHtml(formatCompactTokens(totals.estimated_saved_input_tokens))} Token · ${escapeHtml(coverageNote)}</span>
          </div>
        </div>

        <div class="tcd-kpi-grid" aria-label="核心用量与延迟指标">
          <div class="tcd-kpi-tile" data-kpi="cached">
            <div class="tcd-kpi-label"><span>已命中缓存输入</span><i data-lucide="zap" aria-hidden="true"></i></div>
            <strong class="tcd-kpi-value is-ok" data-tcd-cached-tokens>${escapeHtml(formatNumber(totals.cached_input_tokens || 0))}</strong>
            <span class="tcd-kpi-sub">缓存写入 ${escapeHtml(formatNumber(totals.cache_creation_tokens || 0))} · 有效回执 ${escapeHtml(formatNumber(totals.cache_reported_calls || 0))} 次</span>
          </div>
          <div class="tcd-kpi-tile" data-kpi="io">
            <div class="tcd-kpi-label"><span>总输入 / 总输出</span><i data-lucide="layers-3" aria-hidden="true"></i></div>
            <strong class="tcd-kpi-value" data-tcd-io-tokens>${escapeHtml(formatCompactTokens(totals.input_tokens || 0))} / ${escapeHtml(formatCompactTokens(totals.output_tokens || 0))}</strong>
            <span class="tcd-kpi-sub">共 ${escapeHtml(formatNumber(calls))} 次调用${totals.reasoning_tokens ? " · 思考 " + escapeHtml(formatCompactTokens(totals.reasoning_tokens)) : ""}</span>
          </div>
          <div class="tcd-kpi-tile" data-kpi="ttft">
            <div class="tcd-kpi-label"><span>平均首字延迟 (TTFT)</span><i data-lucide="gauge" aria-hidden="true"></i></div>
            <strong class="tcd-kpi-value" data-tcd-ttft>${escapeHtml(formatMs(totals.avg_ttft_ms))}</strong>
            <span class="tcd-kpi-sub">P50 ${escapeHtml(formatMs(totals.p50_ttft_ms))} · P95 ${escapeHtml(formatMs(totals.p95_ttft_ms))}</span>
          </div>
          <div class="tcd-kpi-tile" data-kpi="latency">
            <div class="tcd-kpi-label">
              <span class="tcd-kpi-title-group"><span>模型往返耗时</span><span class="tcd-kpi-badge">中位</span></span>
              <i data-lucide="timer" aria-hidden="true"></i>
            </div>
            <strong class="tcd-kpi-value">${escapeHtml(formatMs(totals.p50_latency_ms ?? totals.avg_latency_ms))}</strong>
            <span class="tcd-kpi-sub">P95 ${escapeHtml(formatMs(totals.p95_latency_ms))} · 平均 ${escapeHtml(formatMs(totals.avg_latency_ms))}</span>
            ${protoHtml}
          </div>
        </div>
      </div>
    `;
  }

  function renderBreakdownMarkup(summary, selectedTask) {
    const byTask = Array.isArray(summary?.by_task) ? summary.by_task : [];
    const byModel = Array.isArray(summary?.by_model) ? summary.by_model : [];
    const maxTaskTokens = Math.max(0, ...byTask.map(item => Number(item.total_tokens) || 0));
    const maxTaskCalls = Math.max(1, ...byTask.map(item => Number(item.calls) || 0));

    const taskHtml = byTask.length
      ? byTask.map(row => {
        const totalTok = Number(row.total_tokens) || 0;
        const sharePct = maxTaskTokens > 0 && totalTok > 0
          ? Math.max(3, Math.min(100, Math.round(totalTok * 100 / maxTaskTokens)))
          : Math.max(4, Math.min(100, Math.round((Number(row.calls) || 0) * 100 / maxTaskCalls)));
        const cachedShare = totalTok > 0
          ? Math.max(0, Math.min(sharePct, Math.round((Number(row.cached_input_tokens) || 0) * sharePct / totalTok)))
          : 0;
        const rowHitRate = row.reported_cache_hit_rate != null ? row.reported_cache_hit_rate : row.cache_hit_rate;
        const tier = hitRateTier(rowHitRate);
        const label = TASK_LABELS[row.task_kind] || row.label || "后台任务";
        const active = selectedTask === row.task_kind;
        const tokenBadge = totalTok > 0
          ? formatCompactTokens(totalTok)
          : (row.p50_latency_ms != null ? "中位 " + formatMs(row.p50_latency_ms) : "仅计次");
        const pillText = rowHitRate == null
          ? (totalTok > 0 ? "暂无回执" : "仅计次")
          : "命中 " + formatPercent(rowHitRate);
        return `
          <button type="button" class="tcd-task-row" data-tcd-task-select="${escapeHtml(row.task_kind)}" data-task="${escapeHtml(row.task_kind)}" aria-pressed="${active ? "true" : "false"}">
            <div class="tcd-task-top">
              <span class="tcd-task-name">
                <span class="tcd-task-dot" data-task="${escapeHtml(row.task_kind)}" aria-hidden="true"></span>
                <span>${escapeHtml(label)}</span>
                <span class="tcd-task-count">${escapeHtml(formatNumber(row.calls))} 次</span>
              </span>
              <span class="tcd-task-metrics">
                <span class="tcd-task-volume">${escapeHtml(tokenBadge)}</span>
                <span class="tcd-hit-pill" data-tier="${escapeHtml(tier)}">${escapeHtml(pillText)}</span>
              </span>
            </div>
            <div class="tcd-bar-track" aria-hidden="true">
              <span class="tcd-bar-share" style="--tcd-share:${sharePct}%"></span>
              <span class="tcd-bar-cached" style="--tcd-cached:${cachedShare}%"></span>
            </div>
          </button>
        `;
      }).join("")
      : '<div class="tcd-subtle-empty">暂无按任务类型的分布样本</div>';

    const modelHtml = byModel.length
      ? byModel.map(row => {
        const modelHitRate = row.reported_cache_hit_rate != null ? row.reported_cache_hit_rate : row.cache_hit_rate;
        const tier = hitRateTier(modelHitRate);
        const proto = PROTOCOL_LABELS[row.protocol] || row.protocol_label || row.protocol || "";
        const displayModel = resolveModelLabel(row.model_id, row.provider_id);
        const hasTokens = Number(row.input_tokens) > 0;
        const reportedIn = Number(row.reported_input_tokens);
        const hasPartialReported = Number.isFinite(reportedIn) && reportedIn > 0 && reportedIn < Number(row.input_tokens);
        const tokenSummary = hasTokens
          ? (hasPartialReported
            ? `<span>缓存 ${escapeHtml(formatCompactTokens(row.cached_input_tokens))} / 实报输入 ${escapeHtml(formatCompactTokens(reportedIn))}</span>`
            : `<span>缓存 ${escapeHtml(formatCompactTokens(row.cached_input_tokens))} / 输入 ${escapeHtml(formatCompactTokens(row.input_tokens))}</span>`)
          : (Number(row.total_tokens) > 0
            ? `<span>总计 ${escapeHtml(formatCompactTokens(row.total_tokens))} Token</span>`
            : `<span>无 Token 计量字段</span>`);
        return `
          <div class="tcd-model-item" data-tier="${escapeHtml(tier)}">
            <div class="tcd-model-top">
              <div class="tcd-model-title">
                <strong>${escapeHtml(displayModel)}</strong>
                <span class="tcd-model-sub">${escapeHtml(row.provider_id || "默认渠道")}${proto ? " · " + escapeHtml(proto) : ""}</span>
              </div>
              <span class="tcd-hit-pill" data-tier="${escapeHtml(tier)}">${modelHitRate == null ? (hasTokens ? "暂无回执" : "仅计次") : "命中 " + escapeHtml(formatPercent(modelHitRate))}</span>
            </div>
            <div class="tcd-model-stats">
              <span>调用 ${escapeHtml(formatNumber(row.calls))} 次</span>
              ${tokenSummary}
              ${row.avg_ttft_ms != null ? `<span>TTFT ${escapeHtml(formatMs(row.avg_ttft_ms))}</span>` : ""}
              <span>P95 ${escapeHtml(formatMs(row.p95_latency_ms))}</span>
            </div>
          </div>
        `;
      }).join("")
      : '<div class="tcd-subtle-empty">暂无按渠道与模型的命中记录</div>';

    return `
      <div class="tcd-breakdown-grid">
        <section class="tcd-card" aria-label="按任务类型分布">
          <div class="tcd-card-head">
            <h4>任务类型分布</h4>
            <span class="tcd-card-caption">点击任务可筛选下方近期记录</span>
          </div>
          <div class="tcd-task-list">${taskHtml}</div>
        </section>
        <section class="tcd-card" aria-label="按渠道与模型缓存表现">
          <div class="tcd-card-head">
            <h4>渠道与模型缓存命中</h4>
            <span class="tcd-card-caption">四协议实报口径</span>
          </div>
          <div class="tcd-model-list">${modelHtml}</div>
        </section>
      </div>
    `;
  }

  function formatHashPair(prevVal, currVal) {
    const p = prevVal || "—";
    const c = currVal || "—";
    return p === c ? c : `${p} → ${c}`;
  }

  function renderDiagnoseMarkup(diag, loading, error) {
    const header = `
      <div class="tcd-diag-head">
        <div class="tcd-diag-head-copy">
          <h4>一键缓存体检</h4>
          <p>逐轮比对同一会话的 Zone A 系统前缀、工具表与历史头部指纹，定位缓存未命中或骤降的真实根因。</p>
        </div>
        <button type="button" class="tcd-btn is-primary ${loading ? "is-spinning" : ""}" data-tcd-diagnose ${loading ? "disabled" : ""}>
          <i data-lucide="${loading ? "refresh-cw" : "stethoscope"}" aria-hidden="true"></i>
          <span>${loading ? "正在体检…" : diag ? "重新一键体检" : "开始一键缓存体检"}</span>
        </button>
      </div>
    `;

    if (error) {
      return `<section class="tcd-diag-card" data-tcd-diag-card aria-label="一键缓存体检">${header}<div class="tcd-notice" role="alert">${escapeHtml(error)}</div></section>`;
    }

    if (!diag) {
      return `
        <section class="tcd-diag-card" data-tcd-diag-card aria-label="一键缓存体检">
          ${header}
          <div class="tcd-subtle-empty">点击「开始一键缓存体检」，立即诊断最近 30 轮调用的缓存命中与前缀稳定性。</div>
        </section>
      `;
    }

    const health = diag.health || {status: "idle", verdict: "暂无结论", summary_hint: ""};
    const causeCounts = Array.isArray(diag.cause_counts) ? diag.cause_counts : [];
    const events = Array.isArray(diag.events) ? diag.events : [];

    const verdictHtml = `
      <div class="tcd-verdict" data-status="${escapeHtml(health.status || "idle")}" data-tcd-verdict>
        <div class="tcd-verdict-top">
          <strong>${escapeHtml(health.verdict || "体检完成")}</strong>
          ${health.score != null ? `<span class="tcd-hit-pill" data-tier="${escapeHtml(hitRateTier(health.score))}">健康度 ${escapeHtml(formatNumber(health.score))} 分</span>` : ""}
        </div>
        <p>${escapeHtml(health.summary_hint || "")}</p>
      </div>
    `;

    const causeSummaryHtml = causeCounts.length
      ? `<div class="tcd-cause-summary" aria-label="根因分布">${causeCounts.map(item => (
        `<span class="tcd-cause-chip" data-severity="${escapeHtml(item.severity || "info")}">${escapeHtml(item.label)} · ${escapeHtml(formatNumber(item.count))} 次</span>`
      )).join("")}</div>`
      : "";

    const eventsHtml = events.length
      ? `<div class="tcd-miss-list" data-tcd-miss-list>${events.map(ev => {
        const causes = Array.isArray(ev.causes) ? ev.causes : [];
        const badges = causes.map(c => (
          `<span class="tcd-cause-chip" data-severity="${escapeHtml(c.severity || "info")}" data-cause-code="${escapeHtml(c.code)}">${escapeHtml(c.label)}</span>`
        )).join("");
        const primaryHint = ev.primary_cause?.hint || causes[0]?.hint || "";
        const fp = ev.fingerprints || {};
        const changed = new Set(Array.isArray(fp.changed_fields) ? fp.changed_fields : []);
        const prev = fp.prev || {};
        const curr = fp.curr || {};
        const rateText = ev.cache_hit_rate == null
          ? "未返回 cached_tokens"
          : (ev.prev_cache_hit_rate != null
            ? `${formatPercent(ev.prev_cache_hit_rate)} → ${formatPercent(ev.cache_hit_rate)}`
            : `命中 ${formatPercent(ev.cache_hit_rate)}`);
        const rateTier = ev.cache_hit_rate == null ? "medium" : hitRateTier(ev.cache_hit_rate);
        const primarySeverity = ev.primary_cause?.severity || causes[0]?.severity || "info";
        const providerModelText = formatProviderModelPair(ev.provider_id || "默认渠道", ev.model_id);
        return `
          <article class="tcd-miss-item" data-tcd-miss-item data-severity="${escapeHtml(primarySeverity)}">
            <div class="tcd-miss-top">
              <div class="tcd-miss-meta">
                <time>${escapeHtml(formatTime(ev.ts))}</time>
                <span class="tcd-task-chip" data-task="${escapeHtml(ev.task_kind || "background")}">${escapeHtml(TASK_LABELS[ev.task_kind] || ev.task_label || "后台任务")}</span>
                <span class="tcd-miss-model">${escapeHtml(providerModelText)}</span>
                ${ev.gap_seconds != null ? `<span class="tcd-miss-gap">间隔 ${escapeHtml(ev.gap_seconds)}s</span>` : ""}
              </div>
              <span class="tcd-hit-pill" data-tier="${escapeHtml(rateTier)}">${escapeHtml(rateText)}</span>
            </div>
            <div class="tcd-miss-badges">${badges}</div>
            ${primaryHint ? `<p class="tcd-miss-hint">${escapeHtml(primaryHint)}</p>` : ""}
            <details class="tcd-fp-details" data-fp-id="${escapeHtml(ev.event_id)}">
              <summary>
                <span class="tcd-fp-summary-lead"><i data-lucide="fingerprint" aria-hidden="true"></i><span>查看技术指纹对比（Zone A / Tools / Zone B）</span></span>
                <i class="tcd-fp-chevron" data-lucide="chevron-down" aria-hidden="true"></i>
              </summary>
              <div class="tcd-fp-grid">
                <div class="tcd-fp-cell ${changed.has("zone_a_hash") ? "is-changed" : ""}">
                  <span>Zone A（系统提示词前缀）</span>
                  <code>${escapeHtml(formatHashPair(prev.zone_a_hash, curr.zone_a_hash))}</code>
                </div>
                <div class="tcd-fp-cell ${changed.has("tools_hash") ? "is-changed" : ""}">
                  <span>Tools（工具声明列表）</span>
                  <code>${escapeHtml(formatHashPair(prev.tools_hash, curr.tools_hash))}</code>
                </div>
                <div class="tcd-fp-cell ${changed.has("zone_b_prefix_hash") ? "is-changed" : ""}">
                  <span>Zone B（历史对话头部）</span>
                  <code>${escapeHtml(formatHashPair(prev.zone_b_prefix_hash, curr.zone_b_prefix_hash))}</code>
                </div>
                <div class="tcd-fp-cell ${changed.has("provider_id") || changed.has("model_id") ? "is-changed" : ""}">
                  <span>渠道与模型</span>
                  <code>${escapeHtml(formatHashPair(
                    prev.provider_id || prev.model_id ? formatProviderModelPair(prev.provider_id, prev.model_id) : "",
                    curr.provider_id || curr.model_id ? formatProviderModelPair(curr.provider_id, curr.model_id) : ""
                  ))}</code>
                </div>
                <div class="tcd-fp-cell ${changed.has("prompt_cache_key_present") ? "is-changed" : ""}">
                  <span>prompt_cache_key</span>
                  <code>${curr.prompt_cache_key_present ? "已携带粘性缓存键" : "未携带"}</code>
                </div>
                <div class="tcd-fp-cell">
                  <span>本次输入 / 命中</span>
                  <code>${escapeHtml(formatNumber(ev.input_tokens || 0))} / ${ev.cached_input_tokens == null ? "—" : escapeHtml(formatNumber(ev.cached_input_tokens))}</code>
                </div>
              </div>
            </details>
          </article>
        `;
      }).join("")}</div>`
      : `<div class="tcd-subtle-empty">${diag.inspected_calls > 0 ? "最近 " + escapeHtml(formatNumber(diag.inspected_calls)) + " 轮未发现异常缓存掉帧，前缀非常稳定。" : "暂无可展示的缓存掉帧记录。"}</div>`;

    return `
      <section class="tcd-diag-card" data-tcd-diag-card aria-label="一键缓存体检">
        ${header}
        ${verdictHtml}
        ${causeSummaryHtml}
        ${eventsHtml}
      </section>
    `;
  }

  function renderRecentMarkup(recentData, activeTask, summary, recentLoading) {
    const items = Array.isArray(recentData?.items) ? recentData.items.slice(0, RECENT_DISPLAY_LIMIT) : [];
    const counts = buildTaskCountMap(summary, recentData);
    const hasSummaryCounts = Boolean(summary && Array.isArray(summary.by_task));

    // Keep "all" first, then active non-zero tasks, then 0-count tasks cleanly demoted
    const sortedTaskKeys = hasSummaryCounts
      ? [...TASK_ORDER].sort((a, b) => {
        const ca = counts[a] || 0;
        const cb = counts[b] || 0;
        if ((ca > 0) !== (cb > 0)) return cb > 0 ? 1 : -1;
        return TASK_ORDER.indexOf(a) - TASK_ORDER.indexOf(b);
      })
      : TASK_ORDER;

    const filterKeys = ["all", ...sortedTaskKeys];
    const filterHtml = filterKeys.map(key => {
      const label = key === "all" ? "全部任务" : (TASK_LABELS[key] || key);
      const selected = (activeTask || "all") === key;
      const count = counts[key] || 0;
      const isEmpty = hasSummaryCounts && key !== "all" && count === 0 && !selected;
      const countHtml = hasSummaryCounts
        ? `<span class="tcd-filter-count">${escapeHtml(formatNumber(count))}</span>`
        : "";
      return `<button type="button" class="tcd-task-filter" data-tcd-recent-task="${escapeHtml(key)}" data-empty="${isEmpty ? "true" : "false"}" aria-pressed="${selected ? "true" : "false"}"><span>${escapeHtml(label)}</span>${countHtml}</button>`;
    }).join("");

    const rowsHtml = recentLoading
      ? '<div class="tcd-subtle-empty" data-tcd-recent-loading role="status">正在读取当前筛选范围的调用明细…</div>'
      : items.length
      ? items.map(item => {
        const tier = hitRateTier(item.cache_hit_rate);
        const proto = PROTOCOL_LABELS[item.protocol] || item.protocol_label || "";
        const displayModel = resolveModelLabel(item.model_id, item.provider_id);
        const taskKind = item.task_kind || "background";
        const hasSplitTokens = item.input_tokens != null || item.output_tokens != null;
        const hasAggTokens = !hasSplitTokens && item.total_tokens != null;
        const tokenMetric = hasSplitTokens
          ? `<span class="tcd-recent-metric"><em class="tcd-metric-k">入</em> ${escapeHtml(formatCompactTokens(item.input_tokens))} <span class="tcd-metric-sep" aria-hidden="true">/</span> <em class="tcd-metric-k">出</em> ${escapeHtml(formatCompactTokens(item.output_tokens))}</span>`
          : (hasAggTokens
            ? `<span class="tcd-recent-metric"><em class="tcd-metric-k">总计</em> ${escapeHtml(formatCompactTokens(item.total_tokens))}</span>`
            : `<span class="tcd-recent-metric"><em class="tcd-metric-k">计量</em> 仅计次</span>`);
        const timingMetric = item.ttft_ms != null
          ? `<span class="tcd-recent-metric"><em class="tcd-metric-k">TTFT</em> ${escapeHtml(formatMs(item.ttft_ms))}</span>`
          : (item.latency_ms != null
            ? `<span class="tcd-recent-metric"><em class="tcd-metric-k">耗时</em> ${escapeHtml(formatMs(item.latency_ms))}</span>`
            : "");
        const hitText = item.cache_hit_rate == null
          ? ((hasSplitTokens || hasAggTokens) ? "无缓存字段" : "仅计次")
          : "命中 " + formatPercent(item.cache_hit_rate);
        return `
          <article class="tcd-recent-row" data-tier="${escapeHtml(tier)}" data-task="${escapeHtml(taskKind)}">
            <div class="tcd-recent-head">
              <div class="tcd-recent-identity">
                <span class="tcd-task-chip" data-task="${escapeHtml(taskKind)}">${escapeHtml(TASK_LABELS[taskKind] || item.task_label || "后台任务")}</span>
                <strong class="tcd-recent-model">${escapeHtml(displayModel)}</strong>
                ${proto ? `<span class="tcd-recent-proto">${escapeHtml(proto)}</span>` : ""}
              </div>
              <span class="tcd-hit-pill" data-tier="${escapeHtml(tier)}">${escapeHtml(hitText)}</span>
            </div>
            <div class="tcd-recent-foot">
              <time class="tcd-recent-time">${escapeHtml(formatTime(item.ts))}</time>
              <div class="tcd-recent-metrics">
                ${tokenMetric}
                ${timingMetric}
              </div>
            </div>
          </article>
        `;
      }).join("")
      : '<div class="tcd-subtle-empty">当前筛选条件下暂无调用记录</div>';

    const scopedTotal = Number.isFinite(Number(recentData?.total)) ? Number(recentData.total) : items.length;
    const totalCaption = !recentLoading && items.length > 0 && scopedTotal > items.length
      ? `显示最近 ${formatNumber(items.length)} / 共 ${formatNumber(scopedTotal)} 条`
      : `共 ${formatNumber(scopedTotal)} 条记录`;

    return `
      <section class="tcd-recent-card" aria-label="近期调用明细">
        <div class="tcd-card-head">
          <h4>近期调用明细</h4>
          <span class="tcd-card-caption" data-tcd-recent-total>${escapeHtml(totalCaption)}</span>
        </div>
        <div class="tcd-filter-rail">
          <div class="tcd-filter-bar" role="group" aria-label="按任务筛选近期记录">${filterHtml}</div>
        </div>
        <div class="tcd-recent-list">${rowsHtml}</div>
      </section>
    `;
  }

  function createPanelController() {
    let host = null;
    let state = null;
    let summarySeq = 0;
    let diagnoseSeq = 0;
    let recentSeq = 0;

    function apiRequest(path, query) {
      const product = rootScope.CompanionProduct || globalThis.CompanionProduct;
      if (product && typeof product.request === "function") {
        return product.request("GET", path, query);
      }
      return Promise.reject(Object.assign(new Error("页面桥尚未就绪"), {code: "bridge_unavailable"}));
    }

    function render({focusRangeTab = false} = {}) {
      if (!host || !state) return;
      const openFpIds = new Set(
        Array.from(host.querySelectorAll?.("details[data-fp-id][open]") || [])
          .map(node => node.getAttribute("data-fp-id"))
          .filter(Boolean)
      );

      const rangeHtml = RANGES.map(([key, label]) => {
        const selected = state.range === key;
        return `<button type="button" role="tab" id="tcd-range-tab-${key}" class="tcd-range-btn" data-tcd-range="${key}" aria-selected="${selected ? "true" : "false"}" aria-controls="tcd-range-tabpanel" tabindex="${selected ? "0" : "-1"}">${label}</button>`;
      }).join("");

      const errBanner = state.error
        ? `<div class="tcd-notice" data-tcd-notice role="alert"><span>${escapeHtml(state.error)}</span></div>`
        : "";

      const summary = state.summary;
      const hasCalls = Boolean(summary && Number(summary?.totals?.calls) > 0);
      const bodyHtml = !summary && state.loading
        ? '<div class="tcd-subtle-empty" role="status">正在读取 Token 与真实 KV-Cache 统计…</div>'
        : (
          renderHeroMarkup(summary) +
          (hasCalls ? renderBreakdownMarkup(summary, state.recentTask) : "") +
          renderDiagnoseMarkup(state.diagnose, state.diagnosing, state.diagnoseError) +
          (hasCalls ? renderRecentMarkup(state.recent, state.recentTask, summary, state.recentLoading) : "")
        );

      host.innerHTML = `
        <section class="tcd-panel" data-tcd-panel data-view="${escapeHtml(state.view || "cache")}">
          <header class="tcd-head">
            <div class="tcd-head-copy">
              <span class="tcd-eyebrow"><i data-lucide="activity" aria-hidden="true"></i>零配置全链路本地遥测 · 缓存诊断</span>
              <h3 class="tcd-title">Token 与缓存诊断仪表盘</h3>
              <p class="tcd-subtitle">自动提取 OpenAI / Anthropic / DeepSeek / Gemini 四协议真实缓存回执，按会话指纹定位命中率波动原因。</p>
            </div>
            <div class="tcd-controls">
              <div class="tcd-range-pills" role="tablist" aria-label="统计时间范围">${rangeHtml}</div>
              <button type="button" class="tcd-btn ${state.loading ? "is-spinning" : ""}" data-tcd-refresh ${state.loading ? "disabled" : ""} aria-label="刷新 Token 与缓存数据">
                <i data-lucide="refresh-cw" aria-hidden="true"></i>
                <span>${state.loading ? "刷新中" : "刷新"}</span>
              </button>
            </div>
          </header>
          ${errBanner}
          <div id="tcd-range-tabpanel" class="tcd-tabpanel" role="tabpanel" aria-labelledby="tcd-range-tab-${escapeHtml(state.range)}">
            ${bodyHtml}
          </div>
        </section>
      `;

      if (openFpIds.size && host.querySelectorAll) {
        for (const node of host.querySelectorAll("details[data-fp-id]")) {
          if (openFpIds.has(node.getAttribute("data-fp-id"))) node.open = true;
        }
      }
      if (focusRangeTab && host.querySelector) {
        const activeTab = host.querySelector(`[data-tcd-range="${state.range}"]`);
        activeTab?.focus?.();
      }
      { const _n = [...(host?.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; if (_n.length) rootScope.lucide?.createIcons?.({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
    }

    async function loadSummaryAndRecent({silent = false, focusRangeTab = false} = {}) {
      if (!state) return;
      const mySummarySeq = ++summarySeq;
      const myRecentSeq = ++recentSeq;
      const range = state.range;
      const task = state.recentTask;
      if (!silent) {
        state.loading = true;
        state.recentLoading = false;
        state.error = "";
        render({focusRangeTab});
      }
      try {
        const recentQuery = {limit: RECENT_DISPLAY_LIMIT, range};
        if (task && task !== "all") recentQuery.task = task;
        const [summaryData, recentData] = await Promise.all([
          apiRequest("maintenance/token-cache/summary", {range}),
          apiRequest("maintenance/token-cache/recent", recentQuery),
        ]);
        if (!state || mySummarySeq !== summarySeq) return;
        state.summary = summaryData || {range, totals: {calls: 0}, by_task: [], by_model: [], protocols: []};
        if (myRecentSeq === recentSeq) {
          state.recent = recentData || {task: task || "all", range, total: 0, items: []};
          state.recentLoading = false;
        }
        state.loaded = true;
        state.loading = false;
        state.error = "";
        render();
      } catch (error) {
        if (!state || mySummarySeq !== summarySeq) return;
        state.loading = false;
        state.recentLoading = false;
        state.error = describeError(error, "读取 Token 与缓存统计失败，请稍后重试。");
        render();
      }
    }

    async function loadRecentOnly(task) {
      if (!state) return;
      const myRecentSeq = ++recentSeq;
      const range = state.range;
      state.recentTask = task || "all";
      state.recentLoading = true;
      state.error = "";
      render();
      try {
        const query = {limit: RECENT_DISPLAY_LIMIT, range};
        if (state.recentTask !== "all") query.task = state.recentTask;
        const recentData = await apiRequest("maintenance/token-cache/recent", query);
        if (!state || myRecentSeq !== recentSeq) return;
        state.recent = recentData || {task: state.recentTask, range, total: 0, items: []};
        state.recentLoading = false;
        state.error = "";
        render();
      } catch (error) {
        if (!state || myRecentSeq !== recentSeq) return;
        state.recentLoading = false;
        state.error = describeError(error, "筛选近期调用记录失败，请重试。");
        render();
      }
    }

    async function runDiagnose() {
      if (!state) return;
      const myDiagSeq = ++diagnoseSeq;
      state.diagnosing = true;
      state.diagnoseError = "";
      render();
      try {
        const diagData = await apiRequest("maintenance/token-cache/diagnose", {limit: 30});
        if (!state || myDiagSeq !== diagnoseSeq) return;
        state.diagnose = diagData;
        state.diagnosing = false;
        state.diagnoseError = "";
        render();
      } catch (error) {
        if (!state || myDiagSeq !== diagnoseSeq) return;
        state.diagnosing = false;
        state.diagnoseError = describeError(error, "一键缓存体检未能完成，请稍后重试。");
        render();
      }
    }

    function onClick(event) {
      if (!state) return;
      const target = event?.target;
      if (!target || typeof target.closest !== "function") return;

      const rangeBtn = target.closest("[data-tcd-range]");
      if (rangeBtn) {
        const nextRange = rangeBtn.dataset?.tcdRange || rangeBtn.getAttribute?.("data-tcd-range") || "24h";
        if (nextRange !== state.range && RANGES.some(([k]) => k === nextRange)) {
          state.range = nextRange;
          void loadSummaryAndRecent();
        }
        return;
      }

      if (target.closest("[data-tcd-refresh]")) {
        void loadSummaryAndRecent();
        if (state.diagnose) void runDiagnose();
        return;
      }

      if (target.closest("[data-tcd-diagnose]")) {
        void runDiagnose();
        return;
      }

      const taskSelect = target.closest("[data-tcd-task-select]");
      if (taskSelect) {
        const kind = taskSelect.dataset?.tcdTaskSelect || taskSelect.getAttribute?.("data-tcd-task-select") || "all";
        const nextTask = state.recentTask === kind ? "all" : kind;
        void loadRecentOnly(nextTask);
        return;
      }

      const taskFilter = target.closest("[data-tcd-recent-task]");
      if (taskFilter) {
        const kind = taskFilter.dataset?.tcdRecentTask || taskFilter.getAttribute?.("data-tcd-recent-task") || "all";
        if (kind !== state.recentTask) {
          void loadRecentOnly(kind);
        }
      }
    }

    function onKeydown(event) {
      if (!state) return;
      const target = event?.target;
      if (!target || typeof target.closest !== "function") return;
      const tab = target.closest('[role="tab"][data-tcd-range]');
      if (!tab) return;
      const keys = RANGES.map(([k]) => k);
      const currentIdx = keys.indexOf(state.range);
      if (currentIdx < 0) return;
      let nextIdx = -1;
      if (event.key === "ArrowRight") nextIdx = (currentIdx + 1) % keys.length;
      else if (event.key === "ArrowLeft") nextIdx = (currentIdx - 1 + keys.length) % keys.length;
      else if (event.key === "Home") nextIdx = 0;
      else if (event.key === "End") nextIdx = keys.length - 1;
      else return;
      event.preventDefault?.();
      const nextRange = keys[nextIdx];
      if (nextRange !== state.range) {
        state.range = nextRange;
        void loadSummaryAndRecent({focusRangeTab: true});
      }
    }

    function isVisibleView(view) {
      return view === "cache";
    }

    function setView(view) {
      if (!state) return;
      state.view = view || "";
      if (host) host.hidden = !isVisibleView(state.view);
      if (isVisibleView(state.view) && !state.loaded && !state.loading) {
        void loadSummaryAndRecent();
      } else if (isVisibleView(state.view)) {
        render();
      }
    }

    function unmount() {
      summarySeq += 1;
      diagnoseSeq += 1;
      recentSeq += 1;
      if (host) {
        host.removeEventListener("click", onClick);
        host.removeEventListener("keydown", onKeydown);
      }
      host = null;
      state = null;
    }

    function mount(element, options = {}) {
      unmount();
      if (!element) return;
      host = element;
      const initialView = typeof options.view === "string" ? options.view : "cache";
      state = {
        view: initialView,
        range: "24h",
        recentTask: "all",
        loading: false,
        recentLoading: false,
        loaded: false,
        error: "",
        summary: null,
        recent: null,
        diagnose: null,
        diagnosing: false,
        diagnoseError: "",
      };
      host.addEventListener("click", onClick);
      host.addEventListener("keydown", onKeydown);
      if (isVisibleView(initialView)) {
        host.hidden = false;
        void loadSummaryAndRecent();
      } else {
        host.hidden = true;
      }
    }

    return {
      mount,
      unmount,
      setView,
      runDiagnose,
      renderHeroMarkup,
      renderBreakdownMarkup,
      renderDiagnoseMarkup,
      renderRecentMarkup,
      hitRateTier,
      ringOffsetFor,
    };
  }

  const panel = createPanelController();
  rootScope.CompanionTokenCachePanel = panel;

  rootScope.CompanionSearchRegistry?.register?.("module.token_cache_panel", () => [
    {
      group: "maintenance.surface",
      groupTitle: "治理与维护 · 观测与排障",
      section: "cache_telemetry",
      sectionTitle: "Token 与缓存诊断仪表盘",
      field: "maintenance_token_cache_dashboard",
      label: "Token 与缓存诊断仪表盘（真实 KV-Cache 命中率与一键缓存体检）",
      help: "免配置查看 OpenAI / Anthropic / DeepSeek / Gemini 四协议真实缓存命中率、任务与模型拆解、首字延迟 TTFT 与一键中文缓存未命中根因体检。",
      aliases: [
        "Token 仪表盘",
        "缓存命中率",
        "一键缓存体检",
        "KV-Cache",
        "缓存未命中诊断",
        "TTFT",
        "首字延迟",
        "cached_tokens",
        "Zone A 前缀变动",
      ],
      location: {
        next: "manage",
        tab: "maintenance",
        subtab: "cache",
        root: "#tokenCacheDashboardWorkspace",
        selector: ".tcd-panel, #tokenCacheDashboardWorkspace",
      },
    },
  ]);

  if (typeof module === "object" && module && module.exports) {
    module.exports = panel;
  }
})(typeof window !== "undefined" ? window : globalThis);
