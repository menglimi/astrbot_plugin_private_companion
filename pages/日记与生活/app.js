"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const node = (tag, text, cls) => { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; };
  const names = { planned: "待开始", active: "进行中", paused: "已暂停", completed: "已完成", complete: "已完成", cancelled: "已取消", deleted: "已删除", absent: "尚未书写", written: "正文已保存", succeeded: "成功", failed: "失败", unknown: "结果未知", abandoned_unknown: "已放弃待重试", accepted: "已接纳", uncertain: "结果未知", running: "运行中", new: "尚未启动", stopped: "已停止", draining: "正在停止" };
  const errors = { dashboard_identity_required: "请从已登录的 AstrBot 管理界面打开本页面。", staging_not_initialized: "角色数据尚未就绪，请在「账号与会话」保存角色映射；已保存可重新读取状态。",
    host_not_running: "请先启动当前角色连接。", life_not_bound: "请先启动当前角色连接，以载入原角色。", authorization_revoked: "执行权限已关闭或撤销，请确认生活日程设置。",
    authorization_missing: "请先启用生活日程与执行权限。", life_view_stale: "记录或权限已经变化，请刷新后重新确认。", life_reading_unresolved: "原阅读结果尚未确定，不能重复调用。",
    life_reading_active: "当前片段仍在阅读，请完成或取消后再入睡。", life_sleeping: "角色正在睡眠，请先醒来再阅读。", life_command_invalid: "生活记录或操作信息已变化，请刷新后重新尝试。", journal_trigger_unresolved: "原书写仍在进行、结果未知或已经成功，不能重复执行。",
    journal_trigger_too_old: "超过 30 天原始素材保留窗口，无法补写该日期日记。",
    journal_trigger_in_future: "不能书写未来日期的日记。",
    journal_date_invalid: "日记日期格式无效，请选择有效日期。",
    journal_context_mismatch: "书写记录与当前会话不匹配，请核对角色、书写类型和日期。",
    journal_context_mismatch_scope: "这次书写属于其他会话，请切回原会话重试。",
    journal_context_mismatch_principal: "书写账号已变化，请切回原账号重试。",
    journal_context_mismatch_received_at: "书写时间晚于当前时间，请核对服务器时钟。",
    journal_context_mismatch_runtime_scope: "角色绑定已变化，请刷新后核对当前角色。",
    journal_context_mismatch_task_origin: "原任务的角色或账号绑定已变化，请在原窗口核对绑定。",
    journal_context_mismatch_target: "请选择当前角色的书写记录。",
    journal_context_mismatch_kind_or_date: "记录类型或日期不匹配，请按日记日期或睡眠结束日期选择。",
    operation_not_found: "原书写记录已失效，请刷新并核对当天的书写状态。",
    configuration_revision_conflict: "设置已变化，请刷新后重新保存。", core_access_required: "当前账号没有本体管理权限。", source_revoked: "原文已撤回，依赖它的内容已停止使用。", life_activity_not_removable: "只有已完成或已取消的阅读记录可以删除。", life_timezone_mode_invalid: "角色时区策略只支持同频陪伴或真实异地时区。",
    journal_realign_stale: "引用版本又有变化，请刷新记录后重新确认。", journal_dependencies_already_aligned: "这篇记录的引用版本已经对齐。", journal_realign_provenance_changed: "上游日记的原始来源已无法核对。"};
  let bridge, state, selected, dialogAction, dialogItem, backfillRetryOf = "", backfillAbandonItem = null, busy = false, loading = false, loadSeq = 0, dirty = false, tab = "archive";
  let datePages = [null], datePage = 0, activityCursor = null, readingCursor = null, sleepCursor = null, polling = null;
  let openingReadingSource = false;
  let readingPage = 1;
  const selectedPassages = new Map();
  let embedded = false, sleepOverviewUserToggled = false, settingSleepOverview = false;
  const formatClock = (date = new Date()) => `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}:${String(date.getSeconds()).padStart(2, "0")}`;
  function setRefreshState(active) {
    const btn = $("refresh");
    if (!btn) return;
    btn.disabled = active || busy;
    btn.classList?.toggle?.("is-refreshing", active);
    btn.setAttribute?.("aria-busy", active ? "true" : "false");
    btn.textContent = active ? "刷新中…" : "刷新记录";
  }
  const renderedKeys = { journalList: null, journalDetail: null, reading: null, sleep: null, receipts: null, sleepSummary: null };
  const animatedLists = new Set();
  const pending = new Map();
  function setTone(id, tone) {
    const el = $(id);
    if (!el?.dataset) return;
    if (tone) el.dataset.tone = tone;
    else delete el.dataset.tone;
  }
  function setMeter(id, ratio) {
    const bar = $(id);
    if (!bar?.style) return;
    const clamped = Number.isFinite(ratio) ? Math.max(0, Math.min(100, Math.round(ratio))) : 0;
    bar.style.width = `${clamped}%`;
  }
  function syncEmbeddedMode() {
    const context = bridge?.getContext?.();
    embedded = Boolean(context?.pageName === "life") || $("start-host")?.hidden === true;
    if (document.documentElement?.dataset) {
      if (embedded) document.documentElement.dataset.embedded = "true";
      else delete document.documentElement.dataset.embedded;
    }
  }
  function syncSleepOverviewForTab(currentTab) {
    if (document.documentElement?.dataset) document.documentElement.dataset.focusTab = currentTab;
    const details = $("sleep-overview");
    if (!details || sleepOverviewUserToggled) return;
    const shouldOpen = !embedded || currentTab === "sleep";
    if (details.open !== shouldOpen) {
      settingSleepOverview = true;
      details.open = shouldOpen;
      settingSleepOverview = false;
    }
  }
  function renderSleepSummaryPills(pills) {
    const host = $("sleep-summary-pills");
    if (!host) return;
    const key = JSON.stringify(pills);
    if (key === renderedKeys.sleepSummary) return;
    renderedKeys.sleepSummary = key;
    host.replaceChildren();
    for (const [text, tone] of pills) {
      const pill = node("span", text, "sleep-pill");
      if (tone && pill.dataset) pill.dataset.tone = tone;
      host.append(pill);
    }
  }
  function resetRenderKeys() {
    for (const key of Object.keys(renderedKeys)) renderedKeys[key] = null;
  }
  function applyEntranceClass(list, listId, hasItems, background = false) {
    const animate = !background && hasItems && !animatedLists.has(listId);
    if (animate) animatedLists.add(listId);
    list.classList?.toggle?.("is-initial-render", animate);
  }
  function activitySignature(item) {
    return {
      activity_id: item.activity_id, revision: item.revision, kind: item.kind, state: item.state,
      title: item.title, started_at: item.started_at, updated_at: item.updated_at || null, due_at: item.due_at,
      checkpoint: item.checkpoint || null, sleep: item.sleep || null,
      dream_state: item.dream_state || null,
      book_progress: item.book_progress || null, unavailable_reason: item.unavailable_reason || null,
      reflection: item.reflection || null, task_state: item.task?.state || null,
      view_token: item.view_token || null,
    };
  }
  function formatSleepDuration(minutes) {
    const total = Math.max(0, Math.round(Number(minutes) || 0));
    if (total < 60) return `${total} 分钟`;
    const hours = Math.floor(total / 60), mins = total % 60;
    return mins ? `${hours} 小时 ${mins} 分` : `${hours} 小时`;
  }
  function formatSleepDebt(debtMinutes) {
    const debt = Math.max(0, Math.round(Number(debtMinutes) || 0));
    if (debt < 60) return `${debt} 分钟`;
    return `${formatSleepDuration(debt)}（${debt} 分钟）`;
  }
  function formatClockTime(value) {
    if (!value) return "";
    try {
      return new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(new Date(value));
    } catch (_) {
      return date(value);
    }
  }
  function pollDelay(currentState) {
    if (!currentState || document.hidden) return 0;
    if (currentState.running?.length > 0) return 3000;
    if (currentState.activities.some(a => a.state === "active" && a.kind !== "sleep")) return 15000;
    if (currentState.activities.some(a => a.state === "active")) return 30000;
    if (currentState.config?.reading_enabled) return 15000;
    return 0;
  }
  function schedulePolling() {
    clearTimeout(polling);
    polling = null;
    const delay = pollDelay(state);
    if (delay > 0) {
      polling = setTimeout(() => {
        polling = null;
        if (!busy && !document.hidden) load(true, true);
      }, delay);
    }
  }
  const booleanFields = ["enabled", "diary_enabled", "sleep_enabled", "reading_enabled", "reading_share_in_group", "derive_enabled"];
  const configFields = [...booleanFields, "timezone", "diary_time", "timezone_mode", "sleep_time", "sleep_timezone", "sleep_variation_minutes", "sleep_window_minutes", "sleep_minutes"];
  const date = value => value ? new Intl.DateTimeFormat("zh-CN", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value)) : "—";
  const kind = item => item.kind === "dream" ? "梦境" : "日记";
  const ISO_DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
  function formatLocalIsoDate(now = new Date(), tz = "") {
    if (tz) {
      try {
        const parts = new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" }).formatToParts(now);
        const y = parts.find(p => p.type === "year")?.value;
        const m = parts.find(p => p.type === "month")?.value;
        const d = parts.find(p => p.type === "day")?.value;
        if (y && m && d) return `${y}-${m}-${d}`;
      } catch (_) {}
    }
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  }
  function shiftIsoDate(isoDate, deltaDays) {
    if (!ISO_DATE_RE.test(String(isoDate || ""))) return "";
    const [y, m, d] = isoDate.split("-").map(Number);
    const shifted = new Date(Date.UTC(y, m - 1, d + deltaDays));
    return `${shifted.getUTCFullYear()}-${String(shifted.getUTCMonth() + 1).padStart(2, "0")}-${String(shifted.getUTCDate()).padStart(2, "0")}`;
  }
  function isoDayDiff(fromIso, toIso) {
    if (!ISO_DATE_RE.test(String(fromIso || "")) || !ISO_DATE_RE.test(String(toIso || ""))) return null;
    const [fy, fm, fd] = fromIso.split("-").map(Number);
    const [ty, tm, td] = toIso.split("-").map(Number);
    return Math.round((Date.UTC(ty, tm - 1, td) - Date.UTC(fy, fm - 1, fd)) / 86400000);
  }
  function todayLocalDate() {
    if (ISO_DATE_RE.test(String(state?.today_local_date || ""))) return state.today_local_date;
    return formatLocalIsoDate(new Date(), state?.config?.timezone || "");
  }
  function backfillMaxDays() {
    const raw = Number(state?.backfill_max_days);
    return Number.isInteger(raw) && raw > 0 ? raw : 30;
  }
  function dedupedReceipts() {
    if (!Array.isArray(state?.receipts)) return [];
    return [...new Map(state.receipts.map(r => [r.operation_id || r.key, r])).values()].reverse();
  }
  function diaryReceiptForDate(localDate) {
    if (!localDate) return null;
    return dedupedReceipts().find(r => r.kind === "diary" && r.local_date === localDate) || null;
  }
  function missingDiaryDates() {
    if (!state) return [];
    if (Array.isArray(state.missing_diary_dates)) {
      return state.missing_diary_dates
        .filter(item => item && ISO_DATE_RE.test(String(item.local_date || "")))
        .map(item => ({
          local_date: item.local_date,
          state: item.state || "absent",
          operation_id: item.operation_id || null,
          retryable: Boolean(item.retryable === true && item.operation_id && !blockedRetries.has(item.operation_id)),
          abandonable: Boolean(item.abandonable === true && item.operation_id),
        }));
    }
    const today = todayLocalDate();
    const existingDates = new Set(
      (state.journals || [])
        .filter(j => j.kind === "diary" && ["active", "deleted"].includes(j.state) && j.local_date)
        .map(j => j.local_date)
    );
    const receiptByDate = new Map();
    for (const r of dedupedReceipts()) {
      if (r.kind === "diary" && r.local_date && !receiptByDate.has(r.local_date)) receiptByDate.set(r.local_date, r);
    }
    const items = [];
    for (let offset = 1; offset <= 14; offset += 1) {
      const day = shiftIsoDate(today, -offset);
      if (!day || existingDates.has(day)) continue;
      const receipt = receiptByDate.get(day) || null;
      items.push({
        local_date: day,
        state: receipt?.state || "absent",
        operation_id: receipt?.operation_id || null,
        retryable: Boolean(receipt && ["failed", "abandoned_unknown"].includes(receipt.state) && receipt.retryable === true && receipt.operation_id && !blockedRetries.has(receipt.operation_id)),
        abandonable: Boolean(receipt && receipt.abandonable === true && receipt.operation_id),
      });
    }
    return items;
  }
  function shortDayLabel(isoDate, today) {
    const diff = isoDayDiff(isoDate, today);
    const md = isoDate.slice(5);
    if (diff === 1) return `昨天 ${md}`;
    if (diff === 2) return `前天 ${md}`;
    return isoDate.slice(0, 4) === today.slice(0, 4) ? md : isoDate;
  }
  function missingEntryStatusText(entry) {
    if (entry.retryable) return entry.state === "abandoned_unknown" ? "待重试" : "失败可重试";
    if (entry.abandonable) return "卡死待解锁";
    if (entry.state === "unknown") return "结果未知";
    return "未生成";
  }
  function switchTab(nextTab) {
    tab = nextTab;
    document.querySelectorAll("[data-tab]").forEach(x => x.setAttribute("aria-current", x.dataset?.tab === tab ? "page" : "false"));
    document.querySelectorAll(".tab-panel").forEach(p => { p.hidden = p.id !== tab; });
    $("activity-pages").hidden = !["reading", "sleep"].includes(tab);
    syncSleepOverviewForTab(tab);
    controls(busy);
  }
  function journalUnavailableMessage(item) {
    const dependency = item.unavailable_details?.dependency;
    if (item.unavailable_reason === "journal_dependency_changed" && dependency?.local_date) {
      return `引用的 ${dependency.local_date} ${kind(dependency)} 已从版本 ${dependency.expected_revision} 更新到版本 ${dependency.current_revision}，因此这篇记录的正文与索引暂时隐藏。`;
    }
    if (["source_revoked", "source_expired"].includes(item.unavailable_reason)) {
      return "原素材已撤回或过期，正文与索引暂时隐藏。";
    }
    if (item.unavailable_reason === "journal_unavailable") {
      return "引用的日记已删除或不可用，正文与索引暂时隐藏。";
    }
    return "依赖的原来源已不可用，正文与摘要已隐藏。";
  }
  function journalEditImpactDescription(item) {
    const dependentCount = Number(item?.dependent_journal_count || item?.dependent_journals?.length || 0);
    if (dependentCount <= 0) return "更正会保存为新的日记版本。";
    const dependents = (item.dependent_journals || []).slice(0, 5)
      .map(dependent => `${dependent.local_date} ${kind(dependent)}`);
    const more = Math.max(0, dependentCount - dependents.length);
    const names = dependents.length
      ? `受影响记录包括 ${dependents.join("、")}${more ? `，另有 ${more} 篇` : ""}。`
      : "";
    return `保存后，${dependentCount} 篇后续日记引用的旧版本会失效，正文与索引将暂时隐藏。${names}`;
  }
  const display = () => bridge?.getContext?.()?.display || {};
  function roleName() {
    if (display().role_name || state.role_name) return display().role_name || state.role_name;
    const name = state.role_id;
    return typeof name === "string" && !/^(?:role[-_:]|staging[-_:]|dashboard:)|^[a-f0-9]{24,}$/i.test(name)
      ? name : "当前角色";
  }
  function localizedError(value) {
    const code = value?.data?.code || value?.code || value?.response?.data?.code || value?.message;
    const field = value?.data?.field || value?.response?.data?.field;
    const detail = code === "journal_context_mismatch" && field ? errors[code + "_" + field] : null;
    return Object.assign(new Error(detail || errors[code] || "操作未完成，请刷新确认记录状态后重试。"), {code});
  }
  function operationKey() {
    const webCrypto = window.crypto;
    if (typeof webCrypto?.randomUUID === "function") return webCrypto.randomUUID();
    if (typeof webCrypto?.getRandomValues === "function") {
      return Array.from(webCrypto.getRandomValues(new Uint8Array(16)),
        value => value.toString(16).padStart(2, "0")).join("");
    }
    return "life-" + Date.now() + "-" + Math.random().toString(36).slice(2);
  }
  function unwrap(response) {
    const wrapped = ["ok", "error"].includes(response?.status) && response?.data !== undefined ? response : ["ok", "error"].includes(response?.data?.status) && response?.data?.data !== undefined ? response.data : null;
    if (wrapped?.status === "error") throw localizedError(wrapped);
    // Current AstrBot bridge returns the already-unwrapped data; older bridges return the envelope.
    const data = wrapped ? wrapped.data : response;
    if (!data || typeof data !== "object") throw new Error("未收到执行结果，请刷新确认后重试本次操作。");
    return data;
  }
  function notice(text, error = false) { $("notice").textContent = text; $("notice").className = error ? "error" : ""; $("notice").hidden = !text; }
  function activeActivityCursor() {
    if (tab === "reading") return readingCursor;
    if (tab === "sleep") return sleepCursor;
    return activityCursor;
  }
  function nextActivityCursorForTab() {
    if (!state) return null;
    if (tab === "reading") return "next_reading_activity" in state ? state.next_reading_activity : state.next_activity;
    if (tab === "sleep") return "next_sleep_activity" in state ? state.next_sleep_activity : state.next_activity;
    return state.next_activity;
  }
  function controls(value) {
    busy = value;
    document.querySelectorAll("button, select").forEach(b => { b.disabled = value; });
    $("close-dialog").disabled = false;
    $("newer").disabled = value || datePage === 0; $("older").disabled = value || !state?.next_date;
    $("more-activities").disabled = value || !nextActivityCursorForTab();
    $("first-activities").disabled = value || !activeActivityCursor();
    const shelf = state?.reading_shelf;
    $("activity-pages").hidden = tab !== "sleep" && (tab !== "reading" || Boolean(shelf));
    $("shelf-pages").hidden = !shelf || shelf.pages <= 1;
    $("shelf-prev").disabled = value || !shelf || shelf.page <= 1;
    $("shelf-next").disabled = value || !shelf || shelf.page >= shelf.pages;
    $("shelf-page").textContent = shelf ? `第 ${shelf.page} / ${shelf.pages} 页` : "";
    $("start-host").disabled = value || state?.host_state === "running";
    $("stop-host").disabled = value || !state || ["new", "stopped"].includes(state.host_state);
    document.querySelectorAll("[data-receipt-retry]").forEach(b => {
      b.disabled = value || !state?.config.enabled || state?.host_state !== "running";
    });
    document.querySelectorAll("[data-receipt-abandon]").forEach(b => {
      b.disabled = value || !state || state?.host_state !== "running";
    });
    ["write-diary", "backfill-diary", "start-sleep"].forEach(id => { $(id).disabled = value || !state?.config.enabled || state?.host_state !== "running"; });
    /* 配置没读到（state 为 null）时别让用户对着能点的表单白点：整组禁用，
       具体原因由 load() 的提示给出，刷新成功后自动恢复。 */
    $("config-form").querySelectorAll("input, select, button").forEach(el => { el.disabled = value || !state; });
    if ($("editor")?.open && dialogAction === "backfill" && backfillAbandonItem) {
      $("dialog-submit").disabled = true;
    }
    if ($("refresh")) $("refresh").disabled = value || loading;
  }
  async function api(method, body) {
    try {
      const response = method === "GET" ? await bridge.apiGet("life", body) : await bridge.apiPost("life/command", body);
      return unwrap(response);
    } catch (error) { throw localizedError(error); }
  }
  async function send(action, args = {}, item = null) {
    if (busy || !state) return false;
    const body = { action, view_token: item?.view_token || state.view_token, ...args };
    if (item) {
      body.expected_revision = item.revision;
      if (item.activity_id) body.activity_id = item.activity_id;
      else { body.kind = item.kind; body.local_date = item.local_date; }
    }
    const signature = JSON.stringify(body);
    if (!pending.has(signature)) pending.set(signature, { ...body, operation_key: operationKey() });
    controls(true); $("dialog-error").hidden = true;
    notice(["diary", "dream", "derive"].includes(action) ? "正在书写…" : action === "abandon_unknown_trigger" ? "正在解锁原记录…" : "正在保存…");
    let succeeded = false;
    try {
      const result = await api("POST", pending.get(signature));
      pending.delete(signature);
      if (action === "configure") dirty = false;
      if (action === "add_text") readingPage = 1;
      $("editor").close();
      const retryOf = ["diary", "backfill", "retry", "dream"].includes(action) ? String(args.retry_of || "") : "";
      if (retryOf) blockedRetries.add(retryOf);
      if (["diary", "backfill", "retry", "dream"].includes(action)) {
        const message = {
          written: result.replayed ? "这篇正文已保存，没有重复书写。" : "正文已保存。",
          active: "这篇正文已存在，内容未变。",
          deleted: "这篇记录已删除，自动书写已跳过。",
          accepted: "已受理，正在书写。请稍后查看执行记录。",
          failed: errors[result.failure_code] || "本次书写失败，请查看执行记录。",
        }[result.state];
        notice(message || "书写结果待核实，请先查看执行记录，避免重复提交。", !message || result.state === "failed");
        succeeded = Boolean(message) && result.state !== "failed";
      } else if (action === "abandon_unknown_trigger") {
        const failed = ["failed", "unknown", "uncertain"].includes(result.state);
        notice(failed ? "解锁状态尚未确认，请刷新查看执行记录。" : "已解锁该记录并保留原计费回执，现在可以重新生成。", failed);
        succeeded = !failed;
      } else {
        const failed = ["failed", "unknown", "uncertain"].includes(result.state);
        notice(failed ? "本次操作未确认完成，请查看执行记录。" : "操作已完成。", failed);
        succeeded = !failed;
      }
      await load(true);
    } catch (error) {
      const retryOf = ["diary", "dream"].includes(action) ? String(args.retry_of || "") : "";
      if (retryOf && error.code === "journal_trigger_unresolved") {
        blockedRetries.add(retryOf);
        renderReceipts();
        notice(errors.journal_trigger_unresolved, true);
      } else {
        notice(error.message, true);
      }
      if ($("editor").open) { $("dialog-error").textContent = error.message; $("dialog-error").hidden = false; }
    } finally { controls(false); }
    return succeeded;
  }
  function abandonPayload(item) {
    const args = { operation_id: item.operation_id };
    if (item.kind) args.kind = item.kind;
    if (item.local_date) args.local_date = item.local_date;
    if (state?.config?.timezone) args.timezone = state.config.timezone;
    return args;
  }
  async function abandonAndRetryDiary(item) {
    if (!item?.operation_id || !state || busy) return;
    const targetDate = item.local_date;
    const targetOpId = item.operation_id;
    const ok = await send("abandon_unknown_trigger", abandonPayload(item));
    if (ok && state && targetDate && state.config?.enabled && state.host_state === "running") {
      await send("diary", { local_date: targetDate, retry_of: targetOpId });
    }
  }
  function actionButton(label, action, item, direct = false) {
    const b = node("button", label, ["delete", "cancel", "withdraw"].includes(action) ? "danger" : "secondary");
    b.type = "button"; b.addEventListener("click", () => direct ? send(action, {}, item) : open(action, item)); return b;
  }
  function updateBackfillBadge() {
    const badge = $("backfill-badge");
    if (!badge) return;
    const count = missingDiaryDates().length;
    badge.textContent = count > 0 ? String(count) : "";
    badge.hidden = count <= 0;
  }
  function renderArchive(background = false) {
    updateBackfillBadge();
    selected = state.journals.find(j => j.kind === selected?.kind && j.local_date === selected?.local_date) || state.journals[0] || null;
    const selectedKey = selected ? `${selected.kind}:${selected.local_date}` : "";
    const list = $("journal-list");
    const listKey = JSON.stringify(state.journals);
    if (listKey !== renderedKeys.journalList) {
      renderedKeys.journalList = listKey;
      applyEntranceClass(list, "journal-list", state.journals.length > 0, background);
      list.replaceChildren();
      if (!state.journals.length) list.append(node("p", "这里还没有日记或梦境。", "empty"));
      for (const item of state.journals) {
        const b = node("button", `${item.local_date} · ${kind(item)}`, "journal-link"); b.type = "button";
        b.dataset.journalKey = `${item.kind}:${item.local_date}`;
        b.setAttribute("aria-current", String(item === selected));
        b.append(node("small", item.state === "deleted" ? "已删除" : item.unavailable_reason
          ? (item.unavailable_reason === "journal_dependency_changed" ? "引用日记已更正" : "来源不可用")
          : (item.body || item.afterglow || "").slice(0, 45)));
        b.addEventListener("click", () => { selected = item; renderArchive(false); }); list.append(b);
      }
    } else {
      list.querySelectorAll(".journal-link").forEach(btn => {
        if (btn.dataset && "journalKey" in btn.dataset) btn.setAttribute("aria-current", String(btn.dataset.journalKey === selectedKey));
      });
    }
    const detailKey = JSON.stringify(selected);
    if (detailKey === renderedKeys.journalDetail) return;
    renderedKeys.journalDetail = detailKey;
    const detail = $("journal-detail"); detail.replaceChildren();
    if (!selected) { detail.append(node("p", "选择一篇日记或梦境。", "empty")); return; }
    const item = selected;
    detail.append(node("p", item.local_date, "eyebrow"), node("h2", kind(item)));
    if (item.state === "deleted") detail.append(node("p", "这篇记录已删除。可以主动填写正文后恢复。", "prose"));
    else if (item.unavailable_reason) detail.append(node("p", journalUnavailableMessage(item), "prose"));
    else {
      detail.append(node("p", item.body, "prose"));
      if (item.afterglow) detail.append(node("p", item.afterglow, "afterglow"));
      if (item.summary) { const summary = node("div", undefined, "journal-summary"); summary.append(node("h3", "书写索引"), node("p", item.summary)); detail.append(summary); }
      if (item.dream_fragments?.length) { const ul = node("ul"); item.dream_fragments.forEach(s => ul.append(node("li", s))); detail.append(ul); }
    }
    const actions = node("div", undefined, "actions");
    if (item.state === "deleted") actions.append(actionButton("填写正文并恢复", "restore", item));
    else {
      if (!item.unavailable_reason) actions.append(actionButton("更正正文", "edit", item), actionButton("提取索引", "derive", item, true));
      if (item.unavailable_reason === "journal_dependency_changed" && item.unavailable_details?.realign_token) {
        actions.append(actionButton("重新对齐依赖版本", "realign_journal_dependencies", item));
      }
      actions.append(actionButton("删除", "delete", item));
    }
    detail.append(actions);
  }
  function readingCards(items, shelf) {
    const byId = new Map(items.map(item => [item.activity_id, item]));
    return shelf.books.map(book => {
      const parts = book.parts.map(id => byId.get(id)).filter(Boolean);
      const selectedId = selectedPassages.get(book.parts[0]);
      const item = parts.find(part => part.activity_id === selectedId)
        || parts.find(part => part.state === "active") || parts.find(part => part.reflection) || parts[0];
      return {item, title: book.title, parts};
    }).filter(card => card.item);
  }
  function passageSelect(parts, item, title) {
    const select = node("select", undefined, "reading-part");
    select.setAttribute("aria-label", `${title}的阅读片段`);
    parts.forEach((part, index) => {
      const range = `${part.start_offset + 1}–${part.end_offset} 字符`;
      select.append(new Option(`片段 ${index + 1} · ${range} · ${names[part.state] || "状态待核对"}`, part.activity_id));
    });
    select.value = item.activity_id;
    select.addEventListener("change", () => {
      selectedPassages.set(parts[0].activity_id, select.value);
      renderedKeys.reading = null;
      renderActivities(true);
    });
    return select;
  }
  function renderActivities(background = false) {
    for (const type of ["reading", "sleep"]) {
      const dedicated = type === "reading" ? state.reading_activities : state.sleep_activities;
      const items = Array.isArray(dedicated) ? dedicated : state.activities.filter(a => a.kind === type);
      const key = JSON.stringify(type === "reading"
        ? { items: items.map(activitySignature), reading_enabled: Boolean(state.config?.reading_enabled), next_reading_at: state.next_reading_at || null }
        : { items: items.map(activitySignature) });
      if (key === renderedKeys[type]) continue;
      renderedKeys[type] = key;
      const list = $(type + "-list");
      applyEntranceClass(list, type + "-list", items.length > 0, background);
      list.replaceChildren();
      if (!items.length) list.append(node("p", type === "reading" ? "本批暂无阅读片段。" : "本批没有睡眠记录。", "empty"));
      const rows = type === "reading" && state.reading_shelf
        ? readingCards(items, state.reading_shelf) : items.map(item => ({item, title: item.title}));
      for (const {item, title, parts} of rows) {
        const card = node("article", undefined, "activity");
        card.append(node("h3", title), node("span", names[item.state] || "状态待核对", "badge"));
        if (parts?.length > 1) card.append(passageSelect(parts, item, title));
        card.append(node("p", `${date(item.started_at)}${item.due_at ? " · 计划醒来 " + date(item.due_at) : ""}`, "muted"));
        if (type === "reading" && item.book_progress && !item.unavailable_reason) {
          const {completed, total} = item.book_progress;
          if (Number.isFinite(total) && total > 0) {
            card.append(node("p", `${Math.floor(completed * 100 / total)}% · 全书 ${completed} / ${total} 片段已读`, "muted"));
          }
          if (item.state === "planned" && state.config.reading_enabled) {
            card.append(node("p", state.next_reading_at
              ? "下次阅读时段 " + date(state.next_reading_at) : "等待日历中的阅读时段", "muted"));
          }
        }
        if (type === "sleep" && item.sleep) {
          const baseSleptSec = Math.max(0, Number(item.sleep.slept_seconds) || 0);
          let sleptMin = Math.round(baseSleptSec / 60);
          if (item.state === "active" && item.updated_at) {
            const updatedMs = Date.parse(item.updated_at);
            if (Number.isFinite(updatedMs)) {
              sleptMin = Math.max(0, Math.round((baseSleptSec + Math.max(0, (Date.now() - updatedMs) / 1000)) / 60));
            }
          }
          const targetMin = Math.max(0, Math.round(Number(item.sleep.target_minutes) || 0));
          const interruptions = Math.max(0, Math.round(Number(item.sleep.interruptions) || 0));
          const earlyInterruptions = Math.max(0, Math.round(Number(item.sleep.early_interruptions) || 0));
          const parts = [`实睡 ${formatSleepDuration(sleptMin)}`];
          if (targetMin > 0) parts[0] += ` / 目标 ${formatSleepDuration(targetMin)}`;
          parts.push(earlyInterruptions > 0
            ? `中断 ${interruptions} 次（早醒 ${earlyInterruptions} 次）`
            : `中断 ${interruptions} 次`);
          if (item.state === "paused" && item.sleep.wake_until) {
            parts.push(`清醒宽限至 ${formatClockTime(item.sleep.wake_until)}`);
          }
          card.append(node("p", parts.join(" · "), "muted sleep-card-metrics"));
        }
        if (type === "sleep" && item.checkpoint && ["paused", "cancelled", "completed"].includes(item.state)) {
          card.append(node("p", item.checkpoint, "muted sleep-card-checkpoint"));
        }
        if (item.unavailable_reason) card.append(node("p", "原文已不可用，停止后续阅读并隐藏读后感。", "prose"));
        else if (item.reflection) card.append(node("p", item.reflection, "prose"));
        if (item.task && item.task.state !== "succeeded") card.append(node("p", "阅读执行：" + (names[item.task.state] || "状态待核对"), "muted"));
        const actions = node("div", undefined, "actions");
        if (type === "reading" && ["planned", "paused"].includes(item.state) && !item.unavailable_reason && item.task?.state !== "unknown") actions.append(actionButton(item.state === "paused" ? "重新阅读" : "现在阅读", "read", item, true));
        if (type === "sleep" && item.state === "active") actions.append(actionButton("现在醒来", "wake", item));
        if (type === "sleep" && item.state === "completed" && item.current_context !== false) {
          const label = {
            active: "当天已有梦境正文",
            deleted: "当天的梦境已删除",
            disabled: "梦境生成已关闭",
            absent: "当天尚未记录梦境",
            attempted: "已触发，尚未写成。请核对执行记录。",
            unresolved: "书写中或结果待确认。请先核对执行记录。",
            retryable: "已触发但未写成。可从原记录手动重试。"
          }[item.dream_state];
          if (label) card.append(node("p", label, "muted"));
          if (!["active", "disabled", "unresolved"].includes(item.dream_state)) {
            const retry = item.dream_state === "retryable";
            actions.append(actionButton(retry ? "重试梦境" : "记录 / 重试梦境", "dream", item));
          }
        }
        if (["planned", "active", "paused"].includes(item.state)) actions.append(actionButton("取消", "cancel", item));
        if (type === "reading" && !item.unavailable_reason) actions.append(actionButton("撤回原文", "withdraw", item));
        if (type === "reading" && ["completed", "cancelled"].includes(item.state)) actions.append(actionButton("删除", "remove", item));
        card.append(actions); list.append(card);
      }
    }
  }
  const blockedRetries = new Set();
  function retryOptions(kind, day) {
    const receipts = dedupedReceipts();
    return receipts.map((item, index) => ({item, index})).filter(({item}) =>
      ["failed", "abandoned_unknown"].includes(item.state) && item.operation_id && item.retryable === true &&
      !blockedRetries.has(item.operation_id) &&
      (item.kind === kind || (!item.kind && kind === "diary")) &&
      (!day || item.local_date === day)
    );
  }
  function renderRetryOptions(select, matches, placeholder) {
    const previous = select.value;
    const options = matches.map(({item, index}) =>
      new Option((item.local_date ? item.local_date + " · " : "") + "书写记录 " + (index + 1), item.operation_id)
    );
    select.replaceChildren(new Option(placeholder, ""), ...options);
    select.value = matches.some(({item}) => item.operation_id === previous) ? previous : "";
  }
  function receiptBadgeTone(stateName) {
    if (["succeeded", "written", "completed", "complete"].includes(stateName)) return "ok";
    if (stateName === "failed") return "danger";
    if (["unknown", "uncertain", "abandoned_unknown"].includes(stateName)) return "warn";
    if (["accepted", "active"].includes(stateName)) return "accent";
    return "muted";
  }
  function renderReceipts(background = false) {
    const receipts = dedupedReceipts();
    const key = JSON.stringify({ receipts, blocked: [...blockedRetries].sort() });
    if (key === renderedKeys.receipts) return;
    renderedKeys.receipts = key;
    const list = $("receipt-list");
    applyEntranceClass(list, "receipt-list", receipts.length > 0, background);
    list.replaceChildren();
    if (!receipts.length) list.append(node("p", "暂无书写执行记录。", "empty"));
    receipts.forEach((item, index) => {
      const card = node("article", undefined, "activity receipt-card");
      const kindLabel = { diary: "日记", dream: "梦境" }[item.kind];
      const heading = kindLabel && item.local_date ? item.local_date + " · " + kindLabel : "书写记录 " + (index + 1);
      const head = node("div", undefined, "receipt-head");
      head.append(node("strong", heading));
      const badge = node("span", names[item.state] || "状态待核对", "badge");
      if (badge.dataset) badge.dataset.tone = receiptBadgeTone(item.state);
      head.append(badge);
      card.append(head);
      if (item.created_at) card.append(node("p", "触发时间：" + date(item.created_at), "muted receipt-time"));
      if (item.code) card.append(node("p", errors[item.code] || "本次书写未完成，请核对模型与执行权限后重试。", "muted"));
      const actions = node("div", undefined, "actions receipt-actions");
      if (item.kind === "diary" && item.retryable === true && item.operation_id && item.local_date && !blockedRetries.has(item.operation_id)) {
        const retryBtn = node("button", "重试生成", "secondary");
        retryBtn.type = "button";
        if (retryBtn.dataset) retryBtn.dataset.receiptRetry = "diary";
        retryBtn.addEventListener("click", () => send("diary", { local_date: item.local_date, retry_of: item.operation_id }));
        actions.append(retryBtn);
      }
      if (item.abandonable === true && item.operation_id) {
        const unlockBtn = node("button", "解锁此记录", "secondary");
        unlockBtn.type = "button";
        if (unlockBtn.dataset) unlockBtn.dataset.receiptAbandon = "true";
        unlockBtn.addEventListener("click", () => open("abandon_unknown_trigger", item));
        actions.append(unlockBtn);
      }
      if (item.kind === "dream" && item.retryable === true && item.operation_id && !blockedRetries.has(item.operation_id)) {
        const jumpBtn = node("button", "前往睡眠记录重试", "quiet");
        jumpBtn.type = "button";
        jumpBtn.addEventListener("click", () => switchTab("sleep"));
        actions.append(jumpBtn);
      }
      if (actions.children.length) card.append(actions);
      list.append(card);
    });
    // 行内按钮已直接覆盖全部可重试日记，隐藏底部重复表单避免界面冗余。
    const diaries = retryOptions("diary");
    renderRetryOptions($("retry-id"), diaries, "选择失败的日记");
    $("retry-form").hidden = true;
    if (!$("retry-id").value) {
      $("retry-date").value = "";
      $("retry-date").readOnly = false;
    }
    if (dialogAction === "dream" && $("editor").open) {
      renderRetryOptions($("dream-retry"), retryOptions("dream", dialogItem.dream_date), "首次记录 / 删除后重写");
    }
  }
  function renderSleepPlan() {
    const plan = state.sleep_schedule;
    if (!plan) {
      $("sleep-scope").textContent = "暂不可用"; $("sleep-executor").textContent = "—";
      $("sleep-next").textContent = "—"; $("sleep-active-wake").textContent = "—";
      $("sleep-pressure").textContent = "—"; $("sleep-debt").textContent = "—";
      $("sleep-workload").textContent = "—"; $("sleep-recommended").textContent = "—";
      setMeter("sleep-pressure-bar", 0); setMeter("sleep-workload-bar", 0);
      for (const id of ["sleep-pressure-card", "sleep-debt-card", "sleep-workload-card", "sleep-recommended-card", "sleep-active-wake-card"]) setTone(id, "");
      $("sleep-debt-hint").textContent = "累计睡眠缺口";
      renderSleepSummaryPills([]);
      return;
    }
    $("sleep-scope").textContent = plan.enabled ? "当前角色 · 各会话共享" : "未启用";
    const executorLabel = plan.executor_window?.label || "";
    const executorName = plan.executor_is_current
      ? "当前私聊窗口（本页）"
      : (executorLabel || "同一角色的其他私聊窗口");
    $("sleep-executor").textContent = !plan.enabled ? "未安排"
      : plan.executor_state !== "available" ? "暂无有效授权窗口"
        : executorName;
    $("sleep-next").textContent = plan.next_sleep_at
      ? `${date(plan.next_sleep_at)} · ${date(plan.next_wake_at)}` : "未安排";
    const isInterrupted = plan.sleep_state === "interrupted";
    const isSleeping = plan.sleep_state === "sleeping" || (!isInterrupted && Boolean(plan.active_wake_at));
    const pauseWakeUntil = plan.pause_wake_until || (isInterrupted ? plan.active_wake_at : null);
    if (isSleeping) {
      $("sleep-active-wake").textContent = plan.active_wake_at ? date(plan.active_wake_at) : "睡眠中";
      setTone("sleep-active-wake-card", "active");
    } else if (isInterrupted) {
      $("sleep-active-wake").textContent = pauseWakeUntil
        ? `睡眠中断 · 清醒宽限至 ${formatClockTime(pauseWakeUntil)}`
        : "睡眠中断 · 清醒宽限中";
      setTone("sleep-active-wake-card", "warn");
    } else {
      $("sleep-active-wake").textContent = "当前没有进行中的睡眠";
      setTone("sleep-active-wake-card", "");
    }
    const profile = plan.physiology || {};
    const pressure = profile.sleep_pressure == null ? null : Number(profile.sleep_pressure);
    const pressureTone = pressure == null ? "" : pressure >= 90 ? "danger" : pressure >= 75 ? "warn" : pressure >= 45 ? "accent" : "ok";
    $("sleep-pressure").textContent = pressure == null ? "暂无记录" : `${profile.sleep_pressure} / 100`;
    setTone("sleep-pressure-card", pressureTone);
    setMeter("sleep-pressure-bar", pressure ?? 0);
    const debt = Math.max(0, Math.round(Number(profile.sleep_debt_minutes) || 0));
    const debtTone = !profile.has_sleep_history ? "" : debt >= 240 ? "danger" : debt >= 90 ? "warn" : debt > 0 ? "accent" : "ok";
    $("sleep-debt").textContent = profile.has_sleep_history ? formatSleepDebt(debt) : "暂无记录";
    setTone("sleep-debt-card", debtTone);
    $("sleep-debt-hint").textContent = !profile.has_sleep_history ? "累计睡眠缺口"
      : isSleeping && debt > 0 ? "正在睡眠恢复中，醒来后结算最新欠睡"
      : isSleeping ? "正在睡眠中，醒来后更新恢复状态"
      : debt >= 240 ? "重度欠睡，建议尽早补足睡眠"
      : debt >= 90 ? "建议尽早补觉"
      : debt > 0 ? "轻度睡眠缺口"
      : "作息充足稳定";
    const workload = Math.round(profile.workload_score || 0);
    const workloadTone = workload >= 75 ? "warn" : workload >= 45 ? "accent" : "ok";
    $("sleep-workload").textContent = `${workload} / 100`;
    setTone("sleep-workload-card", workloadTone);
    setMeter("sleep-workload-bar", workload);
    const recommendedHours = plan.recommended_duration_minutes
      ? Math.round(plan.recommended_duration_minutes / 60 * 10) / 10 : null;
    $("sleep-recommended").textContent = recommendedHours != null ? `${recommendedHours} 小时` : "—";
    setTone("sleep-recommended-card", recommendedHours != null ? "accent" : "");
    const summaryPills = [];
    if (isSleeping) summaryPills.push(["睡眠中", "accent"]);
    else if (isInterrupted) summaryPills.push([pauseWakeUntil ? `睡眠中断 · 清醒宽限至 ${formatClockTime(pauseWakeUntil)}` : "睡眠中断", "warn"]);
    if (pressure != null) summaryPills.push([`压力 ${profile.sleep_pressure}/100`, pressureTone]);
    if (profile.has_sleep_history) summaryPills.push([`欠睡 ${debt >= 60 ? formatSleepDuration(debt) : `${debt} 分钟`}`, debtTone]);
    if (recommendedHours != null) summaryPills.push([`推荐 ${recommendedHours} 小时`, ""]);
    renderSleepSummaryPills(summaryPills);
  }
  function render(background = false) {
    $("role").textContent = roleName();
    $("participant").textContent = display().subject_name || display().target_label || state.window_label || "当前聊天对象";
    $("host-state").textContent = names[state.host_state] || "状态待核对";
    $("routine-state").textContent = state.config.enabled ? "已启用" : "未启用";
    const hostTone = state.host_state === "running" ? "ok" : state.host_state === "draining" ? "warn" : "muted";
    setTone("life-toolbar", hostTone);
    setTone("host-state-card", hostTone);
    setTone("routine-state-card", state.config.enabled ? "ok" : "muted");
    const nextText = [state.next_diary_at ? "下次日记：" + date(state.next_diary_at) : "", state.next_sleep_at ? "下次入睡：" + date(state.next_sleep_at) : ""].filter(Boolean).join(" · ");
    $("next-routines").textContent = nextText;
    $("next-routines").hidden = !nextText;
    renderSleepPlan();
    const effectiveTimezoneMode = () => state?.sleep_schedule?.timezone_mode ?? state?.config?.timezone_mode ?? "follow_user";
    if (!dirty) configFields.forEach(k => {
      const input = $(k);
      if (!input) return;
      if (booleanFields.includes(k)) { const next = Boolean(state.config[k]); if (input.checked !== next) input.checked = next; }
      else {
        const raw = k === "timezone_mode" ? effectiveTimezoneMode() : (state.config[k] ?? "");
        const next = String(raw);
        if (String(input.value ?? "") !== next) input.value = next;
      }
    });
    renderArchive(background); renderActivities(background); renderReceipts(background); controls(busy);
    if (state.failure_code) notice(errors[state.failure_code] || "生活日程已暂停，请检查执行权限与设置。", true);
  }
  async function load(preserveNotice = false, background = false, manual = false) {
    if (!bridge) return;
    if (manual && loading) return;
    const seq = ++loadSeq;
    loading = true;
    if (!background) setRefreshState(true);
    if (manual) notice("");
    try {
      const next = await api("GET", {
        ...(datePages[datePage] ? { before: datePages[datePage] } : {}),
        ...(activityCursor ? { after_activity: activityCursor } : {}),
        ...(readingCursor ? { after_reading: readingCursor } : { reading_page: readingPage }),
        ...(sleepCursor ? { after_sleep: sleepCursor } : {}),
      });
      if (seq !== loadSeq) return;
      state = next;
      readingPage = state.reading_shelf?.page || 1;
      if (!preserveNotice) notice(manual ? `刚刚已刷新 ${formatClock()}` : "");
      render(background);
      schedulePolling();
    } catch (error) {
      if (seq !== loadSeq) return;
      if (background && state) {
        // Keep all rendered lists intact on transient background poll failure; only surface a quiet notice.
        notice(`后台同步暂时失败，已保留当前记录：${error.message}`, true);
        schedulePolling();
        return;
      }
      state = selected = null;
      resetRenderKeys();
      clearTimeout(polling); polling = null;
      ["journal-list", "journal-detail", "reading-list", "sleep-list", "receipt-list", "retry-id", "dream-retry", "backfill-chips"].forEach(id => $(id).replaceChildren());
      $("retry-form").hidden = true;
      $("backfill-badge").hidden = true;
      $("backfill-badge").textContent = "";
      for (const id of ["role", "participant", "sleep-scope", "sleep-executor", "sleep-next", "sleep-active-wake", "sleep-pressure", "sleep-debt", "sleep-workload", "sleep-recommended"]) $(id).textContent = "—";
      $("next-routines").textContent = "";
      $("next-routines").hidden = true;
      setMeter("sleep-pressure-bar", 0); setMeter("sleep-workload-bar", 0);
      for (const id of ["sleep-pressure-card", "sleep-debt-card", "sleep-workload-card", "sleep-recommended-card", "sleep-active-wake-card"]) setTone(id, "");
      $("sleep-debt-hint").textContent = "累计睡眠缺口";
      renderSleepSummaryPills([]);
      /* 配置/状态没读到时给出明确状态，而不是一排“—”：用户能分清是
         「没有配置」还是「这次没读到」，也知道下一步点哪里。 */
      $("routine-state").textContent = "读取失败";
      $("host-state").textContent = "暂不可用";
      setTone("life-toolbar", "danger");
      setTone("host-state-card", "danger");
      setTone("routine-state-card", "danger");
      $("settings").open = true;
      $("editor").close();
      notice(`${error.message} 配置暂时无法读取或保存，请点「刷新记录」重试。`, true);
      controls(false);
    } finally {
      if (seq === loadSeq) {
        loading = false;
        setRefreshState(false);
      }
    }
  }
  async function openReadingSource() {
    if (!state || busy || openingReadingSource) return;
    openingReadingSource = true;
    try {
      const saved = await bridge?.addReadingSource?.(state.view_token, state.reading_shelf?.titles || []);
      if (saved == null && state) open("add_text");
      if (saved === true) {
        readingPage = 1;
        notice("操作已完成。");
        await load(true);
      }
      if (saved != null) $("add-text").focus?.({preventScroll: true});
    } finally {
      openingReadingSource = false;
    }
  }
  function syncBackfillSelection() {
    if (dialogAction !== "backfill" || !state) return;
    const chosen = String($("backfill-date").value || "").trim();
    const missing = missingDiaryDates();
    const matchedMissing = missing.find(item => item.local_date === chosen) || null;
    const receipt = diaryReceiptForDate(chosen);
    const hasRetryable = Boolean(
      (matchedMissing?.retryable && matchedMissing.operation_id) ||
      (receipt && ["failed", "abandoned_unknown"].includes(receipt.state) && receipt.retryable === true && receipt.operation_id && !blockedRetries.has(receipt.operation_id))
    );
    const hasAbandonable = Boolean(
      (matchedMissing?.abandonable && matchedMissing.operation_id) ||
      (receipt && receipt.abandonable === true && receipt.operation_id)
    );
    backfillRetryOf = hasRetryable ? (matchedMissing?.operation_id || receipt?.operation_id || "") : "";
    backfillAbandonItem = hasAbandonable ? {
      operation_id: matchedMissing?.operation_id || receipt?.operation_id,
      kind: "diary",
      local_date: chosen,
    } : null;

    const chips = $("backfill-chips");
    chips?.querySelectorAll?.("button")?.forEach?.(btn => {
      const selectedChip = btn.dataset?.backfillDate === chosen;
      btn.setAttribute("aria-pressed", String(selectedChip));
      btn.classList?.toggle?.("is-selected", selectedChip);
    });

    const note = $("backfill-match-note");
    const submit = $("dialog-submit");
    const secondary = $("dialog-secondary-submit");
    const errorBox = $("dialog-error");
    const today = todayLocalDate();
    const minDate = shiftIsoDate(today, -backfillMaxDays());
    const existingActive = (state.journals || []).some(j => j.kind === "diary" && j.state === "active" && j.local_date === chosen);
    if (!chosen) {
      errorBox.hidden = true;
      errorBox.textContent = "";
      note.hidden = true;
      note.textContent = "";
      submit.textContent = "开始补写日记";
      submit.disabled = busy;
      secondary.hidden = true;
      return;
    }
    if (!ISO_DATE_RE.test(chosen)) {
      errorBox.textContent = errors.journal_date_invalid;
      errorBox.hidden = false;
      note.hidden = true;
      note.textContent = "";
      submit.textContent = "日期格式有误";
      submit.disabled = true;
      secondary.hidden = true;
      return;
    }
    if (chosen > today) {
      errorBox.textContent = errors.journal_trigger_in_future;
      errorBox.hidden = false;
      note.hidden = true;
      note.textContent = "";
      submit.textContent = "日期超出范围";
      submit.disabled = true;
      secondary.hidden = true;
      return;
    }
    if (minDate && chosen < minDate) {
      errorBox.textContent = errors.journal_trigger_too_old;
      errorBox.hidden = false;
      note.hidden = true;
      note.textContent = "";
      submit.textContent = "日期超出范围";
      submit.disabled = true;
      secondary.hidden = true;
      return;
    }
    errorBox.hidden = true;
    errorBox.textContent = "";
    if (backfillAbandonItem) {
      note.textContent = `${chosen} 存在一条卡死的未知记录，解锁后会保留原模型计费回执并允许重新生成。`;
      note.hidden = false;
      submit.textContent = "需先解锁原记录";
      submit.disabled = true;
      secondary.textContent = "解锁并补写";
      secondary.hidden = false;
      secondary.disabled = busy;
    } else if (backfillRetryOf) {
      note.textContent = `${chosen} 存在待重试的执行记录，提交时将自动关联该记录重新生成。`;
      note.hidden = false;
      submit.textContent = "重试补写日记";
      submit.disabled = busy;
      secondary.hidden = true;
    } else if (existingActive) {
      note.textContent = `${chosen} 已有日记正文，系统会自动跳过不会覆盖原有内容。`;
      note.hidden = false;
      submit.textContent = "确认补写";
      submit.disabled = busy;
      secondary.hidden = true;
    } else {
      note.textContent = `将基于 ${chosen} 当天留存的对话、阅读、睡眠与日程素材独立补写日记。`;
      note.hidden = false;
      submit.textContent = "开始补写日记";
      submit.disabled = busy;
      secondary.hidden = true;
    }
  }
  function open(action, item = null) {
    dialogAction = action; dialogItem = item;
    backfillRetryOf = ""; backfillAbandonItem = null;
    const titles = {
      add_text: "添加阅读原文", sleep: "开始睡眠", edit: "更正正文", restore: "主动恢复正文",
      delete: "删除这篇书写", cancel: "取消活动", withdraw: "撤回阅读原文", remove: "删除阅读记录",
      wake: "结束这段睡眠", dream: "记录或重试梦境", realign_journal_dependencies: "重新对齐依赖版本",
      abandon_unknown_trigger: "解锁卡死的执行记录", backfill: "补写往日日记",
    };
    $("dialog-title").textContent = titles[action] || "确认操作";
    const maxDays = backfillMaxDays();
    $("dialog-description").textContent = action === "edit" ? journalEditImpactDescription(item)
      : ({
        withdraw: "整份原文及其所有片段将停止使用，依赖它的私人书写也将隐藏。",
        remove: "这条阅读记录会从书架移除；原文与依赖它的私人书写也将停止使用，删除后无法恢复。",
        delete: "删除后自动书写不会覆盖此记录，恢复需要主动填写正文。",
        wake: "确认醒来后，会独立记录这段睡眠的梦境。",
        add_text: "保存完整原文，较长资料会拆为连续阅读片段。收存不会标记已读。",
        realign_journal_dependencies: "确认后恢复这篇记录的正文，并清除旧索引。后续引用它的记录可能需要逐篇对齐。",
        abandon_unknown_trigger: `将 ${item?.local_date ? item.local_date + " " : ""}这条结果未知的执行记录标记为「已放弃待重试」。该操作会完整保留原模型计费与审计回执，并解锁该日期以便重新生成。`,
        backfill: `将按所选日期当天的对话、阅读、睡眠与日程素材独立补写，不会混入今天的内容；已有正文的日期会自动跳过（支持最近 ${maxDays} 天）。`,
      }[action] || "确认当前记录后保存。");
    $("backfill-field").hidden = action !== "backfill";
    $("title-field").hidden = action !== "add_text";
    $("body-field").hidden = !["add_text", "edit", "restore"].includes(action);
    $("glow-field").hidden = !["edit", "restore"].includes(action) || item?.kind !== "dream";
    $("minutes-field").hidden = action !== "sleep"; $("retry-field").hidden = action !== "dream";
    $("text-title").value = ""; $("text-body").value = item?.body || ""; $("text-glow").value = item?.afterglow || ""; $("dream-retry").value = "";
    const submitBtn = $("dialog-submit");
    const secondaryBtn = $("dialog-secondary-submit");
    submitBtn.textContent = action === "abandon_unknown_trigger" ? "仅解锁此记录" : "确认";
    submitBtn.disabled = busy;
    secondaryBtn.hidden = true;
    secondaryBtn.textContent = "";
    if (action === "abandon_unknown_trigger" && item?.kind === "diary" && item?.local_date && state?.config?.enabled && state?.host_state === "running") {
      secondaryBtn.textContent = "解锁并重试";
      secondaryBtn.hidden = false;
      secondaryBtn.disabled = busy;
    }
    if (action === "backfill") {
      const today = todayLocalDate();
      const minDate = shiftIsoDate(today, -maxDays);
      const dateInput = $("backfill-date");
      dateInput.min = minDate;
      dateInput.max = today;
      const missing = missingDiaryDates();
      const chipsHost = $("backfill-chips");
      chipsHost.replaceChildren();
      $("backfill-chips-wrap").hidden = missing.length === 0;
      for (const entry of missing) {
        const chip = node("button", `${shortDayLabel(entry.local_date, today)} · ${missingEntryStatusText(entry)}`, "backfill-chip");
        chip.type = "button";
        if (chip.dataset) {
          chip.dataset.backfillDate = entry.local_date;
          chip.dataset.tone = entry.abandonable ? "danger" : entry.retryable ? "warn" : "";
        }
        chip.addEventListener("click", () => {
          $("backfill-date").value = entry.local_date;
          $("dialog-error").hidden = true;
          syncBackfillSelection();
        });
        chipsHost.append(chip);
      }
      const preferred = missing.find(e => e.retryable || e.state === "absent") || missing[0];
      dateInput.value = preferred?.local_date || shiftIsoDate(today, -1);
      syncBackfillSelection();
    }
    if (action === "dream") {
      const matches = retryOptions("dream", item.dream_date);
      renderRetryOptions($("dream-retry"), matches, "首次记录 / 删除后重写");
      if (item.dream_state === "retryable" && matches.length === 1) {
        $("dream-retry").value = matches[0].item.operation_id;
      }
    }
    $("text-title").required = action === "add_text"; $("text-body").required = action === "add_text" || (["edit", "restore"].includes(action) && item?.kind !== "dream");
    $("backfill-date").required = action === "backfill";
    $("editor-form").noValidate = action === "backfill";
    $("minutes").value = state.config.sleep_minutes; $("dialog-error").hidden = true;
    if (action === "backfill") syncBackfillSelection();
    const triggerEl = document.activeElement;
    const triggerRect = triggerEl && typeof triggerEl.getBoundingClientRect === "function" ? triggerEl.getBoundingClientRect() : null;
    lastDialogAnchorTop = triggerRect && Number.isFinite(triggerRect.top) ? Math.max(0, triggerRect.top + (Number.isFinite(window.scrollY) ? window.scrollY : 0)) : null;
    const dlg = $("editor");
    dlg.showModal();
    positionEditorDialog({ scrollIfNeeded: true });
    window.requestAnimationFrame?.(() => positionEditorDialog({ scrollIfNeeded: true }));
    bridge?.requestHostViewport?.();
  }
  let lastDialogAnchorTop = null;
  function positionEditorDialog({ scrollIfNeeded = false } = {}) {
    const dlg = $("editor");
    if (!dlg || !dlg.open) return;
    const root = document.documentElement;
    const embedded = root?.dataset?.embedded === "true";
    if (!embedded) {
      dlg.classList?.remove?.("is-positioned");
      dlg.style?.removeProperty?.("--dialog-top");
      return;
    }
    const iframeH = Math.max(
      Number(root?.clientHeight) || 0,
      Number(document.body?.scrollHeight) || 0,
      Number(window.innerHeight) || 0,
      480
    );
    const vp = bridge?.getHostViewport?.() || null;
    const pad = 16;
    if (vp && Number.isFinite(vp.viewportHeight) && vp.viewportHeight > 0) {
      const vh = Math.max(240, Math.round(vp.viewportHeight));
      root?.style?.setProperty?.("--host-vh", `${vh}px`);
      const maxDlgH = Math.max(200, vh - pad * 2);
      const measuredH = Math.round(dlg.getBoundingClientRect?.().height || dlg.offsetHeight || 420);
      const dlgH = Math.min(Math.max(160, measuredH), maxDlgH);
      const targetVpTop = Math.max(pad, Math.round((vh - dlgH) / 2));
      const rawTop = targetVpTop - (Number.isFinite(vp.iframeTop) ? vp.iframeTop : 0);
      const maxTop = Math.max(pad, Math.round(iframeH - dlgH - pad));
      const clampedTop = Math.max(pad, Math.min(maxTop, Math.round(rawTop)));
      dlg.style?.setProperty?.("--dialog-top", `${clampedTop}px`);
      dlg.classList?.add?.("is-positioned");
      if (scrollIfNeeded) {
        const resultingVpTop = (Number.isFinite(vp.iframeTop) ? vp.iframeTop : 0) + clampedTop;
        const resultingVpBottom = resultingVpTop + dlgH;
        if (resultingVpTop < pad - 2 || resultingVpBottom > vh - pad + 2) {
          bridge?.scrollHostToOffset?.(clampedTop, dlgH, true);
        }
      }
      return;
    }
    const fallbackVh = Math.min(iframeH, 760);
    const measuredH = Math.round(dlg.getBoundingClientRect?.().height || dlg.offsetHeight || 420);
    const dlgH = Math.min(Math.max(160, measuredH), Math.max(200, fallbackVh - pad * 2));
    const maxTop = Math.max(pad, Math.round(iframeH - dlgH - pad));
    const preferredTop = Number.isFinite(lastDialogAnchorTop)
      ? Math.round(lastDialogAnchorTop - dlgH * 0.35)
      : pad;
    const clampedTop = Math.max(pad, Math.min(maxTop, preferredTop));
    dlg.style?.setProperty?.("--dialog-top", `${clampedTop}px`);
    dlg.classList?.add?.("is-positioned");
    if (scrollIfNeeded) {
      bridge?.scrollHostToOffset?.(clampedTop, dlgH, true);
    }
  }
  document.addEventListener?.("companion-viewport-change", () => {
    if ($("editor")?.open) positionEditorDialog({ scrollIfNeeded: false });
  });
  $("sleep-overview")?.addEventListener?.("toggle", () => {
    if (!settingSleepOverview) sleepOverviewUserToggled = true;
  });
  document.querySelectorAll("[data-tab]").forEach(b => b.addEventListener("click", () => {
    switchTab(b.dataset.tab);
  }));
  $("config-form").addEventListener("input", () => { dirty = true; });
  $("config-form").addEventListener("submit", e => {
    e.preventDefault();
    /* 状态没读到时 state 仍是 null：这里以前会直接读 state.edit_token 抛错，
       表单看起来“点了没反应”。先把原因说清楚，再让用户刷新。 */
    if (!state) { $("settings").open = true; notice("配置尚未读取成功，请先点「刷新记录」重试后再保存。", true); return; }
    try {
      const changes = {};
      const currentTzMode = state?.sleep_schedule?.timezone_mode ?? state?.config?.timezone_mode ?? "follow_user";
      configFields.forEach(k => {
        const el = $(k);
        if (!el) return;
        if (k === "timezone_mode" && el.value === currentTzMode) return;
        changes[k] = booleanFields.includes(k) ? el.checked : ["sleep_minutes", "sleep_variation_minutes", "sleep_window_minutes"].includes(k) ? Number(el.value) : el.value;
      });
      send("configure", { changes, edit_token: state.edit_token });
    } catch (error) { notice(error?.message || "保存失败，请刷新后重试。", true); }
  });
  $("backfill-date").addEventListener("change", () => {
    $("dialog-error").hidden = true;
    syncBackfillSelection();
  });
  $("backfill-date").addEventListener("input", () => {
    $("dialog-error").hidden = true;
    syncBackfillSelection();
  });
  $("dialog-secondary-submit").addEventListener("click", () => {
    if (dialogAction === "abandon_unknown_trigger" && dialogItem?.operation_id) {
      void abandonAndRetryDiary(dialogItem);
    } else if (dialogAction === "backfill" && backfillAbandonItem?.operation_id) {
      void abandonAndRetryDiary(backfillAbandonItem);
    }
  });
  $("editor-form").addEventListener("submit", e => {
    e.preventDefault(); const args = {};
    if (dialogAction === "abandon_unknown_trigger") {
      if (!dialogItem?.operation_id) return;
      send("abandon_unknown_trigger", abandonPayload(dialogItem));
      return;
    }
    if (dialogAction === "backfill") {
      const chosen = String($("backfill-date").value || "").trim();
      const today = todayLocalDate();
      const minDate = shiftIsoDate(today, -backfillMaxDays());
      if (!ISO_DATE_RE.test(chosen)) {
        $("dialog-error").textContent = errors.journal_date_invalid;
        $("dialog-error").hidden = false;
        return;
      }
      if (chosen > today) {
        $("dialog-error").textContent = errors.journal_trigger_in_future;
        $("dialog-error").hidden = false;
        return;
      }
      if (minDate && chosen < minDate) {
        $("dialog-error").textContent = errors.journal_trigger_too_old;
        $("dialog-error").hidden = false;
        return;
      }
      if (backfillAbandonItem) {
        $("dialog-error").textContent = "该日期存在卡死的未知记录，请点击「解锁并补写」以先解锁原记录。";
        $("dialog-error").hidden = false;
        return;
      }
      args.local_date = chosen;
      if (backfillRetryOf) args.retry_of = backfillRetryOf;
      send("diary", args);
      return;
    }
    if (dialogAction === "add_text") { args.title = $("text-title").value; args.text = $("text-body").value; }
    if (["edit", "restore"].includes(dialogAction)) { args.body = $("text-body").value; args.afterglow = dialogItem.kind === "dream" ? $("text-glow").value : ""; }
    if (dialogAction === "sleep") args.minutes = Number($("minutes").value);
    if (dialogAction === "dream" && $("dream-retry").value.trim()) args.retry_of = $("dream-retry").value.trim();
    if (dialogAction === "realign_journal_dependencies") args.dependency_token = dialogItem.unavailable_details.realign_token;
    send(dialogAction, args, dialogItem);
  });
  $("retry-id").addEventListener("change", () => {
    const chosen = retryOptions("diary").find(({item}) => item.operation_id === $("retry-id").value);
    $("retry-date").value = chosen?.item.local_date || "";
    $("retry-date").readOnly = Boolean(chosen?.item.local_date);
  });
  $("retry-form").addEventListener("submit", e => { e.preventDefault(); send("diary", { local_date: $("retry-date").value, retry_of: $("retry-id").value.trim() }); });
  $("close-dialog").addEventListener("click", () => $("editor").close());
  $("refresh").addEventListener("click", () => load(false, false, true));
  async function hostControl(action) {
    if (busy || !bridge) return;
    controls(true); notice(action === "start" ? "正在载入当前角色并启动…" : "正在停止运行…");
    const call = async name => unwrap(await bridge.apiPost("staging/" + name, {}));
    try {
      if (action === "start") {
        const status = unwrap(await bridge.apiGet("staging/status", {}));
        if (!status.runtime_open) { await call("probe"); await call("initialize"); }
      }
      await call(action); await load();
    } catch (error) { notice(localizedError(error).message, true); } finally { controls(false); }
  }
  $("start-host").addEventListener("click", () => hostControl("start"));
  $("stop-host").addEventListener("click", () => hostControl("stop"));
  $("add-text").addEventListener("click", openReadingSource);
  $("shelf-prev").addEventListener("click", () => { readingPage = state.reading_shelf.page - 1; load(); });
  $("shelf-next").addEventListener("click", () => { readingPage = state.reading_shelf.page + 1; load(); });
  $("start-sleep").addEventListener("click", () => open("sleep"));
  $("backfill-diary").addEventListener("click", () => { if (state) open("backfill"); });
  $("write-diary").addEventListener("click", () => send("diary"));
  $("older").addEventListener("click", () => { datePages[++datePage] = state.next_date; load(); });
  $("newer").addEventListener("click", () => { datePage--; load(); });
  $("more-activities").addEventListener("click", () => {
    if (tab === "reading" && "next_reading_activity" in state) readingCursor = state.next_reading_activity;
    else if (tab === "sleep" && "next_sleep_activity" in state) sleepCursor = state.next_sleep_activity;
    else activityCursor = state.next_activity;
    load();
  });
  $("first-activities").addEventListener("click", () => {
    if (tab === "reading" && "next_reading_activity" in (state || {})) readingCursor = null;
    else if (tab === "sleep" && "next_sleep_activity" in (state || {})) sleepCursor = null;
    else activityCursor = null;
    load();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) { clearTimeout(polling); polling = null; return; }
    if (bridge && !busy) load(true, true);
  });
  const VALID_TABS = ["archive", "reading", "sleep", "receipts"];
  function applyInitialTab(candidate) {
    if (VALID_TABS.includes(candidate)) {
      if (candidate !== tab) switchTab(candidate);
      else syncSleepOverviewForTab(candidate);
    } else {
      syncSleepOverviewForTab(tab);
    }
  }
  document.addEventListener("companion-mappings-change", () => { if (bridge && !busy) void load(true, true); });
  document.addEventListener("companion-context-change", event => {
    syncEmbeddedMode();
    if (event?.detail?.tab) {
      sleepOverviewUserToggled = false;
      applyInitialTab(event.detail.tab);
    }
  });
  (async () => {
    try {
      await window.AstrBotPluginPage.ready();
      bridge = window.AstrBotPluginPage;
      syncEmbeddedMode();
      applyInitialTab(bridge?.getContext?.()?.tab);
      await load();
    } catch (_) { notice("无法连接管理界面，请从 AstrBot 插件页面重新打开。", true); }
  })();
})();
