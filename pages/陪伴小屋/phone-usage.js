"use strict";

window.CompanionPhoneUsage = (() => {
  const tabs = [
    ["overview", "概览", "layout-dashboard"], ["live", "实时动态", "activity"],
    ["skills", "技能学习", "graduation-cap"],
    ["experience", "使用经验", "notebook-pen"], ["history", "使用记录", "calendar-days"],
    ["settings", "连接与设置", "sliders-horizontal"],
  ];
  const states = {
    done: ["已完成", "ok"], failed: ["未完成", "risk"], skipped: ["已跳过", "muted"],
    cancelled: ["已取消", "muted"], active: ["等待执行", "accent"],
    awaiting_confirmation: ["待确认", "accent"],
    uncertain: ["付款待核对", "risk"],
  };
  const sources = {calendar: "角色日程", request: "用户交办", screen: "读屏"};
  const LIVE_INTERVAL_MS = 4000;
  const escape = value => String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
  const icon = name => '<i data-lucide="' + name + '" aria-hidden="true"></i>';
  const count = value => Math.max(0, Number(value) || 0);
  const dayLabel = day => /^\d{4}-\d{2}-\d{2}$/.test(day || "")
    ? day.replace(/^(\d{4})-0?(\d+)-0?(\d+)$/, "$1年$2月$3日") : "";

  function timestamp(value, zone, {date = false, seconds = false} = {}) {
    const parsed = new Date(value || "");
    if (!Number.isFinite(parsed.getTime())) return "";
    return new Intl.DateTimeFormat("zh-CN", {timeZone: zone || undefined,
      ...(date ? {month: "short", day: "numeric"} : {}),
      ...(seconds ? {second: "2-digit"} : {}),
      hour: "2-digit", minute: "2-digit", hourCycle: "h23"}).format(parsed);
  }

  function markup(settings) {
    return `<div class="phone-usage-page" id="phoneUsageWorkspace">
      <header class="phone-diary-header">
        <div class="phone-diary-identity">
          <span class="phone-diary-icon">${icon("smartphone")}</span>
          <div><h2>手机活动</h2><p data-phone-route></p></div>
        </div>
        <button type="button" class="button small phone-diary-refresh" data-phone-refresh>${icon("refresh-cw")}<span>刷新</span></button>
      </header>
      <div class="phone-diary-tabs" role="tablist" aria-label="手机使用页面">
        ${tabs.map(([key, label, glyph], index) => `<button type="button" role="tab" id="phone-tab-${key}"
          aria-controls="phone-panel-${key}" aria-selected="${index === 0}" tabindex="${index === 0 ? 0 : -1}"
          data-phone-tab="${key}">${icon(glyph)}<span>${label}</span></button>`).join("")}
      </div>
      ${tabs.map(([key], index) => `<section role="tabpanel" id="phone-panel-${key}" aria-labelledby="phone-tab-${key}"
        data-phone-view="${key}" ${index ? "hidden" : ""}>${key === "settings" ? settings : ""}</section>`).join("")}
    </div>`;
  }

  function empty(message) {
    return `<p class="phone-diary-empty">${escape(message)}</p>`;
  }

  function state(item) {
    const [label, tone] = item.checkout_reviewed ? ["已核对", "muted"] : states[item.state] || ["待查看", "muted"];
    return `<span class="phone-diary-pill" data-tone="${tone}">${item.running ? "进行中" : label}</span>`;
  }

  function meta(item) {
    return [sources[item.source], item.package].filter(Boolean).map(escape).join(" · ");
  }

  function findings(item, {short = false} = {}) {
    const learning = item.learned || (item.saved_steps
      ? "记下了 " + count(item.saved_steps) + " 个可复用的页面跳转"
      : item.state === "done" ? "未记录" : "未确认");
    const result = item.reason && item.reason !== item.learned && item.reason !== item.doing ? item.reason : "";
    return `<dl class="phone-diary-findings">
      <div><dt>做了什么</dt><dd>${escape(item.doing || (item.step ? "未记录操作摘要" : "没有操作回执"))}</dd></div>
      <div><dt>学到了什么</dt><dd>${escape(learning)}</dd></div>
      ${result && !short ? `<div><dt>${item.state === "done" ? "结果依据" : "原因"}</dt><dd>${escape(result)}</dd></div>` : ""}
      ${short ? "" : reviewFindings(item)}
    </dl>`;
  }

  function reviewFindings(item) {
    const review = item.review || {};
    const progress = review.latest_progress;
    const missed = (review.ineffective || []).map(step => `第 ${step.step} 步`).join("、");
    const pending = (review.unconfirmed || []).map(step => `第 ${step} 步`).join("、");
    const notice = {pending: "等待发送", dispatched: "正在投递", accepted: "平台已接收",
      delivered: "已送达", failed: "未发出", unknown: "送达结果待确认",
      cancelled: "已取消", expired: "发送超时"}[item.notice_status];
    return [
      progress?.evidence ? `<div><dt>最后确认的进展</dt><dd>${escape(progress.evidence)}</dd></div>` : "",
      missed ? `<div><dt>自动判定未推进</dt><dd>${escape(missed)}</dd></div>` : "",
      pending ? `<div><dt>回执待确认</dt><dd>${escape(pending)}</dd></div>` : "",
      notice ? `<div><dt>会话通知</dt><dd>${notice}</dd></div>` : "",
    ].join("");
  }

  function stepStatus(step) {
    if (step.judgment) return window.CompanionPhoneFlow.stepJudgment(step)[0];
    if (step.effect === "no_progress" || step.code === "phone_action_ineffective") return "未推进";
    if (step.effect === "progress") return "已确认进展";
    return step.verified ? "页面变化已验证" : step.ok ? "已执行"
      : step.code === "phone_action_started" ? "结果待确认" : "未成功";
  }

  function taskFlow(item) {
    return `<button class="text-button phone-diary-link" type="button" data-phone-flow-task="${escape(item.id)}">查看任务流程图</button>`;
  }

  function orderChecks(item, zone) {
    if (!item.order_checks?.length) return "";
    return `<details class="phone-diary-steps"><summary>订单核对</summary><ol>${item.order_checks.map(check => `
      <li><span>${escape(check.phase)}</span><small>${escape(timestamp(check.at, zone, {seconds: true}))}</small>
      <p>${escape(check.reason)}</p></li>`).join("")}</ol></details>`;
  }

  function liveContent(current, zone) {
    if (!current) return '<strong>暂无进行中的手机任务</strong>';
    const latest = current.steps?.at(-1);
    return `<div class="phone-diary-receipt-head"><strong>${escape(current.title || current.goal)}</strong>${state(current)}</div>
      ${current.phase ? `<p class="phone-diary-phase">${escape(current.phase)}</p>` : ""}
      ${!current.running && current.reason ? `<small>${escape(current.reason)}</small>` : ""}
      ${latest ? `<div class="phone-diary-last-step">
        <strong>${escape(latest.label)}</strong>
        <small>${[timestamp(latest.at, zone), stepStatus(latest)].filter(Boolean).join(" · ")}</small>
        ${latest.decision ? `<p>${escape(latest.decision)}</p>` : ""}
      </div>` : ""}${current.step > 1 ? `<small>已记录 ${count(current.step)} 步</small>` : ""}`;
  }

  function liveDetails({current, latest, timezone}) {
    const item = current || latest;
    if (!item) return empty("当前没有手机任务。任务开始后，进度和操作依据会显示在这里。");
    return `${!current ? '<p class="phone-diary-note">当前没有进行中的任务，以下是今天最近一次使用。</p>' : ""}
      <div class="phone-diary-live-summary">
        <div class="phone-diary-receipt-head"><strong>${escape(item.title || item.goal)}</strong>${state(item)}</div>
        <small>${meta(item)} · ${escape(timestamp(item.at, timezone, {date: true}))}</small>
        ${item.phase ? `<p class="phone-diary-phase">${escape(item.phase)}</p>` : ""}
        ${current && !item.running && item.reason ? `<p class="phone-diary-phase">${escape(item.reason)}</p>` : ""}
        ${current ? "" : findings(item)}
      </div>
      ${taskFlow(item)}
      ${orderChecks(item, timezone)}`;
  }

  function livePanel(data) {
    return `<section class="phone-diary-card">
      <header class="phone-diary-card-head"><h3>手机任务进度</h3><span>每 4 秒更新</span></header>
      <div data-phone-live-detail aria-live="polite">${liveDetails(data)}</div>
      <p class="phone-diary-note" data-phone-live-error hidden>实时状态暂未更新。</p>
      <div class="phone-diary-links">
        <button class="text-button phone-diary-link" type="button" data-phone-jump="history">查看使用记录 ${icon("arrow-right")}</button>
        <button class="text-button phone-diary-link" type="button" data-phone-model>配置手机模型 ${icon("arrow-right")}</button>
      </div>
    </section>`;
  }

  function overview(data) {
    const {counts = {}, schedule = {}, current, recent = []} = data;
    const unfinished = count(counts.skipped) + count(counts.failed) + count(counts.cancelled) + count(counts.uncertain);
    const next = schedule.next;
    const device = !schedule.phone_enabled ? "手机操作已关闭"
      : schedule.device_selected ? "已选择设备 · 连接待检测" : "尚未选择手机";
    const planning = ({
      phone_proactive_setup_needed: "选择一台手机并填写允许查看的应用。",
      phone_disabled: "开启手机操作后，日程才能执行。",
      model_task_unregistered: "请在「模型与连接」配置手机任务模型。",
      phone_subject_denied: "当前私聊未获日程使用权限。",
      calendar_disabled: "角色日历已关闭。",
      planning_disabled: "开启自动规划后，角色可在当天日程里安排手机活动。",
    })[schedule.code];
    const scheduled = next
      ? `<strong>${escape(next.title || next.goal)}</strong><small>${escape(timestamp(next.starts_at, data.timezone, {date: true}))} · ${escape(next.package)}</small>`
      : `<strong>${schedule.enabled ? "暂无已安排的活动" : "按日程使用已关闭"}</strong>${planning ? `<small>${escape(planning)}</small>` : ""}`;
    return `<div class="phone-diary-overview">
      <section class="phone-diary-card phone-diary-today" aria-labelledby="phone-today">
        <header class="phone-diary-card-head"><h3 id="phone-today">今天的使用</h3><time datetime="${escape(data.date)}">${escape(dayLabel(data.date))}</time></header>
        <dl class="phone-diary-stats">
          <div><dt>完成</dt><dd>${count(counts.done)}</dd></div>
          <div><dt>有学习记录</dt><dd>${count(counts.learned)}</dd></div>
          <div><dt>未完成</dt><dd>${unfinished}</dd></div>
        </dl>
        ${recent.length ? `<ul class="phone-diary-recent">${recent.map(item => `
          <li><div class="phone-diary-receipt-head"><strong>${escape(item.title || item.goal)}</strong>${state(item)}</div>
            <small>${escape(timestamp(item.at, data.timezone))} · ${meta(item)}</small>
            ${findings(item, {short: item.state === "done"})}${taskFlow(item)}</li>`).join("")}</ul>` : empty("今天还没有手机使用记录。")}
        <button type="button" class="text-button phone-diary-link" data-phone-jump="history">查看使用记录 ${icon("arrow-right")}</button>
      </section>
      <section class="phone-diary-card" aria-labelledby="phone-schedule">
        <header class="phone-diary-card-head"><h3 id="phone-schedule">日程与设备</h3></header>
        <ul class="phone-diary-status-list">
          <li>${icon("activity")}<div><span>当前任务</span>
            <div class="phone-diary-live" data-phone-live aria-live="polite">${liveContent(current, data.timezone)}</div>
            <small data-phone-live-error hidden>实时状态暂未更新</small>
            <button class="text-button phone-diary-link" type="button" data-phone-jump="live">查看实时动态 ${icon("arrow-right")}</button></div></li>
          <li>${icon("calendar-clock")}<div><span>下一项日程</span>${scheduled}</div></li>
          <li>${icon("smartphone")}<div><span>设备配置</span><strong>${device}</strong></div></li>
        </ul>
        <div class="phone-diary-links">
          <button type="button" class="text-button phone-diary-link" data-phone-jump="settings">连接与设置 ${icon("arrow-right")}</button>
          <button type="button" class="text-button phone-diary-link" data-phone-proactive>设置日程使用</button>
          <button type="button" class="text-button phone-diary-link" data-phone-model>配置手机模型</button>
        </div>
      </section>
    </div>`;
  }

  function skills(data) {
    const items = data.items || [];
    const practices = data.practices || [];
    const removed = practices.filter(item => item.state === "removed");
    const available = practices.filter(item => item.state !== "removed");
    function practiceRows(rows) {
      return `<ul class="phone-diary-recent">${rows.map(item => `
        <li><div class="phone-diary-receipt-head"><strong>${escape(item.condition)}</strong>
          <span class="phone-diary-pill" data-tone="${item.state === "enabled" && item.eligible !== false ? "ok" : "muted"}">${window.CompanionPhoneFlow.practiceState(item)}</span></div>
          <small>${escape(item.package)} · ${count(item.steps.length)} 步 · ${item.edited ? "原范式验证" : "验证"} ${count(item.observations)} 次</small>
          <button class="text-button phone-diary-link" type="button" data-phone-flow-practice="${escape(item.id)}">查看范式流程图</button>
        </li>`).join("")}</ul>`;
    }
    return `<div class="phone-diary-skill-sections"><section class="phone-diary-card">
      <header class="phone-diary-card-head"><h3>操作范式</h3><span>${available.length} 项</span></header>
      ${available.length ? practiceRows(available) : empty("后续任务验证出可复用的操作路径时，会在这里记录。")}
      ${removed.length ? `<details class="phone-diary-steps"><summary>已移除（${removed.length}）</summary>${practiceRows(removed)}</details>` : ""}
    </section><section class="phone-diary-card">
      <header class="phone-diary-card-head"><h3>已验证的操作技能</h3><span>${items.length} 项</span></header>
      <p class="phone-diary-note">角色完成手机任务后，会保存已经验证的页面跳转。下次遇到相同目标和画面时可复用。</p>
      ${items.length ? `<ul class="phone-diary-skills">${items.map(item => `
        <li><span class="phone-diary-symbol">${icon("route")}</span><div><strong>${escape(item.label || "未记录目标名称")}</strong>
          <small>${[`${count(item.steps)} 个可复用步骤`, item.reused ? `已确认复用 ${count(item.reused)} 次` : "",
            item.updated_at ? `最近验证 ${timestamp(item.updated_at, data.timezone, {date: true})}` : ""].filter(Boolean).join(" · ")}</small></div></li>`).join("")}</ul>`
        : empty("完成有可验证页面跳转的手机任务后，技能会出现在这里。")}
    </section></div>`;
  }

  function experience(data) {
    const items = data.items || [];
    return `<section class="phone-diary-card">
      <header class="phone-diary-card-head"><h3>从使用中积累的经验</h3><span>最近 30 天</span></header>
      <button class="text-button phone-diary-link" type="button" data-phone-jump="skills">管理操作范式</button>
      ${data.ineffective_targets ? `<p class="phone-diary-insight">${icon("scan-line")}近 7 天记录了 ${count(data.ineffective_targets)} 个无效点击位置，角色遇到相同画面会参考这些记录。</p>` : ""}
      ${items.length ? `<ul class="phone-diary-recent">${items.map(item => `
        <li><div class="phone-diary-receipt-head"><strong>${escape(item.title || item.goal)}</strong>${state(item)}</div>
          <small>${escape(dayLabel(item.date))} · ${meta(item)}</small>
          ${item.learned ? `<p>${escape(item.learned)}</p>` : ""}
          <div class="phone-diary-tags">
            ${item.verified ? `<span>验证了 ${count(item.verified)} 次页面跳转</span>` : ""}
            ${item.reused ? `<span>成功复用 ${count(item.reused)} 步</span>` : ""}
            ${item.manually_reviewed ? `<span>已人工复核 ${count(item.manually_reviewed)} 步</span>` : ""}
          </div>
          <dl class="phone-diary-findings">${reviewFindings(item)}</dl>
          ${taskFlow(item)}
        </li>`).join("")}</ul>` : empty("最近还没有可以查看的使用经验。")}
    </section>`;
  }

  function receipt(item, zone, managing, selected) {
    const title = item.title || item.goal;
    const heading = managing ? `<label class="phone-diary-receipt-select">
      <input type="checkbox" value="${escape(item.id)}" data-phone-record-select ${selected.has(item.id) ? "checked" : ""}
        aria-label="选择记录 ${escape(title)}"><strong>${escape(title)}</strong></label>` : `<strong>${escape(title)}</strong>`;
    return `<li class="phone-diary-receipt"><time datetime="${escape(item.at)}">${escape(timestamp(item.at, zone))}</time>
      <div class="phone-diary-receipt-copy">
        <div class="phone-diary-receipt-head">${heading}${state(item)}</div>
        <small>${meta(item)}</small>
        ${item.title && item.goal !== title ? `<p class="phone-diary-goal">${escape(item.goal)}</p>` : ""}
        ${findings(item)}
        ${taskFlow(item)}
        ${orderChecks(item, zone)}
      </div></li>`;
  }

  function history(data, day, {managing, selected, feedback}) {
    const grouped = new Map();
    for (const item of data.items || []) {
      if (!grouped.has(item.date)) grouped.set(item.date, []);
      grouped.get(item.date).push(item);
    }
    return `<section class="phone-diary-card">
      <header class="phone-diary-card-head phone-diary-history-head"><h3>按日查看</h3>
        <div class="phone-diary-history-filter">
          <label>日期 <input type="date" aria-label="按日期筛选" data-phone-filter value="${escape(day)}" max="${escape(data.date)}"></label>
          ${day ? '<button type="button" class="text-button" data-phone-day="">全部日期</button>' : ""}
          ${grouped.size ? `<button type="button" class="button small" data-phone-manage aria-pressed="${managing}">${managing ? "完成" : "管理记录"}</button>` : ""}
        </div></header>
      ${managing && grouped.size ? `<div class="phone-diary-management"><span data-phone-selection role="status"></span>
        <button type="button" class="button small phone-diary-delete" data-phone-delete disabled>${icon("trash-2")}<span>删除所选</span></button></div>` : ""}
      ${feedback ? `<p class="phone-diary-note" role="status">${escape(feedback)}</p>` : ""}
      ${grouped.size ? Array.from(grouped, ([key, items]) => `<section class="phone-diary-day">
        <h4><time datetime="${escape(key)}">${escape(dayLabel(key))}</time>${key === data.date ? '<span>今天</span>' : ""}</h4>
        <ol>${items.map(item => receipt(item, data.timezone, managing, selected)).join("")}</ol></section>`).join("")
        : empty(day ? "这一天没有手机使用记录。" : "还没有已结束的手机任务。")}
      ${data.before ? '<button type="button" class="button small phone-diary-more" data-phone-more>加载更早记录</button>' : ""}
    </section>`;
  }

  function mount(root, {configApi, scope, label}) {
    if (!root || root.phoneUsage) return root?.phoneUsage;
    const product = window.CompanionProduct;
    const endpoint = product.relative(configApi) + "/phone-activity";
    const refresh = root.querySelector("[data-phone-refresh]");
    const views = Object.fromEntries(tabs.map(([key]) => [key, root.querySelector('[data-phone-view="' + key + '"]')]));
    const buttons = [...root.querySelectorAll("[data-phone-tab]")];
    const cache = {};
    const selected = new Set();
    let view = "overview", day = "", ticket = 0, unmounted = false, polling = false;
    let managing = false, deleting = false, historyFeedback = "";
    const inScope = () => !unmounted && root.isConnected && scope === product.scopeKey();
    const flow = window.CompanionPhoneFlow.mount(root, {
      inScope,
      request: (method, data) => product.request(method, endpoint + (method === "POST" ? "/manage" : ""), data),
      changed(kind, item) {
        if (kind === "practice" && cache.skills) {
          cache.skills.practices = cache.skills.practices.map(practice => practice.id === item.id ? item : practice);
          paint("skills");
          delete cache.experience;
        } else if (kind === "task") {
          if (cache.history) cache.history.items = cache.history.items.map(record => record.id === item.id ? item : record);
          if (cache.experience) cache.experience.items = cache.experience.items.map(record => record.id === item.id ? item : record);
          if (cache.overview) cache.overview.recent = cache.overview.recent.map(record => record.id === item.id ? item : record);
          delete cache.skills;
        }
      },
    });
    root.querySelector("[data-phone-route]").textContent = label;

    function closeScreenshots(container) {
      for (const details of container.querySelectorAll("[data-phone-screenshot][open]")) {
        details.querySelector("[data-phone-preview]").replaceChildren();
        details.open = false;
      }
    }

    async function toggleScreenshot(event) {
      const details = event.target;
      if (details.matches("details.phone-diary-steps") && !details.open) {
        closeScreenshots(details);
      }
      if (!details.matches("[data-phone-screenshot]")) return;
      const preview = details.querySelector("[data-phone-preview]");
      if (!details.open) {
        preview.replaceChildren();
        return;
      }
      const dialog = details.closest(".phone-flow-dialog");
      const panel = views[view];
      if (!inScope() || (dialog ? !dialog.open : !panel.contains(details))) return;
      const status = document.createElement("p");
      status.setAttribute("role", "status");
      status.textContent = "正在读取截图…";
      preview.replaceChildren(status);
      const valid = () => inScope() && (dialog ? dialog.open : views[view] === panel) && details.open && status.isConnected;
      try {
        const data = await product.request("GET", endpoint, {
          view: "screenshot", record: details.dataset.phoneScreenshot, step: details.dataset.phoneStep,
        });
        if (!valid()) return;
        if (typeof data?.data_url !== "string" || !data.data_url.startsWith("data:image/jpeg;base64,")) {
          throw new Error("invalid screenshot");
        }
        const image = document.createElement("img");
        image.alt = `第 ${details.dataset.phoneStep} 步操作前的手机画面`;
        image.src = data.data_url;
        preview.replaceChildren(image);
      } catch (error) {
        if (valid()) status.textContent = error?.code === "phone_activity_screenshot_unavailable"
          ? "这张截图已轮转或不可用。" : "读取截图失败。收起后可重新打开。";
      }
    }

    function draw(key, markup) {
      views[key].innerHTML = markup;
      const nodes = [...(views[key].querySelectorAll?.("[data-lucide]:not(svg)") || [])];
      if (nodes.length) window.lucide?.createIcons({nodes, root: {querySelectorAll: s => (s === "[data-lucide]" ? nodes : [])}, attrs: {"aria-hidden": "true"}});
    }

    function paint(key) {
      const data = cache[key];
      if (!data) return;
      if (key === "history") {
        const visible = new Set(data.items.map(item => item.id));
        for (const id of selected) if (!visible.has(id)) selected.delete(id);
        draw(key, history(data, day, {managing, selected, feedback: historyFeedback}));
        syncSelection();
      } else {
        draw(key, {overview, live: livePanel, skills, experience}[key](data));
      }
    }

    function syncSelection() {
      const selection = views.history.querySelector("[data-phone-selection]");
      const button = views.history.querySelector("[data-phone-delete]");
      if (!selection || !button) return;
      selection.textContent = `已选择 ${selected.size} 条`;
      button.disabled = deleting || !selected.size;
    }

    async function deleteSelected() {
      if (!selected.size || deleting) return;
      const ids = [...selected];
      deleting = true;
      syncSelection();
      try {
        const confirmed = await window.CompanionConfirm?.({
          title: "删除手机使用记录",
          message: `将删除所选的 ${ids.length} 条使用记录及操作明细。删除后无法从使用记录页恢复。`,
          confirmText: "删除记录",
          danger: true,
        });
        if (!confirmed || !inScope() || view !== "history") return;
        const result = await product.request("POST", endpoint + "/delete", {record_ids: ids});
        if (!inScope()) return;
        selected.clear();
        historyFeedback = `已删除 ${result.deleted.length} 条记录。`;
        for (const key of ["overview", "history", "experience", "live"]) delete cache[key];
        if (view !== "settings") await read();
        if (view === "history") {
          (views.history.querySelector("[data-phone-manage]") || views.history).focus({preventScroll: true});
        }
      } catch (error) {
        if (!inScope()) return;
        historyFeedback = ({
          phone_activity_record_unavailable: "有记录已变更或不可删除。请刷新后重新选择。",
          phone_activity_request_invalid: "请每次选择 1 至 100 条记录。",
          plugin_route_unavailable: "删除接口尚未加载，请在插件管理重载陪伴插件。",
        })[error?.code] || "未能确认删除结果。请重试或刷新记录查看。";
        if (view === "history") paint("history");
      } finally {
        deleting = false;
        if (inScope()) syncSelection();
      }
    }

    async function read({more = false} = {}) {
      const key = view;
      if (key === "settings") return;
      const previous = cache[key], filter = day, request = ++ticket, panel = views[key];
      const valid = () => inScope() && request === ticket;
      const after = more ? previous?.before : "";
      const moreControl = panel.querySelector("[data-phone-more]");
      const restore = more && document.activeElement === moreControl;
      if (!previous) draw(key, '<p class="phone-diary-empty" role="status">正在读取手机活动…</p>');
      refresh.disabled = true;
      if (moreControl) moreControl.disabled = true;
      panel.setAttribute("aria-busy", "true");
      panel.querySelector("[data-phone-error]")?.remove();
      try {
        const data = await product.request("GET", endpoint, {view: key,
          ...(after ? {before: after} : {}), ...(key === "history" && filter ? {day: filter} : {}),
        });
        if (!valid()) return;
        cache[key] = more ? {...data, items: [...(previous.items || []), ...(data.items || [])]} : data;
        paint(key);
        if (restore) (panel.querySelector("[data-phone-more]") || panel).focus({preventScroll: true});
      } catch (error) {
        if (!valid()) return;
        const code = error?.code || "invalid_response";
        const message = ({
          plugin_route_unavailable: "手机活动接口尚未加载。请在插件管理重载「我会永远陪着你」。",
          invalid_response: "暂时读不到手机活动，请刷新页面或重试。",
          bridge_timeout: "读取手机活动超时，请重试。",
          dashboard_identity_required: "请登录 AstrBot 控制台后查看手机活动。",
          staging_not_initialized: "陪伴插件仍在初始化，请稍后重试。",
          phone_activity_request_invalid: "手机活动接口拒绝了本次查询。请重新打开「手机使用」后重试。",
          phone_private_required: "请选择要查看记录的私聊窗口。",
          private_access_dialogue_denied: "当前私聊的手机记录不可用。",
          phone_activity_cursor_invalid: "记录列表已更新，刷新后可继续查看。",
        })[code] || ("读取手机活动失败" + (/^[a-z][a-z0-9_]{2,60}$/.test(code) ? "（" + code + "）" : "") + "。");
        panel.insertAdjacentHTML("afterbegin", `<div class="phone-diary-error" data-phone-error role="alert">
          <span>${escape(message)}</span><button class="button small" type="button" data-phone-retry>重试</button></div>`);
        if (!previous) panel.querySelector(".phone-diary-empty")?.remove();
      } finally {
        if (valid()) {
          refresh.disabled = false;
          panel.removeAttribute("aria-busy");
          if (moreControl) moreControl.disabled = false;
        }
      }
    }

    async function poll() {
      const key = view, data = cache[key];
      if ((key !== "overview" && key !== "live") || !data || polling || refresh.disabled
          || document.visibilityState !== "visible" || !inScope()) return;
      const request = ticket;
      const valid = () => inScope() && request === ticket;
      polling = true;
      try {
        const live = await product.request("GET", endpoint, {view: "live"}, {timeoutMs: 8000});
        if (!valid()) return;
        const panel = views[key];
        const error = panel.querySelector("[data-phone-live-error]");
        if (error) error.hidden = true;
        const last = key === "live" ? data.latest_today : (data.recent?.[0]?.id || "");
        if (live.date !== data.date || live.latest_today !== last) {
          delete cache.history;
          delete cache.skills;
          delete cache.experience;
          if (key === "overview") {
            await read();
            return;
          }
          delete cache.overview;
        }
        cache.live = live;
        flow.refreshLive(live.current, live.latest);
        if (key === "live") {
          if (JSON.stringify(live) !== JSON.stringify(data)) {
            const container = panel.querySelector("[data-phone-live-detail]");
            if (container) container.innerHTML = liveDetails(live);
          }
        } else if (JSON.stringify(live.current) !== JSON.stringify(data.current)) {
          data.current = live.current;
          const container = panel.querySelector("[data-phone-live]");
          if (container) container.innerHTML = liveContent(live.current, data.timezone);
        }
      } catch {
        if (!valid()) return;
        const error = views[key].querySelector("[data-phone-live-error]");
        if (error) error.hidden = false;
      } finally {
        polling = false;
      }
    }

    function select(key, {focus = false} = {}) {
      if (!views[key]) return;
      if (key !== view) {
        closeScreenshots(views[view]);
        ++ticket;
        views[view].removeAttribute("aria-busy");
        const more = views[view].querySelector("[data-phone-more]");
        if (more) more.disabled = false;
        view = key;
      }
      refresh.hidden = key === "settings";
      refresh.disabled = false;
      for (const button of buttons) {
        const active = button.dataset.phoneTab === key;
        button.setAttribute("aria-selected", String(active));
        button.tabIndex = active ? 0 : -1;
        const panel = views[button.dataset.phoneTab];
        panel.hidden = !active;
        panel.tabIndex = 0;
        if (active && focus) button.focus();
      }
      if (key === "settings") {
        return;
      }
      if (!cache[key] || key === "live") {
        if (key === "live" && cache.live) paint("live");
        void read();
      }
    }

    function filter(value, focus) {
      const changed = day !== value;
      day = value;
      if (changed) {
        selected.clear();
        historyFeedback = "";
        delete cache.history;
      }
      select("history", {focus});
    }

    function click(event) {
      const button = event.target.closest("button");
      if (!button || !root.contains(button)) return;
      const data = button.dataset;
      if (data.phoneTab) select(data.phoneTab);
      if (data.phoneJump) select(data.phoneJump, {focus: true});
      if (data.phoneRefresh !== undefined || data.phoneRetry !== undefined) void read();
      if (data.phoneMore !== undefined) void read({more: true});
      if (data.phoneDay !== undefined) filter(data.phoneDay, true);
      if (data.phoneManage !== undefined) {
        managing = !managing;
        selected.clear();
        historyFeedback = "";
        paint("history");
        views.history.querySelector("[data-phone-manage]")?.focus({preventScroll: true});
      }
      if (data.phoneDelete !== undefined) void deleteSelected();
      if (data.phoneFlowTask) void flow.openTask(data.phoneFlowTask, cache[view]?.timezone, button);
      if (data.phoneFlowPractice) {
        const practice = cache.skills?.practices?.find(item => item.id === data.phoneFlowPractice);
        if (practice) flow.openPractice(practice, button);
      }
      if (data.phoneModel !== undefined) {
        Promise.resolve(window.navigate?.("manage", "models", "fn")).then(allowed => {
          if (allowed && scope === product.scopeKey()) {
            window.CompanionModelsPage?.focusTask?.("phone.act", {openInspector: true});
          }
        });
      }
      if (data.phoneProactive !== undefined) {
        select("settings", {focus: true});
        const advanced = views.settings.querySelector(".phone-advanced");
        if (advanced) advanced.open = true;
        advanced?.querySelector('[data-wb-field="proactive_enabled"]')?.focus();
      }
    }

    function change(event) {
      if (event.target.matches("[data-phone-filter]")) filter(event.target.value, false);
      if (event.target.matches("[data-phone-record-select]")) {
        if (event.target.checked) selected.add(event.target.value);
        else selected.delete(event.target.value);
        syncSelection();
      }
    }

    function keyboard(event) {
      const index = buttons.indexOf(event.target);
      const advance = {ArrowLeft: -1, ArrowRight: 1, ArrowUp: -1, ArrowDown: 1};
      if (index < 0 || !(event.key in advance || ["Home", "End"].includes(event.key))) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
        : (index + advance[event.key] + buttons.length) % buttons.length;
      select(buttons[next].dataset.phoneTab, {focus: true});
    }

    function settingsChanged() {
      if (unmounted) return;
      if (view !== "overview") delete cache.overview;
    }

    function unmount() {
      unmounted = true;
      flow.unmount();
      closeScreenshots(root);
      window.clearInterval(timer);
      root.removeEventListener("click", click);
      root.removeEventListener("change", change);
      root.removeEventListener("keydown", keyboard);
      root.removeEventListener("toggle", toggleScreenshot, true);
      delete root.phoneUsage;
    }

    root.addEventListener("click", click);
    root.addEventListener("change", change);
    root.addEventListener("keydown", keyboard);
    root.addEventListener("toggle", toggleScreenshot, true);
    root.phoneUsage = {select, settingsChanged, unmount};
    const timer = window.setInterval(poll, LIVE_INTERVAL_MS);
    select(view);
    return root.phoneUsage;
  }

  return {markup, mount};
})();
