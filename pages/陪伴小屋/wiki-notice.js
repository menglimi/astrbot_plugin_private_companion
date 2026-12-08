/* 陪伴小屋首次安装 / 升级本版本 Wiki 阅读提示弹窗（先打开或复制 Wiki，再进入 10 秒不可跳过倒计时）。
 *
 * 三阶段交互编排（waiting_action -> counting -> unlocked）：
 *   1. waiting_action：弹窗打开后不自动倒计时，顶部 2 步进度条与高亮卡片明确指引用户先点击
 *      「打开插件 Wiki」或「复制 Wiki 地址」。期间倒计时标为「待开始」，确认按钮保持禁用。
 *   2. counting：用户点击任一按钮后立即开始 10 秒墙钟倒计时（Date.now() + 10s，配合 visibilitychange
 *      确保切到新标签页阅读 Wiki 后返回即同步真实耗时）；重复点击不会重置倒计时。
 *   3. unlocked：倒计时结束后解锁确认按钮，点击立即关闭并持久化到服务端 /page/hint-preferences（wikiNotice: true）。
 *
 * 持久化口径：
 *   - 真实 AstrBot 管理面板以 sandboxed opaque-origin iframe 承载本页，
 *     localStorage 会抛 SecurityError，因此首选服务端按 Dashboard 账号存储的
 *     /page/hint-preferences（键名 wikiNotice）。
 *   - 打开页面时先等待 GET page/hint-preferences 结论再决定是否展示，
 *     已确认用户绝不闪现弹窗。
 *   - 仅当宿主 API 不可用（独立预览 / bridge_unavailable）时才降级到
 *     try/catch 保护下的 localStorage。
 */
