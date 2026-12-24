"use strict";
window.CompanionUnderstandingPage = (() => {
  const STATIC_TABS = [
    ["overview", "总览"], ["image", "图片理解"], ["video", "视频理解"],
    ["file", "文件理解"], ["web", "网页理解"], ["forwards", "合并转发"],
  ];
  const VOICE_TAB = ["voice", "语音理解"];
  const tabs = [
    ["overview", "总览"], ["image", "图片理解"], ["video", "视频理解"],
    ["file", "文件理解"], VOICE_TAB, ["web", "网页理解"], ["forwards", "合并转发"],
  ];
  let root = null;
  let active = "overview";
  let replyStatus = null;
  let hostStatus = null;
  let voiceTabVisible = false;
  let pendingVoiceSelect = false;

  const esc = value => String(value ?? "").replace(/[&<>"']/g,
    character => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[character]));
  const settings = () => replyStatus?.settings || {};
  const number = (name, unit) => {
    const value = Number(settings()[name]);
    return Number.isFinite(value) ? `${value.toLocaleString("zh-CN")} ${unit}` : "—";
  };
  const status = name => typeof settings()[name] === "boolean"
    ? settings()[name] ? "已启用" : "已关闭" : "—";

  function formatCount() {
    const value = settings().file_understanding_format_groups;
    if (Array.isArray(value)) return value.length;
    if (typeof value !== "string" || !value.trim()) return null;
    try {
      const parsed = JSON.parse(value);
      if (Array.isArray(parsed)) return parsed.length;
    } catch {}
    return value.split(/[\r\n,;，；]+/).filter(item => item.trim()).length;
  }

  function permissionCount() {
    const names = [
      "image_understanding_private_enabled", "image_understanding_group_enabled",
      "video_understanding_private_enabled", "video_understanding_group_enabled",
      "file_understanding_private_enabled", "file_understanding_group_enabled",
    ];
    const values = names.map(name => settings()[name]);
    return values.every(value => typeof value === "boolean")
      ? values.filter(Boolean).length : null;
  }

  function metricsFor(tab) {
    if (tab === "overview") {
      const count = permissionCount();
      return [
        ["视觉转述缓存上限", number("private_image_vision_cache_max_items", "条"), status("enable_private_image_vision_cache")],
        ["识图失败冷却", number("private_image_provider_failure_cooldown_seconds", "秒"), "同图失败暂缓重试"],
        ["视频理解", status("video_understanding_enabled"), "支持原生与抽帧兜底"],
        ["场景许可", "6 项", count === null ? "—" : `已启用 ${count} 项`],
      ];
    }
    if (tab === "image") return [
      ["视觉转述缓存上限", number("private_image_vision_cache_max_items", "条"), status("enable_private_image_vision_cache")],
      ["识图失败冷却", number("private_image_provider_failure_cooldown_seconds", "秒"), "同图失败暂缓重试"],
      ["上下文描述条数", number("context_image_caption_max_items", "张"), status("enable_context_image_captioning")],
      ["AstrBot 原生动图优化", status("astrbot_animated_image_understanding_enabled"), "GIF 3×3 连续帧说明"],
    ];
    if (tab === "video") {
      const actionLabel = {
        compress: "超限：压缩",
        truncate: "超限：截断",
        reject: "超限：拒收",
      }[settings().video_understanding_oversize_action] || "";
      const videoCaps = replyStatus?.video || {};
      const ffmpegText = videoCaps.ffmpeg_available === true
        ? "已就绪"
        : videoCaps.ffmpeg_available === false ? "未检测到" : "—";
      const features = [
        settings().video_understanding_quoted_enabled ? "含引用视频" : "",
        settings().video_understanding_qa_enabled ? "定向问答" : "",
      ].filter(Boolean).join(" · ");
      return [
        ["视频理解状态", status("video_understanding_enabled"), features || "按当前窗口生效"],
        ["体积 / 时长上限", `${number("video_understanding_target_mb", "MB")} · ${number("video_understanding_max_duration_seconds", "秒")}`, actionLabel],
        ["转述预算", `${number("video_understanding_max_chars", "字")} · ${number("video_understanding_wait_seconds", "秒")}`, "正文上限 · 等待时间"],
        ["FFmpeg 压缩器", ffmpegText, videoCaps.ffmpeg_available === false ? "仅小视频可直传或抽帧" : "支持异步压缩与截断"],
      ];
    }
    if (tab === "file") {
      const count = formatCount();
      const parsers = replyStatus?.documents || {};
      const suffixes = Object.keys(parsers);
      const ready = suffixes.filter(name => parsers[name] === true).length;
      const missing = suffixes.filter(name => parsers[name] !== true)
        .map(name => name.replace(/^\./, "").toUpperCase());
      return [
        ["纳入格式", count === null ? "—" : `${count} / 5 类`, "文本与常见办公文档"],
        ["解析预算", `${number("file_understanding_max_size_mb", "MB")} · ${number("file_understanding_timeout_seconds", "秒")}`, "单文件上限 · 读取超时"],
        ["文件理解状态", status("file_understanding_enabled"), "附件正文不写长期存储"],
        ["解析组件", suffixes.length ? `${ready} / ${suffixes.length} 可用` : "—",
          missing.length ? `缺少 ${missing.join("、")}` : "全部组件已就绪"],
      ];
    }
    if (tab === "voice") return [];
    if (tab === "web") {
      const web = replyStatus?.web || {};
      const value = name => Number.isFinite(Number(web[name])) ? Number(web[name]) : null;
      return [
        ["链接读取", web.enabled === false ? "已关闭" : web.enabled === true ? "已启用" : "—", "仅读 http(s) 公开网页"],
        ["每轮条数", value("max_links") === null ? "—" : `${value("max_links")} 条`, "超出按普通文字保留"],
        ["单页正文", value("max_chars") === null ? "—" : `${value("max_chars")} 字`, "超限自动截断摘录"],
        ["抓取超时", value("timeout_seconds") === null ? "—" : `${value("timeout_seconds")} 秒`, "超时不阻塞本轮回复"],
      ];
    }
    const intake = hostStatus?.forwardIntake || {};
    const forward = name => Number.isFinite(Number(intake[name])) ? String(Number(intake[name])) : "—";
    return [
      ["单条消息最大转发数", forward("max_forwards"), ""],
      ["单条转发最大节点数", forward("max_nodes"), ""],
      ["最大嵌套深度", forward("max_depth"), ""],
    ];
  }

  function paintMetrics() {
    if (!root) return;
    for (const node of root.querySelectorAll("[data-understanding-stats]")) {
      const items = metricsFor(node.dataset.understandingStats);
      node.innerHTML = items.map(([label, value, detail]) => `<article class="understanding-stat">
        <span>${esc(label)}</span><strong>${esc(value)}</strong>${detail ? `<small>${esc(detail)}</small>` : ""}
      </article>`).join("");
    }
  }

  let onTabChange = null;
  let tabsScrollNav = null;

  function syncTabsOverflow() {
    const nav = root?.querySelector?.(".understanding-tabs");
    if (!nav || !nav.dataset) return;
    const maxScroll = Math.max(0, (nav.scrollWidth || 0) - (nav.clientWidth || 0));
    const left = nav.scrollLeft || 0;
    nav.dataset.fadeLeft = left > 4 ? "1" : "0";
    nav.dataset.fadeRight = maxScroll - left > 4 ? "1" : "0";
  }

  function bindTabsOverflow() {
    const nav = root?.querySelector?.(".understanding-tabs") || null;
    if (tabsScrollNav && tabsScrollNav !== nav) {
      tabsScrollNav.removeEventListener?.("scroll", syncTabsOverflow);
      tabsScrollNav = null;
    }
    if (nav && tabsScrollNav !== nav && typeof nav.addEventListener === "function") {
      nav.addEventListener("scroll", syncTabsOverflow, {passive: true});
      tabsScrollNav = nav;
    }
    syncTabsOverflow();
  }

  function visibleTabIds() {
    if (!root) return tabs.filter(([id]) => id !== "voice" || voiceTabVisible).map(([id]) => id);
    const buttons = [...(root.querySelectorAll?.("[data-understanding-tab]") || [])];
    const ids = buttons.filter(btn => !btn.hidden).map(btn => btn.dataset?.understandingTab).filter(Boolean);
    return ids.length ? ids : tabs.filter(([id]) => id !== "voice" || voiceTabVisible).map(([id]) => id);
  }

  function syncVoiceTabDom() {
    if (!root) return;
    let voiceBtn = root.querySelector?.('[data-understanding-tab="voice"]');
    let voicePanel = root.querySelector?.('[data-understanding-panel="voice"]');
    if (voiceTabVisible) {
      if (!voiceBtn && typeof document !== "undefined") {
        const nav = root.querySelector?.(".understanding-tabs");
        if (nav) {
          voiceBtn = document.createElement("button");
          voiceBtn.type = "button";
          voiceBtn.setAttribute("role", "tab");
          voiceBtn.setAttribute("aria-selected", String(active === "voice"));
          voiceBtn.tabIndex = active === "voice" ? 0 : -1;
          voiceBtn.dataset.understandingTab = "voice";
          voiceBtn.dataset.cepDynamicTab = "1";
          const icon = document.createElement("i");
          icon.setAttribute("data-lucide", "ear");
          icon.setAttribute("aria-hidden", "true");
          voiceBtn.append(icon, document.createTextNode(VOICE_TAB[1]));
          const anchor = nav.querySelector?.('[data-understanding-tab="web"]')
            || nav.querySelector?.(".understanding-tabs-scope")
            || null;
          nav.insertBefore(voiceBtn, anchor);
          { const _n = [...(voiceBtn.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; window.lucide?.createIcons?.({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
        }
      } else if (voiceBtn) {
        voiceBtn.hidden = false;
      }
      if (!voicePanel && typeof document !== "undefined") {
        voicePanel = document.createElement("section");
        voicePanel.className = "understanding-panel";
        voicePanel.setAttribute("role", "tabpanel");
        voicePanel.dataset.understandingPanel = "voice";
        voicePanel.dataset.cepDynamicPanel = "1";
        voicePanel.hidden = active !== "voice";
        const slotHost = document.createElement("div");
        slotHost.className = "cep-slot-host";
        slotHost.setAttribute("data-cep-slot", "understanding.voice");
        slotHost.hidden = true;
        voicePanel.appendChild(slotHost);
        const panelAnchor = root.querySelector?.('[data-understanding-panel="web"]') || null;
        root.insertBefore(voicePanel, panelAnchor);
      }
      if (voicePanel) {
        voicePanel.hidden = active !== "voice";
      }
    } else {
      if (voiceBtn) {
        if (voiceBtn.dataset?.cepDynamicTab === "1") voiceBtn.remove();
        else voiceBtn.hidden = true;
      }
      if (voicePanel) {
        if (voicePanel.dataset?.cepDynamicPanel === "1") voicePanel.remove();
        else voicePanel.hidden = true;
      }
      if (active === "voice") {
        select("overview");
      }
    }
    syncTabsOverflow();
  }

  function setVoiceTabVisible(visible) {
    const next = Boolean(visible);
    voiceTabVisible = next;
    syncVoiceTabDom();
    if (next) {
      const voicePanel = root?.querySelector?.('[data-understanding-panel="voice"]');
      if (voicePanel) window.CompanionCepCapabilitySlots?.hydrate?.(voicePanel);
      if (pendingVoiceSelect) {
        pendingVoiceSelect = false;
        select("voice");
      }
    }
  }

  function select(tab, {focus = false} = {}) {
    if (!tabs.some(([id]) => id === tab)) return false;
    if (tab === "voice" && !voiceTabVisible) {
      const hasLiveVoice = (window.CompanionCepCapabilitySlots?.panelsForSlot?.("understanding.voice")?.length || 0) > 0;
      if (hasLiveVoice) {
        voiceTabVisible = true;
        syncVoiceTabDom();
      } else {
        pendingVoiceSelect = true;
        return false;
      }
    } else if (tab !== "voice") {
      pendingVoiceSelect = false;
    }
    const changed = active !== tab;
    active = tab;
    if (!root) return true;
    root.dataset.understandingActive = tab;
    for (const button of root.querySelectorAll("[data-understanding-tab]")) {
      const selected = button.dataset.understandingTab === tab;
      button.setAttribute("aria-selected", String(selected));
      button.tabIndex = selected ? 0 : -1;
      if (selected) {
        if (focus) button.focus({preventScroll: true});
        button.scrollIntoView?.({inline: "nearest", block: "nearest"});
      }
    }
    for (const panel of root.querySelectorAll("[data-understanding-panel]")) {
      panel.hidden = panel.dataset.understandingPanel !== tab || (panel.dataset.understandingPanel === "voice" && !voiceTabVisible);
    }
    const heading = root.closest(".shell-panel")?.querySelector?.("[data-understanding-heading]")
      || root.closest(".shell-panel-body")?.previousElementSibling?.querySelector?.("[data-understanding-heading]");
    if (heading) heading.textContent = tabs.find(([id]) => id === tab)?.[1] || "总览";
    const editor = root.querySelector("#contextImageWorkspace");
    const slot = root.querySelector(`[data-understanding-editor-slot="${tab}"]`);
    if (editor && slot && editor.parentElement !== slot) slot.appendChild(editor);
    if (tab !== "voice") {
      window.CompanionReplyPage?.setPerceptionModule?.(tab);
    }
    paintMetrics();
    syncTabsOverflow();
    if (changed) onTabChange?.(tab);
    return true;
  }

  function onClick(event) {
    const button = event.target?.closest?.("[data-understanding-tab]");
    if (button && root?.contains(button)) {
      select(button.dataset.understandingTab);
      return;
    }
    const jump = event.target?.closest?.("[data-understanding-scroll]");
    if (jump && root?.contains(jump)) {
      root.querySelector("#understandingPermissions")?.scrollIntoView?.({behavior: "smooth", block: "start"});
    }
  }

  function onKeydown(event) {
    const button = event.target?.closest?.("[data-understanding-tab]");
    if (!button || !root?.contains(button)) return;
    const order = visibleTabIds();
    const current = order.indexOf(button.dataset.understandingTab);
    if (current < 0 || !order.length) return;
    let next = -1;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (current + 1) % order.length;
    if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (current - 1 + order.length) % order.length;
    if (event.key === "Home") next = 0;
    if (event.key === "End") next = order.length - 1;
    if (next < 0) return;
    event.preventDefault();
    select(order[next], {focus: true});
  }

  function mount(element, {onTabChange: onChange} = {}) {
    if (root && root !== element) unmount();
    if (!element) return unmount();
    root = element;
    onTabChange = typeof onChange === "function" ? onChange : null;
    root.addEventListener("click", onClick);
    root.addEventListener("keydown", onKeydown);
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
      window.addEventListener("resize", syncTabsOverflow, {passive: true});
    }
    const hasLiveVoice = (window.CompanionCepCapabilitySlots?.panelsForSlot?.("understanding.voice")?.length || 0) > 0;
    if (hasLiveVoice) voiceTabVisible = true;
    syncVoiceTabDom();
    bindTabsOverflow();
    const initial = root.dataset.understandingActive || active;
    if (!select(initial)) select("overview");
  }

  function unmount() {
    if (root) {
      root.removeEventListener("click", onClick);
      root.removeEventListener("keydown", onKeydown);
    }
    if (tabsScrollNav) {
      tabsScrollNav.removeEventListener?.("scroll", syncTabsOverflow);
      tabsScrollNav = null;
    }
    if (typeof window !== "undefined" && typeof window.removeEventListener === "function") {
      window.removeEventListener("resize", syncTabsOverflow);
    }
    root = null;
    onTabChange = null;
  }

  function updateReplyStatus(value) {
    replyStatus = value || null;
    paintMetrics();
  }

  function updateHostOptions(value) {
    hostStatus = value || null;
    paintMetrics();
  }

  const VALID_TABS = Object.freeze(STATIC_TABS.map(([id]) => id));
  const DYNAMIC_TABS = Object.freeze([VOICE_TAB[0]]);
  return {mount, unmount, select, activeTab: () => active, setVoiceTabVisible, isVoiceTabVisible: () => voiceTabVisible, updateReplyStatus, updateHostOptions, VALID_TABS, DYNAMIC_TABS};
})();
