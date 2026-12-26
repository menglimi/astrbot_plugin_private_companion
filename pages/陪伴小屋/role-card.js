/* 小屋缩略卡片：角色切换、拖动、移动端默认迷你胶囊与浏览器位置偏好。 */
"use strict";

window.CompanionRoleCard = (() => {
  const MARGIN = 8;
  const DRAG_DISTANCE = 5;
  const MOBILE_BREAKPOINT = 760;
  const MOBILE_PIP_SESSION_KEY = "companion-mobile-pip-state.v1";
  const DESKTOP_PIP_STORAGE_KEY = "companion-desktop-pip-collapsed.v1";
  const PREFIX = "/astrbot_plugin_private_companion/";
  const SAFE_AVATAR_DATA_URL = /^data:image\/(?:jpeg|png|webp);base64,[A-Za-z0-9+/=]+$/i;

  function readDesktopPipChoice() {
    try {
      const value = typeof localStorage !== "undefined" && localStorage
        ? localStorage.getItem(DESKTOP_PIP_STORAGE_KEY) : null;
      if (value === "1" || value === "true" || value === "collapsed") return true;
      if (value === "0" || value === "false" || value === "expanded") return false;
      return null;
    } catch (_) {
      return null;
    }
  }

  function writeDesktopPipCollapsed(value) {
    try {
      if (typeof localStorage === "undefined" || !localStorage) return;
      if (value === null) {
        localStorage.removeItem(DESKTOP_PIP_STORAGE_KEY);
      } else {
        localStorage.setItem(DESKTOP_PIP_STORAGE_KEY, value ? "1" : "0");
      }
    } catch (_) { /* 沙箱 iframe 无 allow-same-origin 时降级到内存态。 */ }
  }

  function readMobilePipChoice() {
    try {
      const value = typeof sessionStorage !== "undefined" && sessionStorage
        ? sessionStorage.getItem(MOBILE_PIP_SESSION_KEY) : null;
      return value === "expanded" || value === "collapsed" ? value : null;
    } catch (_) {
      return null;
    }
  }

  function writeMobilePipChoice(value) {
    try {
      if (typeof sessionStorage === "undefined" || !sessionStorage) return;
      if (value === "expanded" || value === "collapsed") {
        sessionStorage.setItem(MOBILE_PIP_SESSION_KEY, value);
      } else {
        sessionStorage.removeItem(MOBILE_PIP_SESSION_KEY);
      }
    } catch (_) { /* 沙箱 iframe 无 allow-same-origin 时降级到内存态。 */ }
  }

  function clampPosition(position, size, viewport) {
    const left = (viewport.left || 0) + MARGIN;
    const top = (viewport.top || 0) + MARGIN;
    return {
      left: Math.min(Math.max(left, position.left), Math.max(left, (viewport.left || 0) + viewport.width - size.width - MARGIN)),
      top: Math.min(Math.max(top, position.top), Math.max(top, (viewport.top || 0) + viewport.height - size.height - MARGIN)),
    };
  }

  function mount({root = document, product = window.CompanionProduct, shell = window.CompanionShell} = {}) {
    const homeShell = root.querySelector("#homeShell");
    const region = root.querySelector(".stage-region");
    const scene = root.querySelector("#stageScene");
    const handle = root.querySelector("[data-role-card-handle]");
    const pill = root.querySelector("[data-role-card-pill]");
    const pillAvatar = root.querySelector("[data-role-card-pill-avatar]");
    const pillImg = root.querySelector("[data-role-card-pill-img]");
    const pillInitial = root.querySelector("[data-role-card-pill-initial]");
    const collapseBtn = root.querySelector("[data-role-card-collapse]");
    const name = root.querySelector("[data-role-card-name]");
    const toggle = root.querySelector("[data-role-card-switch]");
    const menu = root.querySelector("#roleCardMenu");
    const select = root.querySelector("[data-role-card-choice]");
    const status = root.querySelector("[data-role-card-status]");
    const reset = root.querySelector("[data-role-card-reset]");
    if (!region || !scene || !toggle || !product) return null;
    if (menu && homeShell && menu.parentNode === region && typeof homeShell.appendChild === "function") {
      homeShell.appendChild(menu);
    }
    let position = null;
    let anchoredPosition = null;
    let docked = false;
    let collapsed = false;
    let mobilePipChoice = readMobilePipChoice();
    let desktopPipChoice = readDesktopPipChoice();
    let slide = null;
    let preferenceIdentity = null;
    let preferencePosition = "null";
    let preferenceCollapsed = "null";
    let drag = null;
    let suppressClick = false;
    let startedOnControl = false;
    let menuKeyboard = false;
    const avatarCache = new Map();
    const avatarInflight = new Map();
    let avatarTicket = 0;
    let lastAvatarKey = "";
    const controls = "button, a, select, input, label";

    const isAway = () => Boolean(shell.section) && !document.body.classList.contains("room-editing");
    const isMobileViewport = () => window.innerWidth <= MOBILE_BREAKPOINT;
    const prefersReducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches
      || ["off", "low"].includes(document.documentElement.dataset.motion);
    let wasAway = isAway();
    let startedOnMobile = isMobileViewport();
    const main = root.querySelector(".shell-body");
    const rail = root.querySelector("#homeShell > .rail");
    const railBrand = root.querySelector("#railBrand");
    function contentBounds() {
      const rect = main.getBoundingClientRect();
      const left = Math.max(0, rect.left);
      const right = Math.min(window.innerWidth, rect.right);
      let top = Math.max(0, rect.top);
      const bottom = Math.min(window.innerHeight, rect.bottom);
      if (rail) {
        const navigation = rail.getBoundingClientRect();
        if (navigation.left < right && navigation.right > left && navigation.top <= top) {
          top = Math.max(top, navigation.bottom);
        }
      }
      return {left, top, width: right - left, height: bottom - top};
    }
    const currentKey = () => product.role() && product.roleTarget()
      ? product.roleChoiceKey({target: product.roleTarget(), role: product.role()}) : "";

    function syncRailBrandReturnAffordance() {
      if (!railBrand) return;
      const away = isAway();
      const role = product.role?.();
      const label = role ? product.roleLabel(role) : "";
      railBrand.dataset.homeReturn = String(away);
      if (away) {
        const hint = label ? `回到 ${label} 的小屋` : "回到陪伴小屋";
        railBrand.setAttribute("aria-label", hint);
        railBrand.title = hint;
      } else {
        railBrand.setAttribute("aria-label", "陪伴小屋，回到小屋");
        railBrand.removeAttribute("title");
      }
    }

    function syncShellPipMetrics() {
      if (!homeShell) return;
      const away = isAway();
      const mobile = isMobileViewport();
      if (!away || docked || (mobile && collapsed)) {
        homeShell.style.removeProperty("--shell-pip-avoid-w");
        homeShell.style.removeProperty("--shell-pip-avoid-h");
        return;
      }
      const target = collapsed ? (pill && !pill.hidden ? pill : null) : region;
      const rect = target && typeof target.getBoundingClientRect === "function" ? target.getBoundingClientRect() : null;
      if (rect && rect.width > 0 && rect.height > 0) {
        homeShell.style.setProperty("--shell-pip-avoid-w", `${Math.ceil(rect.width)}px`);
        homeShell.style.setProperty("--shell-pip-avoid-h", `${Math.ceil(rect.height)}px`);
      } else {
        homeShell.style.removeProperty("--shell-pip-avoid-w");
        homeShell.style.removeProperty("--shell-pip-avoid-h");
      }
    }

    function syncShellPipState() {
      const away = isAway();
      const mobile = isMobileViewport();
      region.dataset.roleCardCollapsed = String(Boolean(away && collapsed));
      syncRailBrandReturnAffordance();
      if (!homeShell) return;
      homeShell.dataset.pipCollapsed = String(Boolean(away && (collapsed || docked || mobile)));
      homeShell.dataset.pipMode = !away ? "none" : (mobile && collapsed) ? "rail-brand" : docked ? "docked" : collapsed ? "collapsed" : "expanded";
      syncShellPipMetrics();
    }

    function avatarCacheKey() {
      const installationId = product.identity?.()?.installation_id || "";
      const botId = product.roleTarget?.()?.bot_id || "";
      const roleId = product.role?.()?.role_id || "";
      return JSON.stringify([installationId, botId, roleId]);
    }

    function isGroupOnlyRole(role) {
      if (!role) return false;
      const target = product.roleTarget?.();
      return target?.scope_kind === "group" && (!role.config_api || role.config_api === role.role_config_api);
    }

    function relativeConfigRoute(endpoint) {
      if (typeof endpoint !== "string" || !endpoint) return "";
      if (typeof product.relative === "function") {
        try { return product.relative(endpoint); } catch (_) { /* fall through */ }
      }
      if (endpoint.startsWith(PREFIX)) return endpoint.slice(PREFIX.length).replace(/^\/+/, "");
      return endpoint.replace(/^\/+/, "");
    }

    function applyPillAvatar({url = "", profileName = "", fallbackLabel = "", hasRole = false} = {}) {
      const cleanUrl = typeof url === "string" && SAFE_AVATAR_DATA_URL.test(url.trim()) ? url.trim() : "";
      if (pillInitial) {
        const display = String(profileName || fallbackLabel || "").trim();
        const ch = hasRole ? Array.from(display)[0] : "屋";
        pillInitial.textContent = (ch || "屋").toUpperCase();
      }
      if (!pillImg) return;
      if (cleanUrl) {
        if (pillImg.getAttribute("src") !== cleanUrl) pillImg.src = cleanUrl;
        pillImg.hidden = false;
        if (pillInitial) pillInitial.hidden = true;
        pillAvatar?.classList.add("has-avatar");
        pill?.classList.add("has-avatar");
      } else {
        pillImg.hidden = true;
        pillImg.removeAttribute("src");
        if (pillInitial) pillInitial.hidden = false;
        pillAvatar?.classList.remove("has-avatar");
        pill?.classList.remove("has-avatar");
      }
    }

    function syncPillAvatar({force = false} = {}) {
      const role = product.role?.();
      const label = role ? product.roleLabel(role) : "尚未选择角色";
      const key = avatarCacheKey();
      if (!role) {
        lastAvatarKey = key;
        avatarTicket += 1;
        applyPillAvatar({url: "", profileName: "", fallbackLabel: label, hasRole: false});
        return;
      }
      if (!force && avatarCache.has(key)) {
        const cached = avatarCache.get(key);
        lastAvatarKey = key;
        applyPillAvatar({url: cached.url, profileName: cached.name, fallbackLabel: label, hasRole: true});
        return;
      }
      if (key !== lastAvatarKey || force) {
        lastAvatarKey = key;
        applyPillAvatar({url: "", profileName: "", fallbackLabel: label, hasRole: true});
      }
      if (isGroupOnlyRole(role) || !role.config_api || typeof product.request !== "function") {
        avatarCache.set(key, {url: "", name: ""});
        return;
      }
      const route = relativeConfigRoute(role.config_api);
      if (!route) {
        avatarCache.set(key, {url: "", name: ""});
        return;
      }
      const ticket = ++avatarTicket;
      let pending = !force ? avatarInflight.get(key) : null;
      if (!pending) {
        pending = Promise.resolve(product.request("GET", route, {sections: "role_profile"}))
          .then(payload => {
            const settings = payload?.sections?.role_profile?.settings
              || payload?.data?.sections?.role_profile?.settings
              || {};
            const rawUrl = typeof settings.avatar_data_url === "string" ? settings.avatar_data_url.trim() : "";
            const safeUrl = SAFE_AVATAR_DATA_URL.test(rawUrl) ? rawUrl : "";
            const profileName = typeof settings.name === "string" ? settings.name.trim() : "";
            const entry = {url: safeUrl, name: profileName};
            avatarCache.set(key, entry);
            return entry;
          })
          .catch(() => null)
          .finally(() => {
            if (avatarInflight.get(key) === pending) avatarInflight.delete(key);
          });
        avatarInflight.set(key, pending);
      }
      pending.then(entry => {
        if (!entry) return;
        if (ticket !== avatarTicket || key !== avatarCacheKey()) return;
        const currentRole = product.role?.();
        const currentLabel = currentRole ? product.roleLabel(currentRole) : "尚未选择角色";
        applyPillAvatar({
          url: entry.url,
          profileName: entry.name,
          fallbackLabel: currentLabel,
          hasRole: Boolean(currentRole),
        });
      });
    }

    function anchorPosition(next) {
      const bounds = contentBounds();
      const size = scene.getBoundingClientRect();
      const placed = clampPosition(next, size, bounds);
      const bottom = Math.max(0, bounds.top + bounds.height - placed.top - size.height);
      return placed.left + size.width / 2 <= bounds.left + bounds.width / 2
        ? {left:Math.max(0, placed.left - bounds.left), bottom}
        : {right:Math.max(0, bounds.left + bounds.width - placed.left - size.width), bottom};
    }

    function savePosition(extra = null) {
      preferencePosition = JSON.stringify(anchoredPosition);
      const patch = extra && typeof extra === "object"
        ? {room_card_position: anchoredPosition, ...extra}
        : {room_card_position: anchoredPosition};
      return product.saveBrowserPreferences?.(patch);
    }

    function saveDesktopCollapsedPreference(value) {
      const normalized = value === null ? null : Boolean(value);
      preferenceCollapsed = JSON.stringify(normalized);
      return product.saveBrowserPreferences?.({room_card_collapsed: normalized});
    }

    function applyPosition(next) {
      position = next;
      if (position) {
        const bounds = contentBounds();
        const anchor = Math.min(Math.max(bounds.left, position.left), bounds.left + bounds.width - scene.offsetWidth);
        const fromLeft = anchoredPosition && "left" in anchoredPosition;
        region.style.setProperty("--role-card-left", fromLeft ? `${anchor}px` : "auto");
        region.style.setProperty("--role-card-offset", `${position.left - anchor}px`);
        region.dataset.roleCardOverflow = String(position.left !== anchor);
        region.style.setProperty("--role-card-top", "auto");
        region.style.setProperty("--role-card-right", fromLeft ? "auto"
          : `${document.documentElement.getBoundingClientRect().width - anchor - scene.offsetWidth}px`);
        region.style.setProperty("--role-card-bottom", `${document.documentElement.clientHeight - position.top - scene.offsetHeight}px`);
      } else {
        region.style.removeProperty("--role-card-offset");
        delete region.dataset.roleCardOverflow;
        for (const side of ["left", "top", "right", "bottom"]) region.style.removeProperty(`--role-card-${side}`);
      }
    }

    function restorePosition() {
      const nextIdentity = typeof product.browserPreferencesIdentity === "function"
        ? product.browserPreferencesIdentity() : null;
      const prefs = typeof product.browserPreferences === "function"
        ? (product.browserPreferences() || {}) : {};
      const stored = prefs.room_card_position;
      const nextPosition = JSON.stringify(stored);
      const storedCollapsed = typeof prefs.room_card_collapsed === "boolean"
        ? prefs.room_card_collapsed : null;
      const nextCollapsed = JSON.stringify(storedCollapsed);
      const identityChanged = nextIdentity !== preferenceIdentity;
      if (identityChanged || nextPosition !== preferencePosition) {
        preferencePosition = nextPosition;
        anchoredPosition = stored && "bottom" in stored ? stored : null;
        applyPosition(null);
      }
      if (identityChanged || nextCollapsed !== preferenceCollapsed) {
        preferenceCollapsed = nextCollapsed;
        if (storedCollapsed !== null) {
          desktopPipChoice = storedCollapsed;
          writeDesktopPipCollapsed(storedCollapsed);
        } else if (identityChanged) {
          desktopPipChoice = readDesktopPipChoice();
        }
      }
      preferenceIdentity = nextIdentity;
    }

    function placeMenu() {
      if (menu.hidden) return;
      const anchor = scene.getBoundingClientRect();
      const size = menu.getBoundingClientRect();
      const candidate = {
        left: anchor.right - size.width,
        top: anchor.top - size.height - MARGIN >= MARGIN ? anchor.top - size.height - MARGIN : anchor.bottom + MARGIN,
      };
      const placed = clampPosition(candidate, size, contentBounds());
      menu.style.left = `${placed.left}px`;
      menu.style.top = `${placed.top}px`;
    }

    function setCollapsed(value, {remember = false, animate = false} = {}) {
      const next = Boolean(value) && Boolean(pill) && isAway();
      if (remember) {
        if (isMobileViewport()) {
          mobilePipChoice = next ? "collapsed" : "expanded";
          writeMobilePipChoice(mobilePipChoice);
        } else {
          desktopPipChoice = next;
          writeDesktopPipCollapsed(next);
          saveDesktopCollapsedPreference(next);
        }
      }
      const changed = next !== collapsed;
      collapsed = next;
      region.dataset.roleCardCollapsed = String(next);
      if (next) {
        docked = false;
        region.dataset.roleCardDocked = "false";
        if (handle) handle.hidden = true;
        applyPosition(null);
        scene.inert = true;
        closeMenu();
      } else {
        scene.inert = Boolean(docked);
      }
      if (pill) {
        pill.hidden = !next;
        pill.setAttribute("aria-expanded", String(!next));
      }
      syncShellPipState();
      if (animate && changed && !next && !prefersReducedMotion() && typeof scene.animate === "function") {
        stopSlide();
        region.dataset.roleCardSettling = "true";
        slide = scene.animate([
          {opacity: 0, transform: "scale(0.88) translateY(8px)"},
          {opacity: 1, transform: "none"},
        ], {duration: 180, easing: "cubic-bezier(0.22, 1, 0.36, 1)"});
        slide.onfinish = () => { slide = null; delete region.dataset.roleCardSettling; };
      }
    }

    function shouldDefaultMobileCollapse({enteringAway = false} = {}) {
      if (!pill || !isMobileViewport()) return false;
      if (mobilePipChoice === "collapsed") return true;
      if (mobilePipChoice === "expanded") return false;
      /* 手机端配置页默认隐藏右下角冗余悬浮胶囊（由左上角 .rail-brand 承载返回小屋），
         仅在桌面端显式拖动/停靠后缩窄窗口时保留既有停靠态。 */
      if (enteringAway || startedOnMobile) return true;
      return !docked && !anchoredPosition;
    }

    function hasDenseDesktopLayout() {
      if (typeof root.querySelector !== "function") return false;
      const dense = root.querySelector('[data-pip-auto-compact="true"], .laya-hub-presets');
      if (!dense) return false;
      if (typeof dense.closest === "function" && dense.closest("[hidden]")) return false;
      return true;
    }

    function shouldCollapseDesktop() {
      if (!pill || isMobileViewport()) return false;
      if (desktopPipChoice === true) return true;
      if (desktopPipChoice === false) return false;
      return hasDenseDesktopLayout();
    }

    function fitPosition({enteringAway = false} = {}) {
      const awayNow = isAway();
      if (!awayNow) {
        wasAway = false;
        setDocked(false);
        setCollapsed(false);
        syncShellPipState();
        return;
      }
      const justEnteredAway = enteringAway || !wasAway;
      wasAway = true;
      if (drag) return;
      stopSlide();
      if (!isMobileViewport()) {
        startedOnMobile = false;
        if (shouldCollapseDesktop()) {
          if (!collapsed) setCollapsed(true);
          return;
        }
        if (collapsed) setCollapsed(false);
      } else if (shouldDefaultMobileCollapse({enteringAway: justEnteredAway})) {
        if (!collapsed) setCollapsed(true);
        return;
      }
      if (collapsed) {
        syncShellPipState();
        return;
      }
      const bounds = contentBounds();
      region.style.setProperty("--role-card-max-width", `${Math.max(0, Math.floor(bounds.width - MARGIN * 2))}px`);
      region.style.setProperty("--role-card-max-height", `${Math.max(0, Math.floor(bounds.height - MARGIN * 2))}px`);
      if (!anchoredPosition) applyPosition(null);
      const rect = scene.getBoundingClientRect();
      const candidate = anchoredPosition ? {
        left:"left" in anchoredPosition ? bounds.left + anchoredPosition.left
          : bounds.left + bounds.width - rect.width - anchoredPosition.right,
        top:bounds.top + bounds.height - rect.height - anchoredPosition.bottom,
      } : rect;
      const next = clampPosition(candidate, rect, bounds);
      if (docked) next.left = docked === "left" ? bounds.left - rect.width : bounds.left + bounds.width;
      if (position || next.left !== rect.left || next.top !== rect.top) applyPosition(next);
      syncShellPipState();
      placeMenu();
    }

    function setDocked(value) {
      docked = value;
      region.dataset.roleCardDocked = String(Boolean(value));
      const side = value || (drag?.fromHandle && drag.wasDocked) || "right";
      region.dataset.roleCardDockSide = side;
      if (handle) {
        handle.title = `点击展开，或向${side === "left" ? "右" : "左"}拖出小屋卡片`;
        handle.hidden = !value && !drag?.fromHandle;
      }
      scene.inert = Boolean(value || collapsed);
      if (value) closeMenu();
      syncShellPipState();
    }

    function stopSlide() {
      slide?.cancel();
      slide = null;
      delete region.dataset.roleCardSettling;
    }

    function settle(before) {
      stopSlide();
      const after = scene.getBoundingClientRect();
      const offset = Number.parseFloat(region.style.getPropertyValue("--role-card-offset")) || 0;
      if (prefersReducedMotion()) return;
      region.dataset.roleCardSettling = "true";
      slide = scene.animate([
        {transform:`translate(${offset + before.left - after.left}px, ${before.top - after.top}px)`},
        {transform:`translate(${offset}px, 0px)`},
      ], {duration:180, easing:"ease-out"});
      slide.onfinish = () => { slide = null; delete region.dataset.roleCardSettling; };
    }

    function revealCard() {
      const before = scene.getBoundingClientRect();
      if (collapsed) setCollapsed(false, {remember: true});
      setDocked(false);
      fitPosition();
      savePosition();
      settle(before);
      scene.focus({preventScroll:true});
    }

    function closeMenu({focus = false} = {}) {
      menu.hidden = true;
      toggle.setAttribute("aria-expanded", "false");
      if (focus && menuKeyboard) toggle.focus({preventScroll: true});
      else if (menu.contains(document.activeElement) || document.activeElement === toggle) document.activeElement.blur();
    }

    function render() {
      restorePosition();
      const role = product.role();
      const label = role ? product.roleLabel(role) : "尚未选择角色";
      name.textContent = label;
      name.title = role ? `${product.accountLabel(product.roleTarget())} · ${label}` : label;
      if (pillInitial) {
        const ch = role ? Array.from(String(label).trim())[0] : "屋";
        pillInitial.textContent = (ch || "屋").toUpperCase();
      }
      if (pill) {
        const pillHint = role ? `${label} · 点击展开小屋预览` : "点击展开小屋预览";
        pill.title = pillHint;
        pill.setAttribute("aria-label", role ? `展开 ${label} 的小屋预览` : "展开小屋预览");
      }
      syncPillAvatar();
      const choices = product.roleChoices();
      select.replaceChildren(...choices.map(choice => {
        const option = document.createElement("option");
        option.value = product.roleChoiceKey(choice);
        option.textContent = `${product.accountLabel(choice.target)} · ${product.roleLabel(choice.role)}`;
        return option;
      }));
      select.value = currentKey();
      select.disabled = choices.length < 2;
      if (typeof window.CompanionEntityPicker?.enhanceSelect === "function") {
        window.CompanionEntityPicker.enhanceSelect(select, {
          title: "切换小屋角色",
          subtitle: "角色设置与资料将跟随所选角色",
          block: true,
          compact: true,
          icon: "house",
          triggerAttr: "data-role-card-choice-trigger",
          searchPlaceholder: "搜索账号或角色名称…",
          parseOption(opt, base) {
            const parts = base.title.split(" · ");
            return {
              title: parts.length > 1 ? parts.slice(1).join(" · ") : base.title,
              subtitle: parts.length > 1 ? parts[0] : "",
              icon: "house",
            };
          },
        });
      }
      status.textContent = product.browserPreferencesNotice()
        || (choices.length ? "角色设置与资料跟随这里的选择。" : "尚无可选角色。");
      if (isAway() && (shouldDefaultMobileCollapse() || shouldCollapseDesktop())) setCollapsed(true);
      requestAnimationFrame(() => fitPosition());
    }

    if (pillImg) {
      pillImg.addEventListener("error", () => {
        pillImg.hidden = true;
        pillImg.removeAttribute("src");
        if (pillInitial) pillInitial.hidden = false;
        pillAvatar?.classList.remove("has-avatar");
        pill?.classList.remove("has-avatar");
        const key = avatarCacheKey();
        const cached = avatarCache.get(key);
        if (cached && cached.url) avatarCache.set(key, {...cached, url: ""});
      });
    }
    if (pill) {
      pill.addEventListener("click", event => {
        event.stopPropagation();
        setCollapsed(false, {remember: true, animate: true});
        fitPosition();
        scene.focus({preventScroll: true});
      });
    }
    if (collapseBtn) {
      collapseBtn.addEventListener("click", event => {
        event.stopPropagation();
        setCollapsed(true, {remember: true});
        pill?.focus({preventScroll: true});
      });
    }

    toggle.addEventListener("click", event => {
      event.stopPropagation();
      if (!menu.hidden) { closeMenu(); return; }
      menuKeyboard = event.detail === 0;
      render();
      menu.hidden = false;
      toggle.setAttribute("aria-expanded", "true");
      placeMenu();
      const pickerTrigger = menu.querySelector("[data-role-card-choice-trigger]");
      (pickerTrigger || select).focus({preventScroll: true});
    });
    select.addEventListener("change", async () => {
      const key = select.value;
      select.disabled = true;
      try {
        await product.chooseRoleKey(key);
        render();
        if (currentKey() === key) closeMenu({focus: true});
      } catch (error) {
        select.disabled = product.roleChoices().length < 2;
        status.textContent = product.errorLabel?.(error?.code) || "切换角色失败，请重试。";
      }
    });
    reset.addEventListener("click", () => {
      const hadSavedCollapsed = typeof product.browserPreferences?.()?.room_card_collapsed === "boolean";
      if (isMobileViewport()) mobilePipChoice = "expanded";
      writeMobilePipChoice(null);
      desktopPipChoice = false;
      writeDesktopPipCollapsed(null);
      if (hadSavedCollapsed) preferenceCollapsed = "null";
      setCollapsed(false);
      setDocked(false);
      anchoredPosition = null;
      applyPosition(null);
      savePosition(hadSavedCollapsed ? {room_card_collapsed: null} : null);
      fitPosition();
      closeMenu({focus: true});
    });
    menu.addEventListener("keydown", event => {
      menuKeyboard = true;
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); closeMenu({focus: true}); }
    });
    document.addEventListener("pointerdown", event => {
      menuKeyboard = false;
      if (!menu.hidden && !menu.contains(event.target) && !toggle.contains(event.target)) closeMenu();
    }, true);
    // 嵌入工作区的点击不冒泡到父页面，通过焦点进入 iframe 收起弹窗。
    window.addEventListener("blur", () => {
      setTimeout(() => {
        if (!menu.hidden && document.activeElement?.tagName === "IFRAME") closeMenu();
      }, 0);
    });

    function startDrag(event) {
      suppressClick = false;
      const fromHandle = event.currentTarget === handle;
      startedOnControl = !fromHandle && Boolean(event.target.closest(controls));
      if (!isAway() || collapsed || event.button !== 0 || startedOnControl) return;
      stopSlide();
      closeMenu();
      const rect = scene.getBoundingClientRect();
      drag = {id:event.pointerId, owner:event.currentTarget, x:event.clientX, y:event.clientY,
        left:rect.left, top:rect.top, moved:false, fromHandle, wasDocked:docked};
      drag.owner.setPointerCapture(event.pointerId);
    }
    function moveDrag(event) {
      if (!drag || drag.id !== event.pointerId) return;
      const dx = event.clientX - drag.x;
      const dy = event.clientY - drag.y;
      if (!drag.moved && Math.hypot(dx, dy) < DRAG_DISTANCE) return;
      drag.moved = true;
      event.preventDefault();
      region.dataset.roleCardDragging = "true";
      setDocked(false);
      const bounds = contentBounds();
      const next = clampPosition({left:drag.left + dx, top:drag.top + dy}, scene.getBoundingClientRect(), bounds);
      next.left = Math.min(Math.max(bounds.left - scene.offsetWidth, drag.left + dx), bounds.left + bounds.width);
      applyPosition(next);
    }
    function endDrag(event) {
      if (!drag || drag.id !== event.pointerId) return;
      const ended = drag;
      const before = scene.getBoundingClientRect();
      drag = null;
      delete region.dataset.roleCardDragging;
      if (ended.moved) {
        suppressClick = true;
        if (event.type !== "pointerup") {
          setDocked(ended.wasDocked);
          applyPosition({left:ended.left, top:ended.top});
        } else {
          const bounds = contentBounds();
          const right = bounds.left + bounds.width;
          // 使用布局宽度判定半幅，不受变换后浮点尺寸的影响。
          const center = position.left + scene.offsetWidth / 2;
          let side = center <= bounds.left ? "left" : center >= right ? "right" : false;
          if (ended.fromHandle && ended.wasDocked === "left" && position.left > ended.left && side === "left") side = false;
          if (ended.fromHandle && ended.wasDocked === "right" && position.left < ended.left && side === "right") side = false;
          setDocked(side);
        }
        anchoredPosition = anchorPosition(position);
        fitPosition();
        savePosition();
        settle(before);
      } else setDocked(ended.wasDocked);
      if (ended.owner.hasPointerCapture(event.pointerId)) ended.owner.releasePointerCapture(event.pointerId);
      if (!ended.moved && ended.fromHandle && event.type === "pointerup" && event.pointerType === "touch") {
        suppressClick = true;
        revealCard();
      }
    }
    for (const target of [scene, handle].filter(Boolean)) {
      target.addEventListener("pointerdown", startDrag);
      target.addEventListener("pointermove", moveDrag);
      target.addEventListener("pointerup", endDrag);
      target.addEventListener("pointercancel", endDrag);
      target.addEventListener("lostpointercapture", endDrag);
    }
    if (handle) {
      handle.addEventListener("click", event => {
        event.stopPropagation();
        if (suppressClick && event.detail !== 0) { suppressClick = false; return; }
        revealCard();
      });
    }
    scene.addEventListener("click", event => {
      const leftControl = startedOnControl && !event.target.closest(controls);
      startedOnControl = false;
      if ((!suppressClick && !leftControl) || event.detail === 0) return;
      suppressClick = false;
      event.preventDefault();
      event.stopImmediatePropagation();
    }, true);

    const onViewportChange = () => fitPosition();
    window.addEventListener("resize", onViewportChange);
    window.addEventListener("scroll", onViewportChange, {passive: true});
    const layoutObserver = new ResizeObserver(onViewportChange);
    layoutObserver.observe(main);
    layoutObserver.observe(region);
    if (rail) layoutObserver.observe(rail);
    window.addEventListener("companion:scope-changed", render);
    window.addEventListener("companion:browser-preferences-changed", render);
    window.addEventListener("companion:pip-layout-change", onViewportChange);
    document.addEventListener("companion:role-profile-updated", () => {
      avatarCache.delete(avatarCacheKey());
      syncPillAvatar({force: true});
    });
    window.addEventListener("companion:role-avatar-sync", event => {
      const detail = event?.detail || {};
      const role = product.role?.();
      if (!role) return;
      const key = avatarCacheKey();
      const rawUrl = typeof detail.avatar_data_url === "string" ? detail.avatar_data_url.trim() : "";
      const safeUrl = SAFE_AVATAR_DATA_URL.test(rawUrl) ? rawUrl : "";
      const profileName = typeof detail.name === "string" ? detail.name.trim() : "";
      avatarTicket += 1;
      lastAvatarKey = key;
      avatarCache.set(key, {url: safeUrl, name: profileName});
      applyPillAvatar({
        url: safeUrl,
        profileName,
        fallbackLabel: product.roleLabel(role),
        hasRole: true,
      });
    });
    shell.onChange(() => { closeMenu(); requestAnimationFrame(() => fitPosition({enteringAway: isAway()})); });
    render();
    return {
      render,
      resetPosition: () => {
        const hadSavedCollapsed = typeof product.browserPreferences?.()?.room_card_collapsed === "boolean";
        desktopPipChoice = false;
        writeDesktopPipCollapsed(null);
        if (hadSavedCollapsed) preferenceCollapsed = "null";
        setCollapsed(false);
        setDocked(false);
        anchoredPosition = null;
        applyPosition(null);
        savePosition(hadSavedCollapsed ? {room_card_collapsed: null} : null);
        fitPosition();
      },
      fitPosition,
      setCollapsed,
      syncPillAvatar,
    };
  }

  return {mount, clampPosition};
})();
window.CompanionRoleCard.mount();
