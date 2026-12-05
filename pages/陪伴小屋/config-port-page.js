"use strict";
/* 配置导入导出：只包含开关与数值，不含角色档案、关系网、记忆、日记等资料。
   导出的 JSON 可以在另一套安装（或另一个角色）里导入；导入逐分区走正常配置
   校验，失败的分区会单独报告，不会把其余分区一起丢掉。 */
window.CompanionConfigPortPage = (() => {
  const e = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  let root = null, data = null, version = 0;
  const errors = {
    configuration_port_selection_required: "请先选择 Bot 账号和角色。",
    configuration_target_changed: "当前角色或 Bot 绑定已变化，请重新读取目录后再试。",
    configuration_target_unavailable: "当前角色的入口已不可用，请重新读取目录后再试。",
    configuration_port_group_unavailable: "当前群聊暂不支持配置导入导出；请明确选择该角色的私聊窗口后再操作。",
    configuration_port_window_required: "需要明确选择窗口",
    configuration_port_invalid: "配置文件格式无效，请选择本插件导出的配置 JSON。",
    configuration_port_unavailable: "该分区当前不可读取或保存，请稍后重试。",
    configuration_port_unsupported: "该分区不支持配置导入导出。",
    bridge_unavailable: "页面还没有接上 AstrBot 管理界面，请刷新页面后再试。",
    bridge_timeout: "连接超时，请核对连接后重试。",
    invalid_response: "返回数据不完整，请刷新页面后核对。",
  };
  const EXTRA_SECTION_TITLES = {
    "system.prompts": "系统提示词",
  };
  const isCode = value => typeof value === "string" && /^[a-z][a-z0-9_]{2,60}$/.test(value);
  function sectionLabel(name) {
    return window.CompanionConfigEditors?.spec?.[name]?.title || EXTRA_SECTION_TITLES[name] || name;
  }
  function errorText(codeOrError, fallback = "操作未通过校验，请稍后重试。") {
    const code = typeof codeOrError === "string" ? codeOrError : (typeof codeOrError?.code === "string" ? codeOrError.code : "");
    const message = typeof codeOrError === "string" ? codeOrError : (typeof codeOrError?.message === "string" ? codeOrError.message : "");
    const wbErrors = window.CompanionWorkbench?.errors || {};
    if (code && (errors[code] || wbErrors[code])) return errors[code] || wbErrors[code];
    if (message && (errors[message] || wbErrors[message])) return errors[message] || wbErrors[message];
    if (message && !isCode(message)) return message;
    return fallback;
  }

  function selection() {
    const product = window.CompanionProduct;
    const windowSelection = product?.selection?.() || {};
    const roleSelection = product?.roleSelection?.() || windowSelection;
    const selected = windowSelection.target_id ? windowSelection : roleSelection;
    const botId = selected.bot_id || product?.roleTarget?.()?.bot_id;
    return selected.target_id && selected.role_id && botId
      ? {target_id: selected.target_id, role_id: selected.role_id, bot_id: botId,
        window_selected: Boolean(windowSelection.target_id)} : null;
  }

  function sameSelection() {
    return JSON.stringify(selection()) === JSON.stringify(data?.selection);
  }

  function failure(error) {
    return errorText(error, "请稍后重试。");
  }

  function render() {
    if (!root) return;
    const state = data || {};
    root.innerHTML = `<div class="data-page-view" aria-labelledby="config-port-title">
      <header class="data-page-view-head"><span>04</span><h3 id="config-port-title">配置导入导出</h3></header>
      <p class="muted-text" data-config-port-scope>${e(state.scopeLabel || "尚未选择角色")}</p>
      <div class="config-port-grid">
      <section class="storage-panel">
        <h4>导出配置</h4>
        <p class="muted-text">导出当前角色的开关与配置数值（JSON），包含标记为「所有角色共用」的安装级分区。不含角色档案、关系网、记忆、日记、图片或任何资料；其他角色与另一套安装可以导入同一份文件。</p>
        <p class="muted-text">${state.selection?.window_selected ? "窗口级配置仅来自上方明确选中的窗口。" : "当前未选择窗口：只处理角色与全局配置，窗口级分区会列为未处理。"}</p>
        <div class="storage-actions"><button type="button" class="button small" data-config-port-export${state.busy || !state.selection ? " disabled" : ""}>导出配置 JSON</button></div>
      </section>
      <section class="storage-panel">
        <h4>导入配置</h4>
        <p class="muted-text">选择之前导出的 JSON。只会写入当前角色可编辑的字段，逐分区校验；标记为「所有角色共用」的分区会同时影响其他角色，失败的分区会在下面列出。</p>
        <div class="storage-actions">
          <button type="button" class="button small" data-config-port-import${state.busy || !state.selection ? " disabled" : ""}>选择文件并导入</button>
          <input type="file" accept="application/json,.json" data-config-port-file hidden>
        </div>
        ${state.message ? `<p class="muted-text" role="status"${state.error ? ' style="color:var(--t-risk-ink)"' : ""}>${e(state.message)}</p>` : ""}
      </section>
      </div>
    </div>`;
  }

  async function request(method, path, body) {
    const product = window.CompanionProduct;
    if (typeof product?.request !== "function") throw Object.assign(new Error("bridge_unavailable"), {code: "bridge_unavailable"});
    return product.request(method, path, body);
  }

  function stamp() {
    const now = new Date();
    const pad = value => String(value).padStart(2, "0");
    return `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}`;
  }

  async function exportValues(ticket) {
    if (!data?.selection || !sameSelection()) return;
    data.busy = true; data.message = "正在读取配置…"; data.error = false; render();
    try {
      const document = await request("GET", "config/port/export", {
        ...data.selection, window_selected: String(data.selection.window_selected),
      });
      if (ticket !== version) return;
      const text = JSON.stringify(document, null, 2);
      const blob = new Blob([text], {type: "application/json"});
      const link = window.document.createElement("a");
      link.href = URL.createObjectURL(blob);
      link.download = `companion-config-${stamp()}.json`;
      window.document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
      const sections = Object.keys(document?.sections || {}).length;
      const unavailable = Object.keys(document?.unavailable || {});
      data.message = `已导出 ${sections} 个分区的配置。` + (unavailable.length ? `以下分区未包含：${unavailable.map(name => `${sectionLabel(name)}（${errorText(document.unavailable[name], "暂不可导出")}）`).join("、")}。` : "");
    } catch (error) {
      if (ticket === version) { data.error = true; data.message = `导出失败：${failure(error)}`; }
    }
    if (ticket !== version) return;
    data.busy = false; render();
  }

  function confirmWithFallbackDialog({title, message, confirmText = "确认", cancelText = "取消"}) {
    const doc = window.document;
    if (!doc?.createElement || !doc.body) return Promise.resolve(false);
    const dlg = doc.createElement("dialog");
    if (typeof dlg.showModal !== "function") return Promise.resolve(false);
    dlg.className = "confirmation-dialog";
    dlg.setAttribute("aria-label", title || "请确认此操作");
    dlg.innerHTML = `<div class="confirmation-copy"><div><h2>${e(title || "请确认此操作")}</h2><p>${e(message || "")}</p></div></div>`
      + `<div class="confirmation-actions"><button type="button" class="button small" data-port-cancel>${e(cancelText)}</button>`
      + `<button type="button" class="button primary small" data-port-accept>${e(confirmText)}</button></div>`;
    doc.body.appendChild(dlg);
    return new Promise(resolve => {
      let settled = false;
      const done = value => {
        if (settled) return;
        settled = true;
        if (dlg.open) dlg.close();
        dlg.remove?.();
        resolve(value);
      };
      dlg.addEventListener("click", event => {
        if (event.target?.closest?.("[data-port-accept]")) { done(true); return; }
        if (event.target?.closest?.("[data-port-cancel]") || event.target === dlg) done(false);
      });
      dlg.addEventListener("cancel", event => { event.preventDefault(); done(false); });
      dlg.addEventListener("close", () => done(false));
      dlg.showModal();
    });
  }

  async function importValues(ticket, file) {
    if (!file || !data?.selection || !sameSelection()) return;
    if (file.size > 262144) { data.error = true; data.message = "文件超过 256 KB，这不是配置导出文件。"; render(); return; }
    let document;
    try {
      document = JSON.parse(await file.text());
    } catch {
      if (ticket !== version) return;
      data.error = true; data.message = "文件不是有效的 JSON。"; render(); return;
    }
    if (ticket !== version || !sameSelection()) return;
    const sections = Object.keys(document?.sections || {});
    const confirmOptions = {
      title: "导入配置",
      message: `将导入 ${sections.length} 个分区的配置到「${data.scopeLabel}」。安装级共用分区（如预算、表情、主动联系）会同时影响所有角色；只写入可编辑字段，失败的分区会单独列出。`,
      confirmText: "开始导入",
    };
    const confirmed = window.CompanionConfirm
      ? await window.CompanionConfirm(confirmOptions)
      : await confirmWithFallbackDialog(confirmOptions);
    if (!confirmed || ticket !== version || !sameSelection()) return;
    data.busy = true; data.error = false; data.message = "正在导入…"; render();
    try {
      const result = await request("POST", "config/port/import", {document, ...data.selection});
      if (ticket !== version) return;
      const applied = Object.keys(result?.applied || {});
      const failed = Object.keys(result?.failed || {});
      data.message = `已导入 ${applied.length} 个分区。` + (failed.length ? `以下分区未导入：${failed.map(name => `${sectionLabel(name)}（${errorText(result.failed[name], "未通过校验")}）`).join("、")}。` : "");
      data.error = failed.length > 0;
    } catch (error) {
      if (ticket === version) { data.error = true; data.message = `导入失败：${failure(error)}`; }
    }
    if (ticket !== version) return;
    data.busy = false; render();
  }

  function mount(node) {
    unmount();
    root = node; version += 1; data = {busy: false, message: "", error: false};
    data.selection = selection();
    const product = window.CompanionProduct;
    if (data.selection) {
      const target = data.selection.window_selected ? product?.target?.() : product?.roleTarget?.();
      const account = product?.accountLabel?.(target) || data.selection.bot_id;
      const role = product?.roleLabel?.() || data.selection.role_id;
      const windowLabel = data.selection.window_selected
        ? product?.targetLabel?.(target) || data.selection.target_id : "角色默认 · 未选择窗口";
      data.scopeLabel = `${account} · ${role} · ${windowLabel}`;
    }
    const ticket = version;
    root.addEventListener("click", event => {
      const button = event.target.closest("button");
      if (!button || !root?.contains(button) || button.disabled) return;
      if (button.hasAttribute("data-config-port-export")) { exportValues(ticket); return; }
      if (button.hasAttribute("data-config-port-import")) root.querySelector("[data-config-port-file]")?.click();
    });
    root.addEventListener("change", event => {
      if (event.target?.matches?.("[data-config-port-file]")) {
        const file = event.target.files?.[0];
        event.target.value = "";
        importValues(ticket, file);
      }
    });
    render();
  }

  function unmount() {
    if (root) root.innerHTML = "";
    root = null; data = null; version += 1;
  }

  return {mount, unmount};
})();