"use strict";
window.CompanionWikiNotice = (() => {
  const WIKI_URL = "https://vue.syuan.org";
  const HINT_KEY = "wikiNotice";
  const COUNTDOWN_SECONDS = 10;
  const LOCAL_STORAGE_KEY = "companion-v2-wiki-notice-dismissed-v1";
  const TICK_MS = 200;

  let dismissed = null;
  let loadedSource = "";
  let inflightLoad = null;
  let bootPromise = null;
  let lastPersist = null;

  let dialogNode = null;
  const boundDialogs = new WeakSet();
  let active = false;
  let stage = "idle"; // "idle" | "waiting_action" | "counting" | "unlocked"
  let triggerSource = "";
  let allowClose = false;
  let reopening = false;
  let durationMs = COUNTDOWN_SECONDS * 1000;
  let deadline = 0;
  let countdownTimer = null;
  let copyResetTimer = null;
  let nudgeTimer = null;
  let returnFocusEl = null;
  let closeWaiters = [];
  let settledResolvers = [];
  let settled = false;
  let settledResult = null;
  const listeners = new Set();

  const product = () => window.CompanionProduct;
  const nowMs = () => Date.now();

  const BOOK_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 7v14"/><path d="M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"/></svg>';
  const EXTERNAL_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 3h6v6"/><path d="M10 14 21 3"/><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/></svg>';
  const COPY_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="14" height="14" x="8" y="8" rx="2" ry="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>';
  const CHECK_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>';
  const ARROW_RIGHT_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg>';
  const COMPASS_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/></svg>';
  const HELP_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/></svg>';
  const CODE_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>';

  const DIALOG_INNER_HTML = `
    <div class="wiki-notice-surface">
      <header class="wiki-notice-head">
        <span class="wiki-notice-mark" aria-hidden="true">${BOOK_ICON}</span>
        <div class="wiki-notice-head-copy">
          <span class="wiki-notice-badge">使用前必读 · 仅首次提示</span>
          <h2 id="wikiNoticeTitle">使用「我会永远陪着你」前，请先阅读插件 Wiki</h2>
        </div>
      </header>
      <div class="wiki-notice-body">
        <ol class="wiki-notice-stepper" aria-label="阅读提示步骤">
          <li class="wiki-notice-step" data-wiki-step="1" data-step-state="active" aria-current="step">
            <span class="wiki-notice-step-num" data-wiki-step-1-num aria-hidden="true">1</span>
            <span class="wiki-notice-step-text" data-wiki-step-1-label>打开或复制 Wiki</span>
          </li>
          <li class="wiki-notice-step-arrow" aria-hidden="true">${ARROW_RIGHT_ICON}</li>
          <li class="wiki-notice-step" data-wiki-step="2" data-step-state="pending">
            <span class="wiki-notice-step-num" data-wiki-step-2-num aria-hidden="true">2</span>
            <span class="wiki-notice-step-text" data-wiki-step-2-label>等待 10 秒后关闭</span>
          </li>
        </ol>
        <section class="wiki-notice-link-card" data-wiki-link-card aria-label="插件官方 Wiki 地址">
          <div class="wiki-notice-link-top">
            <div class="wiki-notice-link-meta">
              <span class="wiki-notice-link-label">插件官方 Wiki</span>
              <code class="wiki-notice-url">${WIKI_URL}</code>
            </div>
            <span class="wiki-notice-card-badge" data-wiki-card-badge>第 1 步 · 点击任一按钮开始倒计时</span>
          </div>
          <div class="wiki-notice-link-actions">
            <a class="button primary small wiki-notice-open-link" href="${WIKI_URL}" target="_blank" rel="noopener noreferrer" data-wiki-notice-link>
              ${EXTERNAL_ICON}<span>打开插件 Wiki</span>
            </a>
            <button type="button" class="button small wiki-notice-copy-btn" data-wiki-notice-copy>
              ${COPY_ICON}<span data-wiki-notice-copy-label>复制 Wiki 地址</span>
            </button>
          </div>
        </section>
        <p id="wikiNoticeDesc" class="wiki-notice-lead">
          插件官方文档完整整理了安装配置、常见问题与二次开发指南，建议在使用前先查阅：
        </p>
        <ul class="wiki-notice-points">
          <li class="wiki-notice-point">
            <span class="wiki-notice-point-icon" aria-hidden="true">${COMPASS_ICON}</span>
            <div>
              <strong>安装与首次配置</strong>
              <p>查看 AstrBot 版本要求、私聊与群聊窗口绑定、模型分流及基础功能配置。</p>
            </div>
          </li>
          <li class="wiki-notice-point">
            <span class="wiki-notice-point-icon" aria-hidden="true">${HELP_ICON}</span>
            <div>
              <strong>功能详解与常见问题（FAQ）</strong>
              <p>涵盖日常陪伴、长期记忆搭档「我会牢牢记住你」、内置拓展能力与常见排查方案。</p>
            </div>
          </li>
          <li class="wiki-notice-point">
            <span class="wiki-notice-point-icon" aria-hidden="true">${CODE_ICON}</span>
            <div>
              <strong>二次开发与源码修改指南</strong>
              <p>如果你尝试二次开发插件或者尝试自己改源码，请先阅读 Wiki，架构说明与约定会给你带来帮助。</p>
            </div>
          </li>
        </ul>
      </div>
      <footer class="wiki-notice-foot">
        <p class="wiki-notice-status" data-wiki-notice-status role="status" aria-live="polite"></p>
        <div class="wiki-notice-progress-wrap">
          <div class="wiki-notice-progress-meta">
            <span class="wiki-notice-phase" data-wiki-notice-phase>请先点击上方「打开插件 Wiki」或「复制 Wiki 地址」开始 10 秒倒计时</span>
            <span class="wiki-notice-timer" data-wiki-notice-timer>待开始</span>
          </div>
          <div class="wiki-notice-progress-track" aria-hidden="true">
            <div class="wiki-notice-progress-bar" data-wiki-notice-progress></div>
          </div>
        </div>
        <div class="wiki-notice-actions">
          <span class="wiki-notice-once-note">仅在首次安装或升级到本版本时提示一次</span>
          <button type="button" id="wikiNoticeConfirm" class="button primary wiki-notice-confirm" data-wiki-notice-confirm disabled aria-disabled="true">请先打开或复制 Wiki</button>
        </div>
      </footer>
    </div>
  `;

  function safeStorageGet(key) {
    try {
      const store = typeof localStorage !== "undefined" ? localStorage : window.localStorage;
      return store && typeof store.getItem === "function" ? store.getItem(key) : null;
    } catch (_) {
      return null;
    }
  }

  function safeStorageSet(key, value) {
    try {
      const store = typeof localStorage !== "undefined" ? localStorage : window.localStorage;
      if (!store) return false;
      if (value === null || value === undefined) {
        if (typeof store.removeItem === "function") store.removeItem(key);
      } else if (typeof store.setItem === "function") {
        store.setItem(key, String(value));
      }
      return true;
    } catch (_) {
      return false;
    }
  }

  function emit() {
    const snapshot = { dismissed, source: loadedSource, open: isOpen(), stage };
    for (const fn of [...listeners]) {
      try { fn(snapshot); } catch (_) {}
    }
  }

  function subscribe(fn) {
    if (typeof fn !== "function") return () => {};
    listeners.add(fn);
    return () => listeners.delete(fn);
  }

  function resolveSettled(result) {
    settled = true;
    settledResult = result;
    const waiters = settledResolvers;
    settledResolvers = [];
    for (const resolve of waiters) {
      try { resolve(result); } catch (_) {}
    }
  }

  function resolveCloseWaiters(result) {
    const waiters = closeWaiters;
    closeWaiters = [];
    for (const resolve of waiters) {
      try { resolve(result); } catch (_) {}
    }
  }

  function totalSeconds() {
    return Math.max(0, Math.ceil(durationMs / 1000));
  }

  function remainingMs() {
    if (!active || stage === "unlocked") return 0;
    if (stage === "waiting_action") return durationMs;
    return Math.max(0, deadline - nowMs());
  }

  function remainingSeconds() {
    if (!active || stage === "unlocked") return 0;
    if (stage === "waiting_action") return totalSeconds();
    const ms = remainingMs();
    return ms <= 0 ? 0 : Math.ceil(ms / 1000);
  }

  function currentStage() {
    return active ? stage : "idle";
  }

  function isOpen() {
    if (!active) return false;
    if (!dialogNode) return true;
    return Boolean(dialogNode.open || dialogNode.hasAttribute?.("open"));
  }

  function isLocked() {
    if (!active) return false;
    if (stage === "waiting_action") return true;
    if (stage === "counting") return remainingMs() > 0;
    return false;
  }

  function isDismissed() {
    return dismissed;
  }

  function setStatus(text, tone = "") {
    const el = dialogNode?.querySelector?.("[data-wiki-notice-status]");
    if (!el) return;
    el.textContent = text || "";
    if (tone) el.dataset.tone = tone;
    else if (el.dataset) delete el.dataset.tone;
  }

  function clearTimers() {
    if (countdownTimer !== null) {
      clearInterval(countdownTimer);
      countdownTimer = null;
    }
    if (copyResetTimer !== null) {
      clearTimeout(copyResetTimer);
      copyResetTimer = null;
    }
    if (nudgeTimer !== null) {
      clearTimeout(nudgeTimer);
      nudgeTimer = null;
    }
  }

  function detachGlobalGuards() {
    document?.removeEventListener?.("keydown", onGlobalKeydown, true);
    document?.removeEventListener?.("visibilitychange", onVisibilityChange);
    window?.removeEventListener?.("pagehide", onPageUnload);
    window?.removeEventListener?.("beforeunload", onPageUnload);
  }

  function onPageUnload() {
    clearTimers();
    detachGlobalGuards();
  }

  function onVisibilityChange() {
    if (!active || stage !== "counting") return;
    if (document?.hidden) return;
    syncCountdown();
  }

  function nudgeWikiCard() {
    const card = dialogNode?.querySelector?.("[data-wiki-link-card]");
    if (!card || !card.dataset) return;
    delete card.dataset.nudge;
    if (typeof card.offsetWidth === "number") void card.offsetWidth;
    card.dataset.nudge = "true";
    if (nudgeTimer !== null) clearTimeout(nudgeTimer);
    nudgeTimer = setTimeout(() => {
      nudgeTimer = null;
      if (card?.dataset) delete card.dataset.nudge;
    }, 760);
  }

  function notifyLockedAttempt() {
    if (stage === "waiting_action") {
      setStatus(
        `请先点击上方「打开插件 Wiki」或「复制 Wiki 地址」，触发后再等待 ${totalSeconds()} 秒即可关闭。`,
        "warn",
      );
      nudgeWikiCard();
      return;
    }
    setStatus(`请先阅读上方 Wiki 提示，${remainingSeconds()} 秒后即可关闭。`, "warn");
  }

  function onGlobalKeydown(event) {
    if (!isOpen()) return;
    const key = String(event?.key || "");
    const lower = key.toLowerCase();
    if (key === "Escape") {
      event.preventDefault?.();
      event.stopImmediatePropagation?.();
      event.stopPropagation?.();
      if (isLocked()) {
        notifyLockedAttempt();
      } else {
        confirmAndClose();
      }
      return;
    }
    if ((event.metaKey || event.ctrlKey) && lower === "k") {
      event.preventDefault?.();
      event.stopImmediatePropagation?.();
      event.stopPropagation?.();
      return;
    }
    if (key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault?.();
      event.stopImmediatePropagation?.();
      event.stopPropagation?.();
    }
  }

  function syncStepper(remSec) {
    if (!dialogNode) return;
    const step1 = dialogNode.querySelector?.('[data-wiki-step="1"]');
    const step2 = dialogNode.querySelector?.('[data-wiki-step="2"]');
    const step1Num = dialogNode.querySelector?.("[data-wiki-step-1-num]");
    const step2Num = dialogNode.querySelector?.("[data-wiki-step-2-num]");
    const step1Label = dialogNode.querySelector?.("[data-wiki-step-1-label]");
    const step2Label = dialogNode.querySelector?.("[data-wiki-step-2-label]");
    const cardBadge = dialogNode.querySelector?.("[data-wiki-card-badge]");

    const isWaiting = stage === "waiting_action";
    const isCounting = stage === "counting";
    const isUnlocked = stage === "unlocked";

    if (step1) {
      if (step1.dataset) step1.dataset.stepState = isWaiting ? "active" : "done";
      if (isWaiting) step1.setAttribute?.("aria-current", "step");
      else step1.removeAttribute?.("aria-current");
    }
    if (step1Num) step1Num.textContent = isWaiting ? "1" : "✓";
    if (step1Label) step1Label.textContent = isWaiting ? "打开或复制 Wiki" : "已获取 Wiki";

    if (step2) {
      if (step2.dataset) step2.dataset.stepState = isWaiting ? "pending" : isCounting ? "active" : "done";
      if (isCounting) step2.setAttribute?.("aria-current", "step");
      else step2.removeAttribute?.("aria-current");
    }
    if (step2Num) step2Num.textContent = isUnlocked ? "✓" : "2";
    if (step2Label) {
      step2Label.textContent = isWaiting
        ? `等待 ${totalSeconds()} 秒后关闭`
        : isCounting
        ? `倒计时 ${remSec}s`
        : "已可关闭";
    }
    if (cardBadge) {
      cardBadge.textContent = isWaiting
        ? "第 1 步 · 点击任一按钮开始倒计时"
        : isCounting
        ? "✓ 已触发倒计时"
        : "✓ 已完成阅读提示";
    }
  }

  function syncCountdown() {
    if (!dialogNode) return 0;
    const prevStage = stage;
    let remMs = 0;
    let remSec = 0;
    let progress = 0;

    if (stage === "waiting_action") {
      remMs = durationMs;
      remSec = totalSeconds();
      progress = 0;
    } else if (stage === "counting") {
      remMs = Math.max(0, deadline - nowMs());
      remSec = remMs <= 0 ? 0 : Math.ceil(remMs / 1000);
      progress = durationMs <= 0 ? 1 : Math.min(1, Math.max(0, (durationMs - remMs) / durationMs));
      if (remMs <= 0) {
        stage = "unlocked";
        remSec = 0;
        progress = 1;
      }
    } else if (stage === "unlocked") {
      remMs = 0;
      remSec = 0;
      progress = 1;
    }

    const isWaiting = stage === "waiting_action";
    const isUnlocked = stage === "unlocked";

    if (dialogNode.dataset) {
      dialogNode.dataset.stage = stage;
      dialogNode.dataset.locked = isUnlocked ? "false" : "true";
      dialogNode.dataset.unlocked = isUnlocked ? "true" : "false";
    }

    syncStepper(remSec);

    const bar = dialogNode.querySelector?.("[data-wiki-notice-progress]");
    if (bar?.style) {
      if (typeof bar.style.setProperty === "function") {
        bar.style.setProperty("--wiki-notice-progress", progress.toFixed(4));
      } else {
        bar.style.transform = `scaleX(${progress.toFixed(4)})`;
      }
    }

    const timerEl = dialogNode.querySelector?.("[data-wiki-notice-timer]");
    if (timerEl) {
      timerEl.textContent = isWaiting ? "待开始" : isUnlocked ? "已解锁" : `${remSec}s`;
    }

    const phaseEl = dialogNode.querySelector?.("[data-wiki-notice-phase]");
    if (phaseEl) {
      phaseEl.textContent = isWaiting
        ? `请先点击上方「打开插件 Wiki」或「复制 Wiki 地址」开始 ${totalSeconds()} 秒倒计时`
        : isUnlocked
        ? "倒计时已完成，现在可以关闭并进入陪伴小屋"
        : "正在倒计时，请先阅读 Wiki，结束后即可关闭本提示";
    }

    const confirmBtn = dialogNode.querySelector?.("[data-wiki-notice-confirm]");
    if (confirmBtn) {
      confirmBtn.disabled = !isUnlocked;
      confirmBtn.setAttribute?.("aria-disabled", isUnlocked ? "false" : "true");
      confirmBtn.textContent = isWaiting
        ? "请先打开或复制 Wiki"
        : isUnlocked
        ? "我已阅读并了解，进入陪伴小屋"
        : `请阅读 Wiki（${remSec}s）`;
    }

    if (isUnlocked && prevStage !== "unlocked") {
      if (countdownTimer !== null) {
        clearInterval(countdownTimer);
        countdownTimer = null;
      }
      setStatus("倒计时结束，可以点击下方按钮进入陪伴小屋。", "ok");
      const activeEl = document?.activeElement;
      if (confirmBtn && (!activeEl || activeEl === document.body || activeEl === dialogNode)) {
        try { confirmBtn.focus?.({ preventScroll: true }); } catch (_) {}
      }
      emit();
    } else if (isUnlocked && countdownTimer !== null) {
      clearInterval(countdownTimer);
      countdownTimer = null;
    }

    return remSec;
  }

  function triggerCountdown(source = "open") {
    if (!active || stage !== "waiting_action") return false;
    triggerSource = source === "copy" ? "copy" : "open";
    const card = dialogNode?.querySelector?.("[data-wiki-link-card]");
    if (card?.dataset) delete card.dataset.nudge;
    if (nudgeTimer !== null) {
      clearTimeout(nudgeTimer);
      nudgeTimer = null;
    }

    if (durationMs <= 0) {
      stage = "unlocked";
      deadline = nowMs();
      syncCountdown();
      emit();
      return true;
    }

    stage = "counting";
    deadline = nowMs() + durationMs;
    syncCountdown();

    if (triggerSource === "open") {
      setStatus(`已打开插件 Wiki，请先查阅文档，${totalSeconds()} 秒倒计时结束后即可关闭。`, "ok");
    }

    if (countdownTimer !== null) clearInterval(countdownTimer);
    countdownTimer = setInterval(() => {
      if (!active || stage !== "counting") {
        if (countdownTimer !== null) {
          clearInterval(countdownTimer);
          countdownTimer = null;
        }
        return;
      }
      syncCountdown();
    }, TICK_MS);

    emit();
    return true;
  }

  function reopenLocked(dialog) {
    if (!dialog || reopening || dialog.isConnected === false) return;
    reopening = true;
    try {
      if (!dialog.open) {
        if (typeof dialog.showModal === "function") dialog.showModal();
        else dialog.setAttribute?.("open", "");
      }
    } catch (_) {
      try { dialog.setAttribute?.("open", ""); } catch (_) {}
    } finally {
      reopening = false;
    }
    syncCountdown();
  }

  async function copyWikiUrl({ triggeredCountdown = null } = {}) {
    const startedNow = typeof triggeredCountdown === "boolean"
      ? triggeredCountdown
      : triggerCountdown("copy");

    let copied = false;
    try {
      if (typeof navigator !== "undefined" && navigator?.clipboard?.writeText) {
        await navigator.clipboard.writeText(WIKI_URL);
        copied = true;
      }
    } catch (_) {}
    if (!copied && typeof document !== "undefined" && typeof document.createElement === "function") {
      try {
        const area = document.createElement("textarea");
        area.value = WIKI_URL;
        area.setAttribute?.("readonly", "");
        if (area.style) {
          area.style.position = "fixed";
          area.style.top = "-9999px";
          area.style.opacity = "0";
        }
        const host = dialogNode && dialogNode.isConnected !== false ? dialogNode : document.body;
        host?.appendChild?.(area);
        area.focus?.({ preventScroll: true });
        area.select?.();
        copied = Boolean(document.execCommand?.("copy"));
        area.remove?.();
      } catch (_) {}
    }
    const copyBtn = dialogNode?.querySelector?.("[data-wiki-notice-copy]");
    if (copyBtn) {
      copyBtn.dataset.copied = copied ? "true" : "false";
      const label = copyBtn.querySelector?.("[data-wiki-notice-copy-label]");
      if (label) label.textContent = copied ? "已复制地址" : "复制 Wiki 地址";
      const iconEl = copyBtn.querySelector?.("svg");
      if (copied && iconEl && typeof copyBtn.innerHTML === "string") {
        copyBtn.innerHTML = `${CHECK_ICON}<span data-wiki-notice-copy-label>已复制地址</span>`;
      }
      if (copyResetTimer !== null) clearTimeout(copyResetTimer);
      if (copied) {
        copyResetTimer = setTimeout(() => {
          copyResetTimer = null;
          if (!copyBtn) return;
          if (copyBtn.dataset) delete copyBtn.dataset.copied;
          if (typeof copyBtn.innerHTML === "string") {
            copyBtn.innerHTML = `${COPY_ICON}<span data-wiki-notice-copy-label>复制 Wiki 地址</span>`;
          }
        }, 2400);
      }
    }
    if (startedNow && stage === "counting") {
      setStatus(
        copied
          ? `已复制 Wiki 地址，请前往浏览器查阅，${totalSeconds()} 秒倒计时结束后即可关闭。`
          : `未能自动复制，请手动复制地址（${WIKI_URL}）前往查阅，${totalSeconds()} 秒倒计时结束后即可关闭。`,
        copied ? "ok" : "warn",
      );
    } else if (stage !== "unlocked" || !startedNow) {
      setStatus(
        copied
          ? `已复制 Wiki 地址：${WIKI_URL}`
          : `未能自动复制，请手动复制地址：${WIKI_URL}`,
        copied ? "ok" : "warn",
      );
    }
    return copied;
  }

  function isHostApiUnavailableError(error) {
    const code = error?.code || "";
    return code === "bridge_unavailable";
  }

  async function load({ force = false } = {}) {
    if (!force && dismissed !== null && loadedSource) {
      return { dismissed, source: loadedSource };
    }
    if (inflightLoad && !force) return inflightLoad;

    const api = product();
    const request = (async () => {
      if (!api || typeof api.request !== "function") {
        dismissed = safeStorageGet(LOCAL_STORAGE_KEY) === "1";
        loadedSource = "local";
        emit();
        return { dismissed, source: loadedSource };
      }
      try {
        const result = await api.request("GET", "page/hint-preferences");
        const hints = result?.dismissedHints;
        if (hints && typeof hints === "object") {
          dismissed = hints[HINT_KEY] === true;
          loadedSource = "server";
          emit();
          return { dismissed, source: loadedSource };
        }
        dismissed = false;
        loadedSource = "server";
        emit();
        return { dismissed, source: loadedSource };
      } catch (error) {
        if (isHostApiUnavailableError(error)) {
          dismissed = safeStorageGet(LOCAL_STORAGE_KEY) === "1";
          loadedSource = "local";
          emit();
          return { dismissed, source: loadedSource };
        }
        return { dismissed: null, source: "error", error };
      }
    })();

    inflightLoad = request;
    try {
      return await request;
    } finally {
      if (inflightLoad === request) inflightLoad = null;
    }
  }

  async function setDismissed(flag) {
    const next = Boolean(flag);
    const api = product();
    if (!api || typeof api.request !== "function") {
      safeStorageSet(LOCAL_STORAGE_KEY, next ? "1" : "0");
      dismissed = next;
      loadedSource = "local";
      emit();
      return dismissed;
    }
    try {
      const result = await api.request("POST", "page/hint-preferences", {
        key: HINT_KEY,
        dismissed: next,
      });
      const saved = Boolean(result?.dismissedHints?.[HINT_KEY] ?? next);
      dismissed = saved;
      loadedSource = "server";
      emit();
      return dismissed;
    } catch (error) {
      if (isHostApiUnavailableError(error)) {
        safeStorageSet(LOCAL_STORAGE_KEY, next ? "1" : "0");
        dismissed = next;
        loadedSource = "local";
        emit();
        return dismissed;
      }
      throw error;
    }
  }

  function persistDismissalInBackground() {
    const pending = setDismissed(true).catch(error => {
      try {
        console.warn("[CompanionV2] Failed to persist wikiNotice dismissal", error?.code || error?.message || error);
      } catch (_) {}
      return false;
    });
    lastPersist = pending;
    return pending;
  }

  function finishClose({ persist = true } = {}) {
    clearTimers();
    detachGlobalGuards();
    active = false;
    stage = "idle";
    triggerSource = "";
    allowClose = true;
    let persistPromise = null;
    if (persist) {
      dismissed = true;
      persistPromise = persistDismissalInBackground();
    }
    try {
      if (dialogNode) {
        if (dialogNode.open && typeof dialogNode.close === "function") {
          dialogNode.close("confirm");
        } else {
          dialogNode.removeAttribute?.("open");
        }
      }
    } catch (_) {
      try { dialogNode?.removeAttribute?.("open"); } catch (_) {}
    } finally {
      allowClose = false;
    }
    if (returnFocusEl && typeof returnFocusEl.focus === "function" && returnFocusEl.isConnected !== false) {
      try { returnFocusEl.focus({ preventScroll: true }); } catch (_) {}
    }
    returnFocusEl = null;
    emit();
    const outcome = { opened: true, dismissed: Boolean(dismissed), source: loadedSource || "server" };
    resolveCloseWaiters(outcome);
    return persistPromise;
  }

  function confirmAndClose() {
    if (!active) return null;
    if (stage === "counting") syncCountdown();
    if (isLocked()) {
      syncCountdown();
      notifyLockedAttempt();
      return null;
    }
    return finishClose({ persist: true });
  }

  function bindDialog(dialog) {
    if (!dialog || boundDialogs.has(dialog)) return;
    boundDialogs.add(dialog);

    dialog.addEventListener("cancel", event => {
      event.preventDefault?.();
      event.stopPropagation?.();
      if (!active) return;
      if (stage === "counting") syncCountdown();
      if (isLocked()) {
        notifyLockedAttempt();
        return;
      }
      confirmAndClose();
    });

    dialog.addEventListener("close", () => {
      if (!active || allowClose) return;
      if (stage === "counting") syncCountdown();
      if (isLocked()) {
        reopenLocked(dialog);
        notifyLockedAttempt();
        return;
      }
      finishClose({ persist: true });
    });

    dialog.addEventListener("auxclick", event => {
      if (!active || event?.button !== 1) return;
      const linkTrigger = event.target?.closest?.("[data-wiki-notice-link]");
      if (linkTrigger) {
        triggerCountdown("open");
      }
    });

    dialog.addEventListener("click", event => {
      if (event.target === dialog) {
        event.preventDefault?.();
        if (stage === "counting") syncCountdown();
        if (isLocked()) {
          notifyLockedAttempt();
        }
        return;
      }
      const linkTrigger = event.target?.closest?.("[data-wiki-notice-link]");
      if (linkTrigger) {
        triggerCountdown("open");
        return;
      }
      const copyTrigger = event.target?.closest?.("[data-wiki-notice-copy]");
      if (copyTrigger) {
        event.preventDefault?.();
        const started = triggerCountdown("copy");
        void copyWikiUrl({ triggeredCountdown: started });
        return;
      }
      const confirmTrigger = event.target?.closest?.("[data-wiki-notice-confirm]");
      if (confirmTrigger) {
        event.preventDefault?.();
        confirmAndClose();
      }
    });
  }

  function ensureDialog() {
    if (typeof document === "undefined") return null;
    let node = document.getElementById?.("wikiNoticeDialog") || document.querySelector?.("#wikiNoticeDialog") || dialogNode;
    if (!node && typeof document.createElement === "function") {
      node = document.createElement("dialog");
      node.id = "wikiNoticeDialog";
      node.className = "wiki-notice-dialog";
      node.setAttribute("aria-modal", "true");
      node.setAttribute("aria-labelledby", "wikiNoticeTitle");
      node.setAttribute("aria-describedby", "wikiNoticeDesc");
      node.innerHTML = DIALOG_INNER_HTML;
      document.body?.appendChild?.(node);
    } else if (node) {
      node.setAttribute?.("aria-modal", "true");
      node.setAttribute?.("aria-labelledby", "wikiNoticeTitle");
      node.setAttribute?.("aria-describedby", "wikiNoticeDesc");
      if (!node.querySelector?.("[data-wiki-notice-confirm]")) {
        node.innerHTML = DIALOG_INNER_HTML;
      }
    }
    if (node) {
      dialogNode = node;
      bindDialog(node);
    }
    return node;
  }

  function isRoomReady() {
    const root = typeof document !== "undefined" ? document.documentElement : null;
    if (!root) return true;
    if (root.hasAttribute?.("data-room-ready")) return true;
    if (root.dataset && Object.prototype.hasOwnProperty.call(root.dataset, "roomReady")) return true;
    if (root.dataset?.motion === "off") return true;
    return false;
  }

  function waitForRoomReady({ timeoutMs = 7500 } = {}) {
    if (isRoomReady()) return Promise.resolve(true);
    return new Promise(resolve => {
      let done = false;
      let observer = null;
      let timer = null;
      const finish = value => {
        if (done) return;
        done = true;
        if (observer) {
          try { observer.disconnect(); } catch (_) {}
          observer = null;
        }
        if (timer !== null) {
          clearTimeout(timer);
          timer = null;
        }
        resolve(value);
      };
      const root = document.documentElement;
      if (typeof MutationObserver === "function" && root) {
        try {
          observer = new MutationObserver(() => {
            if (isRoomReady()) finish(true);
          });
          observer.observe(root, { attributes: true, attributeFilter: ["data-room-ready", "data-motion"] });
        } catch (_) {}
      }
      if (isRoomReady()) {
        finish(true);
        return;
      }
      timer = setTimeout(() => finish(false), Math.max(0, Number(timeoutMs) || 7500));
    });
  }

  function open({ durationSeconds = COUNTDOWN_SECONDS, force = false } = {}) {
    const dialog = ensureDialog();
    if (!dialog) return Promise.resolve({ opened: false, dismissed: Boolean(dismissed), source: loadedSource });
    if (active && !force) {
      return new Promise(resolve => closeWaiters.push(resolve));
    }
    clearTimers();
    const seconds = Number.isFinite(Number(durationSeconds)) && Number(durationSeconds) >= 0
      ? Number(durationSeconds)
      : COUNTDOWN_SECONDS;
    durationMs = seconds * 1000;
    deadline = 0;
    active = true;
    stage = "waiting_action";
    triggerSource = "";
    allowClose = false;
    returnFocusEl = document?.activeElement && document.activeElement !== document.body
      ? document.activeElement
      : null;

    setStatus("");
    const card = dialog.querySelector?.("[data-wiki-link-card]");
    if (card?.dataset) delete card.dataset.nudge;
    const copyBtn = dialog.querySelector?.("[data-wiki-notice-copy]");
    if (copyBtn) {
      if (copyBtn.dataset) delete copyBtn.dataset.copied;
      if (typeof copyBtn.innerHTML === "string") {
        copyBtn.innerHTML = `${COPY_ICON}<span data-wiki-notice-copy-label>复制 Wiki 地址</span>`;
      }
    }

    syncCountdown();

    if (!dialog.open) {
      if (typeof dialog.showModal === "function") dialog.showModal();
      else dialog.setAttribute?.("open", "");
    }

    document?.addEventListener?.("keydown", onGlobalKeydown, true);
    document?.addEventListener?.("visibilitychange", onVisibilityChange);
    window?.addEventListener?.("pagehide", onPageUnload, { once: true });
    window?.addEventListener?.("beforeunload", onPageUnload, { once: true });

    const focusTarget = dialog.querySelector?.("[data-wiki-notice-link]");
    try { focusTarget?.focus?.({ preventScroll: true }); } catch (_) {}

    emit();
    return new Promise(resolve => closeWaiters.push(resolve));
  }

  async function checkAndOpen({ waitReady = true, readyTimeoutMs = 7500, forceLoad = false } = {}) {
    if (bootPromise && !forceLoad) return bootPromise;
    const run = (async () => {
      const state = await load({ force: forceLoad });
      if (state.dismissed !== false) {
        const result = { opened: false, dismissed: state.dismissed, source: state.source };
        resolveSettled(result);
        return result;
      }
      if (waitReady) {
        await waitForRoomReady({ timeoutMs: readyTimeoutMs });
      }
      if (dismissed === true) {
        const result = { opened: false, dismissed: true, source: loadedSource };
        resolveSettled(result);
        return result;
      }
      const outcome = await open();
      resolveSettled(outcome);
      return outcome;
    })();
    bootPromise = run;
    return run;
  }

  function whenSettled() {
    if (settled) return Promise.resolve(settledResult);
    if (!bootPromise && !active) {
      return Promise.resolve({ opened: false, dismissed, source: loadedSource });
    }
    return new Promise(resolve => settledResolvers.push(resolve));
  }

  function destroy() {
    clearTimers();
    detachGlobalGuards();
    active = false;
    stage = "idle";
    triggerSource = "";
    allowClose = true;
    try {
      if (dialogNode?.open && typeof dialogNode.close === "function") dialogNode.close();
      else dialogNode?.removeAttribute?.("open");
    } catch (_) {}
    allowClose = false;
    resolveCloseWaiters({ opened: false, dismissed: Boolean(dismissed), source: loadedSource });
    resolveSettled({ opened: false, dismissed, source: loadedSource });
  }

  return {
    WIKI_URL,
    HINT_KEY,
    COUNTDOWN_SECONDS,
    LOCAL_STORAGE_KEY,
    load,
    isDismissed,
    isOpen,
    isLocked,
    stage: currentStage,
    remainingSeconds,
    triggerCountdown,
    setDismissed,
    open,
    confirmAndClose,
    checkAndOpen,
    whenSettled,
    copyWikiUrl,
    subscribe,
    lastPersistPromise: () => lastPersist,
    destroy,
  };
})();
