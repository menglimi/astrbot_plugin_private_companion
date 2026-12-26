/* 左上角自定义品牌图标：零闪烁水合、交互式正方形裁剪预览弹窗与全局同步。 */
"use strict";
window.CompanionBrandIcon = (() => {
  const MAX_BYTES = 2 * 1024 * 1024;
  const MAX_CACHE_DATA_URL_CHARS = 262144;
  const CACHE_KEY = "companion-v2-brand-icon-cache";
  const EXPORT_SIZE = 256;
  const ALLOWED_MIMES = new Set(["image/png", "image/jpeg", "image/webp", "image/gif"]);
  const HOUSE_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>';
  const CAMERA_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 4h-5L7 7H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3l-2.5-3z"/><circle cx="12" cy="13" r="3"/></svg>';
  const CLOSE_SVG = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>';

  const esc = value => String(value ?? "").replace(/[&<>"']/g,
    ch => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));

  const subscribers = new Set();
  let state = {
    loaded: false,
    hydratedFromCache: false,
    custom: false,
    updated_at: "",
    mime: "",
    size: 0,
    url: "",
    data_url: "",
  };
  let loadPromise = null;
  let dialogEl = null;
  let returnFocusEl = null;
  let boundBrandEl = null;
  let lastRenderedKey = "";
  let decodeTicket = 0;

  /* 裁剪工作台状态 */
  let draft = {
    img: null,
    naturalW: 0,
    naturalH: 0,
    rawDataUrl: "",
    mime: "",
    fileName: "",
    fileSize: 0,
    isAnimatedGif: false,
    zoom: 1,
    panX: 0,
    panY: 0,
    dragging: false,
    dragStartX: 0,
    dragStartY: 0,
    dragPanX: 0,
    dragPanY: 0,
    busy: false,
    status: "",
    error: "",
  };

  function productApi() {
    return window.CompanionProduct || null;
  }

  function notifyToast(message) {
    if (!message) return;
    if (typeof window.CompanionToast === "function") { window.CompanionToast(message); return; }
    if (typeof window.toast === "function") { window.toast(message); return; }
    const el = typeof document !== "undefined" ? document.getElementById("toast") : null;
    if (el) {
      el.textContent = message;
      el.classList?.add?.("show");
      clearTimeout(el._brandIconToastTimer);
      el._brandIconToastTimer = setTimeout(() => el.classList?.remove?.("show"), 2600);
    }
  }

  const BRAND_ICON_ERRORS = {
    brand_icon_invalid: "图片格式或裁剪数据无效，请重新选择 PNG、JPEG、WebP 或 GIF 图片。",
    brand_icon_too_large: "图片体积超出上限，请缩小裁剪范围或换一张较小的图片。",
    brand_icon_type_invalid: "暂不支持该图片格式，请选择 PNG、JPEG、WebP 或 GIF。",
    brand_icon_request_invalid: "图标上传请求无效，请刷新页面后重试。",
    brand_icon_not_found: "当前尚未设置自定义品牌图标。",
    brand_icon_unavailable: "品牌图标存储暂不可用，请检查数据目录权限后重试。",
  };

  function brandIconErrorText(error, fallback) {
    const code = error?.code || error?.data?.code || "";
    if (code && BRAND_ICON_ERRORS[code]) return BRAND_ICON_ERRORS[code];
    return error?.message || fallback;
  }

  function safeImageDataUrl(value) {
    const raw = String(value || "").trim();
    return /^data:image\/(?:png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+$/i.test(raw) ? raw : "";
  }

  function readCachedMeta() {
    try {
      const preloaded = typeof window !== "undefined" ? window.__companionBrandIconCache : null;
      if (preloaded && typeof preloaded === "object") return preloaded;
    } catch (_) {}
    try {
      const raw = typeof localStorage !== "undefined" ? localStorage.getItem(CACHE_KEY) : null;
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" ? parsed : null;
    } catch (_) {
      return null;
    }
  }

  function writeCachedMeta(metaState) {
    const payload = metaState.custom && metaState.data_url && metaState.data_url.length <= MAX_CACHE_DATA_URL_CHARS
      ? {
          state: "custom",
          src: metaState.data_url,
          version: metaState.updated_at || metaState.url || "",
          updatedAt: metaState.updated_at || "",
        }
      : {
          state: metaState.custom ? "loading" : "default",
          src: "",
          version: metaState.updated_at || "",
          updatedAt: metaState.updated_at || "",
        };
    try {
      if (typeof window !== "undefined") window.__companionBrandIconCache = payload;
    } catch (_) {}
    try {
      if (typeof localStorage !== "undefined") {
        if (payload.state === "loading") localStorage.removeItem(CACHE_KEY);
        else localStorage.setItem(CACHE_KEY, JSON.stringify(payload));
      }
    } catch (_) {}
  }

  function clearCachedMeta() {
    try { if (typeof window !== "undefined") window.__companionBrandIconCache = null; } catch (_) {}
    try { if (typeof localStorage !== "undefined") localStorage.removeItem(CACHE_KEY); } catch (_) {}
  }

  function setRootBrandIconState(nextState) {
    if (typeof document === "undefined" || !document.documentElement?.dataset) return;
    document.documentElement.dataset.brandIconState = nextState;
  }

  function hydrateFromCache() {
    const cached = readCachedMeta();
    if (!cached) {
      setRootBrandIconState("loading");
      return;
    }
    if (cached.state === "custom") {
      const dataUrl = safeImageDataUrl(cached.src);
      if (dataUrl) {
        state = {
          loaded: false,
          hydratedFromCache: true,
          custom: true,
          updated_at: typeof cached.updatedAt === "string" ? cached.updatedAt : "",
          mime: "",
          size: 0,
          url: "",
          data_url: dataUrl,
        };
        setRootBrandIconState("custom");
        return;
      }
      clearCachedMeta();
    } else if (cached.state === "default") {
      state = {
        ...state,
        loaded: false,
        hydratedFromCache: true,
        custom: false,
        data_url: "",
      };
      setRootBrandIconState("default");
      return;
    }
    setRootBrandIconState("loading");
  }

  function formatSize(bytes) {
    const n = Number(bytes) || 0;
    if (n <= 0) return "";
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function formatLocalTime(iso) {
    const raw = String(iso || "").trim();
    if (!raw) return "";
    const date = new Date(raw);
    if (Number.isNaN(date.getTime())) return raw;
    try {
      const parts = Object.fromEntries(
        new Intl.DateTimeFormat("zh-CN", {
          year: "numeric", month: "2-digit", day: "2-digit",
          hour: "2-digit", minute: "2-digit", hourCycle: "h23",
        }).formatToParts(date).filter(p => p.type !== "literal").map(p => [p.type, p.value]),
      );
      if (parts.year && parts.month && parts.day && parts.hour && parts.minute) {
        return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}`;
      }
    } catch (_) {}
    return raw.slice(0, 16).replace("T", " ");
  }

  function snapshot() {
    return { ...state };
  }

  function emit() {
    applyToDom();
    const snap = snapshot();
    for (const fn of subscribers) {
      try { fn(snap); } catch (_) {}
    }
  }

  function applyMeta(payload) {
    const custom = payload?.custom === true;
    const dataUrl = custom ? safeImageDataUrl(payload?.data_url) : "";
    const resolvedCustom = Boolean(custom && dataUrl);
    const unchanged = state.custom === resolvedCustom
      && state.data_url === dataUrl
      && state.updated_at === (resolvedCustom && typeof payload?.updated_at === "string" ? payload.updated_at : "");
    state = {
      loaded: true,
      hydratedFromCache: false,
      custom: resolvedCustom,
      updated_at: resolvedCustom && typeof payload?.updated_at === "string" ? payload.updated_at : "",
      mime: resolvedCustom && typeof payload?.mime === "string" ? payload.mime : "",
      size: resolvedCustom && Number.isFinite(Number(payload?.size)) ? Number(payload.size) : 0,
      url: resolvedCustom && typeof payload?.url === "string" ? payload.url : "",
      data_url: dataUrl,
    };
    writeCachedMeta(state);
    setRootBrandIconState(resolvedCustom ? "custom" : "default");
    if (unchanged && lastRenderedKey) {
      /* 缓存命中且服务端版本完全一致：跳过 DOM 变更，零闪烁、零重绘。 */
      applyToDom({ skipIfUnchanged: true });
      const snap = snapshot();
      for (const fn of subscribers) {
        try { fn(snap); } catch (_) {}
      }
      return snap;
    }
    emit();
    return snapshot();
  }

  async function apiCall(method, endpoint, body = null) {
    const api = productApi();
    if (api && typeof api.request === "function") {
      return api.unwrap ? api.unwrap(await api.request(method, endpoint, body)) : await api.request(method, endpoint, body);
    }
    const bridge = api?.bridgeNow?.() || window.AstrBotPluginPage;
    if (bridge) {
      const wrapped = method === "GET"
        ? await bridge.apiGet(endpoint)
        : await bridge.apiPost(endpoint, body || {});
      if (wrapped?.status === "error") {
        const err = new Error(wrapped.reason || wrapped.message || "请求失败");
        err.code = wrapped.data?.code || wrapped.message || "brand_icon_error";
        throw err;
      }
      return wrapped?.data ?? wrapped;
    }
    throw new Error("页面连接尚未就绪，请稍后重试。");
  }

  let loadedFromServer = false;
  async function load({ force = false } = {}) {
    if (loadPromise && !force) return loadPromise;
    if (loadedFromServer && !force) return snapshot();
    loadPromise = apiCall("GET", "brand-icon/meta")
      .then(data => {
        loadedFromServer = true;
        return applyMeta(data || {});
      })
      .catch(() => {
        state = { ...state, loaded: true, hydratedFromCache: false };
        setRootBrandIconState(state.custom && state.data_url ? "custom" : "default");
        emit();
        return snapshot();
      })
      .finally(() => { loadPromise = null; });
    return loadPromise;
  }

  function isHomeReturnActive(symbol) {
    const brand = typeof symbol?.closest === "function"
      ? symbol.closest("#railBrand")
      : (typeof document !== "undefined" && typeof document.getElementById === "function"
        ? document.getElementById("railBrand")
        : null);
    const homeShell = typeof document !== "undefined" && typeof document.getElementById === "function"
      ? document.getElementById("homeShell")
      : null;
    return {
      brand,
      away: brand?.dataset?.homeReturn === "true"
        || homeShell?.dataset?.away === "true"
        || Boolean(window.CompanionShell?.section),
    };
  }

  function bindBrandSymbol(symbol) {
    if (!symbol || symbol === boundBrandEl) return;
    boundBrandEl = symbol;
    symbol.setAttribute("role", "button");
    symbol.setAttribute("tabindex", "0");
    symbol.setAttribute("title", "点击自定义左上角图标");
    symbol.setAttribute("aria-label", "点击自定义陪伴小屋左上角图标");
    symbol.dataset.brandIconTrigger = "true";
    symbol.addEventListener("click", event => {
      const { away } = isHomeReturnActive(symbol);
      if (away) return;
      event.preventDefault();
      event.stopPropagation();
      openModal(symbol);
    });
    symbol.addEventListener("keydown", event => {
      if (event.key !== "Enter" && event.key !== " ") return;
      const { brand, away } = isHomeReturnActive(symbol);
      if (away) {
        if (brand && typeof brand.click === "function") {
          event.preventDefault();
          event.stopPropagation();
          brand.click();
        }
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      openModal(symbol);
    });
  }

  function mountCustomImage(symbol, dataUrl, { fade = false } = {}) {
    symbol.classList.remove("is-brand-loading");
    symbol.classList.add("has-custom-icon");
    symbol.dataset.brandRenderedSrc = dataUrl;
    const imgState = fade ? "entering" : "ready";
    symbol.innerHTML = `<img class="brand-symbol-img" data-brand-img-state="${imgState}" src="${esc(dataUrl)}" alt="陪伴小屋图标"><span class="brand-symbol-edit" aria-hidden="true">${CAMERA_SVG}</span>`;
    const imgEl = symbol.querySelector?.(".brand-symbol-img");
    if (imgEl) {
      imgEl.onerror = () => {
        clearCachedMeta();
        state = { ...state, loaded: true, custom: false, data_url: "", updated_at: "", url: "" };
        setRootBrandIconState("default");
        lastRenderedKey = "";
        applyToDom();
      };
      if (fade && typeof requestAnimationFrame === "function") {
        requestAnimationFrame(() => {
          if (imgEl.dataset) imgEl.dataset.brandImgState = "ready";
        });
      }
    }
  }

  function applyToDom({ skipIfUnchanged = false } = {}) {
    if (typeof document === "undefined") return;
    const isColdLoading = !state.loaded && !state.hydratedFromCache;
    const desiredKey = isColdLoading
      ? "loading"
      : (state.custom && state.data_url ? `custom|${state.data_url}` : "default");

    const brand = document.getElementById("railBrand");
    if (brand && !brand.classList.contains("rail-outfit")) {
      const symbol = brand.querySelector(".brand-symbol");
      if (symbol) {
        bindBrandSymbol(symbol);
        const alreadySameCustom = Boolean(
          state.custom && state.data_url
          && symbol.classList.contains("has-custom-icon")
          && symbol.dataset?.brandRenderedSrc === state.data_url
        );
        if (isColdLoading) {
          setRootBrandIconState("loading");
          symbol.classList.remove("has-custom-icon");
          symbol.classList.add("is-brand-loading");
          lastRenderedKey = "loading";
        } else if (state.custom && state.data_url) {
          setRootBrandIconState("custom");
          if (alreadySameCustom) {
            /* 首帧脚本已注入完全一致的自定义图，仅补齐悬停相机遮罩，绝不重设 img.src。 */
            if (!symbol.querySelector?.(".brand-symbol-edit") && typeof document.createElement === "function") {
              const overlay = document.createElement("span");
              overlay.className = "brand-symbol-edit";
              overlay.setAttribute?.("aria-hidden", "true");
              overlay.innerHTML = CAMERA_SVG;
              symbol.appendChild?.(overlay);
            }
            symbol.classList.remove("is-brand-loading");
          } else if (!(skipIfUnchanged && lastRenderedKey === desiredKey)) {
            const shouldFade = lastRenderedKey === "loading" || Boolean(lastRenderedKey);
            const canOffscreenDecode = typeof Image === "function" && typeof window?.requestAnimationFrame === "function";
            if (canOffscreenDecode && shouldFade) {
              const ticket = ++decodeTicket;
              const expectedSrc = state.data_url;
              const preloader = new Image();
              const commit = () => {
                if (ticket !== decodeTicket) return;
                if (!state.custom || state.data_url !== expectedSrc) return;
                mountCustomImage(symbol, expectedSrc, { fade: true });
                lastRenderedKey = desiredKey;
              };
              preloader.src = expectedSrc;
              if (typeof preloader.decode === "function") {
                preloader.decode().then(commit, commit);
              } else {
                preloader.onload = commit;
                preloader.onerror = commit;
              }
            } else {
              mountCustomImage(symbol, state.data_url, { fade: false });
            }
          }
          lastRenderedKey = desiredKey;
        } else if (!(skipIfUnchanged && lastRenderedKey === "default")) {
          setRootBrandIconState("default");
          symbol.classList.remove("has-custom-icon");
          symbol.classList.remove("is-brand-loading");
          if (symbol.dataset) delete symbol.dataset.brandRenderedSrc;
          symbol.innerHTML = `<i data-lucide="house" aria-hidden="true"></i><span class="brand-symbol-edit" aria-hidden="true">${CAMERA_SVG}</span>`;
          if (typeof window.lucide?.createIcons === "function") {
            const nodes = [...(symbol.querySelectorAll?.("[data-lucide]:not(svg)") || [])];
            window.lucide.createIcons({ nodes, root: { querySelectorAll: s => (s === "[data-lucide]" ? nodes : []) }, attrs: { "aria-hidden": "true" } });
          } else {
            const iconSlot = symbol.querySelector('[data-lucide="house"]');
            if (iconSlot) iconSlot.outerHTML = HOUSE_SVG;
          }
          lastRenderedKey = "default";
        }
      }
    }
    /* 同步「外观与设置」内嵌预览窗中的小屋微图标 */
    for (const mark of document.querySelectorAll?.(".apv-brand-mark") || []) {
      if (isColdLoading) {
        mark.classList.remove("has-custom");
        mark.classList.add("is-brand-loading");
      } else if (state.custom && state.data_url) {
        mark.classList.remove("is-brand-loading");
        const existingImg = mark.querySelector?.("img");
        if (!mark.classList.contains("has-custom") || existingImg?.getAttribute?.("src") !== state.data_url) {
          mark.classList.add("has-custom");
          mark.innerHTML = `<img src="${esc(state.data_url)}" alt="">`;
        }
      } else {
        mark.classList.remove("is-brand-loading");
        if (mark.classList.contains("has-custom") || mark.textContent !== "屋") {
          mark.classList.remove("has-custom");
          mark.textContent = "屋";
        }
      }
    }
  }

  /* ---- 交互式正方形裁剪画布 ---- */
  function resetDraft() {
    draft = {
      img: null, naturalW: 0, naturalH: 0, rawDataUrl: "", mime: "",
      fileName: "", fileSize: 0, isAnimatedGif: false,
      zoom: 1, panX: 0, panY: 0, dragging: false,
      dragStartX: 0, dragStartY: 0, dragPanX: 0, dragPanY: 0,
      busy: false, status: "", error: "",
    };
  }

  function clampPan(stageSize) {
    if (!draft.naturalW || !draft.naturalH) { draft.panX = 0; draft.panY = 0; return; }
    const baseScale = Math.max(stageSize / draft.naturalW, stageSize / draft.naturalH);
    const drawnW = draft.naturalW * baseScale * draft.zoom;
    const drawnH = draft.naturalH * baseScale * draft.zoom;
    const maxX = Math.max(0, (drawnW - stageSize) / 2);
    const maxY = Math.max(0, (drawnH - stageSize) / 2);
    draft.panX = Math.max(-maxX, Math.min(maxX, draft.panX));
    draft.panY = Math.max(-maxY, Math.min(maxY, draft.panY));
  }

  function drawCropCanvas(canvas, size) {
    if (!canvas || !draft.img) return;
    const ctx = canvas.getContext?.("2d");
    if (!ctx) return;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const px = Math.round(size * dpr);
    if (canvas.width !== px || canvas.height !== px) {
      canvas.width = px;
      canvas.height = px;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size, size);
    clampPan(size);
    const baseScale = Math.max(size / draft.naturalW, size / draft.naturalH);
    const drawnW = draft.naturalW * baseScale * draft.zoom;
    const drawnH = draft.naturalH * baseScale * draft.zoom;
    const x = (size - drawnW) / 2 + draft.panX;
    const y = (size - drawnH) / 2 + draft.panY;
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(draft.img, x, y, drawnW, drawnH);
  }

  function exportCroppedDataUrl(stageSize = 260) {
    if (!draft.img) return "";
    /* 动图 GIF 且保持默认裁剪 framing 时保留原始动态 GIF */
    if (draft.isAnimatedGif && draft.zoom === 1 && draft.panX === 0 && draft.panY === 0 && draft.rawDataUrl) {
      return draft.rawDataUrl;
    }
    const out = document.createElement("canvas");
    out.width = EXPORT_SIZE;
    out.height = EXPORT_SIZE;
    const ctx = out.getContext("2d");
    if (!ctx) return draft.rawDataUrl;
    clampPan(stageSize);
    const ratio = EXPORT_SIZE / stageSize;
    const baseScale = Math.max(EXPORT_SIZE / draft.naturalW, EXPORT_SIZE / draft.naturalH);
    const drawnW = draft.naturalW * baseScale * draft.zoom;
    const drawnH = draft.naturalH * baseScale * draft.zoom;
    const x = (EXPORT_SIZE - drawnW) / 2 + draft.panX * ratio;
    const y = (EXPORT_SIZE - drawnH) / 2 + draft.panY * ratio;
    ctx.clearRect(0, 0, EXPORT_SIZE, EXPORT_SIZE);
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(draft.img, x, y, drawnW, drawnH);
    const outMime = draft.mime === "image/jpeg" ? "image/jpeg" : "image/png";
    return out.toDataURL(outMime, outMime === "image/jpeg" ? 0.92 : undefined);
  }

  let previewRafId = 0;

  function drawPreviewBadge(el, stageSize) {
    if (!el) return;
    if (draft.img) {
      el.classList.add("has-custom");
      const size = 64;
      let mini = el.querySelector?.("canvas[data-brand-preview-canvas]");
      if (!mini && typeof document !== "undefined" && typeof document.createElement === "function") {
        mini = document.createElement("canvas");
        mini?.setAttribute?.("data-brand-preview-canvas", "1");
        if (mini) {
          mini.width = size;
          mini.height = size;
          mini.setAttribute?.("aria-label", "图标预览");
          if (mini.style) {
            mini.style.width = "100%";
            mini.style.height = "100%";
            mini.style.display = "block";
            mini.style.objectFit = "cover";
          }
          if (typeof el.appendChild === "function") {
            el.textContent = "";
            el.appendChild(mini);
          }
        }
      }
      const ctx = mini?.getContext?.("2d");
      if (ctx) {
        const ratio = size / stageSize;
        const baseScale = Math.max(size / draft.naturalW, size / draft.naturalH);
        const drawnW = draft.naturalW * baseScale * draft.zoom;
        const drawnH = draft.naturalH * baseScale * draft.zoom;
        const x = (size - drawnW) / 2 + draft.panX * ratio;
        const y = (size - drawnH) / 2 + draft.panY * ratio;
        ctx.clearRect(0, 0, size, size);
        ctx.imageSmoothingEnabled = true;
        ctx.imageSmoothingQuality = "medium";
        ctx.drawImage(draft.img, x, y, drawnW, drawnH);
        return;
      }
      el.innerHTML = `<img src="${esc(draft.rawDataUrl)}" alt="图标预览">`;
      return;
    }
    if (state.custom && state.data_url) {
      el.classList.add("has-custom");
      el.innerHTML = `<img src="${esc(state.data_url)}" alt="图标预览">`;
    } else {
      el.classList.remove("has-custom");
      el.innerHTML = HOUSE_SVG;
    }
  }

  function refreshLivePreviews() {
    if (!dialogEl) return;
    const canvas = dialogEl.querySelector("[data-brand-crop-canvas]");
    const wrap = dialogEl.querySelector("[data-brand-crop-wrap]");
    const stageSize = wrap?.clientWidth || 260;
    if (canvas && draft.img) drawCropCanvas(canvas, stageSize);

    const railBadge = dialogEl.querySelector("[data-brand-preview-rail]");
    const orbBadge = dialogEl.querySelector("[data-brand-preview-orb]");
    drawPreviewBadge(railBadge, stageSize);
    drawPreviewBadge(orbBadge, stageSize);
    const zoomReadout = dialogEl.querySelector("[data-brand-zoom-readout]");
    if (zoomReadout) zoomReadout.textContent = `${draft.zoom.toFixed(2)}×`;
    const zoomInput = dialogEl.querySelector("[data-brand-zoom]");
    if (zoomInput && Number(zoomInput.value) !== draft.zoom) zoomInput.value = String(draft.zoom);
  }

  function scheduleLivePreviews() {
    if (previewRafId) return;
    if (typeof requestAnimationFrame !== "function") {
      refreshLivePreviews();
      return;
    }
    previewRafId = requestAnimationFrame(() => {
      previewRafId = 0;
      refreshLivePreviews();
    });
  }

  function detectAnimatedGif(bytes) {
    if (!bytes || bytes.length < 14) return false;
    if (bytes[0] !== 0x47 || bytes[1] !== 0x49 || bytes[2] !== 0x46) return false;
    let frames = 0;
    for (let i = 13; i < bytes.length - 3; i++) {
      if (bytes[i] === 0x21 && bytes[i + 1] === 0xF9 && bytes[i + 2] === 0x04) {
        frames++;
        if (frames > 1) return true;
      }
    }
    return false;
  }

  const EXT_TO_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
  };

  function resolveClientMime(file) {
    const raw = String(file?.type || "").toLowerCase();
    if (ALLOWED_MIMES.has(raw)) return raw;
    if (raw) return "";
    const name = String(file?.name || "").toLowerCase();
    const matched = Object.keys(EXT_TO_MIME).find(ext => name.endsWith(ext));
    return matched ? EXT_TO_MIME[matched] : "";
  }

  function loadImageFile(file) {
    if (!file) return;
    draft.error = "";
    draft.status = "";
    const mime = resolveClientMime(file);
    if (!ALLOWED_MIMES.has(mime)) {
      draft.error = "仅支持 PNG、JPG、WebP 或 GIF 图片，不支持 SVG 或其他文件。";
      renderModal();
      return;
    }
    if (file.size <= 0 || file.size > MAX_BYTES) {
      draft.error = "图片大小须在 2 MiB 以内，请压缩或换一张图片。";
      renderModal();
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const dataUrl = typeof reader.result === "string" ? reader.result : "";
      if (!safeImageDataUrl(dataUrl)) {
        draft.error = "图片数据格式无法识别，请换一张 PNG / JPG / WebP / GIF。";
        renderModal();
        return;
      }
      const img = new Image();
      img.onload = () => {
        draft.img = img;
        draft.naturalW = img.naturalWidth || img.width || 256;
        draft.naturalH = img.naturalHeight || img.height || 256;
        draft.rawDataUrl = dataUrl;
        draft.mime = mime;
        draft.fileName = file.name || "custom-icon";
        draft.fileSize = file.size;
        draft.zoom = 1;
        draft.panX = 0;
        draft.panY = 0;
        draft.isAnimatedGif = false;
        if (mime === "image/gif" && typeof file.arrayBuffer === "function") {
          file.arrayBuffer().then(buf => {
            draft.isAnimatedGif = detectAnimatedGif(new Uint8Array(buf));
          }).catch(() => {});
        }
        draft.status = "拖动画面微调居中，滑动下方缩放后点击「应用新图标」。";
        renderModal();
      };
      img.onerror = () => {
        draft.error = "图片解码失败或文件已损坏，请换一张图片。";
        renderModal();
      };
      img.src = dataUrl;
    };
    reader.onerror = () => {
      draft.error = "无法读取所选文件，请重试。";
      renderModal();
    };
    reader.readAsDataURL(file);
  }

  async function saveDraft() {
    if (!draft.img || draft.busy) return;
    const wrap = dialogEl?.querySelector("[data-brand-crop-wrap]");
    const stageSize = wrap?.clientWidth || 260;
    const exported = exportCroppedDataUrl(stageSize);
    if (!safeImageDataUrl(exported)) {
      draft.error = "导出裁剪图片失败，请重新选择图片。";
      renderModal();
      return;
    }
    draft.busy = true;
    draft.error = "";
    draft.status = "正在上传并应用新图标…";
    renderModal();
    try {
      const result = await apiCall("POST", "brand-icon", { data_url: exported });
      applyMeta(result || {});
      notifyToast("左上角品牌图标已更新");
      closeModal();
    } catch (error) {
      draft.busy = false;
      draft.status = "";
      draft.error = brandIconErrorText(error, "上传保存失败，请检查网络连接后重试。");
      renderModal();
    }
  }

  async function resetToDefault() {
    if (draft.busy) return;
    draft.busy = true;
    draft.error = "";
    draft.status = "正在恢复默认小屋图标…";
    if (dialogEl?.open) renderModal();
    try {
      const result = await apiCall("POST", "brand-icon/reset", {});
      applyMeta(result || { custom: false });
      resetDraft();
      notifyToast("已恢复默认陪伴小屋图标");
      if (dialogEl?.open) renderModal();
    } catch (error) {
      draft.busy = false;
      draft.status = "";
      draft.error = brandIconErrorText(error, "恢复默认图标失败，请重试。");
      if (dialogEl?.open) renderModal();
      else notifyToast(draft.error);
    }
  }

  function ensureDialog() {
    if (dialogEl && dialogEl.isConnected) return dialogEl;
    if (typeof document === "undefined" || !document.body) return null;
    const existing = document.getElementById("brandIconDialog");
    dialogEl = existing || document.createElement("dialog");
    dialogEl.id = "brandIconDialog";
    dialogEl.className = "brand-icon-dialog";
    dialogEl.setAttribute("aria-labelledby", "brandIconDialogTitle");
    if (!existing) document.body.appendChild(dialogEl);

    dialogEl.addEventListener("cancel", event => {
      event.preventDefault();
      if (!draft.busy) closeModal();
    });
    dialogEl.addEventListener("click", event => {
      if (event.target === dialogEl && !draft.busy) { closeModal(); return; }
      const target = event.target;
      if (target.closest?.("[data-brand-close]")) { if (!draft.busy) closeModal(); return; }
      if (target.closest?.("[data-brand-pick]")) {
        dialogEl.querySelector("[data-brand-file]")?.click();
        return;
      }
      if (target.closest?.("[data-brand-center]")) {
        draft.zoom = 1; draft.panX = 0; draft.panY = 0;
        refreshLivePreviews();
        return;
      }
      if (target.closest?.("[data-brand-zoom-out]")) {
        draft.zoom = Math.max(1, Math.round((draft.zoom - 0.15) * 100) / 100);
        refreshLivePreviews();
        return;
      }
      if (target.closest?.("[data-brand-zoom-in]")) {
        draft.zoom = Math.min(3, Math.round((draft.zoom + 0.15) * 100) / 100);
        refreshLivePreviews();
        return;
      }
      if (target.closest?.("[data-brand-save]")) { void saveDraft(); return; }
      if (target.closest?.("[data-brand-reset]")) { void resetToDefault(); return; }
    });
    dialogEl.addEventListener("change", event => {
      const input = event.target.closest?.("[data-brand-file]");
      if (input?.files?.[0]) {
        loadImageFile(input.files[0]);
        input.value = "";
      }
    });
    dialogEl.addEventListener("input", event => {
      const slider = event.target.closest?.("[data-brand-zoom]");
      if (!slider) return;
      draft.zoom = Math.max(1, Math.min(3, Number(slider.value) || 1));
      refreshLivePreviews();
    });
    dialogEl.addEventListener("dragover", event => {
      const dz = event.target.closest?.("[data-brand-dropzone]");
      if (!dz) return;
      event.preventDefault();
      dz.classList.add("is-dragover");
    });
    dialogEl.addEventListener("dragleave", event => {
      const dz = event.target.closest?.("[data-brand-dropzone]");
      if (dz) dz.classList.remove("is-dragover");
    });
    dialogEl.addEventListener("drop", event => {
      const dz = event.target.closest?.("[data-brand-dropzone]");
      if (!dz) return;
      event.preventDefault();
      dz.classList.remove("is-dragover");
      const file = event.dataTransfer?.files?.[0];
      if (file) loadImageFile(file);
    });
    dialogEl.addEventListener("pointerdown", event => {
      const wrap = event.target.closest?.("[data-brand-crop-wrap]");
      if (!wrap || !draft.img || draft.busy) return;
      draft.dragging = true;
      draft.dragStartX = event.clientX;
      draft.dragStartY = event.clientY;
      draft.dragPanX = draft.panX;
      draft.dragPanY = draft.panY;
      wrap.classList.add("is-dragging");
      wrap.setPointerCapture?.(event.pointerId);
    });
    dialogEl.addEventListener("pointermove", event => {
      if (!draft.dragging || !draft.img) return;
      draft.panX = draft.dragPanX + (event.clientX - draft.dragStartX);
      draft.panY = draft.dragPanY + (event.clientY - draft.dragStartY);
      scheduleLivePreviews();
    });
    const endDrag = () => {
      if (!draft.dragging) return;
      draft.dragging = false;
      dialogEl?.querySelector("[data-brand-crop-wrap]")?.classList.remove("is-dragging");
    };
    dialogEl.addEventListener("pointerup", endDrag);
    dialogEl.addEventListener("pointercancel", endDrag);
    dialogEl.addEventListener("keydown", event => {
      const dz = event.target.closest?.("[data-brand-dropzone]");
      if (dz && (event.key === "Enter" || event.key === " ")) {
        event.preventDefault();
        dialogEl.querySelector("[data-brand-file]")?.click();
        return;
      }
      const wrap = event.target.closest?.("[data-brand-crop-wrap]");
      if (!wrap || !draft.img) return;
      const step = event.shiftKey ? 16 : 6;
      if (event.key === "ArrowLeft") { event.preventDefault(); draft.panX -= step; refreshLivePreviews(); }
      else if (event.key === "ArrowRight") { event.preventDefault(); draft.panX += step; refreshLivePreviews(); }
      else if (event.key === "ArrowUp") { event.preventDefault(); draft.panY -= step; refreshLivePreviews(); }
      else if (event.key === "ArrowDown") { event.preventDefault(); draft.panY += step; refreshLivePreviews(); }
    });
    return dialogEl;
  }

  function renderModal() {
    const dlg = ensureDialog();
    if (!dlg) return;
    const hasDraft = Boolean(draft.img);
    const metaDesc = hasDraft
      ? `${esc(draft.fileName)} · ${draft.naturalW}×${draft.naturalH}${draft.fileSize ? ` · ${formatSize(draft.fileSize)}` : ""}`
      : state.custom
        ? `当前使用自定义图标${state.updated_at ? ` · 更新于 ${formatLocalTime(state.updated_at)}` : ""}${state.size ? ` · ${formatSize(state.size)}` : ""}`
        : "当前使用默认小屋图标 · 可上传任意头像并自由裁剪居中";
    const stageMarkup = hasDraft
      ? `<div class="brand-icon-crop-wrap" data-brand-crop-wrap tabindex="0" role="application" aria-label="拖动或使用方向键调整裁剪位置">
           <canvas data-brand-crop-canvas></canvas>
           <div class="brand-icon-crop-guide" aria-hidden="true"></div>
         </div>
         <div class="brand-icon-controls">
           <div class="brand-icon-zoom-label"><span>画面缩放</span><strong data-brand-zoom-readout>${draft.zoom.toFixed(2)}×</strong></div>
           <div class="brand-icon-zoom-row">
             <button type="button" class="brand-icon-mini-btn" data-brand-zoom-out aria-label="缩小">−</button>
             <input type="range" min="1" max="3" step="0.02" value="${draft.zoom}" data-brand-zoom aria-label="缩放倍数">
             <button type="button" class="brand-icon-mini-btn" data-brand-zoom-in aria-label="放大">+</button>
           </div>
           <div class="brand-icon-stage-tools">
             <button type="button" class="brand-icon-mini-btn" data-brand-center>居中复位</button>
             <button type="button" class="brand-icon-mini-btn" data-brand-pick>重新选图</button>
           </div>
         </div>`
      : `<div class="brand-icon-dropzone" data-brand-dropzone data-brand-pick role="button" tabindex="0" aria-label="选择或拖入图标图片">
           <div class="brand-icon-dropzone-inner">
             <span class="brand-icon-dropzone-icon">${CAMERA_SVG}</span>
             <strong>点击选择或拖入图片</strong>
             <small>支持 PNG / JPG / WebP / GIF<br>单文件 ≤ 2 MiB · 自动导出 256×256 高清图标</small>
           </div>
         </div>`;
    const statusText = draft.error || draft.status;
    dlg.innerHTML = `<div class="brand-icon-shell">
      <header class="brand-icon-head">
        <div class="brand-icon-head-copy">
          <span class="brand-icon-kicker">BRAND ICON · 外观定制</span>
          <h2 id="brandIconDialogTitle">自定义左上角图标</h2>
          <p>支持自由平移与缩放裁剪，立即同步应用至陪伴小屋左上角与外观预览。</p>
        </div>
        <button type="button" class="brand-icon-close" data-brand-close aria-label="关闭弹窗" ${draft.busy ? "disabled" : ""}>${CLOSE_SVG}</button>
      </header>
      <div class="brand-icon-body">
        <div class="brand-icon-stage-col">
          <input type="file" hidden accept="image/png,image/jpeg,image/webp,image/gif" data-brand-file>
          ${stageMarkup}
        </div>
        <div class="brand-icon-preview-col">
          <section class="brand-icon-preview-card" aria-label="实时效果预览">
            <span class="brand-icon-preview-title">侧栏实时效果</span>
            <div class="brand-icon-rail-mock">
              <span class="brand-icon-rail-mock-badge" data-brand-preview-rail></span>
              <strong>陪伴小屋</strong>
            </div>
            <div class="brand-icon-orb-row">
              <span class="brand-icon-orb-preview" data-brand-preview-orb></span>
              <div class="brand-icon-orb-meta">
                <strong>${hasDraft ? "待应用新图标" : state.custom ? "已启用自定义图标" : "默认小屋图标"}</strong>
                <small>${metaDesc}</small>
              </div>
            </div>
          </section>
          <p class="brand-icon-status${draft.error ? " is-error" : ""}" role="${draft.error ? "alert" : "status"}" aria-live="polite" ${statusText ? "" : "hidden"}>${esc(statusText)}</p>
        </div>
      </div>
      <footer class="brand-icon-foot">
        <button type="button" class="button small brand-icon-reset-btn" data-brand-reset ${!state.custom || draft.busy ? "disabled" : ""}>恢复默认图标</button>
        <div class="brand-icon-foot-right">
          <button type="button" class="button small" data-brand-close ${draft.busy ? "disabled" : ""}>取消</button>
          <button type="button" class="button primary small" data-brand-save ${!hasDraft || draft.busy ? "disabled" : ""}>${draft.busy ? "正在保存…" : "应用新图标"}</button>
        </div>
      </footer>
    </div>`;
    refreshLivePreviews();
  }

  function openModal(trigger) {
    returnFocusEl = trigger || (typeof document !== "undefined" ? document.activeElement : null);
    resetDraft();
    renderModal();
    if (dialogEl && !dialogEl.open) {
      if (typeof dialogEl.showModal === "function") dialogEl.showModal();
      else dialogEl.setAttribute("open", "");
    }
    if (!state.loaded) void load().then(() => { if (dialogEl?.open && !draft.img) renderModal(); });
  }

  function closeModal() {
    if (dialogEl?.open) {
      if (typeof dialogEl.close === "function") dialogEl.close();
      else dialogEl.removeAttribute("open");
    }
    resetDraft();
    if (returnFocusEl?.isConnected) returnFocusEl.focus?.({ preventScroll: true });
    returnFocusEl = null;
  }

  function subscribe(handler) {
    if (typeof handler !== "function") return () => {};
    subscribers.add(handler);
    handler(snapshot());
    return () => subscribers.delete(handler);
  }

  function init() {
    hydrateFromCache();
    applyToDom();
    void load();
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", init, { once: true });
    } else {
      init();
    }
  }

  return {
    init,
    load,
    applyToDom,
    openModal,
    closeModal,
    resetToDefault,
    subscribe,
    state: snapshot,
    formatLocalTime,
    formatSize,
    _internals: {
      CACHE_KEY,
      safeImageDataUrl,
      readCachedMeta,
      writeCachedMeta,
      clearCachedMeta,
      clampPan,
      detectAnimatedGif,
      getDraft: () => draft,
      setDraftForTest: next => Object.assign(draft, next),
    },
  };
})();
