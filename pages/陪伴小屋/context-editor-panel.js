/* 陪伴小屋 · 可视化上下文编辑器（支持检索、编辑、插入、删除与 30 份自动快照一键回滚）。 */
"use strict";
(function (rootScope) {
  const escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, ch => (
    {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[ch]
  ));

  const ROLE_LABELS = {user: "用户", assistant: "角色", system: "系统", tool: "工具"};
  const ACTION_LABELS = {
    edit: "编辑消息",
    insert: "插入消息",
    delete: "删除消息",
    pre_rollback: "回滚前备份",
  };
  const MEDIA_LABELS = {
    image_url: "图片",
    image: "图片",
    audio: "语音",
    input_audio: "语音",
    video: "视频",
    file: "文件",
  };
  const ERROR_MESSAGES = {
    context_editor_umo_required: "请先选择要查看的对话会话。",
    context_editor_conflict: "该会话内容在刚才发生了新变化，已阻止覆盖。请刷新列表后再操作。",
    context_editor_index_out_of_range: "所选消息序号已变化，请刷新会话后重试。",
    context_editor_invalid_role: "消息角色无效，请选择用户、角色或系统。",
    context_editor_invalid_content: "消息内容格式无效或超出上限，请调整后重试。",
    context_editor_request_invalid: "请求参数无效，请刷新页面后重试。",
    context_history_corrupt: "该会话原始历史记录损坏，无法安全解析。",
    context_history_too_large: "会话历史超过安全大小上限，无法继续写入。",
    context_snapshot_not_found: "所选快照不存在或已被新快照轮替，请刷新快照列表。",
    context_snapshot_storage_unavailable: "快照存储目录暂不可用，请检查插件数据目录权限。",
    conversation_manager_unavailable: "当前宿主会话管理器暂不可用，请确认 AstrBot 正在运行。",
    conversation_not_found: "未找到所选会话，可能已被清理，请刷新会话列表。",
    conversation_update_unavailable: "当前宿主不支持写回会话历史。",
    dashboard_identity_required: "请从已登录的 AstrBot 管理界面打开陪伴小屋。",
    core_access_required: "当前管理账号没有编辑会话历史的权限。",
    staging_host_terminated: "插件已停止运行，重新启用后再试。",
  };

  function encodeConvKey(umo, cid) {
    return JSON.stringify([String(umo || ""), String(cid || "")]);
  }

  function decodeConvKey(key) {
    if (!key || typeof key !== "string") return {umo: "", cid: ""};
    try {
      const parsed = JSON.parse(key);
      if (Array.isArray(parsed) && parsed.length >= 2) {
        return {umo: String(parsed[0] || ""), cid: String(parsed[1] || "")};
      }
    } catch {}
    return {umo: "", cid: ""};
  }

  function describeError(error, fallback) {
    const code = typeof error?.code === "string" ? error.code : "";
    if (code && ERROR_MESSAGES[code]) return ERROR_MESSAGES[code];
    if (typeof error?.message === "string" && error.message.trim() && !/^[a-z0-9_]+$/.test(error.message.trim())) {
      return error.message.trim();
    }
    return fallback;
  }

  function formatTime(iso) {
    if (!iso || typeof iso !== "string") return "时间未知";
    const parsed = Date.parse(iso);
    if (!Number.isFinite(parsed)) return iso.slice(0, 19);
    const d = new Date(parsed);
    const pad = n => String(n).padStart(2, "0");
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  }

  function mediaSummary(msg) {
    if (!msg?.raw_content_is_list) return "";
    const types = Array.isArray(msg.media_part_types) ? msg.media_part_types : [];
    if (!types.length) return "多模态消息块 · 编辑保留结构";
    const labels = [...new Set(types.map(t => MEDIA_LABELS[t] || "媒体"))];
    return `含 ${types.length} 个${labels.join("/")}块 · 编辑时自动保留`;
  }

  function renderMessagesMarkup(messages, editingIndex, editingRole, editingContent, busy) {
    if (!Array.isArray(messages) || !messages.length) {
      return '<div class="ctx-empty">当前筛选条件下暂无对话历史消息。</div>';
    }
    return messages.map(msg => {
      const idx = Number(msg.index);
      const role = String(msg.role || "user");
      const rolePillClass = role === "assistant" ? "is-accent" : role === "system" ? "is-warn" : "";
      const mediaBadge = mediaSummary(msg);
      const isEditing = editingIndex === idx;
      if (isEditing) {
        const roleId = `ctxEditRole-${idx}`;
        const contentId = `ctxEditContent-${idx}`;
        return `
          <article class="ctx-message-card" data-ctx-index="${idx}">
            <div class="ctx-message-head">
              <div class="ctx-message-meta">
                <strong>#${idx + 1} 编辑中</strong>
                ${mediaBadge ? `<span class="ctx-pill is-accent">${escapeHtml(mediaBadge)}</span>` : ""}
              </div>
              <div class="ctx-panel-actions">
                <button type="button" class="ctx-btn is-sm" data-ctx-cancel-edit${busy ? " disabled" : ""}>取消</button>
                <button type="button" class="ctx-btn is-sm is-primary" data-ctx-save-edit="${idx}"${busy ? " disabled" : ""}>保存修改（自动快照）</button>
              </div>
            </div>
            <div class="ctx-field">
              <label for="${roleId}">消息角色</label>
              <select id="${roleId}" data-ctx-edit-role>
                ${["user", "assistant", "system"].map(r =>
                  `<option value="${r}"${r === editingRole ? " selected" : ""}>${ROLE_LABELS[r]}</option>`
                ).join("")}
              </select>
            </div>
            <div class="ctx-field">
              <label for="${contentId}">${msg.raw_content_is_list ? "文字部分（图片/语音等媒体块将原样保留）" : "消息正文"}</label>
              <textarea id="${contentId}" rows="4" data-ctx-edit-content>${escapeHtml(editingContent)}</textarea>
            </div>
          </article>
        `;
      }
      return `
        <article class="ctx-message-card" data-ctx-index="${idx}">
          <div class="ctx-message-head">
            <div class="ctx-message-meta">
              <strong>#${idx + 1}</strong>
              <span class="ctx-pill ${rolePillClass}">${escapeHtml(ROLE_LABELS[role] || role)}</span>
              <span>${escapeHtml(msg.chars ?? String(msg.content || "").length)} 字</span>
              ${mediaBadge ? `<span class="ctx-pill is-accent">${escapeHtml(mediaBadge)}</span>` : ""}
              ${msg.timestamp ? `<span>${escapeHtml(formatTime(msg.timestamp))}</span>` : ""}
            </div>
            <div class="ctx-panel-actions">
              <button type="button" class="ctx-btn is-sm" data-ctx-start-edit="${idx}"${busy ? " disabled" : ""}>编辑</button>
              <button type="button" class="ctx-btn is-sm is-danger" data-ctx-delete="${idx}"${busy ? " disabled" : ""}>删除</button>
            </div>
          </div>
          <p class="ctx-message-body">${escapeHtml(msg.content || "（空消息）")}</p>
        </article>
      `;
    }).join("");
  }

  function renderSnapshotsMarkup(snapshots, maxSnapshots, busy) {
    const items = Array.isArray(snapshots) ? snapshots : [];
    const cap = Number(maxSnapshots) || 30;
    if (!items.length) {
      return `<p class="ctx-empty">暂无历史快照。每次修改、插入、删除或回滚前都会自动保存一份快照（最多保留 ${cap} 份）。</p>`;
    }
    return items.map(snap => `
      <div class="ctx-snapshot-item" data-snapshot-id="${escapeHtml(snap.snapshot_id)}">
        <div class="ctx-snapshot-row">
          <span class="ctx-pill is-accent">${escapeHtml(ACTION_LABELS[snap.action] || snap.action || "快照")}</span>
          <span>${escapeHtml(snap.message_count)} 条</span>
        </div>
        <div>${escapeHtml(snap.note || "自动备份快照")}</div>
        <div class="ctx-snapshot-row">
          <span>${escapeHtml(formatTime(snap.created_at))}</span>
          <button type="button" class="ctx-btn is-sm" data-ctx-rollback="${escapeHtml(snap.snapshot_id)}"${busy ? " disabled" : ""}>回滚到此快照</button>
        </div>
      </div>
    `).join("");
  }

  let root = null;
  let state = null;
  let mountToken = 0;

  async function confirmDanger({title, message, confirmText}) {
    if (typeof rootScope.CompanionConfirm === "function") {
      return (await rootScope.CompanionConfirm({
        title,
        message,
        confirmText,
        cancelText: "取消",
        danger: true,
      })) === true;
    }
    return false;
  }

  async function requestApi(method, path, payload, signal) {
    const product = rootScope.CompanionProduct;
    if (product && typeof product.request === "function") {
      const cleanPath = String(path || "").replace(/^\/+/, "");
      const opts = signal ? {signal} : undefined;
      return method === "GET"
        ? product.request("GET", cleanPath, payload || undefined, opts)
        : product.request("POST", cleanPath, payload || {}, opts);
    }
    throw new Error("页面接口桥尚未就绪，请刷新页面后重试。");
  }

  function abortControllerFor(key) {
    if (!state) return null;
    if (state[key] && typeof state[key].abort === "function") {
      try { state[key].abort(); } catch {}
    }
    const ctrl = typeof rootScope.AbortController === "function" ? new rootScope.AbortController() : null;
    state[key] = ctrl;
    return ctrl;
  }

  function render() {
    if (!root || !state) return;
    const convOptions = state.conversations.length
      ? state.conversations.map(c => {
          const key = encodeConvKey(c.umo, c.cid);
          return `<option value="${escapeHtml(key)}"${key === state.selectedConv ? " selected" : ""}>`
            + `${escapeHtml(c.title || c.cid)} · ${escapeHtml(c.message_count)} 条消息（${escapeHtml(c.snapshot_count || 0)} 份快照）</option>`;
        }).join("")
      : '<option value="">暂无可用对话会话</option>';

    const notice = state.error
      ? `<div class="ctx-status-bar is-error" role="alert">${escapeHtml(state.error)}</div>`
      : state.notice
        ? `<div class="ctx-status-bar is-ok" role="status">${escapeHtml(state.notice)}</div>`
        : "";

    const insertForm = state.showInsert
      ? `
        <section class="ctx-compose-card" aria-label="插入新消息">
          <strong>插入新消息（写入前自动创建快照并锁定会话）</strong>
          <div class="ctx-compose-grid">
            <div class="ctx-field">
              <label for="ctxInsertRole">角色</label>
              <select id="ctxInsertRole" data-ctx-insert-role>
                <option value="user"${state.insertRole === "user" ? " selected" : ""}>用户</option>
                <option value="assistant"${state.insertRole === "assistant" ? " selected" : ""}>角色</option>
                <option value="system"${state.insertRole === "system" ? " selected" : ""}>系统</option>
              </select>
            </div>
            <div class="ctx-field">
              <label for="ctxInsertPos">插入位置（留空追加到末尾，1 表示第一条前）</label>
              <input id="ctxInsertPos" type="number" min="1" data-ctx-insert-pos value="${escapeHtml(state.insertPos)}" placeholder="末尾">
            </div>
          </div>
          <div class="ctx-field">
            <label for="ctxInsertContent">消息正文</label>
            <textarea id="ctxInsertContent" rows="3" data-ctx-insert-content placeholder="输入要插入的消息内容……">${escapeHtml(state.insertContent)}</textarea>
          </div>
          <div class="ctx-panel-actions">
            <button type="button" class="ctx-btn is-sm" data-ctx-toggle-insert>取消</button>
            <button type="button" class="ctx-btn is-sm is-primary" data-ctx-confirm-insert${state.busy ? " disabled" : ""}>确认插入</button>
          </div>
        </section>
      `
      : "";

    root.innerHTML = `
      <div class="ctx-panel">
        <header class="ctx-panel-header">
          <div>
            <h3>可视化上下文编辑器</h3>
            <p>直接查看、搜索、编辑、插入或删除原生会话历史；每次写入自动加会话锁并保存快照（每会话最多保留 ${escapeHtml(state.maxSnapshots)} 份），随时确认回滚。</p>
          </div>
          <div class="ctx-panel-actions">
            <button type="button" class="ctx-btn" data-ctx-refresh${state.busy ? " disabled" : ""}>刷新列表</button>
            <button type="button" class="ctx-btn is-primary" data-ctx-toggle-insert${!state.selectedConv || state.busy ? " disabled" : ""}>插入消息</button>
          </div>
        </header>
        <section class="ctx-toolbar" aria-label="会话与消息筛选">
          <div class="ctx-field is-wide">
            <label for="ctxConvSelect">目标会话</label>
            <select id="ctxConvSelect" data-ctx-conv>${convOptions}</select>
          </div>
          <div class="ctx-field">
            <label for="ctxRoleFilter">按角色筛选</label>
            <select id="ctxRoleFilter" data-ctx-role-filter>
              <option value="all"${state.roleFilter === "all" ? " selected" : ""}>全部角色</option>
              <option value="user"${state.roleFilter === "user" ? " selected" : ""}>仅用户</option>
              <option value="assistant"${state.roleFilter === "assistant" ? " selected" : ""}>仅角色</option>
              <option value="system"${state.roleFilter === "system" ? " selected" : ""}>仅系统</option>
            </select>
          </div>
          <div class="ctx-field">
            <label for="ctxSearchInput">搜索关键词</label>
            <input id="ctxSearchInput" type="search" data-ctx-search value="${escapeHtml(state.query)}" placeholder="搜索对话内容，按回车筛选……">
          </div>
          <button type="button" class="ctx-btn" data-ctx-do-search${state.busy ? " disabled" : ""}>筛选</button>
        </section>
        ${notice}
        ${insertForm}
        <div class="ctx-status-bar">
          <span>当前会话共 <strong>${escapeHtml(state.totalMessages)}</strong> 条消息（匹配 ${escapeHtml(state.matchedMessages)} 条）</span>
          <span class="ctx-hash">版本指纹：${escapeHtml(state.historyHashShort || "—")}</span>
        </div>
        <div class="ctx-layout">
          <section class="ctx-message-list" aria-label="会话消息列表">
            ${renderMessagesMarkup(state.messages, state.editingIndex, state.editingRole, state.editingContent, state.busy)}
          </section>
          <aside class="ctx-snapshots-card" aria-label="自动快照回滚">
            <div class="ctx-snapshot-row">
              <h4>快照回滚</h4>
              <span class="ctx-pill">${state.snapshots.length} / ${escapeHtml(state.maxSnapshots)}</span>
            </div>
            <div class="ctx-snapshot-list">
              ${renderSnapshotsMarkup(state.snapshots, state.maxSnapshots, state.busy)}
            </div>
          </aside>
        </div>
      </div>
    `;
  }

  function currentTarget() {
    return decodeConvKey(state?.selectedConv || "");
  }

  async function loadHistory() {
    if (!state) return;
    const myToken = mountToken;
    const mySeq = ++state.historySeq;
    const ctrl = abortControllerFor("historyAbort");
    const {umo, cid} = currentTarget();
    if (!umo) {
      state.messages = [];
      state.snapshots = [];
      state.totalMessages = 0;
      state.matchedMessages = 0;
      state.historyHash = "";
      state.historyHashShort = "";
      state.busy = false;
      render();
      return;
    }
    state.busy = true;
    state.error = "";
    render();
    try {
      const data = await requestApi("GET", "context-editor/history", {
        umo,
        cid,
        q: state.query,
        role: state.roleFilter,
        limit: 200,
      }, ctrl?.signal);
      if (!state || myToken !== mountToken || mySeq !== state.historySeq) return;
      state.messages = Array.isArray(data?.messages) ? data.messages : [];
      state.snapshots = Array.isArray(data?.snapshots) ? data.snapshots : [];
      state.totalMessages = Number(data?.total_messages) || 0;
      state.matchedMessages = Number(data?.matched_messages) || 0;
      state.historyHash = String(data?.history_hash || "");
      state.historyHashShort = String(data?.history_hash_short || "");
      state.maxSnapshots = Number(data?.max_snapshots) || 30;
    } catch (error) {
      if (!state || myToken !== mountToken || mySeq !== state.historySeq) return;
      if (error?.name === "AbortError") return;
      state.error = describeError(error, "读取会话历史失败，请刷新后重试。");
    } finally {
      if (state && myToken === mountToken && mySeq === state.historySeq) {
        state.busy = false;
        render();
      }
    }
  }

  async function loadConversations() {
    if (!state) return;
    const myToken = mountToken;
    const mySeq = ++state.convSeq;
    const ctrl = abortControllerFor("convAbort");
    state.busy = true;
    state.error = "";
    render();
    let shouldLoadHistory = false;
    try {
      const data = await requestApi("GET", "context-editor/conversations", undefined, ctrl?.signal);
      if (!state || myToken !== mountToken || mySeq !== state.convSeq) return;
      state.conversations = Array.isArray(data?.conversations) ? data.conversations : [];
      state.maxSnapshots = Number(data?.max_snapshots) || 30;
      const validKeys = new Set(state.conversations.map(c => encodeConvKey(c.umo, c.cid)));
      if (!state.selectedConv || !validKeys.has(state.selectedConv)) {
        const first = state.conversations[0];
        state.selectedConv = first ? encodeConvKey(first.umo, first.cid) : "";
        state.editingIndex = null;
      }
      shouldLoadHistory = Boolean(state.selectedConv);
    } catch (error) {
      if (!state || myToken !== mountToken || mySeq !== state.convSeq) return;
      if (error?.name === "AbortError") return;
      state.error = describeError(error, "读取会话列表失败，请刷新后重试。");
    } finally {
      if (state && myToken === mountToken && mySeq === state.convSeq) {
        state.busy = false;
        render();
      }
    }
    if (shouldLoadHistory && state && myToken === mountToken && mySeq === state.convSeq && !state.error) {
      await loadHistory();
    }
  }

  async function runMutation(path, body, successText) {
    if (!state || state.busy) return;
    const myToken = mountToken;
    const {umo, cid} = currentTarget();
    if (!umo) return;
    if (!state.historyHash) {
      state.error = "缺少会话版本指纹，请先刷新会话后再试。";
      render();
      return;
    }
    state.busy = true;
    state.error = "";
    state.notice = "";
    render();
    try {
      await requestApi("POST", path, {umo, cid, expected_hash: state.historyHash, ...body});
      if (!state || myToken !== mountToken) return;
      state.editingIndex = null;
      state.showInsert = false;
      state.insertContent = "";
      state.insertPos = "";
      state.notice = successText;
      state.busy = false;
      await loadHistory();
    } catch (error) {
      if (!state || myToken !== mountToken) return;
      state.error = describeError(error, "写入失败，请刷新会话后重试。");
      state.busy = false;
      render();
    }
  }

  function onClick(event) {
    if (!state) return;
    const el = event.target;
    if (el.closest("[data-ctx-refresh]")) {
      void loadConversations();
      return;
    }
    if (el.closest("[data-ctx-do-search]")) {
      void loadHistory();
      return;
    }
    if (el.closest("[data-ctx-toggle-insert]")) {
      state.showInsert = !state.showInsert;
      render();
      return;
    }
    if (el.closest("[data-ctx-confirm-insert]")) {
      const posRaw = state.insertPos.trim();
      const index = posRaw ? Math.max(0, Number(posRaw) - 1) : null;
      void runMutation("context-editor/insert", {
        role: state.insertRole,
        content: state.insertContent,
        index: Number.isInteger(index) ? index : null,
      }, "已插入新消息并自动保存备份快照。");
      return;
    }
    const editBtn = el.closest("[data-ctx-start-edit]");
    if (editBtn) {
      const idx = Number(editBtn.dataset.ctxStartEdit);
      const found = state.messages.find(m => Number(m.index) === idx);
      if (found) {
        state.editingIndex = idx;
        state.editingRole = String(found.role || "user");
        state.editingContent = String(
          found.raw_content_is_list && typeof found.editable_text === "string"
            ? found.editable_text
            : found.content || ""
        );
        state.editingIsMultimodal = Boolean(found.raw_content_is_list);
        render();
      }
      return;
    }
    if (el.closest("[data-ctx-cancel-edit]")) {
      state.editingIndex = null;
      state.editingIsMultimodal = false;
      render();
      return;
    }
    const saveBtn = el.closest("[data-ctx-save-edit]");
    if (saveBtn) {
      const idx = Number(saveBtn.dataset.ctxSaveEdit);
      void runMutation("context-editor/edit", {
        index: idx,
        role: state.editingRole,
        content: state.editingContent,
        preserve_multimodal: true,
      }, `已保存第 ${idx + 1} 条消息的修改并自动备份快照。`);
      return;
    }
    const delBtn = el.closest("[data-ctx-delete]");
    if (delBtn) {
      const idx = Number(delBtn.dataset.ctxDelete);
      const myToken = mountToken;
      const targetMsg = state.messages.find(m => Number(m.index) === idx);
      const preview = String(targetMsg?.content || "").slice(0, 60);
      void confirmDanger({
        title: `删除第 ${idx + 1} 条历史消息`,
        message: `将从当前线上会话移除第 ${idx + 1} 条消息（操作前会自动保存回滚快照）。内容预览：「${preview || "空消息"}」`,
        confirmText: "确认删除",
      }).then(ok => {
        if (!ok || !state || myToken !== mountToken) return;
        return runMutation("context-editor/delete", {indices: [idx]}, `已删除第 ${idx + 1} 条消息并自动备份快照。`);
      });
      return;
    }
    const rbBtn = el.closest("[data-ctx-rollback]");
    if (rbBtn) {
      const snapId = rbBtn.dataset.ctxRollback;
      const myToken = mountToken;
      const snap = state.snapshots.find(s => String(s.snapshot_id) === String(snapId));
      const snapLabel = snap ? `${formatTime(snap.created_at)}（${snap.message_count} 条消息）` : snapId;
      void confirmDanger({
        title: "确认回滚整份对话历史",
        message: `将把当前会话恢复到快照「${snapLabel}」时的全部消息状态；回滚前的当前版本也会自动备份，随时可再次撤销。`,
        confirmText: "确认回滚",
      }).then(ok => {
        if (!ok || !state || myToken !== mountToken) return;
        return runMutation("context-editor/rollback", {snapshot_id: snapId}, "已成功回滚至所选快照（回滚前状态亦已自动存档）。");
      });
    }
  }

  function onChange(event) {
    if (!state) return;
    const el = event.target;
    if (el.matches("[data-ctx-conv]")) {
      state.selectedConv = el.value;
      state.editingIndex = null;
      state.editingIsMultimodal = false;
      void loadHistory();
    } else if (el.matches("[data-ctx-role-filter]")) {
      state.roleFilter = el.value;
      void loadHistory();
    } else if (el.matches("[data-ctx-edit-role]")) {
      state.editingRole = el.value;
    } else if (el.matches("[data-ctx-insert-role]")) {
      state.insertRole = el.value;
    }
  }

  function onInput(event) {
    if (!state) return;
    const el = event.target;
    if (el.matches("[data-ctx-search]")) state.query = el.value;
    else if (el.matches("[data-ctx-edit-content]")) state.editingContent = el.value;
    else if (el.matches("[data-ctx-insert-content]")) state.insertContent = el.value;
    else if (el.matches("[data-ctx-insert-pos]")) state.insertPos = el.value;
  }

  function onKeydown(event) {
    if (event.isComposing || event.keyCode === 229) return;
    if (!state) return;
    if (event.key === "Enter" && event.target && event.target.matches && event.target.matches("[data-ctx-search]")) {
      if (typeof event.preventDefault === "function") event.preventDefault();
      void loadHistory();
    }
  }

  function unmount() {
    mountToken += 1;
    if (state) {
      if (state.historyAbort && typeof state.historyAbort.abort === "function") {
        try { state.historyAbort.abort(); } catch {}
      }
      if (state.convAbort && typeof state.convAbort.abort === "function") {
        try { state.convAbort.abort(); } catch {}
      }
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
      busy: false,
      error: "",
      notice: "",
      conversations: [],
      selectedConv: "",
      messages: [],
      snapshots: [],
      totalMessages: 0,
      matchedMessages: 0,
      historyHash: "",
      historyHashShort: "",
      maxSnapshots: 30,
      roleFilter: "all",
      query: "",
      editingIndex: null,
      editingRole: "user",
      editingContent: "",
      editingIsMultimodal: false,
      showInsert: false,
      insertRole: "user",
      insertPos: "",
      insertContent: "",
      historySeq: 0,
      convSeq: 0,
      historyAbort: null,
      convAbort: null,
    };
    root.addEventListener("click", onClick);
    root.addEventListener("change", onChange);
    root.addEventListener("input", onInput);
    root.addEventListener("keydown", onKeydown);
    void loadConversations();
  }

  const api = {
    mount,
    unmount,
    renderMessagesMarkup,
    renderSnapshotsMarkup,
    encodeConvKey,
    decodeConvKey,
  };
  rootScope.CompanionContextEditorPanel = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
})(typeof window !== "undefined" ? window : globalThis);
