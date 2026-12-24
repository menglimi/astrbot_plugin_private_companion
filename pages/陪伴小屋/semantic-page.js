/* Live semantic settings and scoped catalog administration. */
"use strict";
window.CompanionSemanticPage = (() => {
  const product = window.CompanionProduct;
  const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const fields = {reaction:[["name","名称"],["description","画面与动作"],["visible_text","可见文字"],["tags","标签"],["emotions","情绪"],["intents","适用回应"]],slang:[["meaning","含义"],["usage","用法"]]};
  const errors = {
    staging_not_initialized:"角色数据尚未加载，请重新读取。",
    staging_host_terminated:"陪伴服务已停止，请重新读取。",
    dashboard_identity_required:"当前登录状态不可用，请重新打开陪伴小屋。",
    authorization_denied:"当前对象尚未授予读取语义素材所需权限，请在关系与权限页核对。",
    core_access_required:"当前管理账号没有语义素材管理权限。",
    semantic_request_invalid:"语义素材请求与当前接口不匹配，请更新页面后重试。",
    semantic_group_input_required:"当前群会话还没有可核实的成员输入；收到群消息后即可管理。",
    semantic_target_unavailable:"当前选择的对象或角色不可用，请重新选择。",
    semantic_scope_changed:"会话范围已变化，请重新选择对象后刷新。",
    semantic_stopped:"语义服务所在的后台已停止，请重新读取角色状态。",
    supervisor_fenced:"语义服务暂不可用，请重新读取。",
    semantic_model_failed:"语义模型调用失败，请核对嵌入模型配置后重试。",
    semantic_store_busy:"语义库暂时忙（有后台任务正在写入），请稍后重试。",
    semantic_operation_failed:"这次操作没有完成，请稍后重试；持续出现请看插件日志。",
    semantic_conflict:"配置已变化，请刷新核对最新版本。",
    semantic_item_missing:"这条素材已不存在，请刷新列表。",
    semantic_result_changed:"结果已变化，请刷新后核对。",
    semantic_action_unavailable:"当前状态下不能执行该操作，请刷新后重试。",
    semantic_offer_conflict:"该修改与已有结果冲突，请刷新核对。",
    slang_evidence_unavailable:"群黑话缺少可用证据，暂时无法整理。",
    bridge_timeout:"连接超时，请核对连接后重试。",
    invalid_response:"配置数据不完整，请刷新核对。",
    reaction_capture_review_invalid:"视觉审核没有返回有效结论，本次图片未收录。",
    reaction_collection:"自动收录的视觉审核暂不可用，请检查视觉模型配置。",
    host_image_limit:"图片超过单张 5 MB 限制，请缩小后重试。",
    host_image_format_unsupported:"图片格式不受支持，请使用 PNG、JPEG、WebP 或 GIF。",
    host_image_invalid:"图片内容无效、为空或已损坏，请更换完好的图片文件后重试。",
    host_animation_limit:"动图帧数或像素超过上限（最多 256 帧），请压缩或裁剪后重试。",
    semantic_vision_provider_unavailable:"当前没有可用的视觉模型，请先核对支持识图的模型配置。",
    semantic_provider_unavailable:"当前没有可用的语义模型，请先核对模型服务配置。",
    image_read_failed:"本地图片读取失败，请重新选择文件后重试。",
    TimeoutError:"视觉或语义模型响应超时，可调大超时秒数或改用 Flash 等快速非思考视觉模型。",
    ReadTimeout:"上游模型响应超时，请稍后重试或改用更快的视觉模型。",
    ConnectTimeout:"连接模型服务超时，请检查网络与代理设置。",
    APITimeoutError:"模型接口请求超时，可调大超时秒数或改用更快的非思考视觉模型。",
    APIConnectionError:"无法连接上游模型接口，请检查网络、代理与接口地址。",
    JSONDecodeError:"模型未返回有效的 JSON 格式，请核对视觉模型兼容性或切换模型。",
    ValueError:"模型返回内容不符合预期格式，请核对视觉模型配置。",
    RateLimitError:"上游模型触发限流（HTTP 429），请降低收录频率或切换备用模型。",
    InternalServerError:"上游模型服务内部错误（HTTP 500），请稍后重试或切换模型。",
    BadGateway:"上游模型网关错误（HTTP 502），请稍后重试或检查代理。",
    ServiceUnavailable:"上游模型服务暂时不可用（HTTP 503），请稍后重试。",
    AuthenticationError:"上游模型鉴权失败（HTTP 401），请核对 API Key 配置。",
    PermissionDeniedError:"上游模型拒绝访问（HTTP 403），请核对账号权限与额度。",
    http_401:"上游模型鉴权失败（HTTP 401），请核对 API Key 配置。",
    http_403:"上游模型拒绝访问（HTTP 403），请核对账号权限与额度。",
    http_429:"上游模型触发限流（HTTP 429），请降低收录频率或稍后重试。",
    http_500:"上游模型服务内部错误（HTTP 500），请稍后重试。",
    http_502:"上游模型网关错误（HTTP 502），请稍后重试或检查代理。",
    http_503:"上游模型服务暂时不可用（HTTP 503），请稍后重试。",
    http_504:"上游模型网关超时（HTTP 504），请稍后重试或改用更快的视觉模型。",
    "401":"上游模型鉴权失败（HTTP 401），请核对 API Key 配置。",
    "403":"上游模型拒绝访问（HTTP 403），请核对账号权限与额度。",
    "429":"上游模型触发限流（HTTP 429），请降低收录频率或稍后重试。",
    "500":"上游模型服务内部错误（HTTP 500），请稍后重试。",
    "502":"上游模型网关错误（HTTP 502），请稍后重试或检查代理。",
    "503":"上游模型服务暂时不可用（HTTP 503），请稍后重试。",
    "504":"上游模型网关超时（HTTP 504），请稍后重试或改用更快的视觉模型。",
    reaction_collection_circuit_open:"自动收录因连续失败已进入冷却熔断，稍后自动恢复，也可核对视觉模型后手动重置。",
    message_withdrawn:"原消息已被撤回，已取消本次自动收录。",
    source_revoked:"原消息来源已失效，已取消本次自动收录。",
    source_expired:"原消息缓存已过期，已取消本次自动收录。",
  };
  const localized = (failure, fallback) => {
    const code = String(failure?.code || "").trim();
    const message = String(failure?.message || "").trim();
    if (code && errors[code]) return errors[code];
    if (message && errors[message]) return errors[message];
    const httpMatch = /\b(401|403|429|500|502|503|504)\b/.exec(code || message);
    if (httpMatch && errors[httpMatch[1]]) return errors[httpMatch[1]];
    if (/timeout/i.test(code || message)) return errors.TimeoutError;
    if (/json/i.test(code || message)) return errors.JSONDecodeError;
    return fallback;
  };
  const collectionReasonBadge = (code, detail) => {
    const raw = String(code || "").trim();
    if (!raw) return null;
    const reason = detail || localized({code: raw}, `处理异常（${raw}）`);
    if (raw === "exact_duplicate") return {label: "精确去重", tone: "neutral", title: reason};
    if (raw === "perceptual_duplicate") return {label: "视觉去重", tone: "neutral", title: reason};
    if (raw === "inflight_duplicate") return {label: "并发去重", tone: "neutral", title: reason};
    if (raw.startsWith("tombstone_")) return {label: "已记住拒绝", tone: "neutral", title: reason};
    if (/message_withdrawn|source_revoked|source_expired/i.test(raw)) return {label: "消息已撤回", tone: "neutral", title: reason};
    if (raw === "reaction_capture_disabled") return {label: "收录已关闭", tone: "neutral", title: reason};
    if (/timeout|504/i.test(raw)) return {label: "超时", tone: "warn", title: reason};
    if (/json|valueerror|review_invalid/i.test(raw)) return {label: "格式异常", tone: "warn", title: reason};
    if (/429|ratelimit/i.test(raw)) return {label: "限流 429", tone: "warn", title: reason};
    if (/circuit_open/i.test(raw)) return {label: "冷却熔断", tone: "danger", title: reason};
    if (/provider_unavailable/i.test(raw)) return {label: "缺少视觉模型", tone: "danger", title: reason};
    if (/500|502|503|401|403|internal|gateway|unavailable|auth|permission|connection/i.test(raw))
      return {label: "上游错误", tone: "danger", title: reason};
    return {label: "处理失败", tone: "warn", title: reason};
  };
  const reactionFlags = new Set(["reactions_enabled","reactions_private_enabled","reactions_group_enabled",
    "reactions_proactive_enabled",
    "reactions_collection_private_enabled","reactions_collection_group_enabled","vision_review"]);
  const flags = [["enabled","启用语义目录"],["memory_enabled","语义记忆检索"],
    ["reactions_enabled","启用表情包表达"],["reactions_private_enabled","私聊使用表情包"],
    ["reactions_group_enabled","群聊使用表情包"],
    ["reactions_proactive_enabled","允许主动消息带表情包"],
    ["reactions_collection_private_enabled","从私聊自动收录"],
    ["reactions_collection_group_enabled","从群聊自动收录"],
    ["slang_enabled","群聊黑话目录"],["slang_learning","黑话自动学习"],
    ["slang_web_search_enabled","黑话联网参考"],["vision_review","识图复核"]];
  const providerFields = [
    ["embedding_provider","向量模型（嵌入）","embedding","自动选择"],
    ["rerank_provider","候选重排","rerank","自动选择"],
    ["analysis_provider","视觉与词义分析","analysis","自动选择"],
    ["vision_review_provider","视觉复核模型","analysis","沿用视觉与词义分析模型"],
    ["vision_review_fallback_provider","视觉复核备用模型","analysis","不启用备用模型"],
  ];
  const semanticNumberFields = [["timeout_seconds","检索模型超时 / 秒",1,30],["batch_size","索引批次",1,64],
    ["learning_interval_seconds","群词义整理间隔 / 分钟",1,1440],
    ["slang_web_search_candidates","联网检索词数 / 个",1,12],["slang_web_search_results","每词参考条数",1,5]];
  const visionNumberFields = [
    ["analysis_timeout_seconds","视觉分析超时 / 秒",5,120,1],
    ["vision_review_timeout_seconds","视觉复核超时 / 秒",3,60,1],
  ];
  const reactionNumberFields = [["reactions_trigger_probability","表情包触发概率 / %",0,100,1],
    ["reactions_cooldown_seconds","发送间隔 / 秒",0,3600,1],
    ["reactions_collection_private_probability","私聊收录概率 / %",0,100,1],
    ["reactions_collection_group_probability","群聊收录概率 / %",0,100,1],
    ...visionNumberFields];
  const numberDefaults = {analysis_timeout_seconds:30, vision_review_timeout_seconds:15};
  const numberFields = [...semanticNumberFields,...reactionNumberFields];
  const percentageFields = new Set(["reactions_trigger_probability","reactions_collection_private_probability",
    "reactions_collection_group_probability"]);
  const selectFields = [
    ["vision_review_engine","识图复核方式",[
      ["auto","自动选择（优先多模态判断模型，拿不准时交由视觉模型复核）"],
      ["decision_multimodal","仅多模态判断模型（如 NeoHorse-Jev / decision-2）"],
      ["vlm","仅视觉对话模型（稳定直看原图）"],
      ["decision_text","仅纯文本判断模型（按入库描述极速复核）"],
    ]],
    ["reactions_delivery_mode","发送位置",[["separate_after","正文后单独发送"],
      ["same_message","与正文同条发送"],["separate_before","正文前单独发送"]]],
    ["reactions_image_format","发送格式",[["image","普通图片"],["qq_emoji","QQ 表情"]]],
    ["reactions_collection_mode","收录审核通过后",[["automatic","自动启用"],["confirm","待人工确认"]]],
    ["reactions_dedup_mode","去重策略",[["perceptual","智能视觉去重（默认）"],["exact_only","仅精确字节去重"]]],
  ];
  const selectDefaults = {vision_review_engine:"auto", reactions_dedup_mode:"perceptual"};
  const visionEngineHints = {
    auto:"当前为自动选择：优先使用支持看图的判断模型毫秒级并发初筛，遇到拿不准的边界图自动交由视觉复核模型把关（未配置多模态判断模型时自动回退视觉模型）；视觉分析与识图复核建议使用 Flash 等快速非思考视觉模型，避免高思考推理拖慢或超时。",
    decision_multimodal:"当前仅使用多模态判断模型（如 NeoHorse-Jev / Gemini Decision 2）直看原图评分，零输出 Token 极速响应；动图会自动拼成 2×2 静态四宫格送审。入库视觉分析仍建议使用 Flash 等快速非思考视觉模型。",
    vlm:"当前仅使用视觉对话模型并发审阅前 2 张候选原图，适合需要精细识别复杂梗图与画面文字的场景；视觉分析与识图复核建议使用 Flash 等快速非思考视觉模型，避免高思考推理拖慢或超时。",
    decision_text:"当前仅使用纯文本判断模型对照表情入库描述与适用场景极速复核，不上传图片像素（未完成入库描述的表情将安全跳过）；入库视觉分析建议使用 Flash 等快速非思考视觉模型。",
  };
  const visionEngineHintText = engine => visionEngineHints[engine] || visionEngineHints.auto;
  /* 这一页发送所有可编辑字段（不是只发改动），而 revision 冲突后必须重读
     才能拿到新版本号。重读会把 state 换成服务端的值，所以本地草稿要单独留一份，
     否则用户刚填的值会被服务端旧值覆盖。 */
  const SOFT_MERGE_UNDO_MS = 6000;
  const DEDUP_COLLAPSE_MS = 180;
  const DEFAULT_REACTION_FILTER = "enabled";
  const defaultCollectionFilter = (targetView = view, targetKind = kind) =>
    (targetView === "learning" || targetKind !== "reaction") ? "all" : DEFAULT_REACTION_FILTER;
  const scheduleTimer = (fn, ms) => typeof setTimeout === "function" ? setTimeout(fn, ms) : (typeof window?.setTimeout === "function" ? window.setTimeout(fn, ms) : 0);
  const cancelTimer = id => { if (!id) return; if (typeof clearTimeout === "function") clearTimeout(id); else if (typeof window?.clearTimeout === "function") window.clearTimeout(id); };
  let root,scope,abort,state,kind="reaction",view="all",collectionFilter=DEFAULT_REACTION_FILTER,selectedReactionIds=new Set(),after={},loaded={},deletedIds=new Set(),sessionId="",busy=false,refreshing=false,refreshedAt="",editing=null,result=null,message="",generation=0,draft=null,conflict=false,selectedTarget=null,selectedSelection=null,selectedScopeKey="",globalSettingsOnly=false;
  let dedupScan=null,dedupKeepOverrides={},dedupSoftKeepOverrides={},dedupIgnoredSoftPairs=new Set(),dedupSimilarOpen=false,pendingSoftMerge=null,dedupSessionCleaned=0,dedupNotice="",dedupCollapsingGroupIds=new Set(),dedupCollapseTimers=new Map();
  let drawerEl=null,drawerCloseTimer=0,drawerOpenFrame=0;
  let autoLoader=null,appendError=false,appendErrorText="";
  function destroyAutoLoader(){
    try{autoLoader?.destroy?.();}catch(_){}
    autoLoader=null;
  }
  function hasMoreItems(){
    return view==="learning"?Object.values(after).some(Boolean):Boolean(state?.next_after);
  }
  function totalSemanticCount(){
    const loadedCount=(state?.items||[]).length;
    const catalog=state?.catalog||{};
    if(view==="expression")return Math.max(loadedCount,Number(catalog.reaction?.total||0));
    if(view==="learning"){
      const group=target()?.scope_kind==="group";
      const total=Number(catalog.reaction?.total||0)+(group?Number(catalog.slang?.total||0):0);
      return Math.max(loadedCount,total);
    }
    const total=Number(catalog[kind]?.total||0);
    return Math.max(loadedCount,total);
  }
  function syncAutoLoader(){
    const host=root?.querySelector?.("[data-semantic-autoscroll]");
    if(!host||!window.CompanionAutoScroll){destroyAutoLoader();return;}
    if(!autoLoader){
      autoLoader=window.CompanionAutoScroll.mount({
        host,
        hasMore:hasMoreItems,
        isLoading:()=>busy,
        hasError:()=>appendError,
        errorMessage:()=>appendErrorText,
        loadedCount:()=>(state?.items||[]).length,
        totalCount:totalSemanticCount,
        cursor:()=>view==="learning"?Object.entries(after).sort():(state?.next_after||""),
        itemLabel:view==="expression"?"项素材":"条语义",
        manualButtonAttrs:()=>({"data-semantic":"more",...(busy?{disabled:""}:{})}),
        manualButtonLabel:"加载更多",
        onLoadMore:()=>load("append"),
        onRetry:()=>{appendError=false;appendErrorText="";return load("append");},
      });
    }else{
      autoLoader.refresh(host);
    }
  }
  function reducedMotion(){
    if(typeof document==="undefined")return true;
    return document.documentElement?.dataset?.motion==="off"
      ||document.body?.classList?.contains?.("reduce-motion")
      ||Boolean(window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);
  }
  function clearDrawerTimers(){
    if(drawerCloseTimer&&typeof clearTimeout==="function")clearTimeout(drawerCloseTimer);
    if(drawerOpenFrame&&typeof cancelAnimationFrame==="function")cancelAnimationFrame(drawerOpenFrame);
    drawerCloseTimer=0;drawerOpenFrame=0;
  }
  const MAX_REFRESH_PAGES = 8;
  const formatClock = (date = new Date()) => `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}:${String(date.getSeconds()).padStart(2, "0")}`;
  const visibleFlags = () => view === "expression"
    ? flags.filter(([id]) => reactionFlags.has(id))
    : view === "learning" ? flags.filter(([id]) => !reactionFlags.has(id) || id === "vision_review") : flags;
  const visibleProviders = () => view === "expression"
    ? providerFields.filter(([id]) => ["analysis_provider","vision_review_provider","vision_review_fallback_provider"].includes(id))
    : view === "learning"
      ? providerFields.filter(([id]) => ["embedding_provider","rerank_provider","analysis_provider"].includes(id))
      : providerFields;
  const visibleNumbers = () => view === "expression" ? reactionNumberFields
    : view === "learning" ? semanticNumberFields : numberFields;
  const visibleSelects = () => view === "learning" ? [] : selectFields;
  const visibleKinds = group => view === "expression" ? ["reaction"]
    : view === "learning" ? (group ? ["slang","reaction"] : ["reaction"])
      : (group ? ["reaction","slang"] : ["reaction"]);
  const isAwaitingConfirmation = item => item?.payload?.collection_state === "awaiting_confirmation" && !item?.enabled;
  const selection = () => globalSettingsOnly?{global:true}:(()=>{const value=selectedSelection||product.selection();return {target_id:value.target_id,role_id:value.role_id,...(sessionId?{session_id:sessionId}:{})};})();
  const target = () => globalSettingsOnly ? null : selectedTarget || product.target();
  const current = () => root?.isConnected && scope===(selectedScopeKey||product.scopeKey());
  const active = ticket => ticket===generation && current();
  /* 表情库按角色归属，即使群聊尚未收到首条消息也可直接管理；群黑话仍需群会话就绪。 */
  const catalogReady = (targetKind = kind) => targetKind === "reaction"
    ? Boolean(state?.selection_ready || state?.reaction_ready)
    : Boolean(state?.selection_ready);
  async function api(method,values) {
    /* 等桥就绪，而不是当场读 window.AstrBotPluginPage。
       主页面此前不引页面桥 SDK，桥是在 product.connect() 里动态补上的；
       这一页若在它补好之前就发请求，读到的是 undefined，用户看到的是
       「未连接」——一个只在几百毫秒窗口里出现的假故障。 */
    const bridge=product.bridgeNow()||await product.bridgeFor();
    return product.unwrap(await (method==="GET"?bridge.apiGet("semantic",values):bridge.apiPost("semantic",values)));
  }
  const toggle=(id,label,value) => '<label class="semantic-toggle"><span>'+label+'</span><input type="checkbox" name="'+id+'" '+(value?"checked":"")+'></label>';
  const options=(list,value,emptyLabel="自动选择") => '<option value="">'+escape(emptyLabel)+'</option>'+(list||[]).map(p=>'<option value="'+escape(p.id)+'" '+(p.id===value?"selected":"")+'>'+escape(p.name||p.id)+'</option>').join("");
  const imageSource=value=>{
    const source=String(value||"").trim();
    return /^(?:data:image\/[a-z0-9.+-]+;|https:\/\/|http:\/\/|\/)/i.test(source)?source:"";
  };
  function similarSummaryText(entry) {
    const name=String(entry?.title||"未命名").trim()||"未命名";
    const pct=Number.isFinite(Number(entry?.similarity))?` ${Math.round(Number(entry.similarity)*100)}%`:"";
    if(entry?.kind==="animated_replaces_static")return `动图版本可替换静图《${name}》${pct}`;
    if(entry?.kind==="caption_variant")return `与库内《${name}》相似（换字变体${pct}）`;
    return `与库内《${name}》相似${pct}`;
  }
  function similarBadgeMarkup(payload, awaitingOnly = false) {
    const list=Array.isArray(payload?.similar_items)?payload.similar_items.filter(entry=>entry&&typeof entry==="object"):[];
    if(!list.length)return "";
    if(awaitingOnly&&payload?.collection_state!=="awaiting_confirmation")return "";
    const top=list[0];
    const extra=list.length>1?` 等 ${list.length} 项`:"";
    const tone=top.kind==="animated_replaces_static"?"is-accent":"is-warn";
    return `<div class="semantic-similar-badge ${tone}" title="${escape(top.label||"疑似相似")}">${escape(similarSummaryText(top)+extra)}</div>`;
  }
  function editorInner(item) {
    const awaiting=kind==="reaction"&&isAwaitingConfirmation(item);
    let html='<div class="semantic-editor-backdrop" data-semantic="close" aria-hidden="true"></div><form id="semanticEditor" class="semantic-editor"><div class="semantic-heading"><h3>'+escape(item.payload.name||item.payload.term||"素材详情")+(awaiting?' <span class="semantic-editor-pill is-awaiting">待人工确认</span>':'')+'</h3><button type="button" class="icon-button" data-semantic="close" aria-label="关闭编辑" title="关闭"><i data-lucide="x"></i></button></div>';
    const source=imageSource(item.image_url||item.payload?.image_url||item.payload?.url);
    if(source)html+='<img src="'+escape(source)+'" alt="'+escape(item.payload.name||"表情原图")+'" loading="lazy">';
    if(kind==="reaction"){
      const similarList=Array.isArray(item.payload?.similar_items)?item.payload.similar_items.filter(entry=>entry&&typeof entry==="object"):[];
      if(similarList.length){
        html+='<div class="semantic-editor-similar"><strong>相似表情提示</strong><ul>'+similarList.map(entry=>'<li><span>'+escape(similarSummaryText(entry))+'</span>'+(entry.id?'<button type="button" class="button small" data-semantic-open="'+escape(entry.id)+'" data-semantic-kind="reaction">查看原项</button>':'')+'</li>').join("")+'</ul></div>';
      }
    }
    html+=fields[kind].map(([id,label])=>'<label>'+label+'<textarea name="'+id+'" rows="'+(id==="description"||id==="meaning"?3:2)+'" maxlength="'+(kind==="slang"?500:1500)+'">'+escape(item.payload[id]||"")+'</textarea></label>').join("");
    html+=toggle("item_enabled","允许检索使用",!!item.enabled);
    if(awaiting){
      html+='<div class="semantic-actions"><button class="button primary" type="button" data-semantic="editor-confirm" '+(busy?"disabled":"")+'>通过并启用</button>';
      html+='<button class="button" type="submit" '+(busy?"disabled":"")+'>仅保存</button>';
      html+='<button class="button" type="button" data-semantic="analyze" '+(busy?"disabled":"")+'>补全空白字段</button>';
      html+='<button class="button danger" type="button" data-semantic="editor-reject" '+(busy?"disabled":"")+'>拒绝删除</button>';
      return html+'<button class="button" type="button" data-semantic="close">取消</button></div></form>';
    }
    html+='<div class="semantic-actions"><button class="button primary" type="submit" '+(busy?"disabled":"")+'>保存修改</button>';
    if(kind==="reaction")html+='<button class="button" type="button" data-semantic="analyze" '+(busy?"disabled":"")+'>补全空白字段</button>';
    if(kind==="reaction")html+='<button class="icon-button danger" type="button" data-semantic="delete" aria-label="删除表情素材" title="删除表情素材" '+(busy?"disabled":"")+'><i data-lucide="trash-2"></i></button>';
    return html+'<button class="button" type="button" data-semantic="close">取消</button></div></form>';
  }
  function editor(item) {
    return '<div class="semantic-editor-drawer is-open" role="dialog" aria-modal="true" aria-label="编辑素材详情" aria-hidden="false">'+editorInner(item)+'</div>';
  }
  function captureDedupAnchor(){
    const panel=root?.querySelector?.(".semantic-dedup-panel");
    if(!panel||typeof panel.getBoundingClientRect!=="function")return null;
    const top=panel.getBoundingClientRect()?.top;
    return typeof top==="number"&&Number.isFinite(top)?top:null;
  }
  function restoreDedupAnchor(prevTop){
    if(prevTop===null||typeof window?.scrollBy!=="function")return;
    const panel=root?.querySelector?.(".semantic-dedup-panel");
    if(!panel||typeof panel.getBoundingClientRect!=="function")return;
    const nextTop=panel.getBoundingClientRect()?.top;
    if(typeof nextTop!=="number"||!Number.isFinite(nextTop))return;
    const delta=nextTop-prevTop;
    if(Math.abs(delta)>1)window.scrollBy(0,delta);
  }
  function commitView(mainHtml, renderOpts = {}) {
    const anchorTop=renderOpts.dedupAnchorTop!==undefined
      ?renderOpts.dedupAnchorTop
      :(dedupScan&&kind==="reaction"?captureDedupAnchor():null);
    if(typeof document==="undefined"||typeof root?.insertAdjacentHTML!=="function"){
      root.innerHTML=mainHtml+(editing?editor(editing):"");
      syncAutoLoader();
      { const _n = [...(root.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; if (_n.length) window.lucide?.createIcons({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
      if(anchorTop!==null)restoreDedupAnchor(anchorTop);
      return;
    }
    if(!drawerEl||drawerEl.parentNode!==root){
      drawerEl=document.createElement("div");
      drawerEl.className="semantic-editor-drawer";
      drawerEl.setAttribute("role","dialog");
      drawerEl.setAttribute("aria-modal","true");
      drawerEl.setAttribute("aria-label","编辑素材详情");
      drawerEl.setAttribute("aria-hidden","true");
      root.innerHTML="";
      root.appendChild(drawerEl);
    }else{
      while(root.firstChild&&root.firstChild!==drawerEl)root.removeChild(root.firstChild);
    }
    drawerEl.insertAdjacentHTML("beforebegin",mainHtml);
    clearDrawerTimers();
    const wasOpen=drawerEl.classList.contains("is-open");
    if(editing){
      drawerEl.innerHTML=editorInner(editing);
      drawerEl.setAttribute("aria-hidden","false");
      if(wasOpen||reducedMotion()||typeof requestAnimationFrame!=="function"){
        drawerEl.classList.add("is-open");
      }else{
        void drawerEl.offsetWidth;
        drawerOpenFrame=requestAnimationFrame(()=>{
          drawerOpenFrame=0;
          if(editing&&drawerEl?.isConnected)drawerEl.classList.add("is-open");
        });
      }
    }else{
      drawerEl.classList.remove("is-open");
      drawerEl.setAttribute("aria-hidden","true");
      if(wasOpen&&!reducedMotion()&&typeof setTimeout==="function"){
        drawerCloseTimer=setTimeout(()=>{
          drawerCloseTimer=0;
          if(!editing&&drawerEl?.isConnected)drawerEl.innerHTML="";
        },240);
      }else{
        drawerEl.innerHTML="";
      }
    }
    syncAutoLoader();
    { const _n = [...(root.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; if (_n.length) window.lucide?.createIcons({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
    if(anchorTop!==null)restoreDedupAnchor(anchorTop);
  }
  function pendingAnalysis(item) {
    const payload=item?.payload||{},itemKind=item?.kind||kind;
    return itemKind==="reaction"&&payload.analysis==="pending";
  }
  function pendingAnalysisCount(){
    return state?.catalog?.reaction?.pending??0;
  }
  function batchAnalyzeButton(){
    const count=pendingAnalysisCount();
    return '<button class="button" type="button" data-semantic="analyze-pending" '+(busy||!count?'disabled':'')+'>批量识别待补全'+(count?' ('+count+')':'')+'</button>';
  }
  function dedupThumbMarkup(entry){
    const url=imageSource(entry?.thumbnail_url);
    return url?'<img src="'+escape(url)+'" alt="'+escape(entry?.title||"表情预览")+'" loading="lazy">'
      :'<span class="semantic-dedup-placeholder" aria-hidden="true"><i data-lucide="image"></i></span>';
  }
  function resolveDedupGroup(group){
    const allMembers=[group.keep,...(group.remove||[])];
    const overrideId=dedupKeepOverrides[group.group_id];
    const chosen=allMembers.find(member=>member.id===overrideId)||group.keep;
    const removals=allMembers.filter(member=>member.id!==chosen.id);
    return {group_id:group.group_id,keep:chosen,remove:removals};
  }
  function softPairKey(leftId,rightId){
    const a=String(leftId||""),b=String(rightId||"");
    return a<b?`${a}::${b}`:`${b}::${a}`;
  }
  function softPrimaryScore(entry){
    const enabled=entry?.enabled?1:0;
    const animated=entry?.is_animated?1:0;
    const usage=Number(entry?.usage_count||0);
    const affinity=Math.max(0,Number(entry?.affinity_score||0));
    const meta=Number(entry?.metadata_score||0);
    const area=Number(entry?.width||0)*Number(entry?.height||0);
    const bytes=Number(entry?.byte_count||0);
    return [enabled,animated,usage+affinity,usage,meta,area,bytes];
  }
  function pickDefaultSoftPrimary(pair){
    const leftScore=softPrimaryScore(pair?.left);
    const rightScore=softPrimaryScore(pair?.right);
    for(let idx=0;idx<leftScore.length;idx++){
      if(leftScore[idx]!==rightScore[idx])return leftScore[idx]>rightScore[idx]?pair.left:pair.right;
    }
    return pair.left;
  }
  function resolveSoftPair(pair){
    const pairKey=softPairKey(pair?.left?.id,pair?.right?.id);
    const overrideId=dedupSoftKeepOverrides[pairKey];
    let keep;
    if(overrideId&&String(overrideId)===String(pair.left.id))keep=pair.left;
    else if(overrideId&&String(overrideId)===String(pair.right.id))keep=pair.right;
    else keep=pickDefaultSoftPrimary(pair);
    const remove=String(keep.id)===String(pair.left.id)?pair.right:pair.left;
    return {pairKey,pair,keep,remove};
  }
  function pendingRemovedIdSet(){
    if(!pendingSoftMerge)return new Set();
    if(Array.isArray(pendingSoftMerge.removedIds)&&pendingSoftMerge.removedIds.length){
      return new Set(pendingSoftMerge.removedIds.map(String));
    }
    return pendingSoftMerge.remove?.id?new Set([String(pendingSoftMerge.remove.id)]):new Set();
  }
  function visibleDedupGroups(){
    const rawGroups=Array.isArray(dedupScan?.library_duplicate_groups)?dedupScan.library_duplicate_groups:[];
    const hiddenIds=pendingRemovedIdSet();
    const pendingGroupId=pendingSoftMerge?.kind==="group"?String(pendingSoftMerge.groupId||""):"";
    return rawGroups.map(group=>{
      if(pendingGroupId&&String(group.group_id)===pendingGroupId)return null;
      const members=[group.keep,...(group.remove||[])].filter(m=>m&&!hiddenIds.has(String(m.id)));
      if(members.length<2)return null;
      return resolveDedupGroup({...group,keep:members[0],remove:members.slice(1)});
    }).filter(Boolean);
  }
  function visibleAwaitingDuplicates(){
    const raw=Array.isArray(dedupScan?.awaiting_duplicates)?dedupScan.awaiting_duplicates:[];
    const hiddenIds=pendingRemovedIdSet();
    if(!hiddenIds.size)return raw;
    return raw.filter(pair=>!hiddenIds.has(String(pair?.awaiting?.id))&&!hiddenIds.has(String(pair?.matched?.id)));
  }
  function visibleSoftPairs(){
    const raw=Array.isArray(dedupScan?.similar_pairs)?dedupScan.similar_pairs:[];
    const hiddenIds=pendingRemovedIdSet();
    return raw.filter(pair=>{
      if(!pair?.left?.id||!pair?.right?.id)return false;
      const key=softPairKey(pair.left.id,pair.right.id);
      if(dedupIgnoredSoftPairs.has(key))return false;
      if(hiddenIds.has(String(pair.left.id))||hiddenIds.has(String(pair.right.id)))return false;
      return true;
    });
  }
  function renderSoftMergeToast(){
    if(kind!=="reaction")return "";
    if(pendingSoftMerge){
      const keepTitle=pendingSoftMerge.keep?.title||"主图";
      const committing=Boolean(pendingSoftMerge.committing);
      const isGroup=pendingSoftMerge.kind==="group";
      const removedCount=Array.isArray(pendingSoftMerge.removedEntries)?pendingSoftMerge.removedEntries.length:1;
      const removeTitle=pendingSoftMerge.remove?.title||pendingSoftMerge.removedEntries?.[0]?.title||"副本";
      const tag=isGroup?"已合并 1 组":"已合并";
      const copy=isGroup
        ?'保留《'+escape(keepTitle)+'》，移除 '+removedCount+' 项重复素材'+(committing?'（正在提交…）':'')
        :'保留《'+escape(keepTitle)+'》，移除《'+escape(removeTitle)+'》'+(committing?'（正在提交…）':'');
      return '<div class="semantic-undo-toast" role="status" aria-live="polite">'
        +'<div class="semantic-undo-toast-copy">'
        +'<span class="semantic-undo-toast-tag">'+tag+'</span>'
        +'<span>'+copy+'</span>'
        +'</div>'
        +'<div class="semantic-undo-toast-actions">'
        +'<button type="button" class="button small" data-semantic="undo-soft-merge" '+(committing?'disabled':'')+'>撤销</button>'
        +'</div></div>';
    }
    if(dedupNotice&&dedupScan){
      return '<div class="semantic-dedup-toast" role="status" aria-live="polite">'
        +'<div class="semantic-dedup-toast-copy">'
        +'<span class="semantic-dedup-toast-tag">去重进度</span>'
        +'<span>'+escape(dedupNotice)+'</span>'
        +'</div>'
        +'<div class="semantic-dedup-toast-actions">'
        +'<button type="button" class="button small" data-semantic="dismiss-dedup-notice">知道了</button>'
        +'</div></div>';
    }
    return "";
  }
  function dedupMetaLine(entry){
    const bits=[];
    if(entry.resolution)bits.push(entry.resolution);
    if(Number(entry.usage_count||0)>0)bits.push(`使用 ${entry.usage_count} 次`);
    if(Number(entry.affinity_score||0)!==0)bits.push(`好感 ${entry.affinity_score>0?"+":""}${entry.affinity_score}`);
    if(entry.is_animated)bits.push("动图");
    return bits.join(" · ")||"表情素材";
  }
  function renderDedupPanel(){
    if(!dedupScan||kind!=="reaction")return "";
    const awaitingDups=visibleAwaitingDuplicates();
    const groups=visibleDedupGroups();
    const totalMergeRemovals=groups.reduce((sum,g)=>sum+g.remove.length,0);
    const similarPairs=visibleSoftPairs();
    const pendingRemovedCount=pendingRemovedIdSet().size;
    const totalScanned=Math.max(0,Number(dedupScan.total_scanned||0)-pendingRemovedCount);
    const effectiveCleaned=dedupSessionCleaned+pendingRemovedCount;
    const tombTotal=Number(dedupScan.tombstone_stats?.total??state?.catalog?.reaction?.tombstone_count??0);
    let html='<section class="semantic-dedup-panel" role="region" aria-label="表情库去重审查">'
      +'<header class="semantic-dedup-head"><div><h4>表情库去重审查</h4><p>已扫描 '+totalScanned+' 项 · 待确认重复 '+awaitingDups.length+' 项 · 库内重复 '+groups.length+' 组'+(tombTotal?' · 已记住拒绝 '+tombTotal+' 条':'')+'</p></div>'
      +'<div class="semantic-dedup-head-actions"><button type="button" class="button small" data-semantic="scan-duplicates" '+(busy?'disabled':'')+'>重新扫描</button><button type="button" class="icon-button" data-semantic="close-dedup" aria-label="关闭去重审查" title="关闭"><i data-lucide="x"></i></button></div></header>';
    html+=renderSoftMergeToast();
    if(!awaitingDups.length&&!groups.length){
      if(effectiveCleaned>0){
        html+='<div class="semantic-dedup-done" role="status">'
          +'<div class="semantic-dedup-done-main">'
          +'<span class="semantic-dedup-done-icon" aria-hidden="true"><i data-lucide="check-circle-2"></i></span>'
          +'<div><strong>已全部清理完毕 · 本次共整理 '+effectiveCleaned+' 项重复素材</strong>'
          +'<span>'+(similarPairs.length?`另有 ${similarPairs.length} 对疑似相似表情保留在下方，可按需继续处理。`:'待确认重复与库内重复均已清空。')+'</span></div>'
          +'</div>'
          +'<div class="semantic-dedup-done-actions">'
          +'<button type="button" class="button small primary" data-semantic="close-dedup">完成并关闭</button>'
          +'<button type="button" class="button small" data-semantic="scan-duplicates" '+(busy?'disabled':'')+'>重新扫描</button>'
          +'</div></div>';
      }else{
        html+='<p class="semantic-dedup-empty">当前待确认队列和已启用表情库未发现视觉重复项。</p>';
      }
    }
    if(awaitingDups.length){
      html+='<div class="semantic-dedup-block"><div class="semantic-dedup-subhead"><div><strong>待确认中与已有库重复 ('+awaitingDups.length+')</strong><span>先核对下方配对，确认后一键清理重复待确认项，不影响已有库内表情。</span></div>'
        +'<button type="button" class="button small danger" data-semantic="cleanup-awaiting-dups" '+(busy?'disabled':'')+'>一键清理待确认重复 ('+awaitingDups.length+')</button></div>'
        +'<ul class="semantic-dedup-list">'+awaitingDups.map(pair=>{
          const pct=Math.round(Number(pair.similarity||1)*100);
          const tierLabel=pair.match_tier==="exact_sha256"?"字节完全一致":`视觉一致 ${pct}%`;
          return '<li class="semantic-dedup-pair">'
            +'<div class="semantic-dedup-item is-remove">'+dedupThumbMarkup(pair.awaiting)+'<div><span class="semantic-dedup-tag is-remove">待确认 · 将移除</span><strong>'+escape(pair.awaiting.title)+'</strong><small>'+escape(dedupMetaLine(pair.awaiting))+'</small></div></div>'
            +'<div class="semantic-dedup-bridge"><span>'+escape(tierLabel)+'</span></div>'
            +'<div class="semantic-dedup-item is-keep">'+dedupThumbMarkup(pair.matched)+'<div><span class="semantic-dedup-tag is-keep">'+(pair.matched.enabled?'已启用 · 保留':'待确认 · 保留')+'</span><strong>'+escape(pair.matched.title)+'</strong><small>'+escape(dedupMetaLine(pair.matched))+'</small></div></div>'
            +'</li>';
        }).join("")+'</ul></div>';
    }
    if(groups.length){
      html+='<div class="semantic-dedup-block"><div class="semantic-dedup-subhead"><div><strong>已启用库内重复合并 ('+groups.length+' 组，共 '+totalMergeRemovals+' 项可合并)</strong><span>默认保留使用更多、标注更完整或分辨率更高的副本；合并时自动汇入使用次数、好感统计与缺失标注。</span></div>'
        +'<button type="button" class="button small primary" data-semantic="merge-all-dups" '+(busy?'disabled':'')+'>一键合并全部重复 ('+totalMergeRemovals+')</button></div>'
        +'<div class="semantic-dedup-groups">'+groups.map(group=>{
          const keep=group.keep;
          const collapsing=dedupCollapsingGroupIds.has(String(group.group_id));
          return '<article class="semantic-dedup-group'+(collapsing?' is-merging-out':'')+'" data-semantic-dedup-group-card="'+escape(group.group_id)+'">'
            +'<div class="semantic-dedup-group-row">'
            +'<div class="semantic-dedup-item is-keep">'+dedupThumbMarkup(keep)+'<div><span class="semantic-dedup-tag is-keep">默认保留</span><strong>'+escape(keep.title)+'</strong><small>'+escape(dedupMetaLine(keep))+'</small></div></div>'
            +'<div class="semantic-dedup-group-dups">'+group.remove.map(dup=>{
              const pct=Math.round(Number(dup.similarity||1)*100);
              return '<div class="semantic-dedup-item is-remove">'+dedupThumbMarkup(dup)+'<div><span class="semantic-dedup-tag is-remove">将合并移除 · '+pct+'%</span><strong>'+escape(dup.title)+'</strong><small>'+escape(dedupMetaLine(dup))+'</small></div>'
                +'<button type="button" class="button small" data-semantic-dedup-keep="'+escape(dup.id)+'" data-semantic-dedup-group="'+escape(group.group_id)+'" '+(busy||collapsing?'disabled':'')+'>改为保留</button></div>';
            }).join("")+'</div></div>'
            +'<div class="semantic-dedup-group-foot"><button type="button" class="button small" data-semantic-merge-group="'+escape(group.group_id)+'" '+(busy||collapsing?'disabled':'')+'>合并此组 ('+group.remove.length+')</button></div>'
            +'</article>';
        }).join("")+'</div></div>';
    }
    if(similarPairs.length){
      const canAction=Boolean(dedupScan?.edit_token);
      html+='<details class="semantic-dedup-similar"'+(dedupSimilarOpen?' open':'')+'><summary>疑似相似 / 换字变体 ('+similarPairs.length+' 对 · 可按需保留主图合并或忽略)</summary><ul class="semantic-dedup-similar-list">'+similarPairs.slice(0,12).map(pair=>{
        const resolved=resolveSoftPair(pair);
        const pct=Math.round(Number(pair.similarity||0)*100);
        const leftIsPrimary=String(resolved.keep.id)===String(pair.left.id);
        const leftBadge=leftIsPrimary?'<span class="semantic-dedup-tag is-keep">主图</span>':'';
        const rightBadge=!leftIsPrimary?'<span class="semantic-dedup-tag is-keep">主图</span>':'';
        return '<li class="semantic-dedup-similar-row"><div class="semantic-dedup-similar-info">'
          +'<span class="semantic-dedup-similar-side">'+dedupThumbMarkup(pair.left)+'<span>'+leftBadge+'<strong>'+escape(pair.left.title)+'</strong></span></span>'
          +'<span class="semantic-dedup-similar-meta">↔ '+escape(pair.label||'疑似相似')+' ('+pct+'%)</span>'
          +'<span class="semantic-dedup-similar-side">'+dedupThumbMarkup(pair.right)+'<span>'+rightBadge+'<strong>'+escape(pair.right.title)+'</strong></span></span>'
          +'</div><div class="semantic-dedup-similar-actions">'
          +'<button type="button" class="button small primary" data-semantic-soft-merge="'+escape(resolved.pairKey)+'" title="保留《'+escape(resolved.keep.title)+'》并合并移除《'+escape(resolved.remove.title)+'》" '+(busy||!canAction?'disabled':'')+'>保留主图合并</button>'
          +'<button type="button" class="button small" data-semantic-soft-swap="'+escape(resolved.pairKey)+'" '+(busy?'disabled':'')+'>切换主图</button>'
          +'<button type="button" class="button small" data-semantic-soft-ignore="'+escape(resolved.pairKey)+'" '+(busy||!canAction?'disabled':'')+'>标记为不同（忽略）</button>'
          +'<button type="button" class="button small" data-semantic-open="'+escape(pair.left.id)+'" data-semantic-kind="reaction">查看左项</button>'
          +'<button type="button" class="button small" data-semantic-open="'+escape(pair.right.id)+'" data-semantic-kind="reaction">查看右项</button>'
          +'</div></li>';
      }).join("")+'</ul></details>';
    }
    html+='</section>';
    return html;
  }
  function renderLearning(cfg,group) {
    const current=shown=>draft?{...cfg,...draft}[shown]:cfg[shown];
    const catalog=state.catalog||{},slangCount=Number(catalog.slang?.total||0),reactionCount=Number(catalog.reaction?.total||0);
    const counts=group?`${slangCount} 条黑话 · ${reactionCount} 项素材`:`${reactionCount} 项素材`;
    let html='<div class="settings-heading"><div><h2>'+(globalSettingsOnly?'全局语义策略':'语义目录')+'</h2></div><div class="refresh-cluster"><span class="semantic-state '+escape(state.state)+'">'+escape({ready:"嵌入已就绪",lexical_fallback:"关键词回退",disabled:"已停用"}[state.state]||"状态待核对")+'</span>'+(refreshedAt?'<span class="refresh-stamp" role="status">刚刚已刷新 '+escape(refreshedAt)+'</span>':'')+'<button type="button" class="lh-refresh'+(refreshing?' is-refreshing':'')+'" data-semantic="refresh" aria-label="重新读取" title="重新读取" aria-busy="'+(refreshing?'true':'false')+'" '+(busy?'disabled':'')+'><i data-lucide="refresh-cw"></i></button></div></div>';
    if(message)html+='<p class="semantic-feedback'+(conflict?" semantic-conflict":"")+'" role="status">'+escape(message)+'</p>';
    if(!globalSettingsOnly){
    html+='<section class="semantic-learning-catalog" aria-label="语义条目"><header class="semantic-learning-heading"><h3>语义条目 · 阵列</h3><span>'+escape(counts)+'</span></header>';
    if(group&&state.sessions?.length)html+='<label class="semantic-session">群会话<select id="semanticSession" aria-label="群会话">'+state.sessions.map((id,index)=>'<option value="'+escape(id)+'" '+(id===state.session_id?'selected':'')+'>'+escape(id===target()?.group_id?'主群会话':'群会话 '+(index+1))+'</option>').join('')+'</select></label>';
    if(!state.selection_ready&&!state.reaction_ready)html+='<p class="semantic-learning-empty" role="status">该群会话暂无语义条目</p>';
    else {
      html+='<div class="semantic-learning-toolbar"><form id="semanticSearch">';
      if(group)html+='<select name="kind" aria-label="素材类型"><option value="slang" '+(kind==="slang"?'selected':'')+'>群黑话</option><option value="reaction" '+(kind==="reaction"?'selected':'')+'>反应素材</option></select>';
      html+='<input name="query" type="search" maxlength="2000" placeholder="检索语义条目" aria-label="检索语义条目"><button class="button" '+(busy?'disabled':'')+'>检索</button></form>'+
        '<label class="semantic-import button"><span>导入素材</span><input id="semanticFile" type="file" multiple accept="image/png,image/jpeg,image/webp,image/gif" '+(busy?'disabled':'')+'></label>'+
        (kind==="reaction"?batchAnalyzeButton():"")+'</div>';
      if(result)html+='<div class="semantic-results"><strong>检索结果</strong><span>'+(result.embedded||0)+'/'+(result.eligible||0)+' 已建索引</span>'+(result.items||[]).map((item,index)=>'<button data-semantic-open="'+escape(item.id)+'" data-semantic-kind="'+escape(item.kind||kind)+'">'+escape(item.payload.name||item.payload.term||'未命名条目 '+(index+1))+'</button>').join('')+'</div>';
      const rows=(state.items||[]).map(item=>{
        const payload=item.payload||{},itemKind=item.kind||kind,slang=itemKind==="slang";
        const migrated=payload.collection_source==="legacy_migration"||Boolean(payload.legacy_source_id||payload.legacy_filename);
        const source={private_capture:"私聊归纳",group_capture:"群聊归纳",legacy_migration:"V1 表情迁移"}[payload.collection_source]||(migrated?"V1 表情迁移":"手工收录");
        const title=payload.name||payload.term||"未命名";
        const detail=payload.meaning||payload.description||payload.usage||"";
        const sourceUrl=imageSource(item.thumbnail_url||item.image_url||payload.image_url||payload.url);
        const media=slang?'<span class="semantic-row-placeholder semantic-row-slang-mark" aria-hidden="true"><i data-lucide="messages-square"></i></span>':sourceUrl
          ?'<img src="'+escape(sourceUrl)+'" alt="" loading="lazy">'
          :'<span class="semantic-row-placeholder" aria-hidden="true"><i data-lucide="image"></i></span>';
        const stateLabel=item.vector_ready?"向量就绪":"向量待重建";
        const rowKind=slang?"群黑话":"反应素材";
        return '<article class="semantic-row"><div class="semantic-row-media">'+media+'</div><div class="semantic-row-body"><div class="semantic-row-title"><span class="semantic-row-kind">'+rowKind+'</span><strong>'+escape(title)+'</strong></div><p>'+escape(detail)+'</p><small>'+escape(source)+' · v'+escape(item.revision)+' · '+(item.enabled?'已启用':'已停用')+' · '+stateLabel+(item.source_valid===false?' · 来源已失效':'')+'</small></div><button class="button small" type="button" data-semantic-open="'+escape(item.id)+'" data-semantic-kind="'+escape(itemKind)+'">编辑</button></article>';
      }).join('');
      html+='<div class="semantic-list">'+rows+'</div>';
      if(!state.items?.length)html+='<p class="semantic-learning-empty">暂无语义条目</p>';
      if(window.CompanionAutoScroll){
        if(Object.values(after).some(Boolean)||state.items?.length)html+='<div class="semantic-autoscroll" data-semantic-autoscroll></div>';
      }else if(Object.values(after).some(Boolean)){
        html+='<button class="button" data-semantic="more" '+(busy?'disabled':'')+'>加载更多</button>';
      }
    }
    html+='</section>';
    }
    const currentFlags=visibleFlags();
    const coreFlags=currentFlags.filter(([id])=>["enabled","vision_review"].includes(id));
    const memoryFlags=currentFlags.filter(([id])=>["memory_enabled","slang_enabled","slang_learning","slang_web_search_enabled"].includes(id));
    const coreNumbers=semanticNumberFields.filter(([id])=>["timeout_seconds","batch_size"].includes(id));
    const memoryNumbers=semanticNumberFields.filter(([id])=>!coreNumbers.some(([field])=>field===id));
    const flagMarkup=items=>'<div class="semantic-flags">'+items.map(([id,label])=>toggle(id,label,current(id))).join('')+'</div>';
    const learningProviders=visibleProviders();
    const providerMarkup='<div class="semantic-providers">'+learningProviders.map(([id,label,type,emptyLabel])=>'<label>'+label+'<select name="'+id+'">'+options(state.providers?.[type],current(id),emptyLabel)+'</select></label>').join('')+'</div>'
      +(!(state.providers?.embedding||[]).length?'<p class="semantic-meta">没有读到向量模型。请先在 AstrBot 的模型服务页添加 embedding 类型的 Provider，再回到这里选择。</p>':'');
    const numberMarkup=items=>'<div class="semantic-providers">'+items.map(([id,label,min,max,step])=>{
      const raw=current(id),value=id==="learning_interval_seconds"&&Number.isFinite(Number(raw))?Math.round(Number(raw)/60):raw;
      return '<label>'+label+'<input name="'+id+'" type="number" min="'+min+'" max="'+max+'" step="'+(step||1)+'" value="'+escape(value??'')+'"></label>';
    }).join('')+'</div>';
    html+='<form id="semanticSettings" class="semantic-learning-settings"><section class="semantic-config-panel"><header><h3>语义目录与提供方</h3></header>'+
      flagMarkup(coreFlags)+providerMarkup+numberMarkup(coreNumbers)+'</section>'+
      '<section class="semantic-config-panel"><header><h3>语义记忆与群聊黑话</h3></header>'+
      flagMarkup(memoryFlags)+numberMarkup(memoryNumbers)+
      '<nav class="semantic-learning-links" aria-label="相关配置"><button type="button" data-go="manage" data-manage="models"><span>语义提供方</span><i data-lucide="arrow-up-right"></i></button>'+
      '<button type="button" data-go="manage" data-manage="expression" data-manage-subtab="reaction"><span>语义反应素材</span><i data-lucide="arrow-up-right"></i></button>'+
      '<button type="button" data-go="memories"><span>每日反思与经历</span><i data-lucide="arrow-up-right"></i></button></nav></section>'+
      '<div class="semantic-learning-actions"><button class="button primary" type="submit" '+(busy?'disabled':'')+'>'+(draft?'保存草稿':'保存配置')+'</button>'+
      (draft?'<button class="button" type="button" data-semantic="discard">放弃草稿</button>':'')+
      (globalSettingsOnly?'':'<button class="button" type="button" data-semantic="reindex" '+(busy||!state.selection_ready?'disabled':'')+'>重建当前索引</button>')+'</div></form>';
    return html;
  }
  function render(renderOpts = {}) {
    if(!current())return;
    root?.classList?.toggle?.("semantic-expression-view", view === "expression");
    root?.classList?.toggle?.("semantic-learning-view", view !== "expression");
    if(!product.hosted()){destroyAutoLoader();clearDrawerTimers();drawerEl=null;root.innerHTML='<div class="settings-heading"><div><h2>语义理解与素材</h2></div></div><p class="memory-notice" role="status">角色与会话目录暂未读到。</p><div class="semantic-actions"><button class="button" type="button" data-workspace-retry>重新读取</button></div>';return;}
    if(!state){
      destroyAutoLoader();clearDrawerTimers();drawerEl=null;
      const action=busy?"":'<div class="semantic-actions"><button class="button" type="button" data-semantic="retry">重新读取</button></div>';
      root.innerHTML='<div class="settings-heading"><div><h2>语义理解与素材</h2></div></div>'
        +'<p class="memory-notice" role="status">'+escape(message||"正在读取实际配置…")+'</p>'+action;
      return;
    }
    const cfg=state.settings,group=target()?.scope_kind==="group";
    /* 有草稿时按草稿渲染：冲突重读之后用户填的值仍在。 */
    const shown=draft?{...cfg,...draft}:cfg;
    const currentViewFlags=visibleFlags(),currentViewProviders=visibleProviders(),currentViewNumbers=visibleNumbers();
    const kinds=visibleKinds(group);
    if(view==="learning"){
      commitView(renderLearning(cfg,group), renderOpts);
      return;
    }
    const heading=view==="expression"?"表情配图":group?"群词义与语义设置":"语义理解与学习素材";
    let html='<div class="settings-heading"><div><h2>'+heading+'</h2></div><div class="refresh-cluster"><span class="semantic-state '+escape(state.state)+'">'+escape({ready:"嵌入已就绪",lexical_fallback:"关键词回退",disabled:"已停用"}[state.state]||"状态待核对")+'</span>'+(refreshedAt?'<span class="refresh-stamp" role="status">刚刚已刷新 '+escape(refreshedAt)+'</span>':'')+'<button type="button" class="lh-refresh'+(refreshing?' is-refreshing':'')+'" data-semantic="refresh" aria-label="重新读取" title="重新读取" aria-busy="'+(refreshing?'true':'false')+'" '+(busy?'disabled':'')+'><i data-lucide="refresh-cw"></i></button></div></div>';
    if(message)html+='<p class="semantic-feedback'+(conflict?" semantic-conflict":"")+'" role="status">'+escape(message)+'</p>';
    html+='<section class="semantic-section"><div class="semantic-heading"><h3>'+(view==="expression"?"表情使用与自动收录":"语义模型与学习")+(view==="expression"?window.CompanionWorkbench.scopeHintMarkup("表情包使用、自动收录与检索策略由所有账号与角色共用。\n主动联系使用表情包需开启「允许主动消息带表情包」。", "查看表情设置范围与使用说明"):"")+'</h3></div><form id="semanticSettings">';
    html+='<div class="semantic-flags">'+currentViewFlags.map(([id,label])=>toggle(id,label,shown[id])).join("")+'</div>';
    const currentViewSelects=visibleSelects();
    if(currentViewProviders.length||currentViewNumbers.length||currentViewSelects.length)html+='<div class="semantic-providers">';
    currentViewProviders.forEach(([id,label,type,emptyLabel])=>html+='<label data-semantic-field="'+id+'">'+label+'<select name="'+id+'">'+options(state.providers?.[type],shown[id]??"",emptyLabel)+'</select></label>');
    currentViewNumbers.forEach(([id,label,min,max,step])=>{const rawValue=shown[id]??numberDefaults[id];
      const value=percentageFields.has(id)?Number(rawValue||0)*100:
      id==="learning_interval_seconds"?Math.round(Number(rawValue||0)/60):rawValue??"";
      html+='<label data-semantic-field="'+id+'">'+label+'<input name="'+id+'" type="number" min="'+min+'" max="'+max+'" step="'+(step||1)+'" value="'+value+'"></label>';});
    currentViewSelects.forEach(([id,label,choices])=>{const currentVal=shown[id]??selectDefaults[id]??"";html+='<label data-semantic-field="'+id+'">'+label+'<select name="'+id+'">'+choices.map(([value,text])=>'<option value="'+escape(value)+'" '+(currentVal===value?'selected':'')+'>'+escape(text)+'</option>').join('')+'</select></label>';});
    if(currentViewProviders.length||currentViewNumbers.length||currentViewSelects.length)html+='</div>';
    if(view==="expression")html+='<p class="semantic-meta semantic-vision-hint" data-vision-engine-hint>'+escape(visionEngineHintText(shown.vision_review_engine??selectDefaults.vision_review_engine))+'</p>';
    if(currentViewProviders.some(([,,type])=>type==="embedding")&&!(state.providers?.embedding||[]).length)html+='<p class="semantic-meta">没有读到向量模型。请先在 AstrBot 的模型服务页添加 embedding 类型的 Provider，再回到这里选择。</p>';
    html+='<div class="semantic-actions"><button class="button primary" type="submit" '+(busy?"disabled":"")+'>'+(draft?'保存草稿':'保存配置')+'</button>';
    /* 冲突时更要能放弃：否则用户只剩「按新版本再存一次」一条路。 */
    if(draft)html+='<button class="button" type="button" data-semantic="discard">放弃草稿</button>';
    html+='<button class="button" type="button" data-semantic="reindex" '+(busy||!state.selection_ready?"disabled":"")+'>重建当前索引</button>';
    if((view==="expression"||kind==="reaction")&&!globalSettingsOnly){
      const tombCount=Math.max(0,Number(state.catalog?.reaction?.tombstone_count||0));
      const hasToken=Boolean(state.catalog?.reaction?.dedup_edit_token);
      html+='<button class="button" type="button" data-semantic="clear-tombstones" '+(busy||!catalogReady("reaction")||!tombCount||!hasToken?"disabled":"")+' title="'+(tombCount?"清空已记住的拒绝、删除和审核不通过记录":"当前没有已记住的拒绝记录")+'">重置拒绝记忆'+(tombCount?' ('+tombCount+')':'')+'</button>';
    }
    html+='</div></form>';
    const recentErrors=Object.keys(state.errors||{}).length
      ?'最近异常：'+escape([...new Set(Object.values(state.errors).map(code=>localized({code},`处理异常（${code}），请核对模型服务与超时设置。`)))].join("、")) : "";
    if(recentErrors)html+='<p class="semantic-meta semantic-error-note">'+recentErrors+'</p>';
    html+='</section>';
    if(view==="expression")html+=collectionSummary(state.reaction_collection,state.catalog?.reaction,state.reaction_collection_circuit);
    const reactionCatalog=state.catalog?.reaction||{};
    const reactionEnabled=Math.max(0,Number(reactionCatalog.enabled||0));
    const reactionAwaiting=Math.max(0,Number(reactionCatalog.awaiting_confirmation||0));
    const reactionDisabledTotal=Math.max(0,Number(reactionCatalog.disabled||0));
    const reactionManuallyDisabled=typeof reactionCatalog.manually_disabled==="number"
      ?Math.max(0,reactionCatalog.manually_disabled):Math.max(0,reactionDisabledTotal-reactionAwaiting);
    const reactionTotalValue=Number(reactionCatalog.total);
    const reactionTotal=Math.max(reactionEnabled,Number.isFinite(reactionTotalValue)&&reactionTotalValue>=0?reactionTotalValue:0);
    html+='<section id="semanticReactionCatalog" class="semantic-section"><div class="semantic-heading"><h3>'+(view==="expression"?"表情库":"群词义素材")+(view==="expression"?window.CompanionWorkbench.scopeHintMarkup("图库属于当前小屋角色；切换小屋角色即可查看其表情。", "查看表情库范围"):"")+'</h3><span>'+(view==="expression"?'可用 '+reactionEnabled+' / '+reactionTotal+' 项':'群词义 '+(state.catalog?.slang?.enabled||0)+' 项')+'</span></div>';
    if(group&&state.sessions?.length)html+='<label class="semantic-session">群会话<select id="semanticSession" aria-label="群会话">'+state.sessions.map((id,index)=>'<option value="'+escape(id)+'" '+(id===state.session_id?'selected':'')+'>'+escape(id===target()?.group_id?'主群会话':'群会话 '+(index+1))+'</option>').join('')+'</select></label>';
    if(kinds.length===1&&!catalogReady(kinds[0]))html+='<p class="memory-notice">当前群会话尚无可验证的成员输入；收到群消息后即可管理。</p>';
    else if(kinds.length) {
      /* 表情 / 群词义两个切页：按 ARIA tabs 写全（tablist + tab + 一个 tabpanel），
         之前只给了 role="tab"，读屏器报「标签页」却找不到受控面板。 */
      if(kinds.length>1)html+='<div class="semantic-toolbar"><div class="semantic-tabs" role="tablist"><button role="tab" id="semantic-tab-reaction" aria-controls="semantic-panel" aria-selected="'+(kind==="reaction")+'" data-semantic-kind="reaction">表情</button><button role="tab" id="semantic-tab-slang" aria-controls="semantic-panel" aria-selected="'+(kind==="slang")+'" data-semantic-kind="slang">群词义</button></div>';
      else html+='<div class="semantic-toolbar"><span class="semantic-kind-label">'+(kind==="reaction"?"表情素材":"当前群词义")+'</span>';
      if(catalogReady())html+='<form id="semanticSearch"><input name="query" type="search" maxlength="2000" placeholder="检索'+(kind==="reaction"?"表情":"群词义")+'" aria-label="检索素材"><button class="button" '+(busy?"disabled":"")+'>检索</button></form>';
      html+='</div>';
      html+=`<div id="semantic-panel" role="tabpanel"${kinds.length>1?` aria-labelledby="semantic-tab-${kind}"`:""}>`;
      if(!catalogReady())html+='<p class="memory-notice">当前群会话尚无可验证的成员输入；收到群消息后即可管理。</p>';
      else {
      if(kind==="reaction"){
        const filterSpecs=[
          ["enabled",`已启用 (${reactionEnabled})`,false],
          ["awaiting_confirmation",`待人工确认 (${reactionAwaiting})`,reactionAwaiting>0],
          ["disabled",`已停用 (${reactionManuallyDisabled})`,false],
          ["all",`全部 (${reactionTotal})`,false],
        ];
        html+='<div class="semantic-filter-tabs" role="tablist" aria-label="表情库筛选">'+filterSpecs.map(([value,label,highlight])=>
          '<button type="button" role="tab" class="semantic-filter-tab'+(collectionFilter===value?' is-active':'')+(highlight?' is-highlight':'')+'" aria-selected="'+(collectionFilter===value?'true':'false')+'" data-semantic-filter="'+value+'">'+(highlight?'<span class="semantic-filter-dot" aria-hidden="true"></span>':'')+escape(label)+'</button>'
        ).join("")+'</div>';
        html+='<div class="semantic-catalog-tools"><label class="semantic-import button"><span>导入素材</span><input id="semanticFile" type="file" multiple accept="image/png,image/jpeg,image/webp,image/gif" '+(busy?"disabled":"")+'></label>'+batchAnalyzeButton()+'<button class="button" type="button" data-semantic="scan-duplicates" '+(busy?'disabled':'')+'>扫描去重</button></div>';
        if(!dedupScan)html+=renderSoftMergeToast();
        html+=renderDedupPanel();
        if((state.items||[]).length){
          const loadedIds=(state.items||[]).map(item=>String(item.id));
          const selectedCount=loadedIds.filter(id=>selectedReactionIds.has(id)).length;
          const allSelected=loadedIds.length>0&&selectedCount===loadedIds.length;
          html+='<div class="semantic-batch-bar" role="region" aria-label="批量表情操作">'
            +'<label class="semantic-batch-select-all"><input type="checkbox" data-semantic-select-all '+(allSelected?'checked':'')+' '+(busy?'disabled':'')+'><span>全选已加载 ('+selectedCount+'/'+loadedIds.length+')</span></label>'
            +'<div class="semantic-batch-actions">'
            +(collectionFilter==="awaiting_confirmation"
              ?'<button class="button small primary" type="button" data-semantic="batch-confirm" '+(busy||!selectedCount?'disabled':'')+'>批量通过所选'+(selectedCount?' ('+selectedCount+')':'')+'</button>'
                +'<button class="button small danger" type="button" data-semantic="batch-reject" '+(busy||!selectedCount?'disabled':'')+'>批量拒绝并删除所选'+(selectedCount?' ('+selectedCount+')':'')+'</button>'
              :'<button class="button small danger" type="button" data-semantic="batch-delete" '+(busy||!selectedCount?'disabled':'')+'>批量删除所选'+(selectedCount?' ('+selectedCount+')':'')+'</button>')
            +(selectedCount?'<button class="button small" type="button" data-semantic="clear-selected" '+(busy?'disabled':'')+'>清除选择</button>':'')
            +(collectionFilter==="awaiting_confirmation"&&reactionAwaiting>loadedIds.length
              ?'<button class="button small" type="button" data-semantic="batch-confirm-all" '+(busy?'disabled':'')+'>全部通过 ('+reactionAwaiting+')</button>'
                +'<button class="button small danger" type="button" data-semantic="batch-reject-all" '+(busy?'disabled':'')+'>全部拒绝并删除 ('+reactionAwaiting+')</button>'
              :'')
            +'</div></div>';
        }
      }
      if(result)html+='<div class="semantic-results"><strong>检索结果 · '+(result.mode==="hybrid"?"语义与关键词":"关键词")+'</strong><span>'+(result.embedded||0)+'/'+(result.eligible||0)+' 已建索引'+(result.fallback_reason?" · 模型暂不可用":"")+'</span>'+(result.items||[]).map((item,index)=>'<button data-semantic-open="'+escape(item.id)+'">'+escape(item.payload.name||item.payload.term||'未命名素材 '+(index+1))+' · '+Number(item.score).toFixed(2)+'</button>').join("")+'</div>';
      html+='<div class="semantic-list">'+(state.items||[]).map(item=>{const payload=item.payload||{};const migrated=payload.collection_source==="legacy_migration"||Boolean(payload.legacy_source_id||payload.legacy_filename);const source={private_capture:"私聊自动收录",group_capture:"群聊自动收录",legacy_migration:"V1 表情迁移"}[payload.collection_source]||(migrated?"V1 表情迁移":"手动收录");
        const analysisCode=migrated&&(!payload.analysis||payload.analysis==="pending")
          ?(payload.manual_fields?.length?"legacy_imported":"legacy_pending"):payload.analysis;
        const analysis={auto_reviewed:"已通过视觉审核",analyzed:"已识别",legacy_imported:"V1 迁移保留标注",legacy_pending:"V1 迁移 · 待补全",pending:"待识别",manual:"手工标注"}[analysisCode]||"待标注";
        const awaiting=kind==="reaction"&&isAwaitingConfirmation(item);
        const collectionState=awaiting?"待人工确认":"";
        const sourceUrl=imageSource(item.thumbnail_url||item.image_url||payload.image_url||payload.url);
        const media=sourceUrl?'<img src="'+escape(sourceUrl)+'" alt="" loading="lazy">':'<span class="semantic-row-placeholder" aria-hidden="true"><i data-lucide="image"></i></span>';
        const title=payload.name||payload.term||"未命名";
        const detail=payload.description||payload.meaning||"待标注";
        const stateClass=awaiting?"is-awaiting":item.enabled?"is-enabled":"is-disabled";
        const stateText=awaiting?"待确认":item.enabled?"已启用":"已停用";
        const checkBox=kind==="reaction"
          ?'<label class="semantic-row-check"><input type="checkbox" data-semantic-select="'+escape(item.id)+'" '+(selectedReactionIds.has(String(item.id))?'checked':'')+' aria-label="选择 '+escape(title)+'"></label>'
          :'';
        const actions=awaiting
          ?'<div class="semantic-row-actions">'
            +'<button class="button small primary" type="button" data-semantic-confirm="'+escape(item.id)+'" data-semantic-revision="'+escape(item.revision)+'" '+(busy?'disabled':'')+'>通过启用</button>'
            +'<button class="button small danger" type="button" data-semantic-reject="'+escape(item.id)+'" data-semantic-revision="'+escape(item.revision)+'" '+(busy?'disabled':'')+'>拒绝删除</button>'
            +'<button class="button small" type="button" data-semantic-open="'+escape(item.id)+'">编辑</button>'
            +'</div>'
          :'<button class="button small" type="button" data-semantic-open="'+escape(item.id)+'">编辑</button>';
        const similarBadge=kind==="reaction"?similarBadgeMarkup(payload, true):"";
        return '<article class="semantic-row'+(awaiting?' is-awaiting-card':'')+'" data-semantic-open="'+escape(item.id)+'"><div class="semantic-row-media">'+checkBox+media+'<span class="semantic-row-state '+stateClass+'">'+stateText+'</span></div><div class="semantic-row-body"><strong>'+escape(title)+'</strong>'+similarBadge+'<p>'+escape(detail)+'</p><small>'+escape(collectionState||source)+' · '+escape(analysis)+(item.source_valid===false?" · 来源已失效":"")+'</small></div>'+actions+'</article>';}).join("")+'</div>';
      if(!state.items?.length){
        if(kind==="reaction"&&collectionFilter==="awaiting_confirmation"){
          html+='<p class="memory-notice">当前没有待人工确认的表情素材。</p>';
        }else if(kind==="reaction"&&collectionFilter==="enabled"&&reactionAwaiting>0){
          html+='<div class="semantic-empty-callout" role="status"><span>当前没有已启用的表情素材（另有 '+reactionAwaiting+' 项待人工确认）</span><button type="button" class="button small primary" data-semantic-filter="awaiting_confirmation">去查看待人工确认</button></div>';
        }else{
          html+='<p class="memory-notice">当前没有素材。</p>';
        }
      }
      if(window.CompanionAutoScroll){
        if(state.next_after||state.items?.length)html+='<div class="semantic-autoscroll" data-semantic-autoscroll></div>';
      }else if(state.next_after){
        html+='<button class="button" data-semantic="more" '+(busy?'disabled':'')+'>加载更多</button>';
      }
      }
      html+='</div>';
    }
    if(kinds.length)html+='</section>';
    commitView(html, renderOpts);
  }
  function collectionSummary(summary,catalog={},circuit=null) {
    const totals=summary?.totals||{},recent=summary?.recent||[];
    const labels={added:"已自动启用",pending_confirmation:"待人工确认",duplicate:"重复跳过",
      rejected:"审核拒绝",failed:"处理失败",cancelled:"已取消",checking:"正在审核"};
    const scopes=[["private_capture","私聊"],["group_capture","群聊"]];
    const enabled=Math.max(0,Number(catalog.enabled||0));
    /* 部分旧宿主只返回 enabled；可用素材不能显示成多于全部素材。 */
    const rawTotal=Number(catalog.total);
    const total=Math.max(enabled,Number.isFinite(rawTotal)&&rawTotal>=0?rawTotal:0);
    /* 待处理与识别比例只按当前图库实际状态计算，不叠加单调递增的历史收录累计值。 */
    const pendingAnalysis=Math.max(0,Number(catalog.pending||0));
    const awaitingConfirmation=Math.max(0,Number(catalog.awaiting_confirmation||0));
    const pending=pendingAnalysis+awaitingConfirmation;
    const recognized=Math.min(total,Math.max(0,
      typeof catalog.recognized==="number"&&Number.isFinite(catalog.recognized)
        ?catalog.recognized:Math.max(0,total-pendingAnalysis)));
    const ratio=total?Math.min(100,Math.round(recognized/total*100)):0;
    const failedTotal=scopes.reduce((sum,[scopeKey])=>sum+Math.max(0,Number(totals[scopeKey]?.failed||0)),0);
    const hasFailures=failedTotal>0||Boolean(circuit?.open)||Number(circuit?.consecutive_failures||0)>0||recent.some(row=>row.status==="failed");
    const pendingJumpTarget=awaitingConfirmation>0?"awaiting_confirmation":pendingAnalysis>0?"all":"awaiting_confirmation";
    const cards=[["全部素材",total,false],["可用",enabled,false],["已识别",recognized,false],["待处理",pending,true]]
      .map(([label,value,interactive])=>interactive
        ?'<button type="button" class="semantic-catalog-stat is-interactive'+(value>0?' is-highlight':'')+'" data-semantic-filter-jump="'+pendingJumpTarget+'" title="点击跳转到表情库查看待处理条目"><strong>'+value+'</strong><span>'+label+'</span></button>'
        :'<div class="semantic-catalog-stat"><strong>'+value+'</strong><span>'+label+'</span></div>').join('');
    const circuitBanner=circuit?.open
      ?'<div class="semantic-circuit-banner" role="alert"><div><strong>自动收录冷却熔断中</strong><span>连续失败 '+Number(circuit.consecutive_failures||0)+' 次，约 '+Math.max(1,Math.ceil(Number(circuit.cooldown_remaining_seconds||0)/60))+' 分钟后自动恢复'+(circuit.detail||circuit.reason?' · '+escape(circuit.detail||localized({code:circuit.reason},"视觉分析连续失败")):'')+'</span></div><button type="button" class="button small" data-semantic="reset-collection-failures" '+(busy?'disabled':'')+'>重置失败计数并恢复</button></div>'
      :'';
    const quickBar='<div class="semantic-summary-actions">'
      +'<button type="button" class="semantic-awaiting-badge'+(awaitingConfirmation>0?' is-highlight':'')+'" data-semantic-filter-jump="awaiting_confirmation">待人工确认 '+awaitingConfirmation+'</button>'
      +(hasFailures?'<button type="button" class="button small" data-semantic="reset-collection-failures" '+(busy?'disabled':'')+'>重置失败计数'+(failedTotal?' ('+failedTotal+')':'')+'</button>':'')
      +'</div>';
    const stats=scopes.map(([scope,label])=>{
      const counts=totals[scope]||{};
      const value=["added","pending_confirmation","duplicate","rejected","failed","cancelled"]
        .filter(status=>Number(counts[status]||0)>0)
        .map(status=>labels[status]+" "+counts[status]).join(" · ")||"暂无收录记录";
      return '<div class="semantic-collection-scope"><strong>'+label+'</strong><span>'+escape(value)+'</span></div>';
    }).join("");
    const entries=recent.length?recent.slice(0,5).map(row=>{
      const badge=row.status==="failed"||row.code?collectionReasonBadge(row.code||(row.status==="failed"?"failed":""),row.detail):null;
      const badgeHtml=badge?'<span class="semantic-run-badge is-'+badge.tone+'" title="'+escape(badge.title)+'">'+escape(badge.label)+'</span>':'';
      return '<li><span>'+escape(scopes.find(([scope])=>scope===row.scope)?.[1]||"会话")+' · '+escape(labels[row.status]||"状态待核对")+'</span><span class="semantic-run-meta">'+badgeHtml+'<time>'+escape(formatMoment(row.updated_at))+'</time></span></li>';
    }).join(""):'<li class="semantic-collection-empty">当前范围还没有自动收录记录。</li>';
    return '<section class="semantic-collection-summary" aria-label="表情库状态">'+circuitBanner+'<div class="semantic-catalog-stats">'+cards+'</div><div class="semantic-catalog-progress"><strong>自动识别 '+ratio+'%</strong><span><i style="width:'+ratio+'%"></i></span></div>'+quickBar+'<div class="semantic-collection-scopes">'+stats+'</div><ul>'+entries+'</ul></section>';
  }
  function formatMoment(value) {
    if(typeof value!=="number"||!Number.isFinite(value))return "时间未知";
    try{return new Date(value*1000).toLocaleString();}catch(_){return "时间未知";}
  }
  /* 按 id 去重/合并：刷新时后端的窗口可能比上一次短，撤掉旧行等于用户眼前少了几条。 */
  function dedupeRows(rows){
    const seen=new Set();
    return rows.filter(row=>{
      const id=String(row?.id||"");
      if(!id||seen.has(id))return false;
      seen.add(id);return true;
    });
  }
  function mergeRows(previous,incoming){
    const updates=new Map();
    incoming.forEach(row=>{
      const id=String(row?.id||"");
      if(id&&!updates.has(id))updates.set(id,row);
    });
    const existingIds=new Set(previous.map(row=>String(row?.id||"")).filter(Boolean));
    const added=[];
    const seenAdded=new Set();
    incoming.forEach(row=>{
      const id=String(row?.id||"");
      if(!id||existingIds.has(id)||seenAdded.has(id))return;
      seenAdded.add(id);
      added.push(row);
    });
    const updated=previous.map(row=>{
      const id=String(row?.id||"");
      return id&&updates.has(id)?updates.get(id):row;
    });
    return dedupeRows([...added,...updated]);
  }
  /* 目录列表跟着整页滚，重绘前后把窗口位置复位（本页也受 overflow-anchor:none 影响）。 */
  function rememberScroll(){
    return typeof window.scrollY==="number"&&Number.isFinite(window.scrollY)?window.scrollY:null;
  }
  function restoreScroll(value){
    if(value===null||typeof window.scrollTo!=="function")return;
    if(Math.abs((Number(window.scrollY)||0)-value)<=1)return;
    window.scrollTo(0,value);
  }
  /* 按模式逐页读一个 kind：refresh 沿服务端实时 next_after 重读已加载页数，消除游标漂移；
     中途某页失败时停在该页并标记 failed=true，保留前缀与旧行。 */
  async function readChain(type, options = {}) {
    const append = options.append === true;
    const rounds = append ? 1 : Math.min(MAX_REFRESH_PAGES, Math.max(1, Number(options.rounds) || 1));
    const rows = [], used = [];
    let cursor = append ? (options.startCursor || "") : "";
    let next = "", meta = null, failed = false, failure = null;
    for (let round = 0; round < rounds; round += 1) {
      let page;
      try {
        const filterParam = type === "reaction" && collectionFilter && collectionFilter !== "all"
          ? {collection_filter: collectionFilter} : {};
        page = await api("GET", {...selection(), kind:type, ...filterParam, ...(cursor ? {after:cursor} : {})});
      }
      catch (error) { failed = true; failure = error; break; }
      if (!Array.isArray(page?.items)) { failed = true; break; }
      if (!meta) meta = page;
      used.push(cursor);
      rows.push(...page.items);
      const nextCursor = typeof page.next_after === "string" && page.next_after ? page.next_after : "";
      next = nextCursor === cursor ? "" : nextCursor;
      if (!next) break;
      cursor = next;
    }
    return {type, rows, next, used, meta, failed, failure};
  }
  /* 读取有三种模式：
       reset   首次挂载/换类型/换会话：重建页记录，只读第 1 页；
       append  「加载更多」：往后读一页并追加；
       refresh 写操作后/重新读取：沿实时游标重读已加载页数，完整成功时以服务端结果权威替换；
               仅当某个类型失败时保留该类型旧项并明示（导入后仍有下一页时保留顺移项）。 */
  async function load(modeOrOptions = "reset") {
    const opts = typeof modeOrOptions === "object" && modeOrOptions !== null
      ? modeOrOptions
      : {mode: modeOrOptions === true ? "append" : String(modeOrOptions || "reset")};
    const mode = opts.mode || "reset";
    const append = mode === "append", refresh = mode === "refresh";
    const manual = opts.manual === true, afterImport = opts.afterImport === true;
    const silent = refresh && opts.silent === true;
    const preserveDedupAnchor = refresh && (opts.preserveDedupAnchor === true || Boolean(dedupScan));
    if (!current() || !product.hosted() || ((append || refresh) && busy)) return;
    const ticket = ++generation;
    const previous = state;
    const oldItems = previous?.items || [];
    const dedupAnchorTop = preserveDedupAnchor ? captureDedupAnchor() : null;
    const scrollTop = (append || refresh) && dedupAnchorTop === null ? rememberScroll() : null;
    if (!append && !refresh) { message = ""; refreshedAt = ""; appendError = false; appendErrorText = ""; autoLoader?.reset?.(); }
    else if (manual) { message = ""; conflict = false; appendError = false; appendErrorText = ""; }
    else if (append) { appendError = false; appendErrorText = ""; }
    if (!silent) {
      busy = true; refreshing = refresh;
      if (!append && !refresh) state = null;
      render();
    } else {
      refreshing = true;
    }
    try {
      const group = target()?.scope_kind === "group";
      const kinds = view === "learning" ? visibleKinds(group) : [kind];
      const optionsFor = type => refresh
        ? {append: false, startCursor: "", rounds: Math.max(1, loaded[type]?.length || 1)}
        : append ? (after[type] ? {append: true, startCursor: after[type], rounds: 1} : null)
          : {append: false, startCursor: "", rounds: 1};
      const fetchAll = () => Promise.all(kinds.map(type => {
        const plan = optionsFor(type);
        return plan ? readChain(type, plan) : Promise.resolve({type, rows:[], next:"", used:[], meta:null, failed:false, failure:null, skipped:true});
      }));
      let chains = await fetchAll();
      if (!active(ticket)) return;
      if (!append && !refresh && !sessionId && chains[0]?.meta && !chains[0].meta.selection_ready && chains[0].meta.sessions?.length) {
        sessionId = chains[0].meta.sessions[0]; chains = await fetchAll();
      }
      if (!active(ticket)) return;
      const fresh = chains.find(chain => chain.meta)?.meta || null;
      const failure = chains.find(chain => chain.failure)?.failure || null;
      const anyFailed = chains.some(chain => chain.failed);
      if (!fresh) {
        /* 一页都没读到：旧内容原地保留，只提示这次没读到（保留具体错误码的翻译）。 */
        message = failure ? localized(failure, "读取失败，请重试。") : localized({code:"invalid_response"}, "读取失败，请重试。");
        if (append) { appendError = true; appendErrorText = message; }
        return;
      }
      const pendingHiddenIds = pendingRemovedIdSet();
      const rowsByKind = type => oldItems.filter(item => (item.kind || kind) === type);
      const nextRows = [];
      chains.forEach(chain => {
        const cleanIncoming = chain.rows.filter(item => {
          const itemId = String(item?.id || "");
          return !deletedIds.has(itemId) && !pendingHiddenIds.has(itemId);
        });
        const prevKind = rowsByKind(chain.type);
        if (chain.skipped) {
          nextRows.push(...prevKind);
          return;
        }
        if (chain.failed) {
          /* 部分失败：保留该类型旧项并合并已读到的前缀，不缩小页数。 */
          nextRows.push(...(chain.rows.length ? mergeRows(prevKind, cleanIncoming) : prevKind));
          return;
        }
        if (!append && !refresh) {
          loaded[chain.type] = chain.used.length ? chain.used.slice() : [""];
          nextRows.push(...dedupeRows(cleanIncoming));
        } else if (append) {
          loaded[chain.type] = (loaded[chain.type] || [""]).concat(chain.used);
          nextRows.push(...dedupeRows([...prevKind, ...cleanIncoming]));
        } else {
          loaded[chain.type] = chain.used.length ? chain.used.slice() : [""];
          /* 导入新增后若第一页仍未读完（存在下一页），保留被新条目顺移到后页的旧项；
             其余完整刷新以服务端返回权威替换，外部已删除素材即时移除。 */
          nextRows.push(...(afterImport && chain.next ? mergeRows(prevKind, cleanIncoming) : dedupeRows(cleanIncoming)));
        }
        after[chain.type] = chain.next;
      });
      const rows = dedupeRows(nextRows);
      state = {...fresh, items:rows, next_after:after[kind] || null};
      if (dedupScan && fresh?.catalog?.reaction) {
        const freshToken = fresh.catalog.reaction.dedup_edit_token;
        const freshTomb = fresh.catalog.reaction.tombstone_count;
        dedupScan = {
          ...dedupScan,
          ...(typeof freshToken === "string" && freshToken ? {edit_token: freshToken} : {}),
          ...(typeof freshTomb === "number" && Number.isFinite(freshTomb)
            ? {tombstone_stats: {...(dedupScan.tombstone_stats || {}), total: freshTomb}} : {}),
        };
      }
      if (anyFailed || failure) {
        const detail = failure ? localized(failure, "") : "";
        message = detail ? `部分素材读取失败：${detail}` : "部分素材读取失败，已显示其余内容。";
        if (append) { appendError = true; appendErrorText = message; }
      } else {
        appendError = false; appendErrorText = "";
        if (manual) refreshedAt = formatClock();
      }
    }
    catch (error) {
      if (active(ticket)) {
        message = localized(error, "读取失败，请重试。");
        if (append) { appendError = true; appendErrorText = message; }
      }
    }
    finally {
      if (active(ticket)) {
        if (!silent) busy = false;
        refreshing = false;
        render(dedupAnchorTop !== null ? {dedupAnchorTop} : undefined);
        if (dedupAnchorTop === null && scrollTop !== null) restoreScroll(scrollTop);
      }
    }
  }
  function clearPendingSoftMergeTimer(job){
    if(job?.timerId)cancelTimer(job.timerId);
    if(job)job.timerId=0;
  }
  function clearDedupCollapseTimers(){
    for(const timerId of dedupCollapseTimers.values())cancelTimer(timerId);
    dedupCollapseTimers.clear();
    dedupCollapsingGroupIds.clear();
  }
  function restorePendingSoftMergeItem(job){
    if(!job||!state)return;
    const saved=Array.isArray(job.removedCatalogItems)&&job.removedCatalogItems.length
      ?job.removedCatalogItems
      :(job.removedCatalogItem?[{item:job.removedCatalogItem,index:Number(job.removedCatalogIndex||0)}]:[]);
    let nextItems=Array.isArray(state.items)?state.items.slice():[];
    const ordered=saved.slice().sort((a,b)=>a.index-b.index);
    for(const entry of ordered){
      if(!entry?.item)continue;
      if(!nextItems.some(item=>String(item.id)===String(entry.item.id))){
        const idx=Math.max(0,Math.min(nextItems.length,Number(entry.index||0)));
        nextItems.splice(idx,0,entry.item);
      }
    }
    const nextCatalog=job.prevCatalogReaction&&state.catalog
      ?{...state.catalog,reaction:{...job.prevCatalogReaction}}
      :state.catalog;
    state={...state,items:nextItems,catalog:nextCatalog};
  }
  function resetDedupState(){
    clearDedupCollapseTimers();
    dedupScan=null;
    dedupKeepOverrides={};
    dedupSoftKeepOverrides={};
    dedupIgnoredSoftPairs=new Set();
    dedupSimilarOpen=false;
    dedupSessionCleaned=0;
    dedupNotice="";
  }
  function classifyReactionStatus(id){
    const key=String(id||"");
    if(!key)return "unknown";
    for(const pair of (dedupScan?.awaiting_duplicates||[])){
      if(String(pair?.awaiting?.id)===key)return "awaiting";
      if(String(pair?.matched?.id)===key)return pair.matched.enabled?"enabled":"awaiting";
    }
    for(const group of (dedupScan?.library_duplicate_groups||[])){
      for(const member of [group.keep,...(group.remove||[])]){
        if(String(member?.id)===key)return member.enabled===false?"disabled":"enabled";
      }
    }
    for(const pair of (dedupScan?.similar_pairs||[])){
      if(String(pair?.left?.id)===key)return pair.left.enabled===false?"disabled":"enabled";
      if(String(pair?.right?.id)===key)return pair.right.enabled===false?"disabled":"enabled";
    }
    const row=(state?.items||[]).find(item=>String(item?.id)===key);
    if(row){
      if(isAwaitingConfirmation(row))return "awaiting";
      return row.enabled?"enabled":"disabled";
    }
    return "unknown";
  }
  function applyOptimisticCatalogDeltas(removedIds){
    if(!state?.catalog?.reaction||!removedIds.length)return;
    const reaction={...state.catalog.reaction};
    let deltaTotal=0,deltaEnabled=0,deltaAwaiting=0,deltaDisabled=0,deltaManualDisabled=0;
    for(const id of removedIds){
      const status=classifyReactionStatus(id);
      deltaTotal+=1;
      if(status==="awaiting"){deltaAwaiting+=1;deltaDisabled+=1;}
      else if(status==="enabled"){deltaEnabled+=1;}
      else if(status==="disabled"){deltaDisabled+=1;deltaManualDisabled+=1;}
    }
    if(typeof reaction.total==="number")reaction.total=Math.max(0,reaction.total-deltaTotal);
    if(typeof reaction.enabled==="number")reaction.enabled=Math.max(0,reaction.enabled-deltaEnabled);
    if(typeof reaction.awaiting_confirmation==="number")reaction.awaiting_confirmation=Math.max(0,reaction.awaiting_confirmation-deltaAwaiting);
    if(typeof reaction.disabled==="number")reaction.disabled=Math.max(0,reaction.disabled-deltaDisabled);
    if(typeof reaction.manually_disabled==="number")reaction.manually_disabled=Math.max(0,reaction.manually_disabled-deltaManualDisabled);
    state={...state,catalog:{...state.catalog,reaction}};
  }
  function patchDedupScan({removedIds=[],mergedPairs=[],editToken="",tombstoneStats=null,updatedItem=null,cleanedCount=0,skipOptimisticCatalog=false}={}){
    const normalizedRemoved=[...new Set((removedIds||[]).map(String).filter(Boolean))];
    if(!skipOptimisticCatalog&&normalizedRemoved.length){
      applyOptimisticCatalogDeltas(normalizedRemoved);
    }
    if(!dedupScan)return;
    const removedSet=new Set(normalizedRemoved);
    const keepRevMap=new Map();
    for(const pair of (Array.isArray(mergedPairs)?mergedPairs:[])){
      if(pair?.keep_id&&Number.isInteger(pair?.keep_revision)){
        keepRevMap.set(String(pair.keep_id),pair.keep_revision);
      }
    }
    const updatedId=updatedItem?.id?String(updatedItem.id):"";
    const patchEntry=entry=>{
      if(!entry)return entry;
      const id=String(entry.id||"");
      let next=entry;
      if(keepRevMap.has(id)){
        next={...next,revision:keepRevMap.get(id)};
      }
      if(updatedItem&&id===updatedId){
        const nextTitle=updatedItem.payload?.name??updatedItem.title;
        next={
          ...next,
          ...(Number.isInteger(updatedItem.revision)?{revision:updatedItem.revision}:{}),
          ...(typeof updatedItem.enabled==="boolean"?{enabled:updatedItem.enabled}:{}),
          ...(typeof nextTitle==="string"&&nextTitle.trim()?{title:nextTitle.trim()}:{}),
        };
      }
      return next;
    };
    const nextAwaiting=(dedupScan.awaiting_duplicates||[])
      .filter(pair=>{
        const awId=String(pair?.awaiting?.id||"");
        const mId=String(pair?.matched?.id||"");
        if(removedSet.has(awId)||removedSet.has(mId))return false;
        if(updatedItem&&updatedItem.enabled===true&&awId===updatedId)return false;
        return true;
      })
      .map(pair=>({...pair,awaiting:patchEntry(pair.awaiting),matched:patchEntry(pair.matched)}));
    const nextGroups=(dedupScan.library_duplicate_groups||[])
      .map(group=>{
        const members=[group.keep,...(group.remove||[])]
          .filter(member=>member&&!removedSet.has(String(member.id)))
          .map(patchEntry);
        if(members.length<2){
          delete dedupKeepOverrides[group.group_id];
          return null;
        }
        if(dedupKeepOverrides[group.group_id]&&removedSet.has(String(dedupKeepOverrides[group.group_id]))){
          delete dedupKeepOverrides[group.group_id];
        }
        return {...group,keep:members[0],remove:members.slice(1)};
      })
      .filter(Boolean);
    const nextSimilar=(dedupScan.similar_pairs||[])
      .filter(pair=>!removedSet.has(String(pair?.left?.id))&&!removedSet.has(String(pair?.right?.id)))
      .map(pair=>({...pair,left:patchEntry(pair.left),right:patchEntry(pair.right)}));
    const nextTotalScanned=Math.max(0,Number(dedupScan.total_scanned||0)-removedSet.size);
    dedupScan={
      ...dedupScan,
      total_scanned:nextTotalScanned,
      edit_token:editToken||dedupScan.edit_token,
      tombstone_stats:tombstoneStats||dedupScan.tombstone_stats,
      awaiting_duplicates:nextAwaiting,
      library_duplicate_groups:nextGroups,
      similar_pairs:nextSimilar,
    };
    if(Number(cleanedCount)>0){
      dedupSessionCleaned+=Number(cleanedCount);
    }
  }
  async function commitPendingSoftMerge(options={}){
    const job=pendingSoftMerge;
    if(!job)return true;
    if(job.commitPromise)return job.commitPromise;
    clearPendingSoftMergeTimer(job);
    job.committing=true;
    const onUnmount=options.onUnmount===true;
    const skipReload=options.skipReload===true;
    const ticket=generation;
    if(!onUnmount&&current())render();
    const promise=(async ()=>{
      try{
        const mergePairs=Array.isArray(job.pairs)&&job.pairs.length
          ?job.pairs
          :[{
            keep_id:job.keep.id,
            remove_id:job.remove.id,
            ...(Number.isInteger(job.keep.revision)?{keep_revision:job.keep.revision}:{}),
            ...(Number.isInteger(job.remove.revision)?{remove_revision:job.remove.revision}:{}),
          }];
        const data=await api("POST",{
          ...job.selection,
          action:"cleanup_reaction_duplicates",
          edit_token:job.editToken,
          mode:"merge_library",
          merge_pairs:mergePairs,
        });
        if(pendingSoftMerge===job)pendingSoftMerge=null;
        if(onUnmount||!active(ticket))return true;
        const removedIds=Array.isArray(data?.merged_pairs)&&data.merged_pairs.length
          ?data.merged_pairs.map(p=>String(p.remove_id))
          :(Array.isArray(job.removedIds)?job.removedIds:[String(job.remove.id)]);
        const removedSet=new Set(removedIds);
        for(const removedId of removedSet){
          deletedIds.add(removedId);
          selectedReactionIds.delete(removedId);
        }
        if(state){
          state={...state,items:(state.items||[]).filter(item=>!removedSet.has(String(item.id)))};
        }
        const mergedCount=Number(data?.merged_count??removedSet.size);
        patchDedupScan({
          removedIds:[...removedSet],
          mergedPairs:data?.merged_pairs,
          editToken:data?.edit_token,
          tombstoneStats:data?.tombstone_stats,
          cleanedCount:mergedCount,
          skipOptimisticCatalog:true,
        });
        message=job.kind==="group"
          ?`已合并 ${mergedCount} 项库内重复表情：保留《${job.keep.title}》`
          :`已合并相似表情：保留《${job.keep.title}》`;
        dedupNotice=message;
        render();
        if(!skipReload&&!busy){
          await load({mode:"refresh",silent:true,preserveDedupAnchor:true});
        }
        return true;
      }catch(error){
        if(pendingSoftMerge===job)pendingSoftMerge=null;
        if(!onUnmount&&active(ticket)){
          restorePendingSoftMergeItem(job);
          message=localized(error,"合并失败，请刷新核对。");
          render();
        }
        return false;
      }
    })();
    job.commitPromise=promise;
    return promise;
  }
  async function stageGroupMerge(groupId){
    if(busy||!current()||!dedupScan?.edit_token)return;
    if(dedupCollapsingGroupIds.size>0)return;
    if(pendingSoftMerge){
      const ok=await commitPendingSoftMerge({skipReload:true});
      if(!ok||!current()||!dedupScan?.edit_token)return;
    }
    const rawGroup=(dedupScan.library_duplicate_groups||[]).find(g=>String(g.group_id)===String(groupId));
    if(!rawGroup)return;
    const resolved=resolveDedupGroup(rawGroup);
    const pairs=resolved.remove.map(dup=>({
      keep_id:resolved.keep.id,
      remove_id:dup.id,
      ...(Number.isInteger(resolved.keep.revision)?{keep_revision:resolved.keep.revision}:{}),
      ...(Number.isInteger(dup.revision)?{remove_revision:dup.revision}:{}),
    }));
    if(!pairs.length)return;
    const finalize=async (expectedTicket=null)=>{
      if(!current()||!dedupScan?.edit_token)return;
      if(expectedTicket!==null&&!active(expectedTicket))return;
      if(pendingSoftMerge){
        const ok=await commitPendingSoftMerge({skipReload:true});
        if(!ok||!current()||!dedupScan?.edit_token)return;
        if(expectedTicket!==null&&!active(expectedTicket))return;
      }
      const latestRaw=(dedupScan.library_duplicate_groups||[]).find(g=>String(g.group_id)===String(groupId));
      if(!latestRaw)return;
      const latestResolved=resolveDedupGroup(latestRaw);
      const latestPairs=latestResolved.remove.map(dup=>({
        keep_id:latestResolved.keep.id,
        remove_id:dup.id,
        ...(Number.isInteger(latestResolved.keep.revision)?{keep_revision:latestResolved.keep.revision}:{}),
        ...(Number.isInteger(dup.revision)?{remove_revision:dup.revision}:{}),
      }));
      if(!latestPairs.length)return;
      const removedIds=latestResolved.remove.map(dup=>String(dup.id));
      const removedSet=new Set(removedIds);
      const removedCatalogItems=[];
      const prevCatalogReaction=state?.catalog?.reaction?{...state.catalog.reaction}:null;
      if(state&&Array.isArray(state.items)){
        state.items.forEach((item,index)=>{
          if(removedSet.has(String(item.id)))removedCatalogItems.push({item,index});
        });
        if(removedCatalogItems.length){
          state={...state,items:state.items.filter(item=>!removedSet.has(String(item.id)))};
        }
      }
      applyOptimisticCatalogDeltas(removedIds);
      const job={
        kind:"group",
        groupId:String(groupId),
        keep:{...latestResolved.keep},
        remove:{...latestResolved.remove[0]},
        removedEntries:latestResolved.remove.map(d=>({...d})),
        removedIds,
        pairs:latestPairs,
        editToken:dedupScan.edit_token,
        selection:selection(),
        removedCatalogItems,
        prevCatalogReaction,
        committing:false,
        commitPromise:null,
        timerId:0,
      };
      pendingSoftMerge=job;
      dedupNotice="";
      message="";
      job.timerId=scheduleTimer(()=>{
        if(pendingSoftMerge===job&&!job.committing)commitPendingSoftMerge();
      },SOFT_MERGE_UNDO_MS);
      render();
    };
    const cardEl=!reducedMotion()?root?.querySelector?.(`[data-semantic-dedup-group-card="${String(groupId).replace(/"/g,"")}"]`):null;
    if(cardEl){
      dedupCollapsingGroupIds.add(String(groupId));
      cardEl.classList?.add?.("is-merging-out");
      const collapseTicket=generation;
      const timerId=scheduleTimer(()=>{
        dedupCollapseTimers.delete(String(groupId));
        dedupCollapsingGroupIds.delete(String(groupId));
        if(active(collapseTicket))finalize(collapseTicket);
      },DEDUP_COLLAPSE_MS);
      dedupCollapseTimers.set(String(groupId),timerId);
      return;
    }
    await finalize();
  }
  async function stageSoftMerge(pairKey){
    if(busy||!current()||!dedupScan?.edit_token)return;
    if(dedupCollapsingGroupIds.size>0)return;
    if(pendingSoftMerge){
      const ok=await commitPendingSoftMerge({skipReload:true});
      if(!ok||!current()||!dedupScan?.edit_token)return;
    }
    const targetPair=visibleSoftPairs().find(p=>softPairKey(p.left.id,p.right.id)===pairKey);
    if(!targetPair)return;
    const resolved=resolveSoftPair(targetPair);
    const removeId=String(resolved.remove.id);
    const prevCatalogReaction=state?.catalog?.reaction?{...state.catalog.reaction}:null;
    const removedCatalogItems=[];
    if(state&&Array.isArray(state.items)){
      const removedCatalogIndex=state.items.findIndex(item=>String(item.id)===removeId);
      if(removedCatalogIndex>=0){
        removedCatalogItems.push({item:state.items[removedCatalogIndex],index:removedCatalogIndex});
        state={...state,items:state.items.filter(item=>String(item.id)!==removeId)};
      }
    }
    applyOptimisticCatalogDeltas([removeId]);
    dedupSimilarOpen=true;
    const job={
      kind:"soft",
      pairKey:resolved.pairKey,
      pair:targetPair,
      keep:{...resolved.keep},
      remove:{...resolved.remove},
      removedEntries:[{...resolved.remove}],
      removedIds:[removeId],
      pairs:[{
        keep_id:resolved.keep.id,
        remove_id:resolved.remove.id,
        ...(Number.isInteger(resolved.keep.revision)?{keep_revision:resolved.keep.revision}:{}),
        ...(Number.isInteger(resolved.remove.revision)?{remove_revision:resolved.remove.revision}:{}),
      }],
      editToken:dedupScan.edit_token,
      selection:selection(),
      removedCatalogItems,
      removedCatalogItem:removedCatalogItems[0]?.item||null,
      removedCatalogIndex:removedCatalogItems[0]?.index??-1,
      prevCatalogReaction,
      committing:false,
      commitPromise:null,
      timerId:0,
    };
    pendingSoftMerge=job;
    dedupNotice="";
    message="";
    job.timerId=scheduleTimer(()=>{
      if(pendingSoftMerge===job&&!job.committing)commitPendingSoftMerge();
    },SOFT_MERGE_UNDO_MS);
    render();
  }
  function undoSoftMerge(){
    const job=pendingSoftMerge;
    if(!job||job.committing)return;
    clearPendingSoftMergeTimer(job);
    pendingSoftMerge=null;
    restorePendingSoftMergeItem(job);
    if(job.kind==="soft"){
      dedupSimilarOpen=true;
      message=`已撤销合并，已保留《${job.remove.title}》`;
    }else{
      const count=Array.isArray(job.removedEntries)?job.removedEntries.length:1;
      message=`已撤销本组合并，已恢复 ${count} 项重复素材`;
    }
    dedupNotice=message;
    render();
  }
  async function ignoreSoftPair(pairKey){
    if(busy||!current()||!dedupScan?.edit_token)return;
    if(pendingSoftMerge){
      const ok=await commitPendingSoftMerge({skipReload:true});
      if(!ok||!current()||!dedupScan?.edit_token)return;
    }
    const targetPair=visibleSoftPairs().find(p=>softPairKey(p.left.id,p.right.id)===pairKey);
    if(!targetPair)return;
    const key=softPairKey(targetPair.left.id,targetPair.right.id);
    dedupSimilarOpen=true;
    dedupIgnoredSoftPairs.add(key);
    const ticket=++generation;
    busy=true;message="正在标记为不同…";conflict=false;render();
    try{
      const data=await api("POST",{
        ...selection(),
        action:"ignore_reaction_similar_pair",
        edit_token:dedupScan.edit_token,
        left_id:targetPair.left.id,
        right_id:targetPair.right.id,
      });
      if(!active(ticket))return;
      if(dedupScan){
        dedupScan={
          ...dedupScan,
          edit_token:data?.edit_token||dedupScan.edit_token,
          similar_pairs:(dedupScan.similar_pairs||[]).filter(p=>softPairKey(p?.left?.id,p?.right?.id)!==key),
        };
      }
      message="已标记为不同，后续扫描将忽略此对";
      dedupNotice=message;
      busy=false;render();
    }catch(error){
      if(!active(ticket))return;
      dedupIgnoredSoftPairs.delete(key);
      busy=false;
      message=localized(error,"标记忽略失败，请刷新核对。");
      render();
    }
  }
  async function run(action,payload={}){
    if(busy||!current())return;
    if(pendingSoftMerge){
      const prevToken=pendingSoftMerge.editToken;
      const ok=await commitPendingSoftMerge({skipReload:true});
      if(!ok||!current())return;
      if(payload&&payload.edit_token&&payload.edit_token===prevToken&&dedupScan?.edit_token){
        payload={...payload,edit_token:dedupScan.edit_token};
      }
    }
    const ticket=++generation;
    busy=true;message="正在处理…";conflict=false;render();
    try{
      const data=await api("POST",{...selection(),action,...payload});
      if(!active(ticket))return;
      if(action==="search"){result=data;message="";busy=false;render();return;}
      if(action==="scan_reaction_duplicates"){
        clearDedupCollapseTimers();
        dedupScan=data;
        dedupKeepOverrides={};
        dedupSoftKeepOverrides={};
        dedupIgnoredSoftPairs=new Set();
        dedupSessionCleaned=0;
        dedupNotice="";
        const awaitingCount=Array.isArray(data?.awaiting_duplicates)?data.awaiting_duplicates.length:0;
        const groupCount=Array.isArray(data?.library_duplicate_groups)?data.library_duplicate_groups.length:0;
        const similarCount=Array.isArray(data?.similar_pairs)?data.similar_pairs.length:0;
        dedupSimilarOpen=!awaitingCount&&!groupCount&&similarCount>0;
        message=awaitingCount||groupCount
          ?`扫描完成：发现 ${awaitingCount} 项待确认重复、${groupCount} 组库内重复`
          :similarCount?`扫描完成：未发现完全重复项，发现 ${similarCount} 对疑似相似表情`
          :"扫描完成：未发现重复表情素材";
        busy=false;render();return;
      }
      message={
        configure:"配置已保存",
        reindex:"索引重建已安排",
        import:data.created?"表情已收录":data?.dedup?.match_tier==="perceptual_hard"?"视觉重复图片已跳过":"原图已存在，已跳过重复项",
        analyze:"空白字段已补全，人工标注已保留",
        edit:payload.enabled&&editing&&isAwaitingConfirmation(editing)?"已通过并启用该表情素材":"素材已保存",
        delete:"表情素材已删除",
        confirm_reaction:"已通过并启用该表情素材",
        reject_reaction:"已拒绝并删除该表情素材",
        batch_confirm_reactions:`已批量通过并启用 ${Number(data?.confirmed_count||0)} 张表情素材`+(data?.conflicts?.length?`（${data.conflicts.length} 张版本冲突已跳过）`:""),
        batch_reject_reactions:`已批量拒绝并删除 ${Number(data?.rejected_count||0)} 张表情素材`+(data?.conflicts?.length?`（${data.conflicts.length} 张版本冲突已跳过）`:""),
        reset_collection_failures:"已重置自动收录失败统计与熔断冷却",
        cleanup_reaction_duplicates:(()=>{
          const parts=[];
          if(Number(data?.removed_awaiting_count||0)>0)parts.push(`已清理 ${data.removed_awaiting_count} 项重复待确认表情`);
          if(Number(data?.merged_count||0)>0)parts.push(`已合并 ${data.merged_count} 项库内重复表情`);
          return parts.join("，")||"没有需要清理的重复项";
        })(),
        clear_reaction_tombstones:`已清空 ${Number(data?.cleared||0)} 条拒绝记忆`,
      }[action]||"操作已完成";
      editing=null;busy=false;
      /* 配置保存成功才清草稿；素材类操作不该动设置草稿。 */
      if(action==="configure")draft=null;
      if(action==="import"&&data?.item?.id)deletedIds.delete(String(data.item.id));
      /* 删除掉的素材要记住：先就地摘掉，后续刷新若把旧数据返回来也不能再显示。 */
      if((action==="delete"||action==="reject_reaction")&&payload.id){
        deletedIds.add(String(payload.id));
        selectedReactionIds.delete(String(payload.id));
        if(state)state={...state,items:(state.items||[]).filter(item=>String(item.id)!==String(payload.id))};
        if(dedupScan){
          patchDedupScan({removedIds:[String(payload.id)],cleanedCount:1});
          dedupNotice=message;
        }
      }
      if(action==="confirm_reaction"&&payload.id){
        selectedReactionIds.delete(String(payload.id));
        if(dedupScan){
          patchDedupScan({updatedItem:data?.item||{id:payload.id,enabled:true}});
          dedupNotice=message;
        }
      }
      if(action==="edit"&&payload.id&&dedupScan){
        patchDedupScan({updatedItem:data?.item||{id:payload.id,enabled:Boolean(payload.enabled),payload:payload.values}});
        dedupNotice=message;
      }
      if(action==="batch_reject_reactions"&&Array.isArray(data?.rejected_ids)){
        for(const removedId of data.rejected_ids){
          deletedIds.add(String(removedId));
          selectedReactionIds.delete(String(removedId));
        }
        const removedSet=new Set(data.rejected_ids.map(String));
        if(state)state={...state,items:(state.items||[]).filter(item=>!removedSet.has(String(item.id)))};
        if(dedupScan){
          patchDedupScan({removedIds:[...removedSet],cleanedCount:removedSet.size});
          dedupNotice=message;
        }
      }
      if(action==="batch_confirm_reactions"){
        selectedReactionIds.clear();
        if(dedupScan&&Array.isArray(data?.confirmed_ids)){
          for(const confirmedId of data.confirmed_ids){
            patchDedupScan({updatedItem:{id:confirmedId,enabled:true}});
          }
          dedupNotice=message;
        }
      }
      if(action==="cleanup_reaction_duplicates"){
        const removedIds=[
          ...(Array.isArray(data?.removed_awaiting_ids)?data.removed_awaiting_ids:[]),
          ...(Array.isArray(data?.merged_pairs)?data.merged_pairs.map(p=>p.remove_id):[]),
        ];
        for(const removedId of removedIds){
          deletedIds.add(String(removedId));
          selectedReactionIds.delete(String(removedId));
        }
        if(removedIds.length&&state){
          const removedSet=new Set(removedIds.map(String));
          state={...state,items:(state.items||[]).filter(item=>!removedSet.has(String(item.id)))};
        }
        patchDedupScan({
          removedIds,
          mergedPairs:data?.merged_pairs,
          editToken:data?.edit_token,
          tombstoneStats:data?.tombstone_stats,
          cleanedCount:Number(data?.removed_awaiting_count||0)+Number(data?.merged_count||0),
        });
        dedupNotice=message;
      }
      if(action==="clear_reaction_tombstones"&&dedupScan){
        dedupScan={...dedupScan,edit_token:data?.edit_token||dedupScan.edit_token,tombstone_stats:data?.tombstone_stats||dedupScan.tombstone_stats};
        dedupNotice=message;
      }
      const keepDedupInPlace=Boolean(dedupScan);
      if(keepDedupInPlace)render();
      await load({
        mode:"refresh",
        ...(action==="import"?{afterImport:true}:{}),
        ...(keepDedupInPlace?{silent:true,preserveDedupAnchor:true}:{}),
      });
    }catch(error){
      if(!active(ticket))return;
      busy=false;
      if(action==="configure"&&String(error.message||"").indexOf("settings changed")>=0){
        /* 版本冲突：服务端已被别处改过。把这次提交的内容留作草稿，重读拿到新版本号，
           用户填的值不被服务端旧值覆盖，也不会显示成「已保存」。 */
        conflict=true;
        draft={...(payload.changes||{})};
        message="这份配置已被别处修改。你填的值仍保留在下面，核对后再次保存即可按新版本写入。";
        try{await load("refresh");}catch(_){render();return;}
        return;
      }
      message=localized(error,"操作失败，请刷新核对。");
      render();
    }
  }
  async function open(id){
    if(busy)return;const ticket=++generation;busy=true;message="正在读取原件…";render();
    try{const data=await api("GET",{...selection(),kind,id});if(active(ticket)){editing={...data.item,image_url:data.image_url};message="";}}
    catch(error){if(active(ticket))message=localized(error,"原件暂不可用");}
    finally{if(active(ticket)){busy=false;render();root.querySelector('#semanticEditor [data-semantic="close"]')?.focus?.({preventScroll:true});}}
  }
  function mount(node,options={}){
    unmount();root=node;selectedTarget=options.target||null;selectedSelection=options.selection||null;selectedScopeKey=typeof options.scopeKey==="string"?options.scopeKey:"";
    globalSettingsOnly=options.globalSettingsOnly===true;
    scope=selectedScopeKey||product.scopeKey();state=null;result=null;resetDedupState();selectedReactionIds=new Set();after={};loaded={};deletedIds=new Set();sessionId="";editing=null;message="";busy=false;
    view=["learning","expression"].includes(options?.view)?options.view:"all";
    kind=view==="learning"&&target()?.scope_kind==="group"?"slang":"reaction";
    collectionFilter=defaultCollectionFilter(view,kind);
    abort=new AbortController();
    for(const type of ["focusin","focusout","pointerover","pointerout"])
      node.addEventListener(type,window.CompanionWorkbench.scopeHintReset,{signal:abort.signal});
    node.addEventListener("keydown",window.CompanionWorkbench.scopeHintKeydown,{signal:abort.signal});
    if(typeof document!=="undefined"&&typeof document.addEventListener==="function"){
      document.addEventListener("keydown",event=>{
        if(event.key==="Escape"&&editing&&current()){event.preventDefault();editing=null;render();}
      },{signal:abort.signal});
    }
    if(typeof window!=="undefined"&&typeof window.addEventListener==="function"){
      window.addEventListener("pagehide",()=>{
        if(pendingSoftMerge&&!pendingSoftMerge.committing)commitPendingSoftMerge({onUnmount:true});
      },{signal:abort.signal});
    }
    node.addEventListener("click",async event=>{
      if(window.CompanionWorkbench.scopeHintClick(event))return;
      if(event.target.closest("[data-semantic-select],[data-semantic-select-all],.semantic-row-check"))return;
      const filterJump=event.target.closest("[data-semantic-filter-jump]");
      if(filterJump){
        const nextFilter=filterJump.dataset.semanticFilterJump||"awaiting_confirmation";
        kind="reaction";collectionFilter=nextFilter;selectedReactionIds.clear();result=null;editing=null;after={};loaded={};message="";
        const loadPromise=load();
        const catalogEl=root?.querySelector?.("#semanticReactionCatalog");
        catalogEl?.scrollIntoView?.({behavior:reducedMotion()?"auto":"smooth",block:"start"});
        await loadPromise;
        return;
      }
      const filterTab=event.target.closest("[data-semantic-filter]");
      if(filterTab){
        const nextFilter=filterTab.dataset.semanticFilter||"all";
        if(collectionFilter!==nextFilter){
          collectionFilter=nextFilter;selectedReactionIds.clear();result=null;editing=null;after={};loaded={};message="";load();
        }
        return;
      }
      const confirmBtn=event.target.closest("[data-semantic-confirm]");
      if(confirmBtn){
        const id=confirmBtn.dataset.semanticConfirm;
        const revision=Number(confirmBtn.dataset.semanticRevision);
        if(id&&Number.isInteger(revision))run("confirm_reaction",{id,revision});
        return;
      }
      const rejectBtn=event.target.closest("[data-semantic-reject]");
      if(rejectBtn){
        const id=rejectBtn.dataset.semanticReject;
        const revision=Number(rejectBtn.dataset.semanticRevision);
        if(!id||!Number.isInteger(revision))return;
        const ticket=generation;
        const accepted=typeof window.CompanionConfirm==="function"
          ? await window.CompanionConfirm({title:"拒绝并删除表情素材",message:"拒绝收录并永久删除这条待确认表情？",confirmText:"拒绝删除",danger:true})
          : true;
        if(accepted&&ticket===generation)run("reject_reaction",{id,revision});
        return;
      }
      const dedupKeepBtn=event.target.closest("[data-semantic-dedup-keep]");
      if(dedupKeepBtn){
        const keepId=dedupKeepBtn.dataset.semanticDedupKeep;
        const groupId=dedupKeepBtn.dataset.semanticDedupGroup;
        if(keepId&&groupId){dedupKeepOverrides[groupId]=keepId;render();}
        return;
      }
      const mergeGroupBtn=event.target.closest("[data-semantic-merge-group]");
      if(mergeGroupBtn&&dedupScan?.edit_token){
        const groupId=mergeGroupBtn.dataset.semanticMergeGroup;
        if(groupId)await stageGroupMerge(groupId);
        return;
      }
      const softMergeBtn=event.target.closest("[data-semantic-soft-merge]");
      if(softMergeBtn){
        const pairKey=softMergeBtn.dataset.semanticSoftMerge;
        if(pairKey)await stageSoftMerge(pairKey);
        return;
      }
      const softSwapBtn=event.target.closest("[data-semantic-soft-swap]");
      if(softSwapBtn){
        const pairKey=softSwapBtn.dataset.semanticSoftSwap;
        const targetPair=visibleSoftPairs().find(p=>softPairKey(p.left.id,p.right.id)===pairKey);
        if(targetPair){
          const resolved=resolveSoftPair(targetPair);
          dedupSoftKeepOverrides[pairKey]=resolved.remove.id;
          dedupSimilarOpen=true;
          render();
        }
        return;
      }
      const softIgnoreBtn=event.target.closest("[data-semantic-soft-ignore]");
      if(softIgnoreBtn){
        const pairKey=softIgnoreBtn.dataset.semanticSoftIgnore;
        if(pairKey)await ignoreSoftPair(pairKey);
        return;
      }
      const similarSummary=event.target.closest(".semantic-dedup-similar > summary");
      if(similarSummary){
        dedupSimilarOpen=!Boolean(similarSummary.parentElement?.open);
        return;
      }
      const item=event.target.closest("[data-semantic-open]");if(item){kind=item.dataset.semanticKind||kind;open(item.dataset.semanticOpen);return;}
      const tab=event.target.closest("[data-semantic-kind]");if(tab){if(pendingSoftMerge&&!pendingSoftMerge.committing)await commitPendingSoftMerge({skipReload:true});kind=tab.dataset.semanticKind;collectionFilter=defaultCollectionFilter(view,kind);selectedReactionIds.clear();result=null;resetDedupState();editing=null;after={};loaded={};message="";load();return;}
      const command=event.target.closest("[data-semantic]")?.dataset.semantic;
      if(command==="undo-soft-merge"){undoSoftMerge();return;}
      if(command==="dismiss-dedup-notice"){dedupNotice="";render();return;}
      if(command==="close"){editing=null;render();}
      if(command==="close-dedup"){
        if(pendingSoftMerge&&!pendingSoftMerge.committing)await commitPendingSoftMerge({skipReload:false});
        resetDedupState();
        render();
        return;
      }
      if(command==="scan-duplicates"){run("scan_reaction_duplicates",{include_similar:true});return;}
      if(command==="cleanup-awaiting-dups"&&dedupScan?.edit_token){
        if(pendingSoftMerge&&!pendingSoftMerge.committing){
          const ok=await commitPendingSoftMerge({skipReload:true});
          if(!ok||!current()||!dedupScan?.edit_token)return;
        }
        const ids=(dedupScan.awaiting_duplicates||[]).map(pair=>pair.awaiting.id).filter(Boolean);
        if(!ids.length)return;
        const ticket=generation;
        const accepted=typeof window.CompanionConfirm==="function"
          ? await window.CompanionConfirm({title:"清理待确认重复表情",message:`确认清理这 ${ids.length} 条与已有库重复的待确认表情？已有库内的表情将保持不变。`,confirmText:"一键清理",danger:true})
          : true;
        if(accepted&&ticket===generation)run("cleanup_reaction_duplicates",{edit_token:dedupScan.edit_token,mode:"awaiting_duplicates",remove_awaiting_ids:ids});
        return;
      }
      if(command==="merge-all-dups"&&dedupScan?.edit_token){
        if(pendingSoftMerge&&!pendingSoftMerge.committing){
          const ok=await commitPendingSoftMerge({skipReload:true});
          if(!ok||!current()||!dedupScan?.edit_token)return;
        }
        const pairs=[];
        for(const rawGroup of (dedupScan.library_duplicate_groups||[])){
          const resolved=resolveDedupGroup(rawGroup);
          for(const dup of resolved.remove){
            pairs.push({keep_id:resolved.keep.id,remove_id:dup.id,keep_revision:resolved.keep.revision,remove_revision:dup.revision});
          }
        }
        if(!pairs.length)return;
        const ticket=generation;
        const accepted=typeof window.CompanionConfirm==="function"
          ? await window.CompanionConfirm({title:"合并全部库内重复表情",message:`确认按当前保留方案合并全部 ${pairs.length} 个库内重复副本？使用记录、好感统计与缺失标注会自动汇入保留项。`,confirmText:"全部合并",danger:false})
          : true;
        if(accepted&&ticket===generation)run("cleanup_reaction_duplicates",{edit_token:dedupScan.edit_token,mode:"merge_library",merge_pairs:pairs});
        return;
      }
      if(command==="clear-tombstones"){
        const token=dedupScan?.edit_token||state?.catalog?.reaction?.dedup_edit_token;
        if(!token)return;
        const tombCount=Number(state?.catalog?.reaction?.tombstone_count||0);
        const ticket=generation;
        const accepted=typeof window.CompanionConfirm==="function"
          ? await window.CompanionConfirm({title:"重置拒绝记忆",message:`清空已记住的 ${tombCount} 条拒绝、删除和审核不通过记录？清空后，这些图片再次出现时会重新进入视觉审核。`,confirmText:"确认重置",danger:false})
          : true;
        if(accepted&&ticket===generation)run("clear_reaction_tombstones",{edit_token:token});
        return;
      }
      if(command==="retry")load();
      if(command==="refresh"){if(pendingSoftMerge&&!pendingSoftMerge.committing)await commitPendingSoftMerge({skipReload:true});load({mode:"refresh", manual:true});return;}
      if(command==="more")load("append");
      if(command==="reindex")run("reindex");
      if(command==="reset-collection-failures")run("reset_collection_failures",{});
      if(command==="discard"){draft=null;conflict=false;message="已放弃草稿，显示当前已保存配置。";render();}
      if(command==="analyze"&&editing)run("analyze",{id:editing.id});
      if(command==="analyze-pending")analyzePending();
      if(command==="editor-confirm"&&editing&&kind==="reaction"){
        const form=root?.querySelector?.("#semanticEditor");
        if(form&&typeof FormData==="function"){
          const values=new FormData(form),changes={};
          let hasFormFields=false;
          fields.reaction.forEach(([id])=>{
            const val=values.get(id);
            if(val!==null){changes[id]=val;hasFormFields=true;}
            else changes[id]=editing.payload?.[id]||"";
          });
          if(hasFormFields){
            run("edit",{kind:"reaction",id:editing.id,revision:editing.revision,values:changes,enabled:true});
            return;
          }
        }
        run("confirm_reaction",{id:editing.id,revision:editing.revision});
        return;
      }
      if(command==="editor-reject"&&editing&&kind==="reaction"){
        const currentItem=editing;
        const ticket=generation;
        const accepted=typeof window.CompanionConfirm==="function"
          ? await window.CompanionConfirm({title:"拒绝并删除表情素材",message:"拒绝收录并永久删除这条待确认表情？",confirmText:"拒绝删除",danger:true})
          : true;
        if(accepted&&ticket===generation&&editing===currentItem)run("reject_reaction",{id:currentItem.id,revision:currentItem.revision});
        return;
      }
      if(command==="batch-confirm"){
        const selected=(state?.items||[]).filter(row=>selectedReactionIds.has(String(row.id))).map(row=>({id:row.id,revision:row.revision}));
        if(selected.length)run("batch_confirm_reactions",{items:selected});
        return;
      }
      if(command==="batch-confirm-all"){
        const count=Number(state?.catalog?.reaction?.awaiting_confirmation||0);
        if(!count)return;
        const ticket=generation;
        const accepted=typeof window.CompanionConfirm==="function"
          ? await window.CompanionConfirm({title:"全部通过并启用",message:`确认通过并启用全部 ${count} 条待确认表情？`,confirmText:"全部通过",danger:false})
          : true;
        if(!accepted||ticket!==generation)return;
        run("batch_confirm_reactions",{all_awaiting:true});
        return;
      }
      if(command==="batch-reject-all"){
        const count=Number(state?.catalog?.reaction?.awaiting_confirmation||0);
        if(!count)return;
        const ticket=generation;
        const accepted=typeof window.CompanionConfirm==="function"
          ? await window.CompanionConfirm({title:"全部拒绝并删除",message:`确认永久删除全部 ${count} 条待确认表情？可识别的图片指纹会记入拒绝记录，同一图片之后重新出现时可跳过。`,confirmText:"全部拒绝并删除",danger:true})
          : true;
        if(!accepted||ticket!==generation)return;
        run("batch_reject_reactions",{all_awaiting:true});
        return;
      }
      if(command==="clear-selected"){
        selectedReactionIds.clear();
        render();
        return;
      }
      if(command==="batch-reject"){
        const selected=(state?.items||[]).filter(row=>selectedReactionIds.has(String(row.id))).map(row=>({id:row.id,revision:row.revision}));
        if(!selected.length)return;
        const ticket=generation;
        const accepted=typeof window.CompanionConfirm==="function"
          ? await window.CompanionConfirm({title:"批量拒绝并删除",message:`确认拒绝并永久删除已选中的 ${selected.length} 条待确认表情？`,confirmText:"批量拒绝删除",danger:true})
          : true;
        if(accepted&&ticket===generation)run("batch_reject_reactions",{items:selected});
        return;
      }
      if(command==="batch-delete"){
        if(pendingSoftMerge&&!pendingSoftMerge.committing){
          const ok=await commitPendingSoftMerge({skipReload:true});
          if(!ok||!current())return;
        }
        const selected=(state?.items||[]).filter(row=>selectedReactionIds.has(String(row.id))).map(row=>({id:row.id,revision:row.revision}));
        if(!selected.length)return;
        const ticket=generation;
        const accepted=typeof window.CompanionConfirm==="function"
          ? await window.CompanionConfirm({title:"批量删除表情素材",message:`确认从表情库永久删除所选的 ${selected.length} 张表情？可识别的图片指纹会记入删除记录，同一图片之后重新出现时可跳过。`,confirmText:"批量删除",danger:true})
          : true;
        if(accepted&&ticket===generation)await deleteSelectedReactionItems(selected);
        return;
      }
      if(command==="delete"&&editing&&kind==="reaction"){
        const item=editing, selectedKind=kind;
        const ticket=generation;
        const accepted=typeof window.CompanionConfirm==="function"&&await window.CompanionConfirm({
          title:"删除表情素材",message:"删除这条表情素材及其原图？",confirmText:"删除素材",danger:true,
        });
        if(accepted&&ticket===generation&&editing===item&&kind===selectedKind)run("delete",{kind:"reaction",id:item.id,revision:item.revision});
      }
    },{signal:abort.signal});
    node.addEventListener("submit",event=>{
      event.preventDefault();const form=event.target,values=new FormData(form);
      if(form.id==="semanticSettings"){
        const changes={},visibleFlagIds=new Set(visibleFlags().map(([id])=>id));
        flags.forEach(([id])=>changes[id]=visibleFlagIds.has(id)?values.has(id):shownValue(id));
        const visibleProviderIds=new Set(visibleProviders().map(([id])=>id));
        providerFields.forEach(([id])=>{
          const raw=values.get(id);
          if(visibleProviderIds.has(id)&&raw!==null)changes[id]=raw||"";
          else if(shownValue(id)!==undefined)changes[id]=shownValue(id);
        });
        const visibleNumberIds=new Set(visibleNumbers().map(([id])=>id));
        numberFields.forEach(([id])=>{
          const raw=values.get(id);
          if(visibleNumberIds.has(id)&&raw!==null&&raw!==""){
            const value=Number(raw);
            changes[id]=percentageFields.has(id)?value/100:
              id==="learning_interval_seconds"?value*60:value;
          }else if(shownValue(id)!==undefined){
            changes[id]=shownValue(id);
          }
        });
        const visibleSelectIds=new Set(visibleSelects().map(([id])=>id));
        selectFields.forEach(([id])=>{
          const raw=values.get(id);
          if(visibleSelectIds.has(id)&&raw!==null)changes[id]=raw;
          else if(shownValue(id)!==undefined)changes[id]=shownValue(id);
        });
        /* 这份内容只在版本冲突时才当作草稿保留：普通失败（类型/范围不合法）
           并没有写出任何东西，标成草稿会让人以为需要核对。 */
        run("configure",{changes,revision:state.settings.revision});
      }
      if(form.id==="semanticSearch")run("search",{kind:values.get("kind")||kind,query:values.get("query")});
      if(form.id==="semanticEditor"&&editing){
        const changes={};fields[kind].forEach(([id])=>changes[id]=values.get(id));
        run("edit",{kind,id:editing.id,revision:editing.revision,values:changes,enabled:values.has("item_enabled")});
      }
    },{signal:abort.signal});
    node.addEventListener("change",event=>{
      if(event.target?.dataset?.semanticSelect){
        const id=String(event.target.dataset.semanticSelect);
        if(event.target.checked)selectedReactionIds.add(id);
        else selectedReactionIds.delete(id);
        render();
        return;
      }
      if(event.target?.dataset && "semanticSelectAll" in event.target.dataset){
        const loadedIds=(state?.items||[]).map(item=>String(item.id));
        if(event.target.checked)loadedIds.forEach(id=>selectedReactionIds.add(id));
        else loadedIds.forEach(id=>selectedReactionIds.delete(id));
        render();
        return;
      }
      if(event.target.name==="vision_review_engine"){
        const hint=root?.querySelector?.("[data-vision-engine-hint]");
        if(hint)hint.textContent=visionEngineHintText(event.target.value);
        return;
      }
      if(event.target.id==="semanticSession"){if(pendingSoftMerge&&!pendingSoftMerge.committing)commitPendingSoftMerge({onUnmount:true});sessionId=event.target.value;collectionFilter=defaultCollectionFilter(view,kind);selectedReactionIds.clear();result=null;resetDedupState();editing=null;after={};loaded={};message="";load();return;}
      if(event.target.name==="kind"){if(pendingSoftMerge&&!pendingSoftMerge.committing)commitPendingSoftMerge({onUnmount:true});kind=event.target.value;collectionFilter=defaultCollectionFilter(view,kind);selectedReactionIds.clear();result=null;resetDedupState();editing=null;return;}
      if(event.target.id!=="semanticFile"||!event.target.files?.length)return;
      const files=Array.from(event.target.files);
      try{event.target.value="";}catch(_){}
      importFiles(files);
    },{signal:abort.signal});
    load();
  }
  async function deleteReactionChunk(items,onLegacyProgress=()=>{}) {
    try{
      return await api("POST",{...selection(),action:"batch_delete_reactions",items});
    }catch(error){
      const code=String(error?.code||error?.message||"");
      if(code!=="semantic_request_invalid")throw error;
      const result={deleted_ids:[],conflicts:[],missing:[],failed_ids:[],tombstone_failed_ids:[],error:null};
      for(let index=0;index<items.length;index++){
        const item=items[index];
        try{
          const deleted=await api("POST",{...selection(),action:"delete",kind:"reaction",id:item.id,revision:item.revision});
          if(deleted?.deleted!==true){
            result.failed_ids.push(item.id);
            result.error=new Error("invalid_response");
          }else{
            result.deleted_ids.push(item.id);
            if(deleted.tombstone_recorded===false)result.tombstone_failed_ids.push(item.id);
          }
        }catch(itemError){
          const itemCode=String(itemError?.code||itemError?.message||"");
          if(itemCode==="semantic_conflict")result.conflicts.push(item.id);
          else if(itemCode==="semantic_item_missing")result.missing.push(item.id);
          else{
            result.failed_ids.push(item.id);
            result.error=itemError;
          }
        }
        onLegacyProgress(index+1);
        if(result.error)break;
      }
      return result;
    }
  }
  async function deleteSelectedReactionItems(items) {
    if(busy||!current()||!items.length)return;
    const ticket=++generation;
    const removedIds=[],conflicts=[],missing=[],failed=[],tombstoneFailed=[];
    let lastError=null;
    busy=true;conflict=false;
    for(let offset=0;offset<items.length;offset+=200){
      if(!active(ticket))return;
      const chunk=items.slice(offset,offset+200);
      message=`正在批量删除第 ${Math.floor(offset/200)+1}/${Math.ceil(items.length/200)} 批表情…`;
      render();
      try{
        const data=await deleteReactionChunk(chunk,completed=>{
          message=`正在删除表情素材 ${Math.min(offset+completed,items.length)}/${items.length}…`;
          render();
        });
        if(!active(ticket))return;
        if(!["deleted_ids","conflicts","missing","failed_ids","tombstone_failed_ids"]
          .every(key=>Array.isArray(data?.[key])))throw new Error("invalid_response");
        removedIds.push(...data.deleted_ids);
        conflicts.push(...data.conflicts);
        missing.push(...data.missing);
        failed.push(...data.failed_ids);
        tombstoneFailed.push(...data.tombstone_failed_ids);
        if(data.error){
          lastError=data.error;
          break;
        }
      }catch(error){
        if(!active(ticket))return;
        lastError=error;
        break;
      }
    }
    if(!active(ticket))return;
    const removedSet=new Set(removedIds.map(String));
    for(const id of removedSet){
      deletedIds.add(id);
      selectedReactionIds.delete(id);
    }
    if(state&&removedSet.size){
      state={...state,items:(state.items||[]).filter(item=>!removedSet.has(String(item.id)))};
    }
    if(dedupScan&&removedSet.size){
      patchDedupScan({removedIds:[...removedSet],cleanedCount:removedSet.size});
      dedupNotice=`已删除 ${removedSet.size} 张表情素材`;
    }
    busy=false;
    const parts=[];
    if(removedIds.length)parts.push(`已删除 ${removedIds.length} 张`);
    if(conflicts.length)parts.push(`${conflicts.length} 张版本已变化，未删除`);
    if(missing.length)parts.push(`${missing.length} 张已不存在`);
    if(failed.length)parts.push(`${failed.length} 张删除失败`);
    if(tombstoneFailed.length)parts.push(`${tombstoneFailed.length} 张已删除但拒绝指纹未能记录`);
    if(lastError)parts.push(removedIds.length
      ?"后续批次中断，请刷新核对剩余素材"
      :localized(lastError,"批量删除失败，请刷新后重试。"));
    message=parts.join("，")||"没有表情素材需要删除";
    render();
    await load({mode:"refresh",preserveDedupAnchor:Boolean(dedupScan)});
  }
  async function analyzePending() {
    if(busy||!current())return;
    const ticket=++generation;
    const fullRescan=Boolean(collectionFilter&&collectionFilter!=="all");
    const candidates=new Map(fullRescan?[]:(state?.items||[]).filter(pendingAnalysis).map(item=>[item.id,item]));
    const seen=new Set();
    let cursor=fullRescan?"":(after.reaction||"");
    let hasMore=fullRescan||Boolean(cursor);
    busy=true;conflict=false;message="正在扫描全部表情素材…";render();
    try{
      // The catalog is cursor-paginated. Reading only state.items misses all
      // unloaded pages, including when page one has no pending entries; when a
      // non-"all" filter tab is active, scan the unfiltered catalog from page 1.
      while(hasMore){
        if(!active(ticket))return;
        if(cursor){
          if(seen.has(cursor))throw new Error("semantic_pagination_loop");
          seen.add(cursor);
        }
        const page=await api("GET",{...selection(),kind:"reaction",...(cursor?{after:cursor}:{})});
        if(!active(ticket))return;
        if(!Array.isArray(page?.items))throw new Error("semantic_pagination_invalid");
        for(const item of page.items)if(pendingAnalysis(item))candidates.set(item.id,item);
        cursor=page.next_after||"";
        hasMore=Boolean(cursor);
        message="正在扫描全部表情素材，已发现 "+candidates.size+" 张待补全…";render();
      }
    }catch(error){
      if(!active(ticket))return;
      busy=false;message="剩余素材读取失败，尚未开始批量识别，请重试。";render();return;
    }
    const total=candidates.size;
    if(!total){busy=false;message="没有需要补全的表情素材。";render();return;}
    let done=0,failed=0,lastError="";
    message="正在批量识别 0/"+total+"…";render();
    for(const item of candidates.values()){
      if(!active(ticket))return;
      try{
        const data=await api("POST",{...selection(),action:"analyze",id:item.id});
        if(!active(ticket))return;
        if(data?.item)Object.assign(item,data.item);
        done++;
      }catch(error){
        if(!active(ticket))return;
        failed++;lastError=error?.code||error?.message||"";
      }
      message="正在批量识别 "+(done+failed)+"/"+total+"…";render();
    }
    if(!active(ticket))return;
    busy=false;
    const parts=[];
    if(done)parts.push("已识别 "+done+" 张");
    if(failed)parts.push("失败 "+failed+" 张");
    message=parts.join("，")||"没有可识别的表情素材";
    if(failed&&!done)message=localized({code:lastError},"批量识别失败，请核对视觉模型配置后重试。");
    await load("refresh");
  }
  async function importFiles(files) {
    if(busy||!current())return;
    const selected=files.slice(0,20),omitted=Math.max(0,files.length-selected.length);
    const ticket=++generation;let created=0,duplicates=0,failed=omitted,lastError="";
    busy=true;message="正在导入表情素材…";render();
    for(const file of selected){
      if(!active(ticket))return;
      if(typeof file.size==="number"&&file.size<=0){failed++;lastError="host_image_invalid";continue;}
      if(file.size>5*1024*1024){failed++;lastError="host_image_limit";continue;}
      try{
        const data=await readDataUrl(file);
        const comma=data.indexOf(",");
        const encoded=comma>=0?data.slice(comma+1).trim():"";
        if(!encoded){failed++;lastError="host_image_invalid";continue;}
        const metadata=file.name?{source_filename:String(file.name)}:{};
        const result=await api("POST",{...selection(),action:"import",content:encoded,metadata});
        if(!active(ticket))return;
        if(result?.item?.id)deletedIds.delete(String(result.item.id));
        if(result.created)created++;else duplicates++;
      }catch(error){failed++;lastError=error?.code||error?.message||"";}
    }
    if(!active(ticket))return;
    const parts=[];
    if(created)parts.push("新增 "+created+" 张");
    if(duplicates)parts.push("重复跳过 "+duplicates+" 张");
    if(failed)parts.push("失败 "+failed+" 张"+(omitted?"（超出每批 20 张）":""));
    if(created)parts.push("可点「批量识别待补全」补全空白字段");
    busy=false;message=parts.join("，")||"没有可导入的图片";
    if(failed&&lastError&&!created&&!duplicates)message=localized({code:lastError},"批量导入失败，请检查图片格式和大小。");
    await load({mode:"refresh", afterImport:true});
  }
  function readDataUrl(file) {
    return new Promise((resolve,reject)=>{
      const reader=new FileReader();
      reader.onload=()=>resolve(String(reader.result||""));
      reader.onerror=()=>reject(new Error("image_read_failed"));
      reader.readAsDataURL(file);
    });
  }
  function shownValue(id){return (draft?{...state.settings,...draft}:state.settings)[id];}
  function unmount(){if(pendingSoftMerge&&!pendingSoftMerge.committing){commitPendingSoftMerge({onUnmount:true});}else if(pendingSoftMerge){clearPendingSoftMergeTimer(pendingSoftMerge);pendingSoftMerge=null;}destroyAutoLoader();appendError=false;appendErrorText="";clearDrawerTimers();drawerEl=null;if(root)window.CompanionWorkbench.dismissScopeHints(root);generation++;abort?.abort();abort=null;root=null;scope=null;state=null;resetDedupState();collectionFilter=DEFAULT_REACTION_FILTER;selectedReactionIds=new Set();editing=null;busy=false;refreshing=false;refreshedAt="";selectedTarget=null;selectedSelection=null;selectedScopeKey="";globalSettingsOnly=false;}
  /* 页面级未保存守卫（page-guards.js）：草稿存在就说明有未提交的改法。
     unmount 已经把 draft 之外的引用清掉，这里跟着 root 一起判断。 */
  function isDirty(){return !!draft&&!!root;}
  function changedFields(){return Object.keys(draft||{}).map(id=>
    [...flags,...providerFields,...numberFields,...selectFields].find(item=>item[0]===id)?.[1]||id);}
  async function saveBeforeLeave(){
    if(!isDirty())return true;
    if(busy)return {error:'语义配置正在处理，请稍后保存。'};
    await run('configure',{changes:{...draft},revision:state.settings.revision});
    return !isDirty()?true:{error:message||'语义配置未保存，草稿仍保留。'};
  }
  function discardChanges(){if(busy)return {error:'正在处理，请稍后切换。'};draft=null;conflict=false;return true;}
  return {mount,unmount,isDirty,changedFields,saveBeforeLeave,discardChanges};
})();
