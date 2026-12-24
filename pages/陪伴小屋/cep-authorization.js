/* Private-window extension permissions. No profile or credential is stored in the browser. */
(() => {
  'use strict';

  const DEFAULT_RECOMMENDED_CAPABILITIES = Object.freeze([
    'role_identity.read',
    'role_context.read',
    'external_state.write',
    'room_state.sync',
  ]);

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

  function displayExtensionName(entry) {
    if (entry && typeof entry === 'object') {
      const name = typeof entry.display_name === 'string' ? entry.display_name.trim() : '';
      if (name) return name;
      return String(entry.extension_id || '');
    }
    return String(entry || '');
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
    const pendingExtensions = connected.filter(row => {
      if (typeof row.needs_review === 'boolean') return row.needs_review;
      return !(Array.isArray(row.granted) && row.granted.length);
    });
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
      label: needsAttention ? (pendingCount === 1 ? '1 个扩展待确认' : pendingCount + ' 个扩展待确认') : '',
    };
  }

  function searchEntries() {
    return permissions.map(([field, label, help, aliases]) => ({
      group: 'cep', groupTitle: '外部插件授权', section: 'permissions', sectionTitle: '当前私聊窗口',
      field, path: 'cep.' + field, label, help, aliases: [...aliases, field],
      location: {
        next: 'manage', tab: 'action', root: rootSelector,
        selector: '[data-cep-permission="' + field + '"]', scopeRequirement: 'private',
      },
    }));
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

  function unmount() {
    active?.abort();
    active = null;
  }

  function mount(root, {api, getTarget}) {
    unmount();
    const lifetime = new AbortController();
    active = lifetime;
    const target = selection(getTarget);
    const scope = JSON.stringify(target);
    const local = new Map();
    let pending = false;
    let snapshot = null;
    let blocked = false;
    let operation = 0;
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
    const label = make(toolbar, 'label', 'cep-plugin', '选择扩展');
    const chooser = make(label, 'select');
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
    const controls = new Map();
    const groupMeta = new Map();
    for (const group of groups) {
      const section = make(root, 'section', 'cep-section cep-section--' + group.id);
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
        const item = make(rows, 'button', 'cep-control');
        item.type = 'button';
        item.dataset.cepPermission = field;
        item.dataset.searchKey = 'cep.' + field;
        item.setAttribute('role', 'switch');
        item.setAttribute('aria-label', name);
        const body = make(item, 'span', 'cep-detail');
        make(body, 'strong', '', name);
        const info = make(body, 'span', '', help);
        info.id = 'cep-help-' + field.replaceAll('.', '-');
        item.setAttribute('aria-describedby', info.id + ' ' + status.id);
        const mark = make(item, 'span', 'cep-switch');
        mark.setAttribute('aria-hidden', 'true');
        const prerequisite = make(body, 'span', 'cep-prerequisite');
        prerequisite.setAttribute('aria-hidden', 'true');
        controls.set(field, {item, info, help, prerequisite});
        on(item, 'click', () => {
          if (!current() || item.getAttribute('aria-disabled') === 'true') return;
          const draft = local.get(chooser.value);
          if (!draft) return;
          if (draft.has(field)) draft.delete(field);
          else draft.add(field);
          render();
        });
      }
    }
    const footer = make(root, 'div', 'cep-footer');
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

    function install(data, selected, written) {
      if (!data?.context_key || !Array.isArray(data.extensions)) throw new Error('permissions unavailable');
      const previous = snapshot;
      snapshot = data;
      chooser.replaceChildren();
      chooser.add(new Option(data.extensions.length ? '请选择扩展' : '尚无可用扩展', ''));
      for (const entry of data.extensions) {
        const name = displayExtensionName(entry);
        chooser.add(new Option(name + (entry.connected ? '' : '（已断开）'), entry.extension_id));
        const saved = previous?.extensions.find(row => row.extension_id === entry.extension_id);
        if (!written || selected === entry.extension_id || saved?.edit_token !== entry.edit_token) {
          local.set(entry.extension_id, new Set(entry.granted));
        }
      }
      if (selected && data.extensions.some(row => row.extension_id === selected)) {
        chooser.value = selected;
      } else if (data.extensions.length === 1) {
        chooser.value = data.extensions[0].extension_id;
      } else {
        const connected = data.extensions.filter(row => row.connected);
        if (connected.length === 1) chooser.value = connected[0].extension_id;
      }
      if (Array.isArray(data.services)) {
        servicesList = normalizeServicesList(data.services);
        renderServices();
      }
      emitPermissionsSummary(data);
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
      recommend.disabled = unavailable || !entry?.connected || !missingRecommended.length;
      const needsReview = Boolean(entry?.connected && !granted.size && entry?.needs_review !== false);
      save.textContent = needsReview && !draft.size ? '暂不授权' : '保存授权';
      save.disabled = unavailable || (!needsReview && !dirty.length) || [...draft].some(key => !requested.has(key));
      reset.disabled = unavailable || !dirty.length;
      revoke.disabled = unavailable || !draft.size;

      total.classList.toggle('is-warn', needsReview);
      total.textContent = !entry ? '当前私聊窗口'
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
      status.textContent = message || (!target ? '请先在小屋顶部选择具体的私聊窗口和角色。'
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

      for (const [field, {item, info, help, prerequisite}] of controls) {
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

    async function sync(write = false) {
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
        install(data, selected, write);
        blocked = false;
        pending = false;
        render(write ? '授权已保存，已通知扩展。' : '');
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
      }
    }

    on(chooser, 'change', () => render());
    on(reload, 'click', () => sync());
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
        lifetime.abort();
        root.replaceChildren();
      }
    });
    render();
    renderServices();
    if (target) return sync();
  }

  window.CompanionCepAuthorization = Object.freeze({
    mount,
    unmount,
    searchEntries,
    DEFAULT_RECOMMENDED_CAPABILITIES,
    summarizePermissions,
    readPendingBadge,
  });
  window.CompanionSearchRegistry?.register?.('module.cepAuthorization', searchEntries);
})();
