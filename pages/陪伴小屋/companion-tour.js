/* 零依赖新手交互式导览（100% --t-* 令牌 · 防截断四向翻转与视口夹紧 · 支持减弱/关闭动效与键盘导航） */
"use strict";
window.CompanionTour = (() => {
  const SEEN_KEY = "companion-v2-tour-seen";
  const STEPS = Object.freeze([
    {
      selector: "#stageScene, .stage-region",
      title: "这里是陪伴小屋",
      body: "旋转或点选屋里的家具，可以随时查看她此刻的状态、日记、衣柜与每日生活片段。",
    },
    {
      selector: "#shellNav, .rail",
      title: "左侧功能导航",
      body: "模型连接、图片产出、记忆与日常设置都在左侧整齐归类，随时一键直达。",
    },
    {
      selector: '[data-cfg-tier-shell], [data-shell-section="appearance"], [data-manage-tab="appearance"], #appearanceWorkspace, #shellNav',
      title: "外观主题与分级配置",
      body: "可在「外观与设置」切换六套主题与重看导览，并配合三层配置视图（新手核心 / 常用进阶 / 专家实验室）循序渐进调参；你修改过的设置始终自动保留可见。",
    },
    {
      selector: "#searchButton",
      title: "全局搜索（Ctrl / ⌘ K）",
      body: "不确定某个开关在哪里？直接搜大白话（比如「去AI味」「短说说」「删除设置层」），一键定位并高亮。",
    },
    {
      selector: ".role-context, #railBrand",
      title: "三层配置范围与随时回小屋",
      body: "配置遵循「全局默认 → 角色默认 → 具体会话覆盖」三层继承，点左上角「陪伴小屋」随时回到主空间。",
    },
  ]);

  let active = false;
  let index = 0;
  let layer = null;
  let promptEl = null;
  let returnFocusEl = null;
  let settleTimers = [];
  let repositionRaf = null;

  const esc = v => String(v ?? "")
    .replace(/&/g, "&amp;").replace(/</g, "&lt;")
    .replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  const storageGet = key => { try { return window.localStorage?.getItem(key) || ""; } catch { return ""; } };
  const storageSet = (key, val) => { try { window.localStorage?.setItem(key, val); } catch {} };

  const prefersReducedMotion = () => {
    const motion = typeof document !== "undefined" ? document.documentElement?.dataset?.motion : "";
    if (motion === "off" || motion === "low") return true;
    return Boolean(typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
  };

  const rafFn = () => (typeof requestAnimationFrame === "function"
    ? requestAnimationFrame
    : (typeof window !== "undefined" && typeof window.requestAnimationFrame === "function"
      ? window.requestAnimationFrame : null));
  const cafFn = () => (typeof cancelAnimationFrame === "function"
    ? cancelAnimationFrame
    : (typeof window !== "undefined" && typeof window.cancelAnimationFrame === "function"
      ? window.cancelAnimationFrame : null));

  function clearSettleTimers() {
    for (const id of settleTimers) {
      if (typeof clearTimeout === "function") clearTimeout(id);
    }
    settleTimers = [];
  }

  function cancelRepositionRaf() {
    if (repositionRaf !== null) {
      const cancel = cafFn();
      if (cancel) cancel(repositionRaf);
      repositionRaf = null;
    }
  }

  function scheduleReposition() {
    if (!active || !layer) return;
    const raf = rafFn();
    if (!raf) {
      repositionCurrent();
      return;
    }
    if (repositionRaf !== null) return;
    repositionRaf = raf(() => {
      repositionRaf = null;
      repositionCurrent();
    });
  }

  function findStepTarget(step) {
    if (!step || typeof document === "undefined" || typeof document.querySelector !== "function") return null;
    const candidates = String(step.selector || "").split(",").map(s => s.trim()).filter(Boolean);
    for (const candidate of candidates) {
      const el = document.querySelector(candidate);
      if (!el) continue;
      const rect = el.getBoundingClientRect?.();
      if (!rect || (rect.width > 0 && rect.height > 0)) return el;
    }
    return document.querySelector(step.selector) || null;
  }

  function ensureTargetVisible(target) {
    if (!target || typeof target.scrollIntoView !== "function") return false;
    const rect = target.getBoundingClientRect?.();
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 800;
    const margin = 24;
    let needsScroll = !rect
      || rect.top < margin
      || rect.bottom > vh - margin
      || rect.left < 8
      || rect.right > vw - 8;
    if (!needsScroll && typeof target.parentElement === "object") {
      let parent = target.parentElement;
      while (parent && parent !== document.body && parent !== document.documentElement) {
        const pRect = parent.getBoundingClientRect?.();
        if (pRect && parent.scrollHeight > parent.clientHeight + 2) {
          if (rect.top < pRect.top + 8 || rect.bottom > pRect.bottom - 8) {
            needsScroll = true;
            break;
          }
        }
        parent = parent.parentElement;
      }
    }
    if (!needsScroll) return false;
    try {
      target.scrollIntoView({
        behavior: prefersReducedMotion() ? "auto" : "smooth",
        block: "center",
        inline: "nearest",
      });
    } catch (_) {
      try { target.scrollIntoView(true); } catch (_) {}
    }
    return true;
  }

  const resolveSteps = () => STEPS.filter(step => {
    if (typeof document === "undefined") return true;
    const target = findStepTarget(step);
    if (!target) return false;
    const rect = target.getBoundingClientRect?.();
    return !rect || (rect.width > 0 && rect.height > 0);
  });

  function positionCard(target) {
    if (!layer) return;
    const backdrop = layer.querySelector?.("[data-tour-backdrop]");
    const spot = layer.querySelector?.("[data-tour-spotlight]");
    const card = layer.querySelector?.("[data-tour-card]");
    const rect = target?.getBoundingClientRect?.();
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 800;
    const hasSpot = Boolean(rect && rect.width > 0 && rect.height > 0);
    backdrop?.classList?.toggle?.("is-dim", !hasSpot);
    if (spot && hasSpot) {
      const pad = 6;
      const spotTop = Math.max(4, Math.min(vh - 12, rect.top - pad));
      const spotLeft = Math.max(4, Math.min(vw - 12, rect.left - pad));
      const spotBottom = Math.min(vh - 4, rect.bottom + pad);
      const spotRight = Math.min(vw - 4, rect.right + pad);
      spot.style.top = `${Math.round(spotTop)}px`;
      spot.style.left = `${Math.round(spotLeft)}px`;
      spot.style.width = `${Math.max(0, Math.round(spotRight - spotLeft))}px`;
      spot.style.height = `${Math.max(0, Math.round(spotBottom - spotTop))}px`;
      spot.hidden = false;
    } else if (spot) {
      spot.hidden = true;
    }
    if (card) {
      if (hasSpot) {
        const margin = 16;
        const gap = 14;
        const measured = card.getBoundingClientRect?.();
        const cardW = Math.min(vw - margin * 2, measured?.width > 40 ? measured.width : 340);
        const cardH = Math.min(vh - margin * 2, measured?.height > 40 ? measured.height : 240);
        const inSidebar = Boolean(target?.closest?.(".rail, #shellNav, .rail-foot"))
          || (rect.left < 280 && rect.right < Math.min(340, vw * 0.4));

        const clampLeft = x => Math.max(margin, Math.min(vw - cardW - margin, x));
        const clampTop = y => Math.max(margin, Math.min(vh - cardH - margin, y));
        const centerX = clampLeft(rect.left + (rect.width - cardW) / 2);
        const centerY = clampTop(rect.top + (rect.height - cardH) / 2);

        const fits = {
          right: rect.right + gap + cardW + margin <= vw,
          left: rect.left - gap - cardW >= margin,
          bottom: rect.bottom + gap + cardH + margin <= vh,
          top: rect.top - gap - cardH >= margin,
        };
        const order = inSidebar
          ? ["right", "bottom", "top", "left"]
          : ["bottom", "top", "right", "left"];

        let placement = order.find(dir => fits[dir]) || "";
        let left;
        let top;
        if (placement === "right") {
          left = rect.right + gap;
          top = centerY;
        } else if (placement === "left") {
          left = rect.left - gap - cardW;
          top = centerY;
        } else if (placement === "bottom") {
          left = clampLeft(rect.left);
          top = rect.bottom + gap;
        } else if (placement === "top") {
          left = clampLeft(rect.left);
          top = rect.top - gap - cardH;
        } else {
          /* 目标占据大部分视口或屏幕较窄时，选可用空隙更大的一侧并严格夹紧在可视区域内 */
          const spaceBelow = vh - rect.bottom;
          const spaceAbove = rect.top;
          left = inSidebar && rect.right + gap + cardW * 0.6 <= vw ? rect.right + gap : centerX;
          top = spaceBelow >= spaceAbove ? rect.bottom + gap : rect.top - gap - cardH;
        }

        card.style.left = `${Math.round(clampLeft(left))}px`;
        card.style.top = `${Math.round(clampTop(top))}px`;
        card.style.transform = "";
        if (card.dataset) card.dataset.tourPlacement = placement || "clamped";
      } else {
        card.style.left = "50%";
        card.style.top = "50%";
        card.style.transform = "translate(-50%, -50%)";
        if (card.dataset) card.dataset.tourPlacement = "center";
      }
    }
  }

  function repositionCurrent() {
    if (!active || !layer) return;
    const list = resolveSteps();
    const current = (list.length ? list : STEPS)[index];
    positionCard(findStepTarget(current));
  }

  function renderStep() {
    if (!layer || !active) return;
    clearSettleTimers();
    cancelRepositionRaf();
    const steps = resolveSteps();
    const list = steps.length ? steps : STEPS;
    index = Math.max(0, Math.min(index, list.length - 1));
    const current = list[index];
    const target = findStepTarget(current);
    const didScroll = ensureTargetVisible(target);
    const isLast = index === list.length - 1;
    layer.innerHTML = `<div class="ctour-backdrop" data-tour-backdrop></div>
      <div class="ctour-spotlight" data-tour-spotlight aria-hidden="true"></div>
      <section class="ctour-card" data-tour-card role="dialog" aria-modal="true" aria-labelledby="ctourTitle">
        <header class="ctour-head">
          <span class="ctour-step-tag">新手导览 · ${index + 1} / ${list.length}</span>
          <button type="button" class="ctour-close" data-tour-action="close" aria-label="关闭导览">×</button>
        </header>
        <h4 id="ctourTitle">${esc(current.title)}</h4>
        <p>${esc(current.body)}</p>
        <div class="ctour-dots" aria-hidden="true">${list.map((_, i) => `<i class="${i === index ? "is-on" : ""}"></i>`).join("")}</div>
        <footer class="ctour-foot">
          <button type="button" class="button small" data-tour-action="close">跳过</button>
          <span class="ctour-grow"></span>
          ${index > 0 ? '<button type="button" class="button small" data-tour-action="prev">上一步</button>' : ""}
          <button type="button" class="button small primary" data-tour-action="${isLast ? "finish" : "next"}">${isLast ? "开始陪伴" : "下一步"}</button>
        </footer>
      </section>`;
    positionCard(target);
    if (rafFn()) {
      scheduleReposition();
    }
    if (didScroll && typeof setTimeout === "function") {
      settleTimers.push(setTimeout(() => repositionCurrent(), 120));
      settleTimers.push(setTimeout(() => repositionCurrent(), 300));
    }
  }

  function onLayerClick(event) {
    const action = event.target?.closest?.("[data-tour-action]")?.dataset?.tourAction;
    if (action === "close" || action === "finish" || event.target?.matches?.("[data-tour-backdrop]")) {
      stop(true);
      return;
    }
    if (action === "prev" && index > 0) { index--; renderStep(); return; }
    if (action === "next") { index++; renderStep(); }
  }

  function onKeydown(event) {
    if (!active) return;
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === "Escape") {
      event.preventDefault?.();
      event.stopPropagation?.();
      stop(true);
      return;
    }
    if (event.key === "Tab" && typeof layer?.querySelectorAll === "function") {
      const focusables = Array.from(layer.querySelectorAll(".ctour-card button:not([disabled])"));
      if (focusables.length > 0 && typeof document !== "undefined") {
        const currentIdx = focusables.indexOf(document.activeElement);
        event.preventDefault?.();
        const nextIdx = event.shiftKey
          ? (currentIdx <= 0 ? focusables.length - 1 : currentIdx - 1)
          : (currentIdx < 0 || currentIdx >= focusables.length - 1 ? 0 : currentIdx + 1);
        focusables[nextIdx]?.focus?.();
        return;
      }
    }
    const steps = resolveSteps();
    const list = steps.length ? steps : STEPS;
    const isLast = index >= list.length - 1;
    if (event.key === "ArrowRight") {
      event.preventDefault?.();
      if (isLast) {
        stop(true);
      } else {
        index++;
        renderStep();
      }
      return;
    }
    if (event.key === "ArrowLeft" && index > 0) {
      event.preventDefault?.();
      index--;
      renderStep();
      return;
    }
    if (event.key === "Enter") {
      const actionEl = event.target?.closest?.("[data-tour-action]")
        || (typeof document !== "undefined" ? document.activeElement?.closest?.("[data-tour-action]") : null);
      const action = actionEl?.dataset?.tourAction;
      if (action) {
        event.preventDefault?.();
        if (action === "close" || action === "finish") {
          stop(true);
        } else if (action === "prev" && index > 0) {
          index--;
          renderStep();
        } else if (action === "next") {
          if (isLast) stop(true);
          else { index++; renderStep(); }
        }
      } else if (isLast) {
        event.preventDefault?.();
        stop(true);
      }
    }
  }

  function onResize() {
    scheduleReposition();
  }

  function onScroll() {
    scheduleReposition();
  }

  function dismissPrompt() {
    storageSet(SEEN_KEY, "1");
    if (promptEl) { promptEl.remove?.(); promptEl = null; }
  }

  function stop(markSeen = false) {
    clearSettleTimers();
    cancelRepositionRaf();
    if (markSeen) storageSet(SEEN_KEY, "1");
    active = false;
    if (layer) {
      layer.removeEventListener?.("click", onLayerClick);
      layer.remove?.();
      layer = null;
    }
    document.removeEventListener?.("keydown", onKeydown);
    window.removeEventListener?.("resize", onResize);
    window.removeEventListener?.("scroll", onScroll, true);
    if (returnFocusEl && returnFocusEl.isConnected !== false && typeof returnFocusEl.focus === "function") {
      try { returnFocusEl.focus(); } catch (_) {}
    }
    returnFocusEl = null;
  }

  function start(startIndex = 0) {
    const opener = typeof document !== "undefined" ? document.activeElement : null;
    dismissPrompt();
    stop(false);
    if (typeof document === "undefined" || !document.body) return false;
    returnFocusEl = opener;
    active = true;
    index = Math.max(0, Number(startIndex) || 0);
    layer = document.createElement("div");
    layer.className = "ctour-layer";
    layer.dataset.companionTour = "active";
    layer.addEventListener("click", onLayerClick);
    document.body.appendChild(layer);
    document.addEventListener?.("keydown", onKeydown);
    window.addEventListener?.("resize", onResize, { passive: true });
    window.addEventListener?.("scroll", onScroll, { capture: true, passive: true });
    renderStep();
    return true;
  }

  function maybeOfferFirstVisit() {
    if (storageGet(SEEN_KEY) === "1" || active || promptEl) return false;
    if (typeof document === "undefined" || !document.body) return false;
    promptEl = document.createElement("aside");
    promptEl.className = "ctour-invite";
    promptEl.setAttribute("role", "status");
    promptEl.innerHTML = `<div class="ctour-invite-copy">
      <strong>🌿 第一次来陪伴小屋？</strong>
      <span>30 秒带你认认屋里的常用入口、全局搜索与配置层级，不打断当前操作。</span>
    </div>
    <div class="ctour-invite-actions">
      <button type="button" class="button small primary" data-tour-invite="start">带我看看</button>
      <button type="button" class="button small" data-tour-invite="dismiss">不用了</button>
    </div>`;
    promptEl.addEventListener("click", event => {
      const act = event.target?.closest?.("[data-tour-invite]")?.dataset?.tourInvite;
      if (act === "start") start(0);
      else if (act === "dismiss") dismissPrompt();
    });
    document.body.appendChild(promptEl);
    return true;
  }

  return { start, stop, maybeOfferFirstVisit, isActive: () => active, STEPS };
})();
