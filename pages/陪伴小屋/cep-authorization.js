/* Private-window extension permissions. No profile or credential is stored in the browser. */
(() => {
  'use strict';

  const DEFAULT_RECOMMENDED_CAPABILITIES = Object.freeze([
    'role_identity.read',
    'role_context.read',
    'external_state.write',
    'room_state.sync',
  ]);

  const INLINE_CARDS_MAX = 4;

  const PUZZLE_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15.39 4.39a1 1 0 0 0 1.68-.474 2.5 2.5 0 1 1 3.014 3.015 1 1 0 0 0-.474 1.68l1.683 1.682a2.414 2.414 0 0 1 0 3.414L19.61 15.39a1 1 0 0 1-1.68-.474 2.5 2.5 0 1 0-3.014 3.015 1 1 0 0 1 .474 1.68l-1.683 1.682a2.414 2.414 0 0 1-3.414 0L8.61 19.61a1 1 0 0 0-1.68.474 2.5 2.5 0 1 1-3.014-3.015 1 1 0 0 0 .474-1.68l-1.683-1.682a2.414 2.414 0 0 1 0-3.414L4.39 8.61a1 1 0 0 1 1.68.474 2.5 2.5 0 1 0 3.014-3.015 1 1 0 0 1-.474-1.68l1.683-1.682a2.414 2.414 0 0 1 3.414 0Z"/></svg>';
  const CHEVRON_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m7 15 5 5 5-5"/><path d="m7 9 5-5 5 5"/></svg>';
  const MESSAGE_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M7.9 20A9 9 0 1 0 4 16.1L2 22Z"/></svg>';
  const ARROW_RIGHT_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12h14"/><path d="m12 5 7 7-7 7"/></svg>';
  const SETTINGS_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"/></svg>';

  const EXTRA_CAPABILITY_CATALOG = Object.freeze({
    'decision.infer': ['委托语义决策（Laya / 决策模型）', '允许扩展调用小屋统一语义判断接口，仅传递必要场景摘要。', ['Laya', '语义决策', '决策代理', '决策模型']],
    'media.vision.read': ['读取共享视觉摘要缓存', '允许扩展读取对应授权作用域内已缓存的图片视觉摘要，避免重复识图。', ['视觉摘要', '视觉缓存', '共享看图', '图片摘要']],
    'media.vision.write': ['写入共享视觉摘要缓存', '允许扩展将已识别的图片摘要写入对应授权作用域的共享缓存。', ['写入视觉摘要', '共享视觉写入', '视觉缓存写入']],
  });

  const groups = [
    {
      id: 'basic',
      title: '基础生活同频',
      badge: '4 项推荐',
      tone: 'ok',
      description: '同步角色头像、日程、天气、地图足迹与房间。勾选后保存生效。',
      items: [
        ['role_identity.read', '角色公开资料与头像', '同步角色展示名与公开头像，不读取人设原文。', ['公开身份', '角色头像', '读取角色公开资料']],
        ['role_context.read', '生活、日程与实况天气', '共享今日日程、睡眠状态、实况天气与生活近况。', ['角色快照', '生活状态', '读取生活和日程', '日程同步', '天气同步']],
        ['external_state.write', '同步地图位置足迹', '把当前位置和场景写入这个窗口，过期后自动停止使用。', ['位置写入', '场景状态', '更新地图位置']],
        ['room_state.sync', '双向同步室内房间', '在小屋和扩展之间同步室内布局、家具和房间风格。', ['房间联动', '双向同步房间']],
      ],
    },
    {
      id: 'interactive',
      title: '进阶互动',
      badge: '按需开启',
      tone: 'accent',
      description: '按需开启扩展内随聊、活动进度、留影相册、回忆与主动分享等进阶联动能力。',
      items: [
        ['external_state.read', '读取场景位置摘要', '读取这个窗口内仍有效的位置和场景摘要。', ['外部状态', '读取场景状态']],
        ['role_activities.read', '读取角色活动进度', '提供活动类型、时间、进度和来源状态，隐藏活动正文。', ['活动列表', '角色行踪', '读取角色活动']],
        ['scene_chat.reply', '回应地图随聊', '允许角色在地图场景里回应你，会调用对话模型。', ['场景对话', '地图轻聊']],
        ['media_moment.submit', '分享媒体动态', '允许扩展把图片与说明交给当前窗口处理。', ['留影分享']],
        ['proactive.signal', '提交主动联系素材', '由角色决定何时分享，仍严格遵守休息和免打扰设置。', ['主动留影', '主动信号']],
        ['proactive.ability', '注册主动互动能力', '允许扩展向陪伴小屋登记主动邀约与互动能力，由角色自主挑选合适时机发起，仍严格遵守休息与免打扰设置。', ['主动互动', '主动能力', '主动邀约', 'proactive.ability']],
        ['afterglow.record', '写入互动与旅途余韵', '允许扩展在抵达地点或互动后记录轻度余韵，方便后续自然聊起。', ['余韵回响', '旅途余韵', '互动余韵', 'afterglow']],
        ['memory.sync', '同步地图回忆', '核对这个窗口后，允许扩展通过记忆插件读写和删除关联回忆。', ['长期记忆', '地图记忆']],
        ['album.write', '保存到小屋相册', '允许把新留影存入此窗口的相册，不会补传旧照片。', ['相册写入', '图库同步']],
      ],
    },
    {
      id: 'sensitive',
      title: '定位、外发与付费',
      badge: '需手动确认',
      tone: 'risk',
      description: '手机定位、私聊发送、付费生图与原图读取需逐项开启。',
      items: [
        ['device_context.read', '读取手机定位与设备近况', '读取此窗口已共享的手机实时位置与设备在场状态。', ['设备上下文', '手机定位', '读取手机近况']],
        ['scene_chat.deliver', '把随聊发到真实私聊', '需同时开启「回应地图随聊」。只有你主动选择同步时才发送。', ['同步到 QQ', '把随聊发到私聊']],
        ['image.generate', '委托小屋生图（可能计费）', '允许调用小屋的图片服务，可能产生费用。取回成图还需允许读取生成作品原图。', ['受管图片', '场景绘图', '委托小屋生图']],
        ['artifacts.read', '读取生成作品原图', '允许获取此窗口已完成的生成图片，包括原图文件。', ['作品清单', '制品读取', '读取生成作品']],
      ],
    },
  ];

  const permissions = groups.flatMap(group => group.items);
  const rootSelector = '#cepAuthorizationWorkspace';
  const path = 'integration/permissions';
  const servicesPath = 'integration/services';
  const SERVICE_TYPE_LABELS = Object.freeze({
    'web.fetch_article': '网页正文读取',
    'audio.transcribe': '音频转写',
  });
  let active = null;
  let activeController = null;
  const productDiagnosticsApi = (method, route, body, reqOpts) => window.CompanionProduct.request(method, route, body, reqOpts);

  function displayExtensionName(entry) {
    if (entry && typeof entry === 'object') {
      const name = typeof entry.display_name === 'string' ? entry.display_name.trim() : '';
      if (name) return name;
      return String(entry.extension_id || '');
    }
    return String(entry || '');
  }

  function isEntryNeedsReview(entry) {
    if (!entry || !entry.connected) return false;
    if (typeof entry.needs_review === 'boolean') return entry.needs_review;
    const requested = Array.isArray(entry.requested) ? entry.requested : [];
    const granted = Array.isArray(entry.granted) ? entry.granted : [];
    if (!requested.length && !granted.length) return false;
    return !granted.length;
  }

  function extensionSubtitle(entry) {
    if (!entry || typeof entry !== 'object') return '';
    const desc = typeof entry.description === 'string' ? entry.description.trim() : '';
    if (desc) return desc;
    const requested = Array.isArray(entry.requested) ? entry.requested : [];
    const granted = Array.isArray(entry.granted) ? entry.granted : [];
    if (!entry.connected) return '扩展当前已断开，可取消已有授权';
    if (isEntryNeedsReview(entry)) {
      return requested.length ? '申请了 ' + requested.length + ' 项私聊能力，待你确认' : '待你确认私聊联动授权';
    }
    if (granted.length) {
      const total = Math.max(requested.length, granted.length);
      return '已授权 ' + granted.length + ' / ' + total + ' 项共享能力';
    }
    return requested.length ? '可按需开启 ' + requested.length + ' 项共享能力' : '当前未开启私聊共享';
  }

  function extensionStatusMeta(entry) {
    if (!entry || typeof entry !== 'object') {
      return {text: '未选择', tone: 'neutral', dot: false};
    }
    const requested = Array.isArray(entry.requested) ? entry.requested : [];
    const granted = Array.isArray(entry.granted) ? entry.granted : [];
    if (isEntryNeedsReview(entry)) {
      return {text: '待确认', tone: 'warn', dot: true};
    }
    if (!entry.connected) {
      return {text: '已断开', tone: 'muted', dot: false};
    }
    if (granted.length > 0) {
      const total = Math.max(requested.length, granted.length);
      return {text: '已授权 ' + granted.length + '/' + total, tone: 'ok', dot: true};
    }
    return {text: '未开启', tone: 'neutral', dot: false};
  }

  function serviceTypeLabel(serviceType) {
    const key = String(serviceType || '').trim();
    return window.CompanionCepCapabilitySlots?.serviceTypeLabel?.(key)
      || SERVICE_TYPE_LABELS[key]
      || key
      || '能力服务';
  }

  function normalizeServicesList(list) {
    if (!Array.isArray(list)) return [];
    return list
      .filter(item => item && typeof item === 'object' && item.service_type && item.provider_id)
      .map(item => ({
        service_type: String(item.service_type).trim(),
        provider_id: String(item.provider_id).trim(),
        plugin_id: String(item.plugin_id || '').trim(),
        display_name: String(item.display_name || item.provider_id).trim(),
        priority: Number.isFinite(Number(item.priority)) ? Number(item.priority) : 0,
        enabled: item.enabled !== false,
        active: item.active !== false,
      }));
  }

  function emitServicesUpdated(services) {
    if (typeof window === 'undefined' || typeof window.dispatchEvent !== 'function') return;
    const detail = {services: services.map(item => ({...item}))};
    try {
      const event = typeof CustomEvent === 'function'
        ? new CustomEvent('companion:cep-services-updated', {detail})
        : Object.assign(new Event('companion:cep-services-updated'), {detail});
      window.dispatchEvent(event);
    } catch {
      /* Ignore synthetic environments without CustomEvent/Event constructors. */
    }
  }

  function recommendedFor(entry) {
    const requested = new Set(entry?.requested || []);
    const base = Array.isArray(entry?.recommended) && entry.recommended.length
      ? entry.recommended
      : DEFAULT_RECOMMENDED_CAPABILITIES;
    return base.filter(cap => DEFAULT_RECOMMENDED_CAPABILITIES.includes(cap) && requested.has(cap));
  }

  function summarizePermissions(data) {
    const extensions = Array.isArray(data?.extensions) ? data.extensions : [];
    const connected = extensions.filter(row => row?.connected);
    const pendingExtensions = connected.filter(row => isEntryNeedsReview(row));
    const pendingCount = typeof data?.pending_count === 'number'
      ? Math.max(0, data.pending_count)
      : pendingExtensions.length;
    const grantedCount = extensions.reduce(
      (sum, row) => sum + (Array.isArray(row?.granted) ? row.granted.length : 0),
      0,
    );
    const needsAttention = pendingCount > 0;
    return {
      connectedCount: connected.length,
      grantedCount,
      pendingCount,
      needsAttention,
      pendingExtensionIds: pendingExtensions.map(row => row.extension_id),
      pendingExtensionNames: pendingExtensions.map(row => displayExtensionName(row)),
      label: needsAttention ? (pendingCount === 1 ? '1 个扩展待确认' : pendingCount + ' 个扩展待确认') : '',
    };
  }

  function searchEntries() {
    const baseEntries = permissions.map(([field, label, help, aliases]) => ({
      group: 'cep', groupTitle: '外部插件授权', section: 'permissions', sectionTitle: '当前私聊窗口',
      field, path: 'cep.' + field, label, help, aliases: [...aliases, field],
      location: {
        next: 'manage', tab: 'action', root: rootSelector,
        selector: '[data-cep-permission="' + field + '"]', scopeRequirement: 'private',
      },
    }));
    const extraEntries = Object.entries(EXTRA_CAPABILITY_CATALOG).map(([field, [label, help, aliases = []]]) => ({
      group: 'cep', groupTitle: '外部插件授权', section: 'permissions', sectionTitle: '当前私聊窗口',
      field, path: 'cep.' + field, label, help, aliases: [...aliases, field],
      location: {
        next: 'manage', tab: 'action', root: rootSelector,
        selector: '[data-cep-permission="' + field + '"]', scopeRequirement: 'private',
      },
    }));
    return [...baseEntries, ...extraEntries];
  }

  function selection(getTarget) {
    const target = getTarget?.();
    if (!target) return null;
    const {bot_id, target_id, role_id} = target;
    if (![bot_id, target_id, role_id].every(id => typeof id === 'string' && id && id !== '*')) return null;
    return {bot_id, target_id, role_id};
  }

  async function readPendingBadge({api, getTarget} = {}) {
    const target = selection(getTarget);
    if (!target || typeof api !== 'function') return summarizePermissions(null);
    try {
      const data = await api('GET', path, target);
      return summarizePermissions(data);
    } catch {
      return summarizePermissions(null);
    }
  }

  function emitPermissionsSummary(data) {
    if (typeof window === 'undefined' || typeof window.dispatchEvent !== 'function') return;
    const detail = summarizePermissions(data);
    try {
      const event = typeof CustomEvent === 'function'
        ? new CustomEvent('companion:cep-permissions-updated', {detail})
        : Object.assign(new Event('companion:cep-permissions-updated'), {detail});
      window.dispatchEvent(event);
    } catch {
      /* Ignore synthetic environments without CustomEvent/Event constructors. */
    }
  }

  function prefersReducedMotion() {
    if (typeof document === 'undefined' || typeof window === 'undefined') return true;
    const motion = document.documentElement?.dataset?.motion;
    if (motion === 'low' || motion === 'off') return true;
    if (document.body?.classList?.contains('reduce-motion')) return true;
    return Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
  }

  function unmount() {
    active?.abort();
    active = null;
    activeController = null;
  }

  function focusPending() {
    return activeController?.focusPending?.() || false;
  }

  function focusExtension(extensionId, options = {}) {
    return activeController?.focusExtension?.(extensionId, options) || false;
  }

  function describeExtraCapability(cap) {
    if (Object.prototype.hasOwnProperty.call(EXTRA_CAPABILITY_CATALOG, cap)) {
      const [name, help] = EXTRA_CAPABILITY_CATALOG[cap];
      return {name, help};
    }
    return {
      name: '扩展申请能力 · ' + cap,
      help: '该能力由扩展主动声明（' + cap + '）。开启前请确认信任该扩展，取消授权后将立即阻止访问。',
    };
  }

  function mount(root, {
    api,
    getTarget,
    getPrivateWindows,
    selectPrivateWindow,
    openAccountSettings,
    preferredExtension = '',
    focusOnMount = false,
    diagnosticsApi,
  }) {
    unmount();
    const lifetime = new AbortController();
    active = lifetime;
    const target = selection(getTarget);
    const scope = JSON.stringify(target);
    const local = new Map();
    const staticFieldSet = new Set(permissions.map(([field]) => field));
    let pending = false;
    let snapshot = null;
    let blocked = false;
    let operation = 0;
    let pulseTimer = 0;
    let switchingWindow = false;
    let pendingFocusExt = typeof preferredExtension === 'string' ? preferredExtension.trim() : '';
    let pendingFocusScroll = Boolean(focusOnMount);
    const current = () => !lifetime.signal.aborted && JSON.stringify(selection(getTarget)) === scope;
    const on = (node, event, handler) => node.addEventListener(event, handler, {signal: lifetime.signal});
    const make = (parent, tag, cls, text) => {
      const node = document.createElement(tag);
      if (cls) node.className = cls;
      if (text) node.textContent = text;
      parent.append(node);
      return node;
    };
    root.replaceChildren();
    root.classList.add('cep-permissions');
    const header = make(root, 'div', 'cep-heading');
    make(header, 'h3', '', '外部插件授权');
    const total = make(header, 'span', 'cep-summary');
    make(root, 'p', 'cep-intro', '每个私聊窗口独立授权，绝不跨人或向群聊共享。取消授权会立刻阻止后续访问，已保存的历史内容会保留。');
    const toolbar = make(root, 'div', 'cep-toolbar');
    const pickerWrap = make(toolbar, 'div', 'cep-picker-wrap');
    const label = make(pickerWrap, 'label', 'cep-plugin');
    make(label, 'span', 'cep-plugin-label', '选择扩展');
    const chooser = make(label, 'select', 'cep-native-select');
    chooser.setAttribute('aria-label', '选择扩展');
    chooser.setAttribute('tabindex', '-1');
    chooser.setAttribute('aria-hidden', 'true');
    const pickerSurface = make(pickerWrap, 'div', 'cep-picker-surface');
    const button = (parent, text, cls = '') => {
      const btn = make(parent, 'button', 'button small' + (cls ? ' ' + cls : ''), text);
      btn.type = 'button';
      return btn;
    };
    const toolbarActions = make(toolbar, 'div', 'cep-toolbar-actions');
    const recommend = button(toolbarActions, '勾选推荐同频', 'cep-recommend');
    recommend.dataset.cepAction = 'recommend';
    const reload = button(toolbarActions, '重新读取');
    const status = make(root, 'p', 'cep-message');
    status.setAttribute('role', 'status');
    status.id = 'cepPermissionStatus';
    const windowPickerHost = make(root, 'div', 'cep-window-picker');
    windowPickerHost.dataset.cepWindowPicker = '';
    windowPickerHost.hidden = true;
    const diagnosticsHost = make(root, 'div', 'cep-diagnostics-host');
    diagnosticsHost.dataset.cepDiagnosticsHost = '';
    diagnosticsHost.hidden = true;
    const controls = new Map();
    const groupMeta = new Map();
    const grantsBody = make(root, 'div', 'cep-grants-body');
    grantsBody.hidden = true;
    function buildControlRow(rowsParent, field, name, help) {
      const item = make(rowsParent, 'button', 'cep-control');
      item.type = 'button';
      item.dataset.cepPermission = field;
      item.dataset.searchKey = 'cep.' + field;
      item.setAttribute('role', 'switch');
      item.setAttribute('aria-label', name);
      const body = make(item, 'span', 'cep-detail');
      make(body, 'strong', '', name);
      const info = make(body, 'span', '', help);
      info.id = 'cep-help-' + field.replace(/[^A-Za-z0-9_-]/g, '-');
      item.setAttribute('aria-describedby', info.id + ' ' + status.id);
      const mark = make(item, 'span', 'cep-switch');
      mark.setAttribute('aria-hidden', 'true');
      const prerequisite = make(body, 'span', 'cep-prerequisite');
      prerequisite.setAttribute('aria-hidden', 'true');
      on(item, 'click', () => {
        if (!current() || item.getAttribute('aria-disabled') === 'true') return;
        const draft = local.get(chooser.value);
        if (!draft) return;
        if (draft.has(field)) draft.delete(field);
        else draft.add(field);
        render();
      });
      return {item, info, help, prerequisite};
    }
    for (const group of groups) {
      const section = make(grantsBody, 'section', 'cep-section cep-section--' + group.id);
      section.dataset.cepGroup = group.id;
      const sectionHead = make(section, 'div', 'cep-section-head');
      const titleWrap = make(sectionHead, 'div', 'cep-section-title');
      make(titleWrap, 'h4', '', group.title);
      make(titleWrap, 'span', 'cep-tier-badge cep-tier-badge--' + group.tone, group.badge);
      const count = make(sectionHead, 'span', 'cep-group-count');
      make(section, 'p', 'cep-section-desc', group.description);
      const rows = make(section, 'div', 'cep-rows');
      groupMeta.set(group.id, {count, fields: group.items.map(([field]) => field)});
      for (const [field, name, help] of group.items) {
        controls.set(field, buildControlRow(rows, field, name, help));
      }
    }
    // Generic fallback section for any valid capability declared by an extension outside the static catalog.
    // Kept detached until an extension actually declares extra capabilities so DOM only contains active groups.
    const extraSection = document.createElement('section');
    extraSection.className = 'cep-section cep-section--extra';
    extraSection.dataset.cepGroup = 'extra';
    const extraSectionHead = make(extraSection, 'div', 'cep-section-head');
    const extraTitleWrap = make(extraSectionHead, 'div', 'cep-section-title');
    make(extraTitleWrap, 'h4', '', '其他扩展申请能力');
    make(extraTitleWrap, 'span', 'cep-tier-badge cep-tier-badge--accent', '扩展声明');
    const extraCount = make(extraSectionHead, 'span', 'cep-group-count');
    make(extraSection, 'p', 'cep-section-desc', '以下能力由当前扩展额外声明；仍严格默认关闭，勾选并点击「保存授权」后生效。');
    const extraRows = make(extraSection, 'div', 'cep-rows');
    let extraControls = new Map();
    let extraFieldsKey = '';
    const footer = make(grantsBody, 'div', 'cep-footer');
    const changes = make(footer, 'span');
    const revoke = button(footer, '全部取消');
    const reset = button(footer, '还原选择');
    const save = button(footer, '保存授权', 'primary');

    // Lower section: Host-level stateless utility service grants (clearly separated from private-window grants above)
    let servicesList = normalizeServicesList(window.CompanionCepCapabilitySlots?.getServices?.());
    let serviceBusyKey = '';
    let serviceMessage = '';
    let serviceMessageTone = 'neutral';
    const servicesSection = make(root, 'section', 'cep-services-section');
    servicesSection.dataset.cepServicesSection = '';
    servicesSection.setAttribute('aria-label', '能力服务联动');
    servicesSection.hidden = true;
    const servicesHead = make(servicesSection, 'div', 'cep-services-head');
    const servicesTitleWrap = make(servicesHead, 'div', 'cep-services-title-wrap');
    make(servicesTitleWrap, 'h4', '', '能力服务联动');
    make(servicesTitleWrap, 'span', 'cep-tier-badge cep-tier-badge--ok', '无状态工具 · 可一键暂停');
    const servicesCount = make(servicesHead, 'span', 'cep-group-count');
    make(servicesSection, 'p', 'cep-services-intro', '以下为已安装插件提供的无状态工具能力（不读取私聊记录或角色档案）。关闭后立即停用联动，自动回退小屋内置逻辑。');
    const servicesStatus = make(servicesSection, 'p', 'cep-service-status');
    servicesStatus.setAttribute('role', 'status');
    servicesStatus.setAttribute('aria-live', 'polite');
    servicesStatus.hidden = true;
    const servicesRows = make(servicesSection, 'div', 'cep-services-list');

    function selectExtension(extensionId) {
      if (!current() || chooser.disabled) return;
      if (chooser.value === extensionId) return;
      chooser.value = extensionId;
      chooser.dispatchEvent(new Event('change', {bubbles: true}));
    }

    function openExtensionSheet(triggerEl) {
      const extensions = Array.isArray(snapshot?.extensions) ? snapshot.extensions : [];
      if (!extensions.length || chooser.disabled) return false;
      const picker = window.CompanionEntityPicker;
      if (!picker || typeof picker.open !== 'function') return false;
      const pendingCount = extensions.filter(row => isEntryNeedsReview(row)).length;
      const items = extensions.map(entry => {
        const badge = extensionStatusMeta(entry);
        return {
          value: entry.extension_id,
          title: displayExtensionName(entry),
          subtitle: extensionSubtitle(entry),
          icon: 'puzzle',
          tone: badge.tone,
          badge,
          searchText: [displayExtensionName(entry), entry.description || '', entry.extension_id].join(' '),
        };
      });
      return picker.open({
        title: '选择外部扩展',
        subtitle: '共 ' + extensions.length + ' 个扩展' + (pendingCount ? ' · ' + pendingCount + ' 个待确认' : ''),
        items,
        value: chooser.value,
        searchable: true,
        searchPlaceholder: '搜索扩展名称或说明…',
        trigger: triggerEl || null,
        onSelect(value) {
          selectExtension(value);
        },
      });
    }

    function makeStatusBadge(meta) {
      const pill = document.createElement('span');
      pill.className = 'cep-ext-pill cep-ext-pill--' + meta.tone;
      if (meta.dot) {
        const dot = document.createElement('span');
        dot.className = 'cep-ext-pill-dot';
        dot.setAttribute('aria-hidden', 'true');
        pill.append(dot);
      }
      const txt = document.createElement('span');
      txt.textContent = meta.text;
      pill.append(txt);
      return pill;
    }

    function renderPickerSurface() {
      const hadFocus = typeof document !== 'undefined' && pickerSurface.contains(document.activeElement);
      pickerSurface.replaceChildren();
      const extensions = Array.isArray(snapshot?.extensions) ? snapshot.extensions : [];
      const disabled = pending || blocked || !extensions.length;

      if (!extensions.length) {
        const empty = make(pickerSurface, 'div', 'cep-picker-empty',
          !target ? '请先在顶部选择具体的私聊窗口'
            : pending ? '正在读取可用扩展…'
              : '当前尚无支持私聊授权的扩展');
        empty.dataset.cepPickerMode = 'empty';
        return;
      }

      if (extensions.length <= INLINE_CARDS_MAX) {
        const grid = make(pickerSurface, 'div', 'cep-ext-cards');
        grid.setAttribute('role', 'radiogroup');
        grid.setAttribute('aria-label', '选择外部扩展');
        grid.dataset.cepPickerMode = 'cards';
        grid.dataset.count = String(extensions.length);

        extensions.forEach((entry, idx) => {
          const isSelected = entry.extension_id === chooser.value;
          const statusMeta = extensionStatusMeta(entry);
          const needsReview = isEntryNeedsReview(entry);
          const card = make(grid, 'button', 'cep-ext-card');
          card.type = 'button';
          card.setAttribute('role', 'radio');
          card.setAttribute('aria-checked', String(isSelected));
          card.tabIndex = isSelected || (!chooser.value && idx === 0) ? 0 : -1;
          card.disabled = disabled;
          card.dataset.cepExtCard = entry.extension_id;
          card.dataset.needsReview = String(needsReview);
          if (!entry.connected) card.dataset.disconnected = 'true';

          const iconWrap = make(card, 'span', 'cep-ext-icon');
          iconWrap.setAttribute('aria-hidden', 'true');
          iconWrap.innerHTML = PUZZLE_ICON;

          const body = make(card, 'span', 'cep-ext-body');
          const top = make(body, 'span', 'cep-ext-top');
          const nameEl = make(top, 'strong', 'cep-ext-name', displayExtensionName(entry));
          nameEl.title = displayExtensionName(entry);
          top.append(makeStatusBadge(statusMeta));
          const descText = extensionSubtitle(entry);
          const descEl = make(body, 'span', 'cep-ext-desc', descText);
          descEl.title = descText;

          on(card, 'click', () => selectExtension(entry.extension_id));
          on(card, 'keydown', event => {
            if (disabled) return;
            if (event.key === 'ArrowRight' || event.key === 'ArrowDown' || event.key === 'ArrowLeft' || event.key === 'ArrowUp') {
              event.preventDefault();
              const delta = (event.key === 'ArrowRight' || event.key === 'ArrowDown') ? 1 : -1;
              const nextIdx = (idx + delta + extensions.length) % extensions.length;
              const nextEntry = extensions[nextIdx];
              selectExtension(nextEntry.extension_id);
              const nextBtn = pickerSurface.querySelector('[data-cep-ext-card="' + (globalThis.CSS?.escape?.(nextEntry.extension_id) || nextEntry.extension_id) + '"]');
              nextBtn?.focus?.({preventScroll: true});
            }
          });
        });
        if (hadFocus) {
          pickerSurface.querySelector('[aria-checked="true"]')?.focus?.({preventScroll: true});
        }
        return;
      }

      // > 4 extensions: trigger button showing current selected extension card + count, opening Bottom Sheet / Modal
      const currentEntry = extensions.find(row => row.extension_id === chooser.value) || extensions[0];
      const statusMeta = extensionStatusMeta(currentEntry);
      const pendingCount = extensions.filter(row => isEntryNeedsReview(row)).length;
      const trigger = make(pickerSurface, 'button', 'cep-ext-trigger');
      trigger.type = 'button';
      trigger.disabled = disabled;
      trigger.setAttribute('aria-haspopup', 'listbox');
      trigger.setAttribute('aria-expanded', 'false');
      trigger.dataset.cepPickerMode = 'sheet';
      trigger.dataset.cepExtTrigger = '';
      if (isEntryNeedsReview(currentEntry)) trigger.dataset.needsReview = 'true';

      const iconWrap = make(trigger, 'span', 'cep-ext-icon');
      iconWrap.setAttribute('aria-hidden', 'true');
      iconWrap.innerHTML = PUZZLE_ICON;

      const body = make(trigger, 'span', 'cep-ext-body');
      const top = make(body, 'span', 'cep-ext-top');
      make(top, 'strong', 'cep-ext-name', displayExtensionName(currentEntry));
      top.append(makeStatusBadge(statusMeta));
      const descText = extensionSubtitle(currentEntry);
      const descEl = make(body, 'span', 'cep-ext-desc', descText);
      descEl.title = descText;

      const metaRight = make(trigger, 'span', 'cep-ext-trigger-right');
      make(metaRight, 'span', 'cep-ext-count',
        pendingCount ? (pendingCount + ' 待确认 / 共 ' + extensions.length) : ('共 ' + extensions.length + ' 个'));
      const caret = make(metaRight, 'span', 'cep-ext-caret');
      caret.setAttribute('aria-hidden', 'true');
      caret.innerHTML = CHEVRON_ICON;

      on(trigger, 'click', () => {
        openExtensionSheet(trigger);
      });
      if (hadFocus) trigger.focus?.({preventScroll: true});
    }

    function renderServices() {
      if (lifetime.signal.aborted) return;
      if (!servicesList.length) {
        servicesSection.hidden = true;
        servicesRows.replaceChildren();
        return;
      }
      servicesSection.hidden = false;
      const enabledCount = servicesList.filter(item => item.enabled && item.active).length;
      servicesCount.textContent = enabledCount + ' / ' + servicesList.length + ' 已开启';
      servicesStatus.hidden = !serviceMessage;
      servicesStatus.dataset.tone = serviceMessageTone;
      servicesStatus.textContent = serviceMessage;
      servicesRows.replaceChildren();
      for (const svc of servicesList) {
        const key = svc.service_type + '::' + svc.provider_id;
        const row = make(servicesRows, 'button', 'cep-service-row');
        row.type = 'button';
        row.setAttribute('role', 'switch');
        row.setAttribute('aria-checked', String(svc.enabled));
        row.setAttribute('aria-label', svc.display_name + ' · ' + serviceTypeLabel(svc.service_type));
        row.dataset.cepServiceType = svc.service_type;
        row.dataset.cepProviderId = svc.provider_id;
        const disabled = !svc.active || serviceBusyKey === key || typeof api !== 'function';
        row.disabled = disabled;
        row.setAttribute('aria-disabled', String(disabled));
        const meta = make(row, 'span', 'cep-service-meta');
        const nameRow = make(meta, 'span', 'cep-service-name-row');
        make(nameRow, 'span', 'cep-service-name', svc.display_name);
        make(nameRow, 'span', 'cep-service-type', serviceTypeLabel(svc.service_type));
        make(meta, 'span', 'cep-service-sub', !svc.active
          ? '服务当前未激活'
          : (svc.enabled ? '已开启宿主联动，点击可立即暂停' : '已暂停宿主联动，点击可恢复开启'));
        const sw = make(row, 'span', 'cep-switch');
        sw.setAttribute('aria-hidden', 'true');
        on(row, 'click', () => {
          void toggleService(svc, key);
        });
      }
    }

    async function toggleService(svc, key) {
      if (lifetime.signal.aborted || serviceBusyKey || typeof api !== 'function' || !svc.active) return;
      const nextEnabled = !svc.enabled;
      serviceBusyKey = key;
      serviceMessage = '';
      renderServices();
      try {
        const res = await api('POST', servicesPath, {
          service_type: svc.service_type,
          provider_id: svc.provider_id,
          enabled: nextEnabled,
        });
        if (lifetime.signal.aborted) return;
        if (Array.isArray(res?.services)) {
          servicesList = normalizeServicesList(res.services);
        } else {
          const updated = res?.service || {...svc, enabled: nextEnabled};
          servicesList = servicesList.map(item =>
            (item.service_type === svc.service_type && item.provider_id === svc.provider_id)
              ? {...item, enabled: updated.enabled !== false, active: updated.active !== false}
              : item
          );
        }
        serviceBusyKey = '';
        serviceMessage = svc.display_name + '（' + serviceTypeLabel(svc.service_type) + '）已' + (nextEnabled ? '开启联动。' : '暂停联动。');
        serviceMessageTone = nextEnabled ? 'ok' : 'warn';
        renderServices();
        emitServicesUpdated(servicesList);
      } catch {
        if (lifetime.signal.aborted) return;
        serviceBusyKey = '';
        serviceMessage = '未能更新服务联动状态，请稍后重试。';
        serviceMessageTone = 'warn';
        renderServices();
      }
    }

    function pickDefaultExtensionId(extensions, preferred) {
      if (preferred && extensions.some(row => row.extension_id === preferred)) return preferred;
      const firstPending = extensions.find(row => isEntryNeedsReview(row));
      if (firstPending) return firstPending.extension_id;
      const firstConnected = extensions.find(row => row.connected);
      if (firstConnected) return firstConnected.extension_id;
      return extensions[0]?.extension_id || '';
    }

    function install(data, selected, written) {
      if (!data?.context_key || !Array.isArray(data.extensions)) throw new Error('permissions unavailable');
      const previous = snapshot;
      snapshot = data;
      chooser.replaceChildren();
      chooser.add(new Option(data.extensions.length ? '请选择扩展' : '尚无可用扩展', ''));
      for (const entry of data.extensions) {
        const name = displayExtensionName(entry);
        const suffix = isEntryNeedsReview(entry) ? '（待确认）' : (!entry.connected ? '（已断开）' : '');
        chooser.add(new Option(name + suffix, entry.extension_id));
        const saved = previous?.extensions.find(row => row.extension_id === entry.extension_id);
        if (!written || selected === entry.extension_id || saved?.edit_token !== entry.edit_token) {
          local.set(entry.extension_id, new Set(entry.granted));
        }
      }
      chooser.value = pickDefaultExtensionId(data.extensions, selected);
      if (Array.isArray(data.services)) {
        servicesList = normalizeServicesList(data.services);
        renderServices();
      }
      emitPermissionsSummary(data);
    }

    function renderWindowPicker() {
      windowPickerHost.replaceChildren();
      if (target || typeof getPrivateWindows !== 'function') {
        windowPickerHost.hidden = true;
        return;
      }
      let raw = null;
      try { raw = getPrivateWindows(); } catch { raw = null; }
      const windows = Array.isArray(raw) ? raw : (Array.isArray(raw?.windows) ? raw.windows : []);
      const hasWildcardOnly = Boolean(!windows.length && raw && typeof raw === 'object' && raw.hasWildcardOnly);
      windowPickerHost.hidden = false;

      if (!windows.length) {
        const guide = make(windowPickerHost, 'div', 'cep-window-empty-guide');
        guide.dataset.cepWindowEmpty = 'true';
        const copy = make(guide, 'div', 'cep-window-empty-copy');
        make(copy, 'strong', '', hasWildcardOnly ? '当前仅配置了通配私聊路由（*）' : '尚未检测到具体的私聊窗口');
        make(copy, 'p', '', '外部插件授权按具体私聊对象独立隔离，无法绑定到「全部私聊（通配路由）」。请先前往「设置 → 账号与会话」勾选具体私聊对象，并在聊天里发一句消息完成角色绑定。');
        const jumpBtn = make(guide, 'button', 'button small primary cep-window-host-btn');
        jumpBtn.type = 'button';
        jumpBtn.dataset.cepOpenHost = '';
        const iconSpan = make(jumpBtn, 'span', 'cep-window-btn-icon');
        iconSpan.setAttribute('aria-hidden', 'true');
        iconSpan.innerHTML = SETTINGS_ICON;
        make(jumpBtn, 'span', '', '前往「设置 → 账号与会话」配置具体私聊');
        const arrowSpan = make(jumpBtn, 'span', 'cep-window-btn-icon');
        arrowSpan.setAttribute('aria-hidden', 'true');
        arrowSpan.innerHTML = ARROW_RIGHT_ICON;
        on(jumpBtn, 'click', () => {
          if (typeof openAccountSettings === 'function') openAccountSettings();
          else window.navigate?.('manage', 'host');
        });
        return;
      }

      const head = make(windowPickerHost, 'div', 'cep-window-picker-head');
      const headCopy = make(head, 'div', 'cep-window-picker-copy');
      make(headCopy, 'h4', '', '选择要配置授权的私聊窗口');
      make(headCopy, 'p', '', '点击下方具体私聊窗口立即切换并配置该私聊窗口；所有能力默认关闭，需手动勾选并点击「保存授权」后生效。');
      make(head, 'span', 'cep-group-count', windows.length + ' 个可用私聊');

      const grid = make(windowPickerHost, 'div', 'cep-window-cards');
      grid.dataset.cepWindowCards = '';
      grid.dataset.count = String(windows.length);
      for (const win of windows) {
        const card = make(grid, 'button', 'cep-window-card' + (windows.length === 1 ? ' is-featured' : ''));
        card.type = 'button';
        card.disabled = switchingWindow;
        card.dataset.cepWindowTarget = String(win.target_id || '');
        card.dataset.cepWindowRole = String(win.role_id || '');

        const iconBox = make(card, 'span', 'cep-window-card-icon');
        iconBox.setAttribute('aria-hidden', 'true');
        iconBox.innerHTML = MESSAGE_ICON;

        const meta = make(card, 'span', 'cep-window-card-body');
        make(meta, 'strong', 'cep-window-card-title', String(win.label || win.target_id || '私聊窗口'));
        const subText = [win.role_name || win.roleLabel, win.account_label || win.accountLabel]
          .filter(Boolean)
          .join(' · ') || '点击直接切换并配置该私聊窗口';
        make(meta, 'span', 'cep-window-card-sub', subText);

        const cta = make(card, 'span', 'cep-window-card-cta');
        make(cta, 'span', '', windows.length === 1 ? '直接配置' : '切换配置');
        const arrow = make(cta, 'span', 'cep-window-card-arrow');
        arrow.setAttribute('aria-hidden', 'true');
        arrow.innerHTML = ARROW_RIGHT_ICON;

        on(card, 'click', async () => {
          if (switchingWindow || typeof selectPrivateWindow !== 'function') return;
          switchingWindow = true;
          grid.setAttribute('aria-busy', 'true');
          for (const btn of grid.querySelectorAll('button')) btn.disabled = true;
          try {
            const ok = await selectPrivateWindow(win);
            if (ok === false && !lifetime.signal.aborted) {
              switchingWindow = false;
              renderWindowPicker();
            }
          } catch {
            if (!lifetime.signal.aborted) {
              switchingWindow = false;
              renderWindowPicker();
            }
          }
        });
      }
    }

    function syncExtraControls(entry) {
      const rawExtra = [];
      if (entry) {
        const seen = new Set();
        for (const list of [entry.requested, entry.granted]) {
          if (!Array.isArray(list)) continue;
          for (const cap of list) {
            if (typeof cap !== 'string' || !cap || staticFieldSet.has(cap) || seen.has(cap)) continue;
            seen.add(cap);
            rawExtra.push(cap);
          }
        }
      }
      rawExtra.sort();
      const nextKey = rawExtra.join('\n');
      if (nextKey !== extraFieldsKey) {
        extraFieldsKey = nextKey;
        extraRows.replaceChildren();
        extraControls = new Map();
        for (const cap of rawExtra) {
          const desc = describeExtraCapability(cap);
          extraControls.set(cap, buildControlRow(extraRows, cap, desc.name, desc.help));
        }
      }
      if (rawExtra.length === 0) {
        if (extraSection.parentNode === grantsBody) extraSection.remove();
      } else if (extraSection.parentNode !== grantsBody) {
        grantsBody.insertBefore(extraSection, footer);
      }
      return rawExtra;
    }

    function applyFocusVisual(focusExtCard = true) {
      root.scrollIntoView?.({behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start'});
      clearTimeout(pulseTimer);
      root.classList.remove('is-cep-focus-pulse');
      void root.offsetWidth;
      root.classList.add('is-cep-focus-pulse');
      pulseTimer = window.setTimeout(() => {
        if (!lifetime.signal.aborted) root.classList.remove('is-cep-focus-pulse');
      }, 1700);
      if (focusExtCard) {
        const focusTarget = pickerSurface.querySelector('[aria-checked="true"], [data-cep-ext-trigger]')
          || windowPickerHost.querySelector('button');
        focusTarget?.focus?.({preventScroll: true});
      }
    }

    function triggerFocusExtension(extensionId, {scroll = true} = {}) {
      if (!current()) return false;
      const cleanId = typeof extensionId === 'string' ? extensionId.trim() : '';
      const extensions = Array.isArray(snapshot?.extensions) ? snapshot.extensions : [];
      if (!target) {
        if (cleanId) pendingFocusExt = cleanId;
        if (scroll) applyFocusVisual(true);
        return true;
      }
      if (!extensions.length) {
        if (cleanId) pendingFocusExt = cleanId;
        pendingFocusScroll = pendingFocusScroll || Boolean(scroll);
        return true;
      }
      const matched = cleanId
        ? extensions.find(row => row.extension_id === cleanId)
        : (extensions.find(row => isEntryNeedsReview(row)) || extensions.find(row => row.connected) || extensions[0]);
      if (matched && chooser.value !== matched.extension_id) {
        chooser.value = matched.extension_id;
        render();
      }
      pendingFocusExt = '';
      pendingFocusScroll = false;
      if (scroll) applyFocusVisual(true);
      return true;
    }

    function render(message = '') {
      if (!current()) return;
      const entry = snapshot?.extensions.find(row => row.extension_id === chooser.value);
      const requested = new Set(entry?.requested);
      const granted = new Set(entry?.granted);
      const draft = local.get(chooser.value) || new Set();
      const dirty = [...new Set([...granted, ...draft])].filter(key => granted.has(key) !== draft.has(key));
      const unavailable = !entry || blocked || pending;
      const recommended = entry ? recommendedFor(entry) : [];
      const missingRecommended = recommended.filter(key => !draft.has(key));
      chooser.disabled = pending || blocked || !snapshot?.extensions.length;
      reload.disabled = pending || !target;
      const hasEntry = Boolean(entry && snapshot?.extensions?.length);
      toolbar.hidden = !target;
      grantsBody.hidden = !entry;
      recommend.hidden = !hasEntry;
      recommend.disabled = unavailable || !entry?.connected || !missingRecommended.length;
      const needsReview = Boolean(entry && isEntryNeedsReview(entry));
      save.textContent = needsReview && !draft.size ? '暂不授权' : '保存授权';
      save.disabled = unavailable || (!needsReview && !dirty.length) || [...draft].some(key => !requested.has(key));
      reset.disabled = unavailable || !dirty.length;
      revoke.disabled = unavailable || !draft.size;

      renderPickerSurface();
      renderWindowPicker();

      total.classList.toggle('is-warn', needsReview);
      total.classList.toggle('is-muted', !target && !needsReview);
      total.textContent = !target ? '未选择私聊窗口'
        : !entry ? '当前私聊窗口'
        : needsReview ? '待确认联动'
        : granted.size ? '已授权 ' + granted.size + ' 项'
        : '未开启授权';

      changes.textContent = dirty.length ? '已改动 ' + dirty.length + ' 项，尚未保存' : '';

      let tone = 'neutral';
      if (!message) {
        if (entry?.previous_window || needsReview || (entry && !entry.connected)) tone = 'warn';
      } else if (message.includes('已保存') || message.includes('已勾选推荐')) {
        tone = 'ok';
      } else if (blocked || message.includes('变化') || message.includes('无法')) {
        tone = 'warn';
      }
      status.dataset.tone = tone;
      status.dataset.emptyWindow = String(!target);
      status.textContent = message || (!target
        ? (typeof getPrivateWindows === 'function'
          ? '请选择具体的私聊窗口（可在上方「配置范围」切换，或直接点击下方私聊窗口卡片）来配置外部插件授权。'
          : '请先在小屋顶部选择具体的私聊窗口和角色，再查看或调整该窗口的外部插件授权。')
        : pending ? '正在核对授权…'
        : !snapshot?.extensions.length ? '请在 AstrBot 插件管理中启用支持授权的扩展，再重新读取。'
        : !entry ? '选择要管理的扩展，再决定哪些内容可以共享。'
        : !entry.connected ? '扩展已断开。可以全部取消已有授权，重新连接后才能新增。'
        : entry.previous_window ? '私聊绑定已经变化，原授权不会沿用。请重新确认需要共享的项目。'
        : needsReview && !dirty.length ? '选择需要共享的项目并保存，也可以暂不授权。'
        : '仅可开启扩展已申请的项目。手机定位需单独勾选。');

      for (const {count, fields} of groupMeta.values()) {
        const checked = fields.filter(key => draft.has(key)).length;
        count.textContent = entry ? checked + ' / ' + fields.length + ' 已开' : fields.length + ' 项';
      }

      const extraFields = syncExtraControls(entry);
      if (extraFields.length) {
        const extraChecked = extraFields.filter(key => draft.has(key)).length;
        extraCount.textContent = entry ? extraChecked + ' / ' + extraFields.length + ' 已开' : extraFields.length + ' 项';
      }

      for (const map of [controls, extraControls]) {
        for (const [field, {item, info, help, prerequisite}] of map) {
          const requestedHere = requested.has(field);
          const mayAdd = entry?.connected && requestedHere;
          item.setAttribute('aria-disabled', String(unavailable || !(mayAdd || granted.has(field))));
          prerequisite.textContent = unavailable || !entry?.connected ? status.textContent : '';
          item.setAttribute('aria-checked', String(draft.has(field)));
          item.classList.toggle('is-changed', dirty.includes(field));
          info.textContent = entry && !requestedHere ? (granted.has(field)
            ? '当前不再申请此项。可取消已有授权。' : '该扩展尚未申请此项。') : help;
        }
      }
    }

    async function sync(write = false, { skipDiagnostics = false, forceDiagnostics = false } = {}) {
      if (pending || !target || !current()) return;
      const entry = snapshot?.extensions.find(row => row.extension_id === chooser.value);
      const selected = chooser.value;
      if (write && (blocked || !entry || save.disabled)) return;
      const ticket = ++operation;
      pending = true;
      render();
      try {
        const data = write
          ? await api('POST', path, {...target, extension_id: selected, context_key: snapshot.context_key,
              edit_token: entry.edit_token, capabilities: [...local.get(selected)].sort()})
          : await api('GET', path, target);
        if (ticket !== operation || !current()) return;
        install(data, selected || pendingFocusExt, write);
        blocked = false;
        pending = false;
        const shouldFocusNow = !write && (Boolean(pendingFocusExt) || pendingFocusScroll);
        const targetExt = pendingFocusExt;
        pendingFocusExt = '';
        pendingFocusScroll = false;
        render(write ? '授权已保存，已通知扩展。' : '');
        if (shouldFocusNow) {
          if (targetExt && data.extensions.some(row => row.extension_id === targetExt) && chooser.value !== targetExt) {
            chooser.value = targetExt;
            render();
          }
          applyFocusVisual(true);
        }
        if (!skipDiagnostics) refreshDiagnostics(write || forceDiagnostics);
      } catch (error) {
        if (ticket !== operation || !current()) return;
        blocked = true;
        pending = false;
        render(error?.code === 'authorization_changed'
          ? '窗口或权限已变化。请重新读取，再核对你的选择。'
          : error?.code === 'target_not_found' || error?.code === 'persona_not_resolved'
            ? '还无法确认这个角色。请先在该私聊里完成一次对话，再重新读取。'
            : write ? '尚未确认保存结果。请重新读取当前授权。'
              : '暂时无法读取授权。请确认小屋已更新、私聊已连接，再重新读取。');
        if (!skipDiagnostics && (forceDiagnostics || write)) refreshDiagnostics(true);
      }
    }

    function triggerFocusPending() {
      return triggerFocusExtension('', {scroll: true});
    }

    function handleDiagnosticGrant(item) {
      if (!current() || !item?.extension_id) return;
      const labelText = displayExtensionName(item);
      if (!target) {
        const guidance = '请先在顶部选择对应的私聊窗口，再为「' + labelText + '」勾选并保存授权。';
        status.hidden = false;
        status.dataset.tone = 'warn';
        status.textContent = guidance;
        const showToast = typeof window !== 'undefined' ? (window.CompanionToast || window.toast) : null;
        if (typeof showToast === 'function') {
          try { showToast(guidance); } catch {}
        }
        const scopeTarget = (typeof document !== 'undefined'
          && document.querySelector?.('[data-role-window-trigger], select[data-role-window], [data-self-role-trigger], select[data-self-role]'))
          || root;
        scopeTarget?.scrollIntoView?.({behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'center'});
        scopeTarget?.focus?.({preventScroll: true});
        clearTimeout(pulseTimer);
        root.classList.remove('is-cep-focus-pulse');
        void root.offsetWidth;
        root.classList.add('is-cep-focus-pulse');
        pulseTimer = window.setTimeout(() => {
          if (!lifetime.signal.aborted) root.classList.remove('is-cep-focus-pulse');
        }, 1700);
        return;
      }
      if (pending || blocked) {
        const reloadGuidance = '当前授权状态尚未同步，请先点击「重新读取」后再为「' + labelText + '」确认授权。';
        render(reloadGuidance);
        const showToast = typeof window !== 'undefined' ? (window.CompanionToast || window.toast) : null;
        if (typeof showToast === 'function') {
          try { showToast(reloadGuidance); } catch {}
        }
        reload?.scrollIntoView?.({behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'center'});
        reload?.focus?.({preventScroll: true});
        clearTimeout(pulseTimer);
        root.classList.remove('is-cep-focus-pulse');
        void root.offsetWidth;
        root.classList.add('is-cep-focus-pulse');
        pulseTimer = window.setTimeout(() => {
          if (!lifetime.signal.aborted) root.classList.remove('is-cep-focus-pulse');
        }, 1700);
        return;
      }
      const extensions = Array.isArray(snapshot?.extensions) ? snapshot.extensions : [];
      const entry = extensions.find(row => row.extension_id === item.extension_id);
      let checkedAdded = 0;
      if (entry) {
        if (chooser.value !== entry.extension_id) chooser.value = entry.extension_id;
        const entryLabel = displayExtensionName(entry);
        if (!entry.connected) {
          render('「' + entryLabel + '」当前未连接，无法在此勾选新权限；请先确认扩展已启用并重载，再点击「重新读取」。');
          grantsBody.scrollIntoView?.({behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start'});
        } else {
          const draft = local.get(entry.extension_id);
          const requested = new Set(entry.requested || []);
          if (draft && Array.isArray(item.missing_capabilities)) {
            for (const cap of item.missing_capabilities) {
              const canonCap = cap === 'media.image.generate' ? 'image.generate' : cap;
              if (requested.has(canonCap) && !draft.has(canonCap)) {
                draft.add(canonCap);
                checkedAdded += 1;
              }
            }
          }
          render(checkedAdded > 0
            ? '已定位至「' + entryLabel + '」并勾选缺失的 ' + checkedAdded + ' 项能力，点击「保存授权」立即生效。'
            : '已定位至「' + entryLabel + '」，请核对缺失能力并点击「保存授权」。');
          grantsBody.scrollIntoView?.({behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'start'});
        }
      } else {
        render('「' + labelText + '」暂未出现在当前窗口的可授权列表中，请先点击「重新读取」刷新授权列表。');
        reload?.scrollIntoView?.({behavior: prefersReducedMotion() ? 'auto' : 'smooth', block: 'center'});
        reload?.focus?.({preventScroll: true});
      }
      clearTimeout(pulseTimer);
      root.classList.remove('is-cep-focus-pulse');
      void root.offsetWidth;
      root.classList.add('is-cep-focus-pulse');
      pulseTimer = window.setTimeout(() => {
        if (!lifetime.signal.aborted) root.classList.remove('is-cep-focus-pulse');
      }, 1700);
    }

    function refreshDiagnostics(force = false) {
      if (lifetime.signal.aborted) return;
      const renderer = typeof window !== 'undefined' ? window.CompanionCepSlotRenderer : null;
      if (!renderer || typeof renderer.mountDiagnostics !== 'function') return;
      const productHosted = typeof window !== 'undefined'
        && typeof window.CompanionProduct?.request === 'function'
        && (typeof window.CompanionProduct?.hosted !== 'function' || window.CompanionProduct.hosted());
      const diagRequester = typeof diagnosticsApi === 'function'
        ? diagnosticsApi
        : (productHosted ? productDiagnosticsApi : null);
      if (!diagRequester) return;
      void renderer.mountDiagnostics(diagnosticsHost, {
        api: diagRequester,
        force,
        target: target || null,
        windowGrants: blocked ? null : snapshot,
        getWindowGrants: () => (blocked ? null : snapshot),
        onRefresh: target ? () => sync(false, { skipDiagnostics: true }) : null,
        onGrantAction: handleDiagnosticGrant,
      });
    }

    activeController = {
      focusPending: triggerFocusPending,
      focusExtension: triggerFocusExtension,
    };

    on(chooser, 'change', () => render());
    on(reload, 'click', () => {
      if (target) void sync(false, { forceDiagnostics: true });
      else refreshDiagnostics(true);
    });
    on(recommend, 'click', () => {
      if (!current() || recommend.disabled) return;
      const entry = snapshot?.extensions.find(row => row.extension_id === chooser.value);
      if (!entry) return;
      const draft = local.get(chooser.value);
      const recommended = recommendedFor(entry);
      if (!draft || !recommended.length) return;
      for (const cap of recommended) draft.add(cap);
      render('已勾选推荐的基础生活同频（' + recommended.length + ' 项），点击「保存授权」立即生效。');
    });
    on(save, 'click', () => sync(true));
    on(reset, 'click', () => {
      const entry = snapshot?.extensions.find(row => row.extension_id === chooser.value);
      if (entry && current()) { local.set(chooser.value, new Set(entry.granted)); render(); }
    });
    on(revoke, 'click', () => {
      if (!current() || revoke.disabled) return;
      local.set(chooser.value, new Set());
      render('保存后，这个扩展将无法再访问此窗口。');
    });
    on(window, 'companion:cep-services-updated', event => {
      if (lifetime.signal.aborted) return;
      const incoming = event?.detail?.services;
      if (Array.isArray(incoming)) {
        servicesList = normalizeServicesList(incoming);
        renderServices();
      }
    });
    on(window, 'companion:scope-changed', () => {
      if (!current()) {
        clearTimeout(pulseTimer);
        lifetime.abort();
        if (active === lifetime) {
          active = null;
          activeController = null;
        }
        root.replaceChildren();
      }
    });
    lifetime.signal.addEventListener('abort', () => {
      clearTimeout(pulseTimer);
      window.CompanionCepSlotRenderer?.unmountDiagnostics?.(diagnosticsHost);
    }, {once: true});
    render();
    renderServices();
    if (!target && pendingFocusScroll) {
      pendingFocusScroll = false;
      applyFocusVisual(true);
    }
    refreshDiagnostics(false);
    if (target) return sync();
  }

  window.CompanionCepAuthorization = Object.freeze({
    mount,
    unmount,
    searchEntries,
    DEFAULT_RECOMMENDED_CAPABILITIES,
    summarizePermissions,
    readPendingBadge,
    focusPending,
    focusExtension,
  });
  window.CompanionSearchRegistry?.register?.('module.cepAuthorization', searchEntries);
})();
