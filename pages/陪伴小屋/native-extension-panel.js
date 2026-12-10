/* Settings and lifecycle for capability services owned by the V2 plugin. */
"use strict";
window.CompanionNativeExtensionPanel = (() => {
  const names = {reality:"现实触及", together:"一起房间", game:"游戏棋桌", live:"直播与表演", bili:"B站"};
  const descriptions = {
    reality:"连接手机、摄像头和家居设备；在当前会话中按授权使用。",
    together:"配置实时房间、语音、一起看和一起阅读。",
    game:"管理聊天内游戏、网页房间与棋类引擎。",
    live:"连接 VTube Studio、直播间、OBS 和字幕，调整角色的表演。",
    bili:"搜索、看视频、评价与写操作开关；凭据、画面分析与日程刷视频。",
  };
  /* mobile config groups */
  const MOBILE_SETTING_GROUPS = [
    {id:"gateway", title:"网关与访问", summary:"监听地址、端口、外部地址", keys:["enabled","host","port","public_base_url"]},
    {id:"pairing", title:"配对与身份", summary:"配对令牌、绑定用户与会话有效期", keys:["pairing_token","allowed_user_id","session_ttl_hours"]},
    {id:"location", title:"位置与地图", summary:"位置有效期、高德逆地理编码与请求参数", keys:["location_ttl_seconds","allow_prompt_coordinates","amap_reverse_geocode_enabled","amap_api_key","amap_cache_ttl_seconds","amap_request_timeout_seconds"]},
    {id:"activity", title:"身体数据与活动摘要", summary:"健康数据、前台活动上报与缓存时效", keys:["telemetry_enabled","telemetry_ttl_seconds","activity_enabled","activity_ttl_seconds"]},
    {id:"rooms", title:"房间与屏幕", summary:"统一房间代理与屏幕共享状态", keys:["proxy_rooms","screen_upload_enabled"]},
  ];
  function mobileSettingGroups(field) {
    const entries = Object.entries(field?.items || {});
    const used = new Set();
    const groups = MOBILE_SETTING_GROUPS.map(group => {
      const fields = entries.filter(([key]) => group.keys.includes(key));
      fields.forEach(([key]) => used.add(key));
      return {...group, fields};
    }).filter(group => group.fields.length);
    const rest = entries.filter(([key]) => !used.has(key));
    if (rest.length) groups.push({id:"more", title:"更多设置", summary:"其他手机连接选项", fields:rest});
    return groups;
  }
  const sessions = new Map(), operations = new Map();
  /* 从外面跳到「现实触及」时，先把「本机语音与叫醒」展开再滚动过去；
     只用于一次性定位，不改变面板自己的展开状态。 */
  let audioFocusPending = false;
  let pendingFieldFocus = null;
  const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const clone = value => value === undefined ? undefined : JSON.parse(JSON.stringify(value));
  const secret = name => /token|secret|password|cookie|api_key|access_key|sessdata|auth_code/i.test(name);
  const keyOf = path => JSON.stringify(path);
  const at = (value, path) => path.reduce((item, key) => item?.[key], value);
  /* settings-schema.json 用 condition 描述字段可见性，形如
     {"enabled": true} 或 {"enabled": true, "amap_reverse_geocode_enabled": true}。
     只用到了「同级字段严格等于期望值」这一种结构，所以这里按 AND 求值；
     没有 condition 或值缺失时，前者视为可见、后者视为不满足。 */
  function conditionMet(condition, values) {
    if (condition == null) return true;
    if (typeof condition !== "object" || Array.isArray(condition)) return false;
    return Object.entries(condition).every(([key, expected]) => values?.[key] === expected);
  }
  function put(value, path, item) {
    let target = value;
    path.forEach((key, index) => {
      if (index === path.length - 1) target[key] = item;
      else target = target[key] ??= typeof path[index + 1] === "number" ? [] : {};
    });
  }
  function merge(base, updates) {
    for (const [key, value] of Object.entries(updates)) {
      if (value && typeof value === "object" && !Array.isArray(value)) base[key] = merge(base[key] || {}, value);
      else base[key] = clone(value);
    }
    return base;
  }
  function defaults(schema) {
    return Object.fromEntries(Object.entries(schema).map(([key, field]) => [key,
      field.type === "object" ? defaults(field.items || {}) : clone(field.default ??
        ({bool:false, int:0, float:0, list:[], template_list:[]}[field.type] ?? ""))]));
  }
  function label(field, key) { return field.description || field.title || key; }
  function groupsFor(name, schema) {
    const groups = new Map();
    const liveGroup = key => {
      if (/^subtitle_/.test(key)) return ["subtitle", "字幕与显示"];
      if (/^mouth_/.test(key)) return ["mouth", "语音嘴型"];
      if (/^soullink_/.test(key)) return ["soullink", "实时表演"];
      if (/^(autonomous_l2d|l2d_)/.test(key)) return ["l2d", "Live2D 表情"];
      if (/^twitch_/.test(key)) return ["twitch", "Twitch 直播"];
      if (/^(obs_|l2dstudio_)/.test(key)) return ["obs", "OBS 与推流"];
      if (/^(private_companion_|live_memory_)/.test(key)) return ["memory", "关系与直播记忆"];
      if (/^(bilibili_|bili_live_|laplace_|part_id$|area_id$)/.test(key)) return ["bilibili", "B站直播"];
      return ["connection", "连接与基本设置"];
    };
    /* bili 的 67 个键全是扁平标量，按 key 归组——分组口径对齐原 B站 插件的
       分组页（账号 / 模型 / 回复 / 主动 / 私信 / 安全），顺序也照它。
       注意 `enabled` 必须精确匹配：写成 /^enabled/ 会把 enabled_write_actions
       也吞进账号组。
       兜底归「主动与日常」：那一组吃下刷视频、番剧、动态、调度这些日常行为，
       是数量最多的一组，也是最该放在后面的。 */
    const biliGroup = key => {
      if (/^(enabled|sessdata|bili_jct|refresh_token|dede_user_id|auto_install_tools)$/.test(key))
        return ["account", "基础与账号"];
      if (/^(enable_visual$|video_vision_|enable_watch_pace$)/.test(key))
        return ["vision", "模型与能力"];
      if (/^(enabled_write_actions|write_limit_|write_risk_)/.test(key))
        return ["security", "安全与写操作"];
      if (/^(private_|watch_shared_links$|shared_link_daily_limit$|watch_in_groups$|group_shared_link_daily_limit$|group_local_file_daily_limit$)/.test(key))
        return ["private", "私信与分享"];
      if (/^(reply_|auto_interact_|recommend_owner_|auto_comment_|watch_prefilter_)/.test(key))
        return ["reply", "回复与互动"];
      return ["proactive", "主动与日常"];
    };
    for (const [key, field] of Object.entries(schema)) {
      const [id, title] = field.type === "object" ? [key, label(field, key)]
        : name === "live" ? liveGroup(key) : name === "bili" ? biliGroup(key) : ["general", "基本设置"];
      if (!groups.has(id)) groups.set(id, {id, title, fields:[], hint:field.type === "object" ? field.hint : ""});
      groups.get(id).fields.push([key, field]);
    }
    if (name === "game" && groups.has("native_v2")) {
      const native = groups.get("native_v2");
      groups.delete("native_v2");
      return [native, ...groups.values()];
    }
    if (name === "live" && groups.has("connection")) {
      const connection = groups.get("connection");
      groups.delete("connection");
      return [connection, ...groups.values()];
    }
    if (name === "bili") {
      /* Map 的插入顺序跟着 schema 走，直接展示会变成「账号、主动、模型…」乱序。
         按固定顺序排：账号在前（首次配置先填凭据），写操作放最后（改坏代价最高）。 */
      const order = ["account", "vision", "reply", "proactive", "private", "security"];
      return [...groups.values()].sort((a, b) => {
        const ai = order.indexOf(a.id), bi = order.indexOf(b.id);
        return (ai < 0 ? order.length : ai) - (bi < 0 ? order.length : bi);
      });
    }
    return [...groups.values()];
  }
  function errorText(error) {
    const messages = {
      native_settings_revision_conflict:"设置已在其他窗口更新。请重新读取后再保存。",
      native_settings_conflict:"设置已在其他窗口更新。请重新读取后再保存。",
      native_settings_apply_failed:"设置已保存，功能重启失败。请检查连接设置并重新读取状态。",
      native_settings_unavailable:"此模块尚未加载，请确认 V2 已启用后重新读取。",
      capability_revision_conflict:"模块状态已经变化，请重新读取后再操作。",
    };
    return messages[error?.code] || window.CompanionProduct?.errorLabel?.(error?.code)
      || "操作没有完成，请重新读取状态后再试。";
  }
  function runtimeCopy(record, extension) {
    if (extension?.desired_state === "paused") return ["已暂停", "idle"];
    if (extension?.desired_state === "discarded" || extension?.assembled === false) return ["未装配", "idle"];
    const state = record?.runtime?.state;
    return ({running:["运行中", "ready"], starting:["正在启动", "pending"],
      inactive:["未运行", "idle"], failed:["启动失败", "error"]})[state]
      || [extension?.runtime_ready === true ? "已就绪" : "状态待读取", "idle"];
  }
  function validRecord(record) {
    return record && typeof record.settings === "object" && record.settings !== null
      && typeof record.schema === "object" && record.schema !== null && typeof record.revision === "string";
  }
  class Panel {
    constructor(root, name, options) {
      this.root = root; this.name = name; this.options = options;
      this.alive = true; this.ticket = 0; this.busy = false; this.dirty = false;
      this.mobileTokenNotice = "";
      this.mobileOpen = new Set(["gateway", "pairing"]);
      this.group = ""; this.query = ""; this.record = null; this.fields = [];
      this.composing = false; this.searchTimer = null; this.preparedSearch = null;
      /* 只挂一组时（手机连接页复用现实触及的 mobile 分组），不显示分组栏，
         否则同一份设置会出现两条导航。 */
      this.onlyGroup = typeof options?.onlyGroup === "string" ? options.onlyGroup : "";
      this.click = event => this.onClick(event);
      this.input = event => this.onInput(event);
      this.keydown = event => this.onKeydown(event);
      this.compositionStart = event => {
        if (event.target?.hasAttribute?.("data-native-search")) this.composing = true;
      };
      this.compositionEnd = event => {
        if (!event.target?.hasAttribute?.("data-native-search")) return;
        this.composing = false;
        this.query = event.target.value;
        this.flushSearchFilter();
      };
      this.toggle = event => {
        const section = event.target.closest?.("[data-mobile-config-section]");
        if (!section) return;
        if (section.open) this.mobileOpen.add(section.dataset.mobileConfigSection);
        else this.mobileOpen.delete(section.dataset.mobileConfigSection);
      };
      this.submit = event => { event.preventDefault(); this.save(); };
      root.addEventListener("click", this.click);
      root.addEventListener("input", this.input);
      root.addEventListener("change", this.input);
      root.addEventListener("keydown", this.keydown);
      root.addEventListener("compositionstart", this.compositionStart);
      root.addEventListener("compositionend", this.compositionEnd);
      root.addEventListener("toggle", this.toggle, true);
      root.addEventListener("submit", this.submit);
      this.load();
    }
    current(ticket = this.ticket) { return this.alive && this.root.isConnected !== false && this.ticket === ticket; }
    stop() {
      this.alive = false; this.ticket++;
      this.management?.stop();
      clearTimeout(this.statusTimer); this.statusTimer = null;
      clearTimeout(this.searchTimer); this.searchTimer = null;
      this.root.removeEventListener("click", this.click);
      this.root.removeEventListener("input", this.input);
      this.root.removeEventListener("change", this.input);
      this.root.removeEventListener("keydown", this.keydown);
      this.root.removeEventListener("compositionstart", this.compositionStart);
      this.root.removeEventListener("compositionend", this.compositionEnd);
      this.root.removeEventListener("toggle", this.toggle, true);
      this.root.removeEventListener("submit", this.submit);
    }
    async load() {
      if (this.busy) return;
      this.managementState = null;
      clearTimeout(this.statusTimer); this.statusTimer = null; this.statusReads = 0;
      const ticket = ++this.ticket;
      const title = this.onlyGroup === "mobile" ? "手机端连接" : names[this.name];
      this.root.innerHTML = `<div class="native-extension-empty" role="status"><span class="native-extension-loading"></span>正在读取${escape(title)}设置…</div>`;
      try {
        const result = await window.CompanionProduct.request("GET", "extensions");
        if (!this.current(ticket)) return;
        const record = result?.extensions?.[this.name];
        if (!validRecord(record)) throw {code:"native_settings_unavailable"};
        this.record = record; this.draft = clone(record.settings); this.dirty = false;
        this.render();
      } catch (error) {
        if (!this.current(ticket)) return;
        this.root.innerHTML = `<div class="native-extension-empty"><strong>暂时读取不到设置</strong><p role="status">${escape(errorText(error))}</p><button class="button small" type="button" data-native-reload>重新读取</button></div>`;
      }
    }
    field(key, field, value, path, parent, scope = this.draft) {
      /* condition 不满足的字段不渲染：值仍留在 draft 里（collect 从 draft 复制），
         用户为「暂时关掉开关」而填过的令牌、地址不会被保存时清空。 */
      if (!conditionMet(field.condition, scope)) return "";
      const title = label(field, key), kind = field.type, hint = field.hint || "";
      if (kind === "object") return `<fieldset class="native-extension-nested"><legend>${escape(title)}</legend>${hint ? `<p class="native-extension-hint">${escape(hint)}</p>` : ""}${Object.entries(field.items || {}).map(([child, descriptor]) =>
        this.field(child, descriptor, value?.[child], [...path, child], parent, value)).join("")}</fieldset>`;
      if (kind === "template_list") {
        const templateNames = Object.keys(field.templates || {}), rows = Array.isArray(value) ? value : [];
        const templateSelector = templateNames.length > 1 ? `<select aria-label="新增条目类型" data-native-template-kind="${escape(keyOf(path))}">${templateNames.map(name => `<option value="${escape(name)}">${escape(field.templates[name].name || name)}</option>`).join("")}</select>` : "";
        return `<fieldset class="native-extension-templates" data-native-field-label="${escape(title)}"><legend>${escape(title)}</legend>${hint ? `<p class="native-extension-hint">${escape(hint)}</p>` : ""}<div data-native-template-list="${escape(keyOf(path))}">${rows.map((row, index) => {
          const templateName = field.templates?.[row.__template_key] ? row.__template_key : templateNames[0];
          const template = field.templates?.[templateName] || {items:{}};
          return `<section class="native-extension-template"><header><strong>${escape(row.name || template.name || "条目")} <span>${index + 1}</span></strong><button class="button small" type="button" data-native-remove="${escape(keyOf([...path, index]))}" aria-label="移除第 ${index + 1} 个${escape(title)}">移除</button></header>${Object.entries(template.items || {}).map(([child, descriptor]) =>
            this.field(child, descriptor, row[child] ?? descriptor.default, [...path, index, child], parent, row)).join("")}</section>`;
        }).join("") || `<p class="native-extension-hint">还没有条目，添加后即可逐项配置。</p>`}</div><div class="native-extension-template-actions">${templateSelector}<button class="button small" type="button" data-native-add="${escape(keyOf(path))}">添加${escape(title)}</button></div></fieldset>`;
      }
      const index = this.fields.length, id = `native-${this.name}-${this.instance}-${index}`;
      const isSecret = secret(key), resolved = value ?? clone(field.default);
      this.fields.push({path, field, key, parent, secret:isSecret, id, original:resolved});
      const attrs = `id="${id}" data-native-field="${index}" aria-describedby="${id}-hint"`;
      let control;
      if (kind === "bool") control = `<input type="checkbox" ${attrs} ${resolved === true ? "checked" : ""}><span class="native-extension-switch-track" aria-hidden="true"></span>`;
      else if (Array.isArray(field.options)) control = `<select ${attrs}>${field.options.map((option, i) => `<option value="${i}" ${option === resolved ? "selected" : ""}>${escape(field.labels?.[i] || option)}</option>`).join("")}</select>`;
      else if (kind === "list") control = `<textarea ${attrs} rows="3" spellcheck="false">${escape(Array.isArray(resolved) ? resolved.join("\n") : "")}</textarea>`;
      else if (kind === "text" && !isSecret) control = `<textarea ${attrs} rows="${String(resolved || "").length > 200 ? 5 : 3}">${escape(resolved || "")}</textarea>`;
      else if (["int", "float"].includes(kind)) {
        const bounds = field.slider || field;
        control = `<input type="number" ${attrs} value="${escape(resolved ?? "")}" step="${escape(bounds.step ?? (kind === "int" ? 1 : "any"))}"${Number.isFinite(bounds.min) ? ` min="${bounds.min}"` : ""}${Number.isFinite(bounds.max) ? ` max="${bounds.max}"` : ""}>`;
      } else control = `<input type="${isSecret ? "password" : "text"}" ${attrs} value="${isSecret ? "" : escape(resolved || "")}" ${isSecret ? `autocomplete="new-password" placeholder="${this.isConfigured(path, resolved) ? "已配置，留空保持不变" : "尚未配置"}"` : (field.placeholder ? `placeholder="${escape(field.placeholder)}"` : "")} spellcheck="false">`;
      const notes = [hint, kind === "list" ? "每行一项；清空可移除所有条目。" : "", isSecret ? "留空保留已有密钥，填写新值才会替换。" : ""].filter(Boolean).join(" ");
      return `<div class="native-extension-field ${kind === "bool" ? "is-switch" : ""}" data-native-field-label="${escape(title)}" data-field="${escape(path.join("."))}"><label for="${id}">${escape(title)}</label>${kind === "bool" ? `<label class="native-extension-switch" for="${id}" aria-label="${escape(title)}">${control}</label>` : control}<small id="${id}-hint">${escape(notes)}</small></div>`;
    }
    isConfigured(path, value) {
      return at(this.record.settings, [...path.slice(0, -1), path.at(-1) + "_configured"]) === true || Boolean(value);
    }
    render() {
      this.management?.stop();
      this.fields = []; this.preparedSearch = null; this.instance = ++instance;
      this.groups = groupsFor(this.name, this.record.schema);
      if (this.onlyGroup) this.groups = this.groups.filter(group => group.id === this.onlyGroup);
      else if (this.name === "reality") this.groups = this.groups.filter(group => group.id !== "mobile");
      if (!this.groups.some(group => group.id === this.group)) this.group = this.groups[0]?.id || "";
      const controls = this.groups.map(group => {
        const content = group.fields.map(([key, field]) => {
          if (field.type === "object" && !conditionMet(field.condition, this.draft)) return "";
          if (field.type === "object" && this.onlyGroup === "mobile" && group.id === "mobile") {
            return this.mobileConfiguration(key, field, this.draft[key], group.id);
          }
          return field.type === "object"
            ? Object.entries(field.items || {}).map(([child, descriptor]) => this.field(child, descriptor, this.draft[key]?.[child], [key, child], group.id, this.draft[key])).join("")
            : this.field(key, field, this.draft[key], [key], group.id);
        }).join("");
        return `<section class="native-extension-group" data-native-group-panel="${escape(group.id)}" ${group.id !== this.group ? "hidden" : ""}><h3>${escape(group.title)}</h3>${group.hint ? `<p class="native-extension-hint">${escape(group.hint)}</p>` : ""}${content}</section>`;
      }).join("");
      const mobileOnly = this.onlyGroup === "mobile";
      const mobile = mobileOnly ? this.mobileConnectionMarkup() : null;
      const focusAudio = this.name === "reality" && !mobileOnly && audioFocusPending;
      if (focusAudio) audioFocusPending = false;
      if (focusAudio) this.managementState = {...(this.managementState || {}), audioOpen:true};
      const heading = mobileOnly ? ""
        : `<header class="native-extension-head"><div><span class="native-extension-kicker">V2 内置能力</span><h3>${escape(names[this.name])}</h3><p>${escape(descriptions[this.name])}</p></div><div data-native-runtime></div></header><div class="native-extension-lifecycle" data-native-lifecycle></div>`;
      const mobileLink = this.name === "reality" && !mobileOnly && this.record.schema.mobile
        ? '<button class="button small native-extension-device-link" type="button" data-go="manage" data-manage="mobile"><i data-lucide="link-2" aria-hidden="true"></i>手机端连接</button>' : "";
      const management = !mobileOnly && ["reality", "live", "game", "bili"].includes(this.name)
        ? '<div data-native-management></div>' : "";
      const searchLabel = mobileOnly ? "查找手机端连接设置项" : `查找${names[this.name]}设置项`;
      const search = mobileOnly
        ? `<label class="native-extension-search is-mobile-search"><i data-lucide="search" aria-hidden="true"></i><input type="search" placeholder="查找设置项" aria-label="${escape(searchLabel)}" data-native-search value="${escape(this.query)}"><button type="button" class="mobile-search-clear" data-mobile-search-clear aria-label="清空搜索" ${this.query ? "" : "hidden"}><i data-lucide="x" aria-hidden="true"></i></button></label>`
        : `<label class="native-extension-search"><input type="search" placeholder="查找设置项" aria-label="${escape(searchLabel)}" data-native-search value="${escape(this.query)}"></label>`;
      const navigation = this.onlyGroup ? "" : `<nav class="native-extension-nav" aria-label="${escape(names[this.name])}设置分组">${this.groups.map(group => `<button type="button" data-native-group="${escape(group.id)}" aria-pressed="${group.id === this.group}">${escape(group.title)}</button>`).join("")}</nav>`;
      this.root.innerHTML = `<div class="native-extension-panel${mobileOnly ? " is-mobile-connection" : ""}">
        ${mobile?.overview || ""}${heading}${mobileLink}${management}
        <form data-native-form>
          ${mobileOnly ? `<header class="mobile-config-heading"><div class="mobile-config-heading-copy"><h3>连接设置</h3></div>${search}</header>` : search}
          <div class="native-extension-workspace${this.onlyGroup ? " is-single" : ""}">${navigation}<div class="native-extension-settings">${controls}<p class="native-extension-no-results" hidden>没有匹配的设置项，换个关键词试试。</p></div></div>
          <footer class="native-extension-savebar"><p role="status" aria-live="polite" data-native-notice></p><div><button class="button small" type="button" data-native-reload>重新读取</button><button class="button small primary" type="submit" data-native-save ${this.dirty ? "" : "disabled"}>保存并应用</button></div></footer>
        </form>${mobile?.reports || ""}</div>`;
      window.lucide?.createIcons({nodes:this.root.querySelectorAll("[data-lucide]")});
      const managementRoot = this.root.querySelector("[data-native-management]");
      this.management = managementRoot ? window.CompanionNativeExtensionManagement?.mount(managementRoot, {
        extensionId:this.name, record:this.record, instance:this.instance,
        onRead:record => { this.record.management = record.management; this.record.runtime = record.runtime; this.updateStatus(); },
        onRecord:record => this.receiveManagement(record),
        onBusy:value => { this.actionBusy = value; this.updateStatus(); this.updateDirty(); },
        getState:() => this.managementState,
        onState:state => { this.managementState = state; },
        onUseHotkey:hotkey => this.useHotkey(hotkey),
      }) : null;
      if (focusAudio && managementRoot) {
        const audio = managementRoot.querySelector("[data-native-audio-details]");
        if (audio) {
          audio.open = true;
          setTimeout(() => audio.scrollIntoView?.({block:"center"}), 0);
        }
      }
      this.filter(); this.setBusy(this.busy);
      if (pendingFieldFocus && pendingFieldFocus.extensionId === this.name) {
        const expectedGroup = pendingFieldFocus.onlyGroup || "";
        const actualGroup = this.onlyGroup || "";
        if (expectedGroup === actualGroup) {
          const targetField = pendingFieldFocus.fieldPath;
          pendingFieldFocus = null;
          this.applyFieldFocus(targetField);
        }
      }
    }
    resolveConditionalParent(fieldPath) {
      const schema = this.record?.schema;
      if (!schema || typeof schema !== "object" || !fieldPath) return null;
      const parts = String(fieldPath).split(".").filter(Boolean);
      if (!parts.length) return null;
      let schemaCursor = schema;
      let valueCursor = this.draft || this.record?.settings || {};
      const prefix = [];
      let firstBlocker = null;
      let targetNode = null;
      for (let i = 0; i < parts.length; i += 1) {
        const part = parts[i];
        const node = schemaCursor?.[part];
        if (!node || typeof node !== "object") break;
        if (i === parts.length - 1) targetNode = node;
        if (!firstBlocker && node.condition && !conditionMet(node.condition, valueCursor)) {
          for (const [condKey, expected] of Object.entries(node.condition)) {
            if (valueCursor?.[condKey] !== expected) {
              const condNode = schemaCursor?.[condKey];
              firstBlocker = {
                parentPath: [...prefix, condKey].join("."),
                parentLabel: condNode ? label(condNode, condKey) : condKey,
                expected,
              };
              break;
            }
          }
        }
        if (node.type === "object" && node.items && typeof node.items === "object") {
          prefix.push(part);
          schemaCursor = node.items;
          valueCursor = valueCursor?.[part] || {};
        } else {
          break;
        }
      }
      if (!firstBlocker) return null;
      const leafKey = parts[parts.length - 1];
      return {
        ...firstBlocker,
        targetLabel: targetNode ? label(targetNode, leafKey) : leafKey,
      };
    }
    focusRowElement(row) {
      if (!row || !this.root) return false;
      const groupPanel = row.closest?.("[data-native-group-panel]");
      if (groupPanel?.dataset?.nativeGroupPanel) {
        this.group = groupPanel.dataset.nativeGroupPanel;
        this.root.querySelectorAll("[data-native-group]").forEach(btn => {
          btn.setAttribute("aria-pressed", String(btn.dataset.nativeGroup === this.group));
        });
        this.root.querySelectorAll("[data-native-group-panel]").forEach(panel => {
          panel.hidden = panel.dataset.nativeGroupPanel !== this.group;
        });
      }
      for (let parent = row.parentElement; parent; parent = parent.parentElement) {
        if (parent.tagName === "DETAILS") {
          parent.open = true;
          if (parent.dataset?.mobileConfigSection) this.mobileOpen.add(parent.dataset.mobileConfigSection);
        }
      }
      row.hidden = false;
      const focusable = row.querySelector?.("input, select, textarea, button");
      const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
        || ["low", "off"].includes(document.documentElement?.dataset?.motion);
      const timer = setTimeout(() => {
        row.scrollIntoView?.({behavior: reduced ? "instant" : "smooth", block: "center"});
        focusable?.focus?.({preventScroll: true});
        window.CompanionSearchHighlight?.(row);
      }, 40);
      timer?.unref?.();
      return true;
    }
    applyFieldFocus(fieldPath) {
      if (!fieldPath || !this.root) return false;
      if (this.query) {
        clearTimeout(this.searchTimer);
        this.searchTimer = null;
        this.query = "";
        const searchInput = this.root.querySelector("[data-native-search]");
        if (searchInput) searchInput.value = "";
        this.filter();
      }
      const queryRow = pathStr => {
        const safe = globalThis.CSS?.escape?.(pathStr) || String(pathStr).replace(/["\\]/g, "\\$&");
        return this.root.querySelector(`[data-field="${safe}"]`);
      };
      const row = queryRow(fieldPath);
      if (row) return this.focusRowElement(row);
      /* 条件字段在父开关关闭时未渲染：回溯条件链，定位到依赖开关并给出明确引导提示。 */
      let cursor = fieldPath;
      let targetLabel = "";
      let blocker = null;
      for (let depth = 0; depth < 6; depth += 1) {
        const resolved = this.resolveConditionalParent(cursor);
        if (!resolved?.parentPath || resolved.parentPath === cursor) break;
        if (!targetLabel) targetLabel = resolved.targetLabel;
        blocker = resolved;
        const parentRow = queryRow(resolved.parentPath);
        if (parentRow) {
          this.focusRowElement(parentRow);
          const hint = `请先开启「${resolved.parentLabel}」后即可编辑「${targetLabel || fieldPath}」。`;
          this.notice(hint);
          window.CompanionToast?.(hint);
          return true;
        }
        cursor = resolved.parentPath;
      }
      if (blocker) {
        const hint = `请先开启「${blocker.parentLabel}」后即可编辑「${targetLabel || fieldPath}」。`;
        this.notice(hint);
        window.CompanionToast?.(hint);
        return true;
      }
      return false;
    }
    mobileConfiguration(key, field, value, parent) {
      const groups = mobileSettingGroups(field);
      return `<div class="mobile-config-sections">${groups.map(group => {
        const open = this.mobileOpen.has(group.id);
        const rendered = group.fields.map(([child, descriptor]) =>
          this.field(child, descriptor, value?.[child], [key, child], parent, value)).filter(Boolean);
        /* 整组字段都被 condition 隐藏时连折叠壳一起收起来，免得留下空分组。 */
        if (!rendered.length) return "";
        return `<details class="mobile-config-section" data-mobile-config-section="${escape(group.id)}" ${open ? "open" : ""}>`
          + `<summary><span class="mobile-config-summary-copy"><strong>${escape(group.title)}</strong><small>${escape(group.summary)}</small></span>`
          + `<span class="mobile-config-summary-meta"><span class="mobile-config-count">${rendered.length} 项</span><span class="mobile-config-chevron" aria-hidden="true"></span></span></summary>`
          + `<div class="mobile-config-section-body">${rendered.join("")}</div></details>`;
      }).join("")}</div>`;
    }
    mobileConnectionMarkup() {
      const mobile = this.record?.settings?.mobile || {};
      const runtimeMobile = this.record?.management?.configuration?.mobile || {};
      const statusMobile = {...mobile, ...runtimeMobile};
      const allowedUser = String(runtimeMobile.allowed_user_id || mobile.allowed_user_id || "").trim();
      const coreUser = String(runtimeMobile.core_user_id || "").trim();
      const coreTarget = Boolean(allowedUser && coreUser && allowedUser === coreUser);
      const observation = (this.record?.management?.mobile_observations || [])
        .find(row => String(row?.user_id || "") === allowedUser) || {};
      const connections = Array.isArray(observation.connections) ? observation.connections : [];
      const latestConnection = [...connections].sort((a, b) => Number(b?.last_seen_at || 0) - Number(a?.last_seen_at || 0))[0];
      const formatTime = value => {
        const timestamp = Number(value);
        if (!Number.isFinite(timestamp) || timestamp <= 0) return "尚无记录";
        try { return new Intl.DateTimeFormat("zh-CN", {month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit"}).format(new Date(timestamp * 1000)); }
        catch (_) { return "时间不可用"; }
      };
      const host = String(statusMobile.host || "").trim();
      const port = Number(statusMobile.port || 6322);
      const configured = statusMobile.pairing_token_configured === true;
      const running = statusMobile.running === true;
      const bound = Number(statusMobile.bound_port || port);
      const activeSessions = Math.max(0, Number(statusMobile.active_sessions) || 0);
      const address = String(statusMobile.public_base_url || "").trim() || (host && host !== "0.0.0.0" ? `http://${host}:${bound}` : "填写电脑内网或组网地址");
      const state = !statusMobile.enabled ? ["未启用", "idle"] : !configured ? ["缺少配对令牌", "error"]
        : !running ? ["等待启动", "pending"]
        : latestConnection ? [latestConnection.online ? "手机已配对" : "手机已配对 · 暂无心跳", latestConnection.online ? "ready" : "pending"]
        : activeSessions ? ["会话未匹配当前对象", "error"] : ["等待手机配对", "pending"];
      const issued = this.mobileTokenNotice && typeof this.mobileTokenNotice === "object" ? this.mobileTokenNotice : null;
      const notice = issued ? (issued.running ? "网关已启动。请复制令牌，在手机端完成配对。" : "令牌已保存，网关启动失败。请检查端口占用和模块状态。")
        : !configured ? "生成令牌会同时启用手机网关。"
          : !running ? "网关尚未运行。"
            : latestConnection ? "已生成配对令牌。轮换后，已配对的手机需要重新连接。"
              : activeSessions ? "存在活动会话，请核对手机与插件使用的私聊账号。"
                : "等待手机配对。健康检查成功只代表网关在线。";
      const token = issued?.token ? `<div class="mobile-pairing-token"><input type="text" readonly aria-label="本次生成的手机配对令牌" value="${escape(issued.token)}"><button class="button small" type="button" data-mobile-copy-token><i data-lucide="copy" aria-hidden="true"></i>复制令牌</button></div>` : "";
      const action = configured
        ? `<button class="button small" type="button" data-mobile-token-action="rotate"><i data-lucide="refresh-cw" aria-hidden="true"></i>轮换配对令牌</button>`
        : `<button class="button small primary" type="button" data-mobile-token-action="generate"><i data-lucide="key-round" aria-hidden="true"></i>生成并启用网关</button>`;
      const recentItems = [];
      const device = observation.device || {};
      if (device.available) {
        const appState = ({foreground:"前台运行", background:"后台运行", unknown:"状态未知"})[device.app_state] || "状态未知";
        const battery = device.battery_percent == null ? "" : ` · 电量 ${Math.round(Number(device.battery_percent))}%${device.charging ? " · 充电中" : ""}`;
        recentItems.push({title:"设备状态", body:`${device.device_name || "Android 设备"} · ${appState}${battery}`, time:device.last_report_at || device.captured_at});
      }
      const location = observation.location || {};
      if (location.available) recentItems.push({title:"最近位置", body:location.area || "已收到地点上报", time:location.captured_at});
      const activity = observation.activity || {};
      if (activity.available) {
        const music = activity.music?.playing ? ` · 正在播放${activity.music.source ? ` ${activity.music.source}` : "音乐"}` : "";
        recentItems.push({title:"前台活动", body:`${activity.display_title || activity.app_label || "正在使用手机"}${music}`, time:activity.last_report_at || activity.captured_at});
      }
      const telemetry = observation.telemetry || {};
      if (telemetry.available) recentItems.push({title:"健康摘要", body:telemetry.summary || "已收到健康数据", time:telemetry.received_at || telemetry.captured_at});
      recentItems.sort((a, b) => Number(b.time || 0) - Number(a.time || 0));
      const recentMarkup = recentItems.length ? `<ul class="mobile-recent-list">${recentItems.map(item => `<li><div><strong>${escape(item.title)}</strong><p>${escape(item.body)}</p></div><time>${escape(formatTime(item.time))}</time></li>`).join("")}</ul>`
        : `<p class="mobile-recent-empty">尚未收到这台手机的近期上报。</p>`;
      const targetLabel = allowedUser ? `${coreTarget ? "核心管理员" : "指定用户"} · ${allowedUser}`
        : coreUser ? `核心管理员 · ${coreUser}` : "尚未确认核心管理员私聊";
      const pairedDevice = latestConnection
        ? `${latestConnection.device_name || "Android 设备"} · ${latestConnection.online ? "在线" : "最近已离线"}`
        : activeSessions ? "检测到活动会话，但未匹配当前连接对象" : "尚无有效手机配对";
      const lastSeen = latestConnection ? formatTime(latestConnection.last_seen_at) : "尚无心跳";
      const healthAddress = address === "填写电脑内网或组网地址" ? "等待配置 /health 地址" : `${address.replace(/\/+$/, "")}/health`;
      const overview = `<div class="mobile-connection-overview">
        <section class="mobile-gateway-card" aria-labelledby="mobileGatewayTitle">
          <header class="mobile-gateway-head">
            <div class="mobile-gateway-head-main">
              <h3 id="mobileGatewayTitle">连接状态</h3>
              <span class="mobile-scope-pill">全局</span>
              <span class="native-extension-status ${state[1]}">${escape(state[0])}</span>
            </div>
            <button class="button small" type="button" data-mobile-refresh><i data-lucide="refresh-cw" aria-hidden="true"></i>刷新状态</button>
          </header>
          <p class="mobile-gateway-feedback" role="status" data-mobile-status-notice></p>
          <dl class="mobile-gateway-facts mobile-gateway-status">
            <div class="mobile-gateway-tile is-wide"><dt>连接地址</dt><dd class="is-mono">${escape(address)}</dd></div>
            <div class="mobile-gateway-tile"><dt>监听端口</dt><dd class="is-mono">${escape(String(bound))}</dd></div>
            <div class="mobile-gateway-tile"><dt>默认连接对象</dt><dd>${escape(targetLabel)}</dd></div>
            <div class="mobile-gateway-tile"><dt>已配对终端</dt><dd>${escape(pairedDevice)}</dd></div>
            <div class="mobile-gateway-tile"><dt>最近心跳</dt><dd>${escape(lastSeen)}</dd></div>
            <div class="mobile-gateway-tile is-full mobile-gateway-address"><dt>健康检查</dt><dd class="is-mono">${escape(healthAddress)}</dd></div>
          </dl>
        </section>
        <section class="mobile-pairing-card" aria-labelledby="mobilePairingTitle">
          <header class="mobile-pairing-head">
            <h3 id="mobilePairingTitle">配对令牌</h3>
            <span class="mobile-pairing-chip ${configured ? "is-ready" : ""}">${configured ? "已配置" : "待生成"}</span>
          </header>
          <p class="mobile-pairing-desc" data-mobile-token-result role="status">${escape(notice)}</p>
          ${token}
          <div class="mobile-gateway-actions">${action}</div>
          <div class="mobile-gateway-lifecycle" data-native-lifecycle></div>
        </section>
      </div>`;
      const reports = `<section class="mobile-recent-card" aria-labelledby="mobileRecentTitle"><header class="mobile-recent-head"><h3 id="mobileRecentTitle">最近上报</h3>${recentItems.length ? `<span class="mobile-config-count">${recentItems.length} 项</span>` : ""}</header>${recentMarkup}</section>`;
      return {overview, reports};
    }
    async refreshMobileStatus(button) {
      if (this.busy || this.actionBusy || !this.record) return;
      const ticket = this.ticket;
      const restoreFocus = document.activeElement === button;
      this.actionBusy = true; this.updateDirty();
      button.disabled = true;
      const feedback = report => {
        const node = this.root.querySelector("[data-mobile-status-notice]");
        if (node) node.textContent = report;
      };
      feedback("正在读取…");
      try {
        const result = await window.CompanionProduct.request("GET", "extensions");
        if (!this.current(ticket)) return;
        const record = result?.extensions?.[this.name];
        if (!validRecord(record)) throw {code:"native_settings_unavailable"};
        const edits = this.changes(this.collect());
        this.record = record;
        this.draft = merge(clone(record.settings), edits);
        this.render();
        feedback("状态已刷新。");
        if (restoreFocus && document.activeElement === document.body) this.root.querySelector("[data-mobile-refresh]")?.focus();
      } catch (error) {
        if (this.current(ticket)) {
          feedback(error.field ? error.message : errorText(error));
          error.field?.focus();
        }
      } finally {
        if (this.current(ticket)) {
          this.actionBusy = false;
          this.updateStatus(); this.updateDirty();
          button.disabled = false;
        }
      }
    }
    receiveManagement(record) {
      if (!validRecord(record)) return;
      const changed = JSON.stringify(this.record.settings) !== JSON.stringify(record.settings);
      let edits = {};
      try { edits = this.changes(this.collect()); } catch (_) {}
      this.record = record;
      if (changed) {
        this.draft = merge(clone(record.settings), edits); this.actionBusy = false;
        this.render(); this.notice("管理操作已完成，未保存的设置修改已保留。");
      } else { this.updateStatus(); this.updateDirty(); }
    }
    useHotkey(hotkey) {
      const id = hotkey?.hotkeyID || hotkey?.hotkey_id || hotkey?.id;
      if (!id || !this.record.schema.l2d_hotkeys) return;
      try { this.draft = this.collect(); }
      catch (error) { this.notice(error.message, true); error.field?.focus(); return; }
      const field = this.record.schema.l2d_hotkeys, template = Object.keys(field.templates)[0];
      const rows = this.draft.l2d_hotkeys || [];
      if (!rows.some(row => row.hotkey_id === id)) rows.push({...defaults(field.templates[template].items),
        __template_key:template, name:hotkey.name || "表情", tag:hotkey.name || "表情", hotkey_id:id});
      this.draft.l2d_hotkeys = rows; this.group = "l2d"; this.query = "";
      this.render(); this.notice("热键已填入表情配置，保存后生效。");
    }
    updateStatus() {
      const product = window.CompanionProduct;
      const extension = product.extension?.(this.name) || product.capability?.(this.name)
        || product.provider?.(this.name);
      const [text, tone] = runtimeCopy(this.record, extension);
      const status = this.root.querySelector("[data-native-runtime]");
      if (status) status.innerHTML = `<span class="native-extension-status ${tone}">${escape(text)}</span>`;
      const lifecycle = this.root.querySelector("[data-native-lifecycle]");
      if (!lifecycle) return;
      const assembled = extension?.assembled === true && extension.desired_state !== "discarded";
      const paused = extension?.desired_state === "paused";
      const command = (action, caption) => `<button class="button small" type="button" data-native-lifecycle-action="${action}" ${this.busy || this.actionBusy ? "disabled" : ""}>${caption}</button>`;
      const buttons = extension?.owner === "companion_v2" ? (assembled
        ? (paused ? command("resume", "启用模块") : command("pause", "暂停模块")) + (extension.update_available ? command("update", "应用内置更新") : "")
        : command("assemble", "启用模块")) : "";
      const note = this.record.runtime?.state === "failed"
        ? "启动失败，请检查连接配置后重新启用模块。"
        : paused ? "模块已暂停，可继续编辑设置；保存后保持暂停。" : "模块启停作用于整个能力；下方开关控制各项功能。";
      lifecycle.innerHTML = `<p>${escape(note)}</p><div>${buttons}</div>`;
      if (this.record.runtime?.state === "starting" && !this.statusTimer && (this.statusReads || 0) < 20) {
        const ticket = this.ticket;
        this.statusTimer = setTimeout(async () => {
          this.statusTimer = null;
          this.statusReads = (this.statusReads || 0) + 1;
          try {
            const result = await window.CompanionProduct.request("GET", "extensions");
            if (!this.current(ticket)) return;
            const record = result?.extensions?.[this.name];
            if (!validRecord(record)) return;
            this.record.runtime = record.runtime;
            if (record.management) this.record.management = record.management;
            if (record.runtime?.state === "failed") this.notice("模块启动失败，请检查连接设置。", true);
            if (record.runtime?.state !== "starting") {
              try { await window.CompanionProduct.refreshIntegrations?.(); } catch (_) {}
              if (this.name === "game" && this.current(ticket)) {
                window.CompanionGameAccess?.refresh?.();
                if (record.management) this.management?.update?.(this.record);
              }
            }
            if (this.current(ticket)) this.updateStatus();
          } catch (_) {
            if (this.current(ticket)) this.notice("运行状态暂时读取不到，可点击重新读取。", true);
          }
        }, 1500);
      } else if (this.record.runtime?.state !== "starting") {
        clearTimeout(this.statusTimer); this.statusTimer = null;
      }
    }
    collect() {
      const value = clone(this.draft);
      for (const item of this.fields) {
        const node = this.root.querySelector(`#${item.id}`);
        if (!node) continue;
        let result;
        if (item.secret && !node.value) continue;
        if (item.field.type === "bool") result = node.checked;
        else if (Array.isArray(item.field.options)) result = item.field.options[Number(node.value)];
        else if (["int", "float"].includes(item.field.type)) {
          result = node.value.trim() === "" ? NaN : Number(node.value);
          if (!Number.isFinite(result) || item.field.type === "int" && !Number.isInteger(result)) {
            const error = new Error(`${label(item.field, item.key)}需要填写${item.field.type === "int" ? "整数" : "数字"}。`);
            error.field = node; throw error;
          }
        } else if (item.field.type === "list") {
          const lines = node.value.split(/\r?\n/).map(line => line.trim()).filter(Boolean);
          result = lines.map(line => {
            const existing = Array.isArray(item.original) ? item.original.find(entry => String(entry) === line) : undefined;
            return existing !== undefined ? existing : line;
          });
        }
        else result = node.value;
        put(value, item.path, result);
      }
      return value;
    }
    changes(value) {
      const diff = (schema, current, original) => {
        const result = {};
        for (const [key, field] of Object.entries(schema)) {
          if (field.type === "object") {
            const nested = diff(field.items || {}, current?.[key], original?.[key]);
            if (Object.keys(nested).length) result[key] = nested;
          } else if (secret(key) && !current?.[key]) continue;
          else {
            const fallback = field.default ?? ({bool:false, int:0, float:0, list:[], template_list:[]}[field.type] ?? "");
            const originalValue = original?.[key] ?? clone(fallback), currentValue = current?.[key] ?? clone(fallback);
            if (JSON.stringify(currentValue) !== JSON.stringify(originalValue)) result[key] = currentValue;
          }
        }
        return result;
      };
      return diff(this.record.schema, value, this.record.settings);
    }
    updateDirty() {
      if (!this.record) return;
      try { this.dirty = Object.keys(this.changes(this.collect())).length > 0; }
      catch (_) { this.dirty = true; }
      const save = this.root.querySelector("[data-native-save]");
      if (save) save.disabled = this.busy || this.actionBusy || !this.dirty;
      const reload = this.root.querySelector("[data-native-reload]");
      if (reload) { reload.disabled = this.busy || this.actionBusy; reload.textContent = this.dirty ? "放弃修改并重读" : "重新读取"; }
    }
    notice(message, failed = false) {
      const node = this.root.querySelector("[data-native-notice]");
      if (node) { node.textContent = message; node.classList.toggle("is-error", failed); }
    }
    setBusy(value) {
      this.busy = value;
      this.root.querySelectorAll("[data-native-field], [data-native-add], [data-native-remove]").forEach(node => { node.disabled = value; });
      this.root.setAttribute("aria-busy", String(value));
      this.management?.setBlocked(value);
      this.updateStatus(); this.updateDirty();
    }
    async save() {
      if (this.busy || this.actionBusy || !this.record) return;
      let updates;
      try { updates = this.changes(this.collect()); }
      catch (error) { this.notice(error.message, true); error.field?.focus(); return; }
      if (!Object.keys(updates).length) { this.notice("设置没有变化。"); return; }
      const ticket = this.ticket;
      this.statusReads = 0;
      this.setBusy(true); this.notice("正在保存并应用…");
      try {
        const record = await window.CompanionProduct.request("POST", "extensions/configure", {
          extension_id:this.name, updates, revision:this.record.revision,
        }, {timeoutMs:60000});
        if (!this.current(ticket)) return;
        if (!validRecord(record)) throw {code:"invalid_response"};
        this.record = record; this.draft = clone(record.settings); this.dirty = false;
        this.render();
        this.notice(record.runtime?.state === "failed" ? "设置已保存，模块启动失败，请检查连接设置。" : "设置已保存并应用。", record.runtime?.state === "failed");
        this.options.onApplied?.(this.name);
        try { await window.CompanionProduct.refreshIntegrations?.(); } catch (_) {}
        if (this.name === "game" && this.current(ticket)) window.CompanionGameAccess?.refresh?.();
        if (this.current(ticket)) this.updateStatus();
      } catch (error) { if (this.current(ticket)) this.notice(errorText(error), true); }
      finally { if (this.current(ticket)) this.setBusy(false); }
    }
    async lifecycle(action) {
      if (this.busy || this.actionBusy) return;
      const product = window.CompanionProduct;
      const extension = product.extension?.(this.name) || product.capability?.(this.name)
        || product.provider?.(this.name);
      if (extension?.owner !== "companion_v2") return;
      const revision = Number.isInteger(extension.installed_revision) ? extension.installed_revision : 0;
      const signature = `${this.name}:${action}:${revision}`;
      if (!operations.has(signature)) operations.set(signature, window.crypto?.randomUUID?.() || `extension-${Date.now()}-${Math.random().toString(16).slice(2)}`);
      const ticket = this.ticket;
      this.statusReads = 0;
      this.setBusy(true); this.notice(action === "pause" ? "正在暂停模块…" : "正在启用模块…");
      try {
        await product.manageExtension(this.name, action, revision, operations.get(signature));
        operations.delete(signature);
        const result = await product.request("GET", "extensions");
        if (!this.current(ticket)) return;
        const latest = result?.extensions?.[this.name];
        if (validRecord(latest)) {
          this.record.runtime = latest.runtime;
          if (latest.management) {
            this.record.management = latest.management;
            this.management?.update?.(this.record);
          }
        }
        this.updateStatus();
        if (this.name === "game") window.CompanionGameAccess?.refresh?.();
        this.notice(this.record.runtime?.state === "failed" ? "模块启动失败，请检查连接设置后重试。" : action === "pause" ? "模块已暂停。" : "模块已启用。", this.record.runtime?.state === "failed");
      } catch (error) {
        if (error?.code === "capability_revision_conflict") operations.delete(signature);
        if (this.current(ticket)) this.notice(errorText(error), true);
      } finally { if (this.current(ticket)) this.setBusy(false); }
    }
    templateField(path) {
      let schema = this.record.schema, field;
      for (const key of path) { field = schema[key]; schema = field?.items || {}; }
      return field;
    }
    onClick(event) {
      const button = event.target.closest?.("button");
      if (!button || !this.root.contains(button) || button.disabled) return;
      if (button.hasAttribute("data-native-reload")) { this.load(); return; }
      if (button.dataset.nativeGroup) { this.group = button.dataset.nativeGroup; this.filter(); return; }
      if (button.dataset.nativeLifecycleAction) { this.lifecycle(button.dataset.nativeLifecycleAction); return; }
      if (button.dataset.mobileTokenAction) { this.mobileToken(button.dataset.mobileTokenAction); return; }
      if (button.hasAttribute("data-mobile-refresh")) { this.refreshMobileStatus(button); return; }
      if (button.hasAttribute("data-mobile-copy-token")) { this.copyMobileToken(); return; }
      if (button.hasAttribute("data-mobile-search-clear")) {
        this.query = "";
        const searchInput = this.root.querySelector("[data-native-search]");
        if (searchInput) { searchInput.value = ""; searchInput.focus?.(); }
        this.filter();
        return;
      }
      if (button.dataset.nativeAdd || button.dataset.nativeRemove) {
        try { this.draft = this.collect(); }
        catch (error) { this.notice(error.message, true); error.field?.focus(); return; }
        if (button.dataset.nativeRemove) {
          const path = JSON.parse(button.dataset.nativeRemove);
          at(this.draft, path.slice(0, -1)).splice(path.at(-1), 1);
        } else {
          const path = JSON.parse(button.dataset.nativeAdd), field = this.templateField(path);
          const selector = [...this.root.querySelectorAll("[data-native-template-kind]")].find(node => node.dataset.nativeTemplateKind === keyOf(path));
          const template = selector?.value || Object.keys(field.templates || {})[0];
          const rows = at(this.draft, path) || [];
          rows.push({...defaults(field.templates[template].items || {}), __template_key:template});
          put(this.draft, path, rows);
        }
        this.dirty = true; this.render(); this.notice("修改尚未保存。");
      }
    }
    async mobileToken(action) {
      if (this.busy || this.actionBusy || this.name !== "reality") return;
      const node = this.root.querySelector("[data-mobile-token-result]");
      const configured = this.record?.settings?.mobile?.pairing_token_configured === true;
      const rotate = action === "rotate";
      this.actionBusy = true; this.updateStatus();
      try {
        if (rotate) {
          if (typeof window.CompanionConfirm !== "function") {
            if (node) node.textContent = "确认窗口暂不可用，请刷新页面后重试。";
            return;
          }
          const confirmed = await window.CompanionConfirm({
            title:"轮换手机配对令牌？",
            message:"轮换后，已连接的手机会话将失效，手机需要重新配对。",
            confirmText:"轮换令牌",
            danger:true,
          });
          if (!confirmed) return;
        }
        if (node) node.textContent = rotate ? "正在轮换令牌…" : "正在生成令牌…";
        const result = await window.CompanionProduct.request("POST", "extensions/action", {
          extension_id:"reality", action:"mobile_pairing_token", payload:{rotate},
        }, {timeoutMs:60000});
        const value = result?.result?.pairing_token;
        if (configured && !value) throw {code:"native_management_failed"};
        this.mobileTokenNotice = value ? {token:value, running:result?.result?.running === true} : null;
        await this.load();
        if (!value) {
          const notice = this.root.querySelector("[data-mobile-token-result]");
          if (notice) notice.textContent = result?.result?.running
            ? "网关已启用；令牌不会回显。如需在新手机配对，请轮换令牌。"
            : "网关未能启动，请检查端口占用和模块状态。";
        }
      } catch (error) { if (node) node.textContent = errorText(error); }
      finally { this.actionBusy = false; this.updateStatus(); }
    }
    async copyMobileToken() {
      const input = this.root.querySelector(".mobile-pairing-token input");
      if (!input) return;
      input.select(); input.setSelectionRange(0, input.value.length);
      try {
        await navigator.clipboard.writeText(input.value);
        const notice = this.root.querySelector("[data-mobile-token-result]");
        if (notice) notice.textContent = "令牌已复制，可粘贴到 Android 配对页面。";
      } catch (_) {
        const notice = this.root.querySelector("[data-mobile-token-result]");
        if (notice) notice.textContent = "令牌已选中，请复制后粘贴到 Android 配对页面。";
      }
    }
    onKeydown(event) {
      if (!event.target?.hasAttribute?.("data-native-search")) return;
      if (event.isComposing || event.keyCode === 229 || this.composing) return;
      if (event.key === "Enter") {
        event.preventDefault();
        this.query = event.target.value;
        this.flushSearchFilter();
      } else if (event.key === "Escape" && event.target.value) {
        event.preventDefault();
        event.stopPropagation?.();
        event.target.value = "";
        this.query = "";
        this.flushSearchFilter();
      }
    }
    scheduleSearchFilter() {
      clearTimeout(this.searchTimer);
      this.searchTimer = setTimeout(() => {
        this.searchTimer = null;
        this.filter();
      }, 120);
      this.searchTimer?.unref?.();
    }
    flushSearchFilter() {
      clearTimeout(this.searchTimer);
      this.searchTimer = null;
      this.filter();
    }
    onInput(event) {
      if (event.target.hasAttribute?.("data-native-search")) {
        this.query = event.target.value;
        if (event.isComposing || this.composing) return;
        this.scheduleSearchFilter();
        return;
      }
      if (event.target.hasAttribute?.("data-native-field")) {
        const item = this.fields[Number(event.target.dataset.nativeField)];
        if (item?.field?.type === "bool" && this.onlyGroup === "mobile") {
          const pathKey = keyOf(item.path);
          const checked = event.target.checked;
          if (at(this.draft, item.path) === checked) {
            this.updateDirty();
            this.notice(this.dirty ? "修改尚未保存。" : "");
            return;
          }
          try { this.draft = this.collect(); } catch (_) { put(this.draft, item.path, checked); }
          if (item.path.join(".") === "mobile.enabled" && checked) {
            this.mobileOpen.add("gateway");
            this.mobileOpen.add("pairing");
          }
          this.updateDirty();
          const wasDirty = this.dirty;
          this.render();
          this.dirty = wasDirty;
          this.updateDirty();
          this.notice(this.dirty ? "修改尚未保存。" : "");
          const restored = this.fields.find(candidate => keyOf(candidate.path) === pathKey);
          if (restored) this.root.querySelector(`#${restored.id}`)?.focus?.();
          return;
        }
        this.updateDirty();
        this.notice(this.dirty ? "修改尚未保存。" : "");
      }
    }
    ensurePreparedSearch() {
      if (this.preparedSearch) return this.preparedSearch;
      const engine = window.CompanionSearchEngine;
      if (!engine || typeof engine.prepare !== "function" || typeof engine.search !== "function") return null;
      const records = [];
      for (const panel of this.root.querySelectorAll("[data-native-group-panel]")) {
        const groupId = panel.dataset.nativeGroupPanel || "";
        const groupTitle = this.groups.find(item => item.id === groupId)?.title || groupId;
        for (const row of panel.querySelectorAll("[data-native-field-label]")) {
          const section = row.closest?.("[data-mobile-config-section]");
          const sectionTitle = section?.querySelector?.("summary")?.textContent?.trim?.() || "";
          records.push({
            row,
            title: row.dataset?.nativeFieldLabel || "",
            key: row.dataset?.field || "",
            group: `${groupTitle} ${sectionTitle}`.trim(),
            desc: row.textContent || "",
          });
        }
      }
      this.preparedSearch = engine.prepare(records, {
        getTitle: r => r.title,
        getKey: r => r.key,
        getGroup: r => r.group,
        getDesc: r => r.desc,
      });
      return this.preparedSearch;
    }
    filter() {
      const clearButton = this.root.querySelector("[data-mobile-search-clear]");
      if (clearButton) clearButton.hidden = !this.query.trim();
      const rawQuery = this.query.trim();
      const query = rawQuery.toLocaleLowerCase(), matched = [];
      const engine = window.CompanionSearchEngine;
      let engineMatchedRows = null;
      if (rawQuery && engine && typeof engine.search === "function") {
        const prepared = this.ensurePreparedSearch();
        if (prepared) {
          engineMatchedRows = new Set(engine.search(prepared, rawQuery).map(hit => hit.item.row));
        }
      }
      for (const panel of this.root.querySelectorAll("[data-native-group-panel]")) {
        const group = this.groups.find(item => item.id === panel.dataset.nativeGroupPanel);
        const groupMatch = Boolean(group && group.title.toLocaleLowerCase().includes(query));
        const sections = [...panel.querySelectorAll("[data-mobile-config-section]")];
        let count = 0;
        for (const row of panel.querySelectorAll("[data-native-field-label]")) {
          const section = row.closest?.("[data-mobile-config-section]");
          const sectionMatch = Boolean(query && section
            && section.querySelector?.("summary")?.textContent.toLocaleLowerCase().includes(query));
          const keyMatch = Boolean(query && (row.dataset?.field || "").toLocaleLowerCase().includes(query));
          const match = !query || groupMatch || sectionMatch || keyMatch
            || (engineMatchedRows ? engineMatchedRows.has(row) : row.textContent.toLocaleLowerCase().includes(query));
          row.hidden = !match;
          if (match) {
            count++;
            if (query && section) section.open = true;
          }
        }
        for (const section of sections) {
          const visible = [...section.querySelectorAll("[data-native-field-label]")].some(row => !row.hidden);
          section.hidden = Boolean(query) && !visible;
        }
        if (count || !query) matched.push(group.id);
      }
      if (!matched.includes(this.group)) this.group = matched[0] || "";
      this.root.querySelectorAll("[data-native-group]").forEach(button => {
        button.hidden = !matched.includes(button.dataset.nativeGroup);
        button.setAttribute("aria-pressed", String(button.dataset.nativeGroup === this.group));
      });
      this.root.querySelectorAll("[data-native-group-panel]").forEach(panel => { panel.hidden = panel.dataset.nativeGroupPanel !== this.group; });
      const empty = this.root.querySelector(".native-extension-no-results");
      if (empty) empty.hidden = matched.length > 0;
    }
  }
  let instance = 0;
  function prune() {
    for (const [root, panel] of sessions) if (root.isConnected === false) { panel.stop(); sessions.delete(root); }
  }
  function refreshStatus() { prune(); for (const panel of sessions.values()) if (panel.record) panel.updateStatus(); }
  function syncRuntime(name, runtime) {
    prune();
    for (const panel of sessions.values()) {
      if (panel.name !== name || !panel.record) continue;
      if (runtime && typeof runtime === "object") panel.record.runtime = clone(runtime);
      panel.updateStatus();
      if (!panel.busy && !panel.actionBusy) panel.management?.read?.({quiet:true});
    }
  }
  function mount(root, {extensionId, ...options} = {}) {
    prune();
    if (!root || !names[extensionId]) return null;
    if (sessions.get(root)?.name === extensionId) return sessions.get(root);
    unmount(root);
    const panel = new Panel(root, extensionId, options); sessions.set(root, panel); return panel;
  }
  function unmount(root) {
    if (root) { sessions.get(root)?.stop(); sessions.delete(root); return; }
    for (const panel of sessions.values()) panel.stop();
    sessions.clear();
  }
  function focusField(extensionId, fieldPath, options = {}) {
    if (!extensionId || !fieldPath) return false;
    prune();
    const inferredGroup = extensionId === "reality" && String(fieldPath).startsWith("mobile.") ? "mobile" : "";
    const targetOnlyGroup = options && Object.prototype.hasOwnProperty.call(options, "onlyGroup")
      ? String(options.onlyGroup || "")
      : inferredGroup;
    for (const panel of sessions.values()) {
      const panelGroup = panel.onlyGroup || "";
      if (panel.name === extensionId && panelGroup === targetOnlyGroup && panel.record && panel.applyFieldFocus(fieldPath)) {
        return true;
      }
    }
    pendingFieldFocus = {extensionId, fieldPath, onlyGroup: targetOnlyGroup};
    return true;
  }
  return {mount, unmount, prune, refreshStatus, syncRuntime, conditionMet, focusField,
    /* 打开「现实触及」设置时把「本机语音与叫醒」展开并滚到视线内。 */
    focusAudio: () => { audioFocusPending = true; }};
})();
