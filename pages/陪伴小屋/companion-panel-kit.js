/* 陪伴小屋轻量公共前端底座（零依赖、零构建）。
 *
 * 提供四组渐进可复用的底层原语，避免各业务面板重复手写竞态、卸载清理、焦点回退与懒加载：
 *   1. createMountGuard(root)         — 面板挂载生命周期守卫（mountToken + AbortSignal + 自动清理）
 *   2. createLatestRequestGuard()     — 最新请求守卫（AbortController + 单调 reqSeq 防异步错位覆写）
 *   3. createFocusReturn / trapFocus  — 弹层/抽屉统一焦点回退与键盘焦点环控制
 *   4. assets                         — 浏览器原生经典脚本按需懒加载器（强缓存 ?v= + asset_token 自动续签）
 */
(function (global) {
  "use strict";

  const FOCUSABLE_SELECTOR = [
    "a[href]",
    "button:not([disabled])",
    "input:not([disabled]):not([type='hidden'])",
    "select:not([disabled])",
    "textarea:not([disabled])",
    "[tabindex]:not([tabindex='-1'])",
  ].join(", ");

  function createAbortController() {
    if (typeof global.AbortController === "function") {
      return new global.AbortController();
    }
    const listeners = new Set();
    const signal = {
      aborted: false,
      reason: undefined,
      addEventListener(type, listener) {
        if (type === "abort" && typeof listener === "function") listeners.add(listener);
      },
      removeEventListener(type, listener) {
        if (type === "abort") listeners.delete(listener);
      },
    };
    return {
      signal,
      abort(reason) {
        if (signal.aborted) return;
        signal.aborted = true;
        signal.reason = reason === undefined ? Object.assign(new Error("The operation was aborted."), { name: "AbortError" }) : reason;
        for (const fn of [...listeners]) {
          try { fn(); } catch (_) {}
        }
        listeners.clear();
      },
    };
  }

  function isAbortError(error) {
    if (!error) return false;
    return error.name === "AbortError" || error.code === "ABORT_ERR" || error.code === "aborted";
  }

  function normalizeRelativePath(endpoint, hostPrefix = "astrbot_plugin_private_companion") {
    let text = String(endpoint || "").trim();
    if (!text) return "";
    const prefix = String(hostPrefix || "").replace(/^\/+|\/+$/g, "");
    if (prefix) {
      const bare = text.replace(/^\/+/, "");
      if (bare === prefix) return "";
      if (bare.startsWith(prefix + "/")) text = bare.slice(prefix.length + 1);
    }
    return text.replace(/^\/+/, "");
  }

  function createLatestRequestGuard() {
    const channels = new Map();

    function getChannel(key) {
      const name = String(key || "default");
      let entry = channels.get(name);
      if (!entry) {
        entry = { seq: 0, controller: null };
        channels.set(name, entry);
      }
      return entry;
    }

    function begin(key = "default") {
      const entry = getChannel(key);
      if (entry.controller) {
        try { entry.controller.abort(); } catch (_) {}
      }
      const seq = ++entry.seq;
      const controller = createAbortController();
      entry.controller = controller;
      const isLatest = () => entry.seq === seq && !controller.signal.aborted;
      const finish = () => {
        if (entry.controller === controller) entry.controller = null;
      };
      return { seq, signal: controller.signal, isLatest, abort: () => controller.abort(), finish };
    }

    async function run(keyOrTask, maybeTask) {
      const hasKey = typeof keyOrTask === "string";
      const key = hasKey ? keyOrTask : "default";
      const task = hasKey ? maybeTask : keyOrTask;
      if (typeof task !== "function") throw new TypeError("request guard task must be a function");
      const ticket = begin(key);
      try {
        const value = await task({ signal: ticket.signal, seq: ticket.seq, isLatest: ticket.isLatest });
        if (!ticket.isLatest()) return { stale: true, aborted: ticket.signal.aborted, seq: ticket.seq, value: undefined };
        return { stale: false, aborted: false, seq: ticket.seq, value };
      } catch (error) {
        if (!ticket.isLatest() || isAbortError(error)) {
          return { stale: true, aborted: true, seq: ticket.seq, value: undefined, error };
        }
        throw error;
      } finally {
        ticket.finish();
      }
    }

    function cancel(key = "default") {
      const entry = channels.get(String(key || "default"));
      if (!entry) return;
      entry.seq += 1;
      if (entry.controller) {
        const current = entry.controller;
        entry.controller = null;
        try { current.abort(); } catch (_) {}
      }
    }

    function cancelAll() {
      for (const key of [...channels.keys()]) cancel(key);
    }

    return { begin, run, cancel, cancelAll, isAbortError };
  }

  let mountSequence = 0;

  function createMountGuard(root = null) {
    const token = ++mountSequence;
    const controller = createAbortController();
    const cleanups = new Set();
    let disposed = false;

    function isActive() {
      if (disposed || controller.signal.aborted) return false;
      if (root && typeof root === "object" && "isConnected" in root && root.isConnected === false) return false;
      return true;
    }

    function track(fn) {
      if (typeof fn !== "function") return () => {};
      if (disposed) {
        try { fn(); } catch (_) {}
        return () => {};
      }
      cleanups.add(fn);
      return () => {
        if (!cleanups.delete(fn)) return;
        try { fn(); } catch (_) {}
      };
    }

    function on(target, type, handler, options) {
      if (!target || typeof target.addEventListener !== "function" || typeof handler !== "function") return () => {};
      if (disposed) return () => {};
      const wrapped = (event) => {
        if (!isActive()) return;
        return handler(event);
      };
      const baseOptions = typeof options === "boolean" ? { capture: options } : (options ? { ...options } : {});
      let usedSignal = false;
      try {
        target.addEventListener(type, wrapped, { ...baseOptions, signal: controller.signal });
        usedSignal = true;
      } catch (_) {
        target.addEventListener(type, wrapped, options);
      }
      return track(() => {
        if (!usedSignal && typeof target.removeEventListener === "function") {
          try { target.removeEventListener(type, wrapped, options); } catch (_) {}
        }
      });
    }

    function timeout(fn, ms) {
      if (disposed || typeof fn !== "function" || typeof global.setTimeout !== "function") return null;
      let id = null;
      const release = track(() => {
        if (id !== null && typeof global.clearTimeout === "function") {
          global.clearTimeout(id);
          id = null;
        }
      });
      id = global.setTimeout(() => {
        id = null;
        cleanups.delete(release);
        if (isActive()) fn();
      }, ms);
      return release;
    }

    function interval(fn, ms) {
      if (disposed || typeof fn !== "function" || typeof global.setInterval !== "function") return null;
      let id = global.setInterval(() => {
        if (!isActive()) {
          release();
          return;
        }
        fn();
      }, ms);
      const release = track(() => {
        if (id !== null && typeof global.clearInterval === "function") {
          global.clearInterval(id);
          id = null;
        }
      });
      return release;
    }

    function raf(fn) {
      if (disposed || typeof fn !== "function") return null;
      if (typeof global.requestAnimationFrame !== "function") return timeout(() => fn(Date.now()), 0);
      let id = null;
      const release = track(() => {
        if (id !== null && typeof global.cancelAnimationFrame === "function") {
          global.cancelAnimationFrame(id);
          id = null;
        }
      });
      id = global.requestAnimationFrame((ts) => {
        id = null;
        if (isActive()) fn(ts);
      });
      return release;
    }

    function observe(observer) {
      if (!observer || typeof observer.disconnect !== "function") return observer;
      track(() => observer.disconnect());
      return observer;
    }

    function createRequestGuard() {
      const req = createLatestRequestGuard();
      track(() => req.cancelAll());
      return req;
    }

    function dispose() {
      if (disposed) return;
      disposed = true;
      try { controller.abort(); } catch (_) {}
      for (const fn of [...cleanups]) {
        try { fn(); } catch (_) {}
      }
      cleanups.clear();
    }

    return {
      token,
      root,
      signal: controller.signal,
      isActive,
      track,
      on,
      timeout,
      interval,
      raf,
      observe,
      createRequestGuard,
      dispose,
    };
  }

  function isFocusableElement(node) {
    if (!node || typeof node.focus !== "function") return false;
    if (node.disabled === true || node.hidden === true) return false;
    if ("isConnected" in node && node.isConnected === false) return false;
    if (typeof node.getAttribute === "function" && node.getAttribute("aria-hidden") === "true") return false;
    return true;
  }

  function focusSafely(node, { preventScroll = false } = {}) {
    if (!isFocusableElement(node)) return false;
    try {
      node.focus({ preventScroll: Boolean(preventScroll) });
      return true;
    } catch (_) {
      try {
        node.focus();
        return true;
      } catch (__) {
        return false;
      }
    }
  }

  function resolveElement(target) {
    if (!target) return null;
    if (typeof target === "function") return target() || null;
    if (typeof target === "string") return global.document?.querySelector?.(target) || null;
    return target;
  }

  function createFocusReturn(trigger = null, { fallback = "#shellPanel", preventScroll = false } = {}) {
    const captured = resolveElement(trigger) || global.document?.activeElement || null;
    let restored = false;

    function restore(overrideFallback) {
      if (restored) return false;
      restored = true;
      if (focusSafely(captured, { preventScroll })) return true;
      const fb = resolveElement(overrideFallback !== undefined ? overrideFallback : fallback)
        || global.document?.querySelector?.("main")
        || global.document?.body;
      if (fb && typeof fb.focus === "function") {
        if (typeof fb.hasAttribute === "function" && !fb.hasAttribute("tabindex") && !isFocusableElement(fb)) {
          try { fb.tabIndex = -1; } catch (_) {}
        }
        return focusSafely(fb, { preventScroll });
      }
      return false;
    }

    return { captured, restore };
  }

  function focusFirst(container, { preventScroll = false } = {}) {
    const host = resolveElement(container);
    if (!host) return false;
    const candidates = typeof host.querySelectorAll === "function"
      ? [...host.querySelectorAll(FOCUSABLE_SELECTOR)]
      : [];
    for (const node of candidates) {
      if (focusSafely(node, { preventScroll })) return true;
    }
    return focusSafely(host, { preventScroll });
  }

  function trapFocus(container, { signal, onEscape } = {}) {
    const host = resolveElement(container);
    if (!host || typeof host.addEventListener !== "function") return () => {};
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        if (typeof onEscape === "function") {
          event.preventDefault?.();
          onEscape(event);
        }
        return;
      }
      if (event.key !== "Tab") return;
      const items = typeof host.querySelectorAll === "function"
        ? [...host.querySelectorAll(FOCUSABLE_SELECTOR)].filter(isFocusableElement)
        : [];
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      const active = global.document?.activeElement;
      if (event.shiftKey && (active === first || !host.contains?.(active))) {
        event.preventDefault?.();
        focusSafely(last);
      } else if (!event.shiftKey && active === last) {
        event.preventDefault?.();
        focusSafely(first);
      }
    };
    let usedSignal = false;
    if (signal) {
      try {
        host.addEventListener("keydown", onKeyDown, { signal });
        usedSignal = true;
      } catch (_) {
        host.addEventListener("keydown", onKeyDown);
      }
    } else {
      host.addEventListener("keydown", onKeyDown);
    }
    return () => {
      if (!usedSignal && typeof host.removeEventListener === "function") {
        try { host.removeEventListener("keydown", onKeyDown); } catch (_) {}
      }
    };
  }

  /* === 浏览器原生零构建脚本按需懒加载器 ===
   * 配合 index.html <template id="companion-lazy-assets"> 中的 data-lazy-group 脚本：
   *   - 宿主重写 HTML 时自动注入插件路径与 asset_token；
   *   - tools/sync_framework_page.py 自动维护 12 位 SHA-256 ?v= 强缓存哈希；
   *   - 惰性模板在首屏不执行这些非首屏重型脚本，启动后由 hydrateLazyTemplate() 登记其最终地址；
   *   - 进入对应标签页或触发全局搜索跳转时，按原始依赖顺序串行拉取并幂等去重；
   *   - 若带 asset_token 的地址因凭证过期失败，自动复用宿主 page/workspace-entry 续签重试一次。
   */
  const lazyRegistry = new Map();
  const lazyLoaded = new Set();
  const lazyLoadedKeys = new Set();
  const lazyInFlight = new Map();
  const preloadedUrls = new Set();

  function normalizeEntries(entries) {
    const list = [];
    const seen = new Set();
    for (const item of entries || []) {
      const src = typeof item === "string" ? item : item?.src;
      if (typeof src !== "string" || !src.trim()) continue;
      const key = typeof item === "object" && item?.key ? String(item.key) : src;
      if (seen.has(key)) continue;
      seen.add(key);
      const loaded = Boolean((typeof item === "object" && item?.loaded) || lazyLoadedKeys.has(key));
      list.push({ src: src.trim(), key, loaded });
    }
    return list;
  }

  function registerLazyGroup(group, entries) {
    const name = String(group || "").trim();
    if (!name) return 0;
    const normalized = normalizeEntries(entries);
    if (!normalized.length) return 0;
    const existing = lazyRegistry.get(name) || [];
    const merged = normalizeEntries([...existing, ...normalized]);
    lazyRegistry.set(name, merged);
    return merged.length;
  }

  function hydrateLazyTemplate(templateId = "companion-lazy-assets") {
    const doc = global.document;
    if (!doc || typeof doc.getElementById !== "function") return 0;
    const tpl = doc.getElementById(templateId);
    const nodes = tpl?.content?.childNodes;
    if (!nodes || !nodes.length) return 0;
    const queue = (global.__companionLazyScripts = global.__companionLazyScripts || {});
    let count = 0;
    for (const node of Array.from(nodes)) {
      if (!node || node.nodeType !== 1 || String(node.tagName || "").toUpperCase() !== "SCRIPT") continue;
      const lazyGroup = typeof node.getAttribute === "function" ? node.getAttribute("data-lazy-group") : "";
      const src = (typeof node.getAttribute === "function" ? node.getAttribute("src") : "") || node.src || "";
      if (!lazyGroup || !src) continue;
      const key = (typeof node.getAttribute === "function" && node.getAttribute("data-lazy-key")) || src;
      if (!Array.isArray(queue[lazyGroup])) queue[lazyGroup] = [];
      if (!queue[lazyGroup].some(item => item && item.key === key)) {
        queue[lazyGroup].push({ src, key });
      }
      registerLazyGroup(lazyGroup, queue[lazyGroup]);
      count += 1;
    }
    return count;
  }

  function drainPendingRegistrations() {
    hydrateLazyTemplate();
    const pending = global.__companionLazyScripts;
    if (!pending || typeof pending !== "object") return 0;
    let total = 0;
    for (const [group, entries] of Object.entries(pending)) {
      total += registerLazyGroup(group, entries);
    }
    return total;
  }

  function hasAssetToken(url) {
    try {
      const base = global.location?.href || "http://localhost/";
      return new URL(url, base).searchParams.has("asset_token");
    } catch (_) {
      return /[?&]asset_token=/.test(String(url || ""));
    }
  }

  function appendClassicScript(src, group, key) {
    const doc = global.document;
    if (!doc || typeof doc.createElement !== "function" || !doc.head) {
      return Promise.reject(new Error("lazy_loader_dom_unavailable"));
    }
    return new Promise((resolve, reject) => {
      const script = doc.createElement("script");
      script.src = src;
      script.async = false;
      script.defer = false;
      if (typeof script.setAttribute === "function") {
        script.setAttribute("data-companion-lazy-loaded", group);
        if (key) script.setAttribute("data-lazy-key", key);
      }
      script.onload = () => resolve(src);
      script.onerror = () => {
        try { script.remove?.(); } catch (_) {}
        const err = new Error(`lazy_script_load_failed:${key || src}`);
        err.code = "lazy_script_load_failed";
        err.group = group;
        err.src = src;
        reject(err);
      };
      doc.head.appendChild(script);
    });
  }

  async function loadEntryWithRetry(entry, group, refreshUrl) {
    try {
      return await appendClassicScript(entry.src, group, entry.key);
    } catch (firstError) {
      if (typeof refreshUrl === "function" && hasAssetToken(entry.src)) {
        const refreshed = await refreshUrl(entry.src);
        if (typeof refreshed === "string" && refreshed) {
          entry.src = refreshed;
          return await appendClassicScript(refreshed, group, entry.key);
        }
      }
      throw firstError;
    }
  }

  function ensureLazyGroup(group, options = {}) {
    drainPendingRegistrations();
    const name = String(group || "").trim();
    if (!name) return Promise.resolve({ loaded: true, group: name, count: 0 });
    if (lazyLoaded.has(name)) {
      return Promise.resolve({ loaded: true, group: name, cached: true, count: (lazyRegistry.get(name) || []).length });
    }
    const entries = lazyRegistry.get(name);
    if (!entries || !entries.length) {
      /* 未登记按需脚本（例如老模板或 VM 静态测试已同步加载全部脚本）：直接视为已就绪。 */
      return Promise.resolve({ loaded: true, group: name, noop: true, count: 0 });
    }
    if (lazyInFlight.has(name)) return lazyInFlight.get(name);

    const refreshUrl = typeof options.refreshUrl === "function"
      ? options.refreshUrl
      : (typeof global.CompanionProduct?.refreshAssetUrl === "function"
        ? (src) => global.CompanionProduct.refreshAssetUrl(src)
        : null);

    const promise = (async () => {
      for (const entry of entries) {
        if (entry.loaded || lazyLoadedKeys.has(entry.key)) {
          entry.loaded = true;
          continue;
        }
        await loadEntryWithRetry(entry, name, refreshUrl);
        entry.loaded = true;
        lazyLoadedKeys.add(entry.key);
      }
      lazyLoaded.add(name);
      lazyInFlight.delete(name);
      try {
        if (typeof global.dispatchEvent === "function" && typeof global.CustomEvent === "function") {
          global.dispatchEvent(new global.CustomEvent("companion:lazy-group-ready", { detail: { group: name } }));
        }
      } catch (_) {}
      return { loaded: true, group: name, cached: false, count: entries.length };
    })().catch((error) => {
      lazyInFlight.delete(name);
      throw error;
    });

    lazyInFlight.set(name, promise);
    return promise;
  }

  function preloadLazyGroup(group) {
    drainPendingRegistrations();
    const name = String(group || "").trim();
    if (!name || lazyLoaded.has(name) || lazyInFlight.has(name)) return 0;
    const entries = lazyRegistry.get(name);
    const doc = global.document;
    if (!entries || !entries.length || !doc || typeof doc.createElement !== "function" || !doc.head) return 0;
    let added = 0;
    for (const entry of entries) {
      if (entry.loaded || lazyLoadedKeys.has(entry.key) || preloadedUrls.has(entry.src)) continue;
      preloadedUrls.add(entry.src);
      const link = doc.createElement("link");
      link.rel = "preload";
      link.as = "script";
      link.href = entry.src;
      if (typeof link.setAttribute === "function") link.setAttribute("data-lazy-preload", name);
      doc.head.appendChild(link);
      added += 1;
    }
    return added;
  }

  function isGroupLoaded(group) {
    drainPendingRegistrations();
    const name = String(group || "").trim();
    if (!name) return true;
    if (lazyLoaded.has(name)) return true;
    const entries = lazyRegistry.get(name);
    return !entries || entries.length === 0;
  }

  function getLazyStatus() {
    drainPendingRegistrations();
    const groups = {};
    for (const [name, entries] of lazyRegistry.entries()) {
      groups[name] = {
        total: entries.length,
        loaded: lazyLoaded.has(name),
        loading: lazyInFlight.has(name),
      };
    }
    return groups;
  }

  const assets = {
    registerLazyGroup,
    ensureLazyGroup,
    preloadLazyGroup,
    isGroupLoaded,
    getLazyStatus,
    drainPendingRegistrations,
    hydrateLazyTemplate,
  };

  drainPendingRegistrations();
  if (global.document && typeof global.document.addEventListener === "function") {
    global.document.addEventListener("DOMContentLoaded", () => {
      drainPendingRegistrations();
    }, { once: true });
  }

  global.CompanionPanelKit = Object.freeze({
    createMountGuard,
    createLatestRequestGuard,
    isAbortError,
    createFocusReturn,
    focusFirst,
    trapFocus,
    normalizeRelativePath,
    assets,
  });
})(typeof window !== "undefined" ? window : globalThis);
