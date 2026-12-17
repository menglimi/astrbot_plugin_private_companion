/* Private-window extension permissions. No profile or credential is stored in the browser. */
(() => {
  'use strict';

  const DEFAULT_RECOMMENDED_CAPABILITIES = Object.freeze([
    'role_identity.read',
    'role_context.read',
    'external_state.write',
    'room_state.sync',
    'device_context.read',
  ]);

  const groups = [
    {
      id: 'basic',
      title: '基础生活同频',
      badge: '5 项推荐',
      tone: 'ok',
      description: '单私聊主窗口首次连接可自动开启，让地图与小屋共享同一份头像、日程、天气、足迹、房间与手机定位。',
      items: [
        ['role_identity.read', '角色公开资料与头像', '同步角色展示名与公开头像，不读取人设原文。', ['公开身份', '角色头像', '读取角色公开资料']],
        ['role_context.read', '生活、日程与实况天气', '共享今日日程、睡眠状态、实况天气与生活近况。', ['角色快照', '生活状态', '读取生活和日程', '日程同步', '天气同步']],
        ['external_state.write', '同步地图位置足迹', '把当前位置和场景写入这个窗口，过期后自动停止使用。', ['位置写入', '场景状态', '更新地图位置']],
        ['room_state.sync', '双向同步室内房间', '在小屋和扩展之间同步室内布局、家具和房间风格。', ['房间联动', '双向同步房间']],
        ['device_context.read', '读取手机定位与设备近况', '读取此窗口已共享的手机实时位置与设备在场状态。', ['设备上下文', '手机定位', '读取手机近况']],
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
      title: '高敏外发与付费',
      badge: '需手动确认',
      tone: 'risk',
      description: '涉及向真实私聊发消息、调用生图计费或读取生成原图，始终默认关闭，仅由你显式勾选开启。',
      items: [
        ['scene_chat.deliver', '把随聊发到真实私聊', '需同时开启「回应地图随聊」。只有你主动选择同步时才发送。', ['同步到 QQ', '把随聊发到私聊']],
        ['image.generate', '委托小屋生图（可能计费）', '允许调用小屋的图片服务，可能产生费用。取回成图还需允许读取生成作品原图。', ['受管图片', '场景绘图', '委托小屋生图']],
        ['artifacts.read', '读取生成作品原图', '允许获取此窗口已完成的生成图片，包括原图文件。', ['作品清单', '制品读取', '读取生成作品']],
      ],
    },
  ];

  const permissions = groups.flatMap(group => group.items);
  const rootSelector = '#cepAuthorizationWorkspace';
  const path = 'integration/permissions';
  const extensionNames = {
    astrbot_plugin_map_companion: '陪伴地图',
  };
  let active = null;

  function displayExtensionName(extensionId) {
    return extensionNames[extensionId] || extensionId;
  }

  function recommendedFor(entry) {
    const requested = new Set(entry?.requested || []);
    const base = Array.isArray(entry?.recommended) && entry.recommended.length
      ? entry.recommended
      : DEFAULT_RECOMMENDED_CAPABILITIES;
    return base.filter(cap => requested.has(cap));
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
    const autoGrantedCount = extensions.filter(row => Boolean(row?.auto_granted)).length;
    const needsAttention = pendingCount > 0;
    return {
      connectedCount: connected.length,
      grantedCount,
      pendingCount,
      autoGrantedCount,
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

    function install(data, selected, written) {
      if (!data?.context_key || !Array.isArray(data.extensions)) throw new Error('permissions unavailable');
      const previous = snapshot;
      snapshot = data;
      chooser.replaceChildren();
      chooser.add(new Option(data.extensions.length ? '请选择扩展' : '尚无可用扩展', ''));
      for (const entry of data.extensions) {
        const name = displayExtensionName(entry.extension_id);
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
      save.disabled = unavailable || !dirty.length || [...draft].some(key => !requested.has(key));
      reset.disabled = unavailable || !dirty.length;
      revoke.disabled = unavailable || !draft.size;

      const needsReview = Boolean(entry?.connected && !granted.size && entry?.needs_review !== false);
      const isAuto = Boolean(entry?.auto_granted && granted.size);
      total.classList.toggle('is-auto', isAuto);
      total.classList.toggle('is-warn', !isAuto && needsReview);
      total.textContent = !entry ? '当前私聊窗口'
        : isAuto ? '已自动同频 · ' + granted.size + ' 项'
        : needsReview ? '待确认联动'
        : granted.size ? '已授权 ' + granted.size + ' 项'
        : '未开启授权';

      changes.textContent = dirty.length ? '已改动 ' + dirty.length + ' 项，尚未保存' : '';

      let tone = 'neutral';
      if (!message) {
        if (entry?.auto_granted && !dirty.length) tone = 'ok';
        else if (entry?.previous_window || needsReview || (entry && !entry.connected)) tone = 'warn';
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
        : entry.auto_granted && !dirty.length ? '已为当前唯一私聊主窗口自动启用基础生活同频（含头像、日程天气、地图足迹、房间与手机定位），随时可自由关闭或补充更多能力。'
        : needsReview && !dirty.length ? '该扩展尚未开启联动。点击上方「勾选推荐同频」可一键勾选 5 项基础生活同频，保存后立即热同步。'
        : '只有这个扩展申请的项目可以开启；高敏外发与生图始终需你手动确认。');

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
        render(write ? '授权已保存，已通知扩展立即同步。' : '');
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
    on(window, 'companion:scope-changed', () => {
      if (!current()) {
        lifetime.abort();
        root.replaceChildren();
      }
    });
    render();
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
