"use strict";
window.CompanionStatePage = (() => {
  const HOST = "astrbot_plugin_private_companion";
  const PREFIX = "/" + HOST + "/";
  const phaseNames = {menstrual:"经期", follicular:"卵泡期", pre_ovulation:"排卵前", ovulation:"排卵期",
    luteal:"黄体期", pms:"经前期", recovery:"恢复期"};
  const errors = {
    dashboard_identity_required:"请从已登录的 AstrBot 管理界面打开陪伴小屋。",
    staging_not_initialized:"角色数据尚未就绪，请在「账号与会话」保存角色映射；已保存可重新读取状态。",
    staging_host_terminated:"插件已停止，请重新打开拓展页。",
    core_access_required:"当前账号没有角色状态管理权限。",
    state_not_enabled:"请先在状态设置中启用状态维护。",
    state_not_bound:"当前角色尚未绑定状态工作区，请核对账号与人格映射。",
    record_revision_conflict:"状态已变化，请重新读取后再试。",
    state_view_stale:"页面状态版本已过时，请先点「刷新状态」后再试。",
    authorization_denied:"当前账号缺少操作授权，请核对权限后重试。",
    state_command_invalid:"请求参数无效，请刷新页面后再试。",
    state_storage_unavailable:"状态存储暂不可用，请稍后重试。",
    plugin_web_internal_error:"面板服务暂时异常，请稍后重试。",
    binding_revoked:"管理账号的授权已撤销。", binding_rebound:"管理账号的绑定已变化，请重新进入。",
    page_request_invalid:"目标目录请求无效，请重新打开页面。", bridge_unavailable:"页面还没有接上 AstrBot。若这是从管理界面打开的插件页，刷新一次通常就好；若反复出现，请确认插件已启用。",
    bridge_timeout:"未收到状态确认，请刷新核对。", invalid_response:"服务返回的数据不完整，请刷新核对。",
  };
  const presentationReasons = {
    presentation_disabled:"开关已关闭", presence_port_missing:"未安装 QQ 展示端口", host_not_running:"角色尚未运行或已停止",
    authorization_denied:"当前窗口缺少展示授权", binding_revoked:"当前身份授权已撤销", binding_rebound:"当前身份绑定已变化",
    role_binding_changed:"当前角色绑定已变化，请重新打开页面",
    multiple_presence_owners:"同一 QQ 账号有多个展示窗口，请保留一个窗口启用自定义短状态",
    presence_plan_conflict:"当前有多个带公开文案的日程重叠，请核对日程",
    presence_calendar_partial:"当前日程未完整读取，暂不选择公开文案", presence_no_public_wording:"当前没有显式公开文案",
    presence_context_unbound:"当前会话正在自动准备", typing_batch_suppressed:"本轮确认失败或未知，已停止自动刷新",
    typing_turn_closed:"当前会话的回复已结束", presence_changed:"发送前公开文案已变化",
    presence_scope_mismatch:"原账号或收件人与请求不一致", presence_transport_unavailable:"原账号的 QQ 连接不可用",
    presence_authorization_changed:"发送前授权或平台环境未通过复核", presence_wording_invalid:"公开文案需为 1–8 个字",
    presence_action_rejected:"平台拒绝了展示请求", presence_ack_unknown:"平台未返回可确认的结果",
    presence_interrupted:"请求被中断，结果需要人工核对", typing_failed:"输入提示未获得可确认的结果",
    blocked_role_mode:"角色模拟处于离开或忙碌，已自动回退为在线（不自动切换 QQ 离开或忙碌）",
    state_presence_priority_invalid:"展示优先策略需为自定义短状态优先或在线状态优先",
  };
  const e = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const when = value => value && Number.isFinite(Date.parse(value))
    ? new Date(value).toLocaleString("zh-CN", {hour12:false}) : "未安排";
  const clockLabel = value => {
    try { return new Date(value).toLocaleTimeString("zh-CN", {hour12:false}); }
    catch { return ""; }
  };
  const reason = code => errors[code] || (code ? "当前状态未能确认，请刷新核对。" : "暂时无法读取角色状态。请刷新核对。");
  let root = null, bridge = null, version = 0, timer = null, refreshNoticeTimer = null, data = null, editor = null, calendarEditor = null, backgroundLoading = false;
  let section = "state", activeFeature = null, pendingEditor = null, lastPaintedFeature = null, suppressEditorEmit = false;
  let settingsOpen=false,settingsReturnFeature=null,settingsReturnFocus=null;
  let mainSlot=null,settingsDialogHost=null,settingsDialogHeader=null,settingsDialogBody=null,lastSettingsHeaderHtml="";
  function withSuppressedEditorEmit(fn) {
    suppressEditorEmit=true;
    try { return fn(); }
    finally { suppressEditorEmit=false; }
  }
  function useLiveDom() {
    return Boolean(
      root
      &&typeof document!=="undefined"
      &&typeof document.createElement==="function"
      &&typeof root.appendChild==="function"
    );
  }
  function ensureSlots() {
    if(!useLiveDom())return false;
    if(!mainSlot||mainSlot.parentNode!==root) {
      root.innerHTML="";
      mainSlot=document.createElement("div");
      mainSlot.className="state-page-main-slot";
      root.appendChild(mainSlot);
    }
    if(!settingsDialogHost||settingsDialogHost.parentNode!==root) {
      settingsDialogHost=document.createElement("dialog");
      settingsDialogHost.id="state-home-settings";
      settingsDialogHost.className="state-home-settings state-config-page";
      settingsDialogHost.setAttribute("aria-labelledby","state-home-settings-title");
      settingsDialogHeader=document.createElement("header");
      settingsDialogHeader.className="state-home-settings-header";
      settingsDialogBody=document.createElement("div");
      settingsDialogBody.className="state-home-settings-body";
      settingsDialogHost.appendChild(settingsDialogHeader);
      settingsDialogHost.appendChild(settingsDialogBody);
      settingsDialogHost.addEventListener("cancel",event=>{event.preventDefault();closeSettings();});
      settingsDialogHost.addEventListener("click",event=>{
        if(event.target!==settingsDialogHost)return;
        const box=settingsDialogHost.getBoundingClientRect();
        if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)closeSettings();
      });
      lastSettingsHeaderHtml="";
      root.appendChild(settingsDialogHost);
    }
    return true;
  }
  function escapeAttr(value) {
    return globalThis.CSS?.escape?.(value)||String(value).replace(/["\\]/g,"\\$&");
  }
  function captureFocusTarget(container) {
    const active=typeof document!=="undefined"?document.activeElement:null;
    if(!container||!active||!container.contains?.(active))return null;
    if(active.id)return {kind:"id",value:active.id};
    const field=active.dataset?.stateField||active.getAttribute?.("data-state-field");
    if(field)return {kind:"field",value:field};
    const edit=active.dataset?.stateEdit||active.getAttribute?.("data-state-edit");
    if(edit)return {kind:"edit",value:edit};
    if(active.hasAttribute?.("data-state-close-home-settings"))return {kind:"close"};
    return null;
  }
  function restoreFocusTarget(container,token) {
    if(!container||!token)return;
    const node=token.kind==="id"?container.querySelector(`#${escapeAttr(token.value)}`)
      :token.kind==="field"?container.querySelector(`[data-state-field="${escapeAttr(token.value)}"]`)
        :token.kind==="edit"?container.querySelector(`[data-state-edit="${escapeAttr(token.value)}"]`)
          :token.kind==="close"?container.querySelector("[data-state-close-home-settings]")
            :null;
    node?.focus?.({preventScroll:true});
  }
  const CYCLE_PHASE_FIELD_RE=/^cycle_(menstrual|follicular|pre_ovulation|ovulation|luteal|pms)_(energy|mood|prompt)$/;

  /* 状态页切换到其它工作区时会被卸载。最近一次成功状态只在当前页面
     内存保留并按角色/会话隔离，返回时先显示旧读数，后台再核对最新状态。 */
  const stateByScope = new Map();
  let stateScopeKey = "";
  function currentStateScope() {
    try { return window.CompanionProduct?.scopeKey?.() || "default"; } catch (_) { return "default"; }
  }
  function rememberState() {
    if (!data || !stateScopeKey || (!data.catalog && !data.status)) return;
    stateByScope.set(stateScopeKey, {...data, loading:false, error:false, notice:""});
  }

  function blank() { return {catalog:null,target:-1,role:-1,windowSelected:false,status:null,cursor:"",includeHistory:false,loading:false,manualRefreshing:false,error:false,notice:"",ready:false,
    pendingMaintenance:null,maintenanceSubmitting:false,planningSubmitting:false}; }
  function target() { return data?.catalog?.targets[data.target]; }
  function role() { return target()?.roles[data.role]; }
  function visibleStatus(result) {
    if(data.windowSelected)return result;
    const settings={...result.settings},effective={...result.effective},diagnostics={...result.presentation_diagnostics};
    delete settings.typing_enabled;delete settings.typing_refresh_seconds;delete effective.typing_enabled;delete diagnostics.typing;
    return {...result,settings,effective,presentation_diagnostics:diagnostics,edit_token:null,contact:null,
      presentation:Object.fromEntries(Object.entries(result.presentation||{}).filter(([key])=>!key.startsWith("typing:")))};
  }
  function personaLabel() { return window.CompanionProduct?.roleLabel?.(role()) || "当前角色"; }
  /* 同 memory-page.js：桥要插件相对路径，所以切掉插件目录名。 */
  function endpoint() {
    const path = role()?.state_api;
    if (typeof path !== "string" || !path.startsWith(PREFIX)) throw Object.assign(new Error("invalid_response"),{code:"invalid_response"});
    const relative = path.slice(PREFIX.length);
    if (!relative || relative.split("/").some(part => !part || part === "." || part === "..") || /[?#%\\:]/.test(relative)) {
      throw Object.assign(new Error("invalid_response"),{code:"invalid_response"});
    }
    return relative;
  }
  async function bounded(promise) {
    let timeout;
    try { return await Promise.race([promise,new Promise((_,reject)=>{timeout=setTimeout(()=>reject(Object.assign(new Error("bridge_timeout"),{code:"bridge_timeout"})),15000);})]); }
    finally { clearTimeout(timeout); }
  }
  /* 后端把机器码放在信封的 message 上（页面桥只转发 message），取码要同时看
     data.code 与 message，不能只认前者。 */
  const CODE = /^[a-z][a-z0-9_]{2,60}$/;
  const codeOf = wrapped => wrapped?.data?.code
    || (CODE.test(wrapped?.message || "") ? wrapped.message : "") || "";
  async function api(method,path,body) {
    const response = await bounded(method === "GET" ? bridge.apiGet(path,body) : bridge.apiPost(path,body));
    const wrapped = ["ok","error"].includes(response?.status) && response?.data !== undefined ? response : ["ok","error"].includes(response?.data?.status) && response?.data?.data !== undefined ? response.data : null;
    if (wrapped?.status === "error") {const code=codeOf(wrapped)||"invalid_response";throw Object.assign(new Error(code),{code,confirmed:true});}
    const value = wrapped ? wrapped.data : response;
    if (!value || typeof value !== "object" || Array.isArray(value)) throw Object.assign(new Error("invalid_response"),{code:"invalid_response"});
    return value;
  }
  function live(ticket) { return ticket === version && root?.isConnected; }
  function stopTimer() { clearTimeout(timer); timer = null; }
  function clearRefreshNoticeTimer() { clearTimeout(refreshNoticeTimer); refreshNoticeTimer = null; }
  function notice(message,error=false) { clearRefreshNoticeTimer(); data.notice=message; data.error=error; }
  function statusLabel(status) {
    return ({active:"运行中",disabled:"状态维护未启用",unknown:"尚无状态记录",unavailable:"当前状态不可用"})[status] || "角色状态";
  }
  function valueLabel(value,enabled=true) { return !enabled ? "未启用" : value == null || value === "" ? "尚未记录" : String(value); }
  function phaseLabel(status) {
    const settings=status.settings||{}, state=status.state||{}, timeline=state.cycle_timeline;
    if (!settings.cycle_enabled) return "未启用";
    if (!timeline) return state.state === "unavailable" ? "暂不可读取" : "尚无阶段记录";
    if (timeline.applicability === "not_applicable") return "不适用";
    if (timeline.applicability !== "applicable") return "尚未定位";
    const phase=phaseNames[timeline.phase]||"周期阶段";
    return Number.isInteger(timeline.phase_day)&&Number.isInteger(timeline.phase_days)
      ? `${phase} · 第 ${timeline.phase_day} / ${timeline.phase_days} 天` : phase;
  }
  function metric(name,value,detail="") {
    return `<article class="state-metric"><span>${name}</span><strong>${e(value)}</strong>${detail?`<small>${e(detail)}</small>`:""}</article>`;
  }
  function stateGauge(name,value,detail="",tone="accent") {
    const known=!(value==null||value===""),numeric=typeof value==="number"&&Number.isFinite(value);
    const label=!known?"尚未记录":numeric?`${value} / 100`:String(value);
    const meter=numeric?`<div class="state-gauge-track" aria-hidden="true"><i style="width:${Math.max(0,Math.min(100,value))}%"></i></div>`
      :known?"":'<div class="state-gauge-track is-unmeasured" aria-hidden="true"></div>';
    return `<article class="state-gauge ${tone}${!known?" is-unknown":known&&!numeric?" is-qualitative":""}"><div class="state-gauge-head"><span>${name}</span><strong>${e(label)}</strong></div>${meter}<small>${e(detail||"暂无可用记录")}</small></article>`;
  }
  const moodAxes = {joy:"喜", anger:"怒", sorrow:"哀", fear:"惧"};
  const moodOrder = ["joy", "anger", "sorrow", "fear"];
  function moodText(mood) {
    return typeof mood === "string" ? mood : mood?.description || "";
  }
  function moodNumbers(mood) {
    return moodOrder.map(key=>`${moodAxes[key]} ${mood[key]}`).join(" · ");
  }
  function moodDetail(status) {
    const mood=status.state?.values?.mood, dynamics=status.state?.mood_dynamics;
    if (!moodEnabled(status) || !mood || typeof mood !== "object") return "";
    const reference=dynamics?.reference;
    const fallback=reference?`无新互动时的回落参考：${moodOrder.map(key=>`${moodAxes[key]} ${reference[key]}`).join(" · ")}`:"";
    const marks=[moodNumbers(mood),`基线 ${mood.baseline}`,mood.intensity||null,dynamics?.neutral?"处于中性带":null,
      dynamics?.cross_window?"跨窗口共享本体":null].filter(Boolean).join(" · ");
    return [marks,fallback].filter(Boolean).join("；");
  }
  function moodEnabled(status) { return !!status?.settings?.mood_enabled; }
  const featureTones={
    energy:"ok",health:"ok",location:"ok",patrol:"ok",
    hunger:"warn",busy:"warn",weather:"warn",
    cycle:"risk",
    sleep:"accent",mood:"accent",planning:"accent",datetime:"accent",presentation:"accent",
  };
  const narrativeFeatures=new Set(["hunger","health","mood","sleep","busy","location"]);
  function moodAxesMarkup(status) {
    const mood=status.state?.values?.mood;
    if(!moodEnabled(status)||!mood||typeof mood!=="object")return "";
    const axes=moodOrder.filter(key=>typeof mood[key]==="number"&&Number.isFinite(mood[key]));
    if(!axes.length)return "";
    const maxVal=Math.max(10,...axes.map(key=>mood[key]));
    const chips=axes.map(key=>{
      const num=mood[key];
      const pct=Math.max(0,Math.min(100,(num/maxVal)*100));
      return `<div class="state-mood-axis" data-axis="${key}"><span class="state-mood-axis-label">${moodAxes[key]}</span><span class="state-mood-axis-track" aria-hidden="true"><i style="width:${pct.toFixed(1)}%"></i></span><b class="state-mood-axis-val">${e(num)}</b></div>`;
    }).join("");
    const meta=[mood.baseline!=null?`基线 ${mood.baseline}`:"",mood.intensity||"",status.state?.mood_dynamics?.neutral?"中性带":""].filter(Boolean);
    return `<div class="state-mood-axes" aria-label="心情四维读数">${chips}</div>${meta.length?`<div class="state-mood-tags">${meta.map(tag=>`<span>${e(tag)}</span>`).join("")}</div>`:""}`;
  }
  function sleepProjectionState(status) {
    const sleeping = status?.body_sleep?.state === "sleeping";
    const sleepStart = Date.parse(status?.body_sleep?.started_at || "");
    const stateUpdated = Date.parse(status?.state?.updated_at || "");
    const displayProjection = status?.state?.sleep_display_projection || status?.body_sleep?.display_projection || null;
    const preBedtimeStale = Boolean(
      sleeping && (
        status?.body_sleep?.pre_bedtime_state_stale === true
        || status?.state?.pre_bedtime_state_stale === true
        || displayProjection?.stale === true
        || (Number.isFinite(sleepStart) && Number.isFinite(stateUpdated) && stateUpdated < sleepStart)
      )
    );
    return {sleeping, preBedtimeStale, displayProjection};
  }
  function isPlanningFailure(status) {
    const planning = status?.planning;
    if (!planning?.enabled || !planning?.calendar_enabled || planning.running) return false;
    const dailyState = planning.daily_result?.state;
    return ["failed","expired","dead_letter","cancelled","uncertain","blocked","deferred"].includes(dailyState);
  }
  function planningRegenerateBarMarkup(status, {compact = false} = {}) {
    const settings = status?.settings || {}, planning = status?.planning;
    const continuous = settings.schedule_simulation_mode === "continuous";
    const failure = isPlanningFailure(status);
    const running = Boolean(planning?.running || data?.planningSubmitting);
    if (compact && !failure && !data?.planningSubmitting) return "";
    if (!settings.calendar_enabled || continuous || (!settings.planning_enabled && !failure)) return "";
    const busy = Boolean(data?.loading || data?.planningSubmitting || planning?.running || editor?.busy);
    const label = data?.planningSubmitting ? "正在重新规划…" : planning?.running ? "规划进行中…" : "重新生成日程";
    const hint = failure
      ? "当日日程规划未完成，可一键重新生成，或在私聊发送「重新生成日程」。"
      : "可一键触发当日日程重新规划，也可在私聊发送「重新生成日程」。";
    return `<div class="state-planning-retry${failure ? " is-warning" : ""}${compact ? " is-compact" : ""}" data-state-planning-retry>
      <div class="state-planning-retry-copy">
        <strong>${failure ? "当日日程尚未生成完成" : "手动重新生成今日日程"}</strong>
        <span>${e(hint)}</span>
      </div>
      <button type="button" class="memory-button state-planning-retry-btn${running ? " is-busy" : ""}" id="${compact ? "state-dashboard-regenerate-plan" : "state-regenerate-plan"}" data-state-regenerate-plan ${busy ? 'disabled aria-busy="true"' : ""}>
        <i data-lucide="${running ? "loader-circle" : "refresh-cw"}" aria-hidden="true"></i>
        <span>${label}</span>
      </button>
    </div>`;
  }
  function workspaceOverview(status,feature) {
    const settings=status.settings||{},state=status.state||{},values=state.values||{};
    const timeline=state.cycle_timeline;
    const {preBedtimeStale,displayProjection}=sleepProjectionState(status);
    const moodOverviewVal=!settings.mood_enabled?"未启用"
      :preBedtimeStale?(displayProjection?.mood||"安睡中")
      :values.mood&&typeof values.mood==="object"
        ?moodText(values.mood)||moodNumbers(values.mood):moodText(values.mood)||"尚未记录";
    const moodOverviewDetail=preBedtimeStale?"当前处于睡眠期间，入睡前心情记录已暂存，醒来后自动更新。":moodDetail(status);
    const content={
      energy:{label:"当前能量",value:settings.energy_enabled===false?"未启用":typeof values.energy==="number"&&Number.isFinite(values.energy)?`${values.energy} / 100`:valueLabel(values.energy),detail:""},
      health:{label:"当前健康感受",value:valueLabel(values.health,settings.enabled&&settings.health_enabled!==false),detail:""},
      hunger:{label:"当前饥饿感受",value:valueLabel(values.hunger,settings.enabled&&settings.hunger_enabled!==false),detail:""},
      cycle:{label:"当前阶段",value:phaseLabel(status),detail:timeline?.cycle_day?`周期第 ${timeline.cycle_day} / ${timeline.cycle_days} 天；时长调整从下一轮起采用。`:""},
      mood:{label:"当前心情",value:moodOverviewVal,detail:moodOverviewDetail},
      patrol:{label:"巡视安排",value:settings.daily_state_patrol_enabled?`每天 ${settings.daily_state_patrol_time||"未设时刻"}`:"未启用",detail:`使用角色本地时区；记录保留 ${settings.daily_state_patrol_retention_days??"未提供"} 天。`},
    }[feature];
    if(!content)return "";
    const runningOn=feature==="energy"?!!settings.enabled&&settings.energy_enabled!==false
      :feature==="health"?!!settings.enabled&&!!settings.health_enabled
        :feature==="hunger"?!!settings.enabled&&!!settings.hunger_enabled
          :feature==="cycle"?!!settings.cycle_enabled
            :feature==="mood"?!!settings.mood_enabled
              :!!settings.daily_state_patrol_enabled;
    const running=feature==="energy"?!settings.enabled?"后台维护已关闭":settings.energy_enabled===false?"能量模拟已关闭":"能量模拟已启用"
      :feature==="health"?!settings.enabled?"后台维护未启用":settings.health_enabled?"健康模拟已启用":"健康模拟已关闭"
        :feature==="hunger"?!settings.enabled?"后台维护未启用":settings.hunger_enabled?"饥饿模拟已启用":"饥饿模拟已关闭"
          :feature==="cycle"?settings.cycle_enabled?"周期模拟已启用":"周期模拟未启用"
            :feature==="mood"?settings.mood_enabled?"心情模拟已启用":"心情模拟未启用"
              :settings.daily_state_patrol_enabled?"每日巡视已启用":"每日巡视未启用";
    const summary=window.CompanionStateMaintenance?.actionSummary(feature==="energy"?"intensity":feature,status,String)||"查看当前设置";
    const rows=feature==="cycle"
      ?[["运行状态",running,runningOn?"on":"off"],["阶段模式",`${settings.cycle_mode==="six_phase"?"六阶段":"基础三阶段"} · 周期共 ${Object.keys(window.CompanionStateMaintenance?.phases||{}).reduce((sum,key)=>sum+Number(settings[`cycle_${key}_days`]||0),0)} 天`],["周期时区",`${settings.cycle_timezone||"尚未配置"} · ${{natural:"自然定位",unknown:"暂不定位",first_day:"从第 1 天开始"}[settings.cycle_initialization]||"定位方式待确认"}`],["状态更新时间",state.updated_at?when(state.updated_at):"尚无记录","time"]]
      :[["运行状态",running,runningOn?"on":"off"],[feature==="mood"?"动力学参数":"配置摘要",summary],["状态更新时间",state.updated_at?when(state.updated_at):"尚无记录","time"]];
    const extra=feature==="energy"&&settings.energy_enabled!==false&&typeof values.energy==="number"&&Number.isFinite(values.energy)
      ?`<meter min="0" max="100" value="${Math.max(0,Math.min(100,values.energy))}" aria-label="当前能量 ${e(values.energy)} / 100"></meter>`
      :feature==="mood"?moodAxesMarkup(status):"";
    return overviewMarkup(feature,content.label,content.value,content.detail,rows,extra);
  }
  function overviewMarkup(feature,label,value,detail,rows=[],extra="") {
    const text=String(value??"");
    const kind=narrativeFeatures.has(feature)||text.length>14?"narrative":"metric";
    const tone=featureTones[feature]||"accent";
    return `<section class="state-workspace-overview${rows.length?"":" state-workspace-overview-readonly"}" data-value-kind="${kind}" data-feature-tone="${tone}" aria-label="${e(featureInfo[feature]?.[0]||"状态")}当前情况"><div class="state-workspace-current"><span>${e(label)}</span><strong>${e(value)}</strong>${extra}${detail?`<small>${e(detail)}</small>`:""}</div>${rows.length?`<dl>${rows.map(([key,rowValue,rowTone])=>`<div${rowTone?` data-row-tone="${e(rowTone)}"`:""}><dt>${e(key)}</dt><dd>${e(rowValue)}</dd></div>`).join("")}</dl>`:""}</section>`;
  }
  function relatedSettings(cards) {
    return `<nav class="state-config-related" aria-label="相关设置"><h4>相关设置</h4>${cards.map(([title,description,icon,attribute])=>`<button type="button" class="state-config-link" ${attribute}><i data-lucide="${icon}" aria-hidden="true"></i><span><strong>${title}</strong><small>${description}</small></span><i data-lucide="chevron-right" aria-hidden="true"></i></button>`).join("")}</nav>`;
  }
  function sleepMarkup(status) {
    const plan=status.sleep_schedule||{}, execution=status.body_sleep;
    const variation=Number(plan.variation_minutes||0);
    const planned=plan.enabled ? `${e(plan.time||"未设定")}${variation?` · 自然浮动 ±${e(variation)} 分钟`:""} · ${e(plan.timezone||"")} · ${e(plan.duration_minutes)} 分钟` : "自动睡眠日程未启用";
    const rhythmLabels={awake:"清醒",sleepy:"逐渐困倦",winding_down:"准备休息",sleeping:"睡眠中",interrupted:"睡眠中断",recovering:"醒来恢复"};
    const rhythm=plan.rhythm;
    const phys=plan.physiology||{};
    const rawDebt=rhythm?.sleep_debt_minutes ?? phys.sleep_debt_minutes ?? execution?.sleep_debt_minutes;
    const debtMin=typeof rawDebt==="number"&&Number.isFinite(rawDebt)?Math.max(0,Math.round(rawDebt)):0;
    const rawPressure=rhythm?.sleep_pressure ?? phys.sleep_pressure ?? execution?.sleep_pressure;
    const physParts=[];
    if(debtMin>0)physParts.push(`欠睡 ${debtMin} 分钟`);
    if(typeof rawPressure==="number"&&Number.isFinite(rawPressure))physParts.push(`睡眠压力 ${Math.round(rawPressure)}/100`);
    const rhythmText=rhythm?.phase ? `${rhythmLabels[rhythm.phase]||"节律观察中"}${rhythm.basis==="execution_receipt"?" · 执行回执":" · 作息参考"}${physParts.length?` · ${physParts.join(" · ")}`:""}` : "尚无节律参考";
    const executor=!plan.enabled ? "未安排" : plan.executor_state === "available"
      ? `${e(window.CompanionProduct?.executorLabel?.(plan) || "已选定私聊窗口")}${plan.executor_is_current?"（当前窗口）":""}`
      : "暂无有效授权窗口";
    const actual=execution?.state === "sleeping" ? `睡眠中 · 计划醒来 ${when(execution.planned_wake_at)}`
      : execution?.state === "awake" ? `最近一次睡眠已结束 · ${when(execution.ended_at)}`
        : execution?.state === "interrupted" ? `睡眠中断${execution.wake_until?` · 清醒宽限至 ${when(execution.wake_until)}`:""}` : "当前没有进行中的睡眠";
    return `<section id="state-sleep-schedule" class="state-sleep-summary"><header><h4>睡眠作息</h4></header>
      <dl><div><dt>日程</dt><dd>${planned}</dd></div><div><dt>执行窗口</dt><dd>${executor}</dd></div>
      <div><dt>下次入睡 / 计划醒来</dt><dd>${plan.next_sleep_at?`${when(plan.next_sleep_at)} / ${when(plan.next_wake_at)}`:"未安排"}</dd></div>
      <div><dt>节律阶段</dt><dd>${e(rhythmText)}</dd></div><div><dt>当前执行</dt><dd>${actual}</dd></div></dl></section>`;
  }
  function presentationMarkup(status,{receiptsOnly=false}={}) {
    const receipts=status.presentation||{};
    const diagnostics=status.presentation_diagnostics, settings=status.settings||{}, effective=status.effective||{};
    const explain=code=>presentationReasons[code]||reason(code);
    const configured=option=>!settings[option]?"开关已关闭":effective[option]?.allowed
      ?"已开启 · 授权通过":effective[option]?.reason?`已开启 · ${explain(effective[option].reason)}`:"已开启 · 授权待核对";
    const priority=diagnostics?.priority||settings.presence_priority||"custom_first";
    const priorityLabel=priority==="online_first"?"在线状态优先于自定义短状态":"自定义短状态优先于在线状态";
    const shadowedText=by=>({calendar_plan:"当前由日程公开文案接管展示",custom_status:"当前由自定义短状态优先展示",
      online_status:"当前由在线状态优先展示",native_reply:"当前由真实回复恢复在线优先"})[by]||"";
    /* 三条通道的 idle 含义不同，且被另一路遮蔽时直接标出接管来源。 */
    const activity=(value,channel="custom")=>{
      if(!value)return "尚无运行诊断";
      if(value.state==="idle"&&value.shadowed_by)return [shadowedText(value.shadowed_by),value.reason?explain(value.reason):null].filter(Boolean).join(" · ");
      const idle={typing:"当前会话没有进行中的回复",online:"当前无待上报在线状态",custom:"暂无待展示文案"};
      const labels={
        typing:{waiting:"等待刷新任务",refreshing:"刷新任务运行中",suppressed:"本轮已停止刷新"},
        online:{waiting:"等待上报在线状态",recorded:"相同状态已有请求记录，不自动重发",deduplicated:"账号已有相同状态记录，不重复请求"},
        custom:{waiting:"等待处理当前文案",recorded:"相同文案已有请求记录，不自动重发",deduplicated:"账号已有相同文案记录，不重复请求"},
      }[channel]||{};
      return [value.state==="idle"?idle[channel]:labels[value.state]
        ||({disabled:"未启用",unavailable:"展示端口不可用",blocked:"当前条件未满足",paused:"展示已暂停"})[value.state]||"状态待核对",
        value.reason?explain(value.reason):null].filter(Boolean).join(" · ");
    };
    const typing=diagnostics?.typing, custom=diagnostics?.custom_status, online=diagnostics?.online_status;
    const basis=value=>({calendar_plan:"当前日程的公开文案",role_simulation:"角色模拟的公开文案",
      native_reply:"真实回复恢复在线",blocked_role_mode:"安全策略回退在线"})[value]||"公开文案";
    /* 在线模式的四个档位与适配层的映射一致（delivery 侧 status 10/30/50/40）。 */
    const onlineMode=value=>({online:"在线",away:"离开",busy:"忙碌",invisible:"隐身"})[value]||value;
    const configuration=`<dl class="state-presentation-settings">${data.windowSelected?`<div><dt>正在输入 · ${e(configured("typing_enabled"))}</dt>
      <dd>${e(activity(typing,"typing"))}</dd><dd class="state-presentation-note">配置刷新间隔：${e(typing?.refresh_seconds??settings.typing_refresh_seconds??"未提供")} 秒</dd></div>`:'<div><dt>正在输入 · 未选择私聊窗口</dt><dd>请选择当前角色的私聊窗口查看和设置。</dd></div>'}
      <div><dt>在线状态 · ${e(configured("online_status_enabled"))}</dt><dd>${e(activity(online,"online"))}</dd>
      ${online?.desired?.mode?`<dd class="state-presentation-note">待展示：${e(onlineMode(online.desired.mode))} · ${e(basis(online.desired.basis))}</dd>`:""}
      <dd class="state-presentation-note">与自定义短状态共用同一路：同一时刻只报一种；日程里写了公开文案时以日程为准，其余时段当前策略为${e(priorityLabel)}。</dd></div>
      <div><dt>自定义短状态 · ${e(configured("presence_enabled"))}</dt><dd>${e(activity(custom))}</dd>
      ${custom?.desired?`<dd class="state-presentation-note">待展示：${e(custom.desired.wording)} · ${e(basis(custom.desired.basis))}</dd>`:""}</div></dl>`;
    const items=Object.entries(receipts).filter(([,result])=>result&&typeof result==="object");
    /* 回复确认按账号存一份，三种通道共用它；标名字要靠请求内容本身，
       不能只看 key——否则在线状态的确认会被写成「自定义短状态」，
       而请求文案一栏对模式类的请求是空的（没有 wording 字段）。 */
    const channelName=(key,result)=>key.startsWith("typing:")?"正在输入"
      :result?.desired?.mode?"在线状态":"自定义短状态";
    const desiredText=result=>result.desired?.wording
      ?`${e(result.desired.wording)} · ${e(basis(result.desired.basis))}`
      :result.desired?.mode?`${e(onlineMode(result.desired.mode))} · ${e(basis(result.desired.basis))}`:"";
    const label=(key,result)=>result.state==="unknown"?(key.startsWith("typing:")?"确认未知，本轮不再重试":"确认未知，相同文案不自动重发")
      :({accepted:"平台已受理",failed:"平台拒绝",not_started:"未发送（授权或环境未满足）",blocked:"展示被阻止，未发送"})[result.state]||"状态未识别";
    return `<section class="state-presentation${receiptsOnly?" state-config-group":""}"><header>${receiptsOnly?'<span class="state-config-index">02</span><div>':""}<h4>${receiptsOnly?"平台展示确认":"QQ 平台展示确认"}</h4>
      <p>受理确认不代表客户端当前展示状态。${diagnostics?.observed_at?`诊断时间：${when(diagnostics.observed_at)}`:""}</p>${receiptsOnly?"</div>":""}</header>
      ${receiptsOnly?"":configuration}${receipts.state==="preview"?"<p>当前为本地预览，未连接 QQ 展示能力。</p>":items.length?`<ul class="state-receipts">${items.map(([key,result],index)=>`<li>
        <strong>${e(channelName(key,result))}</strong><div><span class="state-receipt-result ${e(result.state)}">${e(label(key,result))}</span>
        <small class="state-receipt-detail">${result.recorded_at?`记录于 ${when(result.recorded_at)}`:"旧确认未记录时间"}${key.startsWith("typing:")?" · 仅保留本次插件运行记录":""}</small>
        ${result.code?`<small class="state-receipt-detail">${e(explain(result.code))}</small>`:""}
        ${desiredText(result)?`<small class="state-receipt-detail">请求内容：${desiredText(result)}</small>`:""}
        ${result.operation_state==="started"?"<small class=\"state-receipt-detail\">仅记录了请求开始，尚无完成确认；时间为开始记录时间。</small>":""}
        ${result.operation_id||result.batch_id?`<details class="state-receipt-reference" data-receipt="${e(result.operation_id||result.batch_id)}"><summary id="state-receipt-summary-${index}">查看执行详情</summary><p>执行结果：${e(label(key,result))}</p>${result.batch_id?"<p>关联当前会话的回复。</p>":""}</details>`:""}</div></li>`).join("")}</ul>`:"<p>尚无 QQ 展示确认。</p>"}</section>`;
  }
  const featureInfo={energy:["能量","battery-medium"],health:["健康","heart-pulse"],hunger:["饥饿","utensils"],
    sleep:["睡眠","moon-star"],cycle:["生理期","calendar-heart"],busy:["忙碌","briefcase-business"],
    location:["位置","map-pin"],mood:["心情","smile"],planning:["日程与规划","calendar-days"],weather:["天气感知","cloud-sun"],
    datetime:["时间与日期","calendar-clock"],patrol:["每日巡视","scan-heart"],presentation:["QQ 状态","radio-tower"]};
  const featureEditors={energy:"intensity",health:"health",hunger:"hunger",cycle:"cycle",mood:"mood",
    planning:"planning",weather:"weather",datetime:"datetime",patrol:"patrol",presentation:"settings"};
  /* 头部副标题：与「当前情况」的 detail 同源，落到设计稿 5 段骨架第 1 段。 */
  const featureSubtitles={
    energy:"日常精力随休息、活动与互动自然演化，可单独设置表达强度。",
    health:"记录角色自身的主观体感，仅作陪伴表达，不构成任何医学诊断。",
    hunger:"结合角色的生活节奏与活动变化，渐进调整进食表达。",
    sleep:"查看睡眠作息与当前睡眠状态，休息时如何回复可单独设置。",
    cycle:"周期模拟与阶段表达；精力偏移和氛围词只是趋势参考，不替角色下结论。",
    busy:"忙碌状态由日程形成，可设置忙碌时的回复方式。",
    location:"对话中记录的人格位置模拟，随人格在窗口间共享。",
    mood:"心情随互动变化并逐步回归基线，不记录聊天对象的情绪。",
    planning:"维护日程与公开文案计划，连续陪伴模式可在这里设置。",
    weather:"让长期安排参考所在地实况；天气凭据由宿主管理。",
    datetime:"查看角色当地时间与日期，设置小屋时区与对话历法背景。",
    patrol:"每天在设定时刻巡视角色状态，保留一段时间的记录。",
    presentation:"正在输入按当前私聊窗口，QQ 在线状态与自定义短状态按角色共享，需授权通过。",
  };
  /* 右端「生效范围」胶囊：与 workspaceOverview 的 scope 保持一致。 */
  const featureScopes={
    energy:"当前人格",health:"当前人格",hunger:"当前人格",sleep:"当前角色 · 共享作息",cycle:"当前人格 · 共享模拟",
    busy:"只读",location:"只读",mood:"当前人格 · 跨窗口共享",planning:"当前角色 · 私聊隔离",weather:"当前角色 · 私聊共享",datetime:"当前人格",patrol:"当前人格",presentation:"当前角色 · QQ 展示",
  };
  function openFeatureEditor(feature) {
    const kind=featureEditors[feature];
    if(kind)withSuppressedEditorEmit(()=>editor?.open(kind));
  }
  function dashboardItem(feature,label,value,icon,detail="",tone="") {
    const energy=feature==="energy"&&typeof value==="number";
    const description=[label,value,detail].filter(Boolean).join(" · ");
    return `<button type="button" id="state-status-${feature}" class="state-board-point ${tone}" data-state-feature="${feature}"
      aria-expanded="${activeFeature===feature}" aria-controls="state-feature-detail" aria-label="${e(description)}" title="${e(description)}">
      <i data-lucide="${icon}" aria-hidden="true"></i><span>${label}</span><strong>${e(energy?`${value} / 100`:value)}</strong>
      ${energy?`<meter min="0" max="100" value="${Math.max(0,Math.min(100,value))}" aria-label="能量 ${value} / 100"></meter>`:""}</button>`;
  }
  function formatProviderFailure(result) {
    const status=Number.isInteger(result?.http_status)?result.http_status:null;
    const provider=typeof result?.provider==="string"&&result.provider.trim()?result.provider.trim():"";
    const fallback=result?.fallback_attempted===true?"已尝试备用模型":"";
    const summary=status===429?"模型额度或频次受限"
      :status!=null&&status>=500&&status<=599?"上游模型服务暂时不可用"
      :status===401||status===403?"模型凭据或鉴权被拒"
      :status===404?"模型或接口地址不可用"
      :"模型请求失败";
    const meta=[status!=null?`HTTP ${status}`:"",provider,fallback].filter(Boolean).join(" · ");
    return meta?`${summary}（${meta}）`:`${summary}，请检查模型与备用模型配置`;
  }
  function maintenanceFeedback(status) {
    if(!status.settings?.enabled)return {label:"状态维护已关闭",tone:"is-pending",scheduled:false};
    if(status.host_state&&status.host_state!=="running")return {label:"状态维护已暂停",tone:"is-pending",scheduled:false};
    const result=status.maintenance?.result;
    const failed={expired:"上次维护已过期",failed:"上次维护失败",dead_letter:"上次维护失败",cancelled:"上次维护已取消",uncertain:"上次维护结果未确认"};
    const code=result?.code||result?.reason;
    if(result?.state==="queued")return {label:"已排队，等待后台执行…",tone:"is-pending",scheduled:true};
    if(result?.state==="waiting"&&["state_role_context_unavailable","state_context_unbound"].includes(code))return {
      label:"角色状态计划已保留，等待可信运行上下文",tone:"is-pending",scheduled:true};
    if(result?.state==="blocked") {
      const stage=({binding:"等待角色绑定",authorization:"权限检查",settings:"设置检查",schedule_refresh:"计划检查",budget:"预算检查"})[result.stage];
      const detail=CODE.test(code||"")?`（${code}）`:"";
      const hint=result.stage==="authorization"&&code==="authorization_denied"
        ?(status.settings?.maintenance_grant_scope==="role"
          ?"；请在本窗口把后台状态维护关掉再打开并保存"
          :"；请在本窗口把后台状态维护关掉再打开并保存，或把授权范围改为整个角色"):"";
      return {label:`状态维护预检未通过${stage?` · ${stage}`:""}${detail}${hint}`,tone:"is-warning",scheduled:true};
    }
    if(result?.state==="deferred")return {
      label:"状态维护等待本地预算"+(result.retry_at?` · ${when(result.retry_at)} 自动检查恢复`:" · 本地限制解除后自动恢复"),
      tone:"is-pending",scheduled:true};
    if(result?.state==="expired"&&code==="deadline_before_start")return {
      label:"上次维护未开始：等待后台执行席位超时",tone:"is-warning",scheduled:true};
    if(failed[result?.state]) {
      const detail=({timeout:"执行超时",worker_error:"执行出错",worker_lost:"执行任务失联",
        owner_unavailable:"原任务材料已不可用",state_foreground_active:"对话正在使用当前状态",
        model_budget_exhausted:"插件本地硬预算已触发，请查看治理与维护中的预算设置",
        model_budget_soft_deferred:"插件本地软限额已触发，等待下一轮维护",
        model_not_started:"模型请求未能发出，请检查模型与账号配置",
        model_usage_unknown:"模型调用未完成确认，可能超时或返回格式不符；保留上次状态",
        native_response_parse_failed:"模型返回格式无法解析，保留上次状态",
        provider_refused:"模型拒绝生成本次状态，保留上次状态",
        provider_request_failed:formatProviderFailure(result),
        response_contract_rejected:"模型返回格式不符合状态要求，保留上次状态",
        provider_wait_timed_out:"等待模型超时，保留上次状态"})[code];
      return {label:failed[result.state]+(detail?`：${detail}`:CODE.test(code||"")?`（${code}）`:""),tone:"is-warning",scheduled:true};
    }
    return {label:statusLabel(status.state?.state),tone:status.state?.state==="unknown"?"is-pending":"",scheduled:true};
  }
  function dashboardMarkup(status) {
    const values=status.state?.values||{},settings=status.settings||{};
    const maintenance=maintenanceFeedback(status);
    const routineDue=status.maintenance?.enabled!==false&&maintenance.scheduled?status.maintenance?.next_at:null;
    const reviewDeferred=Boolean(status.maintenance?.review_deferred_by_sleep);
    const reviewDue=status.maintenance?.review_due_at;
    const reviewTiming=reviewDeferred?"复核预约 醒后复核":reviewDue?`复核预约 ${when(reviewDue)}`:"";
    const timing=[routineDue?`下次例行更新 ${when(routineDue)}`:"",reviewTiming]
      .filter(Boolean).join(" · ");
    const {sleeping,preBedtimeStale,displayProjection}=sleepProjectionState(status);
    const updatedText=status.state?.updated_at
      ?`更新于 ${when(status.state.updated_at)}${sleeping?" · 睡眠期间快照暂停更新":""}`
      :(sleeping?"睡眠期间快照暂停更新":statusLabel(status.state?.state));
    const energy=settings.energy_enabled===false?"未启用":typeof values.energy==="number"&&Number.isFinite(values.energy)?values.energy:valueLabel(values.energy);
    const sleep=sleeping?"睡眠中":settings.enabled===false?"维护已关闭":settings.sleep_enabled===false?"未启用":valueLabel(values.sleep);
    const sleepMeta=sleeping?"实际睡眠回执 · 其余状态将在醒后刷新":`${settings.enabled===false||settings.sleep_enabled===false?"状态模拟未运行":"状态模拟已启用"} · ${status.sleep_schedule?.enabled?"自动作息已启用":"自动作息未启用"}`;
    const health=!settings.enabled?"维护已关闭":settings.health_enabled===false?"已关闭":valueLabel(values.health);
    const hunger=!settings.enabled?"维护已关闭":settings.hunger_enabled===false?"已关闭":valueLabel(values.hunger);
    const rawMood=values.mood;
    const mood=!settings.enabled?"维护已关闭":!settings.mood_enabled?"未启用"
      :preBedtimeStale?(displayProjection?.mood||"安睡中")
      :typeof rawMood==="string"?rawMood:rawMood?.description||"尚未记录";
    const moodMeta=preBedtimeStale?"入睡前记录暂存 · 醒后自动更新":"心情模拟设置";
    const busy=!settings.enabled?"维护已关闭":settings.busy_enabled===false?"未启用"
      :preBedtimeStale?(displayProjection?.busy||"休息中 · 暂不打扰")
      :valueLabel(values.busy,true);
    const busyMeta=preBedtimeStale?"睡眠期间暂不打扰 · 醒后刷新":"日程状态与忙碌处理";
    return `<section class="state-dashboard" aria-labelledby="state-dashboard-title">
      <header><div><span class="state-eyebrow">${e(personaLabel())}</span><h2 id="state-dashboard-title">状态看板</h2></div>
        <span class="state-dashboard-updated">${e(updatedText)}</span></header>
      <div class="state-dashboard-grid">
        ${dashboardItem("energy","能量",energy,"battery-medium",`表达强度 ${settings.humanized_state_intensity??50} / 100`,"tone-energy")}
        ${dashboardItem("health","健康",health,"heart-pulse","人格共享模拟","tone-health")}
        ${dashboardItem("hunger","饥饿",hunger,"utensils","人格共享模拟","tone-hunger")}
        ${dashboardItem("sleep","睡眠",sleep,"moon-star",sleepMeta,"tone-sleep")}
        ${dashboardItem("cycle","生理期",phaseLabel(status),"calendar-heart",settings.cycle_enabled?"人格共享模拟":"周期模拟未开启","tone-cycle")}
        ${dashboardItem("location","位置",valueLabel(values.location,settings.location_enabled!==false),"map-pin","对话中记录的人格位置","tone-location")}
        ${dashboardItem("mood","心情",mood,"smile",moodMeta,"tone-mood")}
        ${dashboardItem("busy","忙碌",busy,"briefcase-business",busyMeta,"tone-busy")}
      </div>
      <footer><span class="state-dashboard-status ${maintenance.tone}" role="status"><i aria-hidden="true"></i>${e(maintenance.label)}</span>
        <span>${e(timing)}</span></footer>
    </section>`;
  }
  function effectiveTimezoneInfo(status) {
    const valid = value => {
      if (typeof value !== "string" || !value.trim()) return "";
      const cleaned = value.trim();
      try { new Intl.DateTimeFormat("zh-CN", {timeZone:cleaned}); return cleaned; }
      catch { return ""; }
    };
    const policy = status?.timezone_policy || status?.sleep_schedule || null;
    const mode = String(policy?.timezone_mode || "").trim().toLowerCase();
    if (mode === "follow_user") {
      let localZone = "";
      try { localZone = valid(Intl.DateTimeFormat().resolvedOptions().timeZone); } catch {}
      const zone = valid(policy?.effective_role_timezone) || valid(policy?.user_timezone) || localZone || "Asia/Shanghai";
      return {zone, mode:"follow_user", label:"同频陪伴", detail:`同频陪伴（${zone}）`};
    }
    const zone = valid(policy?.effective_role_timezone) || valid(status?.settings?.planning_timezone) || "Asia/Shanghai";
    return {zone, mode:mode === "role_city" ? "role_city" : "", label:zone, detail:zone};
  }
  function extraButtons(status) {
    const settings=status.settings||{};
    const tz=effectiveTimezoneInfo(status);
    const zone=tz.zone;
    const local=options=>{try{return new Intl.DateTimeFormat("zh-CN",{timeZone:zone,...options}).format(new Date());}catch{return "时区待核对";}};
    const location=window.CompanionStateMaintenance?.weatherLocationParts(settings.planning_weather_location)?.name;
    const activePresentation=[settings.typing_enabled&&"正在输入",settings.online_status_enabled&&"在线状态",settings.presence_enabled&&"自定义短状态"].filter(Boolean);
    const effectiveCh=status.presentation_diagnostics?.effective_channel;
    const effectiveHint=effectiveCh==="custom_status"?"当前生效：自定义短状态":effectiveCh==="online_status"?"当前生效：在线状态":"";
    const presentationHelp=[activePresentation.length?activePresentation.join(" · "):"未开启展示通道",effectiveHint].filter(Boolean).join(" | ");
    const cards=[
      {name:"presentation",label:"QQ 状态",icon:"radio-tower",value:`${activePresentation.length} 项已开启`,help:presentationHelp},
      {name:"planning",label:"日程配置",icon:"calendar-days",value:settings.calendar_enabled?(settings.schedule_simulation_mode==="continuous"?"连续日程":"日程编排"):"日程已关闭",help:"规划方式 · 安排与公开文案"},
      {name:"weather",label:"天气",icon:"cloud-sun",value:settings.planning_weather_enabled?(location||"地点待配置"):"天气感知已关闭",help:"角色所在地 · 实况信息时效"},
      {name:"datetime",label:"时间与日期",icon:"calendar-clock",value:local({hour:"2-digit",minute:"2-digit",hourCycle:"h23"})+" · "+local({month:"long",day:"numeric",weekday:"long"}),help:tz.label+" · 日期背景"},
    ];
    return `<nav class="state-extra-nav" aria-label="日程与环境状态设置">${cards.map(({name,label,icon,value,help,action})=>
      `<button type="button" id="state-extra-${name}" class="state-extra-card" ${action||`data-state-feature="${name}" aria-expanded="${activeFeature===name}" aria-controls="state-feature-detail"`}><i data-lucide="${icon}" aria-hidden="true"></i><span class="state-extra-copy"><strong>${label}</strong><span>${e(value)}</span><small>${e(help)}</small></span><i class="state-extra-arrow" data-lucide="chevron-right" aria-hidden="true"></i></button>`).join("")}</nav>`;
  }
  function featurePanelMarkup(status,feature=activeFeature,{entering=false}={}) {
    if(!feature||!featureInfo[feature])return "";
    const [title,icon]=featureInfo[feature],values=status.state?.values||{},settings=status.settings||{};
    let body="";
    if(feature==="energy"){
      const cyclePhaseCopy=settings.cycle_mode==="basic"?"三阶段":settings.cycle_mode==="six_phase"?"六阶段":"各阶段";
      body=workspaceOverview(status,feature)+(editor?.markup({feature,related:relatedSettings([["生理期 · 周期精力偏移",`${cyclePhaseCopy}的精力偏移在「生理期」子页面里单独设置。`,"calendar-heart",'data-state-open-feature="cycle"']])})||"");
    }
    else if(feature==="sleep") {
      const plan=status.sleep_schedule||{},execution=status.body_sleep;
      const rhythmNames={awake:"清醒",sleepy:"逐渐困倦",winding_down:"准备休息",sleeping:"睡眠中",interrupted:"睡眠中断",recovering:"醒来恢复"};
      const current=execution?.state==="sleeping"?"睡眠中":execution?.state==="interrupted"?"睡眠中断":valueLabel(values.sleep,settings.enabled!==false&&settings.sleep_enabled!==false);
      const details=execution?.state==="sleeping"
        ? `计划醒来 ${when(execution.planned_wake_at)}；这是实际睡眠回执。`
        : execution?.state==="interrupted"
          ? `${execution.wake_until?`清醒宽限至 ${when(execution.wake_until)}；`:""}当前处于夜间中断宽限，宽限结束后按剩余睡眠时间决定续睡或结束。`
          : "状态模拟负责更新困意与主观睡眠感受；自动入睡按单独的角色作息执行，并记录睡眠回执。";
      const simulation=settings.enabled===false?"后台状态维护已关闭":settings.sleep_enabled===false?"未启用":"已启用";
      const schedule=plan.enabled?`${plan.time||"未设时刻"} 入睡 · ${plan.duration_minutes??"未提供"} 分钟`:"未启用";
      const phys=plan.physiology||{};
      const rawDebt=plan.rhythm?.sleep_debt_minutes ?? phys.sleep_debt_minutes ?? execution?.sleep_debt_minutes;
      const debtMin=typeof rawDebt==="number"&&Number.isFinite(rawDebt)?Math.max(0,Math.round(rawDebt)):0;
      const rawPressure=plan.rhythm?.sleep_pressure ?? phys.sleep_pressure ?? execution?.sleep_pressure;
      const physParts=[];
      if(debtMin>0||phys.has_sleep_history||execution)physParts.push(`欠睡 ${debtMin} 分钟`);
      if(typeof rawPressure==="number"&&Number.isFinite(rawPressure))physParts.push(`睡眠压力 ${Math.round(rawPressure)}/100`);
      if(typeof execution?.slept_minutes==="number"&&Number.isFinite(execution.slept_minutes)&&(execution.slept_minutes>0||execution.state==="sleeping"||execution.state==="interrupted")){
        const sleptMin=Math.max(0,Math.round(execution.slept_minutes));
        const targetMin=typeof execution?.target_minutes==="number"&&Number.isFinite(execution.target_minutes)&&execution.target_minutes>0?Math.round(execution.target_minutes):0;
        physParts.push(targetMin>0?`实睡 ${sleptMin} / 目标 ${targetMin} 分钟`:`实睡 ${sleptMin} 分钟`);
      }
      if(typeof execution?.interruptions==="number"&&execution.interruptions>0){
        const earlyIntr=typeof execution?.early_interruptions==="number"&&Number.isFinite(execution.early_interruptions)?Math.max(0,Math.round(execution.early_interruptions)):0;
        physParts.push(earlyIntr>0?`中断 ${execution.interruptions} 次（早醒 ${earlyIntr} 次）`:`中断 ${execution.interruptions} 次`);
      }
      const rhythmDetail=plan.rhythm?.phase
        ? `${rhythmNames[plan.rhythm.phase]||"节律观察中"} · ${plan.rhythm.basis==="execution_receipt"?"执行回执":"作息参考"}${debtMin>0?` · 欠睡 ${debtMin} 分钟`:""}`
        : "尚无节律参考";
      body=overviewMarkup(feature,"当前睡眠",current,details,[["睡眠状态模拟",simulation],["按角色作息自动入睡",schedule],["执行窗口",plan.executor_state==="available"?`${window.CompanionProduct?.executorLabel?.(plan)||"已选定私聊窗口"}${plan.executor_is_current?"（当前窗口）":""}`:plan.enabled?"暂无有效授权窗口":"自动作息未启用"],["时区与自然浮动",`${plan.timezone||"未提供"} · ±${plan.variation_minutes??0} 分钟`],["节律阶段",rhythmDetail],["生理负荷与欠睡",physParts.join(" · ")||"暂无生理记录"]]);
      body+=`<section class="state-config-group"><header><span class="state-config-index">01</span><div><h4>作息概览</h4><p>以下是当前生效的作息参数；就寝时刻与时长在「日记与生活」编辑。</p></div></header><dl class="state-config-readonly">${[["就寝时刻",plan.time||"尚未配置"],["睡眠时长",plan.duration_minutes!=null?`${plan.duration_minutes} 分钟`:"尚未配置"],["自然浮动",plan.variation_minutes!=null?`±${plan.variation_minutes} 分钟`:"尚未配置"],["作息时区",plan.timezone||"尚未配置"]].map(([label,value])=>`<div><dt>${label}</dt><dd>${e(value)}</dd></div>`).join("")}</dl><details class="state-config-sleep-timing" data-collapsible-id="state.sleep-timing"${window.CompanionCollapsibleState?.openAttr?.("state.sleep-timing",false)||""}><summary>查看下次入睡与执行详情</summary>${sleepMarkup(status)}</details></section>`;
      body+=relatedSettings([["日记与生活 · 睡眠与休息","编辑就寝时刻、睡眠时长与自然浮动。","book-open","data-state-open-life-sleep"],["开口闸门 · 睡眠时是否回复","睡眠中是否回复、如何回复，在「主动联系」里设置。","message-square",'data-state-gate="sleep"']]);
    } else if(feature==="busy") {
      const {preBedtimeStale,displayProjection}=sleepProjectionState(status);
      const busyValue=settings.busy_enabled===false?"未启用":preBedtimeStale?(displayProjection?.busy||"休息中 · 暂不打扰"):valueLabel(values.busy,true);
      const busyDesc=preBedtimeStale?"当前处于睡眠期间，忙碌状态暂不沿用睡前记录；醒来后将按最新日程自动刷新。":"忙碌状态参考已接受的日程；忙碌时如何回复单独设置。";
      body=overviewMarkup(feature,"当前状态",busyValue,busyDesc)
      +`<section class="state-config-note"><h4>为什么不能直接编辑</h4><p>忙碌是日程的产物。要改忙碌时段就改日程；要改忙碌时怎么回复，就去开口闸门。</p></section>`
      +relatedSettings([["日程与规划 · 查看日程","查看与编辑角色的日程安排、重复规则与例外。","calendar-days",'data-state-open-feature="planning"'],["开口闸门 · 忙碌时是否回复","忙碌中是否回复、如何回复，在「主动联系」里设置。","message-square",'data-state-gate="busy"']]);
    } else if(feature==="location")body=overviewMarkup(feature,"人格位置",valueLabel(values.location,settings.location_enabled!==false),"由对话内容自然形成，随人格在窗口间共享。")
      +`<section class="state-config-note"><h4>关于位置</h4><p>位置只在角色自己的语境里使用，不会读取或记录聊天对象的真实位置。</p></section>`;
    else if(feature==="planning") {
      const plan=status.planning,continuous=settings.schedule_simulation_mode==="continuous";
      const densityLabels={sparse:"简约留白",balanced:"均衡日常",full_day:"充实全天"};
      const densityText=densityLabels[settings.planning_density||"balanced"]||"均衡日常";
      const running=!settings.calendar_enabled?"角色日程已关闭":continuous?"对话时接续现有计划":!settings.planning_enabled?"自动规划已关闭":plan?.running?"正在规划":plan?"等待下次检查":"运行状态尚未提供";
      body=overviewMarkup(feature,"当前运行",running,"日程配置对同一角色的所有私聊生效，各私聊安排仍相互隔离。",[["所选模式",continuous?"连续日程（HDSI）":"日程编排"],["安排节奏",continuous?"接续已接受的计划；自动编排暂停":`${densityText} · 每天安排 · 提前 ${settings.planning_refine_minutes??"未提供"} 分钟细化`],["规划范围",`${settings.planning_horizon_days??"未提供"} 天 · 每次最多 ${settings.planning_max_items??"未提供"} 项`],["下次检查",plan?.next_check?when(plan.next_check):"尚未排程"]])
        +planningRegenerateBarMarkup(status);
      body+=(editor?.markup({feature,related:relatedSettings([
        ["时间与日期","配置小屋与日程时区。","clock",'data-state-open-feature="datetime"'],
        ["天气感知","长期安排会参考所在地天气；前往调整开关、地点与信息时效。","cloud-sun","data-state-open-weather"],
      ])})||"")+(editor?.plansMarkup?.()||"");
      body+=`<details class="state-config-diagnostics" data-collapsible-id="state.planning-diagnostics"${window.CompanionCollapsibleState?.openAttr?.("state.planning-diagnostics",false)||""}><summary>查看规划运行记录</summary>${window.CompanionStateMaintenance?.planningSummary(status,e)||""}</details>`;
    } else if(feature==="weather") {
      const location=window.CompanionStateMaintenance?.weatherLocationParts(settings.planning_weather_location)||{};
      body=overviewMarkup(feature,"天气参考",settings.planning_weather_enabled?`已开启${location.name?" · "+location.name:" · 地点待配置"}`:"已关闭",`信息沿用 ${settings.planning_weather_max_age_minutes??"未提供"} 分钟；超时会按授权重新读取。`,[["数据来源","在感知页配置和风 / Open-Meteo"],["角色天气地点",[location.name,location.alert_area].filter(Boolean).join(" · ")||"尚未配置"],["信息时效",`${settings.planning_weather_max_age_minutes??"未提供"} 分钟`],["状态更新时间",status.state?.updated_at?when(status.state.updated_at):"尚无记录"]])+(editor?.markup({feature,related:section==='weather'?'':relatedSettings([["数据源与和风凭据","配置天气源、API Host、JWT / API Key 和气象预警。","cloud-sun","data-state-source-settings"]])})||"");
    } else if(feature==="datetime") {
      const tz=effectiveTimezoneInfo(status);
      const zone=tz.zone;
      const local=options=>{try{return new Intl.DateTimeFormat("zh-CN",{timeZone:zone,...options}).format(new Date());}catch{return "时区待核对";}};
      const note=tz.mode==="follow_user"
        ?"当前为同频陪伴，按你的本地时区计算；对话日期背景在感知设置中维护。"
        :"按角色时区计算；对话日期背景在感知设置中维护。";
      body=overviewMarkup(feature,"当地时间与日期",local({hour:"2-digit",minute:"2-digit",hourCycle:"h23"})+" · "+local({year:"numeric",month:"long",day:"numeric",weekday:"long"}),note,[["当前生效时区",tz.detail],["日期来源","当前系统时间按时区换算"]])
        +(editor?.markup({feature,related:relatedSettings([["日期与历法背景","设置对话日期时区、日期开关、节假日、农历与节气。","calendar-days","data-state-date-settings"]])})||"");
    } else if(feature==="presentation") {
      const diag=status.presentation_diagnostics;
      const enabled=[settings.typing_enabled,settings.online_status_enabled,settings.presence_enabled].filter(Boolean).length;
      const priority=diag?.priority||settings.presence_priority||"custom_first";
      const priorityText=priority==="online_first"?"在线状态优先":"自定义短状态优先（默认）";
      const shadowedLabel=by=>({calendar_plan:"已开启 · 当前由日程公开文案接管",custom_status:"已开启 · 当前由自定义短状态优先展示",
        online_status:"已开启 · 当前由在线状态优先展示",native_reply:"已开启 · 当前由真实回复恢复在线优先"})[by]||"已开启 · 当前空闲";
      const channel=(name,value,kind="custom")=>{
        if(name==="typing_enabled"&&!data.windowSelected)return "未选择私聊窗口";
        if(!settings[name])return "开关已关闭";
        if(!status.effective?.[name]?.allowed)return `已开启 · ${presentationReasons[status.effective?.[name]?.reason]||"授权待核对"}`;
        if(!value)return "已开启 · 授权通过";
        if(value.state==="idle"&&value.shadowed_by)return [shadowedLabel(value.shadowed_by),value.reason?presentationReasons[value.reason]||reason(value.reason):null].filter(Boolean).join(" · ");
        const rec=kind==="online"?"相同状态已有请求记录":"相同文案已有请求记录";
        const dup=kind==="online"?"账号已有相同状态记录":"账号已有相同文案记录";
        const label=({idle:"已开启 · 当前空闲",waiting:"已开启 · 等待任务",refreshing:"已开启 · 刷新中",suppressed:"本轮已停止刷新",recorded:rec,deduplicated:dup,blocked:"当前条件未满足",paused:"已暂停",unavailable:"展示端口不可用"})[value.state]||"运行状态待确认";
        return [label,value.reason?presentationReasons[value.reason]||reason(value.reason):null].filter(Boolean).join(" · ");
      };
      const effectiveText=diag?.effective_channel==="custom_status"
        ?`自定义短状态${diag.custom_status?.desired?.wording?`（${diag.custom_status.desired.wording}）`:""}`
        :diag?.effective_channel==="online_status"
          ?`在线状态${diag.online_status?.desired?.mode?`（${({online:"在线",away:"离开",busy:"忙碌",invisible:"隐身"})[diag.online_status.desired.mode]||diag.online_status.desired.mode}）`:""}`
          :"当前无待上报状态";
      body=overviewMarkup(feature,"展示通道",`${enabled} 项开关已开启`,"受理确认只说明请求被平台接受，不代表客户端当前展示状态。",[["正在输入",channel("typing_enabled",diag?.typing,"typing")],["在线状态",channel("online_status_enabled",diag?.online_status,"online")],["自定义短状态",channel("presence_enabled",diag?.custom_status,"custom")],["状态优先策略",priorityText],["当前生效通道",effectiveText],["输入提示刷新间隔",data.windowSelected?`${settings.typing_refresh_seconds??"未提供"} 秒（取值 1–10）`:"未选择私聊窗口"],["诊断时间",diag?.observed_at?when(diag.observed_at):"尚无诊断记录"]])+(editor?.markup({feature,details:presentationMarkup(status,{receiptsOnly:true})})||"");
    } else body=workspaceOverview(status,feature)+(editor?.markup({feature})||"");
    const scopePill=featureScopes[feature]||"当前角色";
    const subtitle=featureSubtitles[feature]||"";
    const tone=featureTones[feature]||"accent";
    return `<section id="state-feature-detail" class="state-feature-detail state-config-page${entering?" is-entering":""}" data-state-config-feature="${feature}" data-feature-tone="${tone}" aria-labelledby="state-feature-title">
      <header><span class="state-feature-icon" aria-hidden="true"><i data-lucide="${icon}"></i></span><div class="state-feature-head-main">
          <span class="state-eyebrow">状态 · ${title}</span>
          <h3 id="state-feature-title">${title}</h3>
          ${subtitle?`<p class="state-feature-subtitle">${e(subtitle)}</p>`:""}
        </div>
        <div class="state-feature-head-aside">
          <span class="state-feature-scope-pill">${e(scopePill)}</span>
          <button type="button" class="state-feature-close" data-state-feature-close aria-label="收起${title}" title="收起详情" ${editor?.busy?"disabled":""}><i data-lucide="x" aria-hidden="true"></i></button>
        </div></header>
      <div class="state-feature-content">${body}</div>
    </section>`;
  }
  function syncSettingsButton() {
    const button=document.getElementById?.("state-settings-button");
    if(!button)return;
    button.disabled=!root?.isConnected||section!=="state"||!data?.status||data.loading||!!editor?.busy;
    button.setAttribute("aria-expanded",String(settingsOpen));
  }
  function homeSettingsHeaderMarkup() {
    return `<div class="state-home-settings-title"><span class="state-eyebrow">${e(personaLabel())} · 人格共享</span><h3 id="state-home-settings-title"><i data-lucide="settings-2" aria-hidden="true"></i><span>状态功能与首页展示</span></h3></div><button type="button" class="state-feature-close" data-state-close-home-settings aria-label="关闭" title="关闭" ${editor?.busy?"disabled":""}><i data-lucide="x" aria-hidden="true"></i></button>`;
  }
  function homeSettingsBodyMarkup() {
    return data?.status?editor?.markup({feature:"home"})||"":`<div class="state-home-settings-fallback"><p class="memory-notice" role="status">${e(data?.notice||"正在读取状态设置…")}</p><button type="button" class="memory-button" id="state-home-settings-refresh" ${data?.loading?"disabled":""}>重新读取状态</button></div>`;
  }
  function homeSettingsMarkup() {
    return `<dialog id="state-home-settings" class="state-home-settings state-config-page" aria-labelledby="state-home-settings-title">
      <header class="state-home-settings-header">${homeSettingsHeaderMarkup()}</header>
      <div class="state-home-settings-body">${homeSettingsBodyMarkup()}</div>
    </dialog>`;
  }
  /* 地址栏的落点：`#life/state/<feature>` 进来时只切图块，不打开编辑表单
     （打开表单是搜索落点的行为，见 openEditor）。 */
  function openFeature(feature) {
    if(!data?.status||data.loading||section!=="state"||!root?.isConnected||settingsOpen)return false;
    if(!featureInfo[feature])return false;
    if(editor&&!editor.discardIfPristine())return false;
    if(activeFeature===feature)return true;
    activeFeature=feature;
    openFeatureEditor(feature);
    render();schedule();
    return true;
  }
  function expandStateDetails(node) {
    if(!node)return;
    const nearest=node.closest?.("details");
    if(nearest)nearest.open=true;
    for(let parent=node.parentElement;parent;parent=parent.parentElement){
      if(parent.tagName==="DETAILS")parent.open=true;
    }
  }
  function highlightStateTarget(node) {
    if(!node)return;
    if(typeof window.CompanionSearchHighlight==="function"){window.CompanionSearchHighlight(node);return;}
    if(!node.classList)return;
    node.classList.remove("is-search-target");
    void node.offsetWidth;
    node.classList.add("is-search-target");
    const timer=setTimeout(()=>node.classList?.remove?.("is-search-target"),2400);
    timer?.unref?.();
  }
  function resolveStateKind(kind, field) {
    if(kind==="maintenance")return field==="hunger_enabled"?"hunger":"health";
    return kind;
  }
  function findStateField(field) {
    if(!root||!field)return null;
    const safe=globalThis.CSS?.escape?.(field)||String(field).replace(/["\\]/g,"\\$&");
    const direct=root.querySelector(`[data-state-field="${safe}"]`);
    if(direct)return direct;
    if(field==="planning_weather_location")
      return root.querySelector('#state-weather-location-name, [data-state-weather-location="name"]');
    return null;
  }
  function notifyStateToast(message) {
    if(!message)return;
    if(typeof window.CompanionToast==="function"){window.CompanionToast(message);return;}
    const node=typeof document!=="undefined"?document.querySelector?.("#toast"):null;
    if(node){
      node.textContent=message;
      node.classList?.add?.("show");
    }
  }
  /* 全局搜索的落地钩子：搜索命中 role.state 的某个字段时，先切到对应图块，
     再打开它的编辑表单（支持冷启动加载中排队、home 弹窗及 cycle 阶段子视图自动切换），
     最后展开祖先折叠块、居中滚动、聚焦并施加搜索目标脉冲高亮。 */
  function openEditor(kind, field) {
    const targetKind=resolveStateKind(kind,field);
    if(!targetKind)return false;
    if(!root?.isConnected||section!=="state"||!data?.status||data.loading){
      pendingEditor={kind:targetKind,field:field||""};
      return true;
    }
    pendingEditor=null;
    if(editor&&!editor.discardIfPristine()){
      notifyStateToast("当前状态编辑器有未保存改动，请先保存或放弃后再跳转。");
      return false;
    }
    if(targetKind==="home"){
      if(!settingsOpen){settingsReturnFeature=activeFeature;settingsReturnFocus=document.activeElement;}
      settingsOpen=true;activeFeature=null;
      withSuppressedEditorEmit(()=>editor?.open("home"));
    }else{
      if(settingsOpen){
        clearTimeout(settingsCloseTimer);settingsCloseTimer=null;
        const dialog=settingsDialogHost||root.querySelector("#state-home-settings");
        if(dialog?.open)dialog.close();
        settingsOpen=false;settingsReturnFeature=null;settingsReturnFocus=null;
      }
      const feature=Object.keys(featureEditors).find(name=>featureEditors[name]===targetKind)
        ||(Object.hasOwn(featureInfo,targetKind)?targetKind:null);
      if(feature)activeFeature=feature;
      withSuppressedEditorEmit(()=>editor?.open(targetKind));
      if(targetKind==="cycle"&&field){
        const phaseMatch=CYCLE_PHASE_FIELD_RE.exec(field);
        if(phaseMatch){
          window.CompanionStateMaintenance?.selectCycleView?.("expression");
          window.CompanionStateMaintenance?.selectPhase?.(phaseMatch[1]);
        }else if(field==="cycle_expression_prompt"||field==="reply_cycle_hint_mode"){
          window.CompanionStateMaintenance?.selectCycleView?.("expression");
        }else{
          window.CompanionStateMaintenance?.selectCycleView?.("plan");
        }
      }
    }
    render();schedule();
    if(!field)return true;
    const attempt=(tries=0)=>{
      const input=findStateField(field);
      if(input){
        expandStateDetails(input);
        const reduced=Boolean(document.body?.classList?.contains("reduce-motion")
          ||["low","off"].includes(document.documentElement?.dataset?.motion)
          ||window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
        const dialogScrollBody=input.closest?.(".state-home-settings .state-config-body, .state-home-settings-body");
        const hostDialog=input.closest?.("dialog");
        if(dialogScrollBody&&typeof dialogScrollBody.getBoundingClientRect==="function"&&typeof input.getBoundingClientRect==="function"){
          const bodyRect=dialogScrollBody.getBoundingClientRect();
          const inputRect=input.getBoundingClientRect();
          const targetTop=Math.max(0,dialogScrollBody.scrollTop+(inputRect.top-bodyRect.top)-(bodyRect.height-inputRect.height)/2);
          if(typeof dialogScrollBody.scrollTo==="function")dialogScrollBody.scrollTo({top:targetTop,behavior:reduced?"instant":"smooth"});
          else dialogScrollBody.scrollTop=targetTop;
          if(hostDialog)hostDialog.scrollTop=0;
        }else{
          input.scrollIntoView?.({block:"center",behavior:reduced?"instant":"smooth"});
          if(hostDialog)hostDialog.scrollTop=0;
        }
        input.focus?.({preventScroll:true});
        highlightStateTarget(input.closest?.("label, .state-field, .state-edit-field, .state-setting-row")||input);
        return;
      }
      if(tries<25)requestAnimationFrame(()=>attempt(tries+1));
    };
    requestAnimationFrame(()=>attempt());
    return true;
  }
  let settingsCloseTimer=null;
  function canAnimateSettingsDialog(dialog) {
    return Boolean(
      dialog
      &&typeof requestAnimationFrame==="function"
      &&typeof window.getComputedStyle==="function"
      &&!document.body?.classList?.contains("reduce-motion")
      &&document.documentElement?.dataset?.motion!=="off"
      &&!window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
    );
  }
  function openSettings(trigger) {
    if(!data?.status||data.loading||section!=="state"||!root?.isConnected)return;
    if(settingsCloseTimer){clearTimeout(settingsCloseTimer);settingsCloseTimer=null;settingsOpen=false;}
    if(settingsOpen)return;
    if(editor&&!editor.discardIfPristine())return;
    settingsReturnFeature=activeFeature;settingsReturnFocus=trigger||document.activeElement;
    settingsOpen=true;activeFeature=null;
    render();schedule();
  }
  function closeSettings() {
    if(!settingsOpen||settingsCloseTimer)return;
    if(editor&&!editor.discardIfPristine())return;
    const dialog=settingsDialogHost||root?.querySelector("#state-home-settings");
    const myTicket=version;
    const finalize=()=>{
      settingsCloseTimer=null;
      if(!live(myTicket))return;
      settingsOpen=false;activeFeature=settingsReturnFeature;settingsReturnFeature=null;
      render();schedule();
      if(settingsReturnFocus?.isConnected)settingsReturnFocus.focus({preventScroll:true});
      settingsReturnFocus=null;
    };
    if(dialog?.open){
      dialog.close();
      if(canAnimateSettingsDialog(dialog)){
        const delay=document.documentElement?.dataset?.motion==="low"?110:185;
        settingsCloseTimer=setTimeout(finalize,delay);
        return;
      }
    }
    finalize();
  }
  const capabilityLinks = {
    platform: {label:"消息平台", page:"host", action:"账号与会话"},
    voice: {label:"语音回复", page:"models", action:"模型与连接"},
    image: {label:"生图", page:"models", action:"模型与连接"},
    laya: {label:"Laya 决策", page:"decision", subtab:"laya", action:"Laya 控制中心"},
  };
  const capabilityStates = {ready:"正常", degraded:"降级", disabled:"未启用", unconfigured:"待配置"};

  function capabilityHealthMarkup(rows) {
    if (!Array.isArray(rows)) return "";
    const items = rows.flatMap(row => {
      if (!row || !Object.hasOwn(capabilityLinks, row.id) || !Object.hasOwn(capabilityStates, row.state)) return [];
      const {label, page, subtab, action} = capabilityLinks[row.id];
      const link = row.state === "ready" ? "" : `<button type="button" class="button small" data-go="manage" data-manage="${page}" ${subtab ? `data-manage-subtab="${subtab}"` : ""} aria-label="${e(label + "设置")}">${action}</button>`;
      return `<li data-capability="${row.id}" class="state-capability-item">
        <div class="state-capability-heading"><strong>${label}</strong><span data-capability-state="${row.state}">${capabilityStates[row.state]}</span></div>
        <p>${e(row.detail || "")}</p>${link}</li>`;
    });
    return items.length ? `<section class="state-capability-panel panel" aria-label="能力状态">
      <h3>能力状态</h3><ul>${items.join("")}</ul></section>` : "";
  }

  function render() {
    if (!root?.isConnected || !data) return;
    const status=data.status,roleTarget=target(),contactView=section==="contact",weatherView=section==="weather",patrolView=section==="patrol";
    if(role()?.state_api&&data.catalog)editor?.setScope({installation_id:data.catalog.installation_id,operator_id:data.catalog.operator_id,path:endpoint(),window_selected:data.windowSelected});
    else editor?.invalidate();
    editor?.setStatus(status,data.loading);
    if(!contactView&&editor?.requiredFeature) {
      const required=editor.requiredFeature;
      if(required==="home"){settingsOpen=true;activeFeature=null;}
      else activeFeature=required==="health"&&activeFeature==="hunger"?"hunger":required;
    }
    const liveDom=ensureSlots();
    const oldDialog=liveDom?settingsDialogHost:root.querySelector("#state-home-settings");
    const dialogScroll=(oldDialog?.querySelector(".state-config-body")||oldDialog?.querySelector(".state-home-settings-body"))?.scrollTop||0;
    const focusInDialog=liveDom?captureFocusTarget(settingsDialogHost):null;
    const focusInMain=liveDom?(focusInDialog?null:captureFocusTarget(mainSlot)):null;
    const focused=!liveDom&&root.contains(document.activeElement)?document.activeElement.id:null;
    const receiptHost=liveDom?mainSlot:root;
    const expanded=new Set([...receiptHost.querySelectorAll(".state-receipt-reference[open]")].map(item=>item.dataset.receipt));
    const available=!!role()?.state_api;
    const renderedFeature=data.ready&&available&&status&&!contactView
      ?(weatherView?"weather":patrolView?"patrol":activeFeature)
      :null;
    const featureEntering=Boolean(renderedFeature&&renderedFeature!==lastPaintedFeature);
    lastPaintedFeature=renderedFeature;
    let content;
    if (!data.ready) content=`<div class="panel state-empty">${data.loading?"正在读取授权目标…":"刷新目标后即可查看角色状态。"}</div>`;
    else if(contactView&&!data.windowSelected)content='<div class="panel state-empty">请先选择当前角色的私聊窗口，再查看联系安排。</div>';
    else if (!available) content=`<div class="panel state-empty"><h3>当前角色尚未绑定状态工作区</h3><p>请在账号与会话中核对 Bot 账号和人格映射。</p></div>`;
    else if (!status) content=`<div class="panel state-empty">${data.loading?"正在读取状态…":"尚未读取状态。"}</div>`;
    else if(contactView)content=editor?.markup({section:"contact"})||"";
    else if(weatherView)content=featurePanelMarkup(status,"weather",{entering:featureEntering});
    else if(patrolView)content=featurePanelMarkup(status,"patrol",{entering:featureEntering});
    else {
      const values=status.state?.values||{};
      const temporary=Array.isArray(values.conditions)&&values.conditions.length
        ?`<section class="state-conditions-inline"><h3>当前临时状态</h3><ul>${values.conditions.map(item=>`<li><strong>${e(item.kind)}</strong><span>${e(item.text)}</span><small>${item.expires_at?`记录至 ${when(item.expires_at)}`:"未设结束时间"}</small></li>`).join("")}</ul></section>`:"";
      content=`${dashboardMarkup(status)}${activeFeature==="planning"?"":planningRegenerateBarMarkup(status,{compact:true})}${extraButtons(status)}
        ${capabilityHealthMarkup(status.capability_health)}
        ${activeFeature?featurePanelMarkup(status,activeFeature,{entering:featureEntering}):""}${temporary}`;
    }
    const selectedScope=window.CompanionProduct?.selection?.();
    const accessScope=data.windowSelected&&roleTarget ? (window.CompanionProduct?.targetLabel?.(roleTarget) || "当前私聊窗口") : "未选择私聊窗口";
    const scopeMarkup=contactView?`<div class="panel memory-scope state-scope"><div class="state-scope-current"><span>当前会话</span><strong>${e(accessScope)}</strong><small>联系安排适用于当前会话。</small></div>${!selectedScope?`<button type="button" class="button small" data-go="manage" data-manage="host">去账号与会话选择</button>`:""}</div>`
      :"";
    const pending=data.pendingMaintenance,maintenanceOff=status?.settings?.enabled===false;
    const maintainDisabled=!status||data.loading||data.maintenanceSubmitting||editor?.busy;
    const maintainLabel=data.maintenanceSubmitting?"正在请求…":pending?"重试更新"
      :maintenanceOff?"前往设置":"立即更新";
    const maintainIcon=maintenanceOff?"settings-2":"sparkles";
    const noticeText=data.notice||(maintenanceOff?"状态维护已关闭，启用后才会生成新的状态记录。":"");
    const pageHint=contactView?"设置当前会话的联系频率与打扰边界。"
      :weatherView?"设置天气来源与时效，日程会参考所在地实况。"
      :patrolView?"设置每日巡视的时刻与保留时长。"
      :"点按任意状态查看设置；下方入口可调整 QQ 展示、日程、天气与时间。";
    const refreshLabel=data.manualRefreshing?"刷新中…":contactView?"刷新联系设置":weatherView?"刷新天气设置":patrolView?"刷新巡视设置":"刷新状态";
    const mainMarkup=`<div class="state-page-heading"><div><span class="state-badge">${contactView?"联系安排":weatherView?"天气感知":patrolView?"维护设置":"角色状态"}</span><p class="state-page-hint">${e(pageHint)}</p></div><div class="state-page-actions">${section==="state"?`<button type="button" class="memory-button state-maintain-button" id="state-maintain" ${maintainDisabled?"disabled":""} ${maintenanceOff?`title="在状态设置中启用后台状态维护"`:""}><i data-lucide="${maintainIcon}" aria-hidden="true"></i><span>${maintainLabel}</span></button>`:""}<button type="button" class="memory-button" id="state-refresh" title="重新读取当前状态" ${data.loading||editor?.busy?"disabled":""}>${refreshLabel}</button></div></div>
      ${scopeMarkup}<div class="memory-notice ${data.error?"error":""}" id="state-notice" role="status" aria-live="polite" ${noticeText?"":"hidden"}>${e(noticeText)}</div>${content}`;
    if(liveDom){
      mainSlot.innerHTML=mainMarkup;
      mainSlot.querySelectorAll(".state-receipt-reference").forEach(item=>{item.open=expanded.has(item.dataset.receipt);});
      if(settingsOpen&&!settingsCloseTimer){
        const nextHeaderHtml=homeSettingsHeaderMarkup();
        if(nextHeaderHtml!==lastSettingsHeaderHtml){
          settingsDialogHeader.innerHTML=nextHeaderHtml;
          lastSettingsHeaderHtml=nextHeaderHtml;
        }
        settingsDialogBody.innerHTML=homeSettingsBodyMarkup();
        if(!settingsDialogHost.open&&typeof settingsDialogHost.showModal==="function"){
          settingsDialogHost.showModal();
        }
        const dialogScrollBody=settingsDialogHost.querySelector(".state-config-body")||settingsDialogBody;
        if(dialogScrollBody)dialogScrollBody.scrollTop=dialogScroll;
        settingsDialogHost.scrollTop=0;
        restoreFocusTarget(settingsDialogHost,focusInDialog);
      }else if(!settingsOpen){
        if(settingsDialogHost.open&&typeof settingsDialogHost.close==="function")settingsDialogHost.close();
        if(!settingsCloseTimer&&settingsDialogBody.innerHTML)settingsDialogBody.innerHTML="";
      }
      restoreFocusTarget(mainSlot,focusInMain);
    }else{
      if(oldDialog?.open)oldDialog.close();
      root.innerHTML=`${mainMarkup}${settingsOpen?homeSettingsMarkup():""}`;
      root.querySelectorAll(".state-receipt-reference").forEach(item=>{item.open=expanded.has(item.dataset.receipt);});
      const settingsDialog=root.querySelector("#state-home-settings");
      if(settingsDialog){
        settingsDialog.addEventListener("cancel",event=>{event.preventDefault();closeSettings();});
        settingsDialog.addEventListener("click",event=>{
          if(event.target!==settingsDialog)return;
          const box=settingsDialog.getBoundingClientRect();
          if(event.clientX<box.left||event.clientX>box.right||event.clientY<box.top||event.clientY>box.bottom)closeSettings();
        });
        settingsDialog.showModal();
        const dialogScrollBody=settingsDialog.querySelector(".state-config-body")||settingsDialog.querySelector(".state-home-settings-body");
        if(dialogScrollBody)dialogScrollBody.scrollTop=dialogScroll;
        settingsDialog.scrollTop=0;
      }
      if(focused)root.querySelector("#"+focused)?.focus({preventScroll:true});
    }
    syncSettingsButton();
    { const _n = [...(root?.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; window.lucide?.createIcons({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
  }
  function schedule() {
    stopTimer();
    if(data?.ready&&role()?.state_api&&!document.hidden&&!editor?.interacting)timer=setTimeout(()=>{if(!data.loading&&!backgroundLoading)load(data.cursor,{silent:true});else schedule();},data?.pendingMaintenance?3000:15000);
  }
  function snapshotStatus(status) {
    if(!status)return null;
    if(!status.presentation_diagnostics||!Object.hasOwn(status.presentation_diagnostics,"observed_at"))return status;
    const {observed_at,...diagnostics}=status.presentation_diagnostics;
    return {...status,presentation_diagnostics:diagnostics};
  }
  function stateSnapshot() {
    if(!data)return "";
    return JSON.stringify({ready:data.ready,windowSelected:data.windowSelected,cursor:data.cursor,
      status:snapshotStatus(data.status),pendingMaintenance:data.pendingMaintenance,notice:data.notice,error:data.error});
  }
  async function refreshAfterSave() {
    const result=await load();
    if(result)await window.CompanionProduct?.refreshSummary?.();
    return result;
  }
  function failure(error) {
    data.status=null; data.error=true; data.notice=reason(error?.code);
    if(["dashboard_identity_required","core_access_required","authorization_denied","role_binding_changed","binding_revoked","binding_rebound","staging_host_terminated"].includes(error?.code)) {
      data.catalog=null; data.ready=false; editor?.invalidate(); stopTimer();
      clearTimeout(settingsCloseTimer);settingsCloseTimer=null;
      settingsOpen=false;settingsReturnFeature=settingsReturnFocus=null;
    }
    stateByScope.delete(stateScopeKey);
  }
  async function directory() {
    const ticket=++version; stopTimer(); backgroundLoading=false;
    const cached=stateByScope.get(stateScopeKey), fresh=blank();
    if(cached){fresh.catalog=cached.catalog;fresh.target=cached.target;fresh.role=cached.role;fresh.status=cached.status;fresh.cursor=cached.cursor;fresh.includeHistory=!!cached.includeHistory;
      fresh.windowSelected=cached.windowSelected;fresh.pendingMaintenance=cached.pendingMaintenance;fresh.ready=!!cached.catalog;}
    data=fresh; data.loading=true; render();
    try {
      const catalog=window.CompanionProduct?.directory?.() || await api("GET","page/targets");
      if(!live(ticket))return;
      if(!Array.isArray(catalog.targets)||!catalog.installation_id||catalog.targets.some(item=>!Array.isArray(item.roles))) throw Object.assign(new Error("invalid_response"),{code:"invalid_response"});
      data.catalog=catalog;data.ready=true;data.loading=false;
      const product=window.CompanionProduct;
      const selected=product?.selection();
      const owner=product?.roleTarget?.();
      const selectedTarget=catalog.targets.find(item=>item.target_id===selected?.target_id&&item.bot_id===selected?.bot_id
        &&item.scope_kind==="private"&&item.roles.some(item=>item.role_id===selected?.role_id));
      data.windowSelected=!!selectedTarget;
      const targetId=selectedTarget?.target_id||(section!=="contact"?owner?.target_id:null);
      const targetIndex=catalog.targets.findIndex(item=>item.target_id===targetId&&item.bot_id===selected?.bot_id);
      const roleIndex=targetIndex>=0?catalog.targets[targetIndex].roles.findIndex(item=>item.role_id===selected?.role_id):-1;
      data.target=targetIndex;data.role=roleIndex;data.status=null;
      if(targetIndex>=0&&roleIndex>=0&&role()?.state_api){endpoint();await load();}
      else {data.notice=section==="contact"&&!data.windowSelected?"":"当前角色尚未绑定状态工作区，请核对账号与人格映射。";render();}
    } catch(error) { if(live(ticket)){failure(error);data.loading=false;render();} }
  }
  async function load(cursor=data?.cursor||"",{silent=false,manual=false}={}) {
    if(!root||!data.ready||!role()?.state_api)return;
    if(silent?(data.loading||backgroundLoading):data.loading)return;
    const ticket=++version;stopTimer();data.cursor=cursor;
    const previousSnapshot=silent?stateSnapshot():null;
    if(silent)backgroundLoading=true;
    else {backgroundLoading=false;data.loading=true;data.manualRefreshing=Boolean(manual);render();}
    try {
      const query={after_id:data.cursor};
      if(data.includeHistory)query.include_history="1";
      const result=await api("GET",endpoint(),query);
      if(!live(ticket))return;
      if(!result.state||!result.settings||!result.sleep_schedule)throw Object.assign(new Error("invalid_response"),{code:"invalid_response"});
      data.status=visibleStatus({...result,request_cursor:data.cursor});
      if(data.pendingMaintenance){
        const pending=data.pendingMaintenance,revision=result.state?.revision;
        const currentResult=JSON.stringify(result.maintenance?.result??null);
        const failedStates=["failed","cancelled","expired","dead_letter","uncertain","rejected","blocked"];
        const completedStates=["succeeded","completed","saved"];
        if(Number.isInteger(revision)&&revision>pending.expected_revision){
          data.pendingMaintenance=null;notice("状态已更新。");
          void Promise.resolve(window.CompanionProduct?.refreshSummary?.()).catch(()=>{});
        }
        else if(result.maintenance?.result&&currentResult!==pending.resultSnapshot&&failedStates.includes(result.maintenance.result.state)){
          data.pendingMaintenance=null;notice("状态更新失败，请查看维护状态。",true);
        }else if(result.maintenance?.result&&currentResult!==pending.resultSnapshot&&completedStates.includes(result.maintenance.result.state)){
          data.pendingMaintenance=null;notice("维护完成，状态保持不变。");
        }else if(result.maintenance?.result?.state==="queued"){
          notice("状态更新已排队，等待后台执行…");
        }else notice("状态更新中…");
      }else if(manual){
        const stamped=clockLabel(Date.now());
        const confirmText=stamped?`已刷新 · ${stamped}`:"已刷新。";
        notice(confirmText);
        refreshNoticeTimer=setTimeout(()=>{
          refreshNoticeTimer=null;
          if(root?.isConnected&&data&&!data.error&&data.notice===confirmText){
            data.notice="";
            render();
          }
        },3500);
        refreshNoticeTimer?.unref?.();
        void Promise.resolve(window.CompanionProduct?.refreshSummary?.()).catch(()=>{});
      }else if(!silent){
        notice("");
      }
      stateScopeKey=currentStateScope(); rememberState();
      return data.status;
    } catch(error) { if(live(ticket))failure(error);return null; }
    finally {
      if(live(ticket)){
        if(silent){
          backgroundLoading=false;
          if(stateSnapshot()!==previousSnapshot)render();
        }else{
          data.loading=false;
          data.manualRefreshing=false;
          render();
          if(data.status&&pendingEditor&&section==="state"&&root?.isConnected){
            const queued=pendingEditor;
            pendingEditor=null;
            openEditor(queued.kind,queued.field);
          }
        }
        schedule();
      }
    }
  }
  async function requestRegenerateSchedule() {
    if(!root?.isConnected||!data?.status||data.loading||data.planningSubmitting||section!=="state")return;
    const ticket=version;
    const opKey=typeof crypto!=="undefined"&&typeof crypto.randomUUID==="function"
      ?crypto.randomUUID():`plan-${Date.now()}-${Math.random().toString(36).slice(2,8)}`;
    data.planningSubmitting=true;
    notice("正在重新规划今日日程…");
    render();
    try {
      const result=await api("POST",endpoint()+"/command",{
        action:"calendar.plan",
        mode:"daily",
        refresh:true,
        operation_key:opKey,
      });
      if(!live(ticket))return;
      data.planningSubmitting=false;
      const queued=Boolean(result?.running||result?.queued||result?.state==="queued");
      notice(queued?"已提交重新规划，生成完成后会自动刷新…":"今日日程已重新生成。");
      await load(data.cursor,{silent:false});
      if(live(ticket))void Promise.resolve(window.CompanionProduct?.refreshSummary?.()).catch(()=>{});
    } catch(error) {
      if(!live(ticket))return;
      data.planningSubmitting=false;
      const code=error?.code||"";
      const msg=(code==="state_command_invalid"||code==="not_found")
        ?"当前后端暂不支持一键重生成，可在私聊发送「重新生成日程」。"
        :reason(code);
      notice(msg,true);
      render();
    }
  }
  async function requestMaintenance() {
    if(!root?.isConnected||!data?.status||data.loading||data.maintenanceSubmitting||section!=="state")return;
    if(editor&&!editor.discardIfPristine()){
      notice("下方编辑区有未保存修改或待核对请求，请先保存或取消后再触发立即更新。",true);
      render();
      root?.querySelector("#state-feature-detail, #state-edit-form")?.scrollIntoView?.({
        behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"nearest"});
      return;
    }
    if(data.status.settings?.enabled===false){notice("请先在状态设置中启用状态维护。",true);render();return;}
    const current=data.status.state;
    const token=typeof current?.maintain_token==="string"?current.maintain_token:current?.view_token;
    if(!Number.isInteger(current?.revision)||typeof token!=="string"){
      notice("当前状态尚未就绪，请重新读取后再试。",true);render();return;
    }
    const prevPending=data.pendingMaintenance;
    const pending={operation_key:prevPending?.retryable&&prevPending.operation_key?prevPending.operation_key:crypto.randomUUID(),
      expected_revision:current.revision,view_token:token,
      resultSnapshot:JSON.stringify(data.status.maintenance?.result??null),retryable:false};
    data.pendingMaintenance=pending;data.maintenanceSubmitting=true;
    notice("正在安排状态更新…");render();
    try {
      await api("POST",endpoint()+"/command",{action:"maintain",operation_key:pending.operation_key,
        view_token:pending.view_token,expected_revision:pending.expected_revision});
      if(!root?.isConnected||data.pendingMaintenance?.operation_key!==pending.operation_key)return;
      data.maintenanceSubmitting=false;notice("状态更新已排队，等待后台执行…");render();schedule();
    } catch(error) {
      if(!root?.isConnected||data.pendingMaintenance?.operation_key!==pending.operation_key)return;
      data.maintenanceSubmitting=false;
      if(error?.confirmed){data.pendingMaintenance=null;notice(reason(error.code),true);}
      else {pending.retryable=true;notice("未收到确认，重试会复用本次请求。",true);}
      render();schedule();
    }
  }
  async function changeScope(targetIndex,roleIndex) {
    if(!data.catalog?.targets[targetIndex]?.roles[roleIndex])return;
    const selectedTarget=data.catalog.targets[targetIndex],selectedRole=selectedTarget.roles[roleIndex];
    if(await window.CompanionProduct?.choose(selectedTarget.target_id,selectedRole.role_id,true)===false)return;
    if(!root?.isConnected)return;
    ++version;stopTimer();backgroundLoading=false;const catalog=data.catalog;
    data={...blank(),catalog,target:targetIndex,role:roleIndex,windowSelected:selectedTarget.scope_kind==="private",ready:true};
    if(role()?.state_api){try{endpoint();load();}catch(error){failure(error);render();}}else render();
  }
  function click(event) {
    if(event.target.closest("[data-state-close-home-settings]")){closeSettings();return;}
    if(event.target.closest("[data-state-date-settings]")) {
      if(editor&&!editor.discardIfPristine())return;
      window.navigate?.("manage","perception");
      requestAnimationFrame(()=>window.CompanionPerceptionTabs?.activate?.("config-models:perception-detail-context",{focus:true,scroll:true}));
      return;
    }
    const gate=event.target.closest("[data-state-gate]");
    if(gate) {
      if(editor&&!editor.discardIfPristine())return;
      window.navigate?.("manage","contact");
      window.CompanionContactPage?.openGateSettingsView?.();
      return;
    }
    if(event.target.closest("[data-state-open-life-sleep]")) {
      if(editor&&!editor.discardIfPristine())return;
      window.navigate?.("life","diary","sleep");
      return;
    }
    const openFeature=event.target.closest("[data-state-open-feature]");
    if(openFeature) {
      if(editor&&!editor.discardIfPristine())return;
      activeFeature=openFeature.dataset.stateOpenFeature;
      openFeatureEditor(activeFeature);
      render();schedule();
      root?.querySelector("#state-feature-detail")?.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"nearest"});
      /* 打开的功能图块能进地址栏（见 app.js 的 secondarySubtab），
         这样刷新或把链接发出去都落到同一屏。 */
      window.dispatchEvent(new CustomEvent("companion:state-route"));
      return;
    }
    const sourceSettings=event.target.closest("[data-state-source-settings]");
    if(sourceSettings){
      if(!editor?.discardIfPristine())return;
      window.navigate?.("manage","perception");
      requestAnimationFrame(()=>window.CompanionPerceptionTabs?.activate("config-environment:perception-detail-place",{focus:true,scroll:true}));
      return;
    }
    const openWeather=event.target.closest("[data-state-open-weather]");
    if(openWeather) {
      if(editor&&!editor.discardIfPristine())return;
      section="state";activeFeature="weather";render();schedule();
      root?.querySelector("#state-feature-detail")?.scrollIntoView({behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"nearest"});
      if(typeof CustomEvent==="function")window.dispatchEvent?.(new CustomEvent("companion:state-route"));
      return;
    }
    const close=event.target.closest("[data-state-feature-close]");
    if(close) {
      if(editor&&!editor.discardIfPristine())return;
      if(section==="patrol"){window.navigate?.("manage","maintenance");return;}
      const feature=activeFeature||"weather";section="state";activeFeature=null;render();schedule();
      root?.querySelector(`#state-status-${feature}, #state-extra-${feature}`)?.focus({preventScroll:true});
      return;
    }
    const featureButton=event.target.closest("button[data-state-feature]");
    if(featureButton) {
      if(editor&&!editor.discardIfPristine())return;
      const feature=featureButton.dataset.stateFeature;
      /* A card means "show this feature"; closing is the back/X button.
         生活日历 mounts 状态页 with feature=planning already open, so the old
         toggle made the first click on the same card collapse it. */
      if(activeFeature===feature)return;
      activeFeature=feature;
      render();schedule();
      root?.querySelector("#state-feature-detail")?.scrollIntoView({
        behavior:matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"nearest"});
      return;
    }
    const cycleViewTab=event.target.closest("[data-cycle-view]");
    if(cycleViewTab) {
      const id=cycleViewTab.id;
      window.CompanionStateMaintenance?.selectCycleView(cycleViewTab.dataset.cycleView);
      render();root?.querySelector("#"+id)?.focus({preventScroll:true});
      return;
    }
    const phaseTab=event.target.closest("[data-state-phase]");
    if(phaseTab) {
      const id=phaseTab.id;
      window.CompanionStateMaintenance?.selectPhase(phaseTab.dataset.statePhase);
      render();root?.querySelector("#"+id)?.focus({preventScroll:true});
      return;
    }
    if(event.target.closest("[data-calendar-edit]")&&!calendarEditor?.interacting&&editor&&!editor.discardIfPristine())return;
    if(calendarEditor?.click(event))return;
    if(editor?.click(event)){
      if(settingsOpen&&!editor.dirty&&event.target.closest('[data-state-edit="cancel"]'))closeSettings();
      return;
    }
    const maintain=event.target.closest("#state-maintain");
    if(maintain){if(data.status?.settings?.enabled===false)openSettings(maintain);else requestMaintenance();return;}
    if(event.target.closest("[data-state-regenerate-plan]")){requestRegenerateSchedule();return;}
    if(event.target.closest("#state-refresh, #state-home-settings-refresh")&&!editor?.busy){if(data.ready)load(data.cursor,{manual:true});else directory();}
    const history=event.target.closest("[data-calendar-history]");
    if(history&&!history.disabled&&!data.loading&&(!editor||editor.discardIfPristine())){
      data.includeHistory=!data.includeHistory;
      load("");
      return;
    }
    const page=event.target.closest("[data-state-page]");
    if(page&&!page.disabled&&(!editor||editor.discardIfPristine()))load(page.dataset.statePage);
  }
  function keydown(event) {
    const cycleViewTab=event.target.closest("[data-cycle-view]");
    if(cycleViewTab) {
      const views=["plan","expression"],index=views.indexOf(cycleViewTab.dataset.cycleView);
      const next=event.key==="ArrowRight"?(index+1)%views.length:event.key==="ArrowLeft"?(index+views.length-1)%views.length
        :event.key==="Home"?0:event.key==="End"?views.length-1:-1;
      if(next<0)return;
      event.preventDefault();window.CompanionStateMaintenance.selectCycleView(views[next]);render();
      root?.querySelector(`#state-cycle-view-${views[next]}`)?.focus({preventScroll:true});
      return;
    }
    const phaseTab=event.target.closest("[data-state-phase]");
    if(phaseTab) {
      const phases=Object.keys(window.CompanionStateMaintenance?.phases||{}),index=phases.indexOf(phaseTab.dataset.statePhase);
      const next=event.key==="ArrowRight"?(index+1)%phases.length:event.key==="ArrowLeft"?(index+phases.length-1)%phases.length
        :event.key==="Home"?0:event.key==="End"?phases.length-1:-1;
      if(next<0||!phases.length)return;
      event.preventDefault();window.CompanionStateMaintenance.selectPhase(phases[next]);render();
      root?.querySelector(`#state-cycle-phase-${phases[next]}`)?.focus({preventScroll:true});
      return;
    }
  }
  function input(event) {calendarEditor?.input(event);editor?.input(event);
    if(event.target.matches('[data-state-field^="cycle_"][data-state-field$="_days"]'))window.CompanionStateMaintenance?.syncDurationPreview(root);}
  function submit(event) {if(calendarEditor?.submit(event))return;editor?.submit(event);}
  function change(event) {
    calendarEditor?.change(event);editor?.input(event);
    if(event.target.matches('[data-state-field^="cycle_"][data-state-field$="_days"]'))window.CompanionStateMaintenance?.syncDurationPreview(root);
  }
  function setChrome(active) {
    document.body.classList.toggle("state-connected",active);
    /* 外壳徽标在场时由 product.updateHostChrome() 统一渲染，这里不抢。
       只有在单独嵌入（没有外壳徽标）时才自己补一条状态——而且不能写
       「设计预览」，那正是「连不上」的观感来源。 */
    if(window.CompanionProduct?.hosted()&&document.querySelector("[data-host-badge]"))return;
    const badge=document.querySelector(".preview-badge");
    if(badge)badge.innerHTML=active?"<span></span>角色状态读取正常 <b>V2</b>":"<span></span>角色状态读取待检查 <b>V2</b>";
    if(active)document.title="陪伴小屋";
  }
  async function mount(element,options={}) {
    unmount();section=["contact","weather","patrol"].includes(options.section)?options.section:"state";activeFeature=Object.hasOwn(featureInfo,options.feature)?options.feature:null;root=element;stateScopeKey=currentStateScope();data=blank();root.addEventListener("click",click);root.addEventListener("keydown",keydown);root.addEventListener("change",change);
    root.addEventListener("input",input);root.addEventListener("submit",submit);
    calendarEditor=section==="state"?window.CompanionCalendarEditor?.create({api,changed:()=>{render();schedule();},refresh:refreshAfterSave,
      failed:error=>{failure(error);render();}}):null;
    editor=window.CompanionStateEditor?.create({api,calendarEditor,changed:()=>{if(!suppressEditorEmit){render();schedule();}},refresh:refreshAfterSave,
      failed:error=>{failure(error);render();}});
    const ticket=version;
    try {
      /* 等宿主把桥注进来，而不是「现在没有就当作没有」。
         桥的注入晚于页面脚本执行是正常时序：早前这里一看 bridge 为空就直接
         渲染「设计预览」，于是真实宿主里也会看到「请从管理界面打开」——
         用户以为是自己打开方式不对，其实是时序问题。
         等不到（超时）才算真的没接上，那时报 bridge_unavailable 并给重试。 */
      bridge=window.CompanionProduct?.bridgeNow?.()||await window.CompanionProduct?.bridgeFor?.();
      if(!live(ticket))return;
      if(!bridge?.ready)throw Object.assign(new Error("bridge_unavailable"),{code:"bridge_unavailable"});
      const context=await bounded(bridge.ready());if(!live(ticket))return;
      /* 桥在、但不是这一支插件的桥：这确实是环境问题，如实报错。 */
      if(context?.pluginName!==HOST)throw Object.assign(new Error("bridge_unavailable"),{code:"bridge_unavailable"});
      setChrome(true);await directory();
    } catch(error) { if(live(ticket)){failure(error);data.loading=false;render();} }
  }
  function unmount() { rememberState();++version;stopTimer();clearRefreshNoticeTimer();clearTimeout(settingsCloseTimer);settingsCloseTimer=null;backgroundLoading=false;pendingEditor=null;(settingsDialogHost||root?.querySelector("#state-home-settings"))?.close?.();settingsOpen=false;settingsReturnFeature=settingsReturnFocus=null;lastPaintedFeature=null;suppressEditorEmit=false;mainSlot=null;settingsDialogHost=null;settingsDialogHeader=null;settingsDialogBody=null;lastSettingsHeaderHtml="";editor?.destroy();editor=null;calendarEditor=null;root?.removeEventListener("click",click);root?.removeEventListener("keydown",keydown);root?.removeEventListener("change",change);root?.removeEventListener("input",input);root?.removeEventListener("submit",submit);root=null;data=null;bridge=null;activeFeature=null;stateScopeKey="";syncSettingsButton();setChrome(false); }
  document.addEventListener("visibilitychange",()=>{if(!data?.ready)return;if(document.hidden)stopTimer();else if(!data.loading&&!backgroundLoading&&!editor?.interacting)load(data.cursor,{silent:true});});
  window.addEventListener?.("beforeunload",event=>{if(editor?.dirty){event.preventDefault();event.returnValue="";}});
  return {mount,unmount,openSettings,openEditor,openFeature,currentFeature:()=>activeFeature,
    canLeave:()=>editor?.discardIfPristine()??true};
})();
