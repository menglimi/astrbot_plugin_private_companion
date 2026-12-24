/* 陪伴小屋 · 投递状态审计账本（只读统一时间线：集中查看收发、跳过原因与耗时分布）。 */
"use strict";
(function (rootScope) {
  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, ch => (
    {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]
  ));

  const STATUS_META = {
    sent: {label: "已送达", cls: "is-ok"},
    skipped: {label: "已跳过", cls: "is-warn"},
    failed: {label: "投递失败", cls: "is-risk"},
    queued: {label: "等待回执", cls: "is-accent"},
    unknown: {label: "待核实", cls: "is-accent"},
  };
  const KIND_LABELS = {
    inbound: "入站消息",
    outbound: "回复发送",
    proactive: "主动联系",
    background: "后台投递",
  };
  const SCOPE_LABELS = {
    private: "私聊",
    group: "群聊",
    system: "系统",
    unknown: "未知",
  };
  const OWNER_LABELS = {
    "conversation.reply": "前台对话回复",
    "proactive.contact": "主动联系",
    "proactive.greeting": "主动问候",
    "inbound.intake": "入站准入过滤",
    "agenda.reminder": "日程提醒投递",
    "calendar.reminder": "日程提醒投递",
  };
  const REASON_LABELS = {
    native_reply_sent: "回复已正常送达",
    completed_without_send: "本轮已生成但未触发发送",
    merged_into_newer_turn: "已并入后续连续消息一并回复",
    native_generation_failed: "回复生成异常中断",
    turn_prepared: "已受理，等待模型生成",
    turn_running: "正在生成回复",
    delivered: "已成功投递",
    accepted: "发送通道已受理",
    cancelled: "已取消本次投递",
    pending: "排队等待投递",
    dispatched: "已派发，等待通道回执",
    failed: "通道投递失败",
    unknown: "投递结果待确认",
    group_llm_blocked: "本群陪伴回复已暂停",
    inbound_suppressed: "入站消息按规则未回复",
    zero_token_reply_not_sent: "快捷指令回执未能送达",
    debounce_absorbed: "连续消息已合并防抖",
    group_admission_rejected: "未触发群聊接话条件",
    harassment_blocked: "触发防打扰保护未回复",
    quiet_hours: "处于勿扰时段已跳过",
    native_endpoint_rejected: "生图端点拒绝了本次请求",
    native_endpoints_rejected: "所有已配置生图端点均拒绝了请求",
    backend_request_invalid: "生图请求参数或参考图不被该后端接受",
    backend_result_unconfirmed: "生图结果尚未收到上游确认回执",
    backend_result_failed: "上游异步生图任务执行失败",
    backend_result_invalid: "生图后端返回内容格式异常",
    backend_rate_limited: "生图服务触发限流",
    backend_rejected: "生图后端拒绝了本次请求",
    backend_image_url_invalid: "生图返回的图片地址无效或被安全拦截",
    backend_response_too_large: "生图返回体积超过安全上限",
    native_endpoint_unconfigured: "生图端点未启用或配置不完整",
    native_backend_unconfigured: "尚未配置可用的生图后端",
    native_workflow_unconfigured: "尚未绑定对应的 ComfyUI 工作流",
    native_workflow_mapping_invalid: "ComfyUI 工作流节点映射校验未通过",
    native_workflow_bindings_invalid: "ComfyUI 工作流参数绑定无效",
    unsupported_image_operation: "当前生图路线不支持此操作",
    unsupported_image_platform: "暂不支持当前所选生图协议",
    comfyui_rejected: "ComfyUI 拒绝了本次工作流请求",
    sd_webui_rejected: "SD WebUI 拒绝了本次生图请求",
    comfyui_oom: "本地 ComfyUI 显存不足（CUDA OOM）",
    comfyui_execution_failed: "本地 ComfyUI 工作流执行失败",
    comfyui_execution_interrupted: "本地 ComfyUI 任务已中断",
    nai_plugin_unavailable: "NAI 生图插件当前不可用",
    nai_generation_failed: "NAI 生图调用失败",
    nai_generation_timed_out: "等待 NAI 生图结果超时",
    nai_request_rejected: "NAI 接口拒绝了本次生图请求",
    nai_upstream_unavailable: "NAI 上游服务暂不可用",
    nai_upstream_policy_blocked: "NAI 上游额度或策略限制",
    nai_output_unavailable: "无法读取 NAI 生成的图片文件",
    local_artifact_persist_failed: "生图产物写入本地目录失败",
    runtime_restarted: "服务重启导致任务状态待核实",
    execution_interrupted: "任务执行被中断，结果待核实",
  };
  const ERROR_MESSAGES = {
    delivery_audit_request_invalid: "筛选条件格式无效，请重置筛选后重试。",
    delivery_audit_unavailable: "投递审计账本暂不可用，请稍后刷新重试。",
    dashboard_identity_required: "请从已登录的 AstrBot 管理界面打开陪伴小屋。",
    core_access_required: "当前管理账号没有查看投递审计账本的权限。",
    staging_host_terminated: "插件已停止运行，重新启用后再查看。",
  };

  function describeError(error, fallback) {
    const code = typeof error?.code === "string" ? error.code : "";
    if (code && ERROR_MESSAGES[code]) return ERROR_MESSAGES[code];
    if (typeof error?.message === "string" && error.message.trim() && !/^[a-z0-9_]+$/.test(error.message.trim())) {
      return error.message.trim();
    }
    return fallback;
  }

  function formatOwner(owner) {
    const raw = String(owner || "").trim();
    if (!raw) return "运行核心";
    if (OWNER_LABELS[raw]) return OWNER_LABELS[raw];
    if (raw.startsWith("proactive.")) return "主动联系任务";
    if (raw.startsWith("conversation.")) return "对话回复链路";
    if (raw.startsWith("inbound.")) return "入站准入过滤";
    return "后台任务投递";
  }

  function formatReason(reasonCode) {
    const raw = String(reasonCode || "").trim();
    if (!raw) return "—";
    if (REASON_LABELS[raw]) return REASON_LABELS[raw];
    if (raw.endsWith("_rejected")) return "上游服务拒绝了本次请求";
    if (raw.endsWith("_failed") || raw.endsWith("_error")) return "执行或发送失败";
    if (raw.endsWith("_blocked")) return "命中安全或暂停拦截";
    if (raw.endsWith("_skipped") || raw.endsWith("_suppressed")) return "按策略已跳过";
    return "其他运行状态";
  }

  function formatTime(iso) {
    if (!iso || typeof iso !== "string") return "—";
    const ts = Date.parse(iso);
    if (!Number.isFinite(ts)) return iso.slice(0, 19);
    const d = new Date(ts);
    const pad = n => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }

  function formatLatency(ms) {
    if (typeof ms !== "number" || !Number.isFinite(ms)) return "—";
    if (ms < 1000) return `${Math.round(ms)} 毫秒`;
    return `${(ms / 1000).toFixed(2)} 秒`;
  }

  function renderLedgerMarkup(data) {
    const summary = data?.summary || {total: 0, sent: 0, skipped: 0, failed: 0, queued: 0, unknown: 0, avg_latency_ms: null, p95_latency_ms: null};
    const items = Array.isArray(data?.items) ? data.items : [];

    const kpiHtml = `
      <div class="audit-kpi-grid" aria-label="投递审计汇总">
        <div class="audit-kpi-card"><span>近期记录</span><strong>${escapeHtml(summary.total || 0)}</strong></div>
        <div class="audit-kpi-card is-ok"><span>已送达</span><strong>${escapeHtml(summary.sent || 0)}</strong></div>
        <div class="audit-kpi-card is-warn"><span>已跳过</span><strong>${escapeHtml(summary.skipped || 0)}</strong></div>
        <div class="audit-kpi-card is-risk"><span>投递失败</span><strong>${escapeHtml(summary.failed || 0)}</strong></div>
        <div class="audit-kpi-card"><span>等待回执</span><strong>${escapeHtml(summary.queued || 0)}</strong></div>
        <div class="audit-kpi-card"><span>待核实</span><strong>${escapeHtml(summary.unknown || 0)}</strong></div>
        <div class="audit-kpi-card"><span>平均 / P95 耗时</span><strong>${escapeHtml(formatLatency(summary.avg_latency_ms))} / ${escapeHtml(formatLatency(summary.p95_latency_ms))}</strong></div>
      </div>
    `;

    if (!items.length) {
      return kpiHtml + '<div class="audit-empty">当前筛选条件下暂无收发与主动投递审计记录。</div>';
    }

    const rowsHtml = items.map(item => {
      const st = STATUS_META[item.status] || {label: "未知状态", cls: ""};
      const kindLabel = KIND_LABELS[item.kind] || "其他事件";
      const scopeLabel = SCOPE_LABELS[item.scope_kind] || "未知";
      const reasonText = formatReason(item.reason_code);
      const ownerText = formatOwner(item.owner);
      const rawReasonAttr = item.reason_code ? ` title="诊断码：${escapeHtml(item.reason_code)}"` : "";
      const rawOwnerAttr = item.owner ? ` title="${escapeHtml(item.owner)}"` : "";
      return `
        <tr>
          <td class="audit-nowrap">${escapeHtml(formatTime(item.timestamp))}</td>
          <td><span class="audit-pill">${escapeHtml(kindLabel)}</span></td>
          <td><span class="audit-pill ${st.cls}">${escapeHtml(st.label)}</span></td>
          <td><span class="audit-pill">${escapeHtml(scopeLabel)}</span> <span class="audit-code">${escapeHtml(item.scope_key || "—")}</span></td>
          <td${rawReasonAttr}><span class="audit-reason">${escapeHtml(reasonText)}</span></td>
          <td class="audit-nowrap">${escapeHtml(formatLatency(item.latency_ms))}</td>
          <td${rawOwnerAttr}><span>${escapeHtml(ownerText)}</span></td>
        </tr>
      `;
    }).join("");

    return kpiHtml + `
      <div class="audit-table-wrap">
        <table class="audit-table" aria-label="投递审计时间线">
          <thead>
            <tr>
              <th>时间</th>
              <th>事件类型</th>
              <th>投递状态</th>
              <th>作用范围</th>
              <th>处理说明</th>
              <th>耗时</th>
              <th>来源环节</th>
            </tr>
          </thead>
          <tbody>${rowsHtml}</tbody>
        </table>
      </div>
    `;
  }

  let root = null;
  let state = null;
  let mountToken = 0;

  async function requestApi(method, path, query, signal) {
    const product = rootScope.CompanionProduct;
    if (product && typeof product.request === "function") {
      const cleanPath = String(path || "").replace(/^\/+/, "");
      const opts = signal ? {signal} : undefined;
      return product.request(method, cleanPath, query || undefined, opts);
    }
    throw new Error("页面接口桥尚未就绪，请刷新页面后重试。");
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

  function render() {
    if (!root || !state) return;
    const scopes = Array.isArray(state.data?.scopes) ? state.data.scopes : [];
    const scopeOptions = [
      `<option value="all"${state.scope === "all" ? " selected" : ""}>全部范围</option>`,
      `<option value="private"${state.scope === "private" ? " selected" : ""}>仅私聊</option>`,
      `<option value="group"${state.scope === "group" ? " selected" : ""}>仅群聊</option>`,
      ...scopes.map(s => `<option value="${escapeHtml(s)}"${state.scope === s ? " selected" : ""}>${escapeHtml(s)}</option>`),
    ].join("");

    const notice = state.error
      ? `<div class="audit-status-bar is-error" role="alert">${escapeHtml(state.error)}</div>`
      : state.loading
        ? '<div class="audit-status-bar" role="status">正在读取投递审计时间线……</div>'
        : "";

    root.innerHTML = `
      <div class="audit-panel">
        <header class="audit-panel-header">
          <div>
            <h3>投递状态审计账本</h3>
            <p>集中排查入站消息、前台回复与主动联系的送达状态、跳过原因与耗时分布，只读呈现不影响线上收发。</p>
          </div>
          <div class="audit-panel-actions">
            <button type="button" class="audit-btn is-primary" data-audit-refresh>刷新账本</button>
          </div>
        </header>
        <section class="audit-toolbar" aria-label="审计筛选条件">
          <div class="audit-field">
            <label for="auditScope">作用范围</label>
            <select id="auditScope" data-audit-scope>${scopeOptions}</select>
          </div>
          <div class="audit-field">
            <label for="auditKind">事件类型</label>
            <select id="auditKind" data-audit-kind>
              <option value="all"${state.kind === "all" ? " selected" : ""}>全部类型</option>
              <option value="inbound"${state.kind === "inbound" ? " selected" : ""}>入站消息</option>
              <option value="outbound"${state.kind === "outbound" ? " selected" : ""}>回复发送</option>
              <option value="proactive"${state.kind === "proactive" ? " selected" : ""}>主动联系</option>
              <option value="background"${state.kind === "background" ? " selected" : ""}>后台投递</option>
            </select>
          </div>
          <div class="audit-field">
            <label for="auditStatus">投递状态</label>
            <select id="auditStatus" data-audit-status>
              <option value="all"${state.status === "all" ? " selected" : ""}>全部状态</option>
              <option value="sent"${state.status === "sent" ? " selected" : ""}>已送达</option>
              <option value="skipped"${state.status === "skipped" ? " selected" : ""}>已跳过</option>
              <option value="failed"${state.status === "failed" ? " selected" : ""}>投递失败</option>
              <option value="queued"${state.status === "queued" ? " selected" : ""}>等待回执</option>
              <option value="unknown"${state.status === "unknown" ? " selected" : ""}>待核实</option>
            </select>
          </div>
          <div class="audit-field">
            <label for="auditQuery">关键词筛选</label>
            <input id="auditQuery" type="search" data-audit-q value="${escapeHtml(state.q)}" placeholder="搜索会话标识或诊断关键词，按回车筛选……">
          </div>
          <button type="button" class="audit-btn" data-audit-apply>筛选</button>
        </section>
        ${notice}
        ${renderLedgerMarkup(state.data)}
      </div>
    `;
  }

  async function load() {
    if (!state) return;
    const myToken = mountToken;
    const mySeq = ++state.reqSeq;
    const signal = nextAbortSignal();
    state.loading = true;
    state.error = "";
    render();
    try {
      const data = await requestApi("GET", "delivery-audit", {
        scope: state.scope,
        kind: state.kind,
        status: state.status,
        q: state.q,
        limit: 120,
      }, signal);
      if (!state || myToken !== mountToken || mySeq !== state.reqSeq) return;
      state.data = data;
    } catch (error) {
      if (!state || myToken !== mountToken || mySeq !== state.reqSeq) return;
      if (error?.name === "AbortError") return;
      state.error = describeError(error, "读取投递审计账本失败，请稍后重试。");
    } finally {
      if (state && myToken === mountToken && mySeq === state.reqSeq) {
        state.loading = false;
        render();
      }
    }
  }

  function onClick(event) {
    if (!state) return;
    if (event.target.closest("[data-audit-refresh]") || event.target.closest("[data-audit-apply]")) {
      void load();
    }
  }

  function onChange(event) {
    if (!state) return;
    const el = event.target;
    if (el.matches("[data-audit-scope]")) {
      state.scope = el.value;
      void load();
    } else if (el.matches("[data-audit-kind]")) {
      state.kind = el.value;
      void load();
    } else if (el.matches("[data-audit-status]")) {
      state.status = el.value;
      void load();
    }
  }

  function onInput(event) {
    if (!state) return;
    if (event.target.matches("[data-audit-q]")) state.q = event.target.value;
  }

  function onKeydown(event) {
    if (!state) return;
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === "Enter" && event.target && event.target.matches && event.target.matches("[data-audit-q]")) {
      if (typeof event.preventDefault === "function") event.preventDefault();
      void load();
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
      root.removeEventListener("keydown", onKeydown);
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
      scope: "all",
      kind: "all",
      status: "all",
      q: "",
      data: null,
      reqSeq: 0,
      abortCtrl: null,
    };
    root.addEventListener("click", onClick);
    root.addEventListener("change", onChange);
    root.addEventListener("input", onInput);
    root.addEventListener("keydown", onKeydown);
    void load();
  }

  const api = {mount, unmount, renderLedgerMarkup, formatReason, formatOwner};
  rootScope.CompanionDeliveryAuditPanel = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
