"use strict";

window.CompanionOptionalModules = (() => {
  const endpoint = "page/optional-modules";
  const definitions = [
    { id: "role-animation-studio", name: "角色动画工作台", description: "生成角色和服装形象，编辑动作模板与动画。" },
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
  const updateCheckTtlMs = 5 * 60 * 1000;
  let managerPromise;
  let fontFaces = [];
  let fontRequest = 0;
  const updateCache = new Map();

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

  async function checkUpdate(id = "role-animation-studio", {force = false} = {}) {
    if (!force) {
      const cached = updateCache.get(id);
      if (cached && Date.now() - cached.checkedAt < updateCheckTtlMs) return cached.info;
    }
    let status;
    try {
      status = await request("GET");
    } catch {
      return null;
    }
    const local = status?.installed?.[id];
    if (!local || local.damaged || !local.version) {
      const info = {id, installedVersion: "", availableVersion: "", updateAvailable: false};
      updateCache.set(id, {checkedAt: Date.now(), info});
      return info;
    }
    let refreshed;
    try {
      refreshed = await request("GET", {refresh: "1"});
    } catch {
      return null;
    }
    const current = refreshed?.installed?.[id] || local;
    const remote = refreshed?.available?.[id];
    const availableVersion = remote?.version || "";
    const updateAvailable = !!(current?.version && availableVersion && compareVersions(availableVersion, current.version) > 0);
    const info = {
      id,
      installedVersion: current?.version || "",
      availableVersion,
      updateAvailable,
      totalSize: remote?.total_size || 0,
    };
    updateCache.set(id, {checkedAt: Date.now(), info});
    return info;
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

  function studioDocument(source, generationType) {
    const child = new DOMParser().parseFromString(source, "text/html");
    child.body.dataset.roleFlow = generationType ? "generate" : "manage";
    child.body.dataset.generationType = generationType || "";
    return child;
  }

  // Page assets can switch versions before AstrBot reloads the Python routes.
  async function previousStudio(generationType, routeError) {
    const url = new URL("assets/animation-studio/studio.html", document.baseURI);
    const response = await fetch(url, {cache: "no-store", signal: AbortSignal.timeout(10000)}).catch(() => null);
    if (!response?.ok) throw routeError;
    const child = studioDocument(await response.text(), generationType);
    if (!child.getElementById("templates") || !child.getElementById("mainFrame")) throw routeError;
    for (const node of child.querySelectorAll("script[src],link[rel=stylesheet][href]")) {
      const attr = node.tagName === "SCRIPT" ? "src" : "href";
      node.setAttribute(attr, new URL(node.getAttribute(attr), url).href);
    }
    return "<!doctype html>" + child.documentElement.outerHTML;
  }

  async function buildStudioDocument(generationType) {
    let installed;
    try {
      installed = await content("role-animation-studio");
    } catch (error) {
      if (error.code === "route_not_found") return previousStudio(generationType, error);
      throw error;
    }
    const {files} = installed;
    if (!files) return null;
    const child = studioDocument(files["studio.html"], generationType);
    function source(element, attr) {
      const path = element.getAttribute(attr).split("?")[0];
      if (!Object.hasOwn(files, path)) throw Error("工作台资源缺失，请重新下载模块。");
      return files[path];
    }
    // The Dashboard and studio are both sandboxed. Keep dependencies in srcdoc
    // and execute deferred scripts in their original order after the markup.
    for (const link of child.querySelectorAll('link[rel="stylesheet"][href]')) {
      const style = child.createElement("style");
      style.textContent = source(link, "href").replace(/url\(\s*(["']?)room\.webp\1\s*\)/g,
        'url("data:image/webp;base64,' + files["studio/room.webp"] + '")');
      link.replaceWith(style);
    }
    for (const original of child.querySelectorAll("script[src]")) {
      const script = child.createElement("script");
      script.textContent = source(original, "src").replace(/<\/script/gi, "<\\/script");
      original.remove();
      child.body.append(script);
    }
    return "<!doctype html>" + child.documentElement.outerHTML;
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

  function open({focusId = ""} = {}) {
    if (managerPromise) return managerPromise;
    const dialog = element("dialog", "cottage-module-dialog");
    dialog.setAttribute("aria-label", "小屋可选模块管理");
    const shell = element("div", "cottage-module-shell");
    const header = element("header", "cottage-module-header");
    const heading = document.createElement("div");
    const headingTitle = element("h2", "", focusId ? "下载角色动画工作台" : "可选模块");
    const headingDesc = element("p", "", focusId ? "首次使用需要下载，完成后自动打开工作台。" : "模块保存在 AstrBot，使用同一账号即可共享。");
    heading.append(headingTitle, headingDesc);
    const close = button("cottage-module-close", "×", () => dialog.close());
    close.setAttribute("aria-label", "关闭模块管理");
    header.append(heading, close);
    const list = element("div", "cottage-module-list");
    const feedback = element("p", "cottage-module-feedback");
    feedback.setAttribute("role", "status");
    const footer = element("footer", "cottage-module-footer");
    const refresh = button("cottage-module-refresh", "检查更新", refreshCatalog);
    footer.append(element("small", "", "移除模块会保留已保存的角色、模板和草稿。"), refresh);
    shell.append(header, list, feedback, footer);
    dialog.append(shell);
    document.body.append(dialog);

    let installed = null;
    let available = {};
    let busy = false;
    let installedId;
    function message(text, error = false) {
      feedback.textContent = text;
      feedback.classList.toggle("is-error", error);
    }
    function render() {
      list.replaceChildren();
      refresh.disabled = busy;
      if (!installed) return;
      for (const {id, name, description} of definitions) {
        if (focusId && focusId !== id) continue;
        const local = installed[id];
        const remote = available[id];
        const card = element("article", "cottage-module-card");
        const copy = document.createElement("div");
        const actions = element("div", "cottage-module-actions");
        let status = local ? "已安装 v" + local.version : "尚未安装";
        if (local?.damaged) status = "模块文件损坏，请重新下载";
        const update = !!(local?.version && remote?.version && compareVersions(remote.version, local.version) > 0);
        if (focusId && id === focusId) {
          headingTitle.textContent = !local ? "下载" + name : update ? "更新" + name : name;
          headingDesc.textContent = !local
            ? "首次使用需要下载，完成后自动打开工作台。"
            : update
              ? "已有新版本可用，更新后自动保留已保存的模板和草稿。"
              : "当前已是最新版本，也可按需重新下载校验。";
        }
        if (update) status += " → v" + remote.version;
        else if (!local && remote) status += " · v" + remote.version;
        const bytes = remote?.total_size || local?.total_size;
        if (bytes) status += " · " + (bytes / 1048576).toFixed(1) + " MiB";
        copy.append(element("h3", "", name), element("p", "", description),
          element("p", "cottage-module-status", status));
        if (remote) {
          const label = !local ? "下载模块" : update ? "更新模块" : "重新下载";
          actions.append(button("cottage-module-action", label, () => change(id, name, "install")));
        }
        if (local && !focusId) {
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
        updateCache.delete(id);
        if (id === "misans-fonts") await applyCachedFonts();
        message(name + (installing ? "已安装" : "已移除"));
        if (installing && id === focusId && dialog.open) {
          installedId = id;
          dialog.close();
        }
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
      message("正在检查模块版本…");
      try {
        ({installed} = await request("GET"));
        refresh.textContent = "检查更新";
        render();
        ({installed, available} = await request("GET", {refresh: "1"}));
        message(focusId && !available[focusId] ? "仓库暂未提供此模块。" : "");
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
        resolve({installedId});
      }, {once: true});
    });
    void refreshCatalog();
    return managerPromise;
  }

  window.addEventListener("load", () => {
    void applyCachedFonts().catch(error => console.warn("[MiSans]", error.message));
  }, {once: true});
  return {open, buildStudioDocument, checkUpdate, compareVersions};
})();
