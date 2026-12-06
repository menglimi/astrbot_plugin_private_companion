"use strict";
(() => {
  const state = {roleKey: "", root: null, people: [], selectedKey: "", person: null, section: null,
    contactSection: null, contactDrafts: {}, contactDirty: new Set(), contactPending: null,
    affectSection: null, affectDrafts: {}, affectDirty: new Set(), affectPending: null,
    affectResetPending: null, affectConfirming: null,
    loading: false, busy: false, error: "", message: "", failed: false, dirty: new Set(), drafts: {}, fieldErrors: {}, pending: null, ticket: 0, confirmation: null};
  const AFFECT_DEFAULTS = Object.freeze({
    enabled: true,
    show_milestone: true,
    emotional_spill_enabled: false,
    positive_half_life_minutes: 90,
  });
  const affectErrorLabels = Object.freeze({
    affect_scope_invalid: "请选择一位已绑定的私聊核心用户后再调整互动情绪。",
    affect_configuration_invalid: "互动情绪设置未通过校验，请核对选项后再保存。",
  });
  function affectSavedValue(name) {
    const saved = state.affectSection?.settings?.[name];
    if (typeof AFFECT_DEFAULTS[name] === "boolean") {
      return saved === undefined ? AFFECT_DEFAULTS[name] : Boolean(saved);
    }
    return Number(saved ?? AFFECT_DEFAULTS[name] ?? 90);
  }
  function affectCurrentValue(name) {
    const draft = state.affectDrafts[name];
    if (draft !== undefined) {
      return typeof AFFECT_DEFAULTS[name] === "boolean" ? Boolean(draft) : Number(draft);
    }
    return affectSavedValue(name);
  }
  const esc = value => String(value ?? "").replace(/[&<>\"']/g, char => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", "\"":"&quot;", "'":"&#39;"}[char]));
  const product = () => window.CompanionProduct;
  const routeOf = person => ({platform: person.platform, bot_id: person.bot_id,
    account_id: person.account_id, role_id: person.role_id});
  const routeKey = person => JSON.stringify([person.subject_id, person.platform, person.bot_id,
    person.account_id, person.role_id]);
  const operationKey = () => window.crypto?.randomUUID?.()
    || `relationship-${Date.now()}-${Math.random().toString(36).slice(2)}`;

  const fieldLabels = {default_nickname: "对用户的称呼", role_relation: "关系定位",
    user_gender: "性别", user_birthday: "生日", user_occupation: "职业", interaction: "相处方式",
    extra: "其他补充", enabled: "主动联系", automatic_enabled: "后台主动联系",
    quiet_enabled: "私聊免打扰", note: "个人联系偏好", style_prompt: "表达偏好",
    affect_enabled: "互动情绪温度", show_milestone: "关系里程碑徽章",
    emotional_spill_enabled: "轻柔情绪外溢", positive_half_life_minutes: "情绪自然回落节奏"};
  const hint = (text, label = "查看生效范围") => window.CompanionWorkbench.scopeHintMarkup(text, label);
  const isDirty = () => state.dirty.size > 0 || state.contactDirty.size > 0 || state.affectDirty.size > 0;
  const changedFields = () => [
    ...state.dirty,
    ...state.contactDirty,
    ...[...state.affectDirty].map(name => (name === "enabled" ? "affect_enabled" : name)),
  ].map(name => fieldLabels[name] || name);
  function discardChanges() {
    state.drafts = {...(state.section?.settings || {})};
    state.contactDrafts = {...(state.contactSection?.settings || {})};
    state.affectDrafts = {...(state.affectSection?.settings || {})};
    state.dirty.clear();
    state.contactDirty.clear();
    state.affectDirty.clear();
    state.fieldErrors = {};
    state.pending = null;
    state.contactPending = null;
    state.affectPending = null;
    state.affectResetPending = null;
    render();
    return true;
  }
  async function saveBeforeLeave() {
    if (state.loading || state.busy) return {error: "正在处理，请稍后再试。"};
    if (state.dirty.size) await save();
    if (state.dirty.size) return {error: state.error || "关系资料尚未保存。"};
    if (state.contactDirty.size) await saveContact();
    if (state.contactDirty.size) return {error: state.error || "主动联系设置尚未保存。"};
    if (state.affectDirty.size) await saveAffect();
    return isDirty() ? {error: state.error || "互动情绪设置尚未保存。"} : true;
  }
  function confirmChanges() {
    if (state.confirmation) return state.confirmation;
    if (state.loading || state.busy) return Promise.resolve(false);
    if (!isDirty()) return Promise.resolve(true);
    state.confirmation = Promise.resolve(window.CompanionConfirm({
      title: "还有未保存的改动",
      message: "可以保存后继续，或放弃这些改动。",
      details: [{title: `${product().roleLabel(product().role())} 与 ${state.person.display_name || state.person.native_account_id} 的关系`, fields: changedFields()}],
      confirmText: "放弃并继续", cancelText: "继续编辑",
      onSave: saveBeforeLeave, onConfirm: discardChanges, danger: true,
    })).then(ok => ok === true).finally(() => { state.confirmation = null; });
    return state.confirmation;
  }

  function render() {
    const root = state.root;
    if (!root) return;
    const api = product();
    const role = api.role();
    const person = state.person;
    const options = state.people.length > 1
      ? `<label class="self-relationship-picker"><span>核心用户</span><select data-self-core-picker aria-label="选择核心用户"${state.loading || state.busy ? " disabled" : ""}><option value="">选择核心用户</option>${state.people.map(item => `<option value="${esc(routeKey(item))}"${person && routeKey(person) === routeKey(item) ? " selected" : ""}>${esc(item.display_name || item.native_account_id || "未命名用户")}${state.people.some(other => other !== item && other.display_name === item.display_name) ? ` · ${esc(item.account_name || item.account_id || item.native_account_id)}` : ""}</option>`).join("")}</select></label>`
      : "";
    const error = state.error ? `<p class="self-relationship-feedback is-error" role="alert">${esc(state.error)}</p>` : "";
    const message = state.message ? `<p class="self-relationship-feedback${state.failed ? " is-error" : ""}" role="status">${esc(state.message)}</p>` : "";
    if (!role) {
      root.innerHTML = `<div class="self-relationship-empty" role="status">尚未选择角色</div>`;
      return;
    }
    if (state.loading && !person) {
      root.innerHTML = `<div class="self-relationship-empty" role="status">正在读取核心用户…</div>`;
      return;
    }
    if (!state.people.length) {
      root.innerHTML = `<div class="self-relationship-empty"><strong>当前角色尚未设置核心用户</strong><button type="button" class="button small" data-go="manage" data-manage="identity-people">打开成员管理</button></div>${error}`;
      return;
    }
    if (!person) {
      root.innerHTML = `<div class="self-relationship-empty"><strong>选择要编辑的核心用户</strong>${options}</div>${error}`;
      return;
    }
    const platform = api.platformLabel?.({platform_id: person.platform, platform_name: person.platform_name}) || person.platform || "未知平台";
    const account = person.account_name || person.account_id || "未知账号";
    const name = person.display_name || person.native_account_id || "未命名用户";
    const identity = `<header class="self-relationship-identity"><span class="self-relationship-avatar" aria-hidden="true"><i data-lucide="user-round"></i></span><div class="self-relationship-identity-main"><div class="self-relationship-name-row"><h3>${esc(name)}</h3><span class="self-relationship-badge">核心用户</span>${options}</div><div class="self-relationship-meta"><span><b>角色</b>${esc(api.roleLabel(role))}</span><span><b>Bot</b>${esc(account)}</span>${hint(`平台：${platform}；用户账号：${person.native_account_id || "—"}。这里只选择关系资料的编辑对象，不会切换页面的会话。`, "查看用户信息")}</div></div><button type="button" class="self-relationship-refresh" data-self-relationship-action="reload" aria-label="重新读取" title="重新读取"><i data-lucide="refresh-cw"></i></button></header>`;
    const settings = state.section?.settings || {};
    const fields = [
      ["default_nickname", "对用户的称呼", "line", 100, "例如：阿明 / 小鱼（角色平时怎么叫你）"],
      ["role_relation", "关系定位", "line", 240, "例如：好朋友 / 恋人 / 搭档"],
      ["user_gender", "性别", "line", 80, "选填，例如：女 / 男 / 保密"],
      ["user_birthday", "生日", "line", 100, "例如：2000-05-08 或 农历五月初八"],
      ["user_occupation", "职业", "line", 160, "选填，例如：大学生 / 设计师"],
      ["interaction", "相处方式", "area", 900, "例如：平时像熟人一样轻松互损，累的时候会安静陪着聊聊天"],
      ["extra", "其他补充", "area", 900, "例如：怕打雷、喜欢猫、晚上十一点后不要发长消息"],
    ];
    const controls = fields.map(([name, label, kind, limit, placeholder]) => {
      const fieldError = state.fieldErrors?.[name] || "";
      const invalidAttr = fieldError ? ' aria-invalid="true"' : "";
      return `<label data-self-field-row="${name}" class="self-relationship-field${kind === "area" || name === "user_occupation" ? " is-wide" : ""}${fieldError ? " is-invalid" : ""}"><span>${label}</span>${kind === "area"
      ? `<textarea data-self-relationship-field="${name}" rows="${name === "interaction" ? 5 : 4}" maxlength="${limit}" placeholder="${esc(placeholder)}"${invalidAttr}${state.loading || state.busy || !state.section ? " disabled" : ""}>${esc(state.drafts[name] ?? settings[name] ?? "")}</textarea>`
      : `<input type="text" data-self-relationship-field="${name}" maxlength="${limit}" placeholder="${esc(placeholder)}" value="${esc(state.drafts[name] ?? settings[name] ?? "")}"${invalidAttr}${state.loading || state.busy || !state.section ? " disabled" : ""}>`}${fieldError ? `<small class="self-relationship-field-error" role="alert">${esc(fieldError)}</small>` : ""}</label>`;
    }).join("");
    const contactSettings = state.contactSection?.settings || {};
    const contactFields = [
      ["enabled", "主动联系", "toggle"],
      ["automatic_enabled", "后台主动联系", "toggle"],
      ["quiet_enabled", "私聊免打扰", "toggle"],
      ["note", "个人联系偏好", "area"],
      ["style_prompt", "表达偏好", "area"],
    ];
    const contactControls = contactFields.map(([name, label, kind]) => {
      const provenance = state.contactSection?.provenance?.[name] || {};
      const explicit = provenance.explicit === true;
      const source = explicit ? "此私聊单独设置"
        : provenance.layer === "relationship" ? "继承自该用户的关系设置"
        : provenance.layer === "role" ? "继承自角色默认" : "继承自全局默认";
      const current = state.contactDrafts[name] ?? contactSettings[name];
      if (kind === "toggle") return `<div class="self-contact-switch"><label>
        <input type="checkbox" data-self-contact-field="${name}"${current === true ? " checked" : ""}
          aria-label="${label}"${state.loading || state.busy || !state.contactSection ? " disabled" : ""}>
        <strong>${label}</strong></label>${hint(source, `${label}的来源`)}</div>`;
      return `<div class="self-relationship-field is-wide"><div class="self-contact-field-label"><label for="self-contact-${name}">${label}</label>${hint(source, `${label}的来源`)}</div>
        <textarea id="self-contact-${name}" data-self-contact-field="${name}" rows="${name === "note" ? 4 : 5}" maxlength="2000"
          ${state.loading || state.busy || !state.contactSection ? " disabled" : ""}>${esc(current ?? "")}</textarea></div>`;
    }).join("");
    const contactPanel = state.contactSection ? `<section class="self-contact-settings" aria-label="该用户私聊的主动联系设置">
      <header class="self-contact-heading"><h4>主动联系</h4><span>${esc(name)}的私聊</span></header>
      <div class="self-contact-fields">${contactControls}</div>
      <footer class="self-relationship-actions"><span>${state.contactDirty.size ? `${state.contactDirty.size} 项未保存`
        : state.loading ? "正在读取…" : "已同步"}</span><div class="self-save-actions wb-save-context">${hint(`保存到：${api.roleLabel(role)} 与 ${name}的私聊。Bot：${account}。`)}<button type="button" class="button small primary" title="${esc(`保存到：${api.roleLabel(role)} 与 ${name}的私聊`)}"
          data-self-relationship-action="save-contact"${state.contactDirty.size && !state.busy && !state.loading ? "" : " disabled"}>
          ${state.busy && state.contactPending ? "保存中…" : "保存"}</button></div></footer>
    </section>` : "";
    const affectState = state.affectSection?.state || {};
    const affectTemp = state.affectSection?.temperature || {};
    const affectMilestone = state.affectSection?.milestone || null;
    const affectSpill = state.affectSection?.spill || {};
    const affectEnabled = affectCurrentValue("enabled");
    const affectShowMilestone = affectCurrentValue("show_milestone");
    const affectSpillEnabled = affectCurrentValue("emotional_spill_enabled");
    const affectHalfLife = affectCurrentValue("positive_half_life_minutes");
    const affectPanel = state.affectSection ? `<section class="self-affect-settings" aria-label="互动情绪与关系弧光">
      <header class="self-contact-heading"><h4>互动情绪与关系弧光</h4><span>仅作本轮语气底色 · 不影响聊天缓存</span></header>
      <div class="self-affect-summary">
        <span class="self-affect-pill" data-affect-tier="${esc(affectTemp.tier || "neutral")}"><b>回复温度</b>${esc(affectTemp.tier_label || "平稳自然")}</span>
        <span class="self-affect-pill"><b>互动情绪</b>${esc(affectState.affect_label_zh || "平稳")}</span>
        ${affectShowMilestone && affectMilestone ? `<span class="self-affect-pill is-milestone" title="${esc(affectMilestone.tone_hint || "")}"><b>关系阶段</b>第 ${esc(affectMilestone.stage_index)} 阶 · ${esc(affectMilestone.title)}</span>` : ""}
        ${affectSpill.active ? `<span class="self-affect-pill is-spill"><b>轻柔外溢</b>待自然流露</span>` : ""}
      </div>
      ${affectShowMilestone && affectMilestone?.tone_hint ? `<p class="self-affect-note">阶段参考：${esc(affectMilestone.tone_hint)}（只读里程碑展示，不设任何权限门槛）</p>` : ""}
      <div class="self-affect-fields">
        <div class="self-contact-switch"><label><input type="checkbox" data-self-affect-field="enabled"${affectEnabled ? " checked" : ""} aria-label="开启互动情绪温度"${state.loading || state.busy ? " disabled" : ""}><span><strong>开启互动情绪温度</strong><small>随近期对话温和起伏，道歉哄劝会渐进软化</small></span></label></div>
        <div class="self-contact-switch"><label><input type="checkbox" data-self-affect-field="show_milestone"${affectShowMilestone ? " checked" : ""} aria-label="展示关系里程碑徽章"${state.loading || state.busy ? " disabled" : ""}><span><strong>展示关系里程碑</strong><small>记录 9 阶熟稔过程，不锁住任何功能</small></span></label></div>
        <div class="self-contact-switch"><label><input type="checkbox" data-self-affect-field="emotional_spill_enabled"${affectSpillEnabled ? " checked" : ""} aria-label="轻柔情绪外溢"${state.loading || state.busy ? " disabled" : ""}><span><strong>轻柔情绪外溢</strong><small>默认关闭；受委屈时可在说说或主动消息中含蓄流露小心情</small></span></label></div>
        <label class="self-relationship-field self-affect-select"><span>情绪自然回落节奏<small>一段时间不聊后，情绪慢慢回到平稳状态</small></span>
          <select data-self-affect-field="positive_half_life_minutes"${state.loading || state.busy ? " disabled" : ""}>
            <option value="60"${affectHalfLife <= 60 ? " selected" : ""}>1 小时（回落较快）</option>
            <option value="90"${affectHalfLife > 60 && affectHalfLife <= 105 ? " selected" : ""}>1.5 小时（自然推荐）</option>
            <option value="120"${affectHalfLife > 105 ? " selected" : ""}>2 小时（余韵更长）</option>
          </select>
        </label>
      </div>
      <footer class="self-relationship-actions"><span>${state.affectDirty.size ? `${state.affectDirty.size} 项未保存`
        : state.loading ? "正在读取…" : "已同步"}</span><div class="self-save-actions wb-save-context"><button type="button" class="button small" data-self-relationship-action="reset-affect"${state.busy || state.loading ? " disabled" : ""}>${state.busy && state.affectResetPending ? "抚平中…" : "抚平当前情绪"}</button><button type="button" class="button small primary" data-self-relationship-action="save-affect"${state.affectDirty.size && !state.busy && !state.loading ? "" : " disabled"}>${state.busy && state.affectPending ? "保存中…" : "保存"}</button></div></footer>
    </section>` : "";
    const waiting = state.loading && !state.section
      ? `<p class="self-relationship-empty" role="status">正在读取关系资料…</p>` : "";
    const actions = `<footer class="self-relationship-actions"><span>${state.dirty.size ? `${state.dirty.size} 项未保存` : state.loading ? "正在读取…" : "已同步"}</span><div class="self-save-actions wb-save-context">${hint(`保存到：${api.roleLabel(role)} 与 ${name}的关系。Bot：${account}。`)}<button type="button" class="button small primary" title="${esc(`保存到：${api.roleLabel(role)} 与 ${name}的关系`)}" data-self-relationship-action="save"${state.dirty.size && state.section && !state.busy && !state.loading ? "" : " disabled"}>${state.busy ? "保存中" : "保存"}</button></div></footer>`;
    root.innerHTML = `${identity}${error}${message}${waiting}<div class="self-relationship-fields">${controls}</div>${actions}${affectPanel}${contactPanel}`;
    window.lucide?.createIcons();
  }

  function errorText(error) {
    return affectErrorLabels[error?.code] || product().errorLabel?.(error?.code) || error?.message || "读取失败，请重新读取后重试。";
  }

  async function readProfile(ticket, person) {
    try {
      const result = await product().request("GET", "acquaintance/settings", {
        subject_id: person.subject_id, ...routeOf(person),
      });
      if (ticket !== state.ticket || state.person !== person) return;
      state.section = result.sections?.profile || null;
      state.contactSection = result.sections?.contact || null;
      state.affectSection = result.sections?.affect || null;
      if (!state.section) throw new Error("核心用户关系资料暂不可读取。");
      state.drafts = {...state.section.settings};
      state.contactDrafts = {...(state.contactSection?.settings || {})};
      state.affectDrafts = {...(state.affectSection?.settings || {})};
      state.dirty.clear();
      state.contactDirty.clear();
      state.affectDirty.clear();
      state.fieldErrors = {};
      state.pending = null;
      state.contactPending = null;
      state.affectPending = null;
      state.affectResetPending = null;
    } catch (error) {
      if (ticket === state.ticket) state.error = errorText(error);
    }
  }

  async function readDirectory() {
    const api = product();
    const role = api.role();
    const owner = api.roleTarget?.();
    const ticket = ++state.ticket;
    state.loading = true;
    state.error = "";
    state.message = "";
    state.failed = false;
    render();
    try {
      const directory = await api.acquaintanceDirectory();
      if (ticket !== state.ticket) return;
      const matching = (directory.persons || []).filter(person => person.private_target === true
        && person.role_id === role?.role_id && person.bot_id === owner?.bot_id
        && person.identity_tier === "core");
      const byRoute = new Map();
      for (const person of matching) {
        const existing = byRoute.get(routeKey(person));
        if (!existing || person.settings_available === true && !existing.settings_available)
          byRoute.set(routeKey(person), person);
      }
      state.people = [...byRoute.values()].sort((a, b) =>
        String(a.display_name || a.native_account_id).localeCompare(String(b.display_name || b.native_account_id), "zh-CN"));
      const selected = state.people.find(person => routeKey(person) === state.selectedKey)
        || (state.people.length === 1 ? state.people[0] : null);
      state.person = selected || null;
      state.selectedKey = selected ? routeKey(selected) : "";
      state.section = null;
      state.contactSection = null;
      state.affectSection = null;
      state.dirty.clear();
      state.contactDirty.clear();
      state.affectDirty.clear();
      state.drafts = {};
      state.contactDrafts = {};
      state.affectDrafts = {};
      state.fieldErrors = {};
      state.pending = null;
      state.contactPending = null;
      state.affectPending = null;
      state.affectResetPending = null;
      if (selected?.settings_available === true) await readProfile(ticket, selected);
      else if (selected) state.error = "该核心用户没有当前角色下可编辑的私聊资料。";
    } catch (error) {
      if (ticket === state.ticket) state.error = errorText(error);
    } finally {
      if (ticket === state.ticket) {
        state.loading = false;
        render();
      }
    }
  }

  async function save() {
    const person = state.person;
    const section = state.section;
    if (state.busy || state.loading || !person || !section || !state.dirty.size) return;
    const changes = Object.fromEntries([...state.dirty].map(name => [name, state.drafts[name]]));
    const fingerprint = JSON.stringify(changes);
    if (state.pending?.fingerprint !== fingerprint)
      state.pending = {fingerprint, key: operationKey()};
    const ticket = state.ticket;
    state.busy = true;
    state.message = "";
    render();
    try {
      const result = await product().request("POST", "acquaintance/settings", {
        operation_key: state.pending.key,
        subject_id: person.subject_id,
        route: routeOf(person),
        sections: {profile: {edit_token: section.edit_token, changes}},
      });
      if (ticket !== state.ticket) return;
      state.section = result.sections?.profile || section;
      state.drafts = {...state.section.settings};
      state.dirty.clear();
      state.fieldErrors = {};
      state.pending = null;
      state.error = "";
      state.message = "关系资料已保存，之后的私聊会自动按这些信息相处。";
      state.failed = false;
    } catch (error) {
      if (ticket === state.ticket) {
        const rawFieldErrors = error?.details?.field_errors;
        if (rawFieldErrors && typeof rawFieldErrors === "object" && !Array.isArray(rawFieldErrors)) {
          const nextErrors = {};
          for (const [key, msg] of Object.entries(rawFieldErrors)) {
            const shortKey = key.includes(".") ? key.split(".").pop() : key;
            if (msg) nextErrors[shortKey] = String(msg);
          }
          state.fieldErrors = nextErrors;
          const entries = Object.entries(nextErrors);
          state.error = entries.length
            ? `有 ${entries.length} 项内容需要调整：${entries.slice(0, 2).map(([, msg]) => msg).join("；")}。其余内容已保留。`
            : errorText(error);
        } else {
          state.fieldErrors = {};
          state.error = errorText(error);
        }
        state.failed = true;
      }
    } finally {
      if (ticket === state.ticket) {
        state.busy = false;
        render();
      }
    }
  }

  async function saveContact() {
    const person = state.person;
    const section = state.contactSection;
    if (state.busy || state.loading || !person || !section || !state.contactDirty.size) return;
    const changes = Object.fromEntries([...state.contactDirty].map(name => [name, state.contactDrafts[name]]));
    const fingerprint = JSON.stringify(changes);
    if (state.contactPending?.fingerprint !== fingerprint)
      state.contactPending = {fingerprint, key: operationKey()};
    const ticket = state.ticket;
    state.busy = true;
    state.message = "";
    render();
    try {
      const result = await product().request("POST", "acquaintance/settings", {
        operation_key: state.contactPending.key,
        subject_id: person.subject_id,
        route: routeOf(person),
        sections: {contact: {edit_token: section.edit_token, changes}},
      });
      if (ticket !== state.ticket) return;
      state.contactSection = result.sections?.contact || section;
      state.contactDrafts = {...state.contactSection.settings};
      state.contactDirty.clear();
      state.contactPending = null;
      state.error = "";
      state.message = "该私聊窗口的主动联系设置已保存。";
      state.failed = false;
    } catch (error) {
      if (ticket === state.ticket) {
        state.error = errorText(error);
        state.failed = true;
      }
    } finally {
      if (ticket === state.ticket) {
        state.busy = false;
        render();
      }
    }
  }

  async function saveAffect() {
    const person = state.person;
    const section = state.affectSection;
    if (state.busy || state.loading || !person || !section || !state.affectDirty.size) return;
    const changes = Object.fromEntries([...state.affectDirty].map(name => [name, state.affectDrafts[name]]));
    if (typeof changes.positive_half_life_minutes === "number") {
      changes.negative_half_life_minutes = Math.min(720, Math.max(60, Math.round(changes.positive_half_life_minutes * 4 / 3)));
    }
    const fingerprint = JSON.stringify(changes);
    if (state.affectPending?.fingerprint !== fingerprint)
      state.affectPending = {fingerprint, key: operationKey()};
    const ticket = state.ticket;
    state.busy = true;
    state.message = "";
    render();
    try {
      const result = await product().request("POST", "acquaintance/settings", {
        operation_key: state.affectPending.key,
        subject_id: person.subject_id,
        route: routeOf(person),
        sections: {affect: {edit_token: section.edit_token, changes}},
      });
      if (ticket !== state.ticket) return;
      state.affectSection = result.sections?.affect || section;
      state.affectDrafts = {...(state.affectSection?.settings || {})};
      state.affectDirty.clear();
      state.affectPending = null;
      state.error = "";
      state.message = "互动情绪与关系弧光设置已保存。";
      state.failed = false;
    } catch (error) {
      if (ticket === state.ticket) {
        state.error = errorText(error);
        state.failed = true;
      }
    } finally {
      if (ticket === state.ticket) {
        state.busy = false;
        render();
      }
    }
  }

  async function resetAffect() {
    if (state.busy || state.loading || !state.person || !state.affectSection || state.affectConfirming) return;
    const confirmFn = typeof window.CompanionConfirm === "function" ? window.CompanionConfirm : null;
    if (!confirmFn) return;
    const personName = state.person.display_name || state.person.native_account_id || "当前用户";
    state.affectConfirming = Promise.resolve(confirmFn({
      title: "抚平当前互动情绪",
      message: `确认将与「${personName}」当前的短暂互动情绪抚平回平稳状态吗？累计关系里程碑会完整保留，未保存的下方开关草稿也不会被提交。`,
      confirmText: "确认抚平",
      cancelText: "先不抚平",
      danger: false,
    })).then(ok => ok === true).finally(() => { state.affectConfirming = null; });
    const confirmed = await state.affectConfirming;
    if (!confirmed) return;
    const person = state.person;
    const section = state.affectSection;
    if (state.busy || state.loading || !person || !section) return;
    if (!state.affectResetPending) state.affectResetPending = {key: operationKey()};
    const ticket = state.ticket;
    state.busy = true;
    state.message = "";
    render();
    try {
      const result = await product().request("POST", "acquaintance/settings", {
        operation_key: state.affectResetPending.key,
        subject_id: person.subject_id,
        route: routeOf(person),
        sections: {affect: {edit_token: section.edit_token, changes: {reset_state: true}}},
      });
      if (ticket !== state.ticket) return;
      const preservedDrafts = {};
      for (const name of state.affectDirty) preservedDrafts[name] = state.affectDrafts[name];
      state.affectSection = result.sections?.affect || section;
      state.affectDrafts = {...(state.affectSection?.settings || {}), ...preservedDrafts};
      const nextDirty = new Set();
      for (const [name, value] of Object.entries(preservedDrafts)) {
        if (value !== affectSavedValue(name)) nextDirty.add(name);
      }
      state.affectDirty = nextDirty;
      state.affectPending = null;
      state.affectResetPending = null;
      state.error = "";
      state.message = "当前互动情绪已抚平回平稳状态。";
      state.failed = false;
    } catch (error) {
      if (ticket === state.ticket) {
        state.error = errorText(error);
        state.failed = true;
      }
    } finally {
      if (ticket === state.ticket) {
        state.busy = false;
        render();
      }
    }
  }

  function updateAffectField(input) {
    const name = input.dataset.selfAffectField;
    const next = input.type === "checkbox" ? input.checked : Number(input.value);
    state.affectDrafts[name] = next;
    const baseline = affectSavedValue(name);
    if (next === baseline) state.affectDirty.delete(name);
    else state.affectDirty.add(name);
    state.affectPending = null;
    const saveButton = state.root?.querySelector('[data-self-relationship-action="save-affect"]');
    if (saveButton) saveButton.disabled = !state.affectDirty.size || !state.affectSection || state.busy || state.loading;
    const count = state.root?.querySelector(".self-affect-settings .self-relationship-actions>span");
    if (count) count.textContent = state.affectDirty.size ? `${state.affectDirty.size} 项未保存` : "已同步";
  }

  function updateContactField(input) {
    const name = input.dataset.selfContactField;
    const next = input.type === "checkbox" ? input.checked : input.value;
    state.contactDrafts[name] = next;
    if (next === (state.contactSection?.settings?.[name] ?? (input.type === "checkbox" ? false : "")))
      state.contactDirty.delete(name);
    else state.contactDirty.add(name);
    state.contactPending = null;
    const saveButton = state.root?.querySelector('[data-self-relationship-action="save-contact"]');
    if (saveButton) saveButton.disabled = !state.contactDirty.size || !state.contactSection || state.busy || state.loading;
    const count = state.root?.querySelector(".self-contact-settings .self-relationship-actions>span");
    if (count) count.textContent = state.contactDirty.size ? `${state.contactDirty.size} 项未保存` : "已同步";
  }

  function bind(root) {
    root.addEventListener("focusin", event => window.CompanionWorkbench.scopeHintReset(event));
    root.addEventListener("focusout", event => window.CompanionWorkbench.scopeHintReset(event));
    root.addEventListener("pointerover", event => window.CompanionWorkbench.scopeHintReset(event));
    root.addEventListener("pointerout", event => window.CompanionWorkbench.scopeHintReset(event));
    root.addEventListener("keydown", event => window.CompanionWorkbench.scopeHintKeydown(event));
    root.addEventListener("input", event => {
      const contact = event.target.closest?.("[data-self-contact-field]");
      if (contact && contact.type !== "checkbox") { updateContactField(contact); return; }
      const input = event.target.closest?.("[data-self-relationship-field]");
      if (!input) return;
      const name = input.dataset.selfRelationshipField;
      state.drafts[name] = input.value;
      if (state.fieldErrors?.[name]) {
        delete state.fieldErrors[name];
        const row = input.closest?.(".self-relationship-field");
        row?.classList?.remove("is-invalid");
        row?.querySelector?.(".self-relationship-field-error")?.remove?.();
        input.removeAttribute?.("aria-invalid");
      }
      if (input.value === (state.section?.settings?.[name] ?? "")) state.dirty.delete(name);
      else state.dirty.add(name);
      state.pending = null;
      const saveButton = root.querySelector('[data-self-relationship-action="save"]');
      if (saveButton) saveButton.disabled = !state.dirty.size || !state.section || state.busy || state.loading;
      const count = root.querySelector(".self-relationship-actions>span");
      if (count) count.textContent = state.dirty.size ? `${state.dirty.size} 项未保存` : "已同步";
    });
    root.addEventListener("change", async event => {
      const affect = event.target.closest?.("[data-self-affect-field]");
      if (affect) { updateAffectField(affect); return; }
      const contact = event.target.closest?.("[data-self-contact-field]");
      if (contact) { updateContactField(contact); return; }
      const picker = event.target.closest?.("[data-self-core-picker]");
      if (!picker) return;
      const person = state.people.find(item => routeKey(item) === picker.value);
      picker.value = state.selectedKey;
      if (!person || person === state.person || !await confirmChanges()) return;
      state.person = person;
      state.selectedKey = routeKey(person);
      state.section = null;
      state.contactSection = null;
      state.affectSection = null;
      state.dirty.clear();
      state.contactDirty.clear();
      state.affectDirty.clear();
      state.drafts = {};
      state.contactDrafts = {};
      state.affectDrafts = {};
      state.fieldErrors = {};
      state.pending = null;
      state.contactPending = null;
      state.affectPending = null;
      state.affectResetPending = null;
      state.error = "";
      state.message = "";
      const ticket = ++state.ticket;
      state.loading = true;
      render();
      if (person.settings_available === true) {
        void readProfile(ticket, person).finally(() => {
          if (ticket === state.ticket) {
            state.loading = false;
            render();
          }
        });
      } else {
        state.error = "该核心用户没有当前角色下可编辑的私聊资料。";
        state.loading = false;
        render();
      }
    });
    root.addEventListener("click", event => {
      if (window.CompanionWorkbench.scopeHintClick(event)) return;
      const action = event.target.closest?.("[data-self-relationship-action]")?.dataset.selfRelationshipAction;
      if (action === "reload") void confirmChanges().then(ok => { if (ok) return readDirectory(); });
      if (action === "save") void save();
      if (action === "save-contact") void saveContact();
      if (action === "save-affect") void saveAffect();
      if (action === "reset-affect") void resetAffect();
    });
  }

  function mount(root) {
    if (!root) return;
    if (state.root !== root) {
      state.root = root;
      bind(root);
    }
    const role = product().role();
    const owner = product().roleTarget?.();
    const roleKey = JSON.stringify([role?.role_id || "", owner?.bot_id || ""]);
    if (roleKey !== state.roleKey) {
      state.roleKey = roleKey;
      ++state.ticket;
      state.loading = false;
      state.busy = false;
      state.selectedKey = "";
      state.person = null;
      state.section = null;
      state.contactSection = null;
      state.affectSection = null;
      state.people = [];
      state.dirty.clear();
      state.contactDirty.clear();
      state.affectDirty.clear();
      state.drafts = {};
      state.contactDrafts = {};
      state.affectDrafts = {};
      state.fieldErrors = {};
      state.pending = null;
      state.contactPending = null;
      state.affectPending = null;
      state.affectResetPending = null;
      if (role) void readDirectory();
      else render();
    } else render();
  }

  document.addEventListener("companion:relationship-profile-updated", () => {
    if (!state.person || !state.root?.isConnected || isDirty() || state.busy) return;
    const ticket = ++state.ticket;
    state.loading = true;
    render();
    void readProfile(ticket, state.person).finally(() => {
      if (ticket === state.ticket) {
        state.loading = false;
        render();
      }
    });
  });
  window.CompanionSelfRelationship = {mount, isDirty, changedFields, saveBeforeLeave, discardChanges};
})();
