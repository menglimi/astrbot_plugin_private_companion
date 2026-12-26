/* Reusable Theme-Native Entity Picker / Mobile Bottom Sheet.
 * Zero-dependency, accessible <dialog> picker synced cleanly with underlying <select>
 * elements so existing change handlers and Playwright selectOption() stay 100% compatible. */
(() => {
  'use strict';

  const SEARCH_THRESHOLD = 6;
  const ICONS = Object.freeze({
    check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>',
    chevronDown: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>',
    search: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>',
    close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>',
    puzzle: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15.39 4.39a1 1 0 0 0 1.68-.474 2.5 2.5 0 1 1 3.014 3.015 1 1 0 0 0-.474 1.68l1.683 1.682a2.414 2.414 0 0 1 0 3.414L19.61 15.39a1 1 0 0 1-1.68-.474 2.5 2.5 0 1 0-3.014 3.015 1 1 0 0 1 .474 1.68l-1.683 1.682a2.414 2.414 0 0 1-3.414 0L8.61 19.61a1 1 0 0 0-1.68.474 2.5 2.5 0 1 1-3.014-3.015 1 1 0 0 0 .474-1.68l-1.683-1.682a2.414 2.414 0 0 1 0-3.414L4.39 8.61a1 1 0 0 1 1.68.474 2.5 2.5 0 1 0 3.014-3.015 1 1 0 0 1-.474-1.68l1.683-1.682a2.414 2.414 0 0 1 3.414 0Z"/></svg>',
    user: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="8" r="5"/><path d="M20 21a8 8 0 0 0-16 0"/></svg>',
    house: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>',
    layers: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/></svg>',
    chat: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/></svg>',
    users: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>',
  });

  const enhancedMap = new WeakMap();
  let dialogEl = null;
  let activeSession = null;

  function iconMarkup(name) {
    if (!name) return '';
    if (Object.prototype.hasOwnProperty.call(ICONS, name)) return ICONS[name];
    return ICONS.puzzle;
  }

  function ensureDialog() {
    if (typeof document === 'undefined' || !document.body) return null;
    if (dialogEl && dialogEl.isConnected) return dialogEl;
    const existing = document.getElementById('companionEntityPickerDialog');
    if (existing) {
      dialogEl = existing;
      return dialogEl;
    }
    const dlg = document.createElement('dialog');
    dlg.id = 'companionEntityPickerDialog';
    dlg.className = 'ep-dialog';
    dlg.setAttribute('aria-labelledby', 'epDialogTitle');
    dlg.innerHTML = `<div class="ep-sheet" data-ep-sheet>
      <div class="ep-sheet-handle-bar" data-ep-handle aria-hidden="true"><span class="ep-sheet-handle"></span></div>
      <header class="ep-head">
        <div class="ep-head-copy">
          <h2 id="epDialogTitle" class="ep-title" data-ep-title></h2>
          <p class="ep-subtitle" data-ep-subtitle hidden></p>
        </div>
        <button type="button" class="ep-close" data-ep-close aria-label="关闭选择面板">${ICONS.close}</button>
      </header>
      <div class="ep-search-bar" data-ep-search-bar hidden>
        <div class="ep-search-field">
          ${ICONS.search}
          <input type="search" class="ep-search-input" data-ep-search autocomplete="off" spellcheck="false" aria-label="筛选选项">
          <button type="button" class="ep-search-clear" data-ep-clear hidden>清空</button>
        </div>
      </div>
      <div class="ep-list" role="listbox" data-ep-list aria-labelledby="epDialogTitle"></div>
      <footer class="ep-foot" data-ep-foot>
        <span class="ep-foot-keys"><span><kbd>↑</kbd><kbd>↓</kbd> 移动</span><span><kbd>Enter</kbd> 确认</span></span>
        <span><kbd>Esc</kbd> 关闭</span>
      </footer>
    </div>`;

    const sheet = dlg.querySelector('[data-ep-sheet]');
    const closeBtn = dlg.querySelector('[data-ep-close]');
    const searchInput = dlg.querySelector('[data-ep-search]');
    const clearBtn = dlg.querySelector('[data-ep-clear]');
    const listEl = dlg.querySelector('[data-ep-list]');
    const handleBar = dlg.querySelector('[data-ep-handle]');

    closeBtn.addEventListener('click', () => closeActive(false));

    // Tap scrim outside .ep-sheet closes cleanly
    dlg.addEventListener('click', event => {
      if (event.target === dlg) closeActive(false);
    });

    dlg.addEventListener('cancel', event => {
      event.preventDefault();
      closeActive(false);
    });

    dlg.addEventListener('keydown', event => {
      if (!activeSession) return;
      if (event.isComposing) return;
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        closeActive(false);
        return;
      }
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp' || event.key === 'Home' || event.key === 'End') {
        event.preventDefault();
        moveActive(event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : event.key === 'Home' ? 'home' : 'end');
        return;
      }
      if (event.key === 'Enter') {
        const focusedOption = document.activeElement?.closest?.('[data-ep-option]');
        const index = focusedOption ? Number(focusedOption.dataset.epIndex) : activeSession.activeIndex;
        if (Number.isInteger(index) && index >= 0) {
          event.preventDefault();
          commitIndex(index);
        }
      }
    });

    searchInput.addEventListener('input', event => {
      if (!activeSession || event.isComposing) return;
      activeSession.query = searchInput.value;
      clearBtn.hidden = !activeSession.query;
      renderOptions();
    });

    searchInput.addEventListener('compositionend', () => {
      if (!activeSession) return;
      activeSession.query = searchInput.value;
      clearBtn.hidden = !activeSession.query;
      renderOptions();
    });

    clearBtn.addEventListener('click', () => {
      if (!activeSession) return;
      activeSession.query = '';
      searchInput.value = '';
      clearBtn.hidden = true;
      renderOptions();
      searchInput.focus({preventScroll: true});
    });

    listEl.addEventListener('click', event => {
      if (!activeSession) return;
      const btn = event.target.closest?.('[data-ep-option]');
      if (!btn || btn.disabled) return;
      const index = Number(btn.dataset.epIndex);
      if (Number.isInteger(index) && index >= 0) commitIndex(index);
    });

    // Touch drag-down on mobile sheet handle to dismiss cleanly
    let touchStartY = null;
    handleBar.addEventListener('touchstart', event => {
      if (event.touches.length === 1) touchStartY = event.touches[0].clientY;
    }, {passive: true});
    handleBar.addEventListener('touchmove', event => {
      if (touchStartY === null || event.touches.length !== 1) return;
      const dy = Math.max(0, event.touches[0].clientY - touchStartY);
      sheet.style.transform = dy > 0 ? `translate3d(0, ${Math.min(dy, 220)}px, 0)` : '';
    }, {passive: true});
    const finishTouch = event => {
      if (touchStartY === null) return;
      const endY = event.changedTouches?.[0]?.clientY ?? touchStartY;
      const dy = endY - touchStartY;
      touchStartY = null;
      sheet.style.transform = '';
      if (dy > 64) closeActive(false);
    };
    handleBar.addEventListener('touchend', finishTouch, {passive: true});
    handleBar.addEventListener('touchcancel', () => {
      touchStartY = null;
      sheet.style.transform = '';
    }, {passive: true});

    document.body.append(dlg);
    dialogEl = dlg;
    return dialogEl;
  }

  function filteredItems() {
    if (!activeSession) return [];
    const q = activeSession.query.trim().toLowerCase();
    if (!q) return activeSession.items;
    return activeSession.items.filter(item => {
      const hay = [item.title, item.subtitle, item.group, item.searchText, item.value]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();
      return hay.includes(q);
    });
  }

  function renderOptions() {
    if (!dialogEl || !activeSession) return;
    const listEl = dialogEl.querySelector('[data-ep-list]');
    const items = filteredItems();
    activeSession.visibleItems = items;
    listEl.replaceChildren();

    if (!items.length) {
      const empty = document.createElement('div');
      empty.className = 'ep-empty';
      empty.textContent = activeSession.query.trim()
        ? (activeSession.emptySearchText || '没有匹配的选项，试试其他关键词。')
        : (activeSession.emptyText || '暂无可选项');
      listEl.append(empty);
      activeSession.activeIndex = -1;
      return;
    }

    let nextActive = items.findIndex(item => !item.disabled && item.value === activeSession.selectedValue);
    if (nextActive < 0) nextActive = items.findIndex(item => !item.disabled);
    activeSession.activeIndex = nextActive;

    let lastGroup = null;
    items.forEach((item, index) => {
      if (item.group && item.group !== lastGroup) {
        lastGroup = item.group;
        const heading = document.createElement('div');
        heading.className = 'ep-group-label';
        heading.textContent = item.group;
        listEl.append(heading);
      }
      const selected = item.value === activeSession.selectedValue;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'ep-option' + (index === activeSession.activeIndex ? ' is-active' : '');
      btn.setAttribute('role', 'option');
      btn.setAttribute('aria-selected', String(selected));
      btn.dataset.epOption = '';
      btn.dataset.epIndex = String(index);
      btn.dataset.epValue = String(item.value ?? '');
      if (item.tone) btn.dataset.tone = item.tone;
      if (item.disabled) btn.disabled = true;

      if (item.icon || item.initial) {
        const iconWrap = document.createElement('span');
        iconWrap.className = 'ep-option-icon';
        iconWrap.setAttribute('aria-hidden', 'true');
        if (item.initial) iconWrap.textContent = String(item.initial);
        else iconWrap.innerHTML = iconMarkup(item.icon);
        btn.append(iconWrap);
      }

      const body = document.createElement('span');
      body.className = 'ep-option-body';
      const title = document.createElement('span');
      title.className = 'ep-option-title';
      title.textContent = item.title || String(item.value ?? '');
      body.append(title);
      if (item.subtitle) {
        const sub = document.createElement('span');
        sub.className = 'ep-option-sub';
        sub.textContent = item.subtitle;
        body.append(sub);
      }
      btn.append(body);

      if (item.badge || selected) {
        const side = document.createElement('span');
        side.className = 'ep-option-side';
        if (item.badge && item.badge.text) {
          const badge = document.createElement('span');
          const badgeTone = item.badge.tone || 'neutral';
          badge.className = 'ep-badge ep-badge--' + badgeTone;
          if (item.badge.dot) {
            const dot = document.createElement('span');
            dot.className = 'ep-badge-dot';
            dot.setAttribute('aria-hidden', 'true');
            badge.append(dot);
          }
          const badgeText = document.createElement('span');
          badgeText.textContent = item.badge.text;
          badge.append(badgeText);
          side.append(badge);
        }
        if (selected) {
          const check = document.createElement('span');
          check.className = 'ep-check';
          check.setAttribute('aria-hidden', 'true');
          check.innerHTML = ICONS.check;
          side.append(check);
        }
        btn.append(side);
      }

      listEl.append(btn);
    });
  }

  function moveActive(direction) {
    if (!dialogEl || !activeSession) return;
    const items = activeSession.visibleItems || [];
    const enabledIndices = [];
    for (let i = 0; i < items.length; i += 1) {
      if (!items[i].disabled) enabledIndices.push(i);
    }
    if (!enabledIndices.length) return;
    let targetIndex;
    if (direction === 'home') {
      targetIndex = enabledIndices[0];
    } else if (direction === 'end') {
      targetIndex = enabledIndices[enabledIndices.length - 1];
    } else {
      const pos = enabledIndices.indexOf(activeSession.activeIndex);
      if (pos < 0) targetIndex = enabledIndices[0];
      else targetIndex = enabledIndices[(pos + direction + enabledIndices.length) % enabledIndices.length];
    }
    activeSession.activeIndex = targetIndex;
    const buttons = dialogEl.querySelectorAll('[data-ep-option]');
    let targetBtn = null;
    for (const btn of buttons) {
      const active = Number(btn.dataset.epIndex) === targetIndex;
      btn.classList.toggle('is-active', active);
      if (active) targetBtn = btn;
    }
    if (targetBtn) {
      targetBtn.scrollIntoView?.({block: 'nearest'});
      const searchBar = dialogEl.querySelector('[data-ep-search-bar]');
      if (searchBar?.hidden || document.activeElement !== dialogEl.querySelector('[data-ep-search]')) {
        targetBtn.focus?.({preventScroll: true});
      }
    }
  }

  function commitIndex(index) {
    if (!activeSession) return;
    const item = activeSession.visibleItems?.[index];
    if (!item || item.disabled) return;
    const session = activeSession;
    closeActive(true, item);
    try {
      session.onSelect?.(item.value, item);
    } catch (_) { /* keep modal teardown resilient */ }
  }

  function closeActive(committed = false, chosenItem = null) {
    const session = activeSession;
    activeSession = null;
    if (dialogEl?.open) {
      try { dialogEl.close(); } catch (_) {}
    }
    if (session?.trigger) {
      session.trigger.setAttribute('aria-expanded', 'false');
    }
    if (!committed) {
      try { session?.onCancel?.(); } catch (_) {}
    }
    if (session?.trigger && typeof session.trigger.focus === 'function' && session.trigger.isConnected) {
      try { session.trigger.focus({preventScroll: true}); } catch (_) {}
    }
    return chosenItem;
  }

  function open(options = {}) {
    const dlg = ensureDialog();
    if (!dlg) return false;
    if (activeSession || dlg.open) closeActive(false);

    const items = Array.isArray(options.items) ? options.items.map(item => ({
      value: String(item?.value ?? ''),
      title: String(item?.title ?? item?.label ?? item?.value ?? ''),
      subtitle: typeof item?.subtitle === 'string' ? item.subtitle.trim() : '',
      group: typeof item?.group === 'string' ? item.group.trim() : '',
      icon: item?.icon || '',
      initial: item?.initial || '',
      badge: item?.badge || null,
      tone: item?.tone || '',
      disabled: Boolean(item?.disabled),
      searchText: typeof item?.searchText === 'string' ? item.searchText : '',
    })) : [];

    const showSearch = typeof options.searchable === 'boolean'
      ? options.searchable
      : items.length > SEARCH_THRESHOLD;

    activeSession = {
      items,
      visibleItems: items,
      selectedValue: options.value !== undefined && options.value !== null ? String(options.value) : '',
      query: '',
      activeIndex: -1,
      trigger: options.trigger || null,
      onSelect: options.onSelect || null,
      onCancel: options.onCancel || null,
      emptyText: options.emptyText || '',
      emptySearchText: options.emptySearchText || '',
    };

    const titleEl = dlg.querySelector('[data-ep-title]');
    const subtitleEl = dlg.querySelector('[data-ep-subtitle]');
    const searchBar = dlg.querySelector('[data-ep-search-bar]');
    const searchInput = dlg.querySelector('[data-ep-search]');
    const clearBtn = dlg.querySelector('[data-ep-clear]');

    titleEl.textContent = options.title || '请选择';
    if (options.subtitle) {
      subtitleEl.textContent = options.subtitle;
      subtitleEl.hidden = false;
    } else {
      subtitleEl.textContent = '';
      subtitleEl.hidden = true;
    }

    dlg.dataset.epSearchable = String(showSearch);
    searchBar.hidden = !showSearch;
    searchInput.value = '';
    searchInput.placeholder = options.searchPlaceholder || '搜索名称或说明…';
    clearBtn.hidden = true;

    renderOptions();

    if (activeSession.trigger) {
      activeSession.trigger.setAttribute('aria-expanded', 'true');
    }

    if (typeof dlg.showModal === 'function') {
      dlg.showModal();
    } else {
      dlg.setAttribute('open', '');
    }

    requestAnimationFrame(() => {
      if (!activeSession || !dlg.open) return;
      const activeBtn = dlg.querySelector('[data-ep-option].is-active') || dlg.querySelector('[data-ep-option]');
      activeBtn?.scrollIntoView?.({block: 'nearest'});
      if (showSearch && window.innerWidth > 760) {
        searchInput.focus({preventScroll: true});
      } else if (activeBtn) {
        activeBtn.focus({preventScroll: true});
      } else {
        dlg.querySelector('[data-ep-close]')?.focus?.({preventScroll: true});
      }
    });
    return true;
  }

  function extractSelectItems(select, parseOption) {
    const items = [];
    const options = Array.from(select.options || []);
    for (const opt of options) {
      const parentGroup = opt.parentElement && opt.parentElement.tagName === 'OPTGROUP'
        ? (opt.parentElement.label || '')
        : '';
      const base = {
        value: opt.value,
        title: (opt.textContent || '').trim(),
        subtitle: '',
        group: parentGroup,
        disabled: Boolean(opt.disabled),
        searchText: (opt.textContent || '').trim(),
      };
      const parsed = typeof parseOption === 'function' ? parseOption(opt, base) : null;
      if (parsed === false) continue;
      items.push(parsed && typeof parsed === 'object' ? {...base, ...parsed} : base);
    }
    return items;
  }

  function openForSelect(select, config = {}) {
    if (!select || select.disabled) return false;
    const items = extractSelectItems(select, config.parseOption);
    if (!items.length) return false;
    const title = typeof config.title === 'function'
      ? config.title(select)
      : (config.title || select.getAttribute('aria-label') || '请选择');
    const subtitle = typeof config.subtitle === 'function'
      ? config.subtitle(select, items)
      : (config.subtitle || '');
    return open({
      title,
      subtitle,
      items,
      value: select.value,
      searchable: config.searchable,
      searchPlaceholder: config.searchPlaceholder || '搜索选项…',
      trigger: config.trigger || null,
      onSelect(value) {
        if (select.value !== value) {
          select.value = value;
          select.dispatchEvent(new Event('input', {bubbles: true}));
          select.dispatchEvent(new Event('change', {bubbles: true}));
        }
        config.onAfterSelect?.(value, select);
      },
    });
  }

  function enhanceSelect(select, config = {}) {
    if (!select || select.tagName !== 'SELECT') return null;
    const existing = enhancedMap.get(select);
    if (existing) {
      existing.updateConfig(config);
      existing.sync();
      return existing;
    }

    let currentConfig = {...config};
    const isStagePicker = Boolean(currentConfig.mode === 'label-wrapper' && select.parentElement);

    if (isStagePicker) {
      const wrapper = select.parentElement;
      wrapper.classList.add('is-ep-enhanced');
      wrapper.setAttribute('role', 'button');
      wrapper.setAttribute('tabindex', select.disabled ? '-1' : '0');
      wrapper.setAttribute('aria-haspopup', 'listbox');
      wrapper.setAttribute('aria-expanded', 'false');
      select.setAttribute('tabindex', '-1');
      select.setAttribute('aria-hidden', 'true');

      const openSheet = () => openForSelect(select, {...currentConfig, trigger: wrapper});
      const onClick = event => {
        if (select.disabled) return;
        event.preventDefault();
        event.stopPropagation();
        openSheet();
      };
      const onKeydown = event => {
        if (select.disabled) return;
        if (event.key === 'Enter' || event.key === ' ' || event.key === 'ArrowDown') {
          event.preventDefault();
          event.stopPropagation();
          openSheet();
        }
      };
      wrapper.addEventListener('click', onClick);
      wrapper.addEventListener('keydown', onKeydown);
      try { select.showPicker = () => openSheet(); } catch (_) {}

      const sync = () => {
        wrapper.setAttribute('tabindex', select.disabled ? '-1' : '0');
        wrapper.setAttribute('aria-disabled', String(Boolean(select.disabled)));
      };
      const handle = {
        trigger: wrapper,
        sync,
        open: openSheet,
        updateConfig(next) { currentConfig = {...currentConfig, ...next}; },
      };
      enhancedMap.set(select, handle);
      sync();
      return handle;
    }

    const host = document.createElement('span');
    host.className = 'ep-select-host' + (currentConfig.block ? ' ep-select-host--block' : '');
    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'ep-trigger' + (currentConfig.compact ? ' ep-trigger--compact' : '');
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');
    if (currentConfig.triggerAttr) {
      trigger.setAttribute(currentConfig.triggerAttr, '');
    }

    const mainSpan = document.createElement('span');
    mainSpan.className = 'ep-trigger-main';
    let iconSpan = null;
    if (currentConfig.icon) {
      iconSpan = document.createElement('span');
      iconSpan.className = 'ep-trigger-icon';
      iconSpan.innerHTML = iconMarkup(currentConfig.icon);
      mainSpan.append(iconSpan);
    }
    const labelSpan = document.createElement('span');
    labelSpan.className = 'ep-trigger-label';
    mainSpan.append(labelSpan);

    const caretSpan = document.createElement('span');
    caretSpan.className = 'ep-trigger-caret';
    caretSpan.innerHTML = ICONS.chevronDown;

    trigger.append(mainSpan, caretSpan);

    const parent = select.parentElement;
    if (parent) {
      parent.insertBefore(host, select);
      host.append(trigger, select);
    }

    select.classList.add('ep-native-select');
    select.setAttribute('tabindex', '-1');
    select.setAttribute('aria-hidden', 'true');

    const sync = () => {
      const selectedOpt = select.options?.[select.selectedIndex] || Array.from(select.options || []).find(o => o.value === select.value) || null;
      const rawText = selectedOpt ? (selectedOpt.textContent || '').trim() : (currentConfig.placeholder || '请选择');
      const displayLabel = typeof currentConfig.formatTriggerLabel === 'function'
        ? currentConfig.formatTriggerLabel(selectedOpt, select)
        : rawText;
      labelSpan.textContent = displayLabel || currentConfig.placeholder || '请选择';
      trigger.title = rawText;
      trigger.disabled = Boolean(select.disabled);
      const ariaBase = select.getAttribute('aria-label') || currentConfig.title || '';
      trigger.setAttribute('aria-label', ariaBase ? `${ariaBase}：${labelSpan.textContent}` : labelSpan.textContent);
    };

    const openSheet = () => openForSelect(select, {
      ...currentConfig,
      trigger,
      onAfterSelect() { sync(); },
    });

    trigger.addEventListener('click', event => {
      event.preventDefault();
      event.stopPropagation();
      openSheet();
    });

    // Clicking the enclosing <label> text also opens our custom picker instead of native <select>
    const parentLabel = host.closest?.('label');
    if (parentLabel && parentLabel.dataset.epLabelBound !== '1') {
      parentLabel.dataset.epLabelBound = '1';
      parentLabel.addEventListener('click', event => {
        if (event.target.closest?.('.ep-trigger') || event.target === select) return;
        if (!select.disabled) {
          event.preventDefault();
          openSheet();
        }
      });
    }

    select.addEventListener('change', sync);
    try { select.showPicker = () => openSheet(); } catch (_) {}

    if (typeof MutationObserver === 'function') {
      const observer = new MutationObserver(sync);
      observer.observe(select, {childList: true, subtree: true, attributes: true, attributeFilter: ['disabled']});
    }

    const handle = {
      host,
      trigger,
      sync,
      open: openSheet,
      updateConfig(next) { currentConfig = {...currentConfig, ...next}; },
    };
    enhancedMap.set(select, handle);
    sync();
    return handle;
  }

  function close() {
    closeActive(false);
  }

  function isOpen() {
    return Boolean(dialogEl?.open && activeSession);
  }

  window.CompanionEntityPicker = Object.freeze({
    open,
    openForSelect,
    enhanceSelect,
    close,
    isOpen,
    ICONS,
  });
})();
