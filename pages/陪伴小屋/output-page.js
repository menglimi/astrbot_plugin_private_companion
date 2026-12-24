/* Editable V2 image backends. One draft is shared by the overview and detail page. */
"use strict";
window.CompanionOutputPage=(()=>{
  const BACKENDS={auto:"自动",online_api:"在线 API",comfyui:"ComfyUI",sd_webui:"SD WebUI"};
  const PLATFORMS={auto:"自动识别",openai:"OpenAI 兼容接口",openrouter:"OpenRouter",xai:"xAI Grok Imagine",agnes:"Agnes",sensenova:"商汤日日新",minimax:"MiniMax",doubao:"火山引擎 / 豆包",bailian:"阿里云百炼",modelscope:"魔搭社区",gemini:"Google Gemini"};
  const ALBUM_PAGE_SIZES=[24,48,60];
  const ALBUM_FILTERS=[["all","全部"],["image.generate","文生图"],["edit","改图"],["wardrobe.outfit","每日穿搭"]];
  const ALBUM_ORIGINS=[["all","全部来源"],["private","私聊"],["group","群聊"],["proactive","主动联系"],["qzone","QQ空间"]];
  const ALBUM_ORIGIN_LABELS={private:"私聊",group:"群聊",proactive:"主动联系",qzone:"QQ空间",daily_outfit:"每日穿搭"};
  const ALBUM_ACTION_LABELS={"image.generate":"文生图","image.edit":"改图","image.mask_edit":"蒙版改图","wardrobe.outfit":"每日穿搭","qzone.life_image":"空间配图","proactive.image":"主动配图"};
  const ALBUM_BATCH_PAGES=3;
  const ALBUM_FULL_CACHE_MAX=12;
  const REFERENCE_ROLES=[["identity","身份"],["co_character","关联人物"],["outfit","穿搭"],["pose","姿态"],["scene","场景"],["style","风格"],["background","背景"],["continuity","连续性"],["edit_source","编辑源"],["edit_mask","编辑遮罩"]];
  const ERRORS={model_image_output_unavailable:"生图伴侣尚未加载，请更新插件并重新读取状态。",
    model_image_output_conflict:"配置已在其他页面更新，请重新读取后核对。",
    model_image_output_busy:"正在执行生图任务，请等待当前任务结束后保存。",
    model_image_output_invalid:"配置未保存，请核对地址、端点和数值。",
    model_image_output_idle_unload_invalid:"ComfyUI 空闲自动释放显存等待秒数仅支持 0（关闭）或 60–3600 秒的整数，请调整后再保存。",
    model_image_output_unconfigured:"还没有可用的生图模型：先添加并启用一个在线模型，或配置本地后端，再打开总开关。",
    model_image_output_store_failed:"配置写不回插件数据目录，请检查目录权限或占用后重试。",
    model_image_output_failed:"操作未完成，请重新读取状态。",
    staging_not_initialized:"V2 执行器尚未初始化，请先加载陪伴小屋配置。",
    staging_session_still_stopping:"V2 当前会话仍在停止，请稍等片刻后再重连。",
    staging_host_terminated:"V2 执行器已停止，请重新启动插件后再重连。",
    staging_configuration_invalid:"V2 配置未通过校验，请检查宿主管理中的运行配置。",
    staging_native_reconnect_failed:"V2 执行器重连失败，请查看 AstrBot 日志中的 CompanionV2 错误后再试。",
    generated_album_limit_invalid:"每页加载数量超出允许范围（1–60 张）。",
    generated_album_filter_invalid:"当前图库来源筛选参数无效，请切换回全部来源重试。",
    generated_album_selection_invalid:"请选择 1–24 张不重复的产出图片。",
    generated_album_export_too_large:"选中的图片总大小超过导出上限，请少选几张。",
    generated_album_folder_unavailable:"产出图库目录当前不可用。",
    generated_album_open_failed:"无法打开产出图库目录，请检查运行环境权限。",
    generated_album_copy_preview_stale:"图库副本已变化，请重新预览后再回收。",
    generated_image_missing:"选中的图片已经不在图库中，请刷新后重试。",
    photo_reference_disabled:"参考图功能当前关闭，请先在「参考图与衣柜」里开启。",
    reference_roles_invalid:"请至少选择一个参考用途。",
    reference_label_invalid:"参考图名称不能超过 120 个字符。",
    reference_operation_invalid:"这次登记没有生成有效的操作编号，请重新提交。",
    reference_operation_conflict:"这张图的登记编号已经对应了另一组资料，请重新选择后提交。",
    reference_scope_invalid:"参考素材只支持已绑定的私聊角色。",
    reference_asset_missing:"图片还没有保存到参考图库，请稍后重试。",
    image_usage_unavailable:"NAI 未提供费用信息，当前金额硬限制下未提交请求",
    nai_plugin_unavailable:"NAI 插件不可用，请检查启用和联动配置",
    nai_generation_timed_out:"NAI 等待超时，结果未知，未重复生成",
    nai_generation_failed:"NAI 调用未取得可确认结果，未重复生成",
    nai_generation_unconfirmed:"NAI 未返回可确认的图片，未重复生成",
    nai_request_rejected:"NAI 拒绝了本次生图参数或参考图模式（未扣费），请检查 NAI 插件模型与参考图设置",
    nai_upstream_unavailable:"NAI 生图上游服务暂时不可用（如网关 502/503/504 故障），未生成图片，可稍后重试",
    nai_generation_interrupted:"NAI 调用已中断，结果未知，未重复生成",
    nai_output_unavailable:"NAI 返回的图片暂不可读取"};
  let root=null,abort=null,ticket=0,scope="",base=null,draft=null,revision="",busy="",notice="",bad=false,noticeTone="info",hostRegistered=false,expanded=new Set(),tests=new Map(),testKeys=new Map(),observation=null,observationBusy=false,observationError="",observationSeq=0,observationRefreshedAt="",sceneEditorOpen=false,sceneDraft=null,sceneError="",sceneSaving=false;
  let promptCaptures=null,promptCaptureDetail=null,promptCaptureBusy=false,promptCaptureError="",promptCaptureNotice="",promptCaptureSeq=0,promptPreviewScenario="text2img";
  const formatClock=(date=new Date())=>`${String(date.getHours()).padStart(2,"0")}:${String(date.getMinutes()).padStart(2,"0")}:${String(date.getSeconds()).padStart(2,"0")}`;
  let albumSources=[],albumItems=[],albumCursor=null,albumTotal=null,albumLoaded=false,albumLoading=false,albumBatchLoading=false,albumBatchStep=0,albumBatchTotal=0,albumError="",albumSelected=-1,albumSelectedId="",albumSelectedIds=new Set(),albumNotice="",albumBusy="";
  let albumPageSize=24,albumFilter="all",albumOrigin="all",albumOriginScope="",albumKnownGroupScopes=new Set(),albumAutoLoad=true,albumObserver=null,albumAutoLoader=null,albumZoomed=false,albumCopyFeedback="",albumCopyTimer=null,externalLightboxItems=[],albumSwipe=null,albumSwipeSuppressClickUntil=0;
  const fullImageCache=new Map(),fullImagePending=new Map(),albumFullError=new Map();
  let albumReferenceOpen=false,albumReferenceImageId="",albumReferenceLabel="",albumReferenceRoles=new Set(["identity"]),albumReferenceError="";
  let naiStatus=null;
  let works=[],worksLoaded=false,worksBusy=false,workTicket=0,workSelection=null,authoringStatus=null;
  const WORKS_PAGE_SIZE=18;
  const WORK_FONT_STORAGE_KEY="companion.works.readerFont";
  const AUTHORING_COLLAPSE_KEY="companion.output.authoringCollapsed";
  const storageArea=name=>{
    try{
      if(name==="localStorage"){
        if(typeof localStorage!=="undefined")return localStorage;
      }else if(name==="sessionStorage"){
        if(typeof sessionStorage!=="undefined")return sessionStorage;
      }
      if(typeof window!=="undefined"&&window&&window[name])return window[name];
      return typeof globalThis!=="undefined"?globalThis[name]??null:null;
    }catch{return null;}
  };
  const safeStorageGet=(store,key,fallback="")=>{try{return store?.getItem?.(key)??fallback;}catch{return fallback;}};
  const safeStorageSet=(store,key,value)=>{try{store?.setItem?.(key,String(value));}catch{}};
  let worksSearch="",worksStatusFilter="all",worksGenreFilter="all",worksSort="recent",worksViewMode="grid",worksVisibleLimit=WORKS_PAGE_SIZE,worksNavOrder=[],worksArchiveShown=0,worksArchiveTotal=0,worksFilterSignature="",worksAutoLoader=null,worksObserver=null;
  let workReaderFont="sans",workDialogTrigger=null,workDialogCovers=[],workDialogCoverIdx=0,workDialogChapters=[],workDialogCopyTimer=null,workDialogResumeOnLightboxClose=false,workDialogResumeScroll=0;
  let authoringCollapsed=false,authoringStatusCache=null;
  const AUTHORING_ERROR_LABELS={
    content_authoring_output:"模型未返回合法的创作 JSON 格式，可等待自动重试或检查写作模型路由。",
    content_authoring_disabled:"创作开关当前未开启。",
    content_authoring_capacity:"写作任务通道繁忙，稍后会自动重试。",
    task_lane_full:"后台任务通道繁忙，稍后会自动重试。",
    model_usage_unknown:"写作模型调用未返回完整结果，稍后会自动重试。",
    model_task_unregistered:"写作模型任务路由尚未注册，请在「模型与连接」确认写作模型。",
    content_provider_unavailable:"Content 创作拓展尚未就绪。",
    life_sleeping:"当时角色正在睡眠，已暂停定时创作。",
    life_schedule_changed:"对应日程时段已变更或结束。",
    content_candidate_conflict:"作品候选稿已更新，请先手动审阅再续写。",
    capability_role_not_enabled:"当前角色未开启 Content 拓展权限。",
  };
  const product=()=>window.CompanionProduct;
  const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const endpointLabel=item=>String(item?.name||"").trim()||String(item?.model||"").trim()||"未命名模型";
  const icon=name=>`<i data-lucide="${name}" aria-hidden="true"></i>`;
  const clone=value=>JSON.parse(JSON.stringify(value));
  const live=id=>root?.isConnected&&id===ticket&&scope===(product()?.scopeKey?.()||"");
  const dirty=()=>!!draft&&JSON.stringify(draft)!==JSON.stringify(base);
  const endpoint=()=>product().relative(product().role().model_api)+"/image/output";
  const observationEndpoint=()=>product().relative(product().role().model_api)+"/image/observability";
  const promptCaptureEndpoint=()=>product().relative(product().role().model_api)+"/image/prompts";
  const albumEndpoint=()=>{
    const endpoint=product()?.role?.()?.image_material_api;
    if(typeof endpoint!=="string"||!endpoint)throw Object.assign(new Error("当前角色尚无可读取的图片相册"),{code:"image_material_unavailable"});
    return product().relative(endpoint)+"/album";
  };
  // The cottage selects a role, while album ownership stays with each account.
  // Read only routes advertised for this role by the existing target directory.
  function roleAlbumSources(){
    const current=product()?.role?.(),seen=new Set(),sources=[];
    const targets=product()?.targets?.()||[];
    for(const target of targets){
      if(target.scope_kind!=="private")continue;
      for(const persona of target.roles||[]){
        if(!current?.role_id||persona.role_id!==current.role_id||!persona.image_material_api)continue;
        const endpoint=product().relative(persona.image_material_api)+"/album";
        // A concrete window and its setup template expose the same account album.
        const key=target.platform_id&&target.account_id&&target.bot_id
          ?JSON.stringify([target.platform_id,target.account_id,target.bot_id]):endpoint;
        if(seen.has(key))continue;
        seen.add(key);sources.push({endpoint,cursor:null,done:false,total:null});
      }
    }
    return sources.length?sources:[{endpoint:albumEndpoint(),cursor:null,done:false,total:null}];
  }
  function imageAlbumEndpoint(imageId){
    const item=albumItems.find(item=>item.image_id===imageId);
    if(!item?._albumEndpoint)throw new Error("图片所属账号尚未确认，请刷新图库");
    return item._albumEndpoint;
  }
  function visibleSelectedIds(){
    return filteredAlbumItems().map(item=>item.image_id).filter(imageId=>albumSelectedIds.has(imageId));
  }
  function selectedAlbumGroups(){
    const groups=new Map();
    for(const imageId of visibleSelectedIds()){
      const endpoint=imageAlbumEndpoint(imageId);
      if(!groups.has(endpoint))groups.set(endpoint,[]);
      groups.get(endpoint).push(imageId);
    }
    return groups;
  }
  const options=(values,current)=>Object.entries(values).map(([key,label])=>`<option value="${esc(key)}"${key===current?" selected":""}>${esc(label)}</option>`).join("");
  function updateMarkup(node,html){
    if(node.outputMarkup===html)return;
    node.outputMarkup=html;node.innerHTML=html;
  }
  const field=(label,path,value,type="text",attrs="",help="")=>`<label class="output-native-field"><span>${label}</span><input type="${type}" data-output-native-field="${esc(path)}" value="${esc(value)}" ${attrs}${busy?" disabled":""}>${help?`<small class="output-native-help">${esc(help)}</small>`:""}</label>`;
  const keyStatus=item=>item.clear_api_key?"待清除已保存密钥 · 保存后生效":String(item.api_key||"").trim()?"待保存新密钥 · 点击保存后生效":item.api_key_set?(item.api_key_hint?`已保存 · ${item.api_key_hint}`:"已保存 · 留空保留"):"未设置密钥";
  const keyField=(path,item)=>`<div class="output-key-field">${field("API Key",path+".api_key",item.api_key||"","password",`autocomplete="new-password" placeholder="${esc(item.api_key_set?(item.api_key_hint?`已保存（${item.api_key_hint}）· 留空保留`:"已保存 · 留空保留"):"粘贴服务商密钥")}"`,item.api_key_set?`${keyStatus(item)}；输入新密钥会替换，留空会保留已保存密钥。`:`${keyStatus(item)}；如果服务商不要求鉴权，可留空。`)}${item.api_key_set?`<label class="output-native-check"><input type="checkbox" data-output-native-field="${esc(path)}.clear_api_key"${item.clear_api_key?" checked":""}${busy?" disabled":""}>清除已保存密钥</label>`:""}</div>`;
  const platformGuide=platform=>platform==="minimax"?"MiniMax 使用 /image_generation，仅支持文生图。":platform==="auto"?"自动仅按域名中的 minimax 字样识别；自建代理请手动选择协议。":"OpenAI 兼容接口使用 /images/generations；改图使用 /images/edits。";
  const actions=()=>`<div class="output-native-actions"><button type="button" class="button small primary" data-output-native-action="save"${busy||!dirty()?" disabled":""}>${busy==="save"?"保存中…":"保存图片模型配置"}</button><button type="button" class="button small" data-output-native-action="refresh"${busy?" disabled":""}>重新读取</button><span>${dirty()?"有未保存的改动":"已保存"}</span></div>`;
  function formatTime(value){
    if(!value)return "—";
    const time=new Date(value);
    return Number.isNaN(time.getTime())?"—":new Intl.DateTimeFormat("zh-CN",{month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"}).format(time);
  }
  function formatFullTime(value){
    if(!value)return "";
    const time=new Date(value);
    return Number.isNaN(time.getTime())?"":new Intl.DateTimeFormat("zh-CN",{year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"}).format(time);
  }
  function updatePreviewFromAlbum(){
    const image=root?.querySelector("[data-output-preview-image]");
    const frame=root?.querySelector(".output-image-frame");
    const status=root?.querySelector(".output-image-status span");
    const trigger=root?.querySelector("[data-output-preview-open]");
    if(!image||!frame||!status)return;
    const latest=albumItems[0];
    if(!latest?.thumbnail){
      image.hidden=true;image.removeAttribute("src");
      status.textContent="暂无可预览的图片";
      frame.dataset.imageState="unavailable";
      if(trigger)trigger.disabled=true;
      return;
    }
    image.alt=`${latest.width||""} × ${latest.height||""} 最近生成图片`;
    image.hidden=false;image.src=latest.thumbnail;
    frame.dataset.imageState="ready";
    status.textContent="最近生成的图片暂不可用";
    if(trigger)trigger.disabled=false;
  }
  function formatBytes(value){
    const bytes=Number(value);
    if(!Number.isFinite(bytes)||bytes<=0)return "";
    if(bytes<1024)return `${bytes} B`;
    if(bytes<1024*1024)return `${(bytes/1024).toFixed(bytes<10*1024?1:0)} KB`;
    return `${(bytes/(1024*1024)).toFixed(bytes<10*1024*1024?2:1)} MB`;
  }
  function formatMimeLabel(mime){
    const value=String(mime||"").toLowerCase();
    return ({"image/png":"PNG","image/jpeg":"JPEG","image/webp":"WEBP","image/gif":"GIF"})[value]
      ||(value?value.replace(/^image\//,"").toUpperCase():"");
  }
  function albumActionLabel(action){
    return ALBUM_ACTION_LABELS[action]||action||"生成图片";
  }
  function albumOriginLabel(item){
    const kind=item?.origin_kind||(item?.action==="wardrobe.outfit"?"daily_outfit":item?.action==="qzone.life_image"?"qzone":item?.action==="proactive.image"?"proactive":"");
    return ALBUM_ORIGIN_LABELS[kind]||"";
  }
  function groupScopeDisplayName(scopeId){
    const targets=product()?.targets?.()||[];
    for(const target of targets){
      if(target?.scope_kind!=="group")continue;
      const candidate=String(target.group_id||target.native_scope_id||"");
      if(candidate&&candidate===scopeId)return String(target.display_name||target.label||"").trim()||`群 ${scopeId}`;
    }
    return scopeId?`群 ${scopeId}`:"群聊";
  }
  function availableGroupScopes(){
    const scopes=new Set(albumKnownGroupScopes);
    for(const item of albumItems){
      if(item?.origin_kind==="group"&&item.origin_scope_id)scopes.add(String(item.origin_scope_id));
    }
    if(albumOriginScope)scopes.add(albumOriginScope);
    return [...scopes].sort((a,b)=>a.localeCompare(b));
  }
  function fallbackAlbumFilename(item){
    const mime=String(item?.mime_type||"").toLowerCase();
    const ext=({"image/png":".png","image/jpeg":".jpg","image/webp":".webp","image/gif":".gif"})[mime]||".png";
    const idPart=String(item?.image_id||"image").replace(/[^a-zA-Z0-9_-]+/g,"-").slice(-24)||"image";
    return `companion-${idPart}${ext}`;
  }
  function matchesAlbumFilter(item){
    if(albumFilter==="all")return true;
    if(albumFilter==="edit")return item.action==="image.edit"||item.action==="image.mask_edit";
    return item.action===albumFilter;
  }
  function filteredAlbumItems(){
    return albumFilter==="all"?albumItems:albumItems.filter(matchesAlbumFilter);
  }
  function computeAlbumTotal(sources){
    if(!sources.length)return null;
    if(!sources.every(source=>typeof source.total==="number"&&Number.isFinite(source.total)&&source.total>=0))return null;
    const sum=sources.reduce((acc,source)=>acc+source.total,0);
    return Math.max(albumItems.length,sum);
  }
  function revokeObjectUrlSafe(url){
    if(!url)return;
    try{if(typeof URL!=="undefined"&&typeof URL.revokeObjectURL==="function")URL.revokeObjectURL(url);}catch{}
  }
  function clearFullImageCache(){
    for(const entry of fullImageCache.values()){
      if(entry?.isBlobUrl)revokeObjectUrlSafe(entry.url);
    }
    fullImageCache.clear();
    fullImagePending.clear();
    albumFullError.clear();
  }
  function evictFullImage(imageId){
    const existing=fullImageCache.get(imageId);
    if(existing){
      if(existing.isBlobUrl)revokeObjectUrlSafe(existing.url);
      fullImageCache.delete(imageId);
    }
    fullImagePending.delete(imageId);
    albumFullError.delete(imageId);
  }
  function getCachedFullImage(imageId){
    if(!fullImageCache.has(imageId))return null;
    const entry=fullImageCache.get(imageId);
    fullImageCache.delete(imageId);
    fullImageCache.set(imageId,entry);
    return entry;
  }
  function putCachedFullImage(imageId,entry){
    if(fullImageCache.has(imageId)){
      const previous=fullImageCache.get(imageId);
      if(previous?.isBlobUrl&&previous.url!==entry.url)revokeObjectUrlSafe(previous.url);
      fullImageCache.delete(imageId);
    }
    fullImageCache.set(imageId,entry);
    while(fullImageCache.size>ALBUM_FULL_CACHE_MAX){
      const oldestKey=fullImageCache.keys().next().value;
      const oldest=fullImageCache.get(oldestKey);
      if(oldest?.isBlobUrl)revokeObjectUrlSafe(oldest.url);
      fullImageCache.delete(oldestKey);
    }
    return entry;
  }
  function dataUrlToViewerUrl(dataUrl,fallbackMime){
    if(typeof dataUrl!=="string"||!dataUrl.startsWith("data:"))return {url:"",isBlobUrl:false};
    if(typeof URL==="undefined"||typeof URL.createObjectURL!=="function"
      ||typeof Blob!=="function"||typeof atob!=="function"||typeof Uint8Array!=="function"){
      return {url:dataUrl,isBlobUrl:false};
    }
    try{
      const comma=dataUrl.indexOf(",");
      if(comma<0)return {url:dataUrl,isBlobUrl:false};
      const header=dataUrl.slice(5,comma);
      const mime=header.replace(/;base64$/i,"")||fallbackMime||"application/octet-stream";
      const binary=atob(dataUrl.slice(comma+1));
      const bytes=new Uint8Array(binary.length);
      for(let i=0;i<binary.length;i++)bytes[i]=binary.charCodeAt(i);
      const blob=new Blob([bytes],{type:mime});
      return {url:URL.createObjectURL(blob),isBlobUrl:true};
    }catch{
      return {url:dataUrl,isBlobUrl:false};
    }
  }
  function disconnectWorksObserver(){
    try{worksObserver?.disconnect?.();}catch{}
    worksObserver=null;
  }
  function destroyWorksAutoLoader(){
    try{worksAutoLoader?.destroy?.();}catch{}
    worksAutoLoader=null;
  }
  function advanceWorksPage(){
    if(worksArchiveShown>=worksArchiveTotal)return;
    worksVisibleLimit+=WORKS_PAGE_SIZE;
    renderWorks();
  }
  function bindWorksSentinel(){
    disconnectWorksObserver();
    if(!albumAutoLoad||worksArchiveShown>=worksArchiveTotal)return;
    if(typeof IntersectionObserver!=="function")return;
    const sentinel=root?.querySelector?.("[data-output-works-sentinel]");
    if(!sentinel)return;
    worksObserver=new IntersectionObserver(entries=>{
      if(entries.some(entry=>entry.isIntersecting)&&albumAutoLoad&&worksArchiveShown<worksArchiveTotal){
        advanceWorksPage();
      }
    },{rootMargin:"300px 0px"});
    worksObserver.observe(sentinel);
  }
  function syncWorksAutoLoader(){
    const loaderHost=root?.querySelector?.("[data-output-works-loader]");
    if(!window.CompanionAutoScroll){destroyWorksAutoLoader();bindWorksSentinel();return;}
    disconnectWorksObserver();
    if(!loaderHost){
      if(worksAutoLoader)worksAutoLoader.refresh(null);
      return;
    }
    if(!worksAutoLoader){
      worksAutoLoader=window.CompanionAutoScroll.mount({
        host:loaderHost,
        rootMargin:"300px 0px",
        sentinelAttr:"data-output-works-sentinel",
        hasMore:()=>worksArchiveShown<worksArchiveTotal,
        isLoading:()=>Boolean(worksBusy),
        hasError:()=>false,
        loadedCount:()=>worksArchiveShown,
        totalCount:()=>worksArchiveTotal,
        cursor:()=>`${worksVisibleLimit}|${worksFilterSignature}`,
        itemLabel:"部",
        showToggle:true,
        showTopThreshold:WORKS_PAGE_SIZE,
        manualButtonAttrs:()=>({"data-output-native-action":"works-more"}),
        manualButtonLabel:()=>{
          const remaining=Math.max(0,worksArchiveTotal-worksArchiveShown);
          return remaining>0?`加载更多（+${Math.min(WORKS_PAGE_SIZE,remaining)}）`:"加载更多";
        },
        extraActionsHtml:()=>{
          const remaining=Math.max(0,worksArchiveTotal-worksArchiveShown);
          return remaining>0
            ?`<button type="button" class="button small" data-output-native-action="works-more-all">展开全部（${worksArchiveTotal}）</button>`
            :"";
        },
        scrollTopTarget:()=>root?.querySelector?.("#output-panel-creation"),
        onLoadMore:()=>advanceWorksPage(),
        onToggle:next=>{
          albumAutoLoad=Boolean(next);
          const checkbox=root?.querySelector?.("[data-output-album-autoload]");
          if(checkbox)checkbox.checked=albumAutoLoad;
        },
      });
    }else{
      worksAutoLoader.refresh(loaderHost);
    }
  }
  function disconnectAlbumObserver(){
    try{albumObserver?.disconnect?.();}catch{}
    albumObserver=null;
  }
  function destroyAlbumAutoLoader(){
    try{albumAutoLoader?.destroy?.();}catch{}
    albumAutoLoader=null;
  }
  function syncAlbumAutoLoader(){
    const loaderHost=root?.querySelector?.("[data-output-album-loader]");
    if(!window.CompanionAutoScroll){destroyAlbumAutoLoader();bindAlbumSentinel();return;}
    if(!loaderHost){
      if(albumAutoLoader)albumAutoLoader.refresh(null);
      return;
    }
    if(!albumAutoLoader){
      albumAutoLoader=window.CompanionAutoScroll.mount({
        host:loaderHost,
        rootMargin:"300px 0px",
        sentinelAttr:"data-output-album-sentinel",
        hasMore:()=>Boolean(albumCursor),
        isLoading:()=>Boolean(albumLoading||albumBatchLoading),
        hasError:()=>Boolean(albumError),
        errorMessage:()=>albumError,
        loadedCount:()=>albumItems.length,
        totalCount:()=>albumTotal!==null?albumTotal:albumItems.length,
        cursor:()=>albumSources.map(source=>`${source.endpoint}:${source.done?"done":(source.cursor||"")}`),
        itemLabel:"张",
        showToggle:false,
        manualButtonAttrs:()=>({"data-output-native-action":"album-more",...(albumLoading||albumBatchLoading?{disabled:""}:{})}),
        manualButtonLabel:()=>albumLoading&&!albumBatchLoading?"正在读取…":`再加载 ${albumPageSize} 张`,
        extraActionsHtml:()=>{
          const batchLabel=albumBatchLoading?`正在连续加载（${albumBatchStep}/${albumBatchTotal}）…`:"连续加载多批";
          const batchBtn=albumCursor?`<button type="button" class="button small" data-output-native-action="album-load-batch"${albumLoading||albumBatchLoading?" disabled":""}>${batchLabel}</button>`:"";
          const topBtn=albumCursor&&albumItems.length>=16?`<button type="button" class="button small output-album-top" data-output-native-action="album-top">${icon("arrow-up")}<span>回到顶部</span></button>`:"";
          return batchBtn+topBtn;
        },
        scrollTopTarget:()=>root?.querySelector?.("#outputAlbumWorkspace"),
        onLoadMore:()=>loadAlbum(true),
        onRetry:()=>{albumError="";albumNotice="";return loadAlbum(true);},
        onToggle:next=>{
          albumAutoLoad=Boolean(next);
          const checkbox=root?.querySelector?.("[data-output-album-autoload]");
          if(checkbox)checkbox.checked=albumAutoLoad;
        },
      });
    }else{
      albumAutoLoader.refresh(loaderHost);
    }
  }
  function bindAlbumSentinel(){
    disconnectAlbumObserver();
    if(!albumAutoLoad||!albumCursor||albumLoading||albumBatchLoading||albumError)return;
    if(typeof IntersectionObserver!=="function")return;
    const sentinel=root?.querySelector?.("[data-output-album-sentinel]");
    if(!sentinel)return;
    albumObserver=new IntersectionObserver(entries=>{
      if(entries.some(entry=>entry.isIntersecting)&&albumAutoLoad&&albumCursor&&!albumLoading&&!albumBatchLoading&&!albumError){
        void loadAlbum(true);
      }
    },{rootMargin:"300px 0px"});
    albumObserver.observe(sentinel);
  }
  function syncAlbumSelectedIndex(){
    if(!albumSelectedId){albumSelected=-1;return;}
    const visible=filteredAlbumItems();
    albumSelected=visible.findIndex(item=>item.image_id===albumSelectedId);
    if(albumSelected<0&&!albumItems.some(item=>item.image_id===albumSelectedId)){
      albumSelectedId="";
      albumZoomed=false;
    }
  }
  function albumMeta(item){
    const size=[item.width,item.height].filter(value=>value!=null&&value!=="").join(" × ");
    return [size,formatMimeLabel(item.mime_type),formatBytes(item.size_bytes),formatTime(item.created_at)].filter(Boolean).join(" · ");
  }
  function formatWeather(weather){
    if(!weather||typeof weather!=="object")return "";
    const temp=weather.temperature_c!==undefined&&weather.temperature_c!==null&&weather.temperature_c!==""?`${weather.temperature_c}°C`:"";
    return [weather.role_location,weather.condition,temp].filter(Boolean).join(" · ");
  }
  function ensureLightboxHost(){
    const host=root?.querySelector("#outputAlbumLightbox");
    if(!host)return null;
    if(root&&host.parentElement&&host.parentElement!==root&&typeof root.appendChild==="function"){
      root.appendChild(host);
    }
    return host;
  }
  function currentLightboxItem(){
    if(externalLightboxItems.length){
      if(!albumSelectedId)return externalLightboxItems[0]||null;
      return externalLightboxItems.find(candidate=>candidate.image_id===albumSelectedId)||externalLightboxItems[0]||null;
    }
    if(!albumSelectedId)return null;
    const visible=filteredAlbumItems();
    return visible.find(candidate=>candidate.image_id===albumSelectedId)
      ||albumItems.find(candidate=>candidate.image_id===albumSelectedId)
      ||null;
  }
  function albumCard(item,index){
    const isOutfit=item.action==="wardrobe.outfit";
    const originKind=item.origin_kind||(isOutfit?"daily_outfit":item.action==="qzone.life_image"?"qzone":item.action==="proactive.image"?"proactive":"private");
    const headline=isOutfit&&item.local_date?item.local_date:formatTime(item.created_at);
    const originTag=originKind==="group"||originKind==="qzone"||originKind==="proactive"?albumOriginLabel(item):"";
    const meta=[item.width&&item.height?item.width+' × '+item.height:'',formatMimeLabel(item.mime_type),originTag,albumActionLabel(item.action)].filter(Boolean).join(' · ')||'生成图片';
    const checked=albumSelectedIds.has(item.image_id);
    const tip=item.filename?` title="${esc(item.filename)}"`:"";
    const badge=isOutfit?'<span class="output-album-card-badge">每日穿搭</span>'
      :originKind==="group"?'<span class="output-album-card-badge is-group">群聊</span>'
      :originKind==="proactive"?'<span class="output-album-card-badge is-proactive">主动联系</span>'
      :originKind==="qzone"?'<span class="output-album-card-badge is-qzone">QQ空间</span>'
      :'';
    return '<article class="output-album-card'+(checked?' is-selected':'')+'"><label class="output-album-select"><input type="checkbox" data-output-album-select="'+esc(item.image_id)+'"'+(checked?' checked':'')+' aria-label="选择产出图片 '+(index+1)+'"></label>'+badge+'<button type="button" class="output-album-open" data-output-native-action="album-open" data-output-image-index="'+index+'"'+tip+' aria-label="查看产出图片 '+(index+1)+'"><img src="'+esc(item.thumbnail)+'" alt="'+esc(item.filename||albumActionLabel(item.action))+'" loading="lazy" decoding="async"><span class="output-album-card-meta"><strong>'+esc(headline)+'</strong><small>'+esc(meta)+'</small></span></button></article>';
  }
  function renderAlbumReference(){
    if(!albumReferenceOpen)return "";
    const item=albumItems.find(candidate=>candidate.image_id===albumReferenceImageId);
    if(!item)return "";
    const roles=REFERENCE_ROLES.map(([value,label])=>`<label class="output-reference-role"><input type="checkbox" data-output-reference-role="${value}"${albumReferenceRoles.has(value)?" checked":""}>${label}</label>`).join("");
    return `<section class="output-album-reference" role="dialog" aria-label="加入参考图">
      <header><div><strong>加入参考图</strong><small>${esc(albumMeta(item))}</small></div><button type="button" class="output-icon-button" data-output-native-action="album-reference-close" aria-label="关闭">${icon("x")}</button></header>
      <div class="output-reference-body"><img src="${esc(item.thumbnail)}" alt="选中的产出图">
        <div class="output-reference-fields"><label>名称（可选）<input type="text" maxlength="120" data-output-reference-label value="${esc(albumReferenceLabel)}" placeholder="例如：春日头像"></label>
        <fieldset><legend>允许的参考用途</legend><div class="output-reference-roles">${roles}</div></fieldset></div></div>
      ${albumReferenceError?`<p class="output-reference-error" role="alert">${esc(albumReferenceError)}</p>`:""}
      <footer><button type="button" class="button small" data-output-native-action="album-reference-close">取消</button><button type="button" class="button small primary" data-output-native-action="album-reference-save"${albumReferenceRoles.size&&!albumBusy?"":" disabled"}>${albumBusy==="reference"?"正在加入…":"确认加入"}</button></footer>
    </section>`;
  }
  function renderAlbum(){
    const host=root?.querySelector("#outputAlbumWorkspace");
    if(!host)return;
    disconnectAlbumObserver();
    syncAlbumSelectedIndex();
    const visible=filteredAlbumItems();
    let body="";
    const hasActiveOrigin=albumOrigin!=="all"||Boolean(albumOriginScope);
    const buildHeadBar=()=>{
      const countText=albumTotal!==null
        ?`已加载 <b>${albumItems.length}</b> / 共 <b>${albumTotal}</b> 张`
        :`已加载 <b>${albumItems.length}</b> 张`;
      const filterNote=albumFilter!=="all"?` · 当前筛选显示 ${visible.length} 张`:"";
      const statusText=albumCursor?"还有更早的产出":"已全部加载";
      const originButtons=ALBUM_ORIGINS.map(([id,label])=>`<button type="button" class="output-album-pill${albumOrigin===id?" is-active":""}" data-output-native-action="album-origin" data-output-album-origin="${id}" aria-pressed="${albumOrigin===id}"${albumLoading||albumBatchLoading?" disabled":""}>${label}</button>`).join("");
      const filterButtons=ALBUM_FILTERS.map(([id,label])=>`<button type="button" class="output-album-pill${albumFilter===id?" is-active":""}" data-output-native-action="album-filter" data-output-album-filter="${id}" aria-pressed="${albumFilter===id}">${label}</button>`).join("");
      const sizeButtons=ALBUM_PAGE_SIZES.map(size=>`<button type="button" class="output-album-pill${albumPageSize===size?" is-active":""}" data-output-native-action="album-page-size" data-output-album-size="${size}" aria-pressed="${albumPageSize===size}"${albumLoading||albumBatchLoading?" disabled":""}>${size}</button>`).join("");
      const groupScopes=albumOrigin==="group"?availableGroupScopes():[];
      const scopeBar=groupScopes.length
        ?`<div class="output-album-scope-bar"><div class="output-album-pills" role="group" aria-label="按群聊筛选"><span class="output-album-pills-label">群聊窗口</span><button type="button" class="output-album-pill${!albumOriginScope?" is-active":""}" data-output-native-action="album-origin-scope" data-output-album-scope="" aria-pressed="${!albumOriginScope}"${albumLoading||albumBatchLoading?" disabled":""}>全部群聊</button>${groupScopes.map(scopeId=>`<button type="button" class="output-album-pill${albumOriginScope===scopeId?" is-active":""}" data-output-native-action="album-origin-scope" data-output-album-scope="${esc(scopeId)}" aria-pressed="${albumOriginScope===scopeId}"${albumLoading||albumBatchLoading?" disabled":""}>${esc(groupScopeDisplayName(scopeId))}</button>`).join("")}</div></div>`
        :"";
      return `<div class="output-album-head-bar">
        <div class="output-album-summary"><span class="output-album-count">${countText}${esc(filterNote)}</span><span class="output-album-progress">${statusText}</span></div>
        <div class="output-album-controls">
          <div class="output-album-pills" role="group" aria-label="按来源筛选">${originButtons}</div>
          <div class="output-album-pills" role="group" aria-label="按类型筛选">${filterButtons}</div>
          <div class="output-album-pills" role="group" aria-label="每页加载数量"><span class="output-album-pills-label">每页</span>${sizeButtons}</div>
          <label class="output-album-check output-album-autoload"><input type="checkbox" data-output-album-autoload${albumAutoLoad?" checked":""}>自动滚动加载</label>
        </div>
      </div>${scopeBar}`;
    };
    if(albumLoading&&!albumItems.length)body=(hasActiveOrigin?buildHeadBar():"")+'<div class="output-album-state is-loading"><strong>正在读取产出图库</strong><span>只展示当前角色已经生成并保存的图片。</span></div>';
    else if(albumError&&!albumItems.length)body=(hasActiveOrigin?buildHeadBar():"")+`<div class="output-album-state is-error"><strong>产出图库暂不可读</strong><span>${esc(albumError)}</span><button type="button" class="button small" data-output-native-action="album-refresh">重新读取</button></div>`;
    else if(!albumLoaded&&!albumItems.length)body='<div class="output-album-state"><strong>等待读取产出图库</strong><span>点击刷新图库读取当前角色的生成记录。</span></div>';
    else if(!albumItems.length&&hasActiveOrigin)body=buildHeadBar()+'<div class="output-album-state"><strong>当前来源暂无可显示的图片</strong><span>可切换其他来源，或返回查看角色全部产出图。</span><button type="button" class="button small" data-output-native-action="album-origin" data-output-album-origin="all">查看全部来源</button></div>';
    else if(!albumItems.length)body='<div class="output-album-state"><strong>图库暂无可显示的图片</strong><span>新生成的图片会显示在这里。</span></div>';
    else body=buildHeadBar();
    if(albumItems.length || (albumLoaded && !albumLoading && !albumError)){
      const selected=visibleSelectedIds().length;
      const all=visible.length>0&&visible.every(item=>albumSelectedIds.has(item.image_id));
      const selection = albumItems.length ? `
        <label class="output-album-check"><input type="checkbox" data-output-album-select-all${all ? " checked" : ""} aria-label="全选产出图片">全选</label>
        <span class="output-album-selected">已选 <b>${selected}</b> 张</span>` : "";
      const selectionActions = albumItems.length ? `
        <button type="button" class="button small primary" data-output-native-action="album-export"${selected&&!albumBusy ? "" : " disabled"}>${albumBusy==="export" ? "正在导出…" : "导出选中"}</button>
        <button type="button" class="button small" data-output-native-action="album-reference"${selected===1&&!albumBusy ? "" : " disabled"}>加入参考图</button>
        <button type="button" class="button small" data-output-native-action="album-cleanup-copies"${selected&&!albumBusy ? "" : " disabled"}>${albumBusy==="cleanup" ? "正在处理…" : "回收选中副本"}</button>
        <button type="button" class="button small danger" data-output-native-action="album-hide"${selected&&!albumBusy ? "" : " disabled"}>${albumBusy==="hide" ? "正在隐藏…" : "隐藏选中"}</button>` : "";
      body += `<div class="output-album-toolbar">${selection}<div class="output-album-actions">${selectionActions}
        <button type="button" class="button small" data-output-native-action="album-open-folder"${albumBusy ? " disabled" : ""}>${albumBusy==="folder" ? "正在打开…" : "打开图库目录"}</button>
        ${albumItems.length ? `<button type="button" class="button small" data-output-native-action="album-sync-folder"${albumBusy ? " disabled" : ""} title="为当前账号的角色图库补齐本地文件副本">${albumBusy==="folder-sync" ? "正在同步…" : "同步副本并打开"}</button>` : ""}
      </div></div>`;
    }
    body+=renderAlbumReference();
    if(albumNotice)body+='<div class="output-album-notice'+(albumError?' is-error':'')+'" role="status">'+esc(albumNotice)+'</div>';
    if(albumItems.length){
      if(visible.length)body+='<div class="output-album-grid">'+visible.map(albumCard).join('')+'</div>';
      else body+='<div class="output-album-state"><strong>当前筛选条件下暂无已加载图片</strong><span>可切换回「全部」，或继续加载更早的产出。</span><button type="button" class="button small" data-output-native-action="album-filter" data-output-album-filter="all">显示全部</button></div>';
    }
    if(window.CompanionAutoScroll){
      if(albumItems.length||albumCursor){
        body+='<div class="output-album-more" data-output-album-loader></div>';
      }
    }else if(albumCursor||albumItems.length>=16){
      const batchLabel=albumBatchLoading?`正在连续加载（${albumBatchStep}/${albumBatchTotal}）…`:`连续加载多批`;
      const moreLabel=albumLoading&&!albumBatchLoading?"正在读取…":`再加载 ${albumPageSize} 张`;
      body+='<div class="output-album-more">'
        +(albumCursor?'<div class="output-album-sentinel" data-output-album-sentinel aria-hidden="true"></div>':'')
        +(albumCursor?'<button type="button" class="button small" data-output-native-action="album-more"'+(albumLoading||albumBatchLoading?' disabled':'')+'>'+moreLabel+'</button><button type="button" class="button small" data-output-native-action="album-load-batch"'+(albumLoading||albumBatchLoading?' disabled':'')+'>'+batchLabel+'</button>':'')
        +(albumItems.length>=16?'<button type="button" class="button small output-album-top" data-output-native-action="album-top">'+icon('arrow-up')+'<span>回到顶部</span></button>':'')
        +'</div>';
    }
    host.innerHTML=body;
    syncAlbumAutoLoader();
    renderAlbumLightbox();
    window.lucide?.createIcons?.({attrs:{'aria-hidden':'true'}});
  }
  async function loadAlbum(append=false){
    if(albumLoading||(append&&!albumCursor))return;
    const id=ticket;
    albumLoading=true;
    if(!append){albumError="";albumNotice="";albumTotal=null;albumAutoLoader?.reset?.();}
    renderAlbum();
    try{
      const sources=append?albumSources:roleAlbumSources();
      const pending=sources.filter(source=>!source.done);
      const results=await Promise.allSettled(pending.map(async source=>{
        const params=source.cursor?{cursor:source.cursor,limit:albumPageSize}:{limit:albumPageSize};
        if(albumOrigin!=="all")params.origin_kind=albumOrigin;
        if(albumOrigin==="group"&&albumOriginScope)params.origin_scope_id=albumOriginScope;
        const data=await product().request("GET",source.endpoint,params);
        if(!Array.isArray(data?.items))throw new Error("产出图库返回格式不完整");
        if(data.next_cursor&&data.next_cursor===source.cursor)throw new Error("产出图库分页未前进，请刷新图库");
        return data;
      }));
      if(!live(id))return;
      let items=append?[...albumItems]:[],errors=[];
      results.forEach((result,index)=>{
        const source=pending[index];
        if(result.status==="rejected"){
          const error=result.reason;
          errors.push(ERRORS[error?.code]||ERRORS[error?.message]||error?.message||"产出图库暂不可读");
          return;
        }
        const data=result.value;
        items.push(...data.items.filter(item=>item&&item.image_id&&item.thumbnail)
          .map(item=>({...item,_albumEndpoint:source.endpoint})));
        source.cursor=typeof data.next_cursor==="string"&&data.next_cursor?data.next_cursor:null;
        source.done=!source.cursor;
        if(typeof data.total==="number"&&Number.isFinite(data.total)&&data.total>=0)source.total=data.total;
      });
      albumSources=sources;
      // The same account may have multiple native windows; never show duplicates.
      const known=new Set();
      albumItems=items.filter(item=>{if(known.has(item.image_id))return false;known.add(item.image_id);return true;})
        .sort((a,b)=>String(b.created_at||"").localeCompare(String(a.created_at||""))||String(a.image_id).localeCompare(String(b.image_id)));
      for(const item of albumItems){
        if(item?.origin_kind==="group"&&item.origin_scope_id)albumKnownGroupScopes.add(String(item.origin_scope_id));
      }
      albumSelectedIds=new Set([...albumSelectedIds].filter(imageId=>known.has(imageId)));
      if(!append||!known.has(albumSelectedId)){albumSelectedId="";albumZoomed=false;}
      syncAlbumSelectedIndex();
      albumTotal=computeAlbumTotal(sources);
      updatePreviewFromAlbum();
      albumCursor=sources.some(source=>!source.done);
      albumLoaded=true;albumError=errors.join("；");
      albumNotice=errors.length?`部分账号图库尚未读取（${errors.length}）：${albumError}；可读取更早的产出重试。`:"";
    }catch(error){
      if(!live(id))return;
      albumError=ERRORS[error?.code]||ERRORS[error?.message]||error?.message||"产出图库暂不可读";
      if(!albumItems.length){
        updatePreviewFromAlbum();
        const status=root.querySelector(".output-image-status span");
        if(status)status.textContent=product()?.role()?.image_material_api?"最近产出暂不可读，请重新读取":"选择账号与人格后显示最近产出";
      }
    }finally{if(live(id)){albumLoading=false;renderAlbum();}}
  }
  async function loadAlbumBatch(pages=ALBUM_BATCH_PAGES){
    if(albumLoading||albumBatchLoading||!albumCursor)return;
    const id=ticket;
    albumBatchLoading=true;albumBatchStep=0;albumBatchTotal=pages;
    try{
      for(let step=1;step<=pages;step++){
        if(!live(id)||!albumCursor)break;
        albumBatchStep=step;
        await loadAlbum(true);
        if(!live(id)||albumError||!albumCursor)break;
      }
    }finally{
      if(live(id)){albumBatchLoading=false;albumBatchStep=0;albumBatchTotal=0;renderAlbum();}
    }
  }
  async function loadFullAlbumImage(item,{force=false}={}){
    if(!item?.image_id)return null;
    if(!force){
      const cached=getCachedFullImage(item.image_id);
      if(cached)return cached;
    }
    if(fullImagePending.has(item.image_id))return fullImagePending.get(item.image_id);
    const id=ticket,imageId=item.image_id;
    const endpoint=item._imageEndpoint||(item._albumEndpoint?item._albumEndpoint+"/image":"");
    const queryParam=item._imageQueryParam||"image_id";
    const queryValue=item._queryId||imageId;
    if(!endpoint)return null;
    albumFullError.delete(imageId);
    const task=(async()=>{
      try{
        const data=await product().request("GET",endpoint,{[queryParam]:queryValue},{timeoutMs:45000});
        if(!live(id))return null;
        if(typeof data?.data_url!=="string"||!data.data_url.startsWith("data:")){
          throw new Error("原图返回格式不完整");
        }
        const viewer=dataUrlToViewerUrl(data.data_url,data.mime_type||item.mime_type);
        if(viewer.url&&typeof Image==="function"){
          const pre=new Image();
          pre.src=viewer.url;
          if(typeof pre.decode==="function"){
            await pre.decode().catch(()=>{});
          }
          if(!live(id)){
            if(viewer.isBlobUrl)revokeObjectUrlSafe(viewer.url);
            return null;
          }
        }
        return putCachedFullImage(imageId,{
          image_id:imageId,
          asset_id:data.asset_id||item.asset_id||"",
          label:data.label||item.label||"",
          roles:Array.isArray(data.roles)?data.roles:(Array.isArray(item.roles)?item.roles:[]),
          usage:data.usage||item.usage||null,
          filename:data.filename||item.filename||fallbackAlbumFilename(item),
          mime_type:data.mime_type||item.mime_type||"",
          width:data.width??item.width,
          height:data.height??item.height,
          size_bytes:data.size_bytes??item.size_bytes,
          created_at:data.created_at||item.created_at||"",
          action:data.action||item.action||"",
          origin_kind:data.origin_kind||item.origin_kind||"",
          origin_scope_id:data.origin_scope_id||item.origin_scope_id||"",
          local_date:data.local_date||item.local_date||"",
          weather:data.weather||item.weather||null,
          activities:Array.isArray(data.activities)?data.activities:(Array.isArray(item.activities)?item.activities:[]),
          generation_prompt:data.generation_prompt||item.generation_prompt,
          url:viewer.url,
          isBlobUrl:viewer.isBlobUrl,
          dataUrl:data.data_url,
        });
      }catch(error){
        if(live(id)){
          albumFullError.set(imageId,ERRORS[error?.code]||ERRORS[error?.message]||"原图暂不可用，当前显示预览图");
        }
        return null;
      }finally{
        fullImagePending.delete(imageId);
        if(live(id)&&currentLightboxItem()?.image_id===imageId)renderAlbumLightbox();
      }
    })();
    fullImagePending.set(imageId,task);
    return task;
  }
  async function copyAlbumFilename(filename){
    if(!filename)return;
    let copied=false;
    try{
      if(typeof navigator!=="undefined"&&navigator.clipboard?.writeText){
        await navigator.clipboard.writeText(filename);
        copied=true;
      }
    }catch{}
    if(!copied&&typeof document.createElement==="function"){
      try{
        const area=document.createElement("textarea");
        area.value=filename;
        area.setAttribute?.("readonly","");
        if(area.style)area.style.cssText="position:fixed;opacity:0;pointer-events:none;";
        document.body.appendChild(area);
        area.select?.();
        copied=typeof document.execCommand==="function"&&document.execCommand("copy");
        area.remove?.();
      }catch{}
    }
    clearTimeout(albumCopyTimer);
    albumCopyFeedback=copied?"已复制":"请手动复制";
    renderAlbumLightbox();
    albumCopyTimer=setTimeout(()=>{albumCopyFeedback="";if(currentLightboxItem())renderAlbumLightbox();},2000);
  }
  async function downloadFullAlbumImage(item){
    if(!item)return;
    const entry=getCachedFullImage(item.image_id)||await loadFullAlbumImage(item,{force:true});
    if(entry?.url){
      downloadDataUrl(entry.url,entry.filename||item.filename||fallbackAlbumFilename(item));
      return;
    }
    if(!item._albumEndpoint&&!item._imageEndpoint&&item.thumbnail){
      downloadDataUrl(item.thumbnail,item.filename||fallbackAlbumFilename(item));
    }
  }
  let albumLightboxCloseTimer=null;
  function canAnimateLightbox(node){
    return Boolean(
      node
      &&typeof requestAnimationFrame==="function"
      &&typeof window.getComputedStyle==="function"
      &&!document.body?.classList?.contains("reduce-motion")
      &&document.documentElement?.dataset?.motion!=="off"
      &&!window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
    );
  }
  function restoreWorkDialogAfterLightbox(){
    if(!workDialogResumeOnLightboxClose)return;
    workDialogResumeOnLightboxClose=false;
    const dialog=root?.querySelector?.("[data-output-work-dialog]");
    if(dialog&&workSelection&&!dialog.open&&typeof dialog.showModal==="function"){
      dialog.showModal();
      if(typeof document!=="undefined")document.documentElement?.classList?.add?.("has-work-dialog-open");
      const scroller=dialog.querySelector?.("[data-output-work-scroll]");
      if(scroller)scroller.scrollTop=workDialogResumeScroll;
    }
  }
  function cleanupLightboxPopover(host){
    if(!host)return;
    try{if(host.matches?.(":popover-open"))host.hidePopover?.();}catch{}
    host.removeAttribute?.("popover");
  }
  function closeAlbumLightbox(){
    if(albumLightboxCloseTimer)return;
    externalLightboxItems=[];albumSelectedId="";albumSelected=-1;albumZoomed=false;albumCopyFeedback="";albumSwipe=null;albumSwipeSuppressClickUntil=0;
    clearTimeout(albumCopyTimer);
    const host=ensureLightboxHost();
    if(!host){restoreWorkDialogAfterLightbox();return;}
    if(host.dataset)delete host.dataset.lightboxImageId;
    if(!canAnimateLightbox(host)||host.hidden){
      cleanupLightboxPopover(host);
      host.classList?.remove?.("is-open","is-closing");
      host.hidden=true;host.innerHTML="";
      restoreWorkDialogAfterLightbox();
      return;
    }
    if(host.contains?.(document.activeElement))document.activeElement?.blur?.();
    host.setAttribute?.("inert","");
    host.classList.remove("is-open");
    host.classList.add("is-closing");
    const myTicket=ticket;
    const delay=document.documentElement?.dataset?.motion==="low"?110:185;
    albumLightboxCloseTimer=setTimeout(()=>{
      albumLightboxCloseTimer=null;
      if(live(myTicket)&&!currentLightboxItem()){
        cleanupLightboxPopover(host);
        host.removeAttribute?.("inert");
        host.classList?.remove?.("is-open","is-closing");
        host.hidden=true;host.innerHTML="";
        restoreWorkDialogAfterLightbox();
      }
    },delay);
  }
  function renderAlbumLightbox(){
    const host=ensureLightboxHost();
    if(!host)return;
    const item=currentLightboxItem();
    if(!item){
      clearTimeout(albumLightboxCloseTimer);albumLightboxCloseTimer=null;
      if(host.dataset)delete host.dataset.lightboxImageId;
      host.classList?.remove?.("is-open","is-closing");
      host.hidden=true;host.innerHTML="";
      return;
    }
    clearTimeout(albumLightboxCloseTimer);albumLightboxCloseTimer=null;
    const wasHidden=Boolean(host.hidden);
    const wasClosed=wasHidden||!host.classList?.contains?.("is-open");
    const isExternal=externalLightboxItems.length>0;
    const visible=filteredAlbumItems();
    const list=isExternal?externalLightboxItems:(visible.some(candidate=>candidate.image_id===item.image_id)?visible:albumItems);
    const position=Math.max(0,list.findIndex(candidate=>candidate.image_id===item.image_id));
    albumSelected=position;
    const fullEntry=getCachedFullImage(item.image_id);
    const isLoadingFull=fullImagePending.has(item.image_id);
    const fullError=albumFullError.get(item.image_id)||"";
    const meta=fullEntry||item;
    const isReference=item._kind==="reference";
    const isWorkCover=item._kind==="work-cover";
    const isOutfit=!isReference&&!isWorkCover&&meta.action==="wardrobe.outfit";
    const generationPrompt=meta.generation_prompt||item.generation_prompt;
    const filename=meta.filename||item.filename||fallbackAlbumFilename(item);
    const imageSrc=fullEntry?.url||item.thumbnail;
    const weatherText=formatWeather(meta.weather||item.weather);
    const localDate=meta.local_date||item.local_date||"";
    const activities=Array.isArray(meta.activities)&&meta.activities.length
      ?meta.activities:(Array.isArray(item.activities)?item.activities:[]);
    const refRoles=isReference?(Array.isArray(meta.roles)&&meta.roles.length?meta.roles:(Array.isArray(item.roles)?item.roles:[])):[];
    const refUsage=isReference?(meta.usage||item.usage||null):null;
    const refRoleLabels=Object.fromEntries(REFERENCE_ROLES);
    const refOutfitLabels={home:"居家服",daily:"日常服",uniform:"制服",formal:"正式礼服",swim:"泳装",custom:"其他"};
    const refRoleTags=isReference?[
      ...(refUsage?.base_identity?['<span class="output-album-lightbox-tag is-role">基础身份</span>']:[]),
      ...(refRoles.includes("co_character")&&refUsage?.subject_name?[`<span class="output-album-lightbox-tag is-role">关联人物 · ${esc(refUsage.subject_name)}</span>`]:[]),
      ...refRoles.map(role=>`<span class="output-album-lightbox-tag">${esc(refRoleLabels[role]||role)}</span>`),
    ].join(""):"";
    const refContextParts=isReference?[
      refUsage?.subject_name?`关联人物：${refUsage.subject_name}${refUsage?.subject_relation?`（${refUsage.subject_relation}）`:""}`:"",
      Array.isArray(refUsage?.subject_aliases)&&refUsage.subject_aliases.length?`常用称呼：${refUsage.subject_aliases.join("、")}`:"",
      refUsage?.outfit_category&&refOutfitLabels[refUsage.outfit_category]?`服装：${refOutfitLabels[refUsage.outfit_category]}`:"",
      Array.isArray(refUsage?.scenes)&&refUsage.scenes.length?`适用场景：${refUsage.scenes.join("、")}`:"",
      Array.isArray(refUsage?.times)&&refUsage.times.length?`适用时间：${refUsage.times.join("、")}`:"",
    ].filter(Boolean):[];
    const specs=[
      meta.width&&meta.height?`${meta.width} × ${meta.height}`:"",
      formatMimeLabel(meta.mime_type),
      formatBytes(meta.size_bytes),
      localDate||"",
      !isReference&&meta.created_at?formatTime(meta.created_at):"",
      weatherText,
    ].filter(Boolean).join(" · ");
    const badge=isLoadingFull
      ?'<span class="output-album-full-badge is-loading" role="status"><span class="output-album-mini-spinner" aria-hidden="true"></span>加载原图中…</span>'
      :(fullEntry||isWorkCover&&item._fullReady)?'<span class="output-album-full-badge is-ready">高清原图</span>'
      :fullError?`<button type="button" class="output-album-full-badge is-error" data-output-native-action="album-retry-full" title="${esc(fullError)}">预览图 · 重试加载原图</button>`
      :"";
    const badgeKey=isLoadingFull?"loading":(fullEntry||isWorkCover&&item._fullReady)?"ready":fullError?`error:${fullError}`:"";
    const hasRemoteFull=Boolean(item._imageEndpoint||item._albumEndpoint);
    const downloadControl=fullEntry?.url
      ?`<a class="button small primary output-album-download" href="${esc(fullEntry.url)}" download="${esc(filename)}" rel="noopener" data-output-album-download>${icon("download")}<span>下载原图</span></a>`
      :!hasRemoteFull&&item.thumbnail
      ?`<a class="button small primary output-album-download" href="${esc(item.thumbnail)}" download="${esc(filename)}" rel="noopener" data-output-album-download>${icon("download")}<span>下载原图</span></a>`
      :`<button type="button" class="button small primary output-album-download" data-output-native-action="album-download"${isLoadingFull?" disabled":""}>${icon("download")}<span>${isLoadingFull?"加载原图中…":"下载原图"}</span></button>`;
    const editRefControl=isReference&&typeof item._onEdit==="function"
      ?`<button type="button" class="button small" data-output-native-action="album-edit-ref">${icon("sliders-horizontal")}<span>配置使用方式</span></button>`
      :"";
    const showNav=list.length>1;
    const posText=showNav?`${position+1} / ${list.length}`:(localDate||"1 / 1");
    const posChip=`<span class="output-album-lightbox-pos">${esc(posText)}</span>`;
    const specsText=specs||(isReference?"参考图":albumActionLabel(meta.action));
    const promptMarkup=isOutfit&&generationPrompt?.positive?`<details class="output-album-prompt">
              <summary>生图提示词</summary>
              <pre>${esc(generationPrompt.positive)}</pre>
              ${generationPrompt.negative?`<p>负向提示词</p><pre>${esc(generationPrompt.negative)}</pre>`:""}
            </details>`:"";
    const headingTitle=isReference?(meta.label||item.label||"未命名参考图"):(isWorkCover?(meta.label||item.label||"作品书封"):(isOutfit?"每日穿搭图":"产出图片"));
    const ariaTitle=isReference?`参考原图预览：${headingTitle}`:(isWorkCover?`作品书封预览：${headingTitle}`:(isOutfit?"每日穿搭原图预览":"产出原图预览"));
    host.hidden=false;
    host.removeAttribute?.("inert");
    host.classList?.remove?.("is-closing");
    if(!wasHidden&&typeof host.querySelector==="function"&&host.dataset?.lightboxImageId===item.image_id){
      const imgEl=host.querySelector(".output-album-lightbox-img");
      const stageEl=host.querySelector(".output-album-lightbox-stage");
      const viewportEl=host.querySelector(".output-album-lightbox-viewport");
      const hasNavDom=Boolean(host.querySelector(".output-album-nav"));
      if(imgEl&&stageEl&&viewportEl&&hasNavDom===showNav){
        if(imgEl.getAttribute?.("src")!==imageSrc)imgEl.src=imageSrc;
        if(imgEl.alt!==filename)imgEl.alt=filename;
        imgEl.title=albumZoomed?"点击适应窗口":"点击查看 1:1 细节";
        stageEl.classList?.toggle?.("is-zoomed",Boolean(albumZoomed));
        const zoomBtn=host.querySelector('header [data-output-native-action="album-zoom"]');
        if(zoomBtn&&zoomBtn.getAttribute?.("aria-pressed")!==String(albumZoomed)){
          zoomBtn.setAttribute?.("aria-pressed",String(albumZoomed));
          zoomBtn.innerHTML=`${icon(albumZoomed?"minimize-2":"maximize-2")}<span>${albumZoomed?"适应画面":"1:1 细节"}</span>`;
          window.lucide?.createIcons?.({root:zoomBtn,attrs:{"aria-hidden":"true"}});
        }
        if(viewportEl.dataset?.badgeKey!==badgeKey){
          if(viewportEl.dataset)viewportEl.dataset.badgeKey=badgeKey;
          viewportEl.querySelector?.(".output-album-full-badge")?.remove?.();
          if(badge&&typeof viewportEl.insertAdjacentHTML==="function")viewportEl.insertAdjacentHTML("beforeend",badge);
        }
        const posEl=host.querySelector(".output-album-lightbox-pos");
        if(posEl&&posEl.textContent!==posText)posEl.textContent=posText;
        const prevBtn=host.querySelector(".output-album-nav.prev");
        const nextBtn=host.querySelector(".output-album-nav.next");
        if(prevBtn)prevBtn.disabled=position<=0;
        if(nextBtn)nextBtn.disabled=position>=list.length-1;
        const filenameEl=host.querySelector(".output-album-filename");
        if(filenameEl){filenameEl.textContent=filename;filenameEl.title=filename;}
        const copyBtn=host.querySelector(".output-album-copy");
        if(copyBtn){
          if(copyBtn.dataset)copyBtn.dataset.outputFilename=filename;
          const copyState=albumCopyFeedback||"";
          if(copyBtn.dataset?.copyState!==copyState){
            if(copyBtn.dataset)copyBtn.dataset.copyState=copyState;
            copyBtn.innerHTML=`${icon(albumCopyFeedback==="已复制"?"check":"copy")}<span>${esc(albumCopyFeedback||"复制文件名")}</span>`;
            window.lucide?.createIcons?.({root:copyBtn,attrs:{"aria-hidden":"true"}});
          }
        }
        const specsEl=host.querySelector(".output-album-specs");
        if(specsEl&&specsEl.textContent!==specsText)specsEl.textContent=specsText;
        const metaEl=host.querySelector(".output-album-lightbox-meta");
        if(metaEl&&typeof metaEl.insertAdjacentHTML==="function"){
          if(activities.length&&!metaEl.querySelector?.("[data-output-album-activities]")){
            const actMarkup=`<small class="output-album-outfit-context" data-output-album-activities>当日安排：${esc(activities.join("、"))}</small>`;
            const promptEl=metaEl.querySelector?.(".output-album-prompt");
            if(promptEl&&typeof promptEl.insertAdjacentHTML==="function")promptEl.insertAdjacentHTML("beforebegin",actMarkup);
            else metaEl.insertAdjacentHTML("beforeend",actMarkup);
          }
          if(promptMarkup&&!metaEl.querySelector?.(".output-album-prompt")){
            metaEl.insertAdjacentHTML("beforeend",promptMarkup);
          }
        }
        const footActionsEl=host.querySelector(".output-album-lightbox-foot-actions");
        if(footActionsEl){
          const nextFoot=editRefControl+downloadControl;
          if(footActionsEl.dataset?.footHtml!==nextFoot){
            if(footActionsEl.dataset)footActionsEl.dataset.footHtml=nextFoot;
            footActionsEl.innerHTML=nextFoot;
            window.lucide?.createIcons?.({root:footActionsEl,attrs:{"aria-hidden":"true"}});
          }
        }
        return;
      }
    }
    if(isWorkCover){
      const workDialog=root?.querySelector?.("[data-output-work-dialog]");
      if(workDialog?.open){
        if(typeof host.showPopover==="function"){
          try{
            host.setAttribute?.("popover","manual");
            if(!host.matches?.(":popover-open"))host.showPopover();
          }catch{}
        }else{
          const scroller=workDialog.querySelector?.("[data-output-work-scroll]");
          workDialogResumeScroll=scroller?.scrollTop||0;
          workDialogResumeOnLightboxClose=true;
          workDialog.close?.();
        }
      }
    }
    if(host.dataset)host.dataset.lightboxImageId=item.image_id;
    host.innerHTML=`<button type="button" class="output-album-lightbox-mask" data-output-native-action="album-close" aria-label="关闭"></button>
      <section class="output-album-lightbox-card" role="dialog" aria-modal="true" aria-label="${esc(ariaTitle)}">
        <header>
          <div class="output-album-lightbox-head-copy">
            <strong>${esc(headingTitle)}</strong>
            ${posChip}
            ${isReference?refRoleTags:isWorkCover?`<span class="output-album-lightbox-tag">${esc(item.work_type||"作品书封")}</span>`:`${(meta.origin_kind==="group"||meta.origin_kind==="proactive"||meta.origin_kind==="qzone")?`<span class="output-album-lightbox-origin is-${esc(meta.origin_kind)}">${esc(meta.origin_kind==="group"&&meta.origin_scope_id?groupScopeDisplayName(meta.origin_scope_id):albumOriginLabel(meta))}</span>`:""}
            <span class="output-album-lightbox-tag">${esc(albumActionLabel(meta.action))}</span>`}
          </div>
          <div class="output-album-lightbox-head-actions">
            <button type="button" class="button small" data-output-native-action="album-zoom" aria-pressed="${albumZoomed}">${icon(albumZoomed?"minimize-2":"maximize-2")}<span>${albumZoomed?"适应画面":"1:1 细节"}</span></button>
            <button type="button" class="output-icon-button" data-output-native-action="album-close" aria-label="关闭">${icon("x")}</button>
          </div>
        </header>
        <div class="output-album-lightbox-stage${albumZoomed?" is-zoomed":""}${showNav?"":" is-single"}">
          ${showNav?`<button type="button" class="output-album-nav prev" data-output-native-action="album-prev" aria-label="上一张"${position<=0?" disabled":""}>${icon("chevron-left")}</button>`:""}
          <div class="output-album-lightbox-viewport" data-badge-key="${esc(badgeKey)}">
            <img class="output-album-lightbox-img" src="${esc(imageSrc)}" alt="${esc(filename)}" data-output-native-action="album-zoom" title="${albumZoomed?"点击适应窗口":"点击查看 1:1 细节"}">
            ${badge}
          </div>
          ${showNav?`<button type="button" class="output-album-nav next" data-output-native-action="album-next" aria-label="下一张"${position>=list.length-1?" disabled":""}>${icon("chevron-right")}</button>`:""}
        </div>
        <footer class="output-album-lightbox-foot">
          <div class="output-album-lightbox-meta">
            <div class="output-album-filename-row">
              <code class="output-album-filename" title="${esc(filename)}">${esc(filename)}</code>
              <button type="button" class="output-album-copy" data-copy-state="${esc(albumCopyFeedback||"")}" data-output-native-action="album-copy-name" data-output-filename="${esc(filename)}" aria-label="复制文件名">${icon(albumCopyFeedback==="已复制"?"check":"copy")}<span>${esc(albumCopyFeedback||"复制文件名")}</span></button>
            </div>
            <small class="output-album-specs">${esc(specsText)}</small>
            ${refContextParts.length?`<small class="output-album-outfit-context">${esc(refContextParts.join(" · "))}</small>`:""}
            ${activities.length?`<small class="output-album-outfit-context" data-output-album-activities>当日安排：${esc(activities.join("、"))}</small>`:""}
            ${promptMarkup}
          </div>
          <div class="output-album-lightbox-foot-actions">${editRefControl}${downloadControl}</div>
        </footer>
      </section>`;
    const footActionsInit=host.querySelector?.(".output-album-lightbox-foot-actions");
    if(footActionsInit?.dataset)footActionsInit.dataset.footHtml=editRefControl+downloadControl;
    if(wasClosed&&canAnimateLightbox(host)){
      host.classList?.remove?.("is-open");
      requestAnimationFrame(()=>{if(!host.hidden&&currentLightboxItem())host.classList?.add?.("is-open");});
    }else{
      host.classList?.add?.("is-open");
    }
    window.lucide?.createIcons?.({attrs:{"aria-hidden":"true"}});
  }
  function openAlbum(index){
    const visible=filteredAlbumItems();
    if(!Number.isInteger(index)||index<0||index>=visible.length)return;
    const item=visible[index];
    externalLightboxItems=[];albumSelectedId=item.image_id;albumSelected=index;albumZoomed=false;albumCopyFeedback="";
    clearTimeout(albumCopyTimer);
    if(!getCachedFullImage(item.image_id))void loadFullAlbumImage(item);
    renderAlbumLightbox();
  }
  function normalizeExternalLightboxItem(item,index){
    const imageId=typeof item.image_id==="string"&&item.image_id
      ?item.image_id
      :(item.asset_id?`ref:${item.asset_id}`:`preview:${item.local_date||Date.now()}-${index}`);
    return {...item,image_id:imageId};
  }
  function openLightboxList(items,startIndex=0){
    if(!root?.isConnected||!Array.isArray(items)||!items.length)return false;
    const normalized=items.filter(item=>item&&item.thumbnail).map(normalizeExternalLightboxItem);
    if(!normalized.length)return false;
    const idx=Number.isInteger(startIndex)?Math.max(0,Math.min(normalized.length-1,startIndex)):0;
    const active=normalized[idx];
    externalLightboxItems=normalized;
    albumSelectedId=active.image_id;albumSelected=idx;albumZoomed=false;albumCopyFeedback="";
    clearTimeout(albumCopyTimer);
    if((active._imageEndpoint||active._albumEndpoint)&&!getCachedFullImage(active.image_id))void loadFullAlbumImage(active);
    renderAlbumLightbox();
    return true;
  }
  function openLightbox(item){
    if(!item?.thumbnail)return false;
    return openLightboxList([item],0);
  }
  function stepAlbum(delta){
    if(externalLightboxItems.length){
      if(externalLightboxItems.length<=1)return;
      const current=externalLightboxItems.findIndex(item=>item.image_id===albumSelectedId);
      const next=Math.max(0,Math.min(externalLightboxItems.length-1,(current<0?0:current)+delta));
      if(next===current)return;
      const active=externalLightboxItems[next];
      albumSelectedId=active.image_id;albumSelected=next;albumZoomed=false;albumCopyFeedback="";
      clearTimeout(albumCopyTimer);
      if((active._imageEndpoint||active._albumEndpoint)&&!getCachedFullImage(active.image_id))void loadFullAlbumImage(active);
      renderAlbumLightbox();
      return;
    }
    const visible=filteredAlbumItems();
    if(!visible.length)return;
    const current=visible.findIndex(item=>item.image_id===albumSelectedId);
    const next=Math.max(0,Math.min(visible.length-1,(current<0?0:current)+delta));
    openAlbum(next);
  }
  function downloadDataUrl(dataUrl,filename){
    const link=document.createElement("a");
    link.href=dataUrl;link.download=filename||"companion-album.zip";link.rel="noopener";
    document.body.appendChild(link);link.click();link.remove();
  }
  function toggleAlbumSelection(imageId,checked){
    if(checked)albumSelectedIds.add(imageId);else albumSelectedIds.delete(imageId);
    renderAlbum();
  }
  function selectAllAlbums(checked){
    const visible=filteredAlbumItems();
    if(checked){for(const item of visible)albumSelectedIds.add(item.image_id);}
    else{for(const item of visible)albumSelectedIds.delete(item.image_id);}
    renderAlbum();
  }
  async function exportAlbum(){
    const ids=visibleSelectedIds();
    if(albumBusy||!ids.length)return;
    const id=ticket;
    albumBusy="export";albumNotice="正在打包选中的图片…";albumError="";renderAlbum();
    try{
      const groups=selectedAlbumGroups();let count=0,archives=0,errors=[];
      for(const [endpoint,imageIds] of groups){
        try{
          const data=await product().request("POST",endpoint+"/export",{image_ids:imageIds});
          if(!live(id))return;
          if(typeof data?.data_url!=="string"||typeof data.filename!=="string")throw new Error("导出文件格式不完整");
          downloadDataUrl(data.data_url,groups.size>1?`${++archives}-${data.filename}`:data.filename);
          count+=Number(data.count)||imageIds.length;
        }catch(error){errors.push(ERRORS[error?.code]||error?.message||"导出失败");}
        if(!live(id))return;
      }
      albumError=errors.join("；");
      albumNotice=`已生成 ${count} 张图片的导出文件${groups.size>1?"（按来源账号分别下载压缩包）":""}${albumError?`；部分导出失败：${albumError}`:""}`;
    }catch(error){if(live(id)){albumError=ERRORS[error?.code]||ERRORS[error?.message]||error?.message||"导出失败";albumNotice=albumError;}}
    finally{if(live(id)){albumBusy="";renderAlbum();}}
  }
  async function hideAlbum(){
    const ids=visibleSelectedIds();
    if(albumBusy||!ids.length)return;
    const id=ticket;
    const confirmed=await window.CompanionConfirm?.({title:"隐藏图库图片",
      message:`从当前图库隐藏选中的 ${ids.length} 张图片？此操作释放的磁盘空间为 0 字节。`,
      confirmText:"隐藏",cancelText:"取消",danger:true});
    if(!live(id)||albumBusy)return;
    if(confirmed==null){albumError="图库隐藏需要确认，当前确认框不可用。";albumNotice=albumError;renderAlbum();return;}
    const currentIds=visibleSelectedIds();
    if(confirmed!==true||ids.length!==currentIds.length||ids.some((imageId,index)=>imageId!==currentIds[index]))return;
    albumBusy="hide";albumNotice="正在隐藏图库图片…";albumError="";renderAlbum();
    try{
      const groups=selectedAlbumGroups();let count=0,errors=[];
      for(const [endpoint,imageIds] of groups){
        try{
          const data=await product().request("POST",endpoint+"/hide",{image_ids:imageIds});
          if(!live(id))return;
          const removedCount=Number(data?.hidden)||imageIds.length;
          forgetAlbumItems(endpoint, imageIds, removedCount);
          count+=removedCount;
        }catch(error){errors.push(ERRORS[error?.code]||error?.message||"隐藏失败");}
        if(!live(id))return;
      }
      albumError=errors.join("；");
      albumNotice=`已在图库隐藏 ${count} 张图片。${albumError?`部分隐藏未确认。${albumError}`:""}`;
    }catch(error){if(live(id)){albumError=ERRORS[error?.code]||ERRORS[error?.message]||error?.message||"隐藏失败";albumNotice=albumError;}}
    finally{if(live(id)){albumBusy="";renderAlbum();}}
  }
  function forgetAlbumItems(endpoint, ids, removedCount) {
    const removed = new Set(ids);
    const before = albumItems.length;
    albumItems = albumItems.filter(item => item._albumEndpoint !== endpoint || !removed.has(item.image_id));
    for (const id of removed) {
      albumSelectedIds.delete(id);
      evictFullImage(id);
    }
    const source = albumSources.find(item => item.endpoint === endpoint);
    if (source && typeof source.total === "number") {
      source.total = Math.max(0, source.total - (removedCount ?? (before - albumItems.length)));
    }
    if (removed.has(albumSelectedId)) { albumSelectedId = ""; albumZoomed = false; }
    syncAlbumSelectedIndex();
    albumTotal = computeAlbumTotal(albumSources);
    updatePreviewFromAlbum();
    renderAlbum();
  }
  async function cleanupAlbumCopies(){
    if(albumBusy||!visibleSelectedIds().length)return;
    const id=ticket;
    albumBusy="cleanup";albumNotice="正在检查选中的图库副本…";albumError="";renderAlbum();
    try{
      const groups=[...selectedAlbumGroups()];
      const previews=[];
      let count=0,bytes=0;
      for(const [endpoint,imageIds] of groups){
        const preview=await product().request("POST",endpoint+"/copies/preview",{image_ids:imageIds});
        if(!live(id))return;
        if(preview.remove_count===0)continue;
        if(!preview.confirmation_token)throw new Error("图库副本预览不完整，请重试。");
        previews.push({endpoint,imageIds,token:preview.confirmation_token});
        count+=preview.remove_count;
        bytes+=preview.remove_bytes;
      }
      if(!count){albumNotice="选中的图片没有可回收的原样副本。";return;}
      albumNotice="";renderAlbum();
      const confirmed=await window.CompanionConfirm?.({title:"回收选中的图库副本",
        message:`将删除 ${count} 个与原图内容一致的本机副本（约 ${formatBytes(bytes)}）。之后可通过「同步副本并打开」重新生成。`,
        confirmText:"回收副本",cancelText:"取消",danger:true});
      if(!live(id))return;
      if(confirmed==null)throw new Error("图库副本回收需要确认，当前确认框不可用。");
      if(confirmed!==true)return;
      if(JSON.stringify([...selectedAlbumGroups()])!==JSON.stringify(groups)){
        albumNotice="图片选择已变化，请重新预览。";return;
      }
      albumNotice="正在回收图库副本…";renderAlbum();
      let removed=0,removedBytes=0;
      const errors=[];
      for(const {endpoint,imageIds,token} of previews){
        try{
          const result=await product().request("POST",endpoint+"/copies/cleanup",{
            image_ids:imageIds,confirmation_token:token,
          });
          removed+=result.removed_count;
          removedBytes+=result.removed_bytes;
        }catch(error){errors.push(ERRORS[error?.code]||error?.message||"回收失败");}
        if(!live(id))return;
      }
      albumError=errors.join("；");
      albumNotice=`已回收 ${removed} 个图库副本（${formatBytes(removedBytes)||"0 B"}）。`
        +(count>removed?`另有 ${count-removed} 个副本暂未回收。`:"")
        +albumError;
    }catch(error){
      if(live(id)){albumError=ERRORS[error?.code]||error?.message||"回收失败";albumNotice=albumError;}
    }
    finally{if(live(id)){albumBusy="";renderAlbum();}}
  }
  async function openAlbumFolder(sync=false){
    if(albumBusy)return;
    const id=ticket;
    albumBusy=sync ? "folder-sync" : "folder";
    albumNotice=sync ? "正在同步图库副本…" : "正在打开图库目录…";
    albumError="";renderAlbum();
    try{
      const data=await product().request("POST",albumEndpoint()+"/open-folder",sync ? {} : {sync:false});
      if(!live(id))return;
      const total=typeof data?.total_count==="number"&&Number.isFinite(data.total_count)&&data.total_count>=0?data.total_count:NaN;
      const synced=typeof data?.synced_count==="number"&&Number.isFinite(data.synced_count)&&data.synced_count>0?data.synced_count:0;
      const summary=sync&&Number.isFinite(total)?(synced?`（已同步 ${synced} 张，共 ${total} 张）`:`（共 ${total} 张可同步）`):"";
      const folderPath=data?.path||"产出图库目录";
      if(data?.opened===false){
        const reason=data?.reason==="non_interactive_desktop" ? "后端运行在非交互桌面/后台服务中"
          : "后端运行在无桌面/服务器环境中";
        const result=sync ? `图库副本已同步${summary}。` : "";
        albumNotice=`${result}${reason}，目录位于 ${folderPath}。也可使用「导出选中」下载。`;
      }else{
        albumNotice=`已打开产出图库目录${summary} ${folderPath}`;
      }
    }catch(error){
      if(live(id)){
        const code=error?.code||error?.message;
        albumError=!sync&&code==="image_material_request_invalid"
          ? "请重载陪伴插件后使用「打开图库目录」。"
          : ERRORS[code]||error?.message||"无法打开产出图库目录";
        albumNotice=albumError;
      }
    }
    finally{if(live(id)){albumBusy="";renderAlbum();}}
  }
  function openAlbumReference(){
    const ids=visibleSelectedIds();
    if(albumBusy||ids.length!==1)return;
    albumReferenceImageId=ids[0];
    albumReferenceLabel="";albumReferenceRoles=new Set(["identity"]);albumReferenceError="";albumReferenceOpen=true;renderAlbum();
  }
  function closeAlbumReference(){
    if(albumBusy==="reference")return;
    albumReferenceOpen=false;albumReferenceImageId="";albumReferenceError="";renderAlbum();
  }
  async function saveAlbumReference(){
    if(albumBusy||!albumReferenceOpen||!albumReferenceImageId||!albumReferenceRoles.size)return;
    const id=ticket,imageId=albumReferenceImageId,label=albumReferenceLabel.trim();
    albumBusy="reference";albumReferenceError="";renderAlbum();
    try{
      await product().request("POST",imageAlbumEndpoint(imageId).replace(/\/album$/,"")+"/references",{image_id:imageId,label,
        roles:[...albumReferenceRoles],operation_key:crypto.randomUUID()});
      if(!live(id))return;
      albumReferenceOpen=false;albumReferenceImageId="";
      albumNotice=`已加入参考图库${label?`：${label}`:""}`;
    }catch(error){
      if(live(id))albumReferenceError=ERRORS[error?.code]||ERRORS[error?.message]||error?.message||"加入参考图失败";
    }finally{if(live(id)){albumBusy="";renderAlbum();}}
  }
  function renderScenePresets(){
    const host=root?.querySelector("#outputScenePresetList");
    const editor=root?.querySelector("#outputScenePresetEditor");
    if(!host||!editor)return;
    const field=root.querySelector('[data-wb-field="scene_presets_json"]');
    const configuration=root.querySelector("#imageOutputWorkspace")?.companionConfigEditor?.state?.instances?.[0]?.state;
    root.querySelectorAll('[data-output-native-action="refresh-preferences"]').forEach(button=>{button.disabled=sceneSaving||!!configuration?.pending;});
    const manager=root.querySelector('[data-output-native-action="manage-scenes"]');
    if(manager){
      manager.disabled=!field||sceneSaving;
      manager.title=field?"管理场景预设":"角色配置尚未就绪";
    }
    field?.closest(".wb-field")?.classList.add("is-scene-json-managed");
    let presets=[];
    try{presets=field?JSON.parse(field.value):null;}catch{presets=null;}
    const html=!field?`<span class="output-observation-muted">场景配置暂不可用</span><button type="button" class="output-inline-link" data-go="manage" data-manage="host">账号与会话 ${icon("arrow-up-right")}</button>`
      :!Array.isArray(presets)?'<span class="output-observation-muted">场景预设需要修正</span>'
      :presets.length?presets.map(item=>`<span class="output-scene-preset">${esc(item.name||"未命名")}</span>`).join("")
      :'<span class="output-observation-muted">没有配置场景预设</span>';
    updateMarkup(host,html);
    editor.hidden=!sceneEditorOpen;
    if(!sceneEditorOpen)return;
    if(!field){
      editor.innerHTML='<p class="output-observation-muted">角色配置尚未就绪</p>';
      return;
    }
    if(!Array.isArray(sceneDraft))sceneDraft=Array.isArray(presets)?clone(presets):[];
    const editorHTML=`<div class="output-scene-editor-list">${sceneDraft.map((item,index)=>`<article class="output-scene-editor-row"><label><span>场景名称</span><input type="text" maxlength="24" data-output-scene-index="${index}" data-output-scene-field="name" value="${esc(item.name||"")}"${sceneSaving?" disabled":""}></label><label><span>画面提示词</span><textarea rows="2" maxlength="800" data-output-scene-index="${index}" data-output-scene-field="prompt"${sceneSaving?" disabled":""}>${esc(item.prompt||"")}</textarea></label><button type="button" class="output-icon-button" data-output-native-action="remove-scene" data-output-scene-index="${index}" aria-label="移除${esc(item.name||"场景")}" title="移除场景"${sceneSaving?" disabled":""}>${icon("x")}</button></article>`).join("")}</div><div class="output-scene-editor-actions"><span role="status">${esc(sceneError||`${sceneDraft.length} / 12 个场景`)}</span><button type="button" class="button small" data-output-native-action="refresh-preferences"${sceneSaving||configuration?.pending?" disabled":""}>${icon("refresh-cw")}重新读取</button><button type="button" class="button small" data-output-native-action="add-scene"${sceneSaving||sceneDraft.length>=12?" disabled":""}>${icon("plus")}添加场景</button><button type="button" class="button small primary" data-output-native-action="save-scenes"${sceneSaving?" disabled":""}>${sceneSaving?"正在保存…":"保存场景预设"}</button></div>`;
    updateMarkup(editor,editorHTML);
    window.lucide?.createIcons?.({attrs:{"aria-hidden":"true"}});
  }
  async function saveScenePresets(){
    if(sceneSaving)return;
    const field=root.querySelector('[data-wb-field="scene_presets_json"]');
    if(!field||!Array.isArray(sceneDraft)){sceneError="场景配置尚未读取";renderScenePresets();return;}
    const names=sceneDraft.map(item=>String(item.name||"").trim());
    if(sceneDraft.length>12||names.some(name=>!name)||sceneDraft.some(item=>!String(item.prompt||"").trim())
      ||new Set(names).size!==names.length){sceneError="请填写不重复的场景名称和画面提示词";renderScenePresets();return;}
    sceneDraft=sceneDraft.map((item,index)=>({...item,name:names[index],prompt:String(item.prompt||"").trim()}));
    const id=ticket;
    sceneSaving=true;
    sceneError="正在保存场景预设…";
    renderScenePresets();
    const editor=root.querySelector("#imageOutputWorkspace")?.companionConfigEditor;
    let result;
    try{
      result=await editor?.saveField?.("image.output","scene_presets_json",JSON.stringify(sceneDraft))||{state:"unavailable"};
    }catch(error){result={state:"unknown",message:error?.message||""};}
    if(!live(id))return;
    sceneSaving=false;
    sceneError=result.state==="saved"?"场景预设已保存"
      :result.state==="conflict"?(result.message||"配置已更新，请重新读取后核对。")
        :result.state==="rejected"?(result.message||"场景预设保存失败")
          :result.state==="unknown"?"保存结果尚未确认，请核对原保存结果"
            :result.state==="dirty"?"请先保存配置工作区中的其他改动，再保存场景预设"
            :result.state==="unchanged"?(result.message||"场景预设没有变化")
              :"场景配置当前不可用，请先读取角色配置";
    renderScenePresets();
  }
  async function refreshPreferences(){
    if(sceneSaving)return;
    const editor=root?.querySelector("#imageOutputWorkspace")?.companionConfigEditor;
    if(!editor)return;
    const configuration=editor.state.instances[0]?.state;
    if(configuration?.busy||configuration?.loading)return;
    if(configuration?.pending){sceneError="请先核对原保存结果";renderScenePresets();return;}
    const id=ticket;
    sceneSaving=true;sceneError="正在读取最新配置…";renderScenePresets();
    try{
      await editor.read("image.output");
      if(live(id))sceneError=configuration?.status?"已读取最新配置":"配置暂不可读，请重试";
    }catch{if(live(id))sceneError="配置暂不可读，请重试";}
    finally{if(live(id)){sceneSaving=false;renderScenePresets();}}
  }
  function renderObservation(){
    if(!root?.isConnected)return;
    root.querySelectorAll?.('[data-output-native-action="observability"]').forEach(button=>{
      button.disabled=observationBusy;
      button.classList?.toggle?.("is-refreshing",observationBusy);
      button.setAttribute?.("aria-busy",observationBusy?"true":"false");
    });
    const host=root.querySelector("#outputObservationWorkspace");
    if(!host)return;
    if(observationBusy&&!observation){host.innerHTML='<span class="output-observation-muted">正在读取最近调用…</span>';return;}
    if(!observation){
      host.innerHTML=`<div class="output-observation-empty" role="status">${esc(observationError||"还没有读取到生图记录")}<button type="button" class="output-inline-link" data-output-native-action="observability">重新读取 ${icon("refresh-cw")}</button></div>`;
      return;
    }
    const status={queued:"排队中",running:"生成中",succeeded:"已完成",failed:"失败",unknown:"结果未确认"};
    const action={"image.generate":"文生图","image.edit":"改图","image.mask_edit":"蒙版改图"};
    const items=observation.items||[];
    const rows=items.map(item=>`<li class="output-observation-row"><span class="output-observation-state is-${esc(item.state)}"></span><span class="output-observation-main"><strong>${esc(action[item.action]||item.action)}</strong><small>${esc(formatTime(item.created_at))}</small></span><span class="output-observation-result">${esc(status[item.state]||item.state)}${item.elapsed_ms==null?"":` · ${(item.elapsed_ms/1000).toFixed(1)} 秒`}${item.error_code?` · ${esc(ERRORS[item.error_code]||item.error_code)}`:""}</span></li>`).join("");
    host.innerHTML=`<div class="output-observation-summary">${Number(observation.total)||0} 次调用 <span>最近 ${items.length} 条</span>${observationRefreshedAt?`<span class="refresh-stamp" role="status">刚刚已刷新 ${esc(observationRefreshedAt)}</span>`:""}</div>${rows?`<ul class="output-observation-list">${rows}</ul>`:'<div class="output-observation-empty">当前角色还没有生图调用记录</div>'}`;
  }
  const worksTarget=()=>{
    const target=product()?.roleTarget?.(),role=product()?.role?.();
    if(!target?.target_id||!role?.role_id||target.scope_kind!=="private")throw new Error("请先选择已绑定的私聊角色");
    return {target_id:target.target_id,role_id:role.role_id};
  };
  const WORK_COVER_CACHE_MAX=24;
  const workCoverCache=new Map();
  const workCoverPending=new Map();
  const workCoverKey=assetId=>assetId?`${scope}:${assetId}`:"";
  function safeWorkCoverSrc(cover,fallbackUrl=""){
    const isSafeData=value=>typeof value==="string"&&/^data:image\/(?:png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+$/i.test(value.trim());
    const isSafeUrl=value=>typeof value==="string"&&(value.startsWith("/astrbot_plugin_private_companion/works/cover?")||value.startsWith("works/cover?"));
    if(cover&&typeof cover==="object"){
      const cacheKey=workCoverKey(cover.asset_id);
      if(cacheKey&&workCoverCache.has(cacheKey))return workCoverCache.get(cacheKey);
      if(isSafeData(cover.data_url))return cover.data_url.trim();
      if(isSafeData(cover.thumbnail))return cover.thumbnail.trim();
      if(cover.available===false)return "";
      if(isSafeUrl(cover.cover_url))return cover.cover_url;
    }
    if(cover?.available===false)return "";
    return isSafeUrl(fallbackUrl)?fallbackUrl:"";
  }
  function bindWorkCoverImages(container){
    if(!container||typeof container.querySelectorAll!=="function")return;
    container.querySelectorAll("img[data-output-work-cover-img]").forEach(img=>{
      const frame=img.closest?.(".output-work-cover,.output-work-cover-frame");
      const card=img.closest?.(".output-work-card");
      const hero=img.closest?.("[data-output-work-cover]");
      const markReady=()=>{if(frame?.dataset)frame.dataset.coverState="ready";};
      const markError=()=>{
        if(frame)frame.hidden=true;
        if(card?.classList)card.classList.remove("has-cover");
        const bookplate=card?.querySelector?.(".output-work-bookplate");
        if(bookplate)bookplate.hidden=false;
        if(hero){hero.hidden=true;hero.innerHTML="";}
      };
      img.addEventListener?.("load",markReady,{once:true});
      img.addEventListener?.("error",markError,{once:true});
      if(img.complete){
        if(img.naturalWidth>0)markReady();
        else markError();
      }
    });
  }
  const BOOKPLATE_TONES=["sage","moss","amber","linen"];
  function workBookplateTone(item){
    const seed=String(item?.work_type||item?.title||"作品");
    let hash=0;
    for(let i=0;i<seed.length;i++)hash=(hash*31+seed.charCodeAt(i))>>>0;
    return BOOKPLATE_TONES[hash%BOOKPLATE_TONES.length];
  }
  function workBookplateGlyph(title){
    const cleaned=String(title||"").replace(/^[\s《「『【([（"'·—\-]+/,"").trim();
    const chars=Array.from(cleaned||String(title||"文"));
    return chars[0]||"文";
  }
  function workBookplateSeal(workType){
    const raw=String(workType||"").trim();
    if(!raw)return "手稿";
    const map={"随笔/散文":"散文","散文/随笔":"散文","短篇小说":"短篇","长篇小说":"长篇","中篇小说":"中篇","随笔":"随笔","散文":"散文","诗歌":"诗歌","剧本":"剧本","设定集":"设定","书信":"书信","日记":"札记"};
    if(map[raw])return map[raw];
    const head=raw.split(/[/／·\s]/)[0]||raw;
    return Array.from(head).slice(0,2).join("");
  }
  function workBookplateMarkup(item,{hidden=false}={}){
    const tone=workBookplateTone(item);
    const glyph=workBookplateGlyph(item?.title||"未命名作品");
    const seal=workBookplateSeal(item?.work_type);
    return `<span class="output-work-bookplate" data-tone="${tone}" aria-hidden="true"${hidden?" hidden":""}><span class="output-work-bookplate-glyph">${esc(glyph)}</span><span class="output-work-bookplate-rule"></span><span class="output-work-bookplate-seal">${esc(seal)}</span></span>`;
  }
  function workTimestamp(item){
    const raw=item?.candidate_at||item?.head_created_at||item?.created_at||"";
    const ms=raw?Date.parse(raw):NaN;
    return Number.isFinite(ms)?ms:0;
  }
  function workStatusMeta(item){
    if(item?.candidate_finished)return {key:"ready",label:"已写完 · 待采用"};
    if(item?.candidate_version)return {key:"draft",label:"续写草稿"};
    if(item?.state==="writing")return {key:"writing",label:"正在续写"};
    return {key:"finished",label:"已定稿"};
  }
  function formatWordCount(count){
    const n=Number(count);
    if(!Number.isFinite(n)||n<=0)return "";
    return `${n.toLocaleString("zh-CN")} 字`;
  }
  function readAuthoringSettingsFromDom(){
    const ws=root?.querySelector?.("#contentAuthoringWorkspace");
    if(!ws||typeof ws.querySelector!=="function")return null;
    const enabledEl=ws.querySelector('[data-wb-field="enabled"]');
    if(!enabledEl)return null;
    const coverEl=ws.querySelector('[data-wb-field="cover_enabled"]');
    const maxEl=ws.querySelector('[data-wb-field="max_covers_per_work"]');
    const dirEl=ws.querySelector('[data-wb-field="direction_prompt"]');
    return {
      enabled:Boolean(enabledEl.checked),
      cover_enabled:coverEl?Boolean(coverEl.checked):true,
      max_covers_per_work:maxEl?Number(maxEl.value)||3:3,
      direction_prompt:String(dirEl?.value||""),
    };
  }
  function syncAuthoringSummary(statusPayload){
    if(statusPayload&&typeof statusPayload==="object"&&statusPayload.settings){
      authoringStatusCache={...statusPayload.settings};
    }
    const card=root?.querySelector?.("[data-output-authoring-card]");
    if(!card)return;
    const settings=readAuthoringSettingsFromDom()||authoringStatusCache;
    const summaryEl=card.querySelector?.("[data-output-authoring-summary]");
    const dirtyEditors=window.CompanionWorkbench?.dirtyEditors?.()||[];
    const hasDirty=dirtyEditors.some(entry=>entry.group==="content.authoring");
    const effectiveCollapsed=authoringCollapsed&&!hasDirty&&(settings?settings.enabled!==false:true);
    card.classList?.toggle?.("is-collapsed",effectiveCollapsed);
    const body=card.querySelector?.("[data-output-authoring-body]");
    if(body)body.hidden=effectiveCollapsed;
    const toggleBtn=card.querySelector?.('[data-output-native-action="authoring-toggle"]');
    if(toggleBtn){
      toggleBtn.setAttribute?.("aria-expanded",String(!effectiveCollapsed));
      const labelSpan=toggleBtn.querySelector?.("span");
      if(labelSpan)labelSpan.textContent=effectiveCollapsed?"展开设置":"收起设置";
    }
    if(summaryEl){
      if(!settings){
        summaryEl.hidden=true;
        summaryEl.textContent="";
      }else if(settings.enabled===false){
        summaryEl.textContent="日常创作未开启 · 展开后可允许角色在聊天与独处时留存随笔与故事";
        summaryEl.hidden=!effectiveCollapsed;
      }else{
        const maxCovers=Number(settings.max_covers_per_work)||3;
        const coverText=settings.cover_enabled===false?"未开启封面配绘":`允许配绘封面（每版最多 ${maxCovers} 张）`;
        const dirText=String(settings.direction_prompt||"").trim()?"已设定创作偏好":"自由题材方向";
        summaryEl.textContent=`日常创作已开启 · ${coverText} · ${dirText}`;
        summaryEl.hidden=!effectiveCollapsed;
      }
    }
  }
  function workCardMarkup({item,index},{spotlight=false}={}){
    const title=item.title||"未命名作品";
    const status=workStatusMeta(item);
    const coverSrc=safeWorkCoverSrc(item.cover,item.cover_url);
    const coverCount=Array.isArray(item.covers)?item.covers.filter(c=>safeWorkCoverSrc(c)).length:0;
    const multiBadge=coverCount>1?`<span class="output-work-cover-count" aria-label="共 ${coverCount} 张书封">${coverCount}</span>`:"";
    const coverMarkup=coverSrc
      ?`<span class="output-work-cover" data-cover-state="loading"><img data-output-work-cover-img src="${esc(coverSrc)}" alt="${esc(title)} 封面" loading="lazy" decoding="async">${multiBadge}</span>${workBookplateMarkup(item,{hidden:true})}`
      :workBookplateMarkup(item);
    const showStatusBadge=status.key!=="finished";
    const statusBadge=showStatusBadge?`<span class="output-work-state is-${status.key}">${esc(status.label)}</span>`:"";
    const genreBadge=item.work_type?`<span class="output-work-genre">${esc(item.work_type)}</span>`:"";
    const excerpt=String(item.excerpt||"").trim();
    const excerptMarkup=excerpt?`<span class="output-work-excerpt">${esc(excerpt)}</span>`:"";
    const stampRaw=item.candidate_at||item.head_created_at||item.created_at;
    const stamp=formatTime(stampRaw);
    const wordsLabel=formatWordCount(item.char_count||item.target_chars);
    const cue=spotlight&&item.candidate_version?`<span class="output-work-cue">审阅新稿 →</span>`:"";
    return `<li><button type="button" class="output-work-card${coverSrc?" has-cover":""}"${spotlight?' data-spotlight="true"':""} data-output-native-action="work-preview" data-work-index="${index}">
      ${coverMarkup}<span class="output-work-meta">
        <strong class="output-work-title">${esc(title)}</strong>
        <span class="output-work-badges">${genreBadge}${statusBadge}</span>
        ${excerptMarkup}
        <span class="output-work-foot"><small><time title="${esc(formatFullTime(stampRaw))}">${esc(stamp)}</time>${wordsLabel?` · ${esc(wordsLabel)}`:""}</small>${cue}</span>
      </span>
    </button></li>`;
  }
  function renderWorksToolbarState(){
    const totalBadge=root?.querySelector?.("[data-output-works-total]");
    if(totalBadge)totalBadge.textContent=String(works.length);
    const clearBtn=root?.querySelector?.('[data-output-native-action="works-search-clear"]');
    if(clearBtn)clearBtn.hidden=!worksSearch;
    root?.querySelectorAll?.('[data-output-native-action="works-view"]')?.forEach?.(btn=>{
      const active=btn.dataset?.worksView===worksViewMode;
      btn.classList?.toggle?.("is-active",active);
      btn.setAttribute?.("aria-pressed",String(active));
    });
    const refreshBtn=root?.querySelector?.('[data-output-native-action="works-refresh"]');
    if(refreshBtn)refreshBtn.classList?.toggle?.("is-loading",worksBusy);
    const filterHost=root?.querySelector?.("[data-output-works-filters]");
    if(!filterHost)return;
    if(!works.length){
      filterHost.hidden=true;
      filterHost.innerHTML="";
      return;
    }
    const writingCount=works.filter(item=>item.state==="writing").length;
    const pendingCount=works.filter(item=>Boolean(item.candidate_version)).length;
    const finishedCount=works.filter(item=>item.state!=="writing").length;
    const genreMap=new Map();
    for(const item of works){
      const genre=String(item.work_type||"").trim();
      if(genre)genreMap.set(genre,(genreMap.get(genre)||0)+1);
    }
    const genres=[...genreMap.entries()].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],"zh-CN"));
    if(worksGenreFilter!=="all"&&!genreMap.has(worksGenreFilter))worksGenreFilter="all";
    const statusItems=[
      ["all","全部",works.length],
      ["writing","正在续写",writingCount],
      ["pending","待采用",pendingCount],
      ["finished","已定稿",finishedCount],
    ];
    const statusPills=statusItems.map(([key,label,count])=>`<button type="button" class="output-works-chip${worksStatusFilter===key?" is-active":""}${key==="pending"&&count>0?" has-dot":""}" data-output-native-action="works-status" data-works-status="${key}" aria-pressed="${worksStatusFilter===key}">${esc(label)}<b>${count}</b></button>`).join("");
    const genrePills=genres.length>1
      ?`<div class="output-works-chip-group is-genres" role="group" aria-label="按体裁筛选"><button type="button" class="output-works-chip${worksGenreFilter==="all"?" is-active":""}" data-output-native-action="works-genre" data-works-genre="all" aria-pressed="${worksGenreFilter==="all"}">全部体裁</button>${genres.map(([genre,count])=>`<button type="button" class="output-works-chip${worksGenreFilter===genre?" is-active":""}" data-output-native-action="works-genre" data-works-genre="${esc(genre)}" aria-pressed="${worksGenreFilter===genre}">${esc(genre)}<b>${count}</b></button>`).join("")}</div>`
      :"";
    filterHost.hidden=false;
    filterHost.innerHTML=`<div class="output-works-chip-group is-status" role="group" aria-label="按状态筛选">${statusPills}</div>${genrePills}`;
  }
  function renderWorks(){
    const host=root?.querySelector("[data-output-works-list]");
    if(!host)return;
    renderWorksToolbarState();
    const statusBanner=authoringStatus?.state==="failed"
      ?`<div class="output-authoring-alert" role="status">${icon("alert-circle")}<span>最近一次定时创作未完成${authoringStatus.window_title?`（${esc(authoringStatus.window_title)}）`:""}：${esc(AUTHORING_ERROR_LABELS[authoringStatus.code]||authoringStatus.code||"未知原因")}${authoringStatus.at?` · ${esc(formatTime(authoringStatus.at))}`:""}${authoringStatus.retryable?" · 稍后将自动重试":""}</span></div>`
      :"";
    if(!works.length){
      worksNavOrder=[];worksArchiveShown=0;worksArchiveTotal=0;worksFilterSignature="";
      host.innerHTML=`${statusBanner}<div class="output-works-empty-state"><span class="output-works-empty-glyph" aria-hidden="true">${icon("book-open")}</span><strong>书架上还没有留存的手稿</strong><p>开启上方「启用原生创作」后，她会在平时独处或与你聊起写作时，把写下的随笔、故事与诗慢慢收录到这里。</p></div>`;
      syncWorksAutoLoader();
      window.lucide?.createIcons?.({nodes:host.querySelectorAll?.("[data-lucide]")||[]});
      return;
    }
    const query=worksSearch.trim().toLowerCase();
    const indexed=works.map((item,index)=>({item,index})).filter(({item})=>{
      if(worksStatusFilter==="writing"&&item.state!=="writing")return false;
      if(worksStatusFilter==="pending"&&!item.candidate_version)return false;
      if(worksStatusFilter==="finished"&&item.state==="writing")return false;
      if(worksGenreFilter!=="all"&&String(item.work_type||"").trim()!==worksGenreFilter)return false;
      if(query){
        const hay=`${item.title||""} ${item.work_type||""} ${item.excerpt||""}`.toLowerCase();
        if(!hay.includes(query))return false;
      }
      return true;
    });
    indexed.sort((a,b)=>{
      if(worksSort==="title")return String(a.item.title||"").localeCompare(String(b.item.title||""),"zh-CN");
      const diff=workTimestamp(b.item)-workTimestamp(a.item);
      return worksSort==="oldest"?-diff:diff;
    });
    if(!indexed.length){
      worksNavOrder=[];worksArchiveShown=0;worksArchiveTotal=0;worksFilterSignature=`${worksStatusFilter}|${worksGenreFilter}|${worksSort}|${query}`;
      host.innerHTML=`${statusBanner}<div class="output-works-empty-state is-filtered"><span class="output-works-empty-glyph" aria-hidden="true">${icon("search")}</span><strong>没有找到符合筛选条件的作品</strong><p>换个关键词，或切回「全部」看看书架上的其他篇章吧。</p><button type="button" class="button small" data-output-native-action="works-reset-filters">重置筛选</button></div>`;
      syncWorksAutoLoader();
      window.lucide?.createIcons?.({nodes:host.querySelectorAll?.("[data-lucide]")||[]});
      return;
    }
    const isSpotlightItem=({item})=>item.state==="writing"||Boolean(item.candidate_version);
    const spotlightRows=worksStatusFilter==="finished"?[]:indexed.filter(isSpotlightItem);
    const archiveRows=worksStatusFilter==="finished"?indexed:(worksStatusFilter==="writing"||worksStatusFilter==="pending"?[]:indexed.filter(entry=>!isSpotlightItem(entry)));
    worksNavOrder=[...spotlightRows,...archiveRows];
    const nextFilterSig=`${worksStatusFilter}|${worksGenreFilter}|${worksSort}|${query}|${archiveRows.length}`;
    const filterChanged=nextFilterSig!==worksFilterSignature;
    worksFilterSignature=nextFilterSig;
    const parts=[];
    if(statusBanner)parts.push(statusBanner);
    if(spotlightRows.length){
      parts.push(`<section class="output-works-section output-works-spotlight" aria-label="案头在写与待审阅"><header class="output-works-section-head"><h3>案头在写与待审阅</h3><span class="output-works-section-count">${spotlightRows.length}</span></header><ul class="output-work-list output-work-spotlight-grid${worksViewMode==="list"?" is-list":""}" data-count="${spotlightRows.length}">${spotlightRows.map(entry=>workCardMarkup(entry,{spotlight:true})).join("")}</ul></section>`);
    }
    if(archiveRows.length){
      const shown=archiveRows.slice(0,worksVisibleLimit);
      const remaining=archiveRows.length-shown.length;
      worksArchiveShown=shown.length;
      worksArchiveTotal=archiveRows.length;
      const showLoader=remaining>0||archiveRows.length>WORKS_PAGE_SIZE;
      let moreBar="";
      if(window.CompanionAutoScroll&&showLoader){
        moreBar=`<div class="output-works-more is-autoloader" data-output-works-loader></div>`;
      }else if(remaining>0){
        moreBar=`<div class="output-works-more"><div class="output-works-sentinel" data-output-works-sentinel aria-hidden="true"></div><span>已展示 ${shown.length} / ${archiveRows.length} 部作品</span><button type="button" class="button small" data-output-native-action="works-more">加载更多（+${Math.min(WORKS_PAGE_SIZE,remaining)}）</button><button type="button" class="button small" data-output-native-action="works-more-all">展开全部</button></div>`;
      }
      parts.push(`<section class="output-works-section output-works-archive" aria-label="已定稿作品"><header class="output-works-section-head"><h3>已定稿作品</h3><span class="output-works-section-count">${archiveRows.length}</span></header><ul class="output-work-list output-work-grid${worksViewMode==="list"?" is-list":""}">${shown.map(entry=>workCardMarkup(entry)).join("")}</ul>${moreBar}</section>`);
    }else{
      worksArchiveShown=0;
      worksArchiveTotal=0;
    }
    host.innerHTML=parts.join("");
    if(filterChanged)worksAutoLoader?.reset?.();
    syncWorksAutoLoader();
    bindWorkCoverImages(host);
    window.lucide?.createIcons?.({nodes:host.querySelectorAll?.("[data-lucide]")||[]});
  }
  async function loadWorks(){
    const host=root?.querySelector("[data-output-works-list]");
    if(!host||worksBusy)return;
    const id=ticket;
    worksBusy=true;renderWorksToolbarState();host.textContent="正在读取作品…";
    try{
      const data=await product().request("GET","works/library",worksTarget());
      if(!live(id))return;
      works=Array.isArray(data.works)?data.works:[];
      authoringStatus=data.authoring_status&&typeof data.authoring_status==="object"?data.authoring_status:null;
      worksLoaded=true;
      worksBusy=false;
      renderWorks();
      const dates=works.map(item=>item.candidate_at||item.head_created_at||item.created_at).filter(Boolean).sort();
      updateContentSummary({available:true,works_count:works.length,
        candidate_count:works.filter(item=>item.candidate_version).length,updated_at:dates.at(-1)});
    }catch{
      if(live(id)){worksLoaded=false;worksBusy=false;renderWorksToolbarState();host.textContent="暂时无法读取作品。请核对当前私聊角色，然后刷新。";}
    }finally{if(live(id)&&worksBusy){worksBusy=false;renderWorksToolbarState();}}
  }
  function collectSafeWorkCovers(primaryCover,fallbackUrl,coversList){
    const list=[];
    const seen=new Set();
    const pushCover=(cover,fallback="")=>{
      if(!cover||typeof cover!=="object"){
        if(fallback&&safeWorkCoverSrc(null,fallback)&&!seen.has(`url:${fallback}`)){
          seen.add(`url:${fallback}`);
          list.push({cover_url:fallback,available:true});
        }
        return;
      }
      const src=safeWorkCoverSrc(cover,fallback);
      if(!src)return;
      const dedupeKey=cover.asset_id?`id:${cover.asset_id}`:`src:${src}`;
      if(seen.has(dedupeKey))return;
      seen.add(dedupeKey);
      list.push(cover);
    };
    pushCover(primaryCover,fallbackUrl);
    if(Array.isArray(coversList)){
      for(const item of coversList)pushCover(item,item?.cover_url||"");
    }
    return list;
  }
  async function upgradeWorkDialogCover(dialog,cover,item,versionId,id,serial){
    const key=workCoverKey(cover?.asset_id);
    if(!key||cover.available===false||workCoverCache.has(key))return;
    let pending=workCoverPending.get(key);
    if(!pending){
      pending=(async()=>{
        try{
          const full=await product().request("GET","works/cover",{...worksTarget(),work_id:item.work_id,version_id:versionId,asset_id:cover.asset_id,format:"json"});
          const dataUrl=safeWorkCoverSrc({data_url:full?.data_url});
          if(!dataUrl||!live(id))return "";
          workCoverCache.set(key,dataUrl);
          if(workCoverCache.size>WORK_COVER_CACHE_MAX){
            const oldest=workCoverCache.keys().next().value;
            if(oldest!==undefined)workCoverCache.delete(oldest);
          }
          return dataUrl;
        }catch{
          return "";
        }finally{
          if(workCoverPending.get(key)===pending)workCoverPending.delete(key);
        }
      })();
      workCoverPending.set(key,pending);
    }
    const dataUrl=await pending;
    if(!dataUrl||!live(id)||serial!==workTicket||!dialog.open)return;
    const activeCover=workDialogCovers[workDialogCoverIdx]||cover;
    if(activeCover?.asset_id&&cover?.asset_id&&activeCover.asset_id!==cover.asset_id)return;
    const img=dialog.querySelector?.("[data-output-work-cover] img[data-output-work-cover-img]");
    if(img){
      img.src=dataUrl;
      const frame=img.closest?.(".output-work-cover-frame");
      if(frame?.dataset)frame.dataset.coverState="ready";
    }
  }
  function renderWorkDialogCover(dialog,cover,fallbackUrl,item,candidate,versionId,id,serial,coversList=null,activeIdx=0){
    const coverHost=dialog.querySelector?.("[data-output-work-cover]");
    if(!coverHost)return;
    const list=collectSafeWorkCovers(cover,fallbackUrl,coversList);
    workDialogCovers=list;
    const idx=Math.max(0,Math.min(list.length-1,Number.isInteger(activeIdx)?activeIdx:0));
    workDialogCoverIdx=idx;
    const active=list[idx]||null;
    const src=active?safeWorkCoverSrc(active,idx===0?fallbackUrl:(active.cover_url||"")):"";
    if(!src){
      coverHost.hidden=true;
      coverHost.innerHTML="";
      return;
    }
    const title=item.title||"未命名作品";
    const coverW=typeof active?.width==="boolean"?NaN:Number(active?.width);
    const coverH=typeof active?.height==="boolean"?NaN:Number(active?.height);
    const validDims=Number.isInteger(coverW)&&Number.isInteger(coverH)&&coverW>0&&coverH>0;
    const mimeLabel=formatMimeLabel(active?.mime_type);
    const specsDetails=validDims
      ?`<details class="output-work-cover-details"><summary>书封画面规格</summary><small class="output-work-cover-dims">画面尺寸 ${coverW} × ${coverH}${mimeLabel?` · ${esc(mimeLabel)}`:""}</small></details>`
      :"";
    const type=item.work_type?`<span class="output-work-cover-type">${esc(item.work_type)}</span>`:"";
    const thumbsMarkup=list.length>1
      ?`<div class="output-work-cover-gallery"><span class="output-work-cover-gallery-label">同版本书封（${idx+1}/${list.length}）</span><div class="output-work-cover-thumbs">${list.map((entry,thumbIdx)=>{
        const thumbSrc=safeWorkCoverSrc(entry,entry?.cover_url||"");
        if(!thumbSrc)return "";
        return `<button type="button" class="output-work-cover-thumb${thumbIdx===idx?" is-active":""}" data-output-native-action="work-cover-select" data-cover-index="${thumbIdx}" aria-pressed="${thumbIdx===idx}" title="切换查看第 ${thumbIdx+1} 张书封"><img src="${esc(thumbSrc)}" alt="${esc(title)} 第 ${thumbIdx+1} 张书封" loading="lazy" decoding="async"></button>`;
      }).join("")}</div></div>`
      :"";
    coverHost.hidden=false;
    coverHost.innerHTML=`<button type="button" class="output-work-cover-trigger" data-output-native-action="work-cover-zoom" title="点击查看高清书封原图" aria-label="点击查看高清书封原图"><figure class="output-work-cover-frame" data-cover-state="loading"><img data-output-work-cover-img src="${esc(src)}" alt="${esc(title)} 作品封面" decoding="async"><span class="output-work-cover-zoom-hint">${icon("maximize-2")}<span>查看大图</span></span></figure></button><div class="output-work-cover-caption"><div class="output-work-cover-headline"><span class="output-work-cover-badge">${candidate?"续写候选稿封面":"当前版本封面"}</span>${type}</div>${thumbsMarkup}${specsDetails}</div>`;
    bindWorkCoverImages(coverHost);
    window.lucide?.createIcons?.({nodes:coverHost.querySelectorAll?.("[data-lucide]")||[]});
    if(active?.asset_id&&active.available!==false)void upgradeWorkDialogCover(dialog,active,item,versionId,id,serial);
  }
  function openWorkCoverLightbox(){
    if(!workSelection||!workDialogCovers.length)return;
    const {item,candidate}=workSelection;
    const title=item.title||"未命名作品";
    const items=workDialogCovers.map((cover,idx)=>{
      const key=workCoverKey(cover?.asset_id);
      const cached=key?workCoverCache.get(key):"";
      const src=cached||safeWorkCoverSrc(cover,cover?.cover_url||"");
      const ext=(formatMimeLabel(cover?.mime_type)||"PNG").toLowerCase();
      return {
        _kind:"work-cover",
        _fullReady:Boolean(cached),
        image_id:`work-cover:${item.work_id}:${cover?.asset_id||idx}`,
        label:`${title} · ${candidate?"续写新稿书封":"当前定稿书封"}`,
        filename:`${title.replace(/[\\/:*?"<>|]+/g,"_")}-cover-${idx+1}.${ext}`,
        work_type:item.work_type||"作品书封",
        width:Number.isInteger(Number(cover?.width))?Number(cover.width):undefined,
        height:Number.isInteger(Number(cover?.height))?Number(cover.height):undefined,
        mime_type:cover?.mime_type||"image/png",
        thumbnail:src,
      };
    }).filter(entry=>entry.thumbnail);
    if(items.length)openLightboxList(items,Math.min(workDialogCoverIdx,items.length-1));
  }
  function applyWorkReaderFont(dialog){
    if(!dialog)return;
    if(dialog.dataset)dialog.dataset.readerFont=workReaderFont;
    const btn=dialog.querySelector?.('[data-output-native-action="work-font-toggle"]');
    if(btn){
      const isSerif=workReaderFont==="serif";
      btn.setAttribute?.("aria-pressed",String(isSerif));
      btn.classList?.toggle?.("is-active",isSerif);
      const label=btn.querySelector?.("span");
      if(label)label.textContent=isSerif?"无衬线":"衬线";
    }
  }
  function syncWorkDialogSubmeta(dialog,item,chapters,candidate){
    const host=dialog?.querySelector?.("[data-output-work-submeta]");
    if(!host||!item)return;
    const charCount=Array.isArray(chapters)&&chapters.length
      ?chapters.reduce((sum,ch)=>sum+String(ch?.text||"").replace(/\s+/g,"").length,0)
      :(Number(item.char_count)||0);
    const minutes=charCount>0?Math.max(1,Math.round(charCount/450)):0;
    const parts=[];
    if(item.work_type)parts.push(`<span class="output-reader-pill">${esc(item.work_type)}</span>`);
    const status=workStatusMeta(item);
    if(candidate)parts.push(`<span class="output-reader-pill is-candidate">${item.candidate_finished?"已写完 · 待采用":"续写草稿"}</span>`);
    else if(status.key==="writing")parts.push(`<span class="output-reader-pill is-writing">正在续写</span>`);
    if(charCount>0)parts.push(`<span>${esc(charCount.toLocaleString("zh-CN"))} 字</span>`);
    if(minutes>0)parts.push(`<span>约 ${minutes} 分钟读完</span>`);
    const updated=formatTime(candidate?(item.candidate_at||item.created_at):(item.head_created_at||item.created_at));
    if(updated&&updated!=="—")parts.push(`<span>${esc(updated)}</span>`);
    host.innerHTML=parts.join('<span class="output-reader-sep" aria-hidden="true">·</span>');
  }
  function syncWorkDialogNav(dialog,item){
    if(!dialog||!item)return;
    const list=worksNavOrder.length?worksNavOrder:works.map((w,idx)=>({item:w,index:idx}));
    const pos=list.findIndex(entry=>entry.item.work_id===item.work_id);
    const prevBtn=dialog.querySelector?.('[data-output-native-action="work-prev"]');
    const nextBtn=dialog.querySelector?.('[data-output-native-action="work-next"]');
    const progress=dialog.querySelector?.("[data-output-work-progress]");
    const prevEntry=pos>0?list[pos-1]:null;
    const nextEntry=pos>=0&&pos<list.length-1?list[pos+1]:null;
    if(prevBtn){
      prevBtn.disabled=!prevEntry;
      prevBtn.title=prevEntry?`上一篇：${prevEntry.item.title||"未命名作品"}`:"已是书架第一篇";
    }
    if(nextBtn){
      nextBtn.disabled=!nextEntry;
      nextBtn.title=nextEntry?`下一篇：${nextEntry.item.title||"未命名作品"}`:"已是书架最后一篇";
    }
    if(progress){
      progress.innerHTML=pos>=0
        ?`<span>第 ${pos+1} / ${list.length} 篇</span><small class="output-reader-kbd-hint">支持键盘 ← → 翻篇</small>`
        :"";
    }
  }
  function stepWorkPreview(delta){
    if(!workSelection?.item)return;
    const list=worksNavOrder.length?worksNavOrder:works.map((w,idx)=>({item:w,index:idx}));
    const pos=list.findIndex(entry=>entry.item.work_id===workSelection.item.work_id);
    if(pos<0)return;
    const next=list[pos+delta];
    if(!next)return;
    void previewWork(next.item,Boolean(next.item?.candidate_version));
  }
  function composeWorkMarkdown(){
    if(!workSelection?.item)return "";
    const {item,candidate}=workSelection;
    const title=item.title||"未命名作品";
    const meta=[item.work_type,candidate?"续写候选稿":"正式定稿",formatFullTime(candidate?item.candidate_at:(item.head_created_at||item.created_at))].filter(Boolean).join(" · ");
    const sections=workDialogChapters.map(ch=>{
      const head=ch.title&&ch.title!==title?`## ${ch.title}\n\n`:"";
      return `${head}${String(ch.text||"").trim()}`;
    }).filter(Boolean);
    return `# ${title}${meta?`\n\n> ${meta}`:""}\n\n${sections.join("\n\n---\n\n")}\n`;
  }
  async function copyWorkText(button){
    const markdown=composeWorkMarkdown();
    if(!markdown)return;
    let copied=false;
    try{
      if(navigator?.clipboard?.writeText){await navigator.clipboard.writeText(markdown);copied=true;}
    }catch{}
    if(!copied&&typeof document?.createElement==="function"){
      try{
        const area=document.createElement("textarea");
        area.value=markdown;
        area.style.position="fixed";area.style.opacity="0";
        document.body.appendChild(area);
        area.select?.();
        copied=Boolean(document.execCommand?.("copy"));
        area.remove();
      }catch{}
    }
    if(!button)return;
    clearTimeout(workDialogCopyTimer);
    const label=button.querySelector?.("span");
    button.classList?.add?.("is-copied");
    if(label)label.textContent=copied?"✓ 已复制全文":"复制失败";
    workDialogCopyTimer=setTimeout(()=>{
      workDialogCopyTimer=null;
      button.classList?.remove?.("is-copied");
      if(label)label.textContent="复制全文";
    },1600);
  }
  function exportWorkMarkdown(){
    const markdown=composeWorkMarkdown();
    if(!markdown||!workSelection?.item)return;
    const title=(workSelection.item.title||"未命名作品").replace(/[\\/:*?"<>|]+/g,"_");
    const suffix=workSelection.candidate?"-续写稿":"";
    const filename=`${title}${suffix}.md`;
    if(typeof Blob==="function"&&typeof URL?.createObjectURL==="function"){
      const blob=new Blob([markdown],{type:"text/markdown;charset=utf-8"});
      const url=URL.createObjectURL(blob);
      downloadDataUrl(url,filename);
      setTimeout(()=>URL.revokeObjectURL?.(url),1000);
    }else{
      downloadDataUrl(`data:text/markdown;charset=utf-8,${encodeURIComponent(markdown)}`,filename);
    }
  }
  function closeWorkDialog({restoreFocus=true}={}){
    const dialog=root?.querySelector?.("[data-output-work-dialog]");
    if(dialog?.open)dialog.close?.();
    if(typeof document!=="undefined")document.documentElement?.classList?.remove?.("has-work-dialog-open");
    clearTimeout(workDialogCopyTimer);workDialogCopyTimer=null;
    workDialogResumeOnLightboxClose=false;
    if(restoreFocus&&workDialogTrigger?.isConnected){
      workDialogTrigger.focus?.({preventScroll:true});
    }
    workDialogTrigger=null;
  }
  async function previewWork(item, candidate){
    const dialog=root?.querySelector("[data-output-work-dialog]");
    if(!dialog||!item)return;
    const id=ticket,serial=++workTicket;
    if(!dialog.open&&typeof document!=="undefined"&&document.activeElement&&!dialog.contains?.(document.activeElement)){
      workDialogTrigger=document.activeElement;
    }
    workSelection={item,candidate};
    workDialogChapters=[];
    const versionId=candidate?item.candidate_version:item.head_version;
    const body=dialog.querySelector("[data-output-work-text]");
    const actions=dialog.querySelector("[data-output-work-actions]");
    const toc=dialog.querySelector?.("[data-output-work-toc]");
    const scroller=dialog.querySelector?.("[data-output-work-scroll]");
    if(scroller)scroller.scrollTop=0;
    if(toc){toc.hidden=true;toc.innerHTML="";}
    applyWorkReaderFont(dialog);
    dialog.querySelector("[data-output-work-title]").textContent=item.title||"未命名作品";
    syncWorkDialogSubmeta(dialog,item,[],candidate);
    syncWorkDialogNav(dialog,item);
    const actionHint=candidate
      ?(item.candidate_append_only?"旧版续写片段，请等待完整候选稿。":item.candidate_finished?"这篇新稿已经写完，通读满意后即可采用并收入正式书架":"这是正在推进中的续写片段，可随时预览最新落笔进度")
      :"当前正在阅读正式定稿，可切到「最新续写稿」审阅新内容";
    actions.innerHTML=item.candidate_version?`<div class="output-work-version-tabs" role="group" aria-label="切换阅读版本"><button class="button small" type="button" data-output-native-action="work-head" aria-pressed="${!candidate}">当前定稿</button><button class="button small" type="button" data-output-native-action="work-candidate" aria-pressed="${candidate}">最新续写稿</button></div><span class="output-work-version-hint">${esc(actionHint)}</span>${candidate&&!item.candidate_append_only?'<button class="button small primary output-work-adopt-btn" type="button" data-output-native-action="work-adopt" disabled>采用为正式稿</button>':""}`:"";
    const initialCover=candidate?item.candidate_cover:item.cover;
    const initialFallback=candidate?(item.candidate_cover?.cover_url||""):(item.cover_url||"");
    const initialCovers=candidate?(initialCover?[initialCover]:[]):(Array.isArray(item.covers)?item.covers:[]);
    const initialSrc=safeWorkCoverSrc(initialCover,initialFallback);
    renderWorkDialogCover(dialog,initialCover,initialFallback,item,candidate,versionId,id,serial,initialCovers,0);
    body.innerHTML='<div class="output-work-skeleton" aria-hidden="true"><span></span><span></span><span></span><span></span></div>';
    if(!dialog.open){
      dialog.showModal();
      if(typeof document!=="undefined")document.documentElement?.classList?.add?.("has-work-dialog-open");
      if(typeof dialog.addEventListener==="function"&&!dialog._companionCloseBound){
        dialog._companionCloseBound=true;
        dialog.addEventListener("close",()=>{
          if(!workDialogResumeOnLightboxClose&&typeof document!=="undefined")document.documentElement?.classList?.remove?.("has-work-dialog-open");
        });
      }
    }
    try{
      const params={...worksTarget(),work_id:item.work_id,version_id:versionId};
      const data=await product().request("GET","works/preview",params);
      if(!live(id)||serial!==workTicket||!dialog.open)return;
      if("cover" in data||"cover_url" in data||"covers" in data){
        const nextCover=data.cover;
        const nextFallback=data.cover_url||"";
        const nextCovers=Array.isArray(data.covers)?data.covers:initialCovers;
        const nextSrc=safeWorkCoverSrc(nextCover,nextFallback);
        const initialKey=workCoverKey(initialCover?.asset_id);
        const upgradedSrc=initialKey?workCoverCache.get(initialKey):"";
        const samePrimary=(!initialSrc&&!nextSrc)||(!!initialCover?.asset_id&&nextCover?.asset_id===initialCover.asset_id&&!!nextSrc&&(nextSrc===initialSrc||(!!upgradedSrc&&nextSrc===upgradedSrc)));
        const nextSafeCount=collectSafeWorkCovers(nextCover,nextFallback,nextCovers).length;
        const sameGallery=samePrimary&&nextSafeCount===workDialogCovers.length;
        if(!sameGallery){
          renderWorkDialogCover(dialog,nextCover,nextFallback,item,candidate,versionId,id,serial,nextCovers,0);
        }
      }
      body.replaceChildren();
      const chapters=Array.isArray(data.chapters)?data.chapters:[];
      workDialogChapters=chapters;
      syncWorkDialogSubmeta(dialog,item,chapters,candidate);
      if(toc&&chapters.length>=2){
        toc.hidden=false;
        toc.innerHTML=`<span class="output-work-toc-label">章节目录</span>${chapters.map((ch,idx)=>`<button type="button" class="output-work-toc-pill" data-output-native-action="work-toc-jump" data-chapter-index="${idx}">${esc(ch.title||`第 ${idx+1} 章`)}</button>`).join("")}`;
      }
      for(let idx=0;idx<chapters.length;idx+=1){
        const chapter=chapters[idx];
        const section=document.createElement("section");
        section.id=`output-work-ch-${idx}`;
        if(chapter.title&&chapter.title!==item.title){
          const heading=document.createElement("h3");heading.textContent=chapter.title;section.append(heading);
        }
        const rawText=String(chapter.text||"");
        const paragraphs=rawText.split(/\n{2,}/).filter(part=>part.trim().length>0);
        if(paragraphs.length){
          for(const para of paragraphs){
            const p=document.createElement("p");p.textContent=para;section.append(p);
          }
        }else{
          const text=document.createElement("p");text.textContent=rawText;section.append(text);
        }
        body.append(section);
      }
      if(!chapters.length){
        body.textContent="这个版本没有正文。";
      }else{
        const endmark=document.createElement("div");
        endmark.className="output-work-endmark";
        endmark.setAttribute?.("aria-hidden","true");
        endmark.textContent="· 终 ·";
        body.append(endmark);
      }
      const adopt=actions.querySelector('[data-output-native-action="work-adopt"]');
      if(adopt&&chapters.length)adopt.disabled=false;
    }catch{
      if(live(id)&&serial===workTicket)body.textContent="这个版本暂时无法读取。";
    }
  }
  async function adoptWork(button){
    if(!workSelection?.candidate)return;
    const {item}=workSelection,id=ticket,serial=workTicket;
    const dialog=button.closest("dialog");
    if(!live(id)||serial!==workTicket||!dialog.open)return;
    button.disabled=true;
    button.textContent="正在收录…";
    try{
      await product().request("POST","works/adopt",{...worksTarget(),
        work_id:item.work_id,version_id:item.candidate_version,expected_revision:item.revision});
      if(live(id)){
        closeWorkDialog({restoreFocus:false});
        await loadWorks();
        void refreshObservability();
      }
    }catch(error){
      if(live(id)&&serial===workTicket){
        button.disabled=false;
        button.textContent="采用为正式稿";
        button.parentElement?.querySelectorAll?.('[data-adopt-alert]')?.forEach(n=>n.remove());
        const message=document.createElement("span");
        message.setAttribute("role","alert");
        message.dataset.adoptAlert="1";
        const workErrors={
          revision_conflict:"作品已经更新，请关闭窗口并刷新后再采用。",
          stale_candidate:"候选稿版本已过期，请关闭窗口并刷新后再采用。",
          work_not_found:"找不到该作品，请刷新列表核对。",
          work_version_not_found:"找不到该候选版本，请刷新后重试。",
          work_already_adopted:"该候选版本已收录为正式稿。",
          work_storage_unavailable:"作品存储暂不可用，请稍后重试。",
          work_cover_unavailable:"作品封面暂不可用，请稍后重试。",
          work_cover_too_large:"作品封面体积过大，请压缩后再试。",
          work_cover_invalid:"作品封面格式无效，请重新选择图片。",
          work_request_invalid:"作品操作参数无效，请刷新页面后重试。",
          scope_changed:"当前角色或会话已切换，请重新打开作品后再操作。",
          authorization_denied:"当前权限不允许修改此作品。",
        };
        message.textContent=workErrors[error?.code]||error?.message||"暂未确认采用。请刷新作品核对当前版本。";
        button.after(message);
      }
    }
  }
  function updateContentSummary(content){
    const available=content?.available===true;
    const worksCount=available?Number(content.works_count)||0:null;
    const candidates=available?Number(content.candidate_count)||0:null;
    const updated=available?formatTime(content.updated_at):"—";
    const fullUpdated=available?formatFullTime(content.updated_at):"";
    root?.querySelectorAll('[data-output-content-stat="works"]').forEach(node=>{node.textContent=worksCount===null?"—":String(worksCount);});
    root?.querySelectorAll('[data-output-content-stat="candidates"]').forEach(node=>{node.textContent=candidates===null?"—":String(candidates);});
    root?.querySelectorAll('[data-output-content-kpi="candidates"]').forEach(node=>{node.classList?.toggle?.("is-pending",Boolean(candidates&&candidates>0));});
    root?.querySelectorAll('[data-output-content-stat="updated"]').forEach(node=>{node.textContent=updated;if(fullUpdated)node.title=fullUpdated;});
    const body=available?`${worksCount} 部已关联作品 · ${candidates} 份续写候选稿`:"Content 作品数据暂不可用";
    const meta=available?`最近落笔 ${updated}`:"—";
    for(const selector of ["[data-output-content-preview]","[data-output-content-teaser]"])root?.querySelectorAll(selector).forEach(node=>{node.textContent=body;});
    for(const selector of ["[data-output-content-preview-count]","[data-output-content-teaser-meta]"])root?.querySelectorAll(selector).forEach(node=>{node.textContent=available?`${worksCount} 部已关联`:"—";});
    root?.querySelectorAll("[data-output-content-preview-updated]").forEach(node=>{node.textContent=meta;});
  }
  function selector(){
    const host=root?.querySelector("[data-output-native-selector]");
    if(!host)return;
    host.innerHTML=draft?`<div class="output-native-route-summary"><div><strong>文生图与改图独立路由 · 统一在「模型与连接 → 生图模型」管理</strong><span>在线模型协议、密钥、队列优先级与连通性测试集中在「模型与连接 → 生图模型」维护；此处保留总开关、NAI 联动与本地后处理。</span></div><button type="button" class="button small primary" data-go="manage" data-manage="models" data-model-tab-target="image">管理生图模型与队列 ${icon("arrow-up-right")}</button></div><label class="output-backend-enable"><input type="checkbox" data-output-native-field="enabled"${draft.enabled?" checked":""}${busy?" disabled":""}>启用内置生图后端<span class="output-status-chip${draft.enabled?" is-ready":""}">${draft.enabled?"已开启":"未开启"}</span></label>${!hostRegistered&&draft.enabled?`<div class="output-config-unavailable" role="status">当前工具目录尚未接入此图片提供方。<button type="button" class="button small" data-output-native-action="reconnect"${busy?" disabled":""}>重连生图执行器</button></div>`:""}`:`<div class="output-config-unavailable" role="status"><span>${esc(notice||"正在读取生图模型配置…")}</span>${!product()?.role()?.model_api?`<button type="button" class="output-inline-link" data-go="manage" data-manage="host">账号与会话 ${icon("arrow-up-right")}</button>`:""}</div>`;
  }
  function naiBackend(){
    const status=naiStatus||{},labels={generate:"文生图",edit:"参考图改图"};
    const service=status.call_mode==="openai"?(status.api_profile==="starbridge"?"星桥（Almoon）":"OpenAI 兼容接口"):"nai.sta1n.cn 直连";
    const reason=!naiStatus?(busy?"正在检测 NAI 插件…":"NAI 状态暂不可读，请重新检测"):!status.installed?"未安装 NAI 生图插件":!status.available?({nai_plugin_disabled:"NAI 插件已停用，请先在插件管理中启用",nai_plugin_incompatible:"NAI 插件版本不支持陪伴联动，请先更新"})[status.reason]||"NAI 尚未就绪，请检查插件的陪伴联动开关与接口配置":"已就绪";
    const format=status.prompt_format==="nai"?"NAI 英文标签":status.prompt_format==="natural"?"英文自然语言":"跟随 NAI 插件";
    const multiCharReady=Boolean(status.available&&(status.supports_multi_char===true||status.characters_supported===true));
    const multiCharChip=status.installed?`<span class="output-status-chip${multiCharReady?" is-ready":""}" data-output-nai-multi-char="${multiCharReady?"ready":"unavailable"}">${multiCharReady?"多角色分槽：已就绪（V4.5/V5 官方协议）":"多角色分槽：未就绪（仅官方协议 V4.5/V5 可用）"}</span>`:"";
    const fields=[["接入服务",service],["生图模型",status.default_model||"跟随 NAI 插件"],["画风",status.artist_slot_name||"跟随 NAI 插件当前画风"],["默认尺寸",status.default_size||"跟随 NAI 插件"],["提示词格式",format],["参考图模式",status.call_mode==="direct"?"当前接入方式不支持":({vibe:"氛围参考（不固定人物身份）",img2img:"图生图",director:"精准参考"})[status.reference_mode]||"跟随 NAI 插件"]];
    return `<section class="output-capability-card output-nai-backend" data-output-nai><header class="output-capability-heading"><h2>NAI 后端</h2><span role="status">${esc(reason)}</span><button type="button" class="output-icon-button${busy==="read"?" is-refreshing":""}" data-output-native-action="refresh" title="重新检测 NAI 插件" aria-label="重新检测 NAI 插件" aria-busy="${busy==="read"?"true":"false"}"${busy?" disabled":""}>${icon("refresh-cw")}</button></header><div class="output-endpoint-guidance"><p>模型、画师串（画风槽位）、尺寸、采样参数和默认负面提示词均沿用「NAI 生图插件」的配置；地址与密钥也由 NAI 插件管理。</p><p>人物和服装按陪伴当前角色与本次要求绘制，不套用 NAI 的固定角色模板；不叠加下方的画面风格。提示词格式跟随 NAI 的「陪伴直连提示词模式」。</p></div>${status.installed?`<dl class="output-nai-defaults">${fields.map(([label,value])=>`<div class="output-native-field"><dt>${label}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>`:""}<div class="output-nai-operations">${Object.entries(labels).map(([operation,label])=>{
      const selected=draft?.operation_routes?.[operation]?.includes("nai"),supported=status.operations?.includes(operation);
      return `<label class="output-native-check"><input type="checkbox" data-output-nai-operation="${operation}"${selected?" checked":""}${!draft||busy||(!supported&&!selected)?" disabled":""}>${label}${operation==="edit"&&status.available&&!supported?"（当前接入方式不支持）":""}</label>`;
    }).join("")}${multiCharChip}</div>${draft?actions():""}</section>`;
  }
  function routeDisplayName(ref){
    if(ref==="nai")return "NAI 生图插件";
    if(ref==="comfyui")return "ComfyUI";
    if(ref==="sd_webui")return "SD WebUI";
    if(ref?.startsWith?.("online:")){
      const ep=(draft?.endpoints||[]).find(item=>item.id===ref.slice(7));
      return ep?endpointLabel(ep):"已删除模型";
    }
    return String(ref||"");
  }
  function queue(){
    if(!draft)return `<div class="output-config-unavailable" role="status"><span>${esc(notice||"正在读取生图后端…")}</span><button type="button" class="button small" data-output-native-action="refresh">重新读取</button></div>`;
    const endpoints=Array.isArray(draft.endpoints)?draft.endpoints:[];
    const genRoutes=(draft.operation_routes?.generate||[]).map(routeDisplayName);
    const editRoutes=(draft.operation_routes?.edit||[]).map(routeDisplayName);
    const items=endpoints.map(item=>{
      const keyBadge=item.api_key_set?(item.api_key_hint?`密钥已保存 · ${item.api_key_hint}`:"密钥已保存"):"未设置密钥";
      const platform=PLATFORMS[item.platform]||item.platform||"自动识别";
      return `<li class="output-backend-overview-item"><div class="output-backend-overview-copy"><strong>${esc(endpointLabel(item))}</strong><span>${esc(platform)}${item.model?` · ${esc(item.model)}`:""} · ${esc(keyBadge)}</span></div><span class="output-status-chip${item.enabled&&draft.enabled?" is-ready":""}">${!draft.enabled?"总开关未开":item.enabled?"已启用":"已停用"}</span></li>`;
    }).join("");
    return `<section class="output-capability-queue output-backend-overview" data-output-backend-overview><header class="output-capability-heading"><div><h2>在线图片模型总览</h2><span>共 ${endpoints.length} 个在线端点 · 统一在「模型与连接 → 生图模型」编辑</span></div><div class="output-backend-overview-actions"><button type="button" class="button small" data-output-native-action="refresh"${busy?" disabled":""}>重新读取</button><button type="button" class="button small primary" data-go="manage" data-manage="models" data-model-tab-target="image">前往「模型与连接 → 生图模型」${icon("arrow-up-right")}</button></div></header>
      <div class="output-endpoint-guidance"><p>为避免双入口配置冲突，在线模型的协议选择、API 地址、脱敏密钥、队列顺序与「生成测试图」已统一收口到「模型与连接 → 生图模型」。</p></div>
      <dl class="output-backend-route-facts"><div><dt>文生图队列</dt><dd>${esc(genRoutes.length?genRoutes.join(" → "):"尚未加入模型")}</dd></div><div><dt>改图队列</dt><dd>${esc(editRoutes.length?editRoutes.join(" → "):"尚未加入模型")}</dd></div></dl>
      ${items?`<ul class="output-backend-overview-list">${items}</ul>`:'<div class="output-endpoint-empty">尚未添加在线生图模型，点击上方按钮前往「模型与连接 → 生图模型」添加并测试。</div>'}
      ${dirty()?actions():""}</section>`;
  }
  function upscale(){
    if(!draft)return "";
    const item=draft.postprocess||{mode:"off",target_long_edge:2048,timeout_seconds:60,executable:"",models_dir:"",model:"realesrgan-x4plus"};
    return `<section class="output-capability-card output-local-upscale"><header><h2>可选本地放大</h2></header><p class="output-native-help">默认关闭，仅用于文生图。普通改图与蒙版改图保持原图；失败、超时或超出投递预算时保留原图。</p><div class="output-local-grid"><label class="output-native-field"><span>放大方式</span><select data-output-native-field="postprocess.mode"${busy?" disabled":""}>${options({off:"关闭",lanczos:"Lanczos 普通放大（非 AI）",ncnn:"Real-ESRGAN ncnn AI 超分"},item.mode)}</select></label>${field("目标长边（像素）","postprocess.target_long_edge",item.target_long_edge,"number",'min="1" max="4096" step="1"',"默认 2048，最大 4096；只放大，不缩小原图。")}${field("AI 等待秒数","postprocess.timeout_seconds",item.timeout_seconds,"number",'min="1" max="300" step="1"')}</div><p class="output-native-help">AI 模式需管理员手动安装 Real-ESRGAN-ncnn-vulkan CLI 及模型，不自动下载。需要可用的 Vulkan GPU；资源不可用时保留原图。</p><div class="output-local-paths">${field("CLI 可执行文件绝对路径","postprocess.executable",item.executable,"text")}${field("模型目录绝对路径","postprocess.models_dir",item.models_dir,"text")}</div><label class="output-native-field"><span>AI 模型</span><select data-output-native-field="postprocess.model"${busy?" disabled":""}>${options({"realesrgan-x4plus":"Real-ESRGAN x4plus（通用）","realesrgan-x4plus-anime":"Real-ESRGAN x4plus anime（插画）"},item.model)}</select></label>${actions()}</section>`;
  }
  function findNaiWeights(text){
    if(typeof text!=="string"||!text.includes("::"))return [];
    const found=[],re=/(?:^|[^\w])(-?\d+(?:\.\d+)?::(?:(?!::)[^\r\n])+::)/g;
    let m;
    while((m=re.exec(text))!==null){
      const sample=m[1].trim();
      if(sample&&!found.includes(sample)){found.push(sample.slice(0,90));if(found.length>=4)break;}
    }
    return found;
  }
  function comfyuiAppendWarnings(raw){
    let workflows=raw;
    if(typeof workflows==="string"){try{workflows=JSON.parse(workflows);}catch{return [];}}
    if(!workflows||typeof workflows!=="object")return [];
    const entries=(workflows.workflow&&workflows.mapping)?[["default",workflows]]:Object.entries(workflows);
    const out=[];
    for(const [op,cfg] of entries){
      if(!cfg||typeof cfg!=="object")continue;
      const graph=cfg.workflow,fields=cfg.mapping?.fields;
      if(!graph||typeof graph!=="object"||!fields||typeof fields!=="object")continue;
      for(const [slot,spec] of Object.entries(fields)){
        if(!spec||spec.kind!=="prompt"||spec.mode!=="append"||String(slot).startsWith("negative_prompt"))continue;
        const text=graph?.[String(spec.node_id)]?.inputs?.[String(spec.input_name)];
        if(typeof text!=="string"||!text.trim())continue;
        const trimmed=text.trim(),preview=trimmed.length>90?trimmed.slice(0,90)+"…":trimmed;
        const nai=findNaiWeights(trimmed);
        out.push(`工作流快照 ${op}.${slot}（节点 ${spec.node_id}.${spec.input_name}）为 append 模式且含 ${trimmed.length} 字内嵌文本（清理本地 JSON 文件不会同步更新此快照）：「${preview}」${nai.length?`；且含 NAI 权重语法（${nai.slice(0,2).join(", ")}）`:""}`);
      }
    }
    return out;
  }
  function activeHasNonNaiBackend(){
    if(!draft)return false;
    const routes=[...(draft.operation_routes?.generate||[]),...(draft.operation_routes?.edit||[])];
    if(routes.length)return routes.some(r=>r&&r!=="nai");
    if(draft.backend&&draft.backend!=="nai")return Boolean(draft.comfyui?.base_url||draft.sd_webui?.base_url||draft.endpoints?.some(e=>e?.enabled));
    return false;
  }
  function liveNaiWeightPreviewWarnings(){
    if(!activeHasNonNaiBackend()||!root?.querySelector)return [];
    const out=[];
    for(const [field,label] of [["style_prompt","补充风格提示词 (style_prompt)"],["text2img_fixed_prompt","文生图固定提示词 (text2img_fixed_prompt)"]]){
      const node=root.querySelector(`[data-wb-field="${field}"]`);
      const samples=findNaiWeights(node?.value||"");
      if(samples.length)out.push(`角色配置「${label}」检测到 NovelAI 权重语法（${samples.slice(0,3).join(", ")}），但当前路由包含非 NAI 后端；发送时会被原样拼接并影响画面。`);
    }
    return out;
  }
  function comfyuiIdleUnloadError(raw){
    if(raw===undefined||raw===null||raw===""||raw===0)return "";
    const n=typeof raw==="number"?raw:Number(raw);
    if(!Number.isInteger(n)||(n!==0&&(n<60||n>3600)))return "仅支持 0（关闭）或 60–3600 之间的整数秒。";
    return "";
  }
  function comfyuiSlotWarnings(raw){
    let workflows=raw;
    if(typeof workflows==="string"){try{workflows=JSON.parse(workflows);}catch{return [];}}
    if(!workflows||typeof workflows!=="object"||Array.isArray(workflows))return [];
    const out=[];
    for(const op of ["generate","edit","mask_edit"]){
      const cfg=workflows[op];
      if(!cfg||typeof cfg!=="object"||Array.isArray(cfg))continue;
      const graph=cfg.workflow&&typeof cfg.workflow==="object"?cfg.workflow:null;
      if(!graph||!Object.keys(graph).length)continue;
      const fields=cfg.mapping?.fields&&typeof cfg.mapping.fields==="object"?Object.values(cfg.mapping.fields):[];
      const nodes=Object.values(graph).filter(v=>v&&typeof v==="object");
      const hasImage=nodes.some(n=>["LoadImage","ETN_LoadImageBase64"].includes(n.class_type))||fields.some(f=>f?.kind==="image");
      const hasMask=nodes.some(n=>n.class_type==="ETN_LoadMaskBase64")||fields.some(f=>f?.kind==="mask");
      if(op==="generate"&&(hasImage||hasMask))out.push("generate（文生图槽位）检测到图片或蒙版输入节点，与文生图互斥：带参考图的编辑工作流请放到 edit 或 mask_edit 槽位。");
      if(op==="edit"&&!hasImage)out.push("edit（普通改图槽位）未检测到图片输入节点（LoadImage / ETN_LoadImageBase64）：纯文生图工作流请放到 generate 槽位。");
      if(op==="edit"&&hasMask)out.push("edit（普通改图槽位）检测到蒙版节点（ETN_LoadMaskBase64）：蒙版局部改图请放到 mask_edit 槽位。");
      if(op==="mask_edit"&&(!hasImage||!hasMask))out.push("mask_edit（蒙版局部改图槽位）需同时包含 1 个图片输入与 1 个 ETN_LoadMaskBase64 蒙版输入。");
    }
    return out;
  }
  function local(){
    if(!draft)return "";
    return `<section class="output-capability-card"><header><h2>本地与工具后端</h2></header>${["comfyui","sd_webui"].map(name=>{
      const item=draft[name]||{};
      const urlPlaceholder=name==="comfyui"?"http://127.0.0.1:8188":"http://127.0.0.1:7860";
      const appendWarnings=name==="comfyui"?comfyuiAppendWarnings(item.workflows):[];
      const slotWarnings=name==="comfyui"?comfyuiSlotWarnings(item.workflows):[];
      const idleErr=name==="comfyui"?comfyuiIdleUnloadError(item.idle_unload_seconds):"";
      const idleField=name==="comfyui"?`<label class="output-native-field"><span>ComfyUI 空闲自动释放显存等待秒数</span><input type="number" data-output-native-field="comfyui.idle_unload_seconds" value="${esc(item.idle_unload_seconds??0)}" min="0" max="3600" step="1" placeholder="0（关闭）"${busy?" disabled":""}><small class="output-native-help">0 为关闭（默认）；开启填 60–3600 秒。出图完成后空闲满该时长且队列为空，通过官方 POST /free 温和释放显存，不中断队列、不杀进程。</small>${idleErr?`<small class="output-field-error" data-output-idle-unload-error role="alert">${esc(idleErr)}</small>`:""}</label>`:"";
      const slotGuide=name==="comfyui"?`<div class="output-comfyui-slot-guide" data-output-comfyui-slot-guide><strong>文生图槽位（generate）与改图槽位（edit / mask_edit）互斥提醒</strong><span>generate 仅放纯文生图 API 格式工作流（不可含 LoadImage / ETN_LoadImageBase64）；edit 仅放带参考图输入的普通改图工作流；mask_edit 需同时含底图与 ETN_LoadMaskBase64 蒙版节点。请勿将带参考图的编辑工作流导入 generate 槽位。</span></div>`:"";
      return `<section class="output-local-editor"><header><h3>${BACKENDS[name]}</h3></header>${field("API 地址",name+".base_url",item.base_url||"","url",`placeholder="${urlPlaceholder}"`)}<div class="output-local-grid">${keyField(name,item)}${field("等待秒数",name+".timeout_seconds",item.timeout_seconds||300,"number",'min="1" max="1800"',"范围 1–1800 秒")}</div>${idleField}${slotGuide}<label class="output-native-field"><span>${name==="comfyui"?"文生图、普通改图与蒙版局部改图工作流（JSON）":"通用参数（JSON）"}</span><textarea rows="3" spellcheck="false" data-output-native-field="${name}.${name==="comfyui"?"workflows":"parameters"}"${busy?" disabled":""}>${esc(typeof item[name==="comfyui"?"workflows":"parameters"]==="string"?item[name==="comfyui"?"workflows":"parameters"]:JSON.stringify(item[name==="comfyui"?"workflows":"parameters"]||{},null,2))}</textarea>${name==="sd_webui"?'<small class="output-native-help">通用参数可在这里维护；文生图和改图的专属参数可在模型页分别覆盖。</small>':""}</label>${slotWarnings.length?`<div class="output-comfyui-slot-warn" data-output-comfyui-slot-warnings role="status">${slotWarnings.map(w=>`<div>${esc(w)}</div>`).join("")}</div>`:""}${appendWarnings.length?`<div class="output-config-unavailable" data-output-comfyui-append-warnings role="status">${appendWarnings.map(w=>`<div>${esc(w)}</div>`).join("")}</div>`:""}</section>`;
    }).join("")}${actions()}</section>`;
  }
  function captureStages(item){
    const rows=[["工具生成的画面描述",item.model_prompt||""]];
    if(item.negative_prompt)rows.push(["排除要求",item.negative_prompt]);
    for(const [index,sub] of (item.submissions||[]).entries())rows.push([`第 ${index+1} 次提交 · ${sub.backend} · ${sub.boundary||""}`,sub.prompts]);
    return rows;
  }
  function captureWarnings(item){
    const messages=[];
    const collect=list=>{if(!Array.isArray(list))return;for(const w of list){const msg=typeof w==="string"?w:w?.message;if(msg&&!messages.includes(msg))messages.push(msg);}};
    collect(item?.warnings);
    for(const sub of (item?.submissions||[]))collect(sub?.warnings);
    return messages;
  }
  const NAI_PREVIEW_MAX_CHARS=6,NAI_PREVIEW_TIP_MAX=140,NAI_PREVIEW_LEGEND_MAX=96;
  function clampUnitCoord(value){
    if(typeof value==="boolean"||value===""||value==null)return 0.5;
    const num=Number(value);
    return Number.isFinite(num)?Math.min(1,Math.max(0,num)):0.5;
  }
  function truncatePreviewText(text,limit){
    const clean=String(text||"").replace(/\s+/g," ").trim();
    return clean.length>limit?clean.slice(0,limit-1)+"…":clean;
  }
  function captureCharacters(item){
    if(!item||typeof item!=="object")return [];
    const candidates=[];
    if(Array.isArray(item.submissions)){
      for(let i=item.submissions.length-1;i>=0;i--){
        const sub=item.submissions[i];
        candidates.push(sub?.prompts?.characters,sub?.request?.characters,sub?.parameters?.characters,sub?.characters);
      }
    }
    candidates.push(item.characters,item.request?.characters,item.parameters?.characters);
    const raw=candidates.find(list=>Array.isArray(list)&&list.length>0);
    if(!raw)return [];
    const slots=[];
    for(const entry of raw){
      if(!entry||typeof entry!=="object"||Array.isArray(entry))continue;
      const center=Array.isArray(entry.centers)?entry.centers[0]:entry.center;
      const caption=(typeof entry.prompt==="string"&&entry.prompt.trim())
        ||(typeof entry.char_caption==="string"&&entry.char_caption.trim())
        ||(typeof entry.caption==="string"&&entry.caption.trim())||"";
      slots.push({index:slots.length+1,x:clampUnitCoord(entry.x??center?.x),y:clampUnitCoord(entry.y??center?.y),caption});
      if(slots.length>=NAI_PREVIEW_MAX_CHARS)break;
    }
    return slots;
  }
  function renderNaiCharacterStage(item){
    const chars=captureCharacters(item);
    if(!chars.length)return "";
    const pins=chars.map(c=>{
      const xPct=String(Number((c.x*100).toFixed(2))),yPct=String(Number((c.y*100).toFixed(2)));
      const xStr=c.x.toFixed(2),yStr=c.y.toFixed(2);
      const tip=truncatePreviewText(c.caption,NAI_PREVIEW_TIP_MAX)||"未填写角色描述";
      const title=`角色 #${c.index} (${xStr}, ${yStr})：${tip}`;
      const edge=`${c.x<=0.24?" is-left":c.x>=0.76?" is-right":""}${c.y<=0.26?" is-top":""}`;
      return `<span class="output-nai-stage-pin${edge}" tabindex="0" data-nai-char-index="${c.index}" data-nai-char-x="${xStr}" data-nai-char-y="${yStr}" style="left:${xPct}%;top:${yPct}%" title="${esc(title)}" aria-label="${esc(title)}"><span class="output-nai-stage-dot" aria-hidden="true">${c.index}</span><span class="output-nai-stage-tip" role="tooltip"><strong>#${c.index} (${xStr}, ${yStr})</strong><span>${esc(tip)}</span></span></span>`;
    }).join("");
    const legend=chars.map(c=>{
      const summary=truncatePreviewText(c.caption,NAI_PREVIEW_LEGEND_MAX)||"未填写角色描述";
      return `<li><span class="output-nai-stage-badge" aria-hidden="true">${c.index}</span><span class="output-nai-stage-coord">(${c.x.toFixed(2)}, ${c.y.toFixed(2)})</span><span class="output-nai-stage-caption">${esc(summary)}</span></li>`;
    }).join("");
    return `<section class="output-nai-stage-card" data-output-nai-character-stage aria-label="NAI 多角色 5×5 站位微预览"><header class="output-nai-stage-head"><strong>多角色站位微预览（5×5）</strong><span>${chars.length} 位角色 · 悬停或聚焦编号查看描述</span></header><div class="output-nai-stage-body"><div class="output-nai-stage-canvas" role="group" aria-label="5×5 归一化构图画布"><svg class="output-nai-stage-grid" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true" focusable="false"><path d="M20 0V100M40 0V100M60 0V100M80 0V100M0 20H100M0 40H100M0 60H100M0 80H100"/></svg>${pins}</div><ol class="output-nai-stage-legend">${legend}</ol></div></section>`;
  }
  function readWbFieldValue(name,fallback=""){
    const checked=root?.querySelector?.(`[data-wb-field="${name}"]:checked`);
    if(checked)return checked.type==="checkbox"?true:checked.value;
    const node=root?.querySelector?.(`[data-wb-field="${name}"]`);
    if(!node)return fallback;
    if(node.type==="checkbox")return Boolean(node.checked);
    return node.value??fallback;
  }
  function activeUsesNaiPrimary(){
    const gen=draft?.operation_routes?.generate||[];
    if(gen.length)return gen[0]==="nai";
    return draft?.backend==="nai";
  }
  function renderLivePromptPreview(){
    const scenario=promptPreviewScenario||"text2img";
    const tabs=[["text2img","文生图"],["selfie","自拍"],["edit","改图"],["scene_only","纯风景"]];
    const fmt=String(readWbFieldValue("prompt_format","traditional")||"traditional");
    const style=String(readWbFieldValue("style","realistic")||"realistic");
    const stylePrompt=String(readWbFieldValue("style_prompt","")||"").trim();
    const applyToNai=Boolean(readWbFieldValue("apply_style_prompt_to_nai",false));
    const fixedMode=String(readWbFieldValue("fixed_prompt_mode","prepend")||"prepend");
    const onlyChar=Boolean(readWbFieldValue("apply_fixed_prompt_only_for_character",true));
    const negMode=String(readWbFieldValue("negative_mode","safe_default")||"safe_default");
    const negCustom=String(readWbFieldValue("negative_prompt","")||"").trim();
    const kind=scenario==="edit"?"edit":scenario==="selfie"?"selfie":"text2img";
    const fixedRaw=String(readWbFieldValue(`${kind}_fixed_prompt`,"")||"").trim();
    const fixedNeg=String(readWbFieldValue(`${kind}_negative_prompt`,"")||"").trim();
    const samples={
      text2img:"sitting by a sunlit cafe window with iced latte",
      selfie:"selfie, smiling gently near warm desk lamp",
      edit:"change jacket color to cream beige",
      scene_only:"raindrops on a quiet bookstore window at dusk",
    };
    const isNai=activeUsesNaiPrimary();
    const isEdit=scenario==="edit",isSceneOnly=scenario==="scene_only";
    const applied=[],skipped=[];
    const blocks=[];
    const injectFixed=(!isSceneOnly&&!isEdit)||!onlyChar;
    if(injectFixed&&fixedRaw){
      if(fixedMode==="guide")skipped.push("第 2 层固定词（当前为「工具引导」模式，由模型按镜头按需选用）");
      else{blocks.push(fixedRaw);applied.push("第 2 层 · 角色/镜头固定词");}
    }else if(fixedRaw){
      skipped.push(isSceneOnly?"第 2 层固定词（纯风景已自动跳过角色固定词）":"第 2 层固定词（改图保真已自动跳过）");
    }
    if(isEdit){
      skipped.push("第 1 层全局风格（改图保真保持原图画风）");
    }else if(isNai&&!applyToNai){
      if(stylePrompt)skipped.push("第 1 层自定义风格（NAI 默认沿用插件画师串；开启「NAI 路线也叠加自定义风格词」可启用）");
      else skipped.push("第 1 层画风（NAI 沿用插件画风槽位）");
    }else{
      const baseStyle={realistic:"photorealistic",anime:"anime illustration",custom:""}[style]||"";
      if(baseStyle)blocks.push(baseStyle);
      if(stylePrompt)blocks.push(stylePrompt);
      if(baseStyle||stylePrompt)applied.push(isNai?"第 1 层 · 全局自定义风格（已叠加至 NAI）":"第 1 层 · 全局画面风格");
    }
    blocks.push(samples[scenario]||samples.text2img);
    applied.push("第 3 层 · 当轮画面描述与场景预设");
    const delim=fmt==="natural"?"\n":", ";
    const finalPos=blocks.filter(Boolean).join(delim);
    const finalNeg=negMode==="replace"?negCustom:negMode==="merge"?[fixedNeg,negCustom].filter(Boolean).join(delim):fixedNeg;
    return `<section class="output-live-preview" data-output-prompt-previewer aria-label="最终生图提示词实时预览">
      <header class="output-live-preview-head"><div><strong>三层提示词实时预览</strong><span>所见即所得：查看各场景下哪些自定义词已生效、哪些被路由或模式跳过</span></div><div class="output-live-preview-tabs" role="tablist" aria-label="预览场景">${tabs.map(([id,label])=>`<button type="button" role="tab" class="button small${scenario===id?" primary":""}" data-output-native-action="preview-scenario" data-preview-scenario="${id}" aria-selected="${scenario===id}">${label}</button>`).join("")}</div></header>
      <div class="output-live-preview-badges">${applied.map(item=>`<span class="output-status-chip is-ready">已生效 · ${esc(item)}</span>`).join("")}${skipped.map(item=>`<span class="output-status-chip">已跳过 · ${esc(item)}</span>`).join("")}</div>
      <div class="output-live-preview-box"><div><small>正面提示词预览</small><pre data-output-preview-positive>${esc(finalPos||"（空）")}</pre></div><div><small>负面提示词预览</small><pre data-output-preview-negative>${esc(finalNeg||"（沿用后端默认）")}</pre></div></div>
    </section>`;
  }
  function renderPromptCaptures(){
    const host=root?.querySelector("#outputPromptCaptureWorkspace");if(!host)return;
    const items=promptCaptures?.items||[];
    const sections=promptCaptureDetail?captureStages(promptCaptureDetail):[];
    const detailWarnings=promptCaptureDetail?captureWarnings(promptCaptureDetail):[];
    const previewWarnings=liveNaiWeightPreviewWarnings();
    host.innerHTML=`<header><h2>完整提示词对照</h2><button class="button small" type="button" data-output-native-action="capture-refresh"${promptCaptureBusy?" disabled":""}>刷新记录</button></header>
      <p class="output-native-help">开启后仅记录当前角色后续生图请求的完整提示词，保留最近 ${promptCaptures?.retention||40} 份。记录会脱敏且不保存图片载荷；提示词可能包含个人内容，请按需开启。</p>
      ${renderLivePromptPreview()}
      ${previewWarnings.length?`<div class="output-config-unavailable" data-output-nai-weight-preview-warnings role="status">${previewWarnings.map(w=>`<div>${esc(w)}</div>`).join("")}</div>`:""}
      <div class="output-native-actions"><button class="button small${promptCaptures?.enabled?"":" primary"}" type="button" data-output-native-action="capture-toggle"${promptCaptureBusy||!promptCaptures?" disabled":""}>${promptCaptures?.enabled?"关闭抓取":"开启抓取"}</button>${items.length?'<button class="button small" type="button" data-output-native-action="capture-clear"'+(promptCaptureBusy?' disabled':'')+'>清空当前角色记录</button>':''}<span>${promptCaptures?promptCaptures.enabled?"抓取已开启":"抓取已关闭":"正在读取抓取状态"}</span><span role="status">${esc(promptCaptureError||promptCaptureNotice)}</span></div>
      <div class="output-capture-list">${items.map(item=>`<button class="button small" type="button" data-output-native-action="capture-open" data-capture-id="${esc(item.id)}" aria-pressed="${promptCaptureDetail?.id===item.id}"${promptCaptureBusy?" disabled":""}>${esc(formatClock(new Date(item.captured_at)))} · ${esc(item.backend||item.operation||"生图")} · ${item.submissions||0} 次提交${item.warning_count?` · ${item.warning_count} 条诊断提示`:""}</button>`).join("")||'<p class="output-native-help">还没有记录。开启抓取后执行一次生图，再刷新记录。</p>'}</div>
      ${promptCaptureDetail?`${detailWarnings.length?`<div class="output-config-unavailable" data-output-capture-warnings role="status">${detailWarnings.map(w=>`<div>${esc(w)}</div>`).join("")}</div>`:""}<div class="output-native-actions"><button class="button small" type="button" data-output-native-action="capture-copy">复制完整对照</button><button class="button small" type="button" data-output-native-action="capture-download">下载 JSON</button></div>${renderNaiCharacterStage(promptCaptureDetail)}${sections.map(([label,value],index)=>`<details class="output-capture-section"${index===sections.length-1?" open":""}><summary>${esc(label)}</summary><textarea readonly rows="8" spellcheck="false" aria-label="${esc(label)}">${esc(typeof value==="string"?value:JSON.stringify(value,null,2))}</textarea></details>`).join("")}`:""}`;
  }
  async function loadPromptCaptures(){
    if(promptCaptureBusy||!product()?.role()?.model_api)return;
    const id=ticket,seq=++promptCaptureSeq;promptCaptureBusy=true;promptCaptureError="";renderPromptCaptures();
    try{const data=await product().request("GET",promptCaptureEndpoint());if(!live(id)||seq!==promptCaptureSeq)return;promptCaptures=data;if(promptCaptureDetail&&!data.items?.some(item=>item.id===promptCaptureDetail.id))promptCaptureDetail=null;}
    catch{if(live(id)&&seq===promptCaptureSeq)promptCaptureError="抓取入口不可用，请检查插件版本并刷新。";}
    finally{if(live(id)&&seq===promptCaptureSeq){promptCaptureBusy=false;renderPromptCaptures();}}
  }
  async function togglePromptCapture(){
    if(promptCaptureBusy||!promptCaptures)return;
    const id=ticket,seq=++promptCaptureSeq;promptCaptureBusy=true;promptCaptureError="";renderPromptCaptures();
    try{const data=await product().request("POST",promptCaptureEndpoint()+"/settings",{enabled:!promptCaptures.enabled});if(!live(id)||seq!==promptCaptureSeq)return;promptCaptures={...promptCaptures,...data};promptCaptureNotice=data.enabled?"已开启；后续生图会记录完整提示词":"已关闭；已有记录仍可查看";}
    catch{if(live(id)&&seq===promptCaptureSeq)promptCaptureError="抓取开关未保存，请刷新核对。";}
    finally{if(live(id)&&seq===promptCaptureSeq){promptCaptureBusy=false;renderPromptCaptures();}}
  }
  async function openPromptCapture(identifier){
    if(promptCaptureBusy)return;
    const id=ticket,seq=++promptCaptureSeq;promptCaptureBusy=true;promptCaptureError="";promptCaptureDetail=null;renderPromptCaptures();
    try{const data=await product().request("POST",promptCaptureEndpoint()+"/detail",{id:identifier});if(live(id)&&seq===promptCaptureSeq)promptCaptureDetail=data;}
    catch{if(live(id)&&seq===promptCaptureSeq)promptCaptureError="记录已过期或不属于当前角色，请刷新。";}
    finally{if(live(id)&&seq===promptCaptureSeq){promptCaptureBusy=false;renderPromptCaptures();}}
  }
  async function clearPromptCaptures(){
    if(promptCaptureBusy)return;
    const id=ticket;
    const confirmed=await window.CompanionConfirm?.({
      title:"清空提示词记录",
      message:"清空当前角色的所有提示词记录？此操作不可撤销。",
      confirmText:"清空记录",
      cancelText:"取消",
      danger:true,
    });
    if(!live(id)||promptCaptureBusy)return;
    if(confirmed==null){promptCaptureError="当前页面无法弹出确认框，未执行清空。";renderPromptCaptures();return;}
    if(confirmed!==true)return;
    const seq=++promptCaptureSeq;promptCaptureBusy=true;promptCaptureError="";renderPromptCaptures();
    try{await product().request("POST",promptCaptureEndpoint()+"/clear",{});if(!live(id)||seq!==promptCaptureSeq)return;promptCaptureDetail=null;promptCaptureNotice="当前角色的抓取记录已清空";promptCaptures=await product().request("GET",promptCaptureEndpoint());}
    catch{if(live(id)&&seq===promptCaptureSeq)promptCaptureError="记录未清除，请刷新核对。";}
    finally{if(live(id)&&seq===promptCaptureSeq){promptCaptureBusy=false;renderPromptCaptures();}}
  }
  async function copyPromptCapture(){
    if(!promptCaptureDetail)return;
    const text=captureStages(promptCaptureDetail).map(([label,value])=>label+"\n"+(typeof value==="string"?value:JSON.stringify(value,null,2))).join("\n\n");
    try{await navigator.clipboard.writeText(text);promptCaptureNotice="已复制完整对照";}catch{promptCaptureNotice="无法访问剪贴板，可下载 JSON";}
    renderPromptCaptures();
  }
  function downloadPromptCapture(){
    if(!promptCaptureDetail)return;
    const blob=new Blob([JSON.stringify(promptCaptureDetail,null,2)],{type:"application/json;charset=utf-8"}),url=URL.createObjectURL(blob),link=document.createElement("a");
    link.href=url;link.download=`image-prompt-${promptCaptureDetail.id}.json`;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  function render(){
    if(!root?.isConnected)return;
    selector();
    const naiHost=root.querySelector("#outputNaiWorkspace"),queueHost=root.querySelector("#outputBackendWorkspace"),localHost=root.querySelector("#outputLocalWorkspace");
    if(naiHost){
      naiHost.hidden=naiStatus?.installed===false;
      naiHost.innerHTML=naiHost.hidden?"":naiBackend();
    }
    if(queueHost)queueHost.innerHTML=queue();
    if(localHost)localHost.innerHTML=upscale()+local();
    renderPromptCaptures();
    root.querySelectorAll("[data-output-native-notice]").forEach(host=>{
      host.textContent=notice;
      host.hidden=!notice;
      host.classList.toggle("is-error",bad);
      host.classList.toggle("is-neutral",!bad&&noticeTone==="neutral");
      if(host.dataset)host.dataset.tone=bad?"error":noticeTone;
    });
    renderScenePresets();
    renderAlbum();
    renderObservation();
    window.lucide?.createIcons?.({attrs:{"aria-hidden":"true"}});
  }
  async function refreshObservability(manual=false){
    if(observationBusy)return;
    const id=ticket,seq=++observationSeq;
    observationBusy=true;observationError="";renderObservation();
    try{
      const data=await product().request("GET",observationEndpoint());
      if(!live(id)||seq!==observationSeq)return;
      observation=data?.images||{total:0,items:[]};
      updateContentSummary(data?.content||null);
      if(manual)observationRefreshedAt=formatClock();
    }catch(error){
      if(!live(id)||seq!==observationSeq)return;
      observation=null;observationError=ERRORS[error.code]||ERRORS[error.message]||"观测记录暂不可读";
      updateContentSummary(null);
    }finally{
      if(live(id)&&seq===observationSeq){observationBusy=false;renderObservation();window.lucide?.createIcons?.({attrs:{"aria-hidden":"true"}});}
    }
  }
  async function refresh(){
    if(busy)return;
    const id=ticket;busy="read";notice="";noticeTone="info";naiStatus=null;render();
    try{
      if(!product()?.role()?.model_api){
        base=draft=null;revision="";hostRegistered=false;naiStatus=null;bad=false;noticeTone="info";
        notice="请先在「账号与会话」配置账号并绑定人格，再选择当前角色的生图后端。";
        const data=await product().request("GET","integration/manifest");
        if(live(id))naiStatus=data?.nai||null;
        return;
      }
      const data=await product().request("GET",endpoint());
      if(!live(id))return;
      if(!data?.settings||typeof data.revision!=="string")throw Error("返回的生图后端配置不完整");
      base=clone(data.settings);draft=clone(data.settings);revision=data.revision;hostRegistered=data.host_registered===true;bad=false;noticeTone="info";
      naiStatus=data.nai||null;
      if(!expanded.size&&draft.endpoints[0])expanded.add(draft.endpoints[0].id);
      void refreshReviewModels(id);
    }catch(error){if(live(id)){bad=true;noticeTone="error";notice=!product()?.role()?.model_api?"NAI 状态暂不可读；请重新检测，或先在「账号与会话」完成账号与人格配置。":ERRORS[error.code]||ERRORS[error.message]||error.message||"生图后端暂不可读";}}
    finally{if(live(id)){busy="";render();}}
  }
  async function save(){
    if(busy||!dirty())return;
    const idleErr=comfyuiIdleUnloadError(draft?.comfyui?.idle_unload_seconds);
    if(idleErr){bad=true;noticeTone="error";notice="ComfyUI 空闲自动释放显存等待秒数"+idleErr;render();return;}
    const id=ticket;busy="save";notice="";noticeTone="info";render();
    try{
      const changes=clone(draft);
      if(changes.comfyui&&Object.hasOwn(changes.comfyui,"idle_unload_seconds")&&(changes.comfyui.idle_unload_seconds===""||changes.comfyui.idle_unload_seconds===null)){
        changes.comfyui.idle_unload_seconds=0;
      }
      const data=await product().request("POST",endpoint()+"/save",{revision,changes});
      if(!live(id))return;
      base=clone(data.settings);draft=clone(data.settings);revision=data.revision;hostRegistered=data.host_registered===true;bad=false;noticeTone="info";
      naiStatus=data.nai||null;
      notice="生图后端已保存";
      product().emitConfigChanged?.({source:"output",domain:"image"});
    }catch(error){if(live(id)){bad=true;noticeTone="error";notice=ERRORS[error.code]||ERRORS[error.message]||"保存结果尚未确认，请重新读取核对。";}}
    finally{if(live(id)){busy="";render();}}
  }
  async function refreshReviewModels(id){
    try{
      const path=product().relative(product().role().model_api)+"/image/review/providers";
      const data=await product().request("GET",path);
      if(!live(id))return;
      const choices={"":"跟随任务路由"};
      for(const item of data.providers||[])if(typeof item.id==="string"&&item.id)choices[item.id]=item.name||item.id;
      window.CompanionImageReviewModelChoices=choices;
      window.dispatchEvent(new Event("companion:catalogs-updated"));
    }catch{}
  }
  async function reconnect(){
    if(busy)return;
    const id=ticket;busy="reconnect";notice="正在重连 V2 执行器…";bad=false;noticeTone="info";render();
    try{
      const data=await product().request("POST",endpoint()+"/reconnect",{});
      if(!live(id))return;
      hostRegistered=Boolean(data.reconnected&&data.host_registered);
      const isNoOps=data.status==="reconnected_no_ops"||(Boolean(data.reconnected)&&!hostRegistered&&data.status!=="reconnect_registration_incomplete");
      if(hostRegistered){
        bad=false;noticeTone="info";
        notice=data.message||"V2 图片能力已接入当前会话";
      }else if(isNoOps){
        bad=false;noticeTone="neutral";
        notice=data.message||"V2 执行器已成功重连；当前尚未配置或启用可用的生图后端，请先在「模型与连接 → 生图模型」或下方配置生图模型。";
      }else{
        bad=true;noticeTone="error";
        notice=data.message||(data.reconnected?"V2 会话已重连，但生图能力尚未完成注册，请稍后刷新或查看 CompanionV2 日志。":"V2 会话未能接入图片能力");
      }
      product().emitConfigChanged?.({source:"output",domain:"image"});
    }catch(error){if(live(id)){bad=true;noticeTone="error";notice=ERRORS[error.code]||ERRORS[error.message]||"V2 执行器重连失败，请重新读取状态。";}}
    finally{if(live(id)){busy="";render();}}
  }
  async function testEndpoint(endpointId){
    if(busy||dirty())return;
    const id=ticket;busy=`test:${endpointId}`;notice="";render();
    const previous=tests.get(endpointId);
    if(previous?.status!=="unknown")testKeys.set(endpointId,crypto.randomUUID());
    try{
      const bridge=await product().bridgeFor();
      const data=product().unwrap(await bridge.apiPost(endpoint()+"/test",{endpoint_id:endpointId,operation_key:testKeys.get(endpointId)}));
      if(live(id)){tests.set(endpointId,data);bad=false;}
    }catch(error){if(live(id)){tests.set(endpointId,{status:"unknown",error:"请核对原测试结果"});bad=true;notice=ERRORS[error.code]||ERRORS[error.message]||"测试结果暂不可读";}}
    finally{if(live(id)){busy="";render();}}
  }
  function input(event){
    const target=event.target;
    if(target.matches?.("[data-output-works-search]")){
      worksSearch=String(target.value||"");
      worksVisibleLimit=WORKS_PAGE_SIZE;
      renderWorks();
      return;
    }
    if(target.matches?.("[data-output-works-sort]")){
      const next=String(target.value||"recent");
      if(["recent","oldest","title"].includes(next)){
        worksSort=next;
        worksVisibleLimit=WORKS_PAGE_SIZE;
        renderWorks();
      }
      return;
    }
    if(target.matches("[data-output-reference-label]")){albumReferenceLabel=target.value;return;}
    if(target.matches("[data-output-reference-role]")){
      if(target.checked)albumReferenceRoles.add(target.dataset.outputReferenceRole);
      else albumReferenceRoles.delete(target.dataset.outputReferenceRole);
      albumReferenceError="";renderAlbum();return;
    }
    if(target.matches("[data-output-nai-operation]")&&draft&&!busy){
      const operation=target.dataset.outputNaiOperation;
      if(!["generate","edit"].includes(operation))return;
      draft.operation_routes??={generate:[],edit:[]};
      const routes=draft.operation_routes[operation]||[];
      draft.operation_routes[operation]=target.checked?[...new Set([...routes,"nai"])]:routes.filter(route=>route!=="nai");
      if(target.checked)draft.enabled=true;
      render();return;
    }
    if(target.matches("[data-output-album-autoload]")){
      albumAutoLoad=Boolean(target.checked);
      if(window.CompanionAutoScroll){
        window.CompanionAutoScroll.setEnabled(albumAutoLoad);
        syncAlbumAutoLoader();
        syncWorksAutoLoader();
      }else{
        if(albumAutoLoad){bindAlbumSentinel();bindWorksSentinel();}
        else{disconnectAlbumObserver();disconnectWorksObserver();}
      }
      return;
    }
    if(target.matches("[data-output-album-select-all]")){selectAllAlbums(target.checked);return;}
    if(target.matches("[data-output-album-select]")){toggleAlbumSelection(target.dataset.outputAlbumSelect,target.checked);return;}
    if(target.matches("[data-output-scene-index][data-output-scene-field]")&&Array.isArray(sceneDraft)){
      const index=Number(target.dataset.outputSceneIndex);
      if(sceneDraft[index])sceneDraft[index][target.dataset.outputSceneField]=target.value;
      sceneError="";
      return;
    }
    if(target.matches('[data-wb-field="scene_presets_json"]')){renderScenePresets();return;}
    if(target.matches('[data-wb-field]')){renderPromptCaptures();syncAuthoringSummary();return;}
    if(!target.matches("[data-output-native-field]")||!draft||busy)return;
    const path=target.dataset.outputNativeField.split(".");let object=draft;
    for(const key of path.slice(0,-1)){object[key]??={};object=object[key];}
    object[path.at(-1)]=target.type==="checkbox"?target.checked:target.type==="number"?(target.value===""?"":Number(target.value)):target.value;
    if(path.at(-1)==="clear_api_key"&&target.checked)object.api_key="";
    if(path.at(-1)==="api_key"&&target.value)object.clear_api_key=false;
    if(path.at(-1)==="enabled")render();
    if(event.type==="change"&&(target.dataset.outputNativeField==="comfyui.idle_unload_seconds"||target.dataset.outputNativeField==="comfyui.workflows"))render();
    root.querySelectorAll('[data-output-native-action="save"]').forEach(button=>{button.disabled=!dirty();});
    root.querySelectorAll('[data-output-native-action="test"]').forEach(button=>{button.disabled=dirty()||!draft.endpoints.find(item=>item.id===button.dataset.outputEndpoint)?.enabled;});
    if(path.at(-1)==="platform"){
      const help=target.closest(".output-native-field")?.querySelector(".output-native-help");
      if(help)help.textContent=platformGuide(target.value);
    }
    if(target.dataset.outputNativeField==="enabled")render();
  }
  function click(event){
    const openWorkDialog=root?.querySelector?.("[data-output-work-dialog]");
    if(openWorkDialog?.open&&event.target===openWorkDialog){
      const rect=typeof openWorkDialog.getBoundingClientRect==="function"?openWorkDialog.getBoundingClientRect():null;
      const outside=!rect||event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom;
      if(outside){closeWorkDialog();return;}
    }
    const target=event.target?.closest?.("[data-output-native-action]");
    if(!target){
      const searchBox=event.target?.closest?.(".output-works-search");
      if(searchBox&&root?.contains(searchBox)&&!event.target?.closest?.("input,button")){
        searchBox.querySelector?.("[data-output-works-search]")?.focus?.();
      }
      return;
    }
    if(!root?.contains(target)||target.disabled)return;
    const action=target.dataset.outputNativeAction,identifier=target.dataset.outputEndpoint;
    if(action==="preview-open"){
      if(albumItems.length)openAlbum(0);
      return;
    }
    if(busy&&!action.startsWith("album-")&&!action.startsWith("work")&&action!=="authoring-toggle")return;
    if(action==="refresh"){refresh();return;}
    if(action==="capture-refresh"){void loadPromptCaptures();return;}
    if(action==="preview-scenario"){
      const next=target.dataset.previewScenario||"text2img";
      if(["text2img","selfie","edit","scene_only"].includes(next)){promptPreviewScenario=next;renderPromptCaptures();}
      return;
    }
    if(action==="capture-toggle"){void togglePromptCapture();return;}
    if(action==="capture-clear"){void clearPromptCaptures();return;}
    if(action==="capture-open"){void openPromptCapture(target.dataset.captureId);return;}
    if(action==="capture-copy"){void copyPromptCapture();return;}
    if(action==="capture-download"){downloadPromptCapture();return;}
    if(action==="save"){save();return;}
    if(action==="test"){testEndpoint(identifier);return;}
    if(action==="reconnect"){reconnect();return;}
    if(action==="refresh-preferences"){void refreshPreferences();return;}
    if(action==="observability"){refreshObservability(true);return;}
    if(action==="works-refresh"){void loadWorks();return;}
    if(action==="authoring-toggle"){
      authoringCollapsed=!authoringCollapsed;
      safeStorageSet(storageArea("sessionStorage"),AUTHORING_COLLAPSE_KEY,authoringCollapsed?"1":"0");
      syncAuthoringSummary();
      return;
    }
    if(action==="works-search-clear"){
      worksSearch="";
      worksVisibleLimit=WORKS_PAGE_SIZE;
      const inputEl=root?.querySelector?.("[data-output-works-search]");
      if(inputEl){inputEl.value="";inputEl.focus?.();}
      renderWorks();
      return;
    }
    if(action==="works-status"){
      const next=target.dataset.worksStatus||"all";
      if(["all","writing","pending","finished"].includes(next)&&next!==worksStatusFilter){
        worksStatusFilter=next;
        worksVisibleLimit=WORKS_PAGE_SIZE;
        renderWorks();
      }
      return;
    }
    if(action==="works-genre"){
      const next=target.dataset.worksGenre||"all";
      if(next!==worksGenreFilter){
        worksGenreFilter=next;
        worksVisibleLimit=WORKS_PAGE_SIZE;
        renderWorks();
      }
      return;
    }
    if(action==="works-view"){
      const next=target.dataset.worksView||"grid";
      if(["grid","list"].includes(next)&&next!==worksViewMode){
        worksViewMode=next;
        renderWorks();
      }
      return;
    }
    if(action==="works-more"){
      worksVisibleLimit+=WORKS_PAGE_SIZE;
      renderWorks();
      return;
    }
    if(action==="works-more-all"){
      worksVisibleLimit=Math.max(works.length,WORKS_PAGE_SIZE);
      renderWorks();
      return;
    }
    if(action==="works-reset-filters"){
      worksSearch="";worksStatusFilter="all";worksGenreFilter="all";worksVisibleLimit=WORKS_PAGE_SIZE;
      const inputEl=root?.querySelector?.("[data-output-works-search]");
      if(inputEl)inputEl.value="";
      renderWorks();
      return;
    }
    if(action==="work-preview"){
      const item=works[Number(target.dataset.workIndex)];
      void previewWork(item,!!item?.candidate_version);return;
    }
    if(action==="work-head"||action==="work-candidate"){
      void previewWork(workSelection?.item,action==="work-candidate");return;
    }
    if(action==="work-adopt"){void adoptWork(target);return;}
    if(action==="work-close"){closeWorkDialog();return;}
    if(action==="work-prev"){stepWorkPreview(-1);return;}
    if(action==="work-next"){stepWorkPreview(1);return;}
    if(action==="work-font-toggle"){
      workReaderFont=workReaderFont==="serif"?"sans":"serif";
      safeStorageSet(storageArea("localStorage"),WORK_FONT_STORAGE_KEY,workReaderFont);
      applyWorkReaderFont(root?.querySelector?.("[data-output-work-dialog]"));
      return;
    }
    if(action==="work-copy"){void copyWorkText(target);return;}
    if(action==="work-export"){exportWorkMarkdown();return;}
    if(action==="work-cover-zoom"){openWorkCoverLightbox();return;}
    if(action==="work-cover-select"){
      const nextIdx=Number(target.dataset.coverIndex);
      const dialog=root?.querySelector?.("[data-output-work-dialog]");
      if(dialog?.open&&workSelection&&Number.isInteger(nextIdx)&&nextIdx>=0&&nextIdx<workDialogCovers.length&&nextIdx!==workDialogCoverIdx){
        const {item,candidate}=workSelection;
        const versionId=candidate?item.candidate_version:item.head_version;
        renderWorkDialogCover(dialog,workDialogCovers[0],item.cover_url||"",item,candidate,versionId,ticket,workTicket,workDialogCovers,nextIdx);
      }
      return;
    }
    if(action==="work-toc-jump"){
      const idx=Number(target.dataset.chapterIndex);
      const dialog=root?.querySelector?.("[data-output-work-dialog]");
      const section=dialog?.querySelector?.(`#output-work-ch-${idx}`);
      if(section&&typeof section.scrollIntoView==="function"){
        const reduced=typeof matchMedia==="function"&&matchMedia("(prefers-reduced-motion: reduce)").matches
          ||(typeof document!=="undefined"&&["low","off"].includes(document.documentElement?.dataset?.motion));
        section.scrollIntoView({behavior:reduced?"instant":"smooth",block:"start"});
      }
      return;
    }
    if(action==="jump-observability"){
      root.querySelector('#output-tab-capabilities')?.click();
      requestAnimationFrame(()=>root.querySelector("#outputObservationSection")?.scrollIntoView({behavior:"smooth",block:"start"}));
      return;
    }
    if(action==="manage-scenes"){
      const field=root.querySelector('[data-wb-field="scene_presets_json"]');
      if(!field){sceneError="角色配置尚未就绪";sceneEditorOpen=true;renderScenePresets();return;}
      try{sceneDraft=clone(JSON.parse(field.value));}catch{sceneDraft=[];}
      sceneEditorOpen=!sceneEditorOpen;sceneError="";renderScenePresets();
      if(sceneEditorOpen)root.querySelector("#outputScenePresetEditor")?.scrollIntoView({behavior:"smooth",block:"nearest"});
      return;
    }
    if(action==="add-scene"){
      if(sceneSaving||!Array.isArray(sceneDraft)||sceneDraft.length>=12)return;
      sceneDraft.push({id:`scene-${crypto.randomUUID().replace(/-/g,"").slice(0,12)}`,name:"新场景",prompt:""});
      sceneError="";renderScenePresets();return;
    }
    if(action==="remove-scene"){
      if(sceneSaving||!Array.isArray(sceneDraft))return;
      sceneDraft.splice(Number(target.dataset.outputSceneIndex),1);
      sceneError="";renderScenePresets();return;
    }
    if(action==="save-scenes"){
      void saveScenePresets();
      return;
    }
    if(action==="album-refresh"){void loadAlbum(false);return;}
    if(action==="album-export"){void exportAlbum();return;}
    if(action==="album-hide"){void hideAlbum();return;}
    if(action==="album-cleanup-copies"){void cleanupAlbumCopies();return;}
    if(action==="album-reference"){openAlbumReference();return;}
    if(action==="album-reference-close"){closeAlbumReference();return;}
    if(action==="album-reference-save"){void saveAlbumReference();return;}
    if(action==="album-open-folder"){void openAlbumFolder();return;}
    if(action==="album-sync-folder"){void openAlbumFolder(true);return;}
    if(action==="album-more"){void loadAlbum(true);return;}
    if(action==="album-load-batch"){void loadAlbumBatch(ALBUM_BATCH_PAGES);return;}
    if(action==="album-filter"){
      const next=target.dataset.outputAlbumFilter||"all";
      if(ALBUM_FILTERS.some(([id])=>id===next)&&next!==albumFilter){albumFilter=next;albumSelectedIds.clear();albumAutoLoader?.reset?.();renderAlbum();}
      return;
    }
    if(action==="album-origin"){
      const next=target.dataset.outputAlbumOrigin||"all";
      if(ALBUM_ORIGINS.some(([id])=>id===next)&&!albumLoading&&!albumBatchLoading&&(next!==albumOrigin||albumOriginScope)){
        albumOrigin=next;
        if(next!=="group")albumOriginScope="";
        albumSelectedIds.clear();
        albumItems=[];
        albumCursor=null;
        albumAutoLoader?.reset?.();
        void loadAlbum(false);
      }
      return;
    }
    if(action==="album-origin-scope"){
      const next=String(target.dataset.outputAlbumScope||"");
      if(albumOrigin==="group"&&!albumLoading&&!albumBatchLoading&&next!==albumOriginScope){
        albumOriginScope=next;
        albumSelectedIds.clear();
        albumItems=[];
        albumCursor=null;
        albumAutoLoader?.reset?.();
        void loadAlbum(false);
      }
      return;
    }
    if(action==="album-page-size"){
      const next=Number(target.dataset.outputAlbumSize);
      if(ALBUM_PAGE_SIZES.includes(next)&&next!==albumPageSize&&!albumLoading&&!albumBatchLoading){
        albumPageSize=next;
        void loadAlbum(false);
      }
      return;
    }
    if(action==="album-top"){
      const reduced=typeof matchMedia==="function"&&matchMedia("(prefers-reduced-motion: reduce)").matches;
      root?.querySelector("#outputAlbumWorkspace")?.scrollIntoView?.({behavior:reduced?"instant":"smooth",block:"start"});
      return;
    }
    if(action==="album-open"){openAlbum(Number(target.dataset.outputImageIndex));return;}
    if(action==="album-close"){closeAlbumLightbox();return;}
    if(action==="album-prev"){stepAlbum(-1);return;}
    if(action==="album-next"){stepAlbum(1);return;}
    if(action==="album-zoom"){
      if(!currentLightboxItem())return;
      if(Date.now()<albumSwipeSuppressClickUntil)return;
      albumZoomed=!albumZoomed;renderAlbumLightbox();return;
    }
    if(action==="album-retry-full"){
      const item=currentLightboxItem();
      if(item){void loadFullAlbumImage(item,{force:true});renderAlbumLightbox();}
      return;
    }
    if(action==="album-copy-name"){
      void copyAlbumFilename(target.dataset.outputFilename||"");
      return;
    }
    if(action==="album-download"){
      const item=currentLightboxItem();
      if(item)void downloadFullAlbumImage(item);
      return;
    }
    if(action==="album-edit-ref"){
      const item=currentLightboxItem();
      const onEdit=item?._onEdit;
      const assetId=item?.asset_id||"";
      closeAlbumLightbox();
      if(typeof onEdit==="function"&&assetId)onEdit(assetId);
      return;
    }
    if(!draft)return;
    const index=draft.endpoints.findIndex(item=>item.id===identifier);
    if(action==="expand"){
      const nextOpen=!expanded.has(identifier);
      if(nextOpen)expanded.add(identifier);else expanded.delete(identifier);
      const card=target.closest?.(".output-endpoint-card");
      const collapse=card?.querySelector?.("[data-output-endpoint-collapse]");
      if(collapse){
        target.setAttribute?.("aria-expanded",String(nextOpen));
        collapse.classList?.toggle?.("is-open",nextOpen);
        const edit=collapse.querySelector?.(".output-endpoint-edit");
        if(edit&&typeof edit.toggleAttribute==="function")edit.toggleAttribute("inert",!nextOpen);
        return;
      }
    }
    if(action==="add"){
      const item={id:crypto.randomUUID(),name:"",enabled:false,
        platform:"auto",base_url:"",api_key:"",model:"",width:1024,height:1024,timeout_seconds:180,
        quality:"",response_format:""};
      draft.endpoints.push(item);expanded.add(item.id);
      draft.operation_routes??={generate:[],edit:[]};
      for(const operation of ["generate","edit"]){draft.operation_routes[operation]??=[];if(!draft.operation_routes[operation].includes(`online:${item.id}`))draft.operation_routes[operation].push(`online:${item.id}`);}
    }
    if(action==="remove"&&index>=0){draft.endpoints.splice(index,1);for(const operation of ["generate","edit"])if(Array.isArray(draft.operation_routes?.[operation]))draft.operation_routes[operation]=draft.operation_routes[operation].filter(route=>route!==`online:${identifier}`);}
    render();
  }
  function keydown(event){
    if(!root?.isConnected)return;
    const tag=String(event.target?.tagName||"").toUpperCase();
    if(tag==="INPUT"||tag==="TEXTAREA"||tag==="SELECT"||event.target?.isContentEditable)return;
    if(currentLightboxItem()){
      if(event.key==="Escape"){event.preventDefault?.();closeAlbumLightbox();return;}
      if(event.key==="ArrowLeft"){event.preventDefault?.();stepAlbum(-1);return;}
      if(event.key==="ArrowRight"){event.preventDefault?.();stepAlbum(1);}
      return;
    }
    const workDialog=root?.querySelector?.("[data-output-work-dialog]");
    if(workDialog?.open){
      if(event.key==="Escape"){event.preventDefault?.();closeWorkDialog();return;}
      if(event.key==="ArrowLeft"){event.preventDefault?.();stepWorkPreview(-1);return;}
      if(event.key==="ArrowRight"){event.preventDefault?.();stepWorkPreview(1);}
    }
  }
  function startLightboxSwipe(source,x,y,pointerId,target){
    if(!currentLightboxItem()||albumZoomed)return;
    if(!target?.closest?.(".output-album-lightbox-stage"))return;
    if(target.closest?.("button,a,summary,details"))return;
    if(!Number.isFinite(x)||!Number.isFinite(y))return;
    albumSwipe={source,x,y,pointerId};
  }
  function finishLightboxSwipe(source,x,y,pointerId){
    if(!albumSwipe||albumSwipe.source!==source)return;
    if(source==="pointer"&&albumSwipe.pointerId!==pointerId)return;
    const dx=x-albumSwipe.x,dy=y-albumSwipe.y;
    albumSwipe=null;
    if(!currentLightboxItem()||albumZoomed)return;
    if(Math.abs(dx)>=48&&Math.abs(dx)>Math.abs(dy)*1.2){
      albumSwipeSuppressClickUntil=Date.now()+350;
      stepAlbum(dx<0?1:-1);
    }
  }
  function onLightboxPointerDown(event){
    if(event.button!==undefined&&event.button>0)return;
    startLightboxSwipe("pointer",event.clientX,event.clientY,event.pointerId,event.target);
  }
  function onLightboxPointerUp(event){
    finishLightboxSwipe("pointer",event.clientX,event.clientY,event.pointerId);
  }
  function onLightboxPointerCancel(event){
    if(albumSwipe?.source==="pointer"&&albumSwipe.pointerId===event.pointerId)albumSwipe=null;
  }
  function onLightboxTouchStart(event){
    if(albumSwipe)return;
    if(event.touches?.length!==1)return;
    const touch=event.touches[0];
    if(!touch)return;
    startLightboxSwipe("touch",touch.clientX,touch.clientY,null,event.target);
  }
  function onLightboxTouchEnd(event){
    const touch=event.changedTouches?.[0];
    if(!touch){if(albumSwipe?.source==="touch")albumSwipe=null;return;}
    finishLightboxSwipe("touch",touch.clientX,touch.clientY,null);
  }
  function onLightboxTouchCancel(){
    if(albumSwipe?.source==="touch")albumSwipe=null;
  }
  function unmount(){
    ticket++;abort?.abort();abort=null;disconnectAlbumObserver();destroyAlbumAutoLoader();disconnectWorksObserver();destroyWorksAutoLoader();clearFullImageCache();clearTimeout(albumCopyTimer);albumCopyTimer=null;clearTimeout(albumLightboxCloseTimer);albumLightboxCloseTimer=null;albumSwipe=null;albumSwipeSuppressClickUntil=0;
    clearTimeout(workDialogCopyTimer);workDialogCopyTimer=null;
    if(typeof document!=="undefined")document.documentElement?.classList?.remove?.("has-work-dialog-open");
    root=null;draft=base=null;naiStatus=null;busy="";scope="";observation=null;observationBusy=false;observationSeq++;observationRefreshedAt="";sceneEditorOpen=false;sceneDraft=null;sceneSaving=false;
    albumSources=[];albumItems=[];albumCursor=null;albumTotal=null;albumLoaded=false;albumLoading=false;albumBatchLoading=false;albumBatchStep=0;albumBatchTotal=0;albumError="";externalLightboxItems=[];albumSelected=-1;albumSelectedId="";albumSelectedIds=new Set();albumNotice="";albumBusy="";albumFilter="all";albumOrigin="all";albumOriginScope="";albumKnownGroupScopes=new Set();albumZoomed=false;albumCopyFeedback="";
    albumReferenceOpen=false;albumReferenceImageId="";albumReferenceLabel="";albumReferenceRoles=new Set(["identity"]);albumReferenceError="";
    authoringStatus=null;authoringStatusCache=null;worksSearch="";worksStatusFilter="all";worksGenreFilter="all";worksSort="recent";worksViewMode="grid";worksVisibleLimit=WORKS_PAGE_SIZE;worksNavOrder=[];worksArchiveShown=0;worksArchiveTotal=0;worksFilterSignature="";workDialogTrigger=null;workDialogCovers=[];workDialogCoverIdx=0;workDialogChapters=[];workDialogResumeOnLightboxClose=false;workDialogResumeScroll=0;
    workCoverCache.clear();workCoverPending.clear();promptCaptures=null;promptCaptureDetail=null;promptCaptureBusy=false;promptCaptureError="";promptCaptureNotice="";promptCaptureSeq++;
  }
  function mount(node){
    unmount();root=node;scope=product()?.scopeKey?.()||"";albumAutoLoad=window.CompanionAutoScroll?window.CompanionAutoScroll.isEnabled():true;works=[];worksLoaded=false;worksBusy=false;workSelection=null;authoringStatus=null;expanded=new Set();tests=new Map();testKeys=new Map();notice="";bad=false;observation=null;observationError="";observationRefreshedAt="";sceneError="";
    if(!root)return;
    abort=new AbortController();
    root.addEventListener("input",input,{signal:abort.signal});
    root.addEventListener("change",input,{signal:abort.signal});
    root.addEventListener("click",click,{signal:abort.signal});
    root.addEventListener("pointerdown",onLightboxPointerDown,{signal:abort.signal,passive:true});
    root.addEventListener("pointerup",onLightboxPointerUp,{signal:abort.signal,passive:true});
    root.addEventListener("pointercancel",onLightboxPointerCancel,{signal:abort.signal,passive:true});
    root.addEventListener("touchstart",onLightboxTouchStart,{signal:abort.signal,passive:true});
    root.addEventListener("touchend",onLightboxTouchEnd,{signal:abort.signal,passive:true});
    root.addEventListener("touchcancel",onLightboxTouchCancel,{signal:abort.signal,passive:true});
    if(typeof window.addEventListener==="function"){
      window.addEventListener("keydown",keydown,{signal:abort.signal});
      window.addEventListener("companion:workbench-state",()=>syncAuthoringSummary(),{signal:abort.signal});
    }
    workReaderFont=safeStorageGet(storageArea("localStorage"),WORK_FONT_STORAGE_KEY,"sans")==="serif"?"serif":"sans";
    authoringCollapsed=safeStorageGet(storageArea("sessionStorage"),AUTHORING_COLLAPSE_KEY,"0")==="1";
    syncAuthoringSummary();
    refresh();
    void loadPromptCaptures();
    loadAlbum(false);
    refreshObservability();
    if(!root.querySelector("#output-panel-creation")?.hidden)showWorks();
  }
  function showWorks(){
    if(!worksLoaded){void loadWorks();return;}
    syncWorksAutoLoader();
  }
  function hideWorks(){
    disconnectWorksObserver();
    if(worksAutoLoader)worksAutoLoader.refresh(null);
  }
  return {mount,unmount,refresh,refreshAlbum:()=>loadAlbum(false),forgetAlbumItems,openLightbox,openLightboxList,refreshObservability,showWorks,hideWorks,syncAuthoringSummary,configUpdated:renderScenePresets};
})();
