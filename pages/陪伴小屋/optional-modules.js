"use strict";

window.CompanionOptionalModules = (() => {
  const endpoint = "page/optional-modules";
  const definitions = [
    { id: "misans-fonts", name: "MiSans 字体", description: "为小屋界面提供常规和半粗两种字重。" },
  ];
  const errors = {
    route_not_found: "AstrBot 尚未加载模块接口。请在插件管理中重载「我会永远陪着你」，然后重试。",
    module_unknown: "小屋暂不支持这个模块，请更新插件。",
    module_invalid: "模块校验失败，请重新检查更新。",
    module_version_changed: "仓库中的版本有变，请重新检查更新。",
    module_storage_unavailable: "读写模块失败，请检查插件数据目录。",
    module_unreachable: "暂时无法连接模块仓库，已安装模块仍可使用。",
    bridge_timeout: "等待 AstrBot 响应超时，请稍后检查安装状态。",
  };
  let managerPromise;
  let fontFaces = [];
  let fontRequest = 0;
  function compareVersions(a, b) {
    const left = String(a || "").split(".").map(part => Number.parseInt(part, 10) || 0);
    const right = String(b || "").split(".").map(part => Number.parseInt(part, 10) || 0);
    const size = Math.max(left.length, right.length);
    for (let i = 0; i < size; i++) {
      const diff = (left[i] || 0) - (right[i] || 0);
      if (diff !== 0) return diff;
    }
    return 0;
  }

  async function request(method, params = {}, path = endpoint) {
    try {
      return await product.request(method, path, params, {bypassCache: true, timeoutMs: 180000});
    } catch (error) {
      const message = errors[error.code] || error.message || "读取模块失败，请重试。";
      throw Object.assign(Error(message), {code: error.code});
    }
  }

  async function content(id) {
    return request("GET", {id}, endpoint + "/content");
  }

  async function applyCachedFonts() {
    if (!window.FontFace || !document.fonts) return;
    const current = ++fontRequest;
    const {files} = await content("misans-fonts");
    const fonts = [["MiSans-Regular.woff2", "400"], ["MiSans-Demibold.woff2", "600"]];
    const next = files ? await Promise.all(fonts.map(([path, weight]) => {
      const src = "url(data:font/woff2;base64," + files[path] + ")";
      return new FontFace("MiSans", src, {weight, display: "swap"}).load();
    })) : [];
    if (current !== fontRequest) return;
    fontFaces.forEach(face => document.fonts.delete(face));
    next.forEach(face => document.fonts.add(face));
    fontFaces = next;
  }

  function element(tag, className, text) {
    const node = document.createElement(tag);
    node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function button(className, text, handler) {
    const node = element("button", className, text);
    node.type = "button";
    node.addEventListener("click", handler);
    return node;
  }

  function open() {
    if (managerPromise) return managerPromise;
    const dialog = element("dialog", "cottage-module-dialog");
    dialog.setAttribute("aria-label", "小屋字体管理");
    const shell = element("div", "cottage-module-shell");
    const header = element("header", "cottage-module-header");
    const heading = document.createElement("div");
    heading.append(element("h2", "", "小屋字体"),
      element("p", "", "同一 AstrBot 账号可在不同设备使用已下载的字体。"));
    const close = button("cottage-module-close", "×", () => dialog.close());
    close.setAttribute("aria-label", "关闭字体管理");
    header.append(heading, close);
    const list = element("div", "cottage-module-list");
    const feedback = element("p", "cottage-module-feedback");
    feedback.setAttribute("role", "status");
    const footer = element("footer", "cottage-module-footer");
    const refresh = button("cottage-module-refresh", "检查更新", refreshCatalog);
    footer.append(element("small", "", "移除 MiSans 后使用系统字体。"), refresh);
    shell.append(header, list, feedback, footer);
    dialog.append(shell);
    document.body.append(dialog);

    let installed = null;
    let available = {};
    let busy = false;
    function message(text, error = false) {
      feedback.textContent = text;
      feedback.classList.toggle("is-error", error);
    }
    function render() {
      list.replaceChildren();
      refresh.disabled = busy;
      if (!installed) return;
      for (const {id, name, description} of definitions) {
        const local = installed[id];
        const remote = available[id];
        const card = element("article", "cottage-module-card");
        const copy = document.createElement("div");
        const actions = element("div", "cottage-module-actions");
        let status = local ? "已安装 v" + local.version : "尚未安装";
        if (local?.damaged) status = "字体文件损坏，请重新下载";
        const update = !!(local?.version && remote?.version && compareVersions(remote.version, local.version) > 0);
        if (update) status += " → v" + remote.version;
        else if (!local && remote) status += " · v" + remote.version;
        const bytes = remote?.total_size || local?.total_size;
        if (bytes) status += " · " + (bytes / 1048576).toFixed(1) + " MiB";
        copy.append(element("h3", "", name), element("p", "", description),
          element("p", "cottage-module-status", status));
        if (remote) {
          const label = !local ? "下载字体" : update ? "更新模块" : "重新下载";
          actions.append(button("cottage-module-action", label, () => change(id, name, "install")));
        }
        if (local) {
          actions.append(button("cottage-module-action is-muted", "移除", () => change(id, name, "remove")));
        }
        for (const action of actions.children) action.disabled = busy;
        card.append(copy, actions);
        list.append(card);
      }
    }

    async function change(id, name, action) {
      if (busy) return;
      busy = true;
      render();
      const installing = action === "install";
      message(installing ? "正在下载并校验" + name + "…" : "正在移除" + name + "…");
      try {
        const body = {id, action};
        if (installing) body.version = available[id].version;
        const info = await request("POST", body);
        if (installing) installed[id] = info;
        else delete installed[id];
        if (id === "misans-fonts") await applyCachedFonts();
        message(name + (installing ? "已安装" : "已移除"));
      } catch (error) {
        message(error.message, true);
      } finally {
        busy = false;
        if (dialog.open) render();
      }
    }

    async function refreshCatalog() {
      if (busy) return;
      busy = true;
      installed = null;
      available = {};
      refresh.disabled = true;
      message("正在检查字体版本…");
      try {
        ({installed} = await request("GET"));
        refresh.textContent = "检查更新";
        render();
        ({installed, available} = await request("GET", {refresh: "1"}));
        message("");
      } catch (error) {
        message(error.message, true);
        if (!installed) refresh.textContent = "重试连接";
      } finally {
        busy = false;
        if (dialog.open) render();
      }
    }

    dialog.addEventListener("click", event => {
      if (event.target === dialog) dialog.close();
    });
    dialog.showModal();
    managerPromise = new Promise(resolve => {
      dialog.addEventListener("close", () => {
        dialog.remove();
        managerPromise = null;
        resolve();
      }, {once: true});
    });
    void refreshCatalog();
    return managerPromise;
  }

  window.addEventListener("load", () => {
    void applyCachedFonts().catch(error => console.warn("[MiSans]", error.message));
  }, {once: true});
  return {open, compareVersions};
})();
