/* 资料与维护 → 设置层管理（覆盖全部 5 类 ConfigLayer：全局/角色/关系/会话/独立作用域）。
 * 提供健康巡检、差异预览、一键清理空壳层、带 JSON 撤销快照的安全删除。
 * 只清理配置覆盖行，绝不触碰聊天记录、记忆、日记或相册。 */
"use strict";
window.CompanionLayersPage = (() => {
  const LAYER_META = Object.freeze({
    installation: { label: "全局默认", tone: "ok", order: 0 },
    role: { label: "角色默认", tone: "accent", order: 1 },
    relationship: { label: "关系层", tone: "info", order: 2 },
    window: { label: "会话覆盖", tone: "warn", order: 3 },
    scope: { label: "独立作用域", tone: "muted", order: 4 },
  });
  const STATUS_META = Object.freeze({
    active: { label: "生效中", tone: "ok" },
    orphaned: { label: "已解绑孤儿", tone: "warn" },
    empty_ghost: { label: "空壳", tone: "muted" },
    legacy_duplicate: { label: "重复旧层", tone: "warn" },
    ignored_legacy: { label: "已失效旧覆盖", tone: "warn" },
  });
  const FALLBACK_SOURCE_LABEL = Object.freeze({
    installation: "全局默认",
    role: "角色默认",
    relationship: "关系层",
    default: "系统默认",
    none: "无上级（移除该项）",
  });

  const esc = v => String(v ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  const formatVal = v => {
    if (v === null || v === undefined) return "—";
    if (typeof v === "boolean") return v ? "开启" : "关闭";
    if (typeof v === "string") return v.length > 80 ? v.slice(0, 80) + "…" : (v || "（空）");
    try {
      const text = JSON.stringify(v);
      return text.length > 80 ? text.slice(0, 80) + "…" : text;
    } catch {
      return String(v);
    }
  };

  const formatTime = iso => {
    if (!iso) return "—";
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString();
  };

  const downloadJson = (filename, data) => {
    if (typeof document === "undefined" || typeof Blob === "undefined" || typeof URL === "undefined") return false;
    try {
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
      const href = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = href;
      a.download = filename;
      document.body?.appendChild?.(a);
      a.click?.();
      a.remove?.();
      setTimeout(() => URL.revokeObjectURL?.(href), 2000);
      return true;
    } catch {
      return false;
    }
  };

  let root = null;
  let mountGen = 0;
  let ticket = 0;
  const state = {
    loading: false,
    busy: false,
    error: "",
    notice: "",
    noticeTone: "ok",
    summary: null,
    layers: [],
    filter: "all",
    query: "",
    diffKey: "",
    diffLoading: false,
    diffData: null,
    diffError: "",
    confirmKey: "",
    exportSnapshot: true,
    lastSnapshot: null,
  };

  const product = () => window.CompanionProduct;
  const req = (method, route, payload) => {
    const p = product();
    if (typeof p?.request === "function") return p.request(method, route, payload);
    const bridge = p?.bridgeNow?.() || window.AstrBotPluginPage;
    if (!bridge) return Promise.reject(new Error("bridge_unavailable"));
    return method === "GET" ? bridge.apiGet(route, payload) : bridge.apiPost(route, payload);
  };

  const newOpKey = () => (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `layer-${Date.now()}-${Math.random().toString(16).slice(2)}`);

  function filteredLayers() {
    const q = state.query.trim().toLowerCase();
    return state.layers.filter(item => {
      if (state.filter === "active" && item.status !== "active") return false;
      if (state.filter === "issues" && !["orphaned", "legacy_duplicate", "ignored_legacy"].includes(item.status)) return false;
      if (state.filter === "ghosts" && item.status !== "empty_ghost") return false;
      if (!q) return true;
      const hay = [
        item.display_name, item.role_name, item.role_id, item.native_scope_id,
        item.layer, item.scope_kind, ...(item.groups || []),
      ].filter(Boolean).join(" ").toLowerCase();
      return hay.includes(q);
    });
  }

  function groupLayers(items) {
    const globals = [];
    const byRole = new Map();
    const scopes = [];
    for (const item of items) {
      if (item.layer === "installation") globals.push(item);
      else if (item.layer === "scope" || !item.role_id) scopes.push(item);
      else {
        const key = item.role_id;
        if (!byRole.has(key)) byRole.set(key, { roleId: key, roleName: item.role_name || key, items: [] });
        byRole.get(key).items.push(item);
      }
    }
    const groups = [];
    if (globals.length) groups.push({ id: "__global__", title: "全局安装层", subtitle: "所有角色与会话的最终回退基准", items: globals });
    for (const group of byRole.values()) {
      group.items.sort((a, b) => (LAYER_META[a.layer]?.order ?? 9) - (LAYER_META[b.layer]?.order ?? 9));
      groups.push({
        id: `role:${group.roleId}`,
        title: group.roleName !== group.roleId ? `${group.roleName}（${group.roleId}）` : group.roleId,
        subtitle: `${group.items.length} 个设置层`,
        items: group.items,
      });
    }
    if (scopes.length) groups.push({ id: "__scope__", title: "独立作用域层", subtitle: "不归属单一角色的会话级配置", items: scopes });
    return groups;
  }

  function diffPanelMarkup(item) {
    if (state.diffKey !== item.target_key) return "";
    if (state.diffLoading) {
      return '<div class="layers-diff-panel" role="status">正在读取该层的显式覆盖与回退值…</div>';
    }
    if (state.diffError) {
      return `<div class="layers-diff-panel is-error" role="alert">${esc(state.diffError)}</div>`;
    }
    const fields = state.diffData?.fields || [];
    if (!fields.length) {
      return '<div class="layers-diff-panel">该设置层目前没有任何显式覆盖字段（空壳层），删除后不会改变任何生效值。</div>';
    }
    return `<div class="layers-diff-panel" data-layers-diff-panel="${esc(item.target_key)}">
      <div class="layers-diff-head">
        <strong>显式覆盖明细（${fields.length} 项）</strong>
        <button type="button" class="button small" data-layers-close-diff>收起明细</button>
      </div>
      <div class="layers-diff-table-wrap">
        <table class="layers-diff-table">
          <thead><tr><th>配置分组与字段</th><th>本层覆盖值</th><th>删除后恢复为</th></tr></thead>
          <tbody>${fields.map(f => `<tr>
            <td data-label="配置分组与字段"><code>${esc(f.field_id)}</code>${f.registered ? "" : ' <span class="layers-pill is-muted">历史字段</span>'}${f.status === "ignored_legacy" ? ` <span class="layers-pill is-warn" title="${esc(f.status_reason || "该旧配置已被上级覆盖")}">已被上级覆盖</span>` : ""}</td>
            <td data-label="本层覆盖值"><span class="layers-val is-current">${esc(formatVal(f.value))}</span></td>
            <td data-label="删除后恢复为"><span class="layers-val is-fallback">${esc(formatVal(f.fallback_value))}</span><small>${esc(FALLBACK_SOURCE_LABEL[f.fallback_source] || f.fallback_source)}</small></td>
          </tr>`).join("")}</tbody>
        </table>
      </div>
    </div>`;
  }

  function layerRowMarkup(item) {
    const lmeta = LAYER_META[item.layer] || { label: item.layer, tone: "muted" };
    const smeta = STATUS_META[item.status] || { label: item.status, tone: "muted" };
    const open = state.diffKey === item.target_key;
    const isChild = item.layer === "window" || item.layer === "relationship";
    const groupChips = (item.groups || []).slice(0, 4).map(g => `<span class="layers-group-chip">${esc(g)}</span>`).join("")
      + ((item.groups || []).length > 4 ? `<span class="layers-group-chip">+${item.groups.length - 4}</span>` : "");
    return `<li class="layers-row${isChild ? " is-child" : ""}${open ? " is-open" : ""}" data-layer-key="${esc(item.target_key)}">
      <div class="layers-row-main">
        <div class="layers-row-title">
          <span class="layers-pill is-${esc(lmeta.tone)}">${esc(lmeta.label)}</span>
          <strong>${esc(item.display_name)}</strong>
          <span class="layers-pill is-${esc(smeta.tone)}" title="${esc(item.status_reason || "")}">${esc(smeta.label)}</span>
          ${item.protected ? '<span class="layers-pill is-lock">受保护</span>' : ""}
        </div>
        <div class="layers-row-meta">
          <span>${item.field_count} 项显式覆盖</span>
          <span aria-hidden="true">·</span>
          <span>修订 v${esc(item.revision)}</span>
          <span aria-hidden="true">·</span>
          <span>更新于 ${esc(formatTime(item.updated_at))}</span>
        </div>
        ${item.status !== "active" && item.status_reason ? `<p class="layers-row-reason">${esc(item.status_reason)}</p>` : ""}
        ${groupChips ? `<div class="layers-group-chips">${groupChips}</div>` : ""}
      </div>
      <div class="layers-row-actions">
        <button type="button" class="button small" data-layers-diff="${esc(item.target_key)}" aria-expanded="${open ? "true" : "false"}" ${state.busy ? "disabled" : ""}>${open ? "收起差异" : "查看差异"}</button>
        ${item.protected
          ? '<span class="layers-protected-note">系统基准层</span>'
          : `<button type="button" class="button small danger" data-layers-delete-ask="${esc(item.target_key)}" ${state.busy ? "disabled" : ""}>删除此层</button>`}
      </div>
      ${diffPanelMarkup(item)}
    </li>`;
  }

  function confirmModalMarkup() {
    if (!state.confirmKey) return "";
    const item = state.layers.find(entry => entry.target_key === state.confirmKey);
    if (!item) return "";
    return `<div class="layers-modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="layersDeleteTitle" data-layers-modal>
      <div class="layers-modal">
        <header class="layers-modal-head">
          <h4 id="layersDeleteTitle">确认删除设置层？</h4>
          <button type="button" class="layers-modal-close" data-layers-delete-cancel aria-label="取消删除">×</button>
        </header>
        <div class="layers-modal-body">
          <p class="layers-modal-target"><strong>${esc(item.display_name)}</strong>（${esc(LAYER_META[item.layer]?.label || item.layer)} · ${item.field_count} 项显式覆盖）</p>
          <p class="layers-modal-safe">只删除此层设置并恢复继承上级，绝不删除任何聊天记录、记忆、日记或相册。</p>
          <label class="layers-modal-check">
            <input type="checkbox" data-layers-export-toggle ${state.exportSnapshot ? "checked" : ""}>
            <span>删除时自动下载 JSON 撤销快照（推荐）</span>
          </label>
        </div>
        <footer class="layers-modal-foot">
          <button type="button" class="button small" data-layers-delete-cancel ${state.busy ? "disabled" : ""}>取消</button>
          <button type="button" class="button small danger" data-layers-delete-confirm="${esc(item.target_key)}" ${state.busy ? "disabled" : ""}>${state.busy ? "正在删除…" : "确认删除并恢复继承"}</button>
        </footer>
      </div>
    </div>`;
  }

  function render() {
    if (!root || !root.isConnected) return;
    const sum = state.summary || { total: 0, active: 0, orphaned: 0, empty_ghost: 0, legacy_duplicate: 0, ignored_legacy: 0 };
    const issueCount = (sum.orphaned || 0) + (sum.legacy_duplicate || 0) + (sum.ignored_legacy || 0);
    const ghostCount = sum.empty_ghost || 0;
    const items = filteredLayers();
    const groups = groupLayers(items);
    const filters = [
      ["all", `全部 (${sum.total || 0})`],
      ["active", `生效中 (${sum.active || 0})`],
      ["issues", `异常与旧层 (${issueCount})`],
      ["ghosts", `空壳层 (${ghostCount})`],
    ];
    root.innerHTML = `<div class="layers-page">
      <div class="layers-banner">
        <div class="layers-banner-copy">
          <h4>三层配置继承：全局安装默认 → 角色默认 → 关系 / 会话专属覆盖</h4>
          <p>越靠后的层优先级越高。删除不需要的会话覆盖层或历史孤儿层后，对应设置会自动恢复继承上级；<strong>只删除此层设置，绝不删除任何聊天记录、记忆、日记或相册。</strong></p>
        </div>
        <div class="layers-banner-actions">
          ${ghostCount > 0 ? `<button type="button" class="button small primary" data-layers-purge-ghosts ${state.busy || state.loading ? "disabled" : ""}>一键清理 ${ghostCount} 个空壳层</button>` : ""}
          <button type="button" class="button small" data-layers-refresh ${state.loading || state.busy ? "disabled" : ""}>${state.loading ? "读取中…" : "刷新"}</button>
        </div>
      </div>

      <div class="layers-kpis">
        <div class="layers-kpi"><b>${sum.total || 0}</b><span>全部设置层</span></div>
        <div class="layers-kpi is-ok"><b>${sum.active || 0}</b><span>生效中</span></div>
        <div class="layers-kpi${issueCount ? " is-warn" : ""}"><b>${issueCount}</b><span>异常 / 旧层</span></div>
        <div class="layers-kpi"><b>${ghostCount}</b><span>空壳层（0 项）</span></div>
      </div>

      ${state.error ? `<div class="layers-notice is-error" role="alert">${esc(state.error)}</div>` : ""}
      ${state.notice ? `<div class="layers-notice is-${esc(state.noticeTone)}" role="status">
        <span>${esc(state.notice)}</span>
        ${state.lastSnapshot ? '<button type="button" class="button small" data-layers-redownload>重新下载撤销快照</button>' : ""}
      </div>` : ""}

      <div class="layers-toolbar">
        <div class="layers-filters" role="group" aria-label="按健康状态筛选">${filters.map(([id, label]) =>
          `<button type="button" class="layers-filter-btn${state.filter === id ? " is-active" : ""}" data-layers-filter="${id}" aria-pressed="${state.filter === id ? "true" : "false"}">${esc(label)}</button>`
        ).join("")}</div>
        <label class="layers-search"><span class="sr-only">搜索设置层</span><input type="search" data-layers-search value="${esc(state.query)}" placeholder="搜索角色、会话号或配置分区…"></label>
      </div>

      ${state.loading && !state.layers.length
        ? '<p class="layers-empty">正在扫描全部设置层…</p>'
        : !groups.length
          ? '<p class="layers-empty">当前筛选条件下没有匹配的设置层。</p>'
          : `<div class="layers-groups">${groups.map(group => `<section class="layers-group" data-layers-group="${esc(group.id)}">
              <header class="layers-group-head"><h5>${esc(group.title)}</h5><span>${esc(group.subtitle)}</span></header>
              <ul class="layers-list">${group.items.map(layerRowMarkup).join("")}</ul>
            </section>`).join("")}</div>`}
      ${confirmModalMarkup()}
    </div>`;
  }

  async function refresh() {
    const my = ++ticket;
    state.loading = true;
    state.error = "";
    render();
    try {
      const data = await req("GET", "config/layers");
      if (my !== ticket) return;
      state.summary = data?.summary || null;
      state.layers = Array.isArray(data?.layers) ? data.layers : [];
      if (state.diffKey && !state.layers.some(i => i.target_key === state.diffKey)) {
        state.diffKey = "";
        state.diffData = null;
      }
      if (state.confirmKey && !state.layers.some(i => i.target_key === state.confirmKey)) {
        state.confirmKey = "";
      }
    } catch (err) {
      if (my !== ticket) return;
      state.error = err?.reason || err?.message || "无法读取设置层列表，请确认插件已启动。";
    } finally {
      if (my === ticket) {
        state.loading = false;
        render();
      }
    }
  }

  async function toggleDiff(targetKey) {
    if (state.diffKey === targetKey) {
      state.diffKey = "";
      state.diffData = null;
      state.diffError = "";
      render();
      return;
    }
    const my = ticket;
    state.diffKey = targetKey;
    state.diffLoading = true;
    state.diffData = null;
    state.diffError = "";
    render();
    try {
      const data = await req("GET", "config/layers/diff", { target_key: targetKey });
      if (my !== ticket || state.diffKey !== targetKey) return;
      state.diffData = data;
    } catch (err) {
      if (my !== ticket || state.diffKey !== targetKey) return;
      state.diffError = err?.reason || err?.message || "无法读取该层覆盖明细。";
    } finally {
      if (my === ticket && state.diffKey === targetKey) {
        state.diffLoading = false;
        render();
      }
    }
  }

  async function confirmDelete(targetKey) {
    const item = state.layers.find(entry => entry.target_key === targetKey);
    if (!item || item.protected || state.busy) return;
    const gen = mountGen;
    state.busy = true;
    state.error = "";
    render();
    try {
      const result = await req("POST", "config/layers/delete", {
        target_key: targetKey,
        expected_revision: item.revision,
        operation_key: newOpKey(),
        export_snapshot: state.exportSnapshot,
      });
      if (gen !== mountGen) return;
      state.confirmKey = "";
      restoreModalFocus();
      if (state.diffKey === targetKey) {
        state.diffKey = "";
        state.diffData = null;
      }
      if (result?.snapshot) {
        state.lastSnapshot = {
          filename: `companion-layer-backup-${item.layer}-${targetKey.slice(0, 8)}.json`,
          data: result.snapshot,
        };
        if (state.exportSnapshot) downloadJson(state.lastSnapshot.filename, state.lastSnapshot.data);
      } else {
        state.lastSnapshot = null;
      }
      state.noticeTone = "ok";
      state.notice = `已删除「${item.display_name}」（清理 ${result?.deleted_values ?? item.field_count} 项覆盖），对应设置已恢复继承上级。`;
      state.busy = false;
      await refresh();
    } catch (err) {
      if (gen !== mountGen) return;
      state.error = err?.reason || err?.message || "删除设置层失败，请刷新核对修订版本后重试。";
    } finally {
      if (gen === mountGen) {
        state.busy = false;
        render();
      }
    }
  }

  async function purgeGhosts() {
    if (state.busy) return;
    const gen = mountGen;
    state.busy = true;
    state.error = "";
    render();
    try {
      const result = await req("POST", "config/layers/purge-ghosts", { operation_key: newOpKey() });
      if (gen !== mountGen) return;
      state.lastSnapshot = null;
      state.noticeTone = "ok";
      state.notice = `已清理 ${result?.purged_count ?? 0} 个空壳设置层。`;
      state.busy = false;
      await refresh();
    } catch (err) {
      if (gen !== mountGen) return;
      state.error = err?.reason || err?.message || "清理空壳层失败，请稍后重试。";
    } finally {
      if (gen === mountGen) {
        state.busy = false;
        render();
      }
    }
  }

  function onClick(event) {
    const t = event.target;
    if (t.closest("[data-layers-refresh]")) { void refresh(); return; }
    if (t.closest("[data-layers-purge-ghosts]")) { void purgeGhosts(); return; }
    if (t.closest("[data-layers-close-diff]")) { state.diffKey = ""; state.diffData = null; state.diffError = ""; render(); return; }
    if (t.closest("[data-layers-redownload]") && state.lastSnapshot) {
      downloadJson(state.lastSnapshot.filename, state.lastSnapshot.data);
      return;
    }
    const filterBtn = t.closest("[data-layers-filter]");
    if (filterBtn) { state.filter = filterBtn.dataset.layersFilter || "all"; render(); return; }
    const diffBtn = t.closest("[data-layers-diff]");
    if (diffBtn) { void toggleDiff(diffBtn.dataset.layersDiff); return; }
    const askBtn = t.closest("[data-layers-delete-ask]");
    if (askBtn) {
      lastModalOpener = askBtn;
      state.confirmKey = askBtn.dataset.layersDeleteAsk;
      render();
      root?.querySelector?.("[data-layers-modal] [data-layers-delete-cancel]")?.focus?.({ preventScroll: true });
      return;
    }
    if (t.closest("[data-layers-delete-cancel]") || t.matches?.("[data-layers-modal]")) {
      if (state.busy) return;
      state.confirmKey = "";
      render();
      restoreModalFocus();
      return;
    }
    const confirmBtn = t.closest("[data-layers-delete-confirm]");
    if (confirmBtn) { void confirmDelete(confirmBtn.dataset.layersDeleteConfirm); }
  }

  let lastModalOpener = null;
  function restoreModalFocus() {
    const opener = lastModalOpener;
    lastModalOpener = null;
    if (opener?.isConnected && typeof opener.focus === "function") {
      try { opener.focus({ preventScroll: true }); } catch {}
    }
  }

  function onKeydown(event) {
    if (!state.confirmKey) return;
    if (event.key === "Escape") {
      event.preventDefault();
      if (state.busy) return;
      state.confirmKey = "";
      render();
      restoreModalFocus();
      return;
    }
    if (event.key === "Tab") {
      const modal = root?.querySelector?.("[data-layers-modal]");
      if (!modal) return;
      const focusables = [...modal.querySelectorAll('button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])')];
      if (!focusables.length) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus({ preventScroll: true });
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus({ preventScroll: true });
      }
    }
  }

  function onInput(event) {
    const t = event.target;
    if (t.matches?.("[data-layers-search]")) {
      if (event.isComposing) return;
      const selStart = Number.isInteger(t.selectionStart) ? t.selectionStart : t.value.length;
      const selEnd = Number.isInteger(t.selectionEnd) ? t.selectionEnd : selStart;
      state.query = t.value;
      render();
      const inputEl = root?.querySelector?.("[data-layers-search]");
      if (inputEl) { inputEl.focus?.({ preventScroll: true }); try { inputEl.setSelectionRange?.(selStart, selEnd); } catch {} }
      return;
    }
    if (t.matches?.("[data-layers-export-toggle]")) {
      state.exportSnapshot = Boolean(t.checked);
    }
  }

  function unmount() {
    mountGen++;
    ticket++;
    lastModalOpener = null;
    if (typeof document !== "undefined" && typeof document.removeEventListener === "function") {
      document.removeEventListener("keydown", onKeydown);
    }
    if (root) {
      root.removeEventListener?.("click", onClick);
      root.removeEventListener?.("input", onInput);
      root.removeEventListener?.("change", onInput);
      root.removeEventListener?.("compositionend", onInput);
    }
    root = null;
  }

  function mount(host) {
    unmount();
    root = host;
    if (!root) return;
    root.addEventListener?.("click", onClick);
    root.addEventListener?.("compositionend", onInput);
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
      document.addEventListener("keydown", onKeydown);
    }
    root.addEventListener("input", onInput);
    root.addEventListener("change", onInput);
    render();
    void refresh();
  }

  return { mount, unmount, refresh };
})();
