'use strict';
const product = window.CompanionProduct;
const cepDiagnosticsRequest = (method, path, body, reqOpts) => product.request(method, path, body, reqOpts);
// Purely client-side 3D cottage render toggle; never disables settings, workspaces, or Web APIs.
let litePerformanceMode = document.documentElement?.dataset?.performanceMode === 'lite';
/* 房间陈设的存储键。接上宿主后按「安装 + 会话对象 + 角色」隔离——同一份
   布局不能串到另一个对象身上。独立预览继续读取原来的浏览器存储键。 */
const layoutKey = () => product.scopeKey() || 'local-room-layout';
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const escapeHTML = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const I = name => `<i data-lucide="${name}" aria-hidden="true"></i>`;
const icons = (root=document) => {
  if(!root||typeof window.lucide?.createIcons!=='function')return;
  const pending=root.querySelectorAll?.('i[data-lucide], span[data-lucide]');
  if(pending&&!pending.length&&root.querySelectorAll?.('svg[data-lucide]')?.length)return;
  const hasRendered=Boolean(root.querySelectorAll?.('svg[data-lucide]')?.length);
  if(hasRendered&&pending?.length){
    window.lucide.createIcons({
      root:{querySelectorAll:sel=>sel==='[data-lucide]'?pending:[]},
      attrs:{'aria-hidden':'true'},
    });
    return;
  }
  window.lucide.createIcons({root,attrs:{'aria-hidden':'true'}});
};
const configSnapshot = window.companionConfigSnapshot || {
  version: 'preview-only',
  capturedAt: '',
  identity: {botName: '当前角色', personaId: '', nickname: '', multiPersona: false},
  base: {},
  capabilities: {},
};
const configuredModules = Object.fromEntries(Object.entries(configSnapshot.capabilities || {}).map(([id, config]) => [id, config.enabled === true ? 'enabled' : config.enabled === false ? 'disabled' : 'unknown']));
const KEY = 'companion-framework-ui-preview-v2-config-20260924';
const LEGACY_KEY = 'companion-framework-ui-preview-v1';
const weatherModes = [
  {id:'clear',name:'晴天',icon:'sun',note:'天空清朗 · 草地干燥'},
  {id:'cloudy',name:'多云',icon:'cloud',note:'云层遮光 · 光线柔和'},
  {id:'rain',name:'细雨',icon:'cloud-drizzle',note:'细雨轻落 · 石径湿润'},
  {id:'storm',name:'大雨',icon:'cloud-rain',note:'雨势渐密 · 庭院积水'},
  {id:'snow',name:'落雪',icon:'snowflake',note:'雪落庭院 · 草木覆雪'},
  {id:'mist',name:'薄雾',icon:'cloud-fog',note:'薄雾绕树 · 远景朦胧'},
];
const sceneTimes = [['dawn','清晨','sunrise'],['day','日间','sun'],['evening','暮色','sunset'],['night','夜晚','moon']];
const initial = {
  role:'chengxi', view:'scene', scene:'day', sceneMode:'auto', weather:'clear', labels:true, largeText:false, reduceMotion:false,
  roomLayouts:{}, roomHouseStyle:'classic',
  configSnapshotVersion:configSnapshot.version,
  modules:{content:'unknown',image:'unknown',together:'unknown',game:'unknown',screen:'unknown',reality:'unknown',live:'unknown',...configuredModules},
  notes:'下次去书店，想找一本有关植物的随笔。',
  diary:'下午的阳光落在书页上，刚好照亮了那句读了两遍的话。\n\n我把杯子挪到窗边，继续读了几页。没有急着读完，喜欢的句子就留在便签里。\n\n晚一些想出去走走。也许会路过那家还没进去过的小书店。',
  activityPaused:false,
};
function safeStorageArea(name){
  try{
    if(name==='localStorage'){
      if(typeof localStorage!=='undefined')return localStorage;
    }else if(name==='sessionStorage'){
      if(typeof sessionStorage!=='undefined')return sessionStorage;
    }
    if(typeof window!=='undefined'&&window&&window[name])return window[name];
    return typeof globalThis!=='undefined'?globalThis[name]??null:null;
  }catch{return null;}
}
function safeLocalGet(key){
  try{const store=safeStorageArea('localStorage');return store&&typeof store.getItem==='function'?store.getItem(key):null;}catch{return null;}
}
function safeLocalSet(key,value){
  try{const store=safeStorageArea('localStorage');if(!store||typeof store.setItem!=='function')return false;store.setItem(key,String(value));return true;}catch{return false;}
}
function safeLocalRemove(key){
  try{const store=safeStorageArea('localStorage');if(!store||typeof store.removeItem!=='function')return false;store.removeItem(key);return true;}catch{return false;}
}
let state = structuredClone(initial);
try {
  const data = JSON.parse(safeLocalGet(KEY) || safeLocalGet(LEGACY_KEY) || 'null');
  if(data) state={...state,...data,configSnapshotVersion:configSnapshot.version,modules:data.configSnapshotVersion===configSnapshot.version?{...state.modules,...data.modules}:state.modules};
} catch {}
delete state.preferences;
if (!['chengxi','wangshu'].includes(state.role)) state.role='chengxi';
if (!weatherModes.some(item=>item.id===state.weather)) state.weather=initial.weather;
if (!sceneTimes.some(item=>item[0]===state.scene)) state.scene=initial.scene;
if (!['auto','manual'].includes(state.sceneMode)) state.sceneMode='auto';
if (!state.roomLayouts || typeof state.roomLayouts!=='object' || Array.isArray(state.roomLayouts)) state.roomLayouts={};
const roomHouseStyles=['classic','cabin','coastal','french','loft','washitsu'];
const ROOM_BOOT_HINT_KEY='companion-v2-room-boot-hint.v1';
function readRoomBootHints(){
  try{
    const raw=JSON.parse(safeLocalGet(ROOM_BOOT_HINT_KEY)||'null');
    if(raw&&typeof raw==='object'&&!Array.isArray(raw))return raw;
  }catch{}
  return {lastScope:'',scopes:{}};
}
function getRoomBootHint(key=''){
  const cache=readRoomBootHints();
  const scopes=cache.scopes&&typeof cache.scopes==='object'?cache.scopes:{};
  return (key&&scopes[key])||(cache.lastScope&&scopes[cache.lastScope])||null;
}
function saveRoomBootHint(patch={}){
  const scoped=Boolean(product?.roomLayoutScope?.());
  const key=layoutKey();
  if(!key)return;
  const cache=readRoomBootHints();
  const scopes=cache.scopes&&typeof cache.scopes==='object'?{...cache.scopes}:{};
  const prev=scopes[key]&&typeof scopes[key]==='object'?scopes[key]:{};
  const next={...prev};
  if(roomHouseStyles.includes(patch.houseStyle))next.houseStyle=patch.houseStyle;
  if(sceneTimes.some(item=>item[0]===patch.scene))next.scene=patch.scene;
  if(weatherModes.some(item=>item.id===patch.weather))next.weather=patch.weather;
  scopes[key]=next;
  const keys=Object.keys(scopes);
  if(keys.length>8)for(const stale of keys.slice(0,keys.length-8))delete scopes[stale];
  safeLocalSet(ROOM_BOOT_HINT_KEY,JSON.stringify({lastScope:scoped?key:(cache.lastScope||key),scopes}));
}
if(!roomHouseStyles.includes(state.roomHouseStyle)){
  state.roomHouseStyle=Object.values(state.roomLayouts)
    .map(layout=>layout&&layout.houseStyle).find(theme=>roomHouseStyles.includes(theme))||'classic';
}
{
  const bootHint=getRoomBootHint();
  if(bootHint){
    if(roomHouseStyles.includes(bootHint.houseStyle))state.roomHouseStyle=bootHint.houseStyle;
    if(state.sceneMode==='auto'&&sceneTimes.some(item=>item[0]===bootHint.scene))state.scene=bootHint.scene;
    if(weatherModes.some(item=>item.id===bootHint.weather))state.weather=bootHint.weather;
  }
}
const navGroups = [
  ['小屋', [['life','home','house','小屋'],['life','diary','notebook-pen','日记与生活']]],
  ['帮助', [['manage','help','message-circle-question','我有问题']]],
  ['塑造角色', [['manage','governance','user-round','自我'],['manage','identity','network','关系网'],['manage','identity-people','users-round','用户'],['manage','identity-groups','messages-square','群聊'],['manage','memory','orbit','事实与经历'],['manage','learning','graduation-cap','学习与反思']]],
  ['互动能力', [['manage','perception','scan-eye','感知'],['manage','understanding','brain-circuit','理解'],['manage','decision','brain','决策'],['manage','action','play','行动'],['manage','contact','heart-handshake','主动联系'],['manage','expression','message-square-more','表达'],['manage','output','shapes','产出']]],
   ['连接与运行', [['manage','setup','rocket','首次连接'],['manage','host','power','账号与会话'],['manage','models','sliders-horizontal','模型与连接'],['manage','maintenance','settings-2','治理与维护'],['manage','data','database','资料与维护'],['manage','appearance','palette','外观与设置']]],
];
const navItems = navGroups.flatMap(([,items])=>items);
const lifeTabs=[['home','house','首页'],['state','activity','状态'],['diary','notebook-pen','日记'],['directory','armchair','家具与能力'],['observation','scan-eye','生活观察']];
const MODEL_TABS=['fn','voice','image','search','laya','pricing','quota'];
let route='life', lifeTab='home', manageTab='host', selfPane='profile', modelsPane='fn', libraryFilter='all', memoryView='list', memoryWorkspaceRoute='records';
let navigationIntent=0;
let outputTabId='visual';
let selfProfileSection='identity';
const PERSONA_MODE_IDS=['questionnaire','create','optimize'];
function readPersonaRecreationMode(){
  const saved=safeLocalGet('companion.persona-mode');
  return PERSONA_MODE_IDS.includes(saved)?saved:'questionnaire';
}
function savePersonaRecreationMode(mode){
  if(!PERSONA_MODE_IDS.includes(mode))return;
  safeLocalSet('companion.persona-mode',mode);
}
let personaRecreationMode=readPersonaRecreationMode();
let personaGuideOpen=false;
let maintenancePane='';
let dataPane='storage';
let tokenTaskSettingsJump=0;
let lifeWorkspaceTab='archive', replyPane='', learningTab='overview', navigationInitialized=false;
let learningRecordFocus=null;
let expressionModule='expression-text';
let observationFilter='records', furnitureFilter='all', furnitureQuery='';
let configEditorMounts=[];
let identityDialogMount=null;
let allFeatureDialogMount=null;
let roleProfileConfigMount=null;
let activeExtensionPage=null;
let toastTimer, arrangementDraft=null, dialogReturnFocus=null, dialogReturnFurniture='', lastDetail='', voxelController=null;
let draftConfirmation=null;
const configuredRoleName=()=>escapeHTML(configSnapshot.identity?.botName||'当前角色');
/* 角色名。有真实角色就用它，没有就用配置里的角色名——
   不再有「望舒（示例）」这种带着「示例」字样的占位，那会让真实使用中被误读成假数据。 */
const roleName=()=>{
  const live=product.role()?product.roleLabel():'';
  return escapeHTML(live||configSnapshot.identity?.botName||'当前角色');
};
const capabilityConfig=id=>configSnapshot.capabilities?.[id]||{};
const capabilitySummary=id=>capabilityConfig(id).summary||'当前插件没有可展示的配置摘要。';
const HOST='astrbot_plugin_private_companion';
let hostConnection={state:'checking',label:'陪伴小屋 · 正在连接',detail:'正在读取角色与会话…'};
let integrationSnapshot=null;
let hostProbeVersion=0;
function persist(){try{return safeLocalSet(KEY,JSON.stringify(state));}catch{return false;}}
function saved(message){toast(persist()?message:`${message}；此环境仅保留至页面关闭`);}
const roomLayoutLoads = new Map();
function loadRoomLayout(){
  const scope=product.roomLayoutScope?.(), key=layoutKey();
  if(!scope)return Promise.resolve(true);
  if(roomLayoutLoads.has(key))return roomLayoutLoads.get(key);
  const pending=product.request('GET','page/room-layout',{scope}).then(({layout})=>{
    if(layout&&!(arrangementDraft?.role===key)){
      state.roomLayouts[key]=layout;
      if(roomHouseStyles.includes(layout.houseStyle)){
        saveRoomBootHint({houseStyle:layout.houseStyle});
      }
      if(layoutKey()===key){
        if(isEntrancePulling()){
          pendingEntranceUpdates.add('room-layout');
        }else{
          refreshStageForScope();
          updateFurnitureDirectory();
        }
      }
    }
    return true;
  }).catch(()=>{
    roomLayoutLoads.delete(key);
    return false;
  });
  roomLayoutLoads.set(key,pending);
  return pending;
}
function toast(message){clearTimeout(toastTimer);$('#toast').textContent=message;$('#toast').classList.add('show');toastTimer=setTimeout(()=>$('#toast').classList.remove('show'),2900);}
window.CompanionToast=toast;
function updateProfileAvatarPreview(dataUrl){
  const hasAvatar=Boolean(dataUrl);
  document.querySelectorAll('[data-profile-portrait]').forEach(portrait=>{
    const image=portrait.querySelector('[data-profile-avatar]');
    const emblem=portrait.querySelector('[data-profile-emblem]');
    const remove=portrait.querySelector('[data-profile-avatar-remove]');
    portrait.classList.toggle('has-avatar',hasAvatar);
    if(image){image.hidden=!hasAvatar;if(hasAvatar)image.src=dataUrl;else image.removeAttribute('src');}
    if(emblem)emblem.hidden=hasAvatar;
    if(remove)remove.hidden=!hasAvatar;
  });
  document.querySelectorAll('[data-profile-avatar-label]').forEach(label=>{
    label.textContent=hasAvatar?'更换头像':'上传头像';
  });
}
function setProfileAvatar(dataUrl){
  const field=$('#roleProfileConfigWorkspace [data-wb-field="avatar_data_url"]');
  if(!field){toast('角色档案尚未读取完成，请稍后再试');return false;}
  field.value=dataUrl;
  updateProfileAvatarPreview(dataUrl);
  field.dispatchEvent(new Event('input',{bubbles:true}));
  return true;
}
/* 24 KiB JPEG 的 base64 长度 + "data:image/jpeg;base64," 前缀。
   必须与 companion_v2/role_profile/configuration.py 的
   MAX_AVATAR_DATA_URL_CHARS 一致；两边任一变化都要同步。
   自适应压缩优先收敛到 ~22 KiB（30055 字符）以内，确保 4K 高细节图也能稳定通过。 */
const MAX_ROLE_AVATAR_DATA_URL_CHARS=32791;
const TARGET_ROLE_AVATAR_DATA_URL_CHARS=30055;
async function compressRoleAvatar(file){
  if(file.size>20*1024*1024)throw new Error('图片不能超过 20 MB');
  let source=null,release=()=>{};
  if(typeof createImageBitmap==='function')source=await createImageBitmap(file);
  else{
    const url=URL.createObjectURL(file);
    release=()=>URL.revokeObjectURL(url);
    try{
      source=await new Promise((resolve,reject)=>{
        const image=new Image();image.onload=()=>resolve(image);image.onerror=()=>reject(new Error('图片无法读取'));image.src=url;
      });
    }catch(error){release();throw error;}
  }
  try{
    const crop=Math.min(source.width,source.height),left=(source.width-crop)/2,top=(source.height-crop)/2;
    if(!crop||source.width*source.height>80000000)throw new Error('图片尺寸无效或过大');
    const canvas=document.createElement('canvas'),context=canvas.getContext('2d');
    if(!context)throw new Error('当前浏览器无法处理图片');
    let fallbackWithinLimit='';
    for(const size of [256,192,144,128,96]){
      canvas.width=size;canvas.height=size;
      context.fillStyle='#fff';context.fillRect(0,0,size,size);
      context.imageSmoothingEnabled=true;context.imageSmoothingQuality='high';
      context.drawImage(source,left,top,crop,crop,0,0,size,size);
      for(const quality of [.84,.72,.60,.48,.36,.28]){
        const value=canvas.toDataURL('image/jpeg',quality);
        if(value.length<=TARGET_ROLE_AVATAR_DATA_URL_CHARS)return value;
        if(!fallbackWithinLimit&&value.length<=MAX_ROLE_AVATAR_DATA_URL_CHARS)fallbackWithinLimit=value;
      }
    }
    if(fallbackWithinLimit)return fallbackWithinLimit;
    throw new Error('压缩后仍超过头像大小限制，请选择更简单的图片');
  }finally{source.close?.();release();}
}
document.addEventListener('change',event=>{
  const picker=event.target.closest?.('[data-self-role]');
  if(!picker||typeof product.chooseRole!=='function')return;
  const key=picker.value;
  if(!key)return;
  const pending=product.chooseRoleKey(key);
  if(pending&&typeof pending.catch==='function'){
    pending.catch(()=>{toast('角色切换失败，请重新读取后重试');});
  }
});
document.addEventListener('change',event=>{
  const input=event.target.closest?.('[data-profile-avatar-file]');
  if(!input)return;
  const file=input.files?.[0];input.value='';
  if(!file)return;
  if(!$('#roleProfileConfigWorkspace [data-wb-field="avatar_data_url"]')){
    toast('角色档案尚未读取完成，请稍后再试');return;
  }
  const roleId=product.role()?.role_id,botId=product.roleTarget()?.bot_id;
  toast('正在处理头像…');
  compressRoleAvatar(file).then(value=>{
    if(product.role()?.role_id!==roleId||product.roleTarget()?.bot_id!==botId){
      toast('当前角色已切换，头像未应用');return;
    }
    if(setProfileAvatar(value))toast('头像已加入角色档案，保存后生效');
  }).catch(error=>toast(error?.message||'头像处理失败'));
});
function chip(text,type=''){return `<span class="pill ${type}">${text}</span>`;}
function button(text,attrs='',kind=''){return `<button class="button ${kind}" ${attrs}>${text}</button>`;}
function updateAppearance(){
  document.body.classList.toggle('large-text',state.largeText);
  /* 动效维度取「用户设置」与「系统偏好」中更严格的一方：关闭 / 减弱不override回完整。 */
  const dims=product.appearance();
  document.body.classList.toggle('reduce-motion',litePerformanceMode||state.reduceMotion||dims.motion!=='full');
  const reduced=roomMotionReduced();
  if(reduced)entranceHandle?.skip();
  voxelController?.setReducedMotion?.(reduced);
}
function roomMotionReduced(){
  return litePerformanceMode||state.reduceMotion||['low','off'].includes(document.documentElement?.dataset?.motion);
}
/* 左栏布局：隐藏项 + 组内顺序覆盖。服务端按 Dashboard 账号存（page/display-preferences），
   这里只是内存态；不跟 state 一起进 localStorage，免得两处真源打架。 */
let railHidden=[], railOrder={};
function normalizeRailLayout(value){
  const hidden=Array.isArray(value?.hidden)?value.hidden.filter(id=>typeof id==='string'):[];
  const rawOrder=value?.order&&typeof value.order==='object'?value.order:{};
  const order={};
  for(const [key,items] of Object.entries(rawOrder)){
    if(!Array.isArray(items))continue;
    const ids=items.filter(id=>typeof id==='string');
    if(ids.length)order[key]=[...new Set(ids)];
  }
  return {hidden:[...new Set(hidden)],order};
}
/* 左栏与「全部功能」浮层共用的布局参数。 */
function railLayoutParams(){
  return {hidden:railHidden, order:railOrder};
}
window.CompanionDisplayPreferences={
  railLayout:()=>({hidden:[...railHidden],order:JSON.parse(JSON.stringify(railOrder))}),
  setRailLayout(value){
    const next=normalizeRailLayout(value);
    const changed=JSON.stringify(next)!==JSON.stringify({hidden:railHidden,order:railOrder});
    railHidden=next.hidden;
    railOrder=next.order;
    if(changed){
      if(typeof renderShellNavigation==='function')renderShellNavigation();
      window.CompanionProduct?.displayPreferencesChanged?.();
    }
    return {hidden:[...railHidden],order:{...railOrder}};
  },
  largeText:()=>Boolean(state.largeText),
  setLargeText(value){state.largeText=Boolean(value);updateAppearance();persist();
    window.CompanionProduct?.displayPreferencesChanged?.();return state.largeText;},
  liteRoom3D:()=>Boolean(litePerformanceMode),
  setLiteRoom3D(value){
    const next=Boolean(value),changed=next!==litePerformanceMode;
    litePerformanceMode=next;
    const rootEl=document.documentElement;
    if(rootEl?.dataset){
      if(next)rootEl.dataset.performanceMode='lite';
      else delete rootEl.dataset.performanceMode;
    }
    safeLocalSet('companion-v2-lite-room-3d',next?'1':'0');
    updateAppearance();
    if(changed){
      if(next){
        if(!arrangementDraft)disposeStage();
        if(rootEl?.dataset)rootEl.dataset.roomReady='';
      }else if(!arrangementDraft&&!stageMounted&&$('[data-voxel-room]')){
        mountStage();
      }
      armHomeAgendaClock();
      if(typeof renderShellSide==='function')renderShellSide();
      if(typeof updateFurnitureDirectory==='function')updateFurnitureDirectory();
    }
    window.CompanionProduct?.displayPreferencesChanged?.();
    return litePerformanceMode;
  },
};
function navHref(next,tab='',subtab=''){
  const path='#'+next+(tab&&tab!=='home'&&tab!=='host'?'/'+tab:'');
  const nested=next==='manage'&&tab==='governance'&&subtab&&subtab!=='profile'
    ||next==='manage'&&tab==='models'&&subtab&&subtab!=='fn'&&MODEL_TABS.includes(subtab)
    ||next==='manage'&&tab==='expression'&&subtab
    ||next==='manage'&&tab==='learning'&&subtab
    ||next==='manage'&&tab==='maintenance'&&subtab&&subtab!=='overview'
    ||next==='manage'&&tab==='data'&&['storage','tuning','backup','migration','port','layers'].includes(subtab)
    ||next==='life'&&tab==='diary'&&subtab&&subtab!=='archive';
  return nested?path+'/'+subtab:path;
}
function navLink([next,tab,icon,label],extra=''){
  const active=route===next&&(next==='life'?lifeTab===tab:next==='manage'?manageTab===tab:true);
  return `<a href="${navHref(next,tab)}" class="${extra?extra+'nav-link':'rail-link'} ${active?'active':''}" ${next==='manage'&&!extra?`data-manage-tab="${tab}"`:''} ${active?'aria-current="page"':''} title="${label}">${I(icon)}<span>${label}</span></a>`;
}
function navigationButton([next,tab,icon,label]){
  const active=route===next&&(next==='life'?lifeTab===tab:next==='manage'?manageTab===tab:true);
  return `<button data-nav-route="${next}" data-nav-tab="${tab}" class="navigation-link ${active?'active':''}" ${active?'aria-current="page"':''}>${I(icon)}<span>${label}</span></button>`;
}
/* 「全部功能」浮层的内容：直接复用左栏分组（window.CompanionShell.railGroups），
   再加一组左栏放不下的二级页（用户、群聊）。以前这里读的是 navGroups，
   那是另一套分组和另一套名字。 */
function isSimplePrivateView(){
  return product.viewMode?.()==='simple_private';
}
function keepsGroupInSimplePrivate(){
  return product.simplePrivateShowGroup?.()===true;
}
function keepsActionInSimplePrivate(){
  return lastCepPendingDetail.pendingCount>0||window.CompanionShell?.section==='action';
}
function navigationGroups(){
  const groups=[];
  const simplePrivate=isSimplePrivateView();
  const simplePrivateShowGroup=keepsGroupInSimplePrivate();
  const simplePrivateShowAction=keepsActionInSimplePrivate();
  const rail=window.CompanionShell?.railGroups?.({simplePrivate,simplePrivateShowGroup,simplePrivateShowAction,...railLayoutParams()})||[];
  for(const [title,items] of rail){
    groups.push([title,items.map(item=>item.view
      ?['life',item.id,item.icon,item.label]
      :['manage',item.id,item.icon,item.label])]);
  }
  const directoryLinks=[['manage','identity-people','users-round','用户']];
  if(!simplePrivate||simplePrivateShowGroup)directoryLinks.push(['manage','identity-groups','messages-square','群聊']);
  groups.push(['人物与群聊',directoryLinks]);
  return groups;
}
function navigationMarkup(){
  const groups=navigationGroups();
  const known=new Set(groups.flatMap(([,items])=>items.map(([next,tab])=>`${next}:${tab}`)));
  /* 旧列表里还有几项现在既不在左栏也不在上面这一组（例如「家具与能力」），
     保留它们，避免删掉仍然可用的入口。 */
  const extras=navItems.map(([next,tab,icon,label])=>[next,tab,icon,label])
    .filter(([next,tab])=>!known.has(`${next}:${tab}`)&&!isCollapsedBySimplePrivate(tab));
  if(extras.length)groups.push(['其他入口',extras]);
  return groups.map(([group,items])=>`<section class="navigation-group"><h2>${group}</h2>${items.map(navigationButton).join('')}</section>`).join('')
    +`<section class="navigation-group"><h2>功能地图</h2>${navigationButton(['manage','all','layout-grid','全部功能地图'])}</section>`;
}
function navigationDestination(next,tab='',subtab=''){
  if(next==='library'||next==='activities'||next==='manage'&&tab==='capabilities'){
    next='life';tab='directory';
  }
  if(next==='people'){next='manage';tab='identity';}
  if(next==='memories'){next='manage';tab='memory';}
  if(next==='manage'){
    if(tab==='learning'&&subtab==='skills')subtab='chain';
    const aliases={semantic:['manage','perception'],persona:['manage','governance','questionnaire'],
      knowledge:['manage','governance','knowledge'],growth:['manage','learning','chain'],
      base:['life','diary'],state:['life','state'],reply:['manage','expression'],preferences:['manage','contact']};
    if(aliases[tab]){
      const alias=aliases[tab];
      [next,tab]=alias;subtab=alias[2]||subtab;
    }
  }
  if(next==='life'){
    if(tab==='schedule')tab='state';
    if(['archive','reading','sleep','receipts'].includes(tab)){subtab=tab;tab='diary';}
    tab=lifeTabs.some(item=>item[0]===tab)?tab:'home';
    subtab=tab==='diary'?(['archive','reading','sleep','receipts'].includes(subtab)?subtab:'archive')
      :tab==='state'&&['energy','health','hunger','sleep','cycle','busy','location','mood','planning','weather','datetime','patrol','presentation'].includes(subtab)?subtab
        :'';
  }else if(next==='manage'){
    tab=manageTabs.some(item=>item[0]===tab)?tab:'host';
    subtab=tab==='learning'?(['overview','strategy','review','chain','expression','behavior','semantic','reflection'].includes(subtab)?subtab:'overview')
      :tab==='models'?(MODEL_TABS.includes(subtab)?subtab:'fn')
      :tab==='decision'?(['overview','laya','response','tempo','safety','guard','group'].includes(subtab)?subtab:'')
      :tab==='expression'?(['text','segment','style','cleanup','voice','components','checks','timing','platform','reaction','group'].includes(subtab)?subtab:'')
      :tab==='maintenance'?(['diagnostics','delivery','reply-diagnostics','cache','efficiency','recent','prompts','system-prompts','logs','patrol','delivery-audit','soul-sandbox','context-editor'].includes(subtab)?subtab:'')
        :tab==='data'?(['storage','tuning','backup','migration','port','layers'].includes(subtab)?subtab:'storage')
        :tab==='memory'?(['records','settings'].includes(subtab)?subtab:'')
        :tab==='perception'?(['environment','models','news','screen','balance','recall','injection'].includes(subtab)?subtab:'')
        :tab==='governance'&&['profile','relationship','questionnaire','knowledge'].includes(subtab)?subtab:'profile';
  }else{next='life';tab='home';subtab='archive';}
  return {next,tab,subtab};
}
/* 二级状态里可以进地址栏的那几个：记忆的记录/设置、感知的配置分段、
   状态页打开的功能图块。其余页内状态（工作台分段等）不进 URL。 */
function secondarySubtab(){
  try{
    if(route==='manage'&&manageTab==='memory')return memoryWorkspaceRoute==='settings'?'settings':'';
    if(route==='manage'&&manageTab==='perception'){
      const tab=document.querySelector?.('.perception-config-nav [data-perception-tab][aria-selected="true"]');
      return (tab?.dataset?.perceptionTab||'').replace(/^config-/,'');
    }
    if(route==='life'&&lifeTab==='state')
      return document.querySelector?.('#state-feature-detail')?.dataset?.stateConfigFeature||'';
  }catch{}
  return '';
}
function currentNavigationHref(){
  const expressionRoute=manageTab==='expression'
    ?replyPane||({"expression-platform":"platform","expression-reaction":"reaction",
      "expression-group":"group"}[expressionModule]||'')
    :'';
  const subtab=route==='life'
    ?(lifeTab==='state'?secondarySubtab():lifeWorkspaceTab)
    :manageTab==='models'?modelsPane
      :manageTab==='expression'?expressionRoute
        :manageTab==='learning'?learningTab
          :manageTab==='maintenance'?maintenancePane
            :manageTab==='data'?dataPane
              :manageTab==='memory'?secondarySubtab()
                :manageTab==='perception'?secondarySubtab():selfPane;
  return navHref(route,route==='life'?lifeTab:manageTab,subtab);
}
function pageLeaveDecision(){
  if(window.CompanionStatePage?.canLeave?.()===false)return false;
  /* 所有导航统一在这里确认，避免点击守卫和路由守卫重复询问。
     注意天气源页的 canLeave 可能是 Promise：必须把它原样接下去，
     不能在同步分支里丢掉，否则「等用户在页内确认」会变成立即放行。 */
  const confirmDrafts=()=>{
    const pending=dirtyDrafts();
    return pending.length?confirmDirtyDrafts(pending):true;
  };
  const weather=window.CompanionWeatherSourcePage?.canLeave?.()??true;
  if(weather&&typeof weather.then==='function')return Promise.resolve(weather).then(ok=>ok?confirmDrafts():false);
  if(weather===false)return false;
  return confirmDrafts();
}
product.setSelectionGuard?.(pageLeaveDecision);
function restoreNavigationPath(){
  const href=currentNavigationHref();
  if(location.hash!==href){try{history.replaceState(null,'',href);}catch{}}
}
function afterPageLeave(ticket,continuation){
  let decision;
  try{decision=pageLeaveDecision();}catch{return false;}
  if(decision===false){restoreNavigationPath();return false;}
  if(decision&&typeof decision.then==='function'){
    return Promise.resolve(decision).then(allowed=>{
      if(ticket!==navigationIntent)return false;
      if(!allowed){restoreNavigationPath();return false;}
      return continuation();
    },()=>{
      if(ticket===navigationIntent)restoreNavigationPath();
      return false;
    });
  }
  return continuation();
}
function navigate(next,tab,subtab='',{replace=false,scroll=true}={}){
  cancelActiveSearchScrollAnchor();
  const ticket=++navigationIntent;
  if(next==='library'||next==='activities'){furnitureFilter='extensions';furnitureQuery='';}
  const destination=navigationDestination(next,tab,subtab),shell=window.CompanionShell;
  const href=navHref(destination.next,destination.tab,destination.subtab);
  const routeNeed=routeAssetsForDestination(destination);
  const assetsReady=areRouteAssetsReady(routeNeed.bundles,routeNeed.styles);
  const memorySubtabChanging=destination.next==='manage'&&destination.tab==='memory'&&destination.subtab&&destination.subtab!==memoryWorkspaceRoute;
  const decisionSubtabChanging=destination.next==='manage'&&destination.tab==='decision'&&Boolean(destination.subtab)
    &&window.CompanionDecisionPage?.currentView?.()!==destination.subtab;
  const same=navigationInitialized&&currentNavigationHref()===href&&!shell?.furniture&&!memorySubtabChanging&&!decisionSubtabChanging
    &&assetsReady
    &&(destination.next==='manage'?shell?.section===destination.tab
      :!shell?.section&&shell?.view===(destination.tab==='home'?null:destination.tab));
  const inPlaceModelsTab=navigationInitialized&&assetsReady&&!shell?.furniture&&route==='manage'&&manageTab==='models'&&shell?.section==='models'
    &&destination.next==='manage'&&destination.tab==='models'
    &&typeof window.CompanionModelsPage?.selectTab==='function'&&Boolean(document.querySelector?.('#modelWorkspace'));
  const inPlaceDecisionView=navigationInitialized&&assetsReady&&!shell?.furniture&&route==='manage'&&manageTab==='decision'&&shell?.section==='decision'
    &&destination.next==='manage'&&destination.tab==='decision'&&Boolean(destination.subtab)
    &&typeof window.CompanionDecisionPage?.setView==='function'&&Boolean(document.querySelector?.('#decisionWorkspace'));
  const runPostCommit=()=>{
    /* 二级状态（感知分段、状态页图块）不在渲染函数里，渲染完再切一次，
       这样从地址栏进来也能落到同一屏。 */
    if(!same&&!inPlaceDecisionView&&destination.next==='manage'&&destination.tab==='perception'&&destination.subtab)
      requestAnimationFrame(()=>activatePerceptionTab('config-'+destination.subtab,{scroll:false}));
    if(!same&&!inPlaceDecisionView&&destination.next==='manage'&&destination.tab==='understanding'&&destination.subtab)
      requestAnimationFrame(()=>window.CompanionUnderstandingPage?.select?.(destination.subtab));
    if(!same&&!inPlaceDecisionView&&destination.next==='manage'&&destination.tab==='decision'&&destination.subtab)
      requestAnimationFrame(()=>window.CompanionDecisionPage?.setView?.(destination.subtab));
    if(!same&&!inPlaceDecisionView&&destination.next==='manage'&&destination.tab==='contact'&&destination.subtab)
      requestAnimationFrame(()=>document.querySelector(`#contactWorkspace [data-view="${destination.subtab}"]`)?.click());
    if(!inPlaceDecisionView&&destination.next==='life'&&destination.tab==='state'&&destination.subtab)
      requestAnimationFrame(()=>window.CompanionStatePage?.openFeature?.(destination.subtab));
    if(scroll&&!same&&!inPlaceModelsTab&&!inPlaceDecisionView)window.scrollTo({top:0,behavior:'instant'});
  };
  const commit=()=>{
    closeDetail();route=destination.next;
    if(route==='life'){
      lifeTab=destination.tab;lifeWorkspaceTab=destination.subtab;
      if(lifeTab==='home'){
        shell?.selectSection(null);shell?.selectView(null);shell?.selectFurniture(null);
      }else shell?.selectView(lifeTab);
    }else{
      manageTab=destination.tab;
      if(manageTab==='models')modelsPane=MODEL_TABS.includes(destination.subtab)?destination.subtab:'fn';
      maintenancePane=manageTab==='maintenance'?destination.subtab:'';
      if(manageTab==='data')dataPane=destination.subtab;
      selfPane=manageTab==='governance'?destination.subtab:'profile';
      replyPane=manageTab==='expression'&&destination.subtab!=='platform'?destination.subtab:'';
      if(manageTab==='memory'&&destination.subtab)memoryWorkspaceRoute=destination.subtab;
      if(manageTab==='expression'&&destination.subtab)
        expressionModule=({voice:'expression-voice',platform:'expression-platform',reaction:'expression-reaction',
          timing:'expression-text',segment:'expression-text',style:'expression-text',cleanup:'expression-text',
          components:'expression-platform',checks:'expression-platform',group:'expression-group',text:'expression-text'})[destination.subtab]||'expression-text';
      else if(manageTab==='expression')expressionModule='expression-text';
      if(manageTab==='learning')learningTab=destination.subtab;
    }
    try{
      if(replace)history.replaceState(null,'',href);
      else if(location.hash!==href)history.pushState(null,'',href);
    }catch{}
    if(inPlaceModelsTab){
      window.CompanionModelsPage.selectTab(modelsPane,{notify:false});
      navigationInitialized=true;
    }else if(inPlaceDecisionView){
      window.CompanionDecisionPage.setView(destination.subtab);
      navigationInitialized=true;
    }else if(!same){render();navigationInitialized=true;}
    if(!assetsReady){
      return ensureRouteAssets(routeNeed.bundles,{styles:routeNeed.styles}).then(()=>{
        if(ticket!==navigationIntent)return false;
        render();
        navigationInitialized=true;
        runPostCommit();
        return true;
      },error=>{
        console.warn('[陪伴小屋] 子页资源加载失败',error);
        if(ticket===navigationIntent){
          paintRouteLoadError(route==='memories'?$('#main'):$('#shellPanel'),error);
        }
        return false;
      });
    }
    runPostCommit();
    return true;
  };
  const decisionViewSame=inPlaceDecisionView&&window.CompanionDecisionPage?.currentView?.()===destination.subtab;
  if(same||inPlaceModelsTab||decisionViewSame){return commit();}
  return afterPageLeave(ticket,commit);
}
/* Cross-page modules and workspace iframes use this public entry point. */
window.navigate = navigate;
function navigateToReplySection(next,tab,subtab,section){
  const navigation=navigate(next,tab,subtab);
  if(navigation&&typeof navigation.then==='function'){
    return navigation.then(allowed=>{if(allowed)requestAnimationFrame(()=>window.CompanionReplyPage?.selectSection?.(section,{scroll:true}));return allowed;});
  }
  if(navigation)requestAnimationFrame(()=>window.CompanionReplyPage?.selectSection?.(section,{scroll:true}));
  return navigation;
}
function onModelsTabChange(tab){
  if(route!=='manage'||manageTab!=='models'||!MODEL_TABS.includes(tab))return;
  modelsPane=tab;
  const href=navHref('manage','models',modelsPane);
  try{if(location.hash!==href)history.pushState(null,'',href);}catch{}
}
let maintenanceCacheSurface='telemetry';
function syncMaintenanceCacheSurface(view){
  const isCache=view==='cache';
  const page=$('.maintenance-page');
  if(page)page.dataset.cacheSurface=isCache?maintenanceCacheSurface:'';
  const switcher=$('#cacheSurfaceSwitch');
  if(switcher){
    switcher.hidden=!isCache;
    for(const btn of $$('[data-cache-surface-btn]',switcher)){
      const active=btn.dataset.cacheSurfaceBtn===maintenanceCacheSurface;
      btn.setAttribute('aria-pressed',active?'true':'false');
    }
  }
  const kvCompactionHost=$('#kvCompactionWorkspace');
  if(kvCompactionHost)kvCompactionHost.hidden=!isCache;
  const tokenCacheHost=$('#tokenCacheDashboardWorkspace');
  if(tokenCacheHost){
    const showTelemetry=isCache&&maintenanceCacheSurface==='telemetry';
    tokenCacheHost.hidden=!showTelemetry;
    window.CompanionTokenCachePanel?.setView?.(showTelemetry?'cache':'');
  }
}
function onMaintenanceViewChange(view){
  if(route!=='manage'||manageTab!=='maintenance')return;
  maintenancePane=view==='overview'?'':view;
  const href=navHref('manage','maintenance',maintenancePane);
  try{if(location.hash!==href)history.pushState(null,'',href);}catch{}
  $('#shellNav [data-shell-section="maintenance"]')?.setAttribute('aria-pressed','true');
  syncMaintenanceCacheSurface(view);
}
function scrollToPageAnchor(id){
  if($$('[data-expression-panel]').some(panel=>panel.dataset.expressionPanel===id)){
    activateExpressionModule(id);
  }
  const target=id==='main'?$('#shellPanel:not([hidden])')||$('#stageScene'):document.getElementById(id);
  if(!target)return false;
  for(let parent=target.parentElement;parent;parent=parent.parentElement){
    if(parent.tagName==='DETAILS')parent.open=true;
  }
  const reduced=state.reduceMotion||matchMedia('(prefers-reduced-motion: reduce)').matches;
  target.scrollIntoView({behavior:reduced?'instant':'smooth',block:'start'});
  if(!target.hasAttribute('tabindex'))target.tabIndex=-1;
  target.focus({preventScroll:true});
  return true;
}
function syncFromHash(){
  const rawHash=location.hash.slice(1);
  const qIndex=rawHash.indexOf('?');
  const hash=qIndex>=0?rawHash.slice(0,qIndex):rawHash;
  const hashQuery=qIndex>=0?rawHash.slice(qIndex+1):'';
  if(hash&&!hash.includes('/')&&!['life','manage','people','memories','library','activities'].includes(hash)
    &&scrollToPageAnchor(hash)){
    try{history.replaceState(null,'',currentNavigationHref());}catch{}
    return;
  }
  const deepLink=parseCepDeepLinkParams(hashQuery);
  if(deepLink){
    return openCepDeepLink(deepLink,{replace:true});
  }
  const [next,tab,subtab]=hash.split('/');
  return navigate(next,tab,subtab,{replace:true,scroll:false});
}
/* 页标题展示当前小屋角色；切换入口位于小屋与浮动卡片。 */
function pageHeading(title,subtitle,extra='',showRole=false){return `<div class="page-heading"><div class="page-heading-copy"><div class="title-line"><h1>${escapeHTML(title)}</h1>${showRole?`<span class="role-badge">${roleName()}</span>`:''}</div>${subtitle?`<p class="subtitle">${escapeHTML(subtitle)}</p>`:''}</div>${extra}</div>`;}
function publishCatalogSnapshot(){
  try{
    const bridge=window.CompanionProduct;
    const targets=bridge?.targets?.()||[];
    const roles=targets.flatMap(target=>Array.isArray(target.roles)?target.roles:[]);
    const snapshot={updatedAt:Date.now(),state:hostConnection.state,label:hostConnection.label,
      detail:hostConnection.detail,targets:targets.length,roles:roles.length,
      private_targets:targets.filter(target=>target.scope_kind==='private').length,
      group_targets:targets.filter(target=>target.scope_kind==='group').length};
    safeLocalSet('companion-catalog-snapshot',JSON.stringify(snapshot));
  }catch{}
}
function updateHostChrome(){
  hostConnection=product.connection();product.renderScope(configSnapshot.identity?.botName||'陪伴');
  publishCatalogSnapshot();
  const badge=$('[data-host-badge]');
  if(badge){badge.className=`preview-badge host-${hostConnection.state}`;badge.innerHTML=`<span class="host-dot"></span><span class="host-label">${escapeHTML(hostConnection.label)}</span>`;badge.title=hostConnection.detail;}
  const footer=$('[data-host-status]');
  if(footer)footer.innerHTML=`<span class="footer-dot"></span>${escapeHTML(hostConnection.detail)}`;
  updateRailBrand();
}
/* 图源合同：image 扩展可用且给出真实的 outfit_image / cover 时显示穿搭图；
   没有图片时保留陪伴小屋品牌入口。 */
function outfitImageSrc(){
  const provider=integrationProvider('image');
  if(!provider||!['connected','degraded'].includes(provider.integration_state))return null;
  const source=[provider.outfit_image,provider.cover].find(value=>typeof value==='string'&&value.trim());
  return source?.trim()||null;
}
function updateRailBrand(){
  const brand=$('#railBrand');if(!brand)return;
  const src=outfitImageSrc();
  if(brand.dataset.outfitSource===(src||''))return;
  brand.dataset.outfitSource=src||'';
  if(src===null){
    const wasOutfit=brand.classList.contains('rail-outfit');
    brand.classList.remove('rail-outfit');
    if(wasOutfit||!brand.querySelector('.brand-symbol')){
      const brandState=window.CompanionBrandIcon?.state?.();
      const hasCustom=Boolean(brandState?.custom&&brandState?.data_url);
      brand.innerHTML=hasCustom
        ?'<span class="brand-symbol has-custom-icon"></span><span>陪伴小屋</span>'
        :`<span class="brand-symbol">${I('house')}</span><span>陪伴小屋</span>`;
      if(!hasCustom)icons(brand);
    }
    window.CompanionBrandIcon?.applyToDom?.({skipIfUnchanged:true});
    return;
  }
  brand.classList.add('rail-outfit');
  brand.innerHTML=`<img src="${escapeHTML(src)}" alt="当前穿搭图">`;
  icons(brand);
}
function integrationProvider(id){return integrationSnapshot?.extensions?.find(item=>item.capability_id===id)
  || integrationSnapshot?.providers?.find(item=>item.capability_id===id)||null;}
function integrationExtension(id){return integrationSnapshot?.extensions?.find(item=>item.capability_id===id)||null;}
function integrationStateCopy(id){
  const provider=integrationProvider(id);
  if(!provider)return null;
  return ({connected:['原生拓展已运行',''],assembled:['已装配 · 等待运行','amber'],unassembled:['待装配','gray'],degraded:['状态待检查','amber'],installed:['已安装 · 尚未加载','amber'],missing:['未安装','gray']})[provider.integration_state]||['状态未知','amber'];
}
async function probeHost(){
  await product.connect(onProductChanged);
  void followConfigurationLink().catch(()=>toast('无法定位指定设置，请在小屋中选择。'));
  void refreshCepPendingBadge(false);
  void window.CompanionBrandIcon?.load?.();
  /* 旧版配置识别不应要求用户先找到「开始使用」。接入主页面后先轻量只读探测；
     仅在检测到未配置的旧版资料时才按需加载 setup 分包弹出接续确认。 */
  const runStartupUpgradePrompt=async()=>{
    if(window.CompanionSetup?.promptUpgradeAtStartup){
      await window.CompanionSetup.promptUpgradeAtStartup(async upgrade=>{
        await window.CompanionSetup.continueUpgrade(upgrade);
      });
      return;
    }
    if(!product?.hosted?.()||typeof product.request!=='function')return;
    let status;
    try{status=await product.request('GET','setup/status');}
    catch{return;}
    const upgrade=status?.upgrade;
    if(!upgrade?.present||upgrade.configured)return;
    await ensureRouteAssets(['setup'],{styles:true});
    if(window.CompanionSetup?.promptUpgradeAtStartup){
      await window.CompanionSetup.promptUpgradeAtStartup(async found=>{
        await window.CompanionSetup.continueUpgrade(found);
      });
    }
  };
  void runStartupUpgradePrompt().catch(error=>{
    toast(error?.message||'配置接续失败，请在「开始使用」页查看状态后重试。');
    navigate('manage','setup');
  });
  if(window.CompanionMemoryCompanionHint){
    window.CompanionMemoryCompanionHint.subscribe(()=>renderShellSide());
    void window.CompanionMemoryCompanionHint.load().then(()=>renderShellSide());
  }
}
function onProductChanged(reason){
  if(reason?.kind==='browser-preferences'){updateHostChrome();if(reason.message)toast(reason.message);return;}
  if(reason?.kind==='display-preferences-error'){toast(reason.message||'外观偏好没有保存成功，请检查连接后重试。');return;}
  if(reason?.kind!=='state-refresh'&&reason?.kind!=='integration-refresh'&&reason?.kind!=='extension-cards-refresh'&&reason?.kind!=='world-globe-refresh')void loadRoomLayout();
  integrationSnapshot=product.manifest;
  if(arrangementDraft||reason?.kind==='host-mappings'&&($('.product-workspace-frame')||$('#legacyMigrationWorkspace'))){
    updateHostChrome();renderShellSide();return;
  }
  if(isEntrancePulling()){
    const kind=reason?.kind||'full';
    pendingEntranceUpdates.add(kind);
    if(kind==='state-refresh')renderHomeEnvironment();
    return;
  }
  if(reason?.kind==='world-globe-refresh'){
    syncWorldGlobeTelemetry();renderStageBar();return;
  }
  if(reason?.kind==='vitality-refresh'){
    renderShellSide();return;
  }
  if(reason?.kind==='extension-cards-refresh'){
    syncMountedStageIntegrations();renderStageBar();renderShellSide();return;
  }
  if(reason?.kind==='state-refresh'){
    if(stageMounted&&stageSignatureNow()!==stageSignature){syncMountedStageIntegrations();renderStageBar();}
    renderShellSide();renderHomeEnvironment();syncFurniturePanelStatus();return;
  }
  if(reason?.kind==='integration-refresh'){
    discardStalePerceptionPanelCache({unmount:false});
    syncMountedStageIntegrations();renderStageBar();renderShellSide();syncFurniturePanelStatus();
    const grid=$('#directoryGrid');if(grid)grid.innerHTML=directoryCards();
    window.CompanionNativeExtensionPanel?.refreshStatus();
    icons();
    return;
  }
  discardStalePerceptionPanelCache({unmount:false});
  render();
}
function updateVoxelTour(running){const button=$('[data-voxel-tour]');if(button){button.setAttribute('aria-pressed',String(running));button.querySelector('span').textContent=running?'停止巡游':'巡游';}}
function renderEnvironment(){return `<section class="environment-controls" aria-label="小屋环境"><div class="environment-label">小屋环境</div><div class="weather-options" role="group" aria-label="切换天气">${weatherModes.map(item=>`<button class="weather-option" data-weather="${item.id}" aria-pressed="${state.weather===item.id}" title="${item.name} · ${item.note}">${I(item.icon)}<span>${item.name}</span></button>`).join('')}</div><label class="scene-time-control">${I('clock-3')}<span class="sr-only">场景时段</span><select data-scene-time aria-label="场景时段"><option value="auto" ${state.sceneMode==='auto'?'selected':''}>跟随当地时间</option>${sceneTimes.map(([id,name])=>`<option value="${id}" ${state.sceneMode==='manual'&&state.scene===id?'selected':''}>${name}</option>`).join('')}</select>${I('chevron-down')}</label></section>`;}
function environmentSummary(value=state){const weather=weatherModes.find(item=>item.id===value.weather);return `${I(weather.icon)}${sceneTimes.find(item=>item[0]===value.scene)[1]} · ${weather.note}`;}
function syncEnvironment(value=state,{fromTheme=false}={}){
  const stage=$('.room-stage');if(stage){stage.className=`room-stage scene-${value.scene}`;stage.dataset.weather=value.weather;}
  const light=value.scene==='evening'?'dusk':value.scene;
  voxelController?.setLight(light);
  voxelController?.setAtmosphere({condition:value.weather});
  $$('button[data-weather]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.weather===value.weather)));
  const select=$('[data-scene-time]');if(select)select.value=state.sceneMode==='auto'?'auto':value.scene;
  saveRoomBootHint({scene:value.scene,weather:value.weather});
  if(stageMounted){
    /* 只同步场景/天气签名；作用域键与拓展家具变化留给对应刷新路径处理，
       不能在这里把新键或尚未同步的拓展签名提前记成“已挂载”。 */
    let prev=null;
    try{prev=JSON.parse(stageSignature);}catch{}
    if(prev&&prev.key===layoutKey()){
      stageSignature=JSON.stringify({...prev,scene:state.scene,weather:state.weather});
    }
  }
  const summary=$('[data-weather-summary]');if(summary){summary.innerHTML=environmentSummary(value);icons(summary);}
  /* 通知外观层：小屋光照变了。开了「跟随光照」才会切主题，
     且光照明暗真的变了才动（同一时段内反复渲染不该触发切换）。
     由主题驱动的那一跳不再回告，避免与 syncLightFromTheme 成环。 */
  if(fromTheme)return;
  const followed=product.syncLight(light);
  /* 跟随光照换了主题：让外观页自己重渲染。
     旧写法是去刷新 [data-appearance-inline] 那个内联容器，而新外观页是独立模块、
     没有那个容器，所以这一跳改成通知它。它自己会读 product.appearance() 取新值，
     不在这里重算——主题-光照的映射只有 theme.js 一份。 */
  if(followed)notifyAppearanceChanged();}
/* 反方向：用户直接换了主题，小屋跟着换光照。
   主题 → 光照的对应写在 theme.js 注册表里，页面不重复这份映射。

   注意这里传 fromTheme=true 给 syncEnvironment，让那一跳不再回告外观层。
   否则会成环：主题→场景→syncLight→主题…虽然有「已一致就返回」的守卫能收敛，
   但那是靠状态巧合，不是靠结构，改错一个守卫就会无限循环。 */
function syncLightFromTheme(theme){
  const wanted=product.lightOf(theme);
  if(!wanted||!sceneTimes.some(item=>item[0]===wanted))return;
  /* 注册表用的是 day/dusk/night/dawn，小屋的场景名是 evening 而非 dusk。 */
  const scene=wanted==='dusk'?'evening':wanted;
  if(state.scene===scene)return;
  state.scene=scene;state.sceneMode='manual';syncEnvironment(state,{fromTheme:true});persist();
}
function showVoxelFallback(mount){mount.classList.add('voxel-scene-failed');mount.innerHTML=`<div class="voxel-fallback"><span>体素小屋暂时无法显示</span><small>可以重试加载，或从下方家具目录打开全部内容。</small><div class="voxel-fallback-actions"><button class="button" data-voxel-retry>重新加载</button><button class="button primary" data-home-section="furniture">打开家具目录</button></div></div>`;$$('.voxel-action,[data-locate-furniture]').forEach(button=>button.disabled=true);}
const WORLD_GLOBE_STATION_DEFAULT='ext-000000000000000000000003';
/* 方案 A：未接入外部世界扩展时默认优雅展示离线天文昼夜体素地球仪，用户也可在布置房间中一键收纳。 */
const AMBIENT_GLOBE_WHEN_OFFLINE=true;
function primaryWorldProvider(){
  return typeof product.primaryWorldProvider==='function'?product.primaryWorldProvider():null;
}
function hasActiveWorldProvider(){
  return Boolean(primaryWorldProvider());
}
function worldGlobeStationId(){
  const prov=primaryWorldProvider();
  const custom=prov?.furniture?.station_id;
  return typeof custom==='string'&&/^ext-[0-9a-f]{24}$/.test(custom)?custom:WORLD_GLOBE_STATION_DEFAULT;
}
function worldGlobeDirectoryEntry(){
  const prov=primaryWorldProvider();
  if(!prov&&!AMBIENT_GLOBE_WHEN_OFFLINE)return null;
  const station=worldGlobeStationId();
  const title=prov?(prov.furniture?.label||prov.display_name||prov.title||'世界地球仪'):'世界地球仪';
  const subtitle=prov?(prov.subtitle||'已连接外部世界扩展，点击前往探索'):'离线天文昼夜仪 · 可接入外部世界扩展';
  const accent=prov?.furniture?.accent&&/^#[0-9a-f]{6}$/i.test(prov.furniture.accent)?prov.furniture.accent:'#4e8da8';
  return {
    id:'world-globe',
    station,
    model:'globe',
    accent,
    icon:'globe-2',
    name:title,
    text:subtitle,
    detail:'world-globe',
    group:prov?'external':'base',
    color:'green',
    worldGlobe:true,
    connected:Boolean(prov),
    provider:prov,
  };
}
function activeDirectory(){
  const globe=hasActiveWorldProvider()?worldGlobeDirectoryEntry():null;
  return globe?[...directory,globe]:directory;
}
function stageFurnitureDirectory(){
  const globe=worldGlobeDirectoryEntry();
  return globe?[...directory,globe]:directory;
}
function parseSafeActionQuery(raw){
  if(typeof raw!=='string')return null;
  const trimmed=raw.trim().replace(/^\?/,'');
  if(!trimmed||trimmed.length>96||/[<>'"\\#\s:]|\.\.|\/\//.test(trimmed))return null;
  const out={};
  let count=0;
  for(const part of trimmed.split('&')){
    if(!part)continue;
    const eq=part.indexOf('=');
    if(eq<=0)return null;
    let k='',v='';
    try{k=decodeURIComponent(part.slice(0,eq)).trim();v=decodeURIComponent(part.slice(eq+1)).trim();}catch(_){return null;}
    if(!/^[A-Za-z][A-Za-z0-9_-]{0,31}$/.test(k)||!/^[A-Za-z0-9_.-]{1,48}$/.test(v))return null;
    out[k]=v;
    if(++count>4)return null;
  }
  return count?out:null;
}
function formatGlobeLocation(primary){
  if(!primary||typeof primary!=='object')return '';
  const base=String(primary.label||primary.region||'').trim();
  const sub=String(primary.sub_label||'').trim();
  if(base&&sub&&!base.includes(sub))return `${base} · ${sub}`;
  return base||sub;
}
function formatGlobeDistance(tele){
  const peer=tele?.companion_peer;
  if(tele?.arc?.same_city||peer?.co_present)return '同城共处';
  const raw=tele?.arc?.distance_km??peer?.distance_km;
  if(raw===null||raw===undefined||raw==='')return '';
  const num=Number(raw);
  return Number.isFinite(num)&&num>=0?`${Math.round(num).toLocaleString()} km`:'';
}
function formatGlobeWeather(weather){
  if(!weather)return '';
  if(typeof weather==='string')return weather.trim();
  if(typeof weather==='object'){
    const label=typeof weather.label==='string'?weather.label.trim():'';
    const temp=weather.temp_c!==null&&weather.temp_c!==undefined&&weather.temp_c!==''&&Number.isFinite(Number(weather.temp_c))?`${Math.round(Number(weather.temp_c))}°C`:'';
    return [label,temp].filter(Boolean).join(' ');
  }
  return '';
}
function localAstronomicalSummary(){
  const now=new Date();
  const hh=String(now.getHours()).padStart(2,'0');
  const mm=String(now.getMinutes()).padStart(2,'0');
  const hour=now.getHours();
  const phase=hour>=5&&hour<8?'清晨晨曦':hour>=8&&hour<17?'白昼晴光':hour>=17&&hour<20?'黄昏暮色':'夜幕星火';
  let tz='';
  try{tz=Intl.DateTimeFormat().resolvedOptions().timeZone||'';}catch(_){}
  return {time:`${hh}:${mm}`,phase,tz:tz||'本地时区'};
}
function buildWorldGlobeTooltip(){
  const prov=primaryWorldProvider();
  const wg=typeof product.worldGlobe==='function'?product.worldGlobe():null;
  const tele=wg?.connected?wg.telemetry:null;
  if(!prov){
    const astro=localAstronomicalSummary();
    return {
      title:'世界地球仪',
      line1:`${astro.time} · ${astro.phase}`,
      line2:'离线天文昼夜模式 · 点击查看天光与时区',
      weatherText:'',
      actionLabel:'',
      connected:false,
    };
  }
  const title=String(prov.furniture?.label||prov.display_name||prov.title||'世界地球仪').trim();
  const primary=tele?.primary;
  const peer=tele?.companion_peer;
  const place=formatGlobeLocation(primary);
  const pWeather=formatGlobeWeather(primary?.weather);
  const distText=formatGlobeDistance(tele);
  const pPart=[place,pWeather,String(primary?.local_time||'').trim()].filter(Boolean).join(' · ');
  let line1=pPart||String(prov.display_name||prov.title||'已连接外部世界扩展').trim();
  if(place&&(peer?.label||peer?.region)){
    const peerLabel=String(peer.label||peer.region||'').trim();
    line1=`${place} ↔ ${peerLabel}${distText?` · ${distText}`:''}`;
  }
  const actionLabel=String(prov.furniture?.action_label||prov.action_label||'前往漫游').trim();
  const line2=pWeather&&peer?`${pWeather} · ${actionLabel} ↗`:`${actionLabel} ↗`;
  return {title,line1,line2,weatherText:pWeather,actionLabel,connected:true};
}
function showLegacyCrossPluginGuide(targetLabel,extraNote=''){
  const label=String(targetLabel||'对应插件页面').trim();
  const body=`<div class="world-globe-card">
    <p>${extraNote?`${escapeHTML(extraNote)}<br>`:''}当前宿主页面环境暂不支持跨插件一键直跳，请直接点击左侧导航栏中的「<strong>${escapeHTML(label)}</strong>」查看。</p>
    <div class="dialog-actions"><button type="button" class="button primary small" data-close-detail>知道了</button></div>
  </div>`;
  if(!openDetailDialog(label,body))toast(`请在宿主左侧栏点击「${label}」查看`);
}
function navigateExtensionRoute(rawRoute,{id='',supportsThemeSync=true,extraQuery=null,displayName='',liveSummary='',triggerEl=null}={}){
  const base=String(rawRoute||'').trim();
  if(!base)return false;
  const navQuery=typeof product.buildExtensionQuery==='function'
    ?product.buildExtensionQuery(extraQuery,{supportsThemeSync})
    :(extraQuery&&typeof extraQuery==='object'?{...extraQuery}:{});
  const targetRoute=typeof product.decorateExtensionRoute==='function'
    ?product.decorateExtensionRoute(base,{supportsThemeSync,extraQuery})
    :base;
  const cardId=String(id||'').trim();
  const fallbackNavigate=()=>{
    if(targetRoute.startsWith('/')||targetRoute.startsWith('#')){
      let sameOriginTop=false;
      try{
        sameOriginTop=Boolean(window.top&&window.top!==window&&window.top.location&&window.top.location.origin===window.location.origin);
      }catch(_){sameOriginTop=false;}
      const inCrossOriginFrame=Boolean(window.top&&window.top!==window&&!sameOriginTop);
      try{
        if(window.parent&&window.parent!==window&&typeof window.parent.postMessage==='function'){
          const postOrigin=sameOriginTop?window.location.origin:'*';
          window.parent.postMessage({type:'companion:navigate-extension',channel:'companion-extension',route:targetRoute,query:navQuery,id:cardId},postOrigin);
        }
      }catch(_){}
      if(inCrossOriginFrame){
        showLegacyCrossPluginGuide(displayName||'扩展页面',liveSummary);
        return;
      }
      try{
        if(targetRoute.startsWith('#')||targetRoute.startsWith('/#')){
          const hashTarget=targetRoute.startsWith('/#')?targetRoute.slice(1):targetRoute;
          if(sameOriginTop)window.top.location.hash=hashTarget;
          else window.location.hash=hashTarget;
          return;
        }
        if(sameOriginTop){window.top.location.href=targetRoute;return;}
        if(!window.top||window.top===window){window.location.href=targetRoute;return;}
        const opened=window.open(targetRoute,'_blank','noopener,noreferrer');
        if(!opened)showLegacyCrossPluginGuide(displayName||'扩展页面',liveSummary);
      }catch(_){
        showLegacyCrossPluginGuide(displayName||'扩展页面',liveSummary);
      }
    }else if(/^https?:\/\//i.test(targetRoute)){
      openExternalUrl(targetRoute,triggerEl);
    }
  };
  const pluginMatch=targetRoute.match(/^(?:\/?#)?\/plugin-(?:page|view)\/([^/?#]+)\/([^?#]+)/);
  const pluginView=window.AstrBotPluginView||window.AstrBotPluginPage||null;
  if(pluginMatch&&pluginView&&typeof pluginView.navigatePluginView==='function'){
    const safeDecode=part=>{try{return decodeURIComponent(part);}catch(_){return part;}};
    const pluginName=safeDecode(pluginMatch[1]);
    const pageName=safeDecode(pluginMatch[2]);
    try{
      const call=Object.keys(navQuery).length
        ?pluginView.navigatePluginView(pluginName,pageName,navQuery)
        :pluginView.navigatePluginView(pluginName,pageName);
      Promise.resolve(call).then(res=>{
        if(res===false||res?.ok===false||res?.supported===false||res?.navigated===false||(res?.code&&!res?.navigated)){
          fallbackNavigate();
        }
      },()=>fallbackNavigate());
      return true;
    }catch(_){
      fallbackNavigate();
      return true;
    }
  }
  fallbackNavigate();
  return true;
}
function openWorldGlobeEntry(triggerEl=null){
  const prov=primaryWorldProvider();
  const station=worldGlobeStationId();
  const reduced=Boolean(litePerformanceMode||state.reduceMotion||window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
  if(prov&&prov.route){
    const wg=typeof product.worldGlobe==='function'?product.worldGlobe():null;
    const tele=wg?.connected?wg.telemetry:null;
    const extraQuery=parseSafeActionQuery(tele?.primary?.action_route||tele?.action_route||'');
    const place=formatGlobeLocation(tele?.primary);
    const weather=formatGlobeWeather(tele?.primary?.weather);
    const liveSummary=[place?`此刻位于 ${place}`:'',weather].filter(Boolean).join(' · ');
    const go=()=>navigateExtensionRoute(prov.route,{
      id:prov.provider_id||prov.id||'world-globe',
      supportsThemeSync:prov.supports_theme_sync!==false,
      extraQuery,
      displayName:prov.display_name||prov.title||'世界扩展',
      liveSummary,
      triggerEl,
    });
    if(voxelController&&!reduced){
      voxelController.focus?.(station,{duration:.26});
      setTimeout(go,260);
    }else{
      go();
    }
    return true;
  }
  voxelController?.focus?.(station);
  showDetail('world-globe');
  return false;
}
function syncWorldGlobeTelemetry(){
  if(!voxelController)return;
  const station=worldGlobeStationId();
  const wg=typeof product.worldGlobe==='function'?product.worldGlobe():null;
  voxelController.setGlobeTelemetry?.(station,wg?.connected?wg.telemetry:null);
  const tooltip=buildWorldGlobeTooltip();
  voxelController.setStationLabels?.({[station]:{label:tooltip.title,richTooltip:tooltip}});
}
function openVoxelStation(id){
  const mount=$('[data-voxel-room]');if(mount){mount.tabIndex=-1;mount.focus({preventScroll:true});}
  const entry=stageFurnitureDirectory().find(item=>item.station===id||item.id===id);
  if(entry){openFurniture(entry.id);return;}
  if(['wardrobe','readingLamp','stool','rug'].includes(id))toast('这件家具用于房间陈设');
}
function openFurniture(id,triggerEl=null){
  const entry=stageFurnitureDirectory().find(item=>item.id===id);
  if(!entry)return;
  if(entry.worldGlobe){openWorldGlobeEntry(triggerEl);return;}
  if(entry.tab)navigate('life',entry.tab);else showDetail(entry.detail);
}
/* 「跳到首页某一块」。
 *
 * 旧结构里首页是一条长滚动页，三块内容各有一个 id（#home-overview /
 * #home-observation / #home-furniture），这个函数把视口滚到对应位置。
 * 新外壳里首页不再长滚，三块内容变成下方面板的三个视图——所以这里
 * 从「滚动」改成「切换面板视图」。
 *
 * 必须改而不是留着：id 已经不存在了，`$('#home-'+section)` 恒为 null，
 * 函数会静默返回。散落在深链接、搜索、家具卡片上的八处调用会全部失效，
 * 而且没有任何报错——点「能力目录」什么也不会发生。
 */
async function goHomeSection(section){
  const view={overview:null,observation:'observation',furniture:'directory'}[section];
  if(section!=='overview'&&!view)return;
  const allowed=await navigate('life',view||'home');
  if(!allowed)return;
  const body=$('.shell-panel-body');
  body?.scrollIntoView({behavior:state.reduceMotion||matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'start'});
}
function activeIntegrationFurniture(){
  return stageFurnitureDirectory().filter(item=>{
    if(!item.model)return false;
    if(item.worldGlobe)return Boolean(AMBIENT_GLOBE_WHEN_OFFLINE||hasActiveWorldProvider());
    const provider=item.cap&&product.capability(item.cap);
    if(integrationExtension(item.cap))return provider?.assembled===true;
    return !['removed','planned'].includes(state.modules[item.cap]);
  });
}
function activeIntegrationSignature(){
  return activeIntegrationFurniture()
    .map(item=>`${item.id}:${item.station}:${item.worldGlobe?(item.connected?'connected':'ambient'):(item.cap?capabilityStatus(item.cap)[0]:'')}`)
    .sort()
    .join(',');
}
function syncFurnitureScene(){
  if(!voxelController)return;
  const items=activeDirectory();
  const globeTooltip=buildWorldGlobeTooltip();
  voxelController.setFurnitureCatalog(activeIntegrationFurniture().map(item=>({
    id:item.station,
    label:item.worldGlobe?item.name:(item.name+' · '+capabilityStatus(item.cap)[0]),
    model:item.model,
    accent:item.accent,
    ...(item.worldGlobe?{richTooltip:globeTooltip}:{}),
  })));
  const layout=voxelController.getLayout();let changed=false;
  items.filter(item=>item.cap&&!item.model&&item.station).forEach(item=>{
    const piece=layout.items[item.station];if(!piece)return;
    const stored=state.roomLayouts[layoutKey()]?.items?.[item.station]?.stored===true;if(Boolean(piece.stored)!==stored){piece.stored=stored;changed=true;}
  });
  if(changed)voxelController.setLayout(layout);
  const labelEntries=items.filter(item=>item.station).map(item=>item.worldGlobe
    ?[item.station,{label:globeTooltip.title,richTooltip:globeTooltip}]
    :[item.station,item.name+(item.cap?' · '+capabilityStatus(item.cap)[0]:'')]);
  voxelController.setStationLabels(Object.fromEntries(labelEntries));
  syncWorldGlobeTelemetry();
}
function stageLayout(){
  const saved=state.roomLayouts[layoutKey()];
  // 角色布局到达前沿用本地主题，家具只从当前角色的布局读取。
  if(roomHouseStyles.includes(saved?.houseStyle))return saved;
  if(saved)return {...saved,houseStyle:state.roomHouseStyle};
  return state.roomHouseStyle==='classic'?null:{version:1,houseStyle:state.roomHouseStyle,items:{}};
}
function syncMountedStageIntegrations(signature=stageSignatureNow()){
  window.CompanionRoomAnimation?.sync();
  if(!voxelController||!stageMounted||arrangementDraft)return false;
  const prev=JSON.parse(stageSignature);
  const next=JSON.parse(signature);
  // 宿主首次接入后，目录和已保存的布局可能分两次到达。只在切换已有角色或窗口时重建。
  const connecting=!prev.scoped&&next.scoped;
  if(prev.role!==next.role||(!connecting&&prev.key!==next.key))return false;
  if(JSON.stringify(prev.layout)!==JSON.stringify(next.layout))voxelController.setLayout(next.layout);
  if(prev.scene!==next.scene)voxelController.setLight(next.scene==='evening'?'dusk':next.scene);
  if(prev.weather!==next.weather)voxelController.setAtmosphere({condition:next.weather});
  syncFurnitureScene();
  stageSignature=signature;
  return true;
}
/* === 外壳：小屋常驻 + 面板切换 ===
 *
 * 旧结构里小屋是 life/home 路由的内容，切到别的分区就会 dispose 控制器，
 * 回来再 mount 一次——相机位姿丢掉、加载成本重付。新结构把小屋提到外壳里，
 * 首次连接与布局回填都复用当前场景。切到另一个角色或窗口时重新挂载。
 *
 * 「选中的家具」与「选中的配置分区」是两个独立维度，各自记住：
 *   点家具 → 镜头飞过去 + 右栏换成它的状态 + 下方面板换成它的用途
 *   点左栏 → 下方面板换成配置编辑器（镜头不动，用户可能还想看着小屋改设置）
 * 但两者不能同时占着下方面板，所以选中其一会清掉另一个（见 shell.js）。
 */
let stageMounted=false;              // 小屋是否已挂载（首次之后不再重挂）
let shellUnsubscribe=null;           // shell 状态订阅
let stageSignature='';               // 已挂载时的场景签名，用于判断要不要重挂
let shellRenderedView=null;
let shellViewInitialized=false;

/* 小屋场景的签名。变化时同步布局、光照和拓展家具。
   刻意不含「选中的家具」——那只是相机移动，不该重挂场景。 */
function stageSignatureNow(){
  return JSON.stringify({
    key:layoutKey(),
    layout:stageLayout(),
    scene:state.scene,
    weather:state.weather,
    role:state.role,
    scoped:Boolean(product.roomLayoutScope?.()),
    activeIntegrations:activeIntegrationSignature(),
  });
}

function disposeStage(){
  entranceHandle?.skip();
  entranceHandle=null;
  voxelController?.dispose?.();
  voxelController=null;
  stageMounted=false;
  stageSignature='';
}
function refreshStageForScope(){
  if(!stageMounted||arrangementDraft)return;
  const signature=stageSignatureNow();
  if(signature===stageSignature||syncMountedStageIntegrations(signature))return;
  disposeStage();
  mountStage();
}

// The first full view and the lite editor share one request, including the host-rewritten URL.
let roomEngineLoad=null, stageLoading=false;
/* === 子页样式与路由脚本按需加载器 ===
 * 首屏只同步加载 home-bundle.css + 19 个小屋核心脚本；其余子页样式与脚本以
 * inert <template> 保存在 index.html 中，让 AstrBot 宿主透明改写 asset_token，
 * 在首次离开首页或打开搜索/布置/拓展面板时按依赖拓扑 DAG 去重加载。 */
const ROUTE_BUNDLE_DEPS=Object.freeze({
  'room-editor':[],
  'search':[],
  'shared':['search'],
  'native-extensions':['search'],
  'semantic':['shared'],
  'state':['shared'],
  'expression':['shared','semantic'],
  'decision':['shared','expression'],
  'models':['shared','native-extensions','decision'],
  'perception':['shared','semantic','native-extensions','state','models'],
  'memory':['shared'],
  'governance':['shared'],
  'contact':['shared','native-extensions','governance'],
  'learning':['shared','semantic','expression'],
  'output':['shared'],
  'maintenance':['shared'],
  'data':['shared'],
  'setup':['shared','expression','decision','state','models','memory','perception'],
  'phone':['shared','native-extensions','models'],
  'appearance':['shared'],
});
const SEARCH_PROVIDER_BUNDLES=Object.freeze([
  'expression','state','perception','memory','decision','models','maintenance','governance','learning','output','appearance',
]);
let subpageStylesLoaded=false;
let subpageStylesPromise=null;
const loadedRouteBundles=new Set();
const routeBundlePromises=new Map();
const loadedRouteScripts=new Set();
const routeScriptPromises=new Map();
let routeBundleRenderSuppressed=false;
let searchProvidersWarmStarted=false;
let searchRegistrySubscribed=false;

function bindSearchRegistryInvalidation(){
  if(searchRegistrySubscribed||!window.CompanionSearchRegistry?.onChange)return;
  searchRegistrySubscribed=true;
  window.CompanionSearchRegistry.onChange(()=>invalidateSearchCache());
}
function routeBundleTemplate(name){
  return document.querySelector?.(`template[data-route-bundle="${name}"]`)||null;
}
function isSubpageStylesReady(){
  if(subpageStylesLoaded)return true;
  if(!document.querySelector?.('template[data-subpage-style="subpages"]')){
    subpageStylesLoaded=true;
    return true;
  }
  return false;
}
function expandRouteBundles(names){
  const ordered=[];
  const visited=new Set();
  const visit=name=>{
    if(!name||visited.has(name))return;
    visited.add(name);
    for(const dep of ROUTE_BUNDLE_DEPS[name]||[])visit(dep);
    ordered.push(name);
  };
  for(const name of names||[])visit(name);
  return ordered;
}
function isRouteBundleReady(name){
  if(loadedRouteBundles.has(name))return true;
  if(!routeBundleTemplate(name)){
    loadedRouteBundles.add(name);
    return true;
  }
  return false;
}
function areRouteAssetsReady(bundles=[],needStyles=true){
  if(needStyles&&!isSubpageStylesReady())return false;
  return expandRouteBundles(bundles).every(isRouteBundleReady);
}
function routeAssetsForDestination(destination){
  if(!destination)return {bundles:[],styles:false};
  if(destination.next==='memories')return {bundles:['memory'],styles:true};
  if(destination.next==='life'){
    if(destination.tab==='state')return {bundles:['state'],styles:true};
    if(destination.tab==='diary')return {bundles:['shared'],styles:true};
    if(destination.tab==='extension')return {bundles:['shared','native-extensions','output'],styles:true};
    return {bundles:[],styles:false};
  }
  if(destination.next!=='manage')return {bundles:[],styles:false};
  const tab=destination.tab||'';
  if(tab==='all')return {bundles:['shared','expression','state','memory','perception'],styles:true};
  if(tab==='identity'||tab==='identity-people'||tab==='identity-groups'||tab==='identity-access'||tab==='identity-feelings')return {bundles:['shared'],styles:true};
  if(tab==='host'||tab==='help')return {bundles:['shared'],styles:true};
  if(tab==='mobile')return {bundles:['shared','native-extensions'],styles:true};
  if(tab==='action')return {bundles:['shared','decision'],styles:true};
  if(tab==='understanding')return {bundles:['shared','expression'],styles:true};
  if(tab==='data')return {bundles:destination.subtab==='migration'?['data','setup']:['data'],styles:true};
  if(tab in ROUTE_BUNDLE_DEPS)return {bundles:[tab],styles:true};
  return {bundles:['shared'],styles:true};
}
function routeAssetsForCurrentState(){
  if(route==='memories')return {bundles:['memory'],styles:true};
  const shell=window.CompanionShell;
  if(shell?.furniture==='calendar')return routeAssetsForDestination({next:'life',tab:'state'});
  if(shell?.section){
    const subtab=shell.section==='data'?dataPane:'';
    return routeAssetsForDestination({next:'manage',tab:shell.section,subtab});
  }
  if(shell?.view){
    return routeAssetsForDestination({next:'life',tab:shell.view,subtab:''});
  }
  return {bundles:[],styles:false};
}
function ensureSubpageStyles(){
  if(isSubpageStylesReady())return Promise.resolve(true);
  if(subpageStylesPromise)return subpageStylesPromise;
  const tpl=document.querySelector?.('template[data-subpage-style="subpages"]');
  const sources=[...(tpl?.content?.querySelectorAll?.('link[rel="stylesheet"]')||[])]
    .map(node=>node.getAttribute('href')||node.href)
    .filter(Boolean);
  if(!sources.length){
    subpageStylesLoaded=true;
    return Promise.resolve(true);
  }
  const requestAsset=window.CompanionProduct?.loadPageAsset;
  const anchor=document.querySelector?.('link[data-home-style]')||null;
  subpageStylesPromise=(async()=>{
    const marker=document.createComment('subpage-styles-end');
    if(anchor?.parentNode)anchor.after(marker);
    else document.head.appendChild(marker);
    const mountOne=source=>{
      const slot=document.createComment('subpage-style-slot');
      marker.before(slot);
      const load=url=>new Promise((resolve,reject)=>{
        const link=document.createElement('link');
        link.rel='stylesheet';
        link.href=url;
        link.dataset.subpageStyleLoaded='1';
        link.onload=()=>resolve(link);
        link.onerror=()=>{
          link.remove();
          const err=new Error('子页样式表加载失败');
          err.workspaceCode='bundle_request_failed';
          reject(err);
        };
        slot.before(link);
      });
      return (requestAsset?requestAsset(source,load):load(source)).finally(()=>slot.remove());
    };
    try{
      await Promise.all(sources.map(mountOne));
      subpageStylesLoaded=true;
      return true;
    }finally{
      marker.remove();
    }
  })().catch(error=>{
    subpageStylesPromise=null;
    throw error;
  });
  return subpageStylesPromise;
}
function loadRouteScript(source){
  if(loadedRouteScripts.has(source))return Promise.resolve(true);
  if(routeScriptPromises.has(source))return routeScriptPromises.get(source);
  const requestAsset=window.CompanionProduct?.loadPageAsset;
  const load=url=>new Promise((resolve,reject)=>{
    const script=document.createElement('script');
    script.src=url;
    script.async=false;
    script.dataset.routeBundleLoaded='1';
    script.onload=()=>{loadedRouteScripts.add(source);resolve(true);};
    script.onerror=()=>{
      script.remove();
      const err=new Error('页面模块加载失败');
      err.workspaceCode='bundle_request_failed';
      reject(err);
    };
    document.head.appendChild(script);
  });
  const pending=(requestAsset?requestAsset(source,load):load(source))
    .finally(()=>routeScriptPromises.delete(source));
  routeScriptPromises.set(source,pending);
  return pending;
}
function loadSingleRouteBundle(name){
  if(isRouteBundleReady(name))return Promise.resolve(true);
  if(routeBundlePromises.has(name))return routeBundlePromises.get(name);
  const tpl=routeBundleTemplate(name);
  const sources=[...(tpl?.content?.querySelectorAll?.('script[src]')||[])]
    .map(node=>node.getAttribute('src')||node.src)
    .filter(Boolean);
  if(!sources.length){
    loadedRouteBundles.add(name);
    return Promise.resolve(true);
  }
  const pending=(async()=>{
    for(const source of sources)await loadRouteScript(source);
    loadedRouteBundles.add(name);
    return true;
  })().catch(error=>{
    routeBundlePromises.delete(name);
    throw error;
  });
  routeBundlePromises.set(name,pending);
  return pending;
}
function ensureRouteAssets(bundles=[],{styles=true}={}){
  const ordered=expandRouteBundles(bundles);
  const missing=ordered.filter(name=>!isRouteBundleReady(name));
  const needStyles=Boolean(styles&&!isSubpageStylesReady());
  if(!missing.length&&!needStyles)return Promise.resolve(true);
  const preloads=[];
  if(typeof document.createElement==='function'&&document.head&&missing.length){
    for(const name of missing){
      const tpl=routeBundleTemplate(name);
      for(const node of tpl?.content?.querySelectorAll?.('script[src]')||[]){
        const href=node.getAttribute('src')||node.src;
        if(!href||loadedRouteScripts.has(href)||routeScriptPromises.has(href))continue;
        try{
          const link=document.createElement('link');
          link.rel='preload';
          link.as='script';
          link.href=href;
          document.head.appendChild(link);
          preloads.push(link);
        }catch{}
      }
    }
  }
  const styleTask=needStyles?ensureSubpageStyles():Promise.resolve(true);
  const scriptTask=(async()=>{
    for(const name of missing)await loadSingleRouteBundle(name);
  })();
  return Promise.all([styleTask,scriptTask]).then(()=>{
    if(missing.length){
      bindSearchRegistryInvalidation();
      invalidateSearchCache();
      routeBundleRenderSuppressed=true;
      try{window.dispatchEvent(new CustomEvent('companion:modules-ready',{detail:{bundles:missing}}));}
      catch{}
      finally{routeBundleRenderSuppressed=false;}
    }
    return true;
  }).finally(()=>{
    for(const link of preloads)try{link.remove();}catch{}
  });
}
function routeLoadingPanelMarkup(section,view){
  const title=section
    ?(manageTabs.find(([tid])=>tid===section)?.[2]||(section==='all'?'全部功能':'配置'))
    :({state:'状态',calendar:'生活挂历',diary:'日记与生活',extension:'拓展能力',directory:'家具与能力',observation:'生活观察'})[view]||'页面';
  const subtitle=section?(manageSubtitles[section]||'正在准备当前分区的模块与样式…'):'正在准备当前页面的模块与样式…';
  const icon=section?({help:'message-circle-question',phone:'smartphone',mobile:'link-2'})[section]||'settings-2':'settings-2';
  return panelHead(title,subtitle,icon,button('回到小屋','data-shell-home'))
    +`<div class="shell-panel-body"><div class="console-loading" role="status" aria-live="polite">正在加载「${escapeHTML(title)}」页面模块…</div></div>`;
}
function paintRouteLoadError(host,error){
  if(!host)return;
  const detail=escapeHTML(error?.message||'网络暂时不可用，请重试。');
  const body=host.querySelector?.('.shell-panel-body')||host;
  body.innerHTML=`<div class="empty-state" role="alert"><strong>页面模块加载失败</strong><p>${detail}</p><div class="dialog-actions"><button type="button" class="button primary small" data-route-bundle-retry>重新加载</button><button type="button" class="button small" data-shell-home>回到小屋</button></div></div>`;
  host.hidden=false;
  icons(host);
}
function retryCurrentRoute(){
  if(window.CompanionShell?.furniture)return chooseFurniture(window.CompanionShell.furniture);
  const expressionSubtab=manageTab==='expression'
    ?replyPane||({"expression-platform":"platform","expression-reaction":"reaction",
      "expression-group":"group"}[expressionModule]||'')
    :'';
  const currentSubtab=route==='life'?lifeWorkspaceTab:manageTab==='data'?dataPane:manageTab==='models'?modelsPane:manageTab==='learning'?learningTab:manageTab==='maintenance'?maintenancePane:manageTab==='governance'?selfPane:manageTab==='memory'?memoryWorkspaceRoute:manageTab==='expression'?expressionSubtab:'';
  return navigate(route,route==='life'?lifeTab:manageTab,currentSubtab,{replace:true,scroll:false});
}
function openRoomEditorWhenReady(station=''){
  if(typeof openRoomEditor==='function'){
    openRoomEditor(station);
    return Promise.resolve(true);
  }
  return ensureRouteAssets(['room-editor'],{styles:false}).then(()=>{
    if(typeof openRoomEditor==='function'){openRoomEditor(station);return true;}
    toast('布置工具暂时无法加载，请刷新页面后重试。');
    return false;
  },error=>{
    console.warn('[陪伴小屋] 布置工具加载失败',error);
    toast('布置工具加载失败，请检查连接后重试。');
    return false;
  });
}
window.CompanionRouteAssets={
  ensure:ensureRouteAssets,
  ensureStyles:ensureSubpageStyles,
  isReady:areRouteAssetsReady,
  loadedBundles:()=>[...loadedRouteBundles],
};

function loadRoomEngine(){
  if(window.PrivateCompanionHomeRoom3D)return Promise.resolve();
  if(roomEngineLoad)return roomEngineLoad;
  const template=document.querySelector('#roomEngine');
  const source=template?.content?.querySelector('script')?.getAttribute('src')
    ||document.querySelector('script[data-voxel-engine]')?.src;
  if(!source)return Promise.reject(new Error('房间布置资源尚未发布'));
  const load=url=>new Promise((resolve,reject)=>{
    const script=document.createElement('script');
    script.src=url;
    script.onload=()=>{
      document.documentElement.dataset.roomAsset='';
      if(window.PrivateCompanionHomeRoom3D)resolve();
      else reject(new Error('体素引擎未就绪'));
    };
    script.onerror=()=>{
      document.documentElement.dataset.roomAsset='';
      script.remove();
      reject(new Error('房间布置资源加载失败'));
    };
    document.head.appendChild(script);
  });
  const request=window.CompanionProduct?.loadPageAsset;
  roomEngineLoad=(request?request(source,load):load(source)).finally(()=>{roomEngineLoad=null;});
  return roomEngineLoad;
}
function mountVoxelScene(mount){
  if(!window.PrivateCompanionHomeRoom3D)throw new Error('体素场景资源未加载');
  voxelController=window.PrivateCompanionHomeRoom3D.mount(mount,{
    layout:stageLayout(),
    light:state.scene==='evening'?'dusk':state.scene,
    weather:state.weather,
    reducedMotion:roomMotionReduced(),
    onSelect:openVoxelStation,
    onResidentSelect:()=>window.CompanionRoomAnimation?.open?.(),
    onTourChange:updateVoxelTour,
    // room-editor.js loads after app.js. Resolve its callbacks only when invoked.
    onEditorChange:editor=>{if(typeof updateRoomEditor==='function')updateRoomEditor(editor);},
    onError:message=>{
      if(arrangementDraft&&typeof finishRoomEditor==='function')finishRoomEditor(false);
      if(!litePerformanceMode){
        disposeStage();
        showVoxelFallback(mount);
      }
      toast(message);
    },
  });
  mount.classList.remove('voxel-scene-failed');
  $$('.voxel-action').forEach(button=>button.disabled=false);
  syncFurnitureScene();
  voxelController.setAtmosphere({condition:state.weather});
  window.CompanionRoomAnimation?.sync();
  voxelController.setActive(!window.CompanionShell?.section&&!document.hidden&&!window.CompanionRoomAnimation?.opened);
  updateFurnitureDirectory();
}
function mountStage(){
  const mount=$('[data-voxel-room]');
  if(litePerformanceMode||!mount){
    // Lite uses the furniture links directly. Only the editor requests a WebGL scene.
    document.documentElement.dataset.roomReady="";
    return;
  }
  if(stageLoading||stageMounted||document.hidden)return;
  if(!window.PrivateCompanionHomeRoom3D){
    stageLoading=true;
    loadRoomEngine().then(()=>{
      stageLoading=false;
      if(!litePerformanceMode&&!arrangementDraft)mountStage();
    },error=>{
      stageLoading=false;
      if(litePerformanceMode)return;
      showVoxelFallback(mount);
      document.documentElement.dataset.roomReady="";
      console.warn('体素引擎加载失败',error);
    });
    return;
  }
  if(!window.CompanionShell?.section){
    try{
      renderStageBar();
      syncStageSpace(true);
    }catch{}
  }
  try{
    mountVoxelScene(mount);
    stageMounted=true;
    stageSignature=stageSignatureNow();
    queueMicrotask(()=>{if(stageMounted&&!arrangementDraft)refreshStageForScope();});
    /* 配置分区深链接不播开场；首次打开完整小屋时从底部搭建。
       shell 内的状态、目录等视图切换不重新安排入口动画。 */
    /* renderShell() 在本轮 render 的末尾才填标题、家具条和状态面板。
       等同一任务的 DOM 工作完成后测量，否则会量到栅格尚未落位的矩形。 */
    const mountedController=voxelController;
    queueMicrotask(()=>{
      if(voxelController!==mountedController)return;
      const shell=window.CompanionShell;
      if(shell?.view==='state')scheduleStatusBuild(mount);
      else if(!shell?.section)startEntrance(mount,true);
      else document.documentElement.dataset.roomReady="";
    });
  }catch(error){
    disposeStage();
    showVoxelFallback(mount);
    /* 挂不上也要放行首屏：catch 分支不会走到 startEntrance，闸门就没人开，
       页面会一直停在启动幕上。降级视图（showVoxelFallback）本身是为了
       在这种时候给用户看的东西，藏在隐藏的 body 里没有意义。 */
    document.documentElement.dataset.roomReady="";
    console.warn('Voxel room preview failed to start:',error);
  }
}

/* 小屋的家具速览条：七件有机位的家具，点一下就选中并飞过去。 */
const STAGE_BAR_ITEMS=[
  ['desk','notebook-pen','日记书桌'],
  ['calendar','calendar-days','生活挂历'],
  ['shelf','library-big','创作书架'],
  ['bed','bed-double','睡眠与梦境'],
  ['radio','radio','见闻电台'],
  ['garden','sprout','成长花架'],
  ['wardrobe','door-open','衣柜陈设'],
];
let stageBarMarkupCache='';
function renderStageBar(){
  const host=$('#stageFurniture');
  if(!host)return;
  const selected=window.CompanionShell?.furniture||null;
  const existingButtons=host.querySelectorAll?.('button[data-shell-furniture]');
  const hasLiveButtons=Boolean(
    existingButtons&&existingButtons.length===STAGE_BAR_ITEMS.length
    &&STAGE_BAR_ITEMS.every(([id],idx)=>existingButtons[idx]?.dataset?.shellFurniture===id)
  );
  if(hasLiveButtons){
    existingButtons.forEach(button=>{
      const active=button.dataset.shellFurniture===selected;
      if(button.getAttribute?.('aria-pressed')!==String(active)){
        button.setAttribute('aria-pressed',String(active));
      }
    });
    if(host.querySelectorAll?.('i[data-lucide], span[data-lucide]')?.length)icons(host);
    return;
  }
  const next=STAGE_BAR_ITEMS.map(([id,icon,label])=>
    `<button type="button" data-shell-furniture="${id}" aria-pressed="${selected===id}" title="${label}">${I(icon)}<span>${label}</span></button>`
  ).join('');
  if(next===stageBarMarkupCache&&host.childElementCount){
    if(host.querySelectorAll?.('i[data-lucide], span[data-lucide]')?.length)icons(host);
    return;
  }
  stageBarMarkupCache=next;
  host.innerHTML=next;
  icons(host);
}

/* 右栏。选中家具时顶部多一段「它的用途与状态」，下面仍是三块概览——
   它们提供的是跨家具的全局信息。
 *
 * 这里此前把三张 overview-card 直接拼进容器，而容器样式来自
 * shell.css 的 `.shell-side .overview-card`（带边框、圆角、内边距）。
 * 分区标题与导航由 sideBand() 给；状态图标、摘要卡片和活动时间线
 * 由 home-sidebar.js 投影当前对象的真实记录。 */
function liteHomeSuspended(){
  return litePerformanceMode&&(document.hidden||Boolean(window.CompanionShell?.section));
}
function memoryCompanionHintCard(){
  const api=window.CompanionMemoryCompanionHint;
  if(!api)return '';
  const status=api.current();
  if(!status||!api.shouldShowBanner(status))return '';
  return api.renderCard(status,{compact:true,allowDismiss:true,context:'home'});
}
function cardHasVisible3DFurniture(card){
  if(litePerformanceMode||!card||typeof card!=='object')return false;
  const furn=card.furniture&&typeof card.furniture==='object'?card.furniture:null;
  return Boolean(furn&&(furn.kind||furn.model));
}
function extensionCardsBand(){
  const cards=typeof product.extensionCards==='function'?product.extensionCards():[];
  if(!Array.isArray(cards)||!cards.length)return '';
  const rows=cards.filter(card=>card&&typeof card.title==='string'&&card.title.trim()&&!cardHasVisible3DFurniture(card)).map(card=>{
    const route=typeof card.route==='string'?card.route.trim():'';
    const safeRoute=(route.startsWith('/')||route.startsWith('#')||/^https?:\/\//i.test(route))?route:'';
    const icon=/^[a-z0-9][a-z0-9_-]*$/.test(String(card.icon||''))?String(card.icon):'puzzle';
    const subtitle=typeof card.subtitle==='string'&&card.subtitle.trim()?`<small>${escapeHTML(card.subtitle)}</small>`:'';
    const action=safeRoute
      ?`<div class="home-row-value"><button class="button small" type="button" data-ext-card-route="${escapeHTML(safeRoute)}" data-ext-card-id="${escapeHTML(card.id||'')}">打开</button></div>`
      :'';
    return `<div class="home-row" data-ext-card="${escapeHTML(card.id||'')}" data-ext-theme-sync="${card.supports_theme_sync?'1':'0'}">`
      +`<span class="home-row-icon"><i data-lucide="${escapeHTML(icon)}" aria-hidden="true"></i></span>`
      +`<div class="home-row-main"><strong>${escapeHTML(card.title)}</strong>${subtitle}</div>`
      +`${action}</div>`;
  }).join('');
  if(!rows)return '';
  return `<section class="home-band" data-extension-cards aria-label="扩展入口"><div class="home-band-head"><h2>扩展入口</h2></div><div class="home-rows">${rows}</div></section>`;
}
let shellSideHost=null,shellSideHint='',shellSideStateCard='',shellSideAge='',shellSideSchedule='',shellSideVitality='',shellSideExtCards='';
function renderShellSide(){
  const host=$('#shellSide');
  if(!host||liteHomeSuspended())return;
  host.setAttribute('aria-label',arrangementDraft?'布置房间工作台':'此刻的状态与今日安排');
  if(arrangementDraft)return;
  const nextHint=memoryCompanionHintCard(),nextStateCard=stateCard(),nextAge=product.stateAge?.()||'',nextSchedule=scheduleCard(),nextVitality=homeVitalityBand(),nextExtCards=extensionCardsBand();
  const rendered=host===shellSideHost&&Boolean(host.innerHTML)&&!host.innerHTML.includes('id="roomEditor"');
  if(rendered&&nextHint===shellSideHint&&nextStateCard===shellSideStateCard&&nextAge===shellSideAge&&nextSchedule===shellSideSchedule&&nextVitality===shellSideVitality&&nextExtCards===shellSideExtCards)return;
  if(rendered&&nextHint===shellSideHint&&nextStateCard===shellSideStateCard&&nextExtCards===shellSideExtCards){
    const ageNode=host.querySelector?.('[data-home-state-age]');
    const agendaHost=host.querySelector?.('[data-home-agenda-clock]');
    const vitalitySlot=host.querySelector?.('[data-home-vitality-slot]');
    const ageCompatible=nextAge===shellSideAge||(Boolean(ageNode)&&Boolean(nextAge));
    const vitalityCompatible=nextVitality===shellSideVitality||(Boolean(vitalitySlot)&&Boolean(nextVitality));
    if(ageCompatible&&agendaHost&&vitalityCompatible){
      if(nextAge!==shellSideAge)ageNode.textContent=nextAge;
      if(nextSchedule!==shellSideSchedule){
        const previous=agendaHost.querySelector?.('.home-agenda-scroll');
        const previousFocusKey=previous?.dataset?.agendaFocusKey||'';
        const scrollTop=previous?.scrollTop||0;
        const restoreFocus=previous?.contains?.(document.activeElement)||false;
        agendaHost.innerHTML=nextSchedule;
        icons(agendaHost);
        const current=agendaHost.querySelector?.('.home-agenda-scroll');
        const sameFocus=Boolean(previous&&current&&previousFocusKey===(current.dataset?.agendaFocusKey||''));
        if(current){if(sameFocus)current.scrollTop=scrollTop;if(restoreFocus)current.focus({preventScroll:true});}
        window.CompanionHomeSidebar?.syncScrollFade?.(agendaHost,{preserveUserScroll:sameFocus});
      }
      if(nextVitality!==shellSideVitality&&vitalitySlot){
        const logWasOpen=Boolean(vitalitySlot.querySelector?.('.home-vitality-log')?.open);
        const activeBtn=document.activeElement;
        const restoreRefreshFocus=Boolean(activeBtn&&vitalitySlot.contains?.(activeBtn)&&activeBtn.matches?.('[data-vitality-refresh]'));
        vitalitySlot.innerHTML=vitalityCard();
        icons(vitalitySlot);
        if(logWasOpen){
          const nextLog=vitalitySlot.querySelector?.('.home-vitality-log');
          if(nextLog)nextLog.open=true;
        }
        if(restoreRefreshFocus){
          vitalitySlot.querySelector?.('[data-vitality-refresh]')?.focus?.({preventScroll:true});
        }
      }
      shellSideAge=nextAge;
      shellSideSchedule=nextSchedule;
      shellSideVitality=nextVitality;
      return;
    }
  }
  const previousAgenda=host.querySelector?.('.home-agenda-scroll');
  const previousFocusKey=previousAgenda?.dataset?.agendaFocusKey||'';
  const previousScrollTop=previousAgenda?.scrollTop||0;
  host.innerHTML=nextHint+homeStateBand()+homeScheduleBand()+nextVitality+nextExtCards;
  shellSideHost=host;
  shellSideHint=nextHint;
  shellSideStateCard=nextStateCard;
  shellSideAge=nextAge;
  shellSideSchedule=nextSchedule;
  shellSideVitality=nextVitality;
  shellSideExtCards=nextExtCards;
  icons(host);
  const currentAgenda=host.querySelector?.('.home-agenda-scroll');
  const sameFocus=Boolean(previousAgenda&&currentAgenda&&previousFocusKey===(currentAgenda.dataset?.agendaFocusKey||''));
  if(currentAgenda&&sameFocus)currentAgenda.scrollTop=previousScrollTop;
  window.CompanionHomeSidebar?.syncScrollFade?.(host,{preserveUserScroll:sameFocus});
}
let homeAgendaClockTimer=null,lastWorldGlobeRefreshAt=0;
function refreshHomeStateAge(){
  const node=$('[data-home-state-age]');
  if(!node)return;
  const next=product.stateAge?.()||"";
  shellSideAge=next;
  if(next){if(node.textContent!==next)node.textContent=next;}
  else node.remove();
}
async function refreshHomeAgendaClock(refresh=false){
  if(document.hidden||liteHomeSuspended()||!$('[data-home-agenda-clock]'))return;
  if(refresh)await product.refreshSummary?.();
  if(document.hidden||liteHomeSuspended())return;
  refreshHomeStateAge();
  if(refresh&&!litePerformanceMode&&primaryWorldProvider()&&Date.now()-lastWorldGlobeRefreshAt>=60000){
    lastWorldGlobeRefreshAt=Date.now();
    void product.refreshWorldGlobe?.();
  }
  const host=$('[data-home-agenda-clock]');
  if(!host)return;
  const next=scheduleCard();
  if(next===shellSideSchedule&&host.childElementCount)return;
  if(next!==shellSideSchedule||!host.childElementCount){
    const previous=host.querySelector('.home-agenda-scroll');
    const previousFocusKey=previous?.dataset?.agendaFocusKey||'';
    const scrollTop=previous?.scrollTop||0;
    const restoreFocus=previous?.contains(document.activeElement)||false;
    host.innerHTML=next;
    shellSideSchedule=next;
    icons(host);
    const current=host.querySelector('.home-agenda-scroll');
    const sameFocus=Boolean(previous&&current&&previousFocusKey===(current.dataset?.agendaFocusKey||''));
    if(current){if(sameFocus)current.scrollTop=scrollTop;if(restoreFocus)current.focus({preventScroll:true});}
    window.CompanionHomeSidebar?.syncScrollFade?.(host,{preserveUserScroll:sameFocus});
  }
}
function armHomeAgendaClock(){
  clearTimeout(homeAgendaClockTimer);
  homeAgendaClockTimer=null;
  if(document.hidden||liteHomeSuspended()||(litePerformanceMode&&arrangementDraft))return;
  homeAgendaClockTimer=setTimeout(async()=>{
    try{await refreshHomeAgendaClock(true);}
    finally{armHomeAgendaClock();}
  },litePerformanceMode?60000:15000);
}

/* 下方面板的头部。两处渲染共用，保证视觉一致。
 *
 * subtitle 一直被传进来却从来没渲染过：shell.css 里为它写好的
 * `.shell-panel-head p` 一条规则都不生效，manageSubtitles 的二十条说明
 * 文案（「群聊中判断何时回应、如何参与并守住边界。」之类）全是死数据，
 * 于是每个配置页的标题栏只剩一个名词——「决策」「表达」「理解」，
 * 看不出这页到底在管什么。现在补上。 */
function panelHead(title,subtitle,icon,extra='',titleActions='',headingClass=''){
  const headingClasses=headingClass?` class="${escapeHTML(headingClass)}"`:'';
  const copy=`<div class="shell-panel-copy"><h2${headingClasses}>${title}</h2>${subtitle?`<p>${subtitle}</p>`:''}</div>`;
  const actions=`${titleActions}${extra}`;
  return `<header class="shell-panel-head">${I(icon)}${copy}${actions?`<div class="shell-panel-actions">${actions}</div>`:''}</header>`;
}

/* 家具说明视图。速览条选中的家具，面板直接承载它的工作区（2026-09-29 设计稿）：
   日记书桌/睡眠与梦境嵌 life 工作区，生活挂历嵌状态工作台，成长花架嵌成长工作区；
   还没有真实工作区的（创作书架/见闻电台/衣柜陈设）保留说明卡与真实入口，
   不放假工作区。 */
const FURNITURE_WORKSPACES={desk:['life','archive'],bed:['life','sleep']};
function furnitureStatusChip(id,label,tone=''){
  return `<span class="pill${tone?' '+tone:''}" data-furniture-status-chip="${escapeHTML(id)}">${escapeHTML(label)}</span>`;
}
function furniturePanelStatus(id,entry){
  const connectionState=product.connection?.()?.state||'';
  const checking=connectionState==='checking';
  const catalog=product.directory?.();
  const currentRole=product.role?.();
  const data=product.data||{};
  if(id==='wardrobe'){
    if(product.capability?.('image'))return capabilityStatus('image');
    if(checking)return ['读取中…','gray'];
    return ['基础陈设','gray'];
  }
  if(entry?.cap){
    if(!product.manifest&&checking)return ['读取中…','gray'];
    return capabilityStatus(entry.cap);
  }
  if(id==='desk'||id==='bed'){
    const life=data.life;
    if(life&&typeof life==='object'){
      const sleepState=life.sleep_schedule?.sleep_state||data.state?.body_sleep?.state||'';
      const sleeping=id==='bed'&&(sleepState==='sleeping'
        ||(sleepState!=='interrupted'&&Boolean(life.sleep_schedule?.active_wake_at))
        ||(Array.isArray(life.activities)&&life.activities.some(item=>item.kind==='sleep'&&item.state==='active')));
      if(sleeping)return ['睡眠中','lavender'];
      const interrupted=id==='bed'&&(sleepState==='interrupted'
        ||(Array.isArray(life.activities)&&life.activities.some(item=>item.kind==='sleep'&&item.state==='paused')));
      if(interrupted)return ['睡眠中断','amber'];
      const host=life.host_state;
      if(host==='stopped'||host==='new')return ['未启动','gray'];
      if(host==='draining')return ['正在停止','amber'];
      const routineEnabled=Boolean(life.config?.enabled);
      if(id==='bed'){
        const autoSleep=Boolean(life.config?.sleep_enabled||life.sleep_schedule?.enabled);
        if(host==='running')return routineEnabled?(autoSleep?['运行中 · 已启用','']:['运行中 · 手动作息','']):['运行中 · 日程未启','gray'];
        return routineEnabled?(autoSleep?['已启用','']:['手动作息','gray']):['未启用','gray'];
      }
      if(host==='running')return routineEnabled?['运行中 · 已启用','']:['运行中 · 日程未启','gray'];
      return routineEnabled?['已启用','']:['未启用','gray'];
    }
    if(product.unavailableCode?.('life'))return ['读取待核对','amber'];
    if(checking||(catalog&&currentRole?.life_api&&!data.life))return ['读取中…','gray'];
    if(catalog&&!currentRole?.life_api)return ['未绑定工作区','gray'];
    return ['配置未知','gray'];
  }
  if(id==='calendar'){
    const stateData=data.state;
    if(stateData&&typeof stateData==='object'){
      const settings=stateData.settings||{};
      if(settings.calendar_enabled===false)return ['日程已关闭','gray'];
      if(settings.schedule_simulation_mode==='continuous')return ['连续日程 · 运行中',''];
      if(settings.planning_enabled)return ['自动规划 · 已启用',''];
      return ['手动日程 · 已启用',''];
    }
    if(product.unavailableCode?.('state'))return ['读取待核对','amber'];
    if(checking||(catalog&&currentRole?.state_api&&!data.state))return ['读取中…','gray'];
    if(catalog&&!currentRole?.state_api)return ['未绑定工作区','gray'];
    return ['配置未知','gray'];
  }
  if(id==='garden'){
    const growth=data.growth;
    if(growth&&typeof growth==='object'){
      const items=Array.isArray(growth.items)?growth.items:[];
      const activeCount=items.filter(item=>item.state==='active').length;
      if(activeCount>0)return [`进行中 ${activeCount} 项`,''];
      if(items.length>0)return [`已记录 ${items.length} 项`,''];
      return ['已就绪 · 暂无记录','gray'];
    }
    if(product.unavailableCode?.('growth'))return ['读取待核对','amber'];
    if(checking||(catalog&&currentRole?.growth_api&&!data.growth))return ['读取中…','gray'];
    if(catalog&&!currentRole?.growth_api)return ['未绑定工作区','gray'];
    return ['配置未知','gray'];
  }
  if(id==='radio'){
    if(catalog)return ['基础能力 · 可用',''];
    if(checking)return ['读取中…','gray'];
    return product.hosted?.()?['待连接','amber']:['配置未知','gray'];
  }
  return ['配置未知','gray'];
}
function syncFurniturePanelStatus(){
  const chipEl=$('#shellPanel [data-furniture-status-chip]');
  if(!chipEl)return;
  const id=chipEl.dataset?.furnitureStatusChip;
  if(!id)return;
  const entry=directory.find(item=>item.station===id)||null;
  const [label,tone]=furniturePanelStatus(id,entry);
  chipEl.textContent=label;
  chipEl.className=`pill${tone?' '+tone:''}`;
}
function renderWardrobeFurniturePanel(){
  const [statusLabel,statusTone]=furniturePanelStatus('wardrobe',null);
  const head=panelHead('衣柜陈设','每日穿搭、参考素材与衣柜陈设','door-open',
    furnitureStatusChip('wardrobe',statusLabel,statusTone)+button('回到小屋','data-shell-home'));
  const outfitSrc=outfitImageSrc();
  const imageCap=product.capability?.('image');
  const imageState=imageCap?capabilityStatus('image')[0]:'基础陈设';
  const currentRoleLabel=product.roleLabel?.()||'当前角色';
  const visual=outfitSrc
    ? `<img class="furniture-wardrobe-thumb" src="${escapeHTML(outfitSrc)}" alt="当前穿搭图">`
    : `<span class="furniture-brief-symbol" aria-hidden="true">${I('shirt')}</span>`;
  return head+`<div class="shell-panel-body">
    <div class="furniture-brief furniture-brief-structured">
      <div class="furniture-brief-card">
        <div class="furniture-brief-lead">
          ${visual}
          <div class="furniture-brief-copy">
            <h3>穿搭与形象陈设</h3>
            <p>管理角色参考图、每日穿搭图与外观风格，或在 3D 小屋中重新摆放衣柜位置。</p>
          </div>
        </div>
        <dl class="furniture-brief-meta">
          <div><dt>当前角色</dt><dd>${escapeHTML(currentRoleLabel)}</dd></div>
          <div><dt>图像与穿搭能力</dt><dd>${escapeHTML(imageState)}</dd></div>
        </dl>
      </div>
      <div class="furniture-brief-actions">
        <button class="primary" type="button" data-go="manage" data-manage="output" data-output-target="materials">${I('shirt')}<span>参考素材与衣柜</span>${I('arrow-up-right')}</button>
        <button type="button" data-detail="arrange">${I('armchair')}<span>布置衣柜</span></button>
      </div>
    </div>
  </div>`;
}
function renderShelfFurnitureBrief(entry,actions){
  const item=product.extension?.('content')||product.capability?.('content');
  const [statusLabel]=furniturePanelStatus('shelf',entry);
  const readyLabel=item?.runtime_ready===true?'已就绪':item?.runtime_ready===false?'尚未就绪':'待核对';
  const authLabel=item?.authorization?.ready===true?'已授权':item?.authorization?.ready===false?'待授权':'点开核对';
  const summary=item?.reason||'装配 Content 内置拓展后，可在此查看角色的原稿、在架作品与版本状态。';
  return `<div class="furniture-brief furniture-brief-structured">
    <div class="furniture-brief-card">
      <div class="furniture-brief-lead">
        <span class="furniture-brief-symbol" aria-hidden="true">${I(entry.icon)}</span>
        <div class="furniture-brief-copy">
          <h3>Content 原稿与作品库</h3>
          <p>${escapeHTML(summary)}</p>
        </div>
      </div>
      <dl class="furniture-brief-meta furniture-brief-meta-3">
        <div><dt>装配状态</dt><dd>${escapeHTML(statusLabel)}</dd></div>
        <div><dt>运行就绪</dt><dd>${escapeHTML(readyLabel)}</dd></div>
        <div><dt>角色授权</dt><dd>${escapeHTML(authLabel)}</dd></div>
      </dl>
    </div>
    <div class="furniture-brief-actions">${actions.join('')}</div>
  </div>`;
}
function renderRadioFurnitureBrief(entry,actions){
  return `<div class="furniture-brief furniture-brief-structured">
    <div class="furniture-brief-card">
      <div class="furniture-brief-lead">
        <span class="furniture-brief-symbol" aria-hidden="true">${I(entry.icon)}</span>
        <div class="furniture-brief-copy">
          <h3>资讯与日常发现</h3>
          <p>管理外部新闻源、热点话题与网页阅读发现；对话与主动分享会参考已启用的资讯配置。</p>
        </div>
      </div>
      <div class="furniture-brief-tiles">
        <button type="button" class="furniture-brief-tile" data-detail="discoveries">
          <span class="furniture-brief-tile-icon" aria-hidden="true">${I('newspaper')}</span>
          <span class="furniture-brief-tile-copy"><strong>新闻与网页感知</strong><small>配置资讯源、检索范围与阅读能力</small></span>
          <span class="furniture-brief-tile-arrow" aria-hidden="true">${I('chevron-right')}</span>
        </button>
        <button type="button" class="furniture-brief-tile" data-go="manage" data-manage="contact">
          <span class="furniture-brief-tile-icon" aria-hidden="true">${I('sparkles')}</span>
          <span class="furniture-brief-tile-copy"><strong>主动触发与热点</strong><small>调整资讯分享、每日热点与联系节奏</small></span>
          <span class="furniture-brief-tile-arrow" aria-hidden="true">${I('chevron-right')}</span>
        </button>
      </div>
    </div>
    <div class="furniture-brief-actions">${actions.join('')}</div>
  </div>`;
}
function renderScreenFurnitureBrief(entry){
  const accessLink=extensionLinks.screen[0];
  return `<div class="extension-overview screen-furniture-overview">
    <div class="furniture-brief furniture-brief-structured">
      <div class="furniture-brief-card">
        <div class="furniture-brief-lead">
          <span class="furniture-brief-symbol" aria-hidden="true">${I(entry.icon)}</span>
          <div class="furniture-brief-copy">
            <h3>屏幕观察设置</h3>
            <p>开关集中在此页，设备授权与最近观察记录保留入口。</p>
          </div>
        </div>
        <nav class="extension-shortcuts" aria-label="屏幕设备管理">
          ${extensionShortcut(accessLink)}
        </nav>
      </div>
    </div>
    <section aria-label="屏幕读取与桌面感知">
      ${configEditors('voxelScreenConfigWorkspace',['screen'],'屏幕解读、桌面在场、入站看屏与日记素材')}
    </section>
    <section aria-label="屏幕主动观察">
      ${configEditors('voxelScreenContactWorkspace',['proactive.contact'],'屏幕观察')}
    </section>
    <div class="furniture-brief-actions">
      <button type="button" data-detail="arrange">在房间里移动它 ${I('arrow-right')}</button>
    </div>
  </div>`;
}
function renderImageFurnitureBrief(entry){
  return `<div class="extension-overview image-furniture-overview">
    <div class="furniture-brief furniture-brief-structured">
      <div class="furniture-brief-card">
        <div class="furniture-brief-lead">
          <span class="furniture-brief-symbol" aria-hidden="true">${I(entry.icon)}</span>
          <div class="furniture-brief-copy">
            <h3>画面工作室</h3>
            <p>生图、审核、模型路线、图库与参考素材从这里进入。</p>
          </div>
        </div>
      </div>
    </div>
    <nav class="extension-shortcuts" aria-label="生图工作区">
      ${extensionLinks.image.map(extensionShortcut).join('')}
    </nav>
    <div class="furniture-brief-actions">
      <button type="button" data-detail="${entry.detail}">${I('settings-2')}<span>拓展状态与装配</span>${I('arrow-up-right')}</button>
      <button type="button" data-detail="arrange">在房间里移动它 ${I('arrow-right')}</button>
    </div>
  </div>`;
}
function renderRealityFurnitureBrief(entry){
  const accessLink=extensionLinks.reality[0];
  return `<div class="extension-overview reality-furniture-overview">
    <div class="furniture-brief furniture-brief-structured">
      <div class="furniture-brief-card">
        <div class="furniture-brief-lead">
          <span class="furniture-brief-symbol" aria-hidden="true">${I(entry.icon)}</span>
          <div class="furniture-brief-copy">
            <h3>现实设备</h3>
            <p>设备设置与授权入口放在同一处，连接范围可直接核对。</p>
          </div>
        </div>
      </div>
    </div>
    <nav class="extension-shortcuts" aria-label="现实设备台设置">
      <button type="button" class="furniture-brief-tile" data-detail="${entry.detail}">
        <span class="furniture-brief-tile-icon" aria-hidden="true">${I('settings-2')}</span>
        <span class="furniture-brief-tile-copy"><strong>设备功能与连接设置</strong><small>设备开关、连接状态与运行设置</small></span>
        <span class="furniture-brief-tile-arrow" aria-hidden="true">${I('chevron-right')}</span>
      </button>
      ${extensionShortcut(accessLink)}
    </nav>
    <div class="furniture-brief-actions">
      <button type="button" data-detail="arrange">在房间里移动它 ${I('arrow-right')}</button>
    </div>
  </div>`;
}
/* 家具的快捷按钮沿用拓展详情的第一项。 */
const extensionLinks={
  image:[
    {icon:'image',label:'生图与审核',attrs:'data-manage="output" data-output-target="visual"'},
    {icon:'route',label:'模型路线',attrs:'data-manage="output" data-output-target="capabilities"'},
    {icon:'images',label:'产出图库',attrs:'data-manage="output" data-output-target="gallery"'},
    {icon:'shirt',label:'参考素材与衣柜',attrs:'data-manage="output" data-output-target="materials"'},
  ],
  screen:[
    {icon:'shield-check',label:'屏幕授权与最近观察',attrs:'data-manage="perception" data-perception-tab-target="config-screen:perception-detail-device-access"'},
    {icon:'monitor-dot',label:'屏幕解读与观察契机',attrs:'data-manage="perception" data-perception-tab-target="config-screen:perception-detail-screen"'},
  ],
  content:[
    {icon:'book-open',label:'创作与作品',attrs:'data-manage="output" data-output-target="creation"'},
    {icon:'messages-square',label:'QQ 空间',attrs:'data-manage="action" data-page-anchor="action-qzone"'},
  ],
  reality:[
    {icon:'shield-check',label:'手机与摄像头授权',attrs:'data-manage="perception" data-perception-tab-target="config-screen:perception-detail-reality-access"'},
  ],
};
function renderFurniturePanel(id){
  if(id==='wardrobe')return renderWardrobeFurniturePanel();
  const entry=directory.find(item=>item.station===id);
  if(!entry)return renderHomePanel();
  const [statusLabel,statusTone]=furniturePanelStatus(id,entry);
  const head=panelHead(entry.name,entry.text,entry.icon,
    furnitureStatusChip(id,statusLabel,statusTone)+button('回到小屋','data-shell-home'));
  if(entry.cap==='screen')return head+`<div class="shell-panel-body">${renderScreenFurnitureBrief(entry)}</div>`;
  if(entry.cap==='image')return head+`<div class="shell-panel-body">${renderImageFurnitureBrief(entry)}</div>`;
  if(entry.cap==='reality')return head+`<div class="shell-panel-body">${renderRealityFurnitureBrief(entry)}</div>`;
  if(id==='calendar')return head+`<div class="shell-panel-body">${renderRoleState('','planning')}</div>`;
  if(id==='garden')return head+`<div class="shell-panel-body">${product.growthMarkup()}</div>`;
  const ws=FURNITURE_WORKSPACES[id]?product.workspace(...FURNITURE_WORKSPACES[id]):'';
  if(ws)return head+`<div class="shell-panel-body">${ws}</div>`;
  const actions=[];
  if(entry.tab)actions.push(`<button type="button" data-life="${entry.tab}">打开${entry.name} ${I('arrow-up-right')}</button>`);
  else if(entry.detail)actions.push(`<button type="button" class="primary" data-detail="${entry.detail}">打开${entry.name} ${I('arrow-up-right')}</button>`);
  const shortcut=extensionLinks[entry.cap]?.[0];
  if(shortcut)actions.push(`<button type="button" data-go="manage" ${shortcut.attrs}>${shortcut.label} ${I('arrow-up-right')}</button>`);
  actions.push(`<button type="button" data-detail="arrange">在房间里移动它 ${I('arrow-right')}</button>`);
  const body=id==='shelf'?renderShelfFurnitureBrief(entry,actions)
    :id==='radio'?renderRadioFurnitureBrief(entry,actions)
      :`<div class="furniture-brief"><div class="furniture-brief-actions">${actions.join('')}</div></div>`;
  return head+`<div class="shell-panel-body">${body}</div>`;
}

function extensionPageStatus(page){
  try{
    return page.status?.()||['可配置',''];
  }catch{
    return ['状态待检查','amber'];
  }
}
function renderExtensionPage(page=activeExtensionPage){
  if(!page)return renderHomePanel();
  const [label,tone]=extensionPageStatus(page);
  const statusIcon=tone==='amber'?'circle-alert':tone==='gray'?'circle-minus':'circle-check';
  const status=`<span class="extension-page-status${tone?` is-${escapeHTML(tone)}`:''}" role="status">${I(statusIcon)}<span>${escapeHTML(label)}</span></span>`;
  const body=typeof page.render==='function'?page.render():page.body||'';
  const className=page.native?' has-native-extension':'';
  return panelHead(escapeHTML(page.title),escapeHTML(page.description??'查看运行状态、连接与可用设置。'),page.icon||'puzzle',
    lifeTab==='directory'&&route==='life'
      ?button('返回家具与能力','data-home-section="furniture"')
      :button('回到小屋','data-shell-home'),status,'extension-page-title')
    +`<main class="shell-panel-body extension-page extension-page-body${className}" data-extension-page="${escapeHTML(page.key)}" aria-label="${escapeHTML(page.title)}"><div class="extension-page-content${className}">${body}</div></main>`;
}

/* 默认面板（没选家具也没选分区）：小屋总览。
   这是「点进页面先看到什么」的答案——小屋与它的家具，
   而不是一屏配置表。 */
function renderHomePanel(){
  return '';
}

/* 配置分区面板：把原来 renderManage() 的内容搬进面板容器。
   复用同一批渲染函数，不重写——那些函数已经和后端合同对齐过，
   重写只会引入新的字段漂移。 */
function renderSectionPanel(id){
  if(id==='all')return `<div class="shell-panel-body">${renderAllFunctionsPage()}</div>`;
  const label=manageTabs.find(([tid])=>tid===id)?.[2]||'配置';
  const subtitle=manageSubtitles[id]??'当前对象与角色的专题设置。';
  const heading=id==='understanding'?'理解 · <span data-understanding-heading>总览</span>':id==='data'?'资料与维护':label;
  const renderer={perception:renderPerception,understanding:renderUnderstanding,decision:renderDecision,action:renderAction,
    output:renderOutput,expression:renderExpression,governance:renderGovernance,
    identity:renderIdentityPage,'identity-people':renderIdentityPeoplePage,'identity-groups':renderIdentityGroupsPage,
    'identity-access':renderIdentityAccessPage,'identity-feelings':renderIdentityFeelingsPage,
    contact:renderContactPage,memory:renderMemoryPage,
    models:renderModelsPage,maintenance:renderMaintenancePage,learning:renderLearningPage,
    phone:renderPhoneUsage,mobile:renderMobileConnection,
    setup:renderSetupPage,host:renderHostPage,appearance:renderAppearancePage,help:renderHelpPage,
    all:renderAllFunctionsPage,
    data:renderData}[id];
  if(!renderer)return renderHomePanel();
  const headerActions = id === 'expression' || id === 'decision'
    ? '<a class="text-button reply-diagnostics-link" href="#manage/maintenance/reply-diagnostics">查看本会话回复诊断</a>'
    : id === 'maintenance' && !['patrol', 'reply-diagnostics', 'delivery-audit', 'soul-sandbox', 'context-editor'].includes(maintenancePane)
      ? `<button class="button small shell-panel-secondary-action" type="button" data-maint-open-patrol>${I('clipboard-check')}<span>每日巡视设置</span></button>`
      : '';
  const icon=({help:'message-circle-question',phone:'smartphone',mobile:'link-2'})[id]||'settings-2';
  return panelHead(heading,subtitle,icon,button('回到小屋','data-shell-home'),headerActions)
    +`<div class="shell-panel-body">${renderer()}</div>`;
}

/* 整页视图：家具目录、生活观察、日程、日记与拓展工作台。
   它们不属于任何一件家具、也不属于某一项配置分区，是「从小屋入口点进来的
   整页内容」。旧结构里这些内容挂在 life 路由的 renderHome() 里，
   外壳重排后 renderHome 不再被任何路由调用——内容搬到这里，
   否则家具目录与生活观察会整块消失（选择器还在、函数还在，就是不显示）。 */
function renderViewPanel(name){
  if(name==='directory'){
    return panelHead('家具与能力',litePerformanceMode?'打开家具即可查看对应的工作区或能力。':'每件家具都是一个入口；有固定机位的可以直接在小屋里选中。','armchair',
      button('回到小屋','data-shell-home'))
      +`<div class="shell-panel-body">${renderDirectory()}</div>`;
  }
  if(name==='observation'){
    return panelHead('生活观察','从今天的片段，看到记录、变化与来处。','scan-eye',
      button('回到小屋','data-shell-home'))
      +`<div class="shell-panel-body">${homeObservationCard()}</div>`;
  }
  if(name==='state'){
    /* 状态页正文曾被清空，理由写的是「小屋里生活挂历家具仍承载同一工作台」。
       但家具面板是**详情弹层**，而这里是一个整页视图：从侧栏「状态」进来
       只看到一句占位，等于这条路是死的。工作台本身一直是活的
       （state_api 的 /state 与 /state/command），所以接回来。
       状态工作台只在这里挂载；决策页的实时状态是只读上下文摘要。 */
    return panelHead('状态','身体与心理状态、生理期与作息，以及已定下的计划。','activity',
      button('回到小屋','data-shell-home'),
      `<button type="button" id="state-settings-button" class="state-title-settings" data-state-open-home-settings aria-label="状态设置" title="状态功能与首页展示" aria-haspopup="dialog" aria-controls="state-home-settings" aria-expanded="false" disabled>${I('settings-2')}</button>`)
      +`<div class="shell-panel-body">${renderRoleState()}</div>`;
  }
  if(name==='diary'){
    /* 与状态页同一处理：日记工作区（life_api 的 /life 与 /life/command）
       一直是活的，只有这个整页入口被占位挡住了。
       家具面板里的「日记书桌」「睡眠与梦境」是同一套数据的另一个入口。 */
    return panelHead('日记与生活','阅读、睡眠、书写与真实执行记录。','notebook-pen',
      button('回到小屋','data-shell-home'))
      +`<div class="shell-panel-body">${renderLifeWorkspace()}<div class="life-routine-config">${configEditors('lifeConfigWorkspace',['life'],'生活例程')}${configEditors('libraryConfigWorkspace',['library'],'阅读资料与偏好')}</div></div>`;
  }
  if(name==='extension')return renderExtensionPage();
  return renderHomePanel();
}

/* 面板整体换内容。加一个轻量的入场动画，让「换页」有落点；
   小屋不参与这个动画——它常在，动了会显得整页在跳。 */
function panelScope(){
  const section=window.CompanionShell?.section;
  if(section==='host')return {kind:'accounts',label:'全部账号'};
  if(section==='action')return {kind:'window',privateOnly:true,requiresWindow:true,concreteOnly:true,
    privateNotice:'外部插件授权与私聊行动按具体私聊窗口独立配置，请选择具体私聊会话。'};
  if(section==='phone')return {kind:'window',privateOnly:true,concreteOnly:true,
    privateNotice:'手机使用记录仅支持私聊，请选择具体私聊会话。'};
  if(section==='maintenance'&&maintenancePane==='reply-diagnostics')return {kind:'window',requiresWindow:true,concreteOnly:true};
  if(section==='data'&&dataPane==='port')return {kind:'window',concreteOnly:true};
  if(section==='data'&&['storage','tuning','backup','layers'].includes(dataPane)||section==='mobile'
    ||section==='learning'&&learningTab==='semantic')return {kind:'global',label:'全局'};
  if((section==='memory'||route==='memories')&&memoryWorkspaceRoute==='records')
    return {kind:'window',requiresWindow:true,concreteOnly:true};
  if(window.CompanionShell?.view==='diary')return {kind:'window',privateOnly:true,concreteOnly:true};
  if(['decision','models','identity-feelings','perception','contact','understanding'].includes(section)
    ||section==='expression'&&['expression-text','expression-voice','expression-platform'].includes(expressionModule)
    ||window.CompanionShell?.view==='state')return {kind:'window',concreteOnly:true};
  if(section==='learning'&&learningTab==='chain')return {kind:'window',privateOnly:true,requiresWindow:true,concreteOnly:true,
    privateNotice:'成长链路仅支持私聊，请选择私聊会话。'};
  if(section==='learning'&&learningTab==='expression')return {kind:'window',concreteOnly:true};
  return null;
}
function roleContextMarkup(){
  const scope=panelScope();
  if(!scope)return '';
  if(scope.kind!=='window')return `<div class="role-context role-context-badge" aria-label="页面范围" title="全局生效 · 对所有角色和会话通用"><span>${scope.label}</span></div>`;
  const role=product.role(),owner=product.roleTarget();
  if(!role||!owner)return '';
  const selected=product.selection();
  const windows=product.targets().filter(target=>target.bot_id===owner.bot_id
    &&target.roles.some(item=>item.role_id===role.role_id)
    &&(!scope.privateOnly||target.scope_kind==='private')
    &&(!scope.concreteOnly||(target.participant_id!=='*'&&target.group_id!=='*')));
  const selectedHere=windows.some(target=>target.target_id===selected.target_id);
  const windowOptions=windows.map(target=>`<option value="${escapeHTML(target.target_id)}"${selected.target_id===target.target_id?' selected':''}>${escapeHTML(product.targetLabel(target))}</option>`).join('');
  const groupedOptions=!scope.requiresWindow&&windowOptions
    ?`<optgroup label="针对具体会话的专属覆盖">${windowOptions}</optgroup>`:windowOptions;
  const scopePill=scope.requiresWindow?'':selectedHere
    ?'<span class="role-context-scope is-window" data-role-context-layer="window">针对当前会话的专属覆盖 · 优先于角色通用默认</span>'
    :'<span class="role-context-scope is-role" data-role-context-layer="role">角色通用默认 · 对所有未单独覆盖的会话生效</span>';
  return `<section class="role-context" aria-label="会话范围">
    <label>配置范围<select data-role-window aria-label="当前角色的会话窗口"><option value=""${!selectedHere?' selected':''}>${scope.requiresWindow?'请选择会话窗口':'角色通用默认'}</option>${groupedOptions}</select></label>
    ${scopePill}
    <a class="role-context-layers-link" href="#manage/data/layers" title="查看、对比或安全删除设置层">${I('layers')}<span>管理设置层</span></a>
    ${scope.privateOnly&&selected.target_id&&!selectedHere?`<span>${escapeHTML(scope.privateNotice||'当前页仅支持私聊，请选择具体私聊会话。')}</span>`:''}
    ${product.selectionNotice?.()?`<p role="status">${escapeHTML(product.selectionNotice())}</p>`:''}
  </section>`;
}
function insertRoleContext(host,markup){
  const heading=host.querySelector('.shell-panel-head');
  if(heading)heading.insertAdjacentHTML('afterend',markup);
  else host.insertAdjacentHTML('afterbegin',markup);
}
function collectDirtyNavSections(){
  const sections=new Set();
  try{
    if(typeof allFeatureDirtyCount==='function'&&allFeatureDirtyCount()>0)sections.add('all');
  }catch{}
  try{
    const activeSection=window.CompanionShell?.section||'';
    const wbDirty=window.CompanionWorkbench?.dirtyEditors?.()||[];
    const guardDirty=window.CompanionPageGuards?.dirty?.()||[];
    if((wbDirty.length||guardDirty.length)&&activeSection)sections.add(activeSection);
  }catch{}
  return sections;
}
function syncRailTierFiltering(){
  const tiers=window.CompanionConfigTiers;
  const nav=$('#shellNav');
  if(!tiers||!nav)return {hiddenCount:0,totalCount:0};
  return tiers.applyRailFiltering(nav,{
    activeSection:window.CompanionShell?.section||'',
    dirtySections:collectDirtyNavSections(),
  });
}
function pruneStrayConfigTierShells(host){
  if(!host||typeof host.querySelectorAll!=='function')return;
  const appearanceRoot=host.querySelector('#appearanceWorkspace');
  for(const node of host.querySelectorAll('[data-cfg-tier-shell]')){
    if(!appearanceRoot||!appearanceRoot.contains(node))node.remove();
  }
}
function updateConfigTierShell(){
  syncRailTierFiltering();
  const host=$('#shellPanel');
  pruneStrayConfigTierShells(host);
  const section=window.CompanionShell?.section||null;
  if(section==='all'&&document.querySelector('#allFeatureResultsHost')){
    filterAllFeatures(allFeaturesState.query||'');
  }
}
window.addEventListener('companion:config-tier-changed',updateConfigTierShell);
window.addEventListener('companion:workbench-state',()=>{
  if(window.CompanionConfigTiers)updateConfigTierShell();
});
function enhanceEntityPickers(container=document){
  const picker=window.CompanionEntityPicker;
  if(!picker||typeof picker.enhanceSelect!=='function'||!container||typeof container.querySelectorAll!=='function')return;
  const role=product.role?.();
  const roleName=role?product.roleLabel(role):'当前角色';
  for(const winSelect of container.querySelectorAll('select[data-role-window]')){
    const scope=panelScope();
    const requiresWindow=Boolean(scope?.requiresWindow);
    picker.enhanceSelect(winSelect,{
      title:'选择当前会话窗口',
      subtitle:`${roleName} · 选择配置生效范围`,
      compact:true,
      icon:'layers',
      triggerAttr:'data-role-window-trigger',
      searchPlaceholder:'搜索私聊或群聊窗口…',
      parseOption(opt,base){
        if(!opt.value){
          return {
            title:base.title,
            subtitle:requiresWindow?'请先选择一个具体会话窗口':'对所有未单独覆盖的会话生效',
            icon:'layers',
            badge:requiresWindow?null:{text:'默认层',tone:'accent'},
          };
        }
        const isGroup=base.title.includes('群');
        return {
          title:base.title,
          subtitle:base.group||'针对该会话的专属覆盖',
          icon:isGroup?'users':'chat',
        };
      },
    });
  }
  for(const roleSelect of container.querySelectorAll('select[data-self-role]')){
    picker.enhanceSelect(roleSelect,{
      title:'切换当前角色',
      subtitle:'角色档案、状态与会话窗口将随选择切换',
      compact:true,
      icon:'user',
      triggerAttr:'data-self-role-trigger',
      searchPlaceholder:'搜索角色或账号名称…',
      parseOption(opt,base){
        const parts=base.title.split(' · ');
        return {
          title:parts[0]||base.title,
          subtitle:parts.length>1?parts.slice(1).join(' · '):'',
          icon:'user',
        };
      },
    });
  }
  for(const topicSelect of container.querySelectorAll('select[data-qzone-topic="publish"]')){
    picker.enhanceSelect(topicSelect,{
      title:'选择说说主题',
      subtitle:'先决定这条说说在讲什么主题',
      block:true,
      triggerAttr:'data-qzone-topic-trigger',
      searchPlaceholder:'搜索主题…',
    });
  }
  for(const sceneSelect of container.querySelectorAll('select[data-qzone-scene="publish"]')){
    picker.enhanceSelect(sceneSelect,{
      title:'选择说说场景',
      subtitle:'只列出当前主题放行的场景',
      block:true,
      triggerAttr:'data-qzone-scene-trigger',
      searchPlaceholder:'搜索场景…',
    });
  }
  for(const choiceSelect of container.querySelectorAll('select[data-all-feature-choice]')){
    picker.enhanceSelect(choiceSelect,{
      title:choiceSelect.getAttribute('aria-label')||'筛选功能',
      compact:true,
      block:true,
    });
  }
}
function updateRoleContext(){
  const host=$('#shellPanel');
  const node=host?.querySelector('.role-context');
  const markup=roleContextMarkup();
  if(node)node.outerHTML=markup;
  else if(markup&&host&&!host.hidden)insertRoleContext(host,markup);
  enhanceEntityPickers(host?.querySelector('.role-context')||host);
}
window.addEventListener('companion:scope-changed',()=>{discardStalePerceptionPanelCache({unmount:false});updateRoleContext();refreshStageForScope();void loadRoomLayout();});
window.addEventListener('companion:view-mode-changed',renderShellNavigation);
const mountedPerceptionHosts = new WeakSet();
let cachedPerceptionPanel = null;
function perceptionRouteKey(){
  try{
    const role=product.role?.()||{};
    return [role.model_api,role.perception_native_api,role.screen_access_api,role.reality_access_api].join('|');
  }catch{return '';}
}
function isCachedPerceptionPanelValid(){
  const scopeKey=product.scopeKey?.()||'';
  return Boolean(
    cachedPerceptionPanel
    &&scopeKey
    &&cachedPerceptionPanel.scopeKey===scopeKey
    &&cachedPerceptionPanel.routeKey===perceptionRouteKey()
  );
}
function discardPerceptionPanelCache({unmount=true}={}){
  if(cachedPerceptionPanel){
    cachedPerceptionPanel=null;
    window.CompanionPerceptionOverviewPage?.unmount?.();
  }else if(unmount){
    window.CompanionPerceptionOverviewPage?.unmount?.();
  }
}
function discardStalePerceptionPanelCache({unmount=false}={}){
  if(!isCachedPerceptionPanelValid())discardPerceptionPanelCache({unmount});
}
function canParkPerceptionPanel(host){
  if(!host||!host.querySelector?.('#perceptionOverviewWorkspace'))return false;
  const scopeKey=product.scopeKey?.()||'';
  if(!scopeKey)return false;
  const routeKey=perceptionRouteKey();
  if(!window.CompanionPerceptionOverviewPage?.hasRenderedOverview?.(scopeKey,routeKey))return false;
  const ws=host.querySelector('#perceptionConfigWorkspace');
  if(ws&&!ws.hidden)return false;
  return true;
}
function parkPerceptionPanel(host){
  if(!canParkPerceptionPanel(host))return false;
  const scopeKey=product.scopeKey?.()||'';
  const routeKey=perceptionRouteKey();
  window.CompanionPerceptionOverviewPage?.suspend?.();
  const fragment=document.createDocumentFragment();
  while(host.firstChild)fragment.appendChild(host.firstChild);
  cachedPerceptionPanel={scopeKey,routeKey,fragment};
  return true;
}
function unmountNonPerceptionPanelWorkspaces(){
  window.CompanionCepAuthorization?.unmount?.();
  window.CompanionCepCapabilitySlots?.unmount?.();
  window.CompanionContactPage?.unmount?.();
  window.CompanionLearningPage?.unmount?.();
  window.CompanionBehaviorPage?.unmount?.();
  window.CompanionLearningOverviewPage?.unmount?.();
  window.CompanionLearningReviewPage?.unmount?.();
  window.CompanionSelfReviewPage?.unmount?.();
  window.CompanionDecisionPage?.unmount?.();
  window.CompanionMemoryPage?.unmount?.();
  window.CompanionMemorySettingsSection?.unmount?.();
  window.CompanionMaintenancePage?.unmount?.();
  window.CompanionTokenCachePanel?.unmount?.();
  window.CompanionReplyDiagnostics?.unmount?.();
  window.CompanionDeliveryAuditPanel?.unmount?.();
  window.CompanionSoulSandboxPanel?.unmount?.();
  window.CompanionContextEditorPanel?.unmount?.();
  window.CompanionStatePage?.unmount?.();
  window.CompanionReplyPage?.unmount?.();
  window.CompanionHostOptionsPage?.unmount?.();
  window.CompanionUnderstandingPage?.unmount?.();
  window.CompanionExpressionLearningPage?.unmount?.();
  window.CompanionExpressionSignalsPage?.unmount?.();
  window.CompanionExpressionSamplesPage?.unmount?.();
  window.CompanionBackupPage?.unmount?.();
  window.CompanionStoragePage?.unmount?.();
  window.CompanionTuningPage?.unmount?.();
  window.CompanionConfigPortPage?.unmount?.();
  window.CompanionLayersPage?.unmount?.();
  window.CompanionModelsPage?.unmount?.();
  window.CompanionSemanticPage?.unmount?.();
  window.CompanionAppearancePage?.unmount?.();
  unmountSetupGuide();
}
function mountInlineExtensionPanel(host){
  const panel=host?.querySelector?.('[data-extension-page] [data-native-extension-host]');
  if(panel)return window.CompanionNativeExtensionPanel?.mount(panel,{extensionId:panel.dataset.nativeExtensionHost});
}
function unmountInlineExtensionPanels(host){
  if(!host?.querySelectorAll)return;
  for(const nativeHost of host.querySelectorAll('[data-extension-page] [data-native-extension-host]')){
    window.CompanionNativeExtensionPanel?.unmount(nativeHost);
  }
}
function isHiddenPerceptionHost(node){
  if(!node)return false;
  const workspace=document.getElementById('perceptionConfigWorkspace');
  if(!workspace||!workspace.contains?.(node))return false;
  if(workspace.hidden)return true;
  const page=node.closest?.('[data-perception-page]');
  if(page?.hidden)return true;
  const realityPane=node.closest?.('[data-reality-panel]');
  if(realityPane?.hidden)return true;
  return false;
}
function paintPanel(){
  const host=$('#shellPanel');
  if(!host)return;
  const shell=window.CompanionShell;
  const section=shell?.section||null;
  const furniture=shell?.furniture||null;
  const view=shell?.view||null;
  /* 从左侧导航点进来的换页要把焦点交给新面板：否则焦点留在左栏那颗按钮上，
     键盘用户每换一页都得自己 Tab 过整个导航；读屏用户也听不到「换到哪一页了」。
     只在来源确实是导航时移动焦点——面板内部的刷新（轮询、保存回执）不该抢焦点。 */
  const fromRail=Boolean(document.activeElement?.closest?.('.rail'));
  const targetIsPerception=section==='perception'&&!furniture&&!view;
  if(!targetIsPerception&&canParkPerceptionPanel(host)){
    parkPerceptionPanel(host);
  }
  if(targetIsPerception&&!cachedPerceptionPanel&&canParkPerceptionPanel(host)){
    host.hidden=false;
    if(fromRail){
      const heading=host.querySelector('.shell-panel-head h2');
      if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true});}
    }
    window.CompanionPerceptionOverviewPage?.resume?.();
    return;
  }
  const restoreCachedPerception=Boolean(targetIsPerception&&isCachedPerceptionPanelValid());
  if(restoreCachedPerception){
    const parked=cachedPerceptionPanel;
    cachedPerceptionPanel=null;
    const commitCached=()=>{
      product.unmountWorkspace?.();
      unmountConfigEditors();
      destroyQzoneAlbumAutoLoader();
      unmountNonPerceptionPanelWorkspaces();
      unmountInlineExtensionPanels(host);
      host.textContent='';
      host.appendChild(parked.fragment);
      host.hidden=false;
      if(fromRail){
        const heading=host.querySelector('.shell-panel-head h2');
        if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true});}
      }
    };
    const key=[section||'',furniture||'',view||'',currentNavigationHref()].join('|');
    if(window.CompanionPageMotion)window.CompanionPageMotion.paintPage(host,key,commitCached);
    else commitCached();
    const resumed=window.CompanionPerceptionOverviewPage?.resume?.();
    if(resumed===false){
      const overviewHost=$('#perceptionOverviewWorkspace');
      if(overviewHost)guarded('感知上下文',()=>window.CompanionPerceptionOverviewPage?.mount(overviewHost));
    }
    return;
  }
  if(targetIsPerception&&cachedPerceptionPanel){
    discardPerceptionPanelCache({unmount:true});
  }
  const currentNeed=routeAssetsForCurrentState();
  if((section||view||furniture)&&!areRouteAssetsReady(currentNeed.bundles,currentNeed.styles)){
    product.unmountWorkspace?.();
    unmountConfigEditors();
    destroyQzoneAlbumAutoLoader();
    unmountInlineExtensionPanels(host);
    host.innerHTML=routeLoadingPanelMarkup(section,view||furniture);
    host.hidden=false;
    icons(host);
    return;
  }
  const commit=()=>{
    product.unmountWorkspace?.();
    unmountConfigEditors();
    destroyQzoneAlbumAutoLoader();
    unmountInlineExtensionPanels(host);
    host.innerHTML=furniture?renderFurniturePanel(furniture)
      :section?renderSectionPanel(section)
      :view?renderViewPanel(view)
      :renderHomePanel();
    if(host.innerHTML.trim())insertRoleContext(host,roleContextMarkup());
    host.hidden=!host.innerHTML.trim();
    if(fromRail&&!host.hidden){
      const heading=host.querySelector('.shell-panel-head h2');
      if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true});}
    }
  };
  const key=[section||'',furniture||'',view||'',currentNavigationHref()].join('|');
  if(window.CompanionPageMotion)window.CompanionPageMotion.paintPage(host,key,commit);
  else commit();
  /* 面板里可能有需要挂载的工作区（记忆、模型、语义等）。
     这一步必须在 innerHTML 之后，否则容器还不存在。 */
  mountPanelWorkspaces();
  enhanceEntityPickers(host);
  syncActionCepCallout(lastCepPendingDetail);
  pruneStrayConfigTierShells(host);
  syncShellStickyMetrics();
  scrollActiveSubnavIntoView(host,{instant:true});
  if(typeof requestAnimationFrame==='function'){
    requestAnimationFrame(()=>scrollActiveSubnavIntoView(host,{instant:true}));
  }
  icons(host);
}
function scrollActiveSubnavIntoView(scope=document,{instant=false}={}){
  if(!scope||typeof scope.querySelectorAll!=='function')return;
  const reduced=instant||state.reduceMotion
    ||Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches)
    ||['low','off'].includes(document.documentElement?.dataset?.motion);
  const behavior=reduced?'instant':'smooth';
  for(const nav of scope.querySelectorAll('.learning-hub-tabs, .data-page-nav, [role="tablist"]')){
    const active=nav.querySelector?.('[aria-current="page"], [aria-selected="true"]');
    if(!active||typeof active.scrollIntoView!=='function')continue;
    if(nav.scrollWidth<=nav.clientWidth+1)continue;
    active.scrollIntoView({behavior,inline:'center',block:'nearest'});
  }
}

/* 面板内的动态工作区挂载。这里只挂「当前真的出现在面板里」的那些——
   逐一探测容器是否存在，与 render() 里的做法一致。
 *
 * 每个挂载点单独试错。
 *
 * 这条护栏的由来是一次真实的整页失效：config-editor 的 endpointFor 读
 * `product.role()` 时没判空，而窗口注入比脚本执行晚（正常时序），
 * 于是它在 mountConfigEditor 里抛 TypeError——mountPanelWorkspaces() 是
 * 在 paintPanel() 里同步遍历调用的，一次未捕获的异常会让**后面所有挂载点
 * 全部不执行**。表现是「好几页同时空白」，而真正出问题的只有一个模块。
 *
 * 所以：一个工作区挂了就只记它一个，其余照挂。用 console.warn 而不是静默
 * 吞掉——静默失败正是上一轮难查的原因。
 *
 * 注意每个调用点是**独立实参**：不能把 try 包在循环里靠下标取函数，
 * 那样参数形状会变（有的 mount 收 element，有的收 {environment,model,news}）。 */
function guarded(label,run){
  try{ run(); }
  catch(failure){ console.warn('[陪伴小屋] 工作区挂载失败：'+label,failure); }
}
function mountPanelWorkspaces(){
  /* 自带版式的整页模块：容器在就挂，不在就卸。
     这两页此前只挂在老的 manage 路由（下面 render() 里那两行），而外壳重排后
     左栏走的是 section 面板——于是从新版小屋点「主动与联系」只会得到一个空的
     <section id="contactWorkspace">，钟面永远不出现；「学习与反思」同理。
     卸的那一路同样不能少：面板是整块 innerHTML 替换的，切走时不卸载的话
     联系页那条 80ms 的涟漪推进链会继续往已经丢弃的节点上写。 */
  const soulPresetsHost=$('#soulPresetsWorkspace');
  guarded('灵魂预设',()=>soulPresetsHost
    ?window.CompanionSoulPage?.mountPresets(soulPresetsHost,{onApplied:()=>{
      void product.refreshSummary?.();
      const host=$('#contactWorkspace');
      if(host)window.CompanionContactPage?.mount(host);
    }})
    :window.CompanionSoulPage?.unmountPresets());
  const soulProfileHost=$('#soulProfileWorkspace');
  guarded('角色灵魂画像',()=>soulProfileHost
    ?window.CompanionSoulPage?.mountProfile(soulProfileHost)
    :window.CompanionSoulPage?.unmountProfile());
  const contactHost=$('#contactWorkspace');
  guarded('主动与联系',()=>contactHost
    ?window.CompanionContactPage?.mount(contactHost)
    :window.CompanionContactPage?.unmount());
  const learningHost=$('#learningWorkspace');
  const readGrowthSources=()=>learningReviewSources({scopeKey:learningTab==='chain'?'growth':null});
  const growthSources=readGrowthSources();
  guarded('学习与反思',()=>learningHost
    ?growthSources.length
      ?window.CompanionLearningPage?.mount(learningHost,{sources:growthSources,getSources:readGrowthSources,layout:'chain',recordFocus:learningRecordFocus})
      :window.CompanionLearningPage?.unmount()
    :window.CompanionLearningPage?.unmount());
  const learningOverviewHost=$('#learningOverviewWorkspace');
  const behaviorHost=$('#behaviorLearningWorkspace');
  guarded('行为模仿',()=>behaviorHost
    ?window.CompanionBehaviorPage?.mount(behaviorHost,{api:roleConfigApi(product.role?.())})
    :window.CompanionBehaviorPage?.unmount());
  guarded('学习总览',()=>learningOverviewHost
    ?window.CompanionLearningOverviewPage?.mount(learningOverviewHost,{sources:learningReviewSources({includeGroups:true}),semantic:{global:true},getSources:()=>learningReviewSources({includeGroups:true})})
    :window.CompanionLearningOverviewPage?.unmount());
  const learningReviewHost=$('#learningReviewWorkspace');
  guarded('学习审阅中心',()=>learningReviewHost
    ?window.CompanionLearningReviewPage?.mount(learningReviewHost,{sources:learningReviewSources({includeGroups:true}),getSources:()=>learningReviewSources({includeGroups:true})})
    :window.CompanionLearningReviewPage?.unmount());
  const selfReviewHost=$('#selfReviewWorkspace');
  const reviewSources=learningReviewSources();
  reviewSources.getSources=()=>learningReviewSources();
  guarded('每日复盘',()=>selfReviewHost
    ?window.CompanionSelfReviewPage?.mount(selfReviewHost,{sources:reviewSources,state:'active'})
    :window.CompanionSelfReviewPage?.unmount());
  const decisionHost=$('#decisionWorkspace');
  guarded('决策页',()=>decisionHost
    ?window.CompanionDecisionPage?.mount(decisionHost,{groupSettingsMarkup:renderDecisionOriginal(),harassmentApi:harassmentEndpoint(),scopeKind:product.target?.()?.scope_kind||""})
    :window.CompanionDecisionPage?.unmount());
  const memoryHost=$('#memoryWorkspace');
  guarded('事实与经历',()=>memoryHost
    ?window.CompanionMemoryPage?.mount(memoryHost)
    :window.CompanionMemoryPage?.unmount());
  /* 卸载对记忆页尤其重要：它有一条 8 秒的自动刷新定时器（整理与事实视图），
     面板整块替换后不卸载的话，定时器会继续往丢弃的节点上发请求。 */
  const memorySettingsHost=$('#memorySettingsHost');
  guarded('整理策略',()=>memorySettingsHost
    ?window.CompanionMemorySettingsSection?.mount(memorySettingsHost)
    :window.CompanionMemorySettingsSection?.unmount());
  const maintenanceHost=$('#maintenanceWorkspace');
  guarded('治理与维护',()=>maintenanceHost
    ?window.CompanionMaintenancePage?.mount(maintenanceHost,{activeView:maintenancePane,onViewChange:onMaintenanceViewChange})
    :window.CompanionMaintenancePage?.unmount());
  const cacheSwitchHost=$('#cacheSurfaceSwitch');
  if(cacheSwitchHost&&!cacheSwitchHost.dataset.bound){
    cacheSwitchHost.dataset.bound='1';
    cacheSwitchHost.addEventListener('click',event=>{
      const btn=event.target?.closest?.('[data-cache-surface-btn]');
      if(!btn)return;
      const next=btn.dataset.cacheSurfaceBtn==='ledger'?'ledger':'telemetry';
      if(next!==maintenanceCacheSurface){
        maintenanceCacheSurface=next;
        syncMaintenanceCacheSurface(maintenancePane);
      }
    });
  }
  const tokenCacheHost=$('#tokenCacheDashboardWorkspace');
  guarded('Token 与缓存诊断仪表盘',()=>tokenCacheHost
    ?window.CompanionTokenCachePanel?.mount(tokenCacheHost,{view:maintenancePane==='cache'&&maintenanceCacheSurface==='telemetry'?'cache':''})
    :window.CompanionTokenCachePanel?.unmount());
  const diagnosticsHost=$('#replyDiagnosticsWorkspace');
  guarded('本会话回复诊断',()=>diagnosticsHost
    ?window.CompanionReplyDiagnostics?.mount(diagnosticsHost)
    :window.CompanionReplyDiagnostics?.unmount());
  const deliveryAuditHost=$('#deliveryAuditWorkspace');
  guarded('投递审计账本',()=>deliveryAuditHost
    ?window.CompanionDeliveryAuditPanel?.mount(deliveryAuditHost)
    :window.CompanionDeliveryAuditPanel?.unmount());
  const soulSandboxHost=$('#soulSandboxWorkspace');
  guarded('灵性沙盒',()=>soulSandboxHost
    ?window.CompanionSoulSandboxPanel?.mount(soulSandboxHost)
    :window.CompanionSoulSandboxPanel?.unmount());
  const contextEditorHost=$('#contextEditorWorkspace');
  guarded('上下文编辑器',()=>contextEditorHost
    ?window.CompanionContextEditorPanel?.mount(contextEditorHost)
    :window.CompanionContextEditorPanel?.unmount());
  if(!$('#setupGuideHost')&&!$('#legacyMigrationWorkspace'))guarded('首次配置引导卸载',()=>unmountSetupGuide());
  const roleStateHost=$('#roleStateWorkspace');
  const roleWeatherHost=$('#perceptionRoleWeatherWorkspace');
  if(roleStateHost)guarded('角色状态',()=>window.CompanionStatePage?.mount(roleStateHost,{section:roleStateHost.dataset.stateSection||'state',feature:roleStateHost.dataset.stateInitialFeature||''}));
  else if(!roleWeatherHost)guarded('角色状态',()=>window.CompanionStatePage?.unmount());
  const replyHost=$('#replyWorkspace');
  const decisionReplyHost=$('#decisionReplyWorkspace');
  const contextImageHost=$('#contextImageWorkspace');
  if(replyHost)guarded('回复表达与投递',()=>window.CompanionReplyPage?.mount(replyHost,{view:'expression',section:replyPane}));
  else if(decisionReplyHost)guarded('群聊回应决策',()=>window.CompanionReplyPage?.mount(decisionReplyHost,{view:'decision',
    onStatus:status=>window.CompanionDecisionPage?.updateReplyStatus?.(status)}));
  else if(contextImageHost)guarded('图片上下文理解',()=>window.CompanionReplyPage?.mount(contextImageHost,{view:'perception',
    perceptionModule:window.CompanionUnderstandingPage?.activeTab?.()||'overview',
    onStatus:status=>window.CompanionUnderstandingPage?.updateReplyStatus?.(status)}));
  else guarded('回复设置卸载',()=>window.CompanionReplyPage?.unmount());
  syncExpressionReplyWorkspace(expressionModule);
  const voiceDefaultsHost=$('#voiceReplyPolicyWorkspace');
  const pokePolicyHost=$('#pokePolicyWorkspace');
  const forwardIntakeHost=$('#forwardIntakeWorkspace');
  const groupToolBudgetHost=$('#groupToolBudgetWorkspace');
  const kvCompactionHost=$('#kvCompactionWorkspace');
  const layeredImageHost=$('#layeredImageHostWorkspace');
  guarded('语音默认值、戳一戳、合并转发上限、群聊工具步数与热缓存压缩',()=>voiceDefaultsHost||pokePolicyHost||forwardIntakeHost||groupToolBudgetHost||kvCompactionHost||layeredImageHost
    ?window.CompanionHostOptionsPage?.mount({voiceRoot:voiceDefaultsHost,pokeRoot:pokePolicyHost,
      forwardRoot:forwardIntakeHost,groupToolBudgetRoot:groupToolBudgetHost,kvCompactionRoot:kvCompactionHost,
      layeredImageRoot:layeredImageHost,
      onStatus:status=>window.CompanionUnderstandingPage?.updateHostOptions?.(status)})
    :window.CompanionHostOptionsPage?.unmount());
  const understandingRoot=$('#understandingPage');
  guarded('理解页',()=>understandingRoot
    ?window.CompanionUnderstandingPage?.mount(understandingRoot)
    :window.CompanionUnderstandingPage?.unmount());
  const expressionHost=$('#expressionWorkspace');
  if(expressionHost){
    const selected=learningScope('expression',product.selection())||learningScope('expression');
    guarded('表达学习',()=>selected
      ?window.CompanionExpressionLearningPage?.mount(expressionHost,{replyApi:selected.role.reply_api,
        scopeKind:selected.target.scope_kind,scopeKey:selected.key,
        target:selected.target,role:selected.role})
      :window.CompanionExpressionLearningPage?.unmount());
  }else guarded('表达学习卸载',()=>window.CompanionExpressionLearningPage?.unmount());
  const expressionSignalsHost=$('#expressionSignalsWorkspace');
  const readExpressionSources=()=>learningExpressionSources();
  const expressionSources=readExpressionSources();
  guarded('表达规则',()=>expressionSignalsHost&&expressionSources.length
    ?window.CompanionExpressionSignalsPage?.mount(expressionSignalsHost,{sources:expressionSources,getSources:readExpressionSources})
    :window.CompanionExpressionSignalsPage?.unmount());
  const expressionSamplesHost=$('#expressionSamplesWorkspace');
  guarded('表达学习素材',()=>expressionSamplesHost&&expressionSources.length
    ?window.CompanionExpressionSamplesPage?.mount(expressionSamplesHost,{sources:expressionSources,getSources:readExpressionSources})
    :window.CompanionExpressionSamplesPage?.unmount());
  if($('#setupGuideHost'))guarded('首次配置引导',()=>mountSetupGuide());
  else if($('#legacyMigrationWorkspace'))guarded('旧版资料迁入',()=>window.CompanionSetup?.mountMigration($('#legacyMigrationWorkspace')));
  /* 备份与还原。它只在「资料与维护」与「治理与维护」两页出现，
     两道 renderData() 各自会插入挂载点，这里按容器是否存在探测，
     不存在就不挂——与上面几行同一个做法。 */
  if($('#backupWorkspace'))guarded('备份与还原',()=>window.CompanionBackupPage?.mount($('#backupWorkspace')));
  else guarded('备份与还原卸载',()=>window.CompanionBackupPage?.unmount?.());
  if($('#storageWorkspace'))guarded('插件存储管理',()=>window.CompanionStoragePage?.mount($('#storageWorkspace')));
  else guarded('插件存储管理卸载',()=>window.CompanionStoragePage?.unmount?.());
  if($('#tuningWorkspace'))guarded('性能调优',()=>window.CompanionTuningPage?.mount($('#tuningWorkspace')));
  else guarded('性能调优卸载',()=>window.CompanionTuningPage?.unmount?.());
  if($('#configPortWorkspace'))guarded('配置导入导出',()=>window.CompanionConfigPortPage?.mount($('#configPortWorkspace')));
  else guarded('配置导入导出卸载',()=>window.CompanionConfigPortPage?.unmount?.());
  if($('#layersWorkspace'))guarded('设置层管理',()=>window.CompanionLayersPage?.mount($('#layersWorkspace')));
  else guarded('设置层管理卸载',()=>window.CompanionLayersPage?.unmount?.());
  guarded('配置分区',()=>renderConfigEditors());
  guarded('产出预览',()=>mountOutputPreviewImage());
  guarded('产出后端',()=>$('.output-page')?window.CompanionOutputPage?.mount($('.output-page')):window.CompanionOutputPage?.unmount());
  const imageMaterialsHost=$('#imageMaterialsWorkspace');
  guarded('参考素材与衣柜',()=>imageMaterialsHost
    ?window.CompanionImageMaterialsPage?.mount(imageMaterialsHost)
    :window.CompanionImageMaterialsPage?.unmount());
  function mountPerceptionSubpanels({modelTab=''}={}){
    const roleWeatherHost=$('#perceptionRoleWeatherWorkspace');
    if(roleWeatherHost){
      if(!isHiddenPerceptionHost(roleWeatherHost)&&!mountedPerceptionHosts.has(roleWeatherHost)){
        mountedPerceptionHosts.add(roleWeatherHost);
        guarded('角色状态',()=>window.CompanionStatePage?.mount(roleWeatherHost,{section:'weather',feature:''}));
      }
    }
    const modelHost=$('#modelWorkspace');
    if(modelHost){
      if(!isHiddenPerceptionHost(modelHost)&&!mountedPerceptionHosts.has(modelHost)){
        mountedPerceptionHosts.add(modelHost);
        const options=route==='manage'&&manageTab==='models'
          ?{initialTab:modelsPane,onTabChange:onModelsTabChange}
          :(modelTab?{initialTab:modelTab}:{});
        guarded('模型与连接',()=>window.CompanionModelsPage?.mount(modelHost,options));
      }
    }else guarded('模型与连接卸载',()=>window.CompanionModelsPage?.unmount?.());
    if($('#perceptionProviderWorkspace')){
      const nativeHost=$('[data-native-extension-host="reality"]');
      if(nativeHost&&!isHiddenPerceptionHost(nativeHost)&&!mountedPerceptionHosts.has(nativeHost)){
        mountedPerceptionHosts.add(nativeHost);
        guarded('现实触及设置',()=>window.CompanionNativeExtensionPanel?.mount(nativeHost,{extensionId:'reality'}));
      }
    }
    const mihomeHost=$('#mihomeStatusWorkspace');
    if(mihomeHost&&!isHiddenPerceptionHost(mihomeHost)&&!mountedPerceptionHosts.has(mihomeHost)){
      mountedPerceptionHosts.add(mihomeHost);
      guarded('米家设备管理',()=>window.CompanionNativeExtensionPanel?.mount(mihomeHost,{
        extensionId:'reality',device:'mihome',
        onApplied:()=>window.CompanionPerceptionOverviewPage?.refreshDevice?.('device-mihome'),
      }));
    }
    const huaweiHost=$('#huaweiHealthWorkspace');
    if(huaweiHost){
      if(!isHiddenPerceptionHost(huaweiHost)&&!mountedPerceptionHosts.has(huaweiHost)){
        mountedPerceptionHosts.add(huaweiHost);
        guarded('华为运动健康',()=>window.CompanionHuaweiHealthPage?.mount(huaweiHost));
      }
    }else guarded('华为运动健康',()=>window.CompanionHuaweiHealthPage?.unmount());
    const weatherSourceHost=$('#perceptionWeatherSourceWorkspace');
    if(weatherSourceHost){
      if(!isHiddenPerceptionHost(weatherSourceHost)&&!mountedPerceptionHosts.has(weatherSourceHost)){
        mountedPerceptionHosts.add(weatherSourceHost);
        guarded('天气数据源',()=>window.CompanionWeatherSourcePage?.mount(weatherSourceHost));
      }
    }else guarded('天气数据源',()=>window.CompanionWeatherSourcePage?.unmount());
    const screenAccessHost=document.querySelector('[data-screen-access]');
    if(screenAccessHost){
      if(!isHiddenPerceptionHost(screenAccessHost)&&!mountedPerceptionHosts.has(screenAccessHost)){
        mountedPerceptionHosts.add(screenAccessHost);
        guarded('屏幕读取授权',()=>window.CompanionScreenAccess?.mount(screenAccessHost));
      }
    }else guarded('屏幕读取授权',()=>window.CompanionScreenAccess?.unmount());
    const screenObservationHost=document.querySelector('[data-screen-observation]');
    if(screenObservationHost){
      if(!isHiddenPerceptionHost(screenObservationHost)&&!mountedPerceptionHosts.has(screenObservationHost)){
        mountedPerceptionHosts.add(screenObservationHost);
        guarded('最近主动识屏',()=>window.CompanionScreenObservation?.mount(screenObservationHost));
      }
    }else guarded('最近主动识屏',()=>window.CompanionScreenObservation?.unmount());
    const realityAccessHost=document.querySelector('[data-reality-access]');
    if(realityAccessHost){
      if(!isHiddenPerceptionHost(realityAccessHost)&&!mountedPerceptionHosts.has(realityAccessHost)){
        mountedPerceptionHosts.add(realityAccessHost);
        guarded('现实触及授权',()=>window.CompanionRealityAccess?.mount(realityAccessHost));
      }
    }else guarded('现实触及授权',()=>window.CompanionRealityAccess?.unmount());
    const nativeEnvHost=$('#nativeEnvironmentWorkspace');
    const nativeCalHost=$('#nativeCalendarWorkspace');
    const nativeModelHost=$('#nativeModelWorkspace');
    const nativeNewsHost=$('#nativeNewsWorkspace');
    const nativeHosts=[nativeEnvHost,nativeCalHost,nativeModelHost,nativeNewsHost].filter(Boolean);
    if(nativeHosts.length){
      const anyNativeVisible=nativeHosts.some(node=>!isHiddenPerceptionHost(node));
      if(anyNativeVisible&&!mountedPerceptionHosts.has(nativeHosts[0])){
        mountedPerceptionHosts.add(nativeHosts[0]);
        guarded('原生感知',()=>window.CompanionNativePerceptionPage?.mount({
          environment:nativeEnvHost,calendar:nativeCalHost,
          model:nativeModelHost,news:nativeNewsHost}));
      }
    }else guarded('原生感知卸载',()=>window.CompanionNativePerceptionPage?.unmount?.());
    mountPerceptionConfigEditors();
  }
  window.__companionMountPerceptionSubpanels = mountPerceptionSubpanels;
  const mobileConnectionHost=$('#mobileConnectionWorkspace');
  if(mobileConnectionHost)guarded('手机端连接',()=>
    window.CompanionNativeExtensionPanel?.mount(mobileConnectionHost,{extensionId:'reality',onlyGroup:'mobile'}));
  const semanticLearningHost=$('#semanticLearningWorkspace');
  const semanticExpressionHost=$('#semanticExpressionWorkspace');
  const semanticScope=semanticExpressionHost?learningScope('expression'):null;
  guarded('语义目录',()=>semanticLearningHost
    ?window.CompanionSemanticPage?.mount(semanticLearningHost,{view:'learning',globalSettingsOnly:true,scopeKey:'global-semantic-settings'})
    :semanticExpressionHost&&semanticScope
      ?window.CompanionSemanticPage?.mount(semanticExpressionHost,{view:'expression',
        target:semanticScope.target,selection:{target_id:semanticScope.target.target_id,role_id:semanticScope.role.role_id},
        scopeKey:semanticScope.key})
      :window.CompanionSemanticPage?.unmount());
  guarded('内置能力面板',()=>window.CompanionNativeExtensionPanel?.prune());
  guarded('拓展设置工作台',()=>mountInlineExtensionPanel($('#shellPanel')));
  if($('#perceptionOverviewWorkspace'))guarded('感知上下文',()=>window.CompanionPerceptionOverviewPage?.mount($('#perceptionOverviewWorkspace')));
  else if(!cachedPerceptionPanel)guarded('感知上下文卸载',()=>window.CompanionPerceptionOverviewPage?.unmount?.());
  mountPerceptionSubpanels();
  /* 外观与设置。它没有后端端点，读的写的是 :root 上的 data-* 与 localStorage，
     但"容器在就挂、不在就卸"这条照样要走：不卸的话，主题切换的叠化回调
     会继续操作已经丢弃的节点。 */
  const appearanceHost=$('#appearanceWorkspace');
  guarded('外观与设置',()=>appearanceHost
    ?window.CompanionAppearancePage?.mount(appearanceHost)
    :window.CompanionAppearancePage?.unmount());
  /* QQ 空间拓展：容器在就挂。挂载只负责「该不该读一次状态」，
     真正的读写与重画都在区块自己的函数里（见 mountQzoneSection）。 */
  guarded('QQ 空间拓展',()=>{if($('#actionQzoneBody'))mountQzoneSection();});
  const grants=$('#cepAuthorizationWorkspace');
  const activeCepDeepLink=grants&&window.CompanionCepAuthorization&&consumeActiveCepDeepLink();
  guarded('外部插件授权',()=>grants
    ?window.CompanionCepAuthorization?.mount(grants,{
      api:(method,path,body)=>product.request(method,path,body,{bypassCache:true}),
      diagnosticsApi:cepDiagnosticsRequest,
      getTarget:currentPermissionTarget,
      getPrivateWindows:concretePrivateWindowsForCep,
      selectPrivateWindow:win=>product.choose(win.target_id,win.role_id),
      openAccountSettings:()=>navigate('manage','host'),
      preferredExtension:activeCepDeepLink?.ext||'',
      focusOnMount:Boolean(activeCepDeepLink),
    })
    :window.CompanionCepAuthorization?.unmount());
  const cepPanelHost=$('#shellPanel');
  if(cepPanelHost&&cepPanelHost.querySelector?.('[data-cep-slot]')){
    guarded('能力面板槽位',()=>window.CompanionCepCapabilitySlots?.mountIn?.(cepPanelHost,{
      api:(method,path,body,reqOpts)=>product.request(method,path,body,reqOpts),
      onOpenConfigRoute:(cfgRoute,panel,triggerEl)=>navigateExtensionRoute(cfgRoute,{
        id:panel?.plugin_id||'',
        displayName:panel?.title||'',
        triggerEl,
      }),
      onNavigateSlot:(slot,panelId,slotRoute)=>navigateCepCapabilitySlot(slot,panelId,slotRoute),
      onNotify:message=>{if(message)toast(message);},
    }));
  }
}
function navigateCepCapabilitySlot(slot,panelId,slotRoute){
  const target=slotRoute||window.CompanionCepCapabilitySlots?.SLOT_ROUTES?.[slot];
  if(!target)return false;
  const jump=++tokenTaskSettingsJump;
  const subtab=target.modelsTab||'';
  const nav=navigate(target.next,target.tab,subtab);
  const finish=()=>{
    if(jump!==tokenTaskSettingsJump)return;
    requestAnimationFrame(()=>{
      if(jump!==tokenTaskSettingsJump)return;
      if(target.modelsTab)window.CompanionModelsPage?.selectTab?.(target.modelsTab,{notify:false});
      if(target.understandingTab)window.CompanionUnderstandingPage?.select?.(target.understandingTab,{focus:true});
      const safeId=globalThis.CSS?.escape?.(panelId)||String(panelId||'').replace(/["\\]/g,'\\$&');
      const selector=safeId?`[data-cep-panel="${safeId}"]`:`[data-cep-slot="${slot}"]`;
      waitAndFocusTarget({root:target.root,selector,highlight:true},jump);
    });
  };
  if(nav&&typeof nav.then==='function'){
    void nav.then(allowed=>{if(allowed!==false)finish();});
  }else if(nav!==false){
    finish();
  }
  return true;
}
let cepPendingBadgeScope='';
let cepPendingBadgeSeq=0;
let lastCepPendingDetail={pendingCount:0,label:'',pendingExtensionIds:[],pendingExtensionNames:[]};
let pendingCepDeepLink=null;
function parseCepDeepLinkParams(source){
  if(!source)return null;
  let section='',focus='',ext='';
  if(typeof source==='string'){
    const raw=source.startsWith('?')?source.slice(1):source;
    if(!raw)return null;
    try{
      const params=new URLSearchParams(raw);
      section=String(params.get('section')||'').trim();
      focus=String(params.get('focus')||'').trim();
      ext=String(params.get('ext')||params.get('extension_id')||'').trim();
    }catch{return null;}
  }else if(typeof source==='object'){
    section=String(source.section||'').trim();
    focus=String(source.focus||'').trim();
    ext=String(source.ext||source.extension_id||'').trim();
  }
  const cleanSection=/^[a-z0-9_-]{1,40}$/i.test(section)?section:'';
  const cleanFocus=/^[a-z0-9_-]{1,40}$/i.test(focus)?focus:'';
  const cleanExt=/^[A-Za-z0-9._-]{1,128}$/.test(ext)?ext:'';
  if(cleanFocus==='cep-auth'||(cleanSection==='action'&&!focus&&cleanExt)){
    return {section:'action',focus:'cep-auth',ext:cleanExt};
  }
  return null;
}
function consumeActiveCepDeepLink(){
  if(!pendingCepDeepLink)return null;
  if(Date.now()-pendingCepDeepLink.at>20000){
    pendingCepDeepLink=null;
    return null;
  }
  const link=pendingCepDeepLink;
  if(currentPermissionTarget()){
    pendingCepDeepLink=null;
  }
  return link;
}
function openCepDeepLink(link,{replace=false}={}){
  const parsed=parseCepDeepLinkParams(link);
  if(!parsed)return false;
  pendingCepDeepLink={...parsed,at:Date.now()};
  const targetTab=parsed.section||'action';
  const finish=()=>{
    if(window.CompanionShell?.section===targetTab&&$('#cepAuthorizationWorkspace')){
      const focused=window.CompanionCepAuthorization?.focusExtension?.(parsed.ext,{scroll:true});
      if(focused&&currentPermissionTarget())pendingCepDeepLink=null;
    }
  };
  const nav=navigate('manage',targetTab,'',{replace,scroll:false});
  if(nav&&typeof nav.then==='function'){
    return nav.then(allowed=>{if(allowed!==false)requestAnimationFrame(finish);return allowed;});
  }
  if(nav!==false)requestAnimationFrame(finish);
  return nav;
}
function concretePrivateWindowsForCep(){
  const allTargets=Array.isArray(product.targets?.())?product.targets():[];
  const role=product.role?.(),owner=product.roleTarget?.();
  const concrete=allTargets.filter(target=>target?.scope_kind==='private'
    &&target.participant_id&&target.participant_id!=='*'
    &&Array.isArray(target.roles)&&target.roles.length>0);
  const preferred=role&&owner
    ?concrete.filter(target=>target.bot_id===owner.bot_id&&target.roles.some(item=>item.role_id===role.role_id))
    :[];
  const rest=concrete.filter(target=>!preferred.includes(target));
  const ordered=[...preferred,...rest];
  const windows=ordered.map(target=>{
    const matchedRole=(role&&target.roles.find(item=>item.role_id===role.role_id))||target.roles[0];
    return {
      target_id:target.target_id,
      bot_id:target.bot_id,
      role_id:matchedRole.role_id,
      label:product.targetLabel?.(target)||target.display_name||target.participant_id,
      role_name:product.roleLabel?.(matchedRole)||matchedRole.role_name||matchedRole.role_id,
      account_label:product.accountLabel?.(target)||'',
      currentRole:Boolean(role&&owner&&target.bot_id===owner.bot_id&&matchedRole.role_id===role.role_id),
    };
  });
  const hasWildcardPrivate=allTargets.some(target=>target?.scope_kind==='private'&&target.participant_id==='*');
  return {windows,hasWildcardOnly:!windows.length&&hasWildcardPrivate};
}
function normalizeCepPendingDetail(detail){
  const count=Math.max(0,Number(detail?.pendingCount)||0);
  const ids=Array.isArray(detail?.pendingExtensionIds)?detail.pendingExtensionIds.filter(Boolean).map(String):[];
  const names=Array.isArray(detail?.pendingExtensionNames)?detail.pendingExtensionNames.filter(Boolean).map(String):[];
  const label=String(detail?.label||(count?`${count} 个扩展待确认`:''));
  return {pendingCount:count,label,pendingExtensionIds:ids,pendingExtensionNames:names};
}
function syncActionCepCallout(detail=lastCepPendingDetail){
  const callout=$('#actionCepPendingCallout');
  if(!callout)return;
  const info=normalizeCepPendingDetail(detail);
  if(info.pendingCount<=0){
    callout.hidden=true;
    callout.replaceChildren?.();
    return;
  }
  const names=info.pendingExtensionNames.length?info.pendingExtensionNames:info.pendingExtensionIds;
  const nameSummary=names.length>3
    ?`${names.slice(0,2).join('、')} 等 ${info.pendingCount} 个`
    :names.join('、');
  const heading=`${info.pendingCount} 个外部插件待确认联动${nameSummary?`：${nameSummary}`:''}`;
  callout.hidden=false;
  callout.innerHTML=`<div class="action-cep-callout-copy">`
    +`<span class="action-cep-callout-dot" aria-hidden="true"></span>`
    +`<span class="action-cep-callout-text"><strong>${escapeHTML(heading)}</strong><small>前往下方「外部插件授权」查看申请项目并决定是否共享。</small></span>`
    +`</div>`
    +`<button type="button" class="button small action-cep-callout-btn" data-action-cep-jump>去确认 ↓</button>`;
}
function applyCepPendingBadge(detail){
  const prevPending=lastCepPendingDetail.pendingCount>0;
  const info=normalizeCepPendingDetail(detail);
  lastCepPendingDetail=info;
  const {pendingCount:count,label}=info;
  if(isSimplePrivateView()&&prevPending!==(count>0)){
    renderShellNavigation();
    return;
  }
  const targets=[
    ...(document.querySelectorAll?.('[data-shell-section="action"]')||[]),
    ...(document.querySelectorAll?.('#navigationList [data-nav-tab="action"]')||[]),
  ];
  for(const button of targets){
    let badge=button.querySelector?.('[data-cep-pending-badge]');
    if(count>0){
      if(!badge){
        badge=document.createElement('span');
        badge.className='shell-cep-badge';
        badge.setAttribute('data-cep-pending-badge','');
        button.append(badge);
      }
      badge.textContent=count>9?'9+':String(count);
      badge.setAttribute('aria-label',label);
      badge.title=label;
    }else if(badge){
      badge.remove();
    }
  }
  syncActionCepCallout(info);
}
function summarizeCepPermissionsFallback(data){
  const extensions=Array.isArray(data?.extensions)?data.extensions:[];
  const titles=typeof nativePluginTitles==='function'?nativePluginTitles():{};
  const pendingExtensions=extensions.filter(row=>Boolean(
    row?.needs_review
    || (row?.connected&&Array.isArray(row?.requested)&&row.requested.length&&(!Array.isArray(row?.granted)||!row.granted.length)&&row?.decision_recorded!==true)
  ));
  const pendingCount=typeof data?.pending_count==='number'
    ?Math.max(0,data.pending_count)
    :pendingExtensions.length;
  const grantedCount=extensions.reduce(
    (sum,row)=>sum+(Array.isArray(row?.granted)?row.granted.length:0),
    0,
  );
  const needsAttention=pendingCount>0;
  const pendingExtensionNames=pendingExtensions.map(row=>{
    const id=String(row?.extension_id||'');
    return String(row?.display_name||row?.extension_name||row?.title||titles[id]||id||'外部扩展').trim();
  });
  return {
    connectedCount:extensions.filter(row=>Boolean(row?.connected)).length,
    grantedCount,
    pendingCount,
    needsAttention,
    pendingExtensionIds:pendingExtensions.map(row=>row.extension_id),
    pendingExtensionNames,
    label:needsAttention?(pendingCount===1?'1 个扩展待确认':`${pendingCount} 个扩展待确认`):'',
  };
}
async function refreshCepPendingBadge(force=false){
  const target=currentPermissionTarget();
  const key=target?`${target.target_id}:${target.bot_id}:${target.role_id}`:'';
  if(!target){
    cepPendingBadgeScope='';
    applyCepPendingBadge({pendingCount:0});
    return;
  }
  if(!force&&key===cepPendingBadgeScope)return;
  cepPendingBadgeScope=key;
  const seq=++cepPendingBadgeSeq;
  try{
    let summary=null;
    if(typeof window.CompanionCepAuthorization?.readPendingBadge==='function'){
      summary=await window.CompanionCepAuthorization.readPendingBadge({
        api:(method,path,body)=>product.request(method,path,body),
        getTarget:currentPermissionTarget,
      });
    }else{
      const data=await product.request('GET','integration/permissions',target);
      summary=summarizeCepPermissionsFallback(data);
    }
    if(seq!==cepPendingBadgeSeq)return;
    if(summary)applyCepPendingBadge(summary);
  }catch{}
}
window.addEventListener?.('companion:cep-permissions-updated',event=>{
  applyCepPendingBadge(event?.detail||{pendingCount:0});
});
window.addEventListener?.('companion:scope-changed',()=>{
  void refreshCepPendingBadge(false);
});
function currentPermissionTarget(){
  const target=product.target?.(), role=product.windowRole?.(), selected=product.selection?.();
  if(target?.scope_kind!=='private'||!target.participant_id||target.participant_id==='*'||!role||!selected
    ||selected.target_id!==target.target_id||selected.bot_id!==target.bot_id||selected.role_id!==role.role_id)return null;
  return {target_id:target.target_id,bot_id:target.bot_id,role_id:role.role_id};
}
/* 界面自己换了主题时通知外观页重读。
   为什么不让调用方直接重挂：重挂会走 unmount→mount，把 root 换成新节点，
   正在进行的主题叠化覆层会跟着重建，看着像闪了一下。
   外观页因此暴露 refresh()——保留节点，只重读令牌与按下态。 */
function notifyAppearanceChanged(){
  window.CompanionAppearancePage?.refresh?.();
}

/* 只测量场景之外的空间：天气栏、家具条和底部留白随字号与密度变化。
   不观察场景高度，避免高度过渡中的 resize 反过来改写目标尺寸。 */
let stageSpaceFrame=0,stageSpaceObserver=null;
function measureStageSpace(){
  const scene=$('#stageScene'),strip=$('#stageFurniture'),body=$('.shell-body');
  if(!scene||!strip||!body||window.CompanionShell?.section||arrangementDraft)return;
  if(typeof getComputedStyle!=='function'||typeof scene.getBoundingClientRect!=='function'||!scene.parentElement)return;
  const number=value=>parseFloat(value)||0;
  const region=scene.parentElement,regionStyle=getComputedStyle(region);
  const bodyStyle=getComputedStyle(body);
  const stripStyle=getComputedStyle(strip),sceneStyle=getComputedStyle(scene);
  const topChrome=(scene.getBoundingClientRect().top-region.getBoundingClientRect().top)+number(bodyStyle.paddingTop);
  const reserved=topChrome
    +strip.getBoundingClientRect().height+number(regionStyle.rowGap)
    +number(sceneStyle.marginBottom)+number(stripStyle.marginTop)+number(stripStyle.marginBottom)
    +number(bodyStyle.paddingBottom);
  scene.style.setProperty('--shell-stage-chrome',`${Math.ceil(reserved)}px`);
  window.CompanionHomeSidebar?.syncScrollFade?.();
}
function syncStageSpace(immediate=false){
  if(!stageSpaceObserver&&typeof ResizeObserver==='function'){
    const environment=$('[data-home-environment]'),strip=$('#stageFurniture');
    if(!environment||!strip)return;
    stageSpaceObserver=new ResizeObserver(()=>syncStageSpace(false));
    stageSpaceObserver.observe(environment);
    stageSpaceObserver.observe(strip);
    window.addEventListener('resize',()=>syncStageSpace(false));
  }
  if(immediate===true){
    if(stageSpaceFrame&&typeof cancelAnimationFrame==='function'){cancelAnimationFrame(stageSpaceFrame);stageSpaceFrame=0;}
    measureStageSpace();
    return;
  }
  if(stageSpaceFrame||typeof requestAnimationFrame!=='function')return;
  stageSpaceFrame=requestAnimationFrame(()=>{
    stageSpaceFrame=0;
    measureStageSpace();
  });
}

/* 外壳重绘：左栏导航、小屋速览条、右栏状态、下方面板。
   小屋本身只在签名变化时重挂（见 render）。

   帧循环与尺寸在这里统一跟随「是否在首页」——放在这里而不是 render()，
   家具选择只调 renderShell()，因此帧循环与页面导航共用这个出口。 */
let shellNavFadeObserver=null;
let shellStickyRailObserver=null;
let shellNavFontsReadyBound=false;
function syncShellNavFade(nav=$('#shellNav')){
  if(!nav)return;
  const maxScroll=Math.max(0,nav.scrollWidth-nav.clientWidth);
  if(maxScroll<=2){
    nav.dataset.fadeLeft='0';
    nav.dataset.fadeRight='0';
    return;
  }
  nav.dataset.fadeLeft=nav.scrollLeft>2?'1':'0';
  nav.dataset.fadeRight=nav.scrollLeft<maxScroll-2?'1':'0';
}
function scheduleShellNavFadeRefresh(nav=$('#shellNav')){
  if(!nav)return;
  syncShellNavFade(nav);
  if(typeof requestAnimationFrame==='function'){
    requestAnimationFrame(()=>{
      if(nav.isConnected!==false)syncShellNavFade(nav);
    });
  }
}
function syncShellStickyMetrics(){
  const rail=$('#homeShell > .rail');
  const root=document.documentElement;
  if(!rail||!root)return;
  const isMobile=window.innerWidth<=760;
  if(!isMobile){
    root.style.removeProperty('--shell-sticky-top');
    return;
  }
  const rect=rail.getBoundingClientRect();
  if(rect.height>0&&rect.width>rect.height){
    root.style.setProperty('--shell-sticky-top',`${Math.ceil(rect.height)}px`);
  }
}
function bindShellNavChrome(nav){
  if(!nav)return;
  if(nav.dataset.fadeBound!=='1'){
    nav.dataset.fadeBound='1';
    nav.addEventListener('scroll',()=>syncShellNavFade(nav),{passive:true});
    window.addEventListener('resize',()=>{syncShellStickyMetrics();syncShellNavFade(nav);},{passive:true});
  }
  if(!shellNavFontsReadyBound&&typeof document!=='undefined'&&document.fonts?.ready&&typeof document.fonts.ready.then==='function'){
    shellNavFontsReadyBound=true;
    document.fonts.ready.then(()=>scheduleShellNavFadeRefresh($('#shellNav')),()=>{});
  }
  if(typeof ResizeObserver==='function'){
    if(!shellNavFadeObserver){
      shellNavFadeObserver=new ResizeObserver(()=>syncShellNavFade($('#shellNav')));
      shellNavFadeObserver.observe(nav);
    }
    const rail=$('#homeShell > .rail');
    if(rail&&!shellStickyRailObserver){
      shellStickyRailObserver=new ResizeObserver(()=>syncShellStickyMetrics());
      shellStickyRailObserver.observe(rail);
    }
  }
  syncShellStickyMetrics();
  scheduleShellNavFadeRefresh(nav);
}
let navigationListMarkupCache='';
function renderShellNavigation(){
  const navigationList=$('#navigationList');
  if(navigationList){const nextNav=navigationMarkup();if(nextNav!==navigationListMarkupCache||!navigationList.childElementCount){navigationListMarkupCache=nextNav;navigationList.innerHTML=nextNav;icons(navigationList);}}
  const shell=window.CompanionShell;
  const helpLink=$('.rail-foot [data-shell-section="help"]');
  if(shell?.section==='help')helpLink?.setAttribute('aria-current','page');
  else helpLink?.removeAttribute('aria-current');
  const nav=$('#shellNav');
  if(nav){
    const simplePrivate=isSimplePrivateView();
    const simplePrivateShowGroup=keepsGroupInSimplePrivate();
    const simplePrivateShowAction=keepsActionInSimplePrivate();
    const viewMode=simplePrivate?'simple_private':'full';
    /* 重建缓存键必须带上布局（隐藏项 + 顺序）：
       只认 viewMode 的话，用户在「外观与设置」里改了导航，左栏不会跟着变。 */
    const railKey=viewMode+'|'+String(simplePrivateShowGroup)+'|'+String(simplePrivateShowAction)+'|'+JSON.stringify(railLayoutParams());
    /* 导航保留同一批按钮，切页时只更新选中态，键盘焦点与悬停不被重绘抹掉。 */
    if(!nav.querySelector('[data-shell-section]')||nav.dataset.railKey!==railKey){
      nav.innerHTML=shell?.railHTML({simplePrivate,simplePrivateShowGroup,simplePrivateShowAction,...railLayoutParams()})||'';
      nav.dataset.railKey=railKey;
      nav.dataset.viewMode=viewMode;
      delete nav.dataset.selectionKey;
      icons(nav);
    }
    let activeNavLink=null;
    nav.querySelectorAll('[data-shell-section]').forEach(link=>{
      const active=link.dataset.shellSection===shell?.section;
      link.setAttribute('aria-pressed',String(active));
      if(active){activeNavLink=link;link.setAttribute('aria-current','page');}
      else link.removeAttribute('aria-current');
    });
    syncRailTierFiltering();
    bindShellNavChrome(nav);
    window.CompanionPageMotion?.syncNavigation(nav);
    applyCepPendingBadge(lastCepPendingDetail);
    /* 只在切换分区时将选中项带入视野，避免数据刷新打断手动滚动。
       桌面端只滚动中间的配置列表，手机端使用横向导航带。 */
    const navSelectionKey=String(shell?.section||'home');
    if(nav.dataset.selectionKey!==navSelectionKey){
      nav.dataset.selectionKey=navSelectionKey;
      requestAnimationFrame(()=>{
        if(!nav.isConnected||nav.dataset.selectionKey!==navSelectionKey)return;
        if(activeNavLink?.isConnected&&nav.scrollHeight>nav.clientHeight+1){
          const navRect=nav.getBoundingClientRect(),linkRect=activeNavLink.getBoundingClientRect();
          if(linkRect.top<navRect.top)nav.scrollTop+=Math.floor(linkRect.top-navRect.top);
          else if(linkRect.bottom>navRect.bottom)nav.scrollTop+=Math.ceil(linkRect.bottom-navRect.bottom);
        }
        if(nav.scrollWidth<=nav.clientWidth+1){nav.scrollLeft=0;syncShellNavFade(nav);return;}
        let left=0;
        if(activeNavLink?.isConnected){
          const navRect=nav.getBoundingClientRect(),linkRect=activeNavLink.getBoundingClientRect();
          if(linkRect.left>=navRect.left+24&&linkRect.right<=navRect.right-24){syncShellNavFade(nav);return;}
          left=Math.max(0,activeNavLink.offsetLeft-(nav.clientWidth-activeNavLink.offsetWidth)/2);
        }
        const behavior=state.reduceMotion||matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth';
        if(Math.abs(nav.scrollLeft-left)>1){
          if(typeof nav.scrollTo==='function')nav.scrollTo({left,behavior});
          else nav.scrollLeft=left;
        }
        syncShellNavFade(nav);
      });
    }
  }
}

function renderShell(){
  window.CompanionRoomAnimation?.sync();
  renderShellNavigation();
  const shell=window.CompanionShell;
  /* 首页的主要内容在小屋右栏，配置分区的主要内容在面板。 */
  const skipLink=$('.skip-link');
  if(skipLink)skipLink.setAttribute('href',shell?.section?'#shellPanel':'#shellSide');
  const label=manageTabs.find(([id])=>id===shell?.section)?.[2]
    ||lifeTabs.find(([id])=>id===shell?.view)?.[2]
    ||directory.find(item=>item.station===shell?.furniture)?.name
    ||(shell?.furniture==='wardrobe'?'衣柜陈设':'陪伴小屋');
  const breadcrumb=$('#breadcrumb');
  if(breadcrumb){
    const crumbKey=`${shell?.section?'插件配置':'小屋'}|${label}`;
    if(breadcrumb.dataset?.crumbKey!==crumbKey||!breadcrumb.childElementCount){
      breadcrumb.innerHTML=`<span>${shell?.section?'插件配置':'小屋'}</span>${I('chevron-right')}<strong>${label}</strong>`;
      if(breadcrumb.dataset)breadcrumb.dataset.crumbKey=crumbKey;
      icons(breadcrumb);
    }
  }
  document.title='陪伴小屋';
  renderHomeEnvironment();
  renderStageBar();
  renderShellSide();
  paintPanel();
  if(shell?.section==='output')activateOutputTab(outputTabId);
  /* 面板绘制后 iframe 才存在；分区和家具切换也从这里挂载。 */
  product.mountWorkspace();
  window.CompanionShell?.paint();
  if(!litePerformanceMode)syncStageSpace();
  if(litePerformanceMode)armHomeAgendaClock();
  const shellView=window.CompanionShell?.view||null;
  const mount=$('[data-voxel-room]');
  if(shellView==='state'&&(!shellViewInitialized||shellRenderedView!=='state'))scheduleStatusBuild(mount);
  if(shellViewInitialized&&shellRenderedView==='state'&&shellView!=='state')entranceHandle?.skip();
  shellRenderedView=shellView;
  shellViewInitialized=true;
  const away=Boolean(window.CompanionShell?.section);
  voxelController?.setActive?.(!away&&!window.CompanionRoomAnimation?.opened);
  if(away)entranceHandle?.skip();
  /* 缩略态下小屋是个返回按钮，所以要可聚焦、要有语义；
     首页时它是场景，不该出现在 Tab 序列里。 */
  const scene=$('#stageScene');
  if(scene){
    if(away){scene.tabIndex=0;scene.setAttribute('role','group');scene.setAttribute('aria-label','角色小屋卡片，按 Enter 返回小屋');}
    else{scene.removeAttribute('tabindex');scene.removeAttribute('role');scene.removeAttribute('aria-label');}
  }
  /* 布局刚变（缩略 ↔ 放大），canvas 尺寸要重新量。等下一帧是因为
     data-away 刚由 paint() 写上，此刻浏览器还没算完布局，
     getBoundingClientRect 拿到的仍是旧尺寸。控制器的 ResizeObserver
     也会触发同一个 resize()，重复调用无害。 */
  if(voxelController)requestAnimationFrame(()=>voxelController?.resize?.());
  /* 小屋里选中家具时，让它也飞过去。相机移动与面板切换是同一件事的两面。 */
  if(voxelController&&window.CompanionShell?.furniture){
    voxelController.focus?.(window.CompanionShell.furniture);
  }
}

function renderHomeEnvironment(){
  const host=$('[data-home-environment]');
  if(!host||!window.CompanionHomeEnvironment)return;
  if(liteHomeSuspended()){
    window.CompanionHomeEnvironment?.suspend?.();
    return;
  }
  const current=product.role();
  const connection=product.connection();
  window.CompanionHomeEnvironment.render(host,{
    state:product.data.state,life:product.data.life,scopeKey:product.scopeKey(),
    autoScene:state.sceneMode==='auto',currentScene:state.scene,
    onSceneChange:scene=>{
      if(arrangementDraft)return false;
      state.scene=scene;syncEnvironment(state);return true;
    },
    loading:connection.state==='checking'||Boolean(product.summaryPending?.()),
    requestWeather:(force=false)=>current?.state_api
      ?product.request('GET',product.relative(current.state_api)+'/weather',force?{refresh:'1'}:undefined)
      :Promise.resolve({state:'unavailable'}),
  });
}

/* === 离开配置前拦一次未保存的改动 ===
 *
 * 配置编辑器的草稿只活在实例里：换分区、点家具、回到小屋、切到别的管理页，
 * 面板整块重绘，`unmount()` 就把草稿清掉。此前这条路径上没有任何提示——
 * 改了二十个字段、手滑点了左栏另一项，草稿直接没了，而且没有任何痕迹。
 *
 * 只在真的存在未保存改动时才弹窗；保存过就立即放行，不给日常操作加摩擦。
 * 返回 true 表示「已经接管，调用方不要再执行原动作」（确认框是异步的）。
 */
/* 未保存改动的两个来源：工作台内核 + 页面级注册表（page-guards.js）。
   此前只问工作台，房间布置、角色档案、感知分段、模型配置、语义草稿、
   开始使用向导这些自带草稿的编辑面换页时会被静默丢弃。 */
function dirtyDrafts(){
  const pending=[];
  try{pending.push(...(window.CompanionWorkbench?.dirtyEditors?.()||[]));}catch(error){console.warn('[陪伴小屋] 工作台脏检查失败',error);}
  try{pending.push(...(product.workspaceDirtyDrafts?.()||[]));}catch(error){console.warn('[陪伴小屋] 嵌入工作区脏检查失败',error);}
  try{pending.push(...(window.CompanionPageGuards?.dirty?.()||[]));}catch(error){console.warn('[陪伴小屋] 页面脏检查失败',error);}
  return pending;
}
function confirmDirtyDrafts(pending){
  if(draftConfirmation)return draftConfirmation;
  if(!pending.length)return true;
  if(typeof window.CompanionConfirm!=='function')return false;
  const resolveDrafts=async action=>{
    for(const item of pending){
      if(typeof item[action]!=='function'){
        if(action==='save')return {error:`「${item.title||item.group||item.id}」需要回到原配置中确认保存。`};
        continue;
      }
      const result=await item[action]();
      if(result!==true)return {error:`${item.title||item.group||item.id}：${result?.error||'操作未完成，改动仍保留。'}`};
    }
    return true;
  };
  draftConfirmation=Promise.resolve(window.CompanionConfirm({
    title:'还有未保存的改动',
    message:'以下配置还没有保存。可以保存后切换，或放弃这些改动。',
    details:pending.map(item=>({title:item.title||item.group||item.id,
      fields:item.fields?.length?item.fields:['当前编辑的配置']})),
    confirmText:'放弃并切换',
    cancelText:'继续编辑',
    onSave:()=>resolveDrafts('save'),
    onConfirm:()=>resolveDrafts('discard'),
    danger:true,
  })).then(ok=>ok===true).finally(()=>{draftConfirmation=null;});
  return draftConfirmation;
}

/* 整页关闭 / 刷新同样会丢掉草稿，浏览器只允许用原生提示拦一下。 */
window.addEventListener('beforeunload',event=>{
  if(!dirtyDrafts().length)return;
  event.preventDefault();
  event.returnValue='';
});

/* 页面级脏检查的注册表。每个编辑面只导出 isDirty()，名字在这里给，
   所以新增页面不必再改离开逻辑。房间布置的草稿在 app.js 作用域里，
   直接比较当前布局与进入布置时的快照。 */
function registerPageGuards(){
  const guards=window.CompanionPageGuards;
  if(!guards?.register)return;
  const add=(id,title,check,actions={})=>guards.register(id,title,check,actions);
  add('room-editor','布置房间',()=>{
    if(!arrangementDraft||!voxelController)return false;
    try{return JSON.stringify(voxelController.getLayout())!==JSON.stringify(arrangementDraft.layout);}catch{return false;}
  },{fields:()=>['小屋主题与家具布置'],save:()=>finishRoomEditor(true),
    discard:()=>finishRoomEditor(false)});
  const page=(id,title,name)=>add(id,title,()=>window[name]?.isDirty?.()===true,{
    fields:()=>window[name]?.changedFields?.()||[],
    save:()=>window[name]?.saveBeforeLeave?.()??{error:'请回到原配置中确认保存。'},
    discard:()=>window[name]?.discardChanges?.()??true,
  });
  page('core-user','核心用户关系','CompanionSelfRelationship');
  page('role-profile-draft','角色档案草稿','CompanionRoleProfileDraft');
  page('soul-profile','角色灵魂画像','CompanionSoulPage');
  page('perception','感知配置','CompanionNativePerceptionPage');
  page('models','模型与连接','CompanionModelsPage');
  page('semantic','语义校验','CompanionSemanticPage');
  page('setup','开始使用','CompanionSetup');
}
registerPageGuards();

/* 选家具：改外壳状态 → 重绘右栏与面板 → 飞镜头。
   镜头由 renderShell 统一处理，避免两处各飞一次互相顶掉。 */
function chooseFurniture(id){
  const shell=window.CompanionShell;
  if(!shell)return;
  const ticket=++navigationIntent;
  return afterPageLeave(ticket,()=>{
    shell.selectFurniture(id);
    route='life';lifeTab='home';lifeWorkspaceTab='archive';
    try{if(location.hash!=='#life')history.pushState(null,'','#life');}catch{}
    renderShell();
    const needed=routeAssetsForCurrentState();
    if(areRouteAssetsReady(needed.bundles,needed.styles))return true;
    return ensureRouteAssets(needed.bundles,{styles:needed.styles}).then(()=>{
      if(ticket!==navigationIntent||shell.furniture!==id)return false;
      paintPanel();
      return true;
    },error=>{
      console.warn('[陪伴小屋] 家具页面加载失败',error);
      if(ticket===navigationIntent&&shell.furniture===id)paintRouteLoadError($('#shellPanel'),error);
      return false;
    });
  });
}
/* 选配置分区：换下方面板，小屋退到背景（不销毁）。 */
function chooseSection(id){
  return navigate('manage',id);
}
/* 回到首页：清掉分区选择，面板回到小屋总览。
   小屋本身没被销毁过，所以这一步不需要重建——它只是从窄条放大回来，
   取景仍是离开时的那个机位。 */
function backHome(){
  return navigate('life','home');
}
function render(){
  product.unmountWorkspace();
  window.CompanionMemoryPage?.unmount();
  window.CompanionMemorySettingsSection?.unmount();
  window.CompanionImageMaterialsPage?.unmount();
  window.CompanionStatePage?.unmount();
  window.CompanionSemanticPage?.unmount();
  window.CompanionPerceptionPage?.unmount();
  const shellPanelHost=$('#shellPanel');
  const goingToPerception=route==='manage'&&manageTab==='perception';
  const hasValidCachedPerception=isCachedPerceptionPanelValid();
  const keepingLivePerception=Boolean(goingToPerception&&!cachedPerceptionPanel&&canParkPerceptionPanel(shellPanelHost));
  if(!goingToPerception&&canParkPerceptionPanel(shellPanelHost)){
    parkPerceptionPanel(shellPanelHost);
  }else if(!hasValidCachedPerception&&!keepingLivePerception){
    discardPerceptionPanelCache({unmount:true});
  }
  window.CompanionNativePerceptionPage?.unmount?.(
    (isCachedPerceptionPanelValid()||keepingLivePerception)?{silent:true}:undefined
  );
  window.CompanionHuaweiHealthPage?.unmount();
  window.CompanionWeatherSourcePage?.unmount();
  window.CompanionScreenAccess?.unmount();
  window.CompanionRealityAccess?.unmount();
  window.CompanionScreenObservation?.unmount();
  window.CompanionModelsPage?.unmount();
  window.CompanionExpressionLearningPage?.unmount();
  window.CompanionExpressionSignalsPage?.unmount();
  window.CompanionExpressionSamplesPage?.unmount();
  window.CompanionSelfReviewPage?.unmount();
  unmountSetupGuide();
  window.CompanionBackupPage?.unmount();
  window.CompanionStoragePage?.unmount();
  window.CompanionTuningPage?.unmount();
  window.CompanionConfigPortPage?.unmount();
  /* Release editor registrations before replacing their DOM. */
  unmountConfigEditors();
  if(arrangementDraft)finishRoomEditor(false);
  updateAppearance();

  /* === 路由与外壳选择的同步 ===
     旧的 route/lifeTab/manageTab 仍被大量渲染函数与深链接依赖，
     所以保留；但外壳的「选中的分区」才是下方面板的主驱动。
     两者在这里对齐：走 manage 路由就等于选中那个分区。

     这一步必须在挂载小屋之前：mountStage() 要读 shell.section 决定
     播不播入场，深链接直接落到配置分区时那个值必须已经是有的。
     反过来写会让入场在小屋缩成窄条之后再播一遍。 */
  if(route==='manage'&&manageTab)window.CompanionShell?.selectSection(manageTab);

  /* === 小屋：同一个实例全程存活 ===
   *
   * 首页内的变化（点家具、看家具目录、看生活观察）完全不动它——相机位姿、
   * 巡游状态、布景全部保留。这也是它值得被放进栅格而不是 #main 的原因。
   *
   * 选了左侧某一项配置分区时它退到背景（缩成面板上方的窄条，见 shell.css），
   * 但**不销毁**：相机机位（控制器内部的 U）与布景保持着，回到首页时
   * 不需要重建、也不需要重播入场序列。
   *
   * 代价是缩略期间仍有一个 WebGL 场景在页面上。用 setActive(false) 停帧
   * 把最主要的开销掐掉（它内部是 cancelAnimationFrame），剩下的只有一个
   * 静态 canvas；这是「保留取景」与「零开销」之间刻意的取舍。
   *
   * 宿主分批返回的布局和环境数据直接更新当前场景。
   * 帧循环的开关不在这里，统一由 renderShell() 负责（它也是 backHome()
   * 唯一会走的路径）——两处各写一遍迟早会漏掉其中一条。
   */
  if(stageMounted)refreshStageForScope();
  else mountStage();

  /* #main 承载「事实与经历」——它不是小屋的家具，也不是某一项分区配置，
     放面板里层级不对。其余路由（life / manage）都交给外壳面板渲染，
     所以 #main 留空并隐藏。

     「人物与关系」曾经也走这条整页分支，但它现在由 `relationships`
     工作区承担（真端点、真权限数据），那个靠 peopleEntries 常量拼出来的
     预览版本已删除，所以这里不再有 people 这一项。 */
  const fullPage={memories:renderMemories}[route];
  const main=$('#main');
  if(fullPage){
    main.hidden=false;
    const mainNeed=routeAssetsForDestination({next:route,tab:'',subtab:''});
    if(!areRouteAssetsReady(mainNeed.bundles,mainNeed.styles)){
      main.innerHTML='<div class="console-loading" role="status" aria-live="polite">正在加载页面模块…</div>';
    }else{
      main.innerHTML=fullPage();
      if(route==='memories'){const memoryHost=$('#memoryWorkspace');if(memoryHost)window.CompanionMemoryPage?.mount(memoryHost);}
      if($('#memorySettingsHost'))window.CompanionMemorySettingsSection?.mount($('#memorySettingsHost'));
      if($('#setupGuideHost'))mountSetupGuide();
      renderConfigEditors();
    }
  }else{
    main.hidden=true;
    main.innerHTML='';
  }
  /* 主动与联系与学习与反思都是「自带版式」的整页模块，挂载统一由
     mountPanelWorkspaces() 按容器是否存在负责——它们只出现在外壳面板里，
     这里再按 manageTab 挂一遍会和面板那一次叠成两份（mount() 会先 unmount，
     于是第二次挂载顶掉第一次，请求白跑一遍、动画也重播一次）。 */
  renderShell();
  updateHostChrome();
}
/* 体素搭建只属于拓展页首次打开；切换小屋内视图不重播入口。 */
let entrancePlayed=false, entranceHandle=null, entranceRunId=0;
let entranceRegion=null;
let entrancePhase='';
const pendingEntranceUpdates=new Set();
let searchWarmDeferred=false;
function isEntrancePulling(){
  return Boolean(entranceHandle&&!entranceHandle.skipped&&(entrancePhase==='prime'||entrancePhase==='pull')&&!window.CompanionShell?.section&&!arrangementDraft);
}
function flushDeferredEntranceUpdates(){
  if(!pendingEntranceUpdates.size)return;
  const kinds=[...pendingEntranceUpdates];
  pendingEntranceUpdates.clear();
  if(kinds.includes('full')){
    discardStalePerceptionPanelCache({unmount:false});
    if(stageMounted)refreshStageForScope();
    renderHomeEnvironment();
    renderStageBar();
    renderShellSide();
    syncFurniturePanelStatus();
    updateHostChrome();
    icons();
    return;
  }
  if(kinds.includes('integration-refresh'))discardStalePerceptionPanelCache({unmount:false});
  if(kinds.includes('room-layout')||kinds.includes('integration-refresh')||kinds.includes('extension-cards-refresh')||kinds.includes('state-refresh')){
    if(stageMounted)refreshStageForScope();
    else syncMountedStageIntegrations();
  }
  if(kinds.includes('world-globe-refresh'))syncWorldGlobeTelemetry();
  renderStageBar();
  renderShellSide();
  if(kinds.includes('state-refresh'))renderHomeEnvironment();
  syncFurniturePanelStatus();
  if(kinds.includes('integration-refresh')){
    const grid=$('#directoryGrid');if(grid)grid.innerHTML=directoryCards();
    window.CompanionNativeExtensionPanel?.refreshStatus();
  }
  if(kinds.includes('room-layout'))updateFurnitureDirectory();
  icons();
}
function scheduleSearchCatalogWarm(){
  const entranceBusy=Boolean(entranceHandle&&!entranceHandle.skipped)
    ||(!litePerformanceMode&&!entrancePlayed&&!window.CompanionShell?.section&&route==='life');
  if(entranceBusy){searchWarmDeferred=true;return;}
  searchWarmDeferred=false;
  warmSearchCatalogWhenIdle();
}
let statusBuildScheduled=false;
function scheduleStatusBuild(mount){
  if(litePerformanceMode||!mount||!stageMounted||entrancePlayed||statusBuildScheduled)return;
  statusBuildScheduled=true;
  queueMicrotask(()=>{
    statusBuildScheduled=false;
    if(!mount.isConnected){document.documentElement.dataset.roomReady="";return;}
    const shell=window.CompanionShell;
    if(shell?.view!=="state"){
      if(!shell?.section)startEntrance(mount,true);
      else document.documentElement.dataset.roomReady="";
      return;
    }
    startEntrance(mount,true);
  });
}
function startEntrance(mount,buildFromBottom=false){
  if(entrancePlayed){
    document.documentElement.dataset.roomReady="";
    return;
  }
  entrancePlayed=true;
  startEntranceRun(mount,buildFromBottom);
}
function startEntranceRun(mount,buildFromBottom){
  if(!window.CompanionEntrance||!voxelController){
    /* 没有入场可播（脚本没到、控制器不在、或已经播过）。首屏闸门此时
       没有别的放行路径，直接放行，否则用户对着空屏等兜底超时。 */
    document.documentElement.dataset.roomReady="";
    return;
  }
  const stage=mount.closest('.room-stage')||mount;
  const region=stage.closest('.stage-region')||stage;
  entranceRegion=region;
  const runId=++entranceRunId;
  /* 先关闭外壳的高度过渡，再测量真正的 3D 内容框。
     栅格、标题和家具条始终占着最终位置；只有 voxel-room 脱离布局做拉远，
     所以按钮不会跟着缩小，交回布局时也不会重新挤压场景高度。 */
  document.body.classList.remove('entrance-settled');
  document.body.classList.add('is-entrance');
  const probe=buildFromBottom?null:window.CompanionEntrance.stageGeometry(mount,{width:innerWidth,height:innerHeight});
  if(!buildFromBottom&&!probe){
    /* 量不到（display:none、尺寸为 0、或小屋在缩略态）就整段略过，
       直接呈现终态。硬播会在一个 0 尺寸的容器上算出无意义的缩放。 */
    console.warn('小屋尺寸不可测，跳过入场序列');
    settleEntrance(region);
    /* 略过也要放行首屏：这条 return 之后没有任何人会走到 settleEntrance，
       不放行就等于让用户对着空屏等兜底超时。 */
    document.documentElement.dataset.roomReady="";
    return;
  }
  if(probe)probe.radius=Math.max(0,parseFloat(getComputedStyle(stage).borderTopLeftRadius)-stage.clientLeft)||0;
  if(!buildFromBottom)document.body.classList.add('is-entrance-pull');
  region.classList.add('is-entrance');
  try{
    const handle=window.CompanionEntrance.run(voxelController,mount,{
      buildFromBottom,
      /* 定格后交回当前时段的光照，别把用户选的时段冲掉。 */
      light:state.scene==='evening'?'dusk':state.scene,
      /* 首页同步缩放容器；状态页保持画布尺寸，只驱动镜头和体素建造面。 */
      stage:buildFromBottom?null:mount,
      reducedMotion:roomMotionReduced(),
      /* 拉远途中改变窗口大小时，仍从占位的场景框测量目标，不能量 fixed 层。 */
      measureRest:()=>{
        const rect=stage.getBoundingClientRect(),css=getComputedStyle(stage);
        const left=parseFloat(css.borderLeftWidth)||0,top=parseFloat(css.borderTopWidth)||0;
        return {left:rect.left+left,top:rect.top+top,
          width:rect.width-left-(parseFloat(css.borderRightWidth)||0),
          height:rect.height-top-(parseFloat(css.borderBottomWidth)||0)};
      },
      /* probe 是加 .is-entrance 之前量到的静息矩形；序列不能重新读取
         fixed 全屏节点，否则最终尺寸会被误判成视口尺寸，缩放比例变成 1。 */
      geometry:probe,
      onPhase:phase=>{
        if(runId===entranceRunId){
          entrancePhase=phase;
          if(phase==='settle'){
            dockEntrance();
            flushDeferredEntranceUpdates();
            document.body.classList.add('entrance-reveal');
          }
          if(phase==='done')settleEntrance(region);
        }
      },
    });
    entranceHandle=handle;
    /* 入口序列先把相机同步到中央近景，再放行首屏；下一帧才开始拉远。 */
    handle.ready?.then(()=>{if(runId===entranceRunId)document.documentElement.dataset.roomReady="";});
    /* run() 立即返回句柄；done 才是「序列结束」。失败也 resolve，
       所以这里不需要 catch——入场绝不能把页面卡住。 */
    handle.done.then(()=>{
      if(runId===entranceRunId){
        if(entranceHandle===handle)entranceHandle=null;
        settleEntrance(region);
        if(searchWarmDeferred)scheduleSearchCatalogWarm();
      }
    });
  }catch(error){
    if(runId===entranceRunId){
      console.warn('入场序列未能启动，已直接呈现：',error);
      settleEntrance(region);
    }
  }
}
function dockEntrance(){
  if(!document.body.classList.contains('is-entrance-pull'))return;
  document.body.classList.remove('is-entrance-pull');
  /* 固定层与正常内容框在这一刻重合。同步重绘，不把缓冲区调整留到下一帧。 */
  voxelController?.resize?.();
}
function settleEntrance(region){
  entranceRegion=region||entranceRegion;
  entrancePhase='';
  dockEntrance();
  flushDeferredEntranceUpdates();
  document.body.classList.remove('is-entrance','entrance-reveal');
  document.body.classList.add('entrance-settled');
  entranceRegion?.classList.remove('is-entrance');
  /* 闸门事实上已经在 startEntrance() 里放行了（小屋一挂载就放行）。
     这里再写一次是兜底：本函数覆盖「入场启动了但走到异常分支」的路径，
     写同一个值是幂等的，漏了它反而会多出一条卡在启动幕上的路径。
     真正的兜底在 index.html 的 7 秒计时器，覆盖入场根本没启动的情形。 */
  document.documentElement.dataset.roomReady="";
}
const directory=[
  {id:'desk',station:'desk',icon:'notebook-pen',name:'日记书桌',text:'书写归档与生活记录',detail:'desk',group:'base',color:'amber'},
  {id:'calendar',station:'calendar',icon:'calendar-days',name:'生活挂历',text:'当天安排与实际进展',tab:'state',group:'base'},
  {id:'bed',station:'bed',icon:'bed-double',name:'睡眠与梦境',text:'休息状态、保存的梦境',detail:'sleep',group:'base',color:'rose'},
  {id:'lounge',station:'lounge',icon:'book-open',name:'阅读角',text:'个人阅读原文、片段与进度',detail:'reading',group:'base',color:'green'},
  {id:'album',station:'art',icon:'images',name:'相框与相册',text:'查看已保存的原照片',detail:'album',group:'base'},
  {id:'garden',station:'garden',icon:'sprout',name:'成长花架',text:'个人目标、技能与来源',detail:'growth',group:'base',color:'green'},
  {id:'radio',station:'radio',icon:'radio',name:'见闻电台',text:'新闻、文章与发现',detail:'discoveries',group:'base',color:'amber'},
  {id:'content',station:'shelf',icon:'library-big',name:'创作书架',text:'原稿、作品与内容版本',detail:'books',cap:'content'},
  {id:'image',station:'image',icon:'camera',name:'画面工作室',text:'生成画面与素材设置',detail:'cap-image',cap:'image',color:'rose'},
  {id:'together',station:'together',icon:'phone',name:'共处电话',text:'通话、一起看与一起读小说',detail:'cap-together',cap:'together',color:'green'},
  {id:'game-companion',station:'game',icon:'dices',name:'游戏棋桌',text:'外部游戏扩展；需安装星光游戏伴侣',detail:'cap-game_companion',cap:'game_companion',color:'amber'},
  {id:'screen',station:'ext-000000000000000000000001',model:'monitor',accent:'#7e91b5',icon:'monitor',name:'屏幕台',text:'屏幕来源与观察范围',detail:'cap-screen',cap:'screen'},
  {id:'reality',station:'ext-000000000000000000000002',model:'pedestal',accent:'#84a091',icon:'radio-tower',name:'现实设备台',text:'真实设备、场所与动作结果',detail:'cap-reality',cap:'reality',color:'green'},
  {id:'live',icon:'mic-vocal',name:'直播与表演',text:'节目、场景与角色呈现',detail:'cap-live',cap:'live'},
  /* 外部视频插件只作为可选状态卡保留；普通聊天的视频理解已由本插件原生完成，
     不依赖它。不写 tab（点开走详情而不是切换页签）、不写 group（不是基础家具）、
     不写 station（外部插件在房间里没有体素模型）。 */
  {id:'video-vision',icon:'video',name:'观影机',text:'可选外部视频扩展；本插件已原生理解视频',detail:'cap-video_vision',cap:'video_vision'},
];
const furnitureFilters=[['all','全部'],['base','基础生活'],['extensions','拓展能力'],['attention','待检查']];
const furnitureNeedsAttention=item=>furnitureUnavailable(item)
  || Boolean(item.cap&&product.capability(item.cap)?.integration_state!=='connected');
function filteredFurniture(){
  const query=furnitureQuery.toLocaleLowerCase();
  return activeDirectory().filter(item=>{
    const matches=furnitureFilter==='all'||furnitureFilter==='base'&&item.group==='base'
      ||furnitureFilter==='extensions'&&Boolean(item.cap||item.worldGlobe&&item.connected)||furnitureFilter==='attention'&&furnitureNeedsAttention(item);
    const owner=item.worldGlobe?(item.connected?'外部世界扩展':'小屋天文陈设'):item.cap?product.capability(item.cap)?.label||'拓展能力':'基础生活';
    return matches&&(!query||[item.name,item.text,owner].join(' ').toLocaleLowerCase().includes(query));
  });
}
/* 一件家具当前能不能用。
 *
 * 判据只有两个来源：扩展自报的状态（未安装 / 已停用 / 未上报），
 * 以及本地把它移出了房间。**不用** config-snapshot 那份快照——它是发行版
 * 的示例值，`base` 恒为 {}，拿它判「已开启 / 未启用」永远得到「未启用」，
 * 是假状态。旧版 directory 表里每件基础家具都挂着这样一条 label，
 * 还把两处写死的示例词（'示例记录' / '示例照片'）混在里面。
 *
 * 新增判据一律走这两个函数，不要在别处另写一份——两份判据漂移时，
 * 表现是「筛选说不可用、行里却显示可用」，不报错。 */
function furnitureUnavailable(item){
  if(!item.cap) return false;
  const provider=product.capability(item.cap);
  if(integrationExtension(item.cap))return ['degraded','stopped'].includes(provider?.integration_state);
  return provider?.integration_state==='missing'
    || ['removed','planned'].includes(state.modules[item.cap]);
}
function furnitureStatus(item){
  if(item.worldGlobe) return item.connected?['已连接','green']:['天文昼夜','gray'];
  if(item.cap) return capabilityStatus(item.cap);
  /* 基础家具没有能力状态可读，标签按「它自己有没有设置」给：
     相框与相册走 Image 能力、见闻电台暂无可写设置、其余进各自的 V2 工作区。 */
  if(item.id==='album') return ['Image 能力入口','gray'];
  if(item.id==='radio') return ['暂无设置','gray'];
  return ['V2 工作区','gray'];
}
/* 家具目录。
 *
 * 旧版是四列等宽卡片网格 + 四个筛选页签。卡片每张都要重排一遍
 * 图标 + 名字 + 描述 + 归属 + 状态，扫二十张很累；而「待处理」那个页签
 * 本来就是一个分组，做成组标题后用户不用先点一下才能看到哪里出了问题。
 *
 * 现在按「能不能用」分组：待处理在最前，然后是可用与基础生活。
 * 行结构复用 home.css 的 .home-item——图标、名字与说明、归属、状态、一个动作。 */
function renderDirectory(){
  const items=activeDirectory();
  const counts={
    all:items.length,
    base:items.filter(item=>item.group==='base').length,
    extensions:items.filter(item=>item.cap||(item.worldGlobe&&item.connected)).length,
    attention:items.filter(furnitureNeedsAttention).length,
  };
  const toolbar=`<div class="home-tools"><div class="home-filters" role="group" aria-label="筛选家具">${furnitureFilters.map(([id,label])=>`<button data-furniture-filter="${id}" aria-pressed="${furnitureFilter===id}" class="${furnitureFilter===id?'active':''}">${label}<span>${counts[id]}</span></button>`).join('')}</div><label class="home-search">${I('search')}<input type="search" value="${escapeHTML(furnitureQuery)}" data-directory-search placeholder="搜索家具或能力" aria-label="查找家具或能力"></label></div>`;
  const shown=filteredFurniture().length;
  const foot=`<div class="home-foot"><span id="furnitureResultCount" role="status">显示 ${shown} / ${items.length} 件</span></div>`;
  return toolbar+`<div id="directoryGrid">${directoryCards()}</div>`+foot;
}
function directoryCards(){
  const items=filteredFurniture();
  if(!items.length) return `<div class="home-empty">${I('search')}<strong>没有符合条件的家具</strong><button class="button small" data-clear-furniture>清除筛选</button></div>`;
  /* 分组只在「全部」视图下有意义：用户已经点名要看某一类时，
     再按可用性切一刀会让他看到空组标题。 */
  const attention=items.filter(furnitureNeedsAttention);
  const groups=furnitureFilter==='all'&&attention.length
    ? [['状态待检查','点开可以核对安装状态与管理入口。',attention],
       ['状态已读取与基础生活','拓展能否在当前对话中调用，还需要核对角色启用与会话授权。',items.filter(item=>!attention.includes(item))]]
    : [['', '', items]];
  return groups.filter(([, , list])=>list.length).map(([title, note, list])=>`
    ${title?`<div class="home-group-head"><h3>${title}</h3>${note?`<small>${note}</small>`:''}<span class="pill gray">${list.length} 件</span></div>`:''}
    <div class="home-rows">${list.map(furnitureRow).join('')}</div>`).join('');
}
function furnitureRow(item){
  const [label,type]=furnitureStatus(item);
  const unavailable=furnitureUnavailable(item);
  const owner=item.cap?(product.capability(item.cap)?.label||capabilityConfig(item.cap).label||'拓展能力'):'基础生活';
  const bundled=Boolean(item.cap&&integrationExtension(item.cap));
  const locate=!litePerformanceMode&&item.station&&!unavailable&&!bundled;
  const stored=locate&&(voxelController?voxelController.getState().storedFurniture.includes(item.station):state.roomLayouts[layoutKey()]?.items?.[item.station]?.stored);
  const action=locate
    ? `<button data-locate-furniture="${item.id}" aria-label="${stored?'布置已收纳的':'在小屋中查看'}${item.name}">${I(stored?'archive':'focus')}<span>${stored?'布置':'定位'}</span></button>`
    : `<button data-furniture="${item.id}" aria-label="打开${item.name}"><span>打开</span></button>`;
  return `<div class="home-item ${unavailable?'unavailable':''}">
    <span class="home-item-icon">${I(item.icon)}</span>
    <span class="home-item-main">
      <span class="home-item-title"><strong>${item.name}</strong>${chip(label,type)}</span>
      <small>${item.text}</small>
    </span>
    <span class="home-item-end"><span class="home-item-owner">${owner}</span>${action}</span>
  </div>`;
}
function updateFurnitureDirectory(){
  const grid=$('#directoryGrid');if(!grid)return;grid.innerHTML=directoryCards();
  $$('[data-furniture-filter]').forEach(button=>{button.classList.toggle('active',button.dataset.furnitureFilter===furnitureFilter);button.setAttribute('aria-pressed',String(button.dataset.furnitureFilter===furnitureFilter));});
  $('#furnitureResultCount').textContent=`显示 ${filteredFurniture().length} / ${activeDirectory().length} 件`;
  if(!voxelController||$('.voxel-scene-failed'))$$('[data-locate-furniture]').forEach(button=>button.disabled=true);
  icons();
}
/* 家具能力状态变化后的重绘。
 *
 * 这个函数此前是**必然抛错**的：它按旧首页的 id 与 class 找节点
 * （`.home-capabilities` / `#home-furniture` / `.furniture-toolbar` /
 * `.furniture-grid` / `.furniture-footnote`），而外壳改版后这些都不再产出。
 * `$('.home-capabilities')` 恒为 null，下一行 `.outerHTML=` 就抛
 * TypeError——因为它在事件处理器里，用户看到的是「点了没反应」。
 *
 * 现在走外壳的重绘入口：右栏与面板都由它统一负责，不再自己拼 DOM。
 * 这也顺带解决了「两处各写一遍重绘逻辑、迟早漏掉一条」的老问题。 */
function refreshHomeCapabilities(){
  syncFurnitureScene();
  /* 用 renderShell 重绘，不是 shell.paint()——后者只同步 data-* 属性，
     不管内容；用错会「状态变了但界面没动」。 */
  renderShell();
}
/* 小屋首页右侧的几张概览卡。
 *
 * 这里原先每一张都有一个 `if(product.hosted())` 早退分支，宿主没接上时
 * 落进一份写死的示例内容（「示例日」「预览待处理」「示例记录」…）。
 * 那份示例有两个问题：一是它把「连不上 AstrBot」这件事伪装成正常内容，
 * 二是它跟真实数据长得像但字段不同，改一处要改两遍。
 *
 * 现在这些卡片**只有一条路径**：数据来自 product 读取的真实端点。
 * 读不到时由 product 的 unavailable() 给出可执行的原因（正在读取 /
 * 具体失败码 / 当前对象没有此工作区 / 尚无记录），也算一条真实答案。
 */
function scheduleCard(){return product.scheduleCard();}
function stateCard(){return product.stateCard();}
function vitalityCard(){return typeof product.vitalityCard==='function'?product.vitalityCard():'';}
/* 右栏延续 V1 的状态摘要与日程时间线；标题和导航仍由小屋外壳负责。 */
function sideBand(title,body,action,meta="",extraClass=""){const cls=extraClass?`home-band home-side-band ${extraClass}`:'home-band home-side-band';return `<section class="${cls}"><header class="home-band-head"><h2>${title}</h2>${meta}${action}</header>${body}</section>`;}
function stateAgeMarkup(){const age=product.stateAge?.()||"";return age?`<span class="home-side-age" data-home-state-age>${escapeHTML(age)}</span>`:"";}
function homeStateBand(){return sideBand('此刻的状态',stateCard(),'<button type="button" class="text-button home-side-action" data-go="life" data-life-target="state">查看与更新</button>',stateAgeMarkup());}
function homeScheduleBand(){return sideBand('今日安排',`<div data-home-agenda-clock>${scheduleCard()}</div>`,'<button type="button" class="text-button home-side-action" data-shell-furniture="calendar">翻开日历</button>','','home-schedule-band');}
function homeVitalityBand(){const body=vitalityCard();if(!body)return '';return sideBand('主动生命力',`<div data-home-vitality-slot>${body}</div>`,'<button type="button" class="text-button home-side-action" data-go="manage" data-manage="contact">主动设置</button>','','home-vitality-band');}
const observationFilters=[['records','日记与梦境'],['timeline','生活轨迹'],['state','状态变化'],['impact','交互影响']];
/* 生活观察。
 *
 * 旧版是三张 overview-card 并排（观察 / 目标与成长 / 记忆与关系），
 * 每张自己一套内边距，屏上三个等宽框。现在收成一个分区：段内切换条选
 * 看哪一类，下面只出这一类的内容，行距统一。
 *
 * 「目标与成长」与「记忆与关系」不再是并排的卡，改成切换条里的两个
 * 选项——它们本来就是「同一批观察数据的另外两种看法」，不是并列的三件事。 */
function homeObservationCard(){return `
  <div class="home-tabs" role="group" aria-label="生活观察内容">${observationFilters.map(([id,label])=>`<button data-observation="${id}" class="${observationFilter===id?'active':''}" aria-pressed="${observationFilter===id}" aria-controls="observationBody">${label}</button>`).join('')}</div>
  <div id="observationBody" class="home-band-body" aria-live="polite">${observationContent()}</div>
  <div class="home-foot"><span><button class="text-button" data-life="state">${I('activity')}状态与日程</button> <button class="text-button" data-go="manage" data-manage="maintenance">${I('settings-2')}运行记录</button></span></div>`;}
/* 观察内容。
 *
 * 四个页签都接真实端点：
 *     records  → life.journals（日记与梦境）
 *     timeline → life.activities（已开始与已安排的活动）
 *     state    → state.values（角色状态数据）
 *     impact   → 没有对应端点，所以不编内容，只说明它要什么条件才有。
 * 「交互影响」那一支是**有意为之**的空态，不是缺控件：普通聊天不会自动
 * 推算成情绪变化，只有明确记录了来源的互动影响才会出现。 */
function observationContent(){
  const unavailable=value=>`<p class="home-note">${escapeHTML(value)}</p>`;
  if(observationFilter==='timeline'){
    const list=product.lifeActivities();
    if(!Array.isArray(list))return unavailable(product.unavailableReason('life'));
    if(!list.length)return unavailable('暂无生活活动。');
    return `<div class="home-rows">${list.map(item=>`<div class="home-row">
      <span class="home-row-main"><strong>${escapeHTML(item.title||({sleep:'睡眠休息',reading:'阅读',diary:'整理日记',dream:'梦境'})[item.kind]||'生活活动')}</strong><small>${escapeHTML(item.progress_note||item.description||'')}</small></span>
      <span class="home-row-value"><small>${escapeHTML(product.when(item.started_at||item.due_at))}</small>${chip(escapeHTML(product.stateLabel(item.state)||'状态待核对'),item.state==='active'?'lavender':'gray')}</span></div>`).join('')}</div>`;
  }
  if(observationFilter==='state'){
    const values=product.stateValues();
    if(!values)return unavailable(product.unavailableReason('state'));
    const energy=values.energy;
    const rows=[['心情',values.mood],['身体',values.health],['睡眠',values.sleep],['饥饿',values.hunger],['忙碌程度',values.busy]]
      .filter(([,value])=>value!=null&&value!=='');
    const meter=typeof energy==='number'&&Number.isFinite(energy)
      ? `<div class="home-energy"><span>心理能量</span><strong>${escapeHTML(String(energy))} <small>/ 100</small></strong><meter min="0" max="100" value="${escapeHTML(String(energy))}" aria-label="心理能量 ${escapeHTML(String(energy))} / 100"></meter></div>`
      : '';
    const facts=rows.length
      ? `<dl class="home-facts">${rows.map(([name,value])=>`<div><dt>${name}</dt><dd>${escapeHTML(typeof value==='object'?'查看状态页':value)}</dd></div>`).join('')}</dl>`
      : '';
    return meter+facts+(meter||facts?'':'')
      + ``;
  }
  if(observationFilter==='impact')return `<div class="home-empty">${I('messages-square')}<strong>交互影响需要先有带来源的互动记录</strong><button class="button small" data-go="memories">查看事实与经历</button></div>`;
  if(observationFilter==='growth')return homeAgendaCard();
  if(observationFilter==='memory')return homeMemoryCard();
  const journals=product.lifeJournals();
  if(!Array.isArray(journals))return unavailable(product.unavailableReason('life'));
  if(!journals.length)return unavailable('还没有保存的日记或梦境。在日记页可以写下今天。');
  return `<div class="home-rows">${journals.slice(0,4).map(item=>`<div class="home-row">
    <span class="home-row-icon">${I(item.kind==='dream'?'moon':'notebook-pen')}</span>
    <span class="home-row-main"><strong>${escapeHTML(item.summary||(item.kind==='dream'?'一次梦境':'生活片刻'))}</strong><small>${escapeHTML(item.unavailable_reason?'原始来源暂不可用':(item.body||'正文尚未生成'))}</small></span>
    <span class="home-row-value"><small>${escapeHTML(item.local_date||'')}</small>${chip(item.kind==='dream'?'梦境':'日记','gray')}</span></div>`).join('')}</div>
    `;
}
function homeAgendaCard(){return product.growthCard();}
function homeMemoryCard(){return product.memoryCard();}

function renderMemoriesOriginal(){return `<section id="memoryWorkspace" aria-label="事实与经历工作区"><p class="memory-notice" role="status">正在连接记忆工作区…</p></section>`;}
const capabilities=[
  ['content','library-big','创作书架','Content','原稿、作品与版本，留住还没写完的想法。'],
  ['image','image','画面与相册','Image','生成画面、保存原件，让照片回到相册里。'],
  ['together','coffee','一起相处','Together','通话、一起看、工作协同与一起读小说，共用一间房间。'],
  ['game','dices','共同游玩','Game','从棋桌开始，继续同一场游戏。'],
  ['screen','monitor','屏幕陪伴','Screen','连接桌面，查看授权范围内的屏幕活动。'],
  ['reality','radio','现实触及','Reality','真实设备与场所、镜头与声音覆盖，以及动作结果。'],
  ['live','mic-vocal','直播与表演','Live','节目、场景与直播中的角色呈现。'],
];
function capabilityStatus(id){const item=product.capability(id);if(integrationExtension(id)){if(item.desired_state==='paused')return ['已暂停','gray'];if(item.desired_state==='discarded'||!item.assembled)return ['未装配','gray'];return item.integration_state==='connected'?['已装配','']:['状态待检查','amber'];}if(item)return [product.statusLabel(item.integration_state),item.integration_state==='connected'?'':'gray'];const s=state.modules[id];const local=['paused','setup','permission','removed','planned'].includes(s);if(!local){const connected=integrationStateCopy(id);if(connected)return connected;}return ({enabled:['配置开启',''],disabled:['配置关闭','gray'],unknown:['配置未知','amber'],paused:['已暂停','gray'],setup:['待连接','amber'],permission:['待授权','amber'],removed:['已丢弃','gray'],planned:['待交付','gray']})[s]||['配置未知','amber'];}
/* 主题色卡不再硬编码色值——色值只在 tokens.css 里，这里只有注册表给的 id/名/说明。
   色卡预览靠给元素套 data-theme 真实渲染：卡里的文字、边框、强调色都是那套主题
   真正画出来的，而不是画几个假的色条。旧写法把 bg/accent/quiet 抄在数组里，
   加一套主题要同步改两处，漏改就和实际不符。 */
const themeCatalog = window.CompanionTheme;
const themeSwatches = (themeCatalog?.THEMES || [{id:'courtyard',label:'庭院',note:'默认外观',mode:'light'}]);
const themeGroups = [
  ['浅色', themeSwatches.filter(item => item.mode !== 'dark')],
  ['深色', themeSwatches.filter(item => item.mode === 'dark')],
];
const appearanceGroups=[
  ['density','显示密度',[['compact','紧凑'],['standard','标准'],['roomy','宽松']],'影响卡片内边距与区块间距'],
  ['radius','圆角',[['sharp','方正'],['standard','标准'],['round','圆润']],'影响卡片、按钮与输入框的圆角'],
  ['typeScale','字号',[['s','小'],['m','标准'],['l','大'],['xl','特大']],'整体缩放正文与说明文字'],
  ['motion','动效',[['full','完整'],['low','减弱'],['off','关闭']],'减弱或关闭过渡与滚动动画'],
];
function appearancePanel(){
  const current=product.appearance();
  /* 色卡不再传色值，只给 id。卡内的颜色由 CSS 从 tokens.css 的真实令牌取，
     所以色卡里画出来的就是那套主题的实际底色与强调色。 */
  const swatch=item=>`<button class="theme-swatch ${current.theme===item.id?'active':''}" data-appearance="theme" data-appearance-value="${item.id}" aria-pressed="${current.theme===item.id}"><span class="theme-swatch-preview" data-theme="${item.id}" aria-hidden="true"><span class="swatch-bar"></span><span class="swatch-line"></span><span class="swatch-line short"></span><span class="swatch-chip"></span></span><span class="theme-swatch-copy"><strong>${escapeHTML(item.label)}</strong><small>${escapeHTML(item.note)}</small></span><span class="theme-swatch-check" aria-hidden="true"${current.theme===item.id?'':' hidden'}>${I('check')}</span></button>`;
  const themeSection=`<section class="appearance-block" aria-label="主题"><div class="appearance-block-head"><h3>主题</h3></div>${themeGroups.filter(([,list])=>list.length).map(([groupName,list])=>`<div class="theme-group"><span class="theme-group-label">${groupName}</span><div class="theme-swatch-grid">${list.map(swatch).join('')}</div></div>`).join('')}
  <div class="option-row"><div>跟随小屋光照<small>小屋进入夜晚时自动切到深色主题。默认关闭；开启后仍会保留你手动选择的主题，只在时段真正改变时切换。</small></div><button class="switch" role="switch" aria-checked="${product.followLight()}" data-follow-light aria-label="跟随小屋光照切换主题"></button></div></section>`;
  return `${themeSection}
  <section class="appearance-block" aria-label="显示维度">${appearanceGroups.map(([name,label,options,hint])=>`<div class="option-row appearance-row"><div>${label}<small>${hint}</small></div><div class="segmented" role="group" aria-label="${label}">${options.map(([value,text])=>`<button data-appearance="${name}" data-appearance-value="${value}" aria-pressed="${current[name]===value}" class="${current[name]===value?'active':''}">${text}</button>`).join('')}</div></div>`).join('')}</section>
  <section class="appearance-block" aria-label="文字辅助"><div class="option-row"><div>放大辅助文字<small>在所选字号基础上再提高说明与详情文字的可读性</small></div><button class="switch" role="switch" aria-checked="${state.largeText}" data-display="largeText" aria-label="放大辅助文字"></button></div><div class="option-row"><div>尊重系统减少动态效果<small>系统开启时会自动减弱动画，与上方动效设置取更严格的一方</small></div><span class="pill gray">${matchMedia('(prefers-reduced-motion: reduce)').matches?'系统已开启':'系统未开启'}</span></div></section>`;
}
function applyAppearanceControl(target){
  const name=target.dataset.appearance,value=target.dataset.appearanceValue;
  if(!name||!value)return false;
  const applied=product.setAppearance(name,value);
  /* 主题切换会整页叠化，重渲染面板会打断那次过渡；只同步按下态。 */
  $$(`[data-appearance="${name}"]`).forEach(button=>{const on=button.dataset.appearanceValue===applied;button.classList.toggle('active',on);button.setAttribute('aria-pressed',String(on));const check=button.querySelector?.('.theme-swatch-check');if(check)check.hidden=!on;});
  /* 换主题时小屋跟着换光照，界面与场景的明暗不再各走各的。 */
  if(name==='theme')syncLightFromTheme(applied);
  const group=appearanceGroups.find(([key])=>key===name);
  const label=group?`${group[1]}：${Object.fromEntries(group[2])[applied]||applied}`:`主题：${themeCatalog?.label(applied)||applied}`;
  toast(label);
  return true;
}
function renderAppearanceSurfaces(){
  /* 维度改变后刷新仍然打开的外观面板：弹窗与设置页共用同一组件。 */
  const body=$('#dialogContent .appearance-panel');
  if(body)body.innerHTML=appearancePanel();
  const inline=$('[data-appearance-inline]');
  if(inline)inline.innerHTML=appearancePanel();
  updateAppearance();
  icons();
}
const manageTabs=[
  ['all','layout-grid','全部功能'],
  ['help','message-circle-question','我有问题'],
  ['perception','scan-eye','感知'],['understanding','brain-circuit','理解'],['decision','brain','决策'],['action','play','行动'],['contact','heart-handshake','主动联系'],['expression','message-square-more','表达'],['output','shapes','产出'],['governance','user-round','自我'],
  ['identity','network','关系网'],['identity-people','users-round','用户'],['identity-groups','messages-square','群聊'],['identity-access','shield-check','访问规则'],['identity-feelings','heart-handshake','关系与情感'],['memory','orbit','事实与经历'],['learning','graduation-cap','学习与反思'],['models','sliders-horizontal','模型与连接'],['maintenance','settings-2','治理与维护'],
  ['phone','smartphone','手机使用'],['mobile','link-2','手机端连接'],
  ['setup','rocket','开始使用'],
  ['host','power','账号与会话'],['appearance','palette','外观与设置'],['data','database','资料与维护'],
];
/* 已合并的页签由 navigationDestination 映射到现有领域页面，旧入口继续可用。 */
/* === 配置控制台外壳 ===
   十一个配置页共用。
 *
 * 五元组里的第三格（state）已经不再渲染。它原先把分区标成
 * 「已接入 / 部分接入 / 待接入」——那是**开发阶段的自查标签**，回答的是
 * 「这一块接到什么程度了」。用户不关心这个，他关心「这一块能不能用」；
 * 而能用不能用，打开就看得到，不需要一个标签先说一遍。所以标签去掉了，
 * 元组形状留着（调用点有十几处，为改一行文案动十几处不划算）。
 *
 * 这里**不**保留 CONSOLE_STATE / consoleState：它们已经没有任何调用点，
 * 留着就是下一轮「这个还能不能用」的疑问。
 */
/* 这里曾有一个 boundaryCard()。
 *
 * 它渲染「由谁保存 / 现在能做什么 / 下一步」三行合同说明，也就是用户说的
 * 「垃圾桶」：一块地方本来该放功能，放不下就放一张解释「为什么这里没有功能」
 * 的卡。全页最多时 30 处，是脚手架感的主要来源。
 *
 * 处理原则是「能接真端点就接，接不上就删」——能接的已经接上（备份工作区、
 * 关系工作区、状态工作区…），接不上的直接不渲染。调用点已全部清完，
 * 函数本身也就没有存在的理由了，连同这段说明一起删掉。
 */
/* 分区块。
 *
 * 参数仍收 [code,title,state,summary,body] 五元组——调用点有十几处，
 * 换签名要同时改十几处、还容易改错，所以保留形状。但 code 与 state
 * **不进 DOM**：它们在旧版里渲染成 A1/B2/C3 编号徽章与「已接入」状态点，
 * 那是给开发者看的实现进度表，不是用户要的东西。
 *
 * 现在只渲染标题和内容。编号、状态与原先的说明句留在调用点上作为
 * 内部标识，或由实际控件直接表达，不再占用主界面。 */
/* 分区。
 *
 * 旧版把标题与说明一起塞进带底色的卡头，外面再套一层带边框的卡，
 * 于是每块功能都是一张卡片、卡头三行文字（标题 / 说明 / 里面的子标题 /
 * 子说明），字号与灰度还都差不多——用户扫视时找不到可以动手的东西，
 * 这就是「一坨文字」的来源。
 *
 * 现在：**去掉卡片边框**，分区之间用一条细分隔线；标题单独一行，
 * 控件紧跟在标题下面。具体范围、单位和生效时机由表单字段与结果状态直接表达。 */
function consoleSection([title,,body='',id='']){
  /* id 可选，用于卷首那条索引的锚点。没有 id 时分区的形状与从前完全一样——
     所以给老调用点加锚点是**叠加**的，不必逐个改。 */
  const anchor = id ? ` id="${id}"` : '';
   return `<section class="console-section"${anchor}><header class="console-section-head"><div class="console-section-copy"><h2>${title}</h2></div></header>${body?`<div class="console-section-body">${body}</div>`:''}</section>`;
}
/* 分区容器。
 *
 * 旧版本这里叫 consoleSections，会渲染一行「N 个子类：X 个已接入、Y 个部分接入、
 * Z 个待接入」的统计，配一个带 A1/B2/C3 编号的索引条。那是脚手架：
 * 用户看到的是一份「实现进度表」，而不是自己的角色在做什么。
 *
 * 现在只做两件事：给分区标题，按顺序渲染内容块。编号不进 DOM，
 * 标题里也不出现「已接入/待接入」这类词。
 *
 * 参数签名保持 [标题, 内容] 二元组，内容为 null 的分区直接跳过——
 * 这样调用点在「这一块暂时没有可接的端点」时可以传 null 整块消失，
 * 而不是塞一张解释卡。 */
function consoleSections(sections){
  /* 只渲染真的有内容的块：body 为空（或被 boundaryCard 清空）的整块跳过，
     否则会留下一个只有标题、下面空空的壳——那比不渲染更像出错了。 */
  const usable = sections.filter((section)=>
    Array.isArray(section) && typeof section[2] === 'string' && section[2].trim());
  return `<div class="console">${usable.map(consoleSection).join('')}</div>`;
}
/* 分区内的次级标题。
 *
 * 与分区标题的区别靠**排版权重**拉开，不再靠再套一层边框：
 * 分区标题大一号、带下分隔线；这里只有一行小标题，说明紧贴其下且更弱。
 * 这样一屏里能扫到「标题 → 控件」，而不是「卡片 → 卡片 → 控件」。 */
/* 挂载的工作区自带标题与生效信息，外层无需再加一遍。 */
function consoleMountHead(){return '';}
function configLink(label,tab){return button(label+' '+I('arrow-up-right'),`data-go="manage" data-manage="${tab}"`,'small');}
function providerSummary(ids){return product.extensionsMarkup(ids);}
function consoleLoading(text){return `<p class="console-loading" role="status">${text}</p>`;}
/* 配置编辑器挂载点。
 *
 * 旧版本在不满足条件时给一句「需要在已登录的 AstrBot 管理界面中打开才可读写」——
 * 那既是脚手架词汇，又把「连不上」当成常态。现在的行为：
 *   - 没有可用角色时返回空串（整块不渲染，由外层给出「先选对象」的一步引导）；
 *   - 有角色就渲染挂载点，真实失败由 config-editor 自己的错误码提示。 */
/* configEditors 早前的这一份以 product.role() 判空，但 role() 在目标未绑定时
   返回的是空壳对象，于是「还没初始化」被当成「已经初始化」，挂载点照渲染，
   里面的工作区各自去请求、各自失败。下面那一份改用 reply_api 是否可用来判断，
   并把「先初始化」和「重新读取」做成按钮，已取代它。 */
/* 目标未就绪时的一步引导。只保留「先选对象」这一种真实前置条件——
   连接问题由连接层自己重试并报错，不在这里充当永久状态。 */
/* pageNeedsTarget 早前在这里有过一份「看 product.role() 是否为空」的版本。
   它已经被下面那份更严的判定取代：role() 在目标还没绑定时会返回一个**空壳对象**，
   于是「还没选对象」会被判成「已经选好了」，接着四个工作区各渲染一遍空态。
   脚本生效范围里重复声明同名函数只有后者生效，留着这份等于留一个改了不生效的陷阱。
   configLink / consoleLoading / consoleMountHead / providerSummary 同名重复且内容一致，
   一并收拢——重复本身不影响行为，但会让「改了一处没生效」变得无从判断。 */
function renderRoleState(section='',feature=''){return `<section id="roleStateWorkspace" ${section?`data-state-section="${section}" `:''}${feature?`data-state-initial-feature="${feature}" `:''}aria-label="${section==='contact'?'行为规划与沉默':'角色状态维护'}">${consoleLoading(section==='contact'?'正在读取联系节奏与沉默设置…':'正在连接角色状态工作区…')}</section>`;}
/* 日记与生活的工作区容器。
 *
 * 它不是自带版式的页面模块，而是 iframe 工作区（pages/日记与生活/），
 * 由 product.workspace('life') 产出容器、product.mountWorkspace() 用 srcdoc 填。
 * 所以这里不能自己拼 iframe——那样拿不到桥的上下文转发（iframe 内的请求要经
 * product-page.js 的白名单翻译成 role.life_api 的真实路径）。
 *
 * 单独包一层的理由：日记数据由 life 工作区提供，作息配置由 role.life 工作台提供，
 * 两者共用「日记与生活」入口，但分别读写各自的接口。 */
function renderLifeWorkspace(){
  const markup=product.workspace('life',lifeWorkspaceTab);
  return markup||`<div class="page-guide">${I('info')}<div><h2>日记与生活</h2><p>角色与会话目录暂未读到。</p></div><div class="dialog-actions"><button class="button small" type="button" data-workspace-retry>重新读取</button></div></div>`;
}
function renderReply(){return `<section id="replyWorkspace" aria-label="表达与投递设置">${consoleLoading('正在连接表达设置工作区…')}</section>`;}
const perceptionSources=[
  ['message-square-text','文字与引用','消息正文、引用原话与来源'],
  ['image','图片与动图','保留原图，动图按受限帧数理解'],
  ['audio-lines','语音','读取原始语音并交给支持音频的模型'],
  ['video','视频','将原视频交给支持原生视频输入的模型理解'],
  ['messages-square','合并转发','按原消息顺序读取有来源的内容'],
];
const perceptionProviders=[
  {id:'reality',icon:'radio',name:'现实触及',description:'摄像头、移动端与现实设备'},
];
function renderPerceptionProvider(spec){
  return `<article class="perception-provider"><div data-native-extension-host="${spec.id}">${consoleLoading(`正在读取${spec.name}设置…`)}</div></article>`;
}
/* 感知首页只展示仪表盘，点击区域后在下方选择一个真实配置面板。
   角色级主动联系条件与主动联系页共用配置合同和保存服务；
   余额数据源与联系条件共用余额面板的两个子分区。 */
/* 配置分区目录与八个面板一一对应。
   子面板入口由 activatePerceptionTab 统一选择、聚焦和定位。
   目录仍用于校验外部跳转目标；感知页本身不再重复渲染一条横向导航。 */
const perceptionToc=[
  ['config-environment','calendar-clock','时间与环境'],
  ['config-models','messages-square','上下文与模型'],
  ['config-news','newspaper','外部资讯与检索'],
  ['config-screen','monitor-dot','设备与授权'],
  ['config-health','heart-pulse','健康感知'],
  ['config-balance','wallet-cards','余额感知'],
  ['config-recall','message-square-quote','撤回记录'],
  ['config-injection','layers-3','其他注入'],
];
function restorePerceptionSingleDetails(){
  const editor=document.querySelector?.('[data-perception-device]:not([hidden])');
  if(editor){
    editor.hidden=true;
    window.CompanionNativeExtensionPanel?.leaveDevice?.(editor);
  }
  const workspace=document.getElementById('perceptionConfigWorkspace');
  if(workspace)delete workspace.dataset.deviceItem;
  (document.querySelectorAll?.('[data-perception-single-hidden]') || []).forEach(node=>{
    node.hidden=node.dataset.perceptionSingleHidden==='1';
    delete node.dataset.perceptionSingleHidden;
  });
}
function closePerceptionSingle(){
  const workspace=document.getElementById('perceptionConfigWorkspace');
  const head=document.getElementById('perceptionSingleItemHead');
  restorePerceptionSingleDetails();
  if(head)head.hidden=true;
  const statusChip=document.getElementById('perceptionSingleItemStatus');
  if(statusChip){statusChip.hidden=true;statusChip.innerHTML='';}
  if(workspace){workspace.classList?.toggle?.('is-single-item',false);workspace.hidden=true;delete workspace.dataset.perceptionSection;}
  window.CompanionRealityAccess?.focus?.('');
  window.CompanionPerceptionOverviewPage?.preview?.('');
  const previewHost=document.getElementById('perceptionSingleItemPreview');
  if(previewHost){previewHost.hidden=true;previewHost.innerHTML='';}
  const empty=document.getElementById('perceptionConfigEmpty');
  if(empty)empty.hidden=false;
  window.CompanionPerceptionOverviewPage?.select?.('',{modelTab:'',itemId:''});
  const overview=document.getElementById('perceptionOverviewWorkspace');
  const reduced=state.reduceMotion||window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ||['low','off'].includes(document.documentElement.dataset.motion);
  overview?.scrollIntoView?.({behavior:reduced?'instant':'smooth',block:'start'});
}
function activatePerceptionTab(destination,{focus=false,scroll=false,modelTab='',single=false,itemId='',itemTitle='',itemGroup=''}={}){
  const [id,subpanelId='']=String(destination).split(':',2);
  const tabs=$$('.perception-config-nav [data-perception-tab]');
  const panel=document.getElementById(id);
  const page=panel?.closest?.('[data-perception-page]');
  const target=tabs.find(tab=>tab.dataset.perceptionTab===page?.dataset.perceptionPage);
  if(!panel||!page||target?.hidden)return;
  restorePerceptionSingleDetails();
  const entering=page.hidden;
  const workspace=document.getElementById('perceptionConfigWorkspace');
  if(workspace){workspace.hidden=false;workspace.classList?.toggle?.('is-single-item',single===true);
    workspace.dataset.perceptionSection=id.startsWith('config-')?id.slice('config-'.length):id;}
  $$('[data-perception-page]').forEach(item=>{item.hidden=item!==page;});
  const subpanel=subpanelId?document.getElementById(subpanelId):null;
  const availableSubpanels=[...panel.querySelectorAll('details.perception-subpanel')].filter(item=>!item.hidden);
  const selectedSubpanel=subpanel&&panel.contains?.(subpanel)&&!subpanel.hidden
    ?subpanel:availableSubpanels.find(item=>item.open)||availableSubpanels[0]||null;
  if(selectedSubpanel)selectedSubpanel.open=true;
  /* 深链接指向某个折叠块时，先把包含它的竖列分组切出来，否则块虽展开却停在隐藏面板里。 */
  const realityPane=selectedSubpanel?.closest?.('[data-reality-panel]');
  if(realityPane)selectRealitySection(realityPane.dataset.realityPanel);
  // 识屏权限和观察设置使用同一套挂载点，单项页同时展示这两个分区。
  const screenSettings=single&&itemId==='device-screen'?document.getElementById('perception-detail-screen'):null;
  const screenPane=screenSettings?.closest?.('[data-reality-panel]');
  if(screenPane){
    screenPane.dataset.perceptionSingleHidden=screenPane.hidden?'1':'0';
    screenPane.hidden=false;
  }
  window.__companionMountPerceptionSubpanels?.({modelTab});
  if(single===true){
    /* 功能板条目只显示这一项的详情，不把同一分类的其他折叠块一起摊开。 */
    const details=[...panel.querySelectorAll('details.perception-subpanel')];
    for(const detail of details){
      detail.dataset.perceptionSingleHidden=detail.hidden?'1':'0';
      detail.hidden=detail!==selectedSubpanel&&detail!==screenSettings;
      if(!detail.hidden)detail.open=true;
    }
    /* 页面可能由多个 config-zone 组成（外部与记录就有资讯、余额、撤回三块）。
       单项模式必须按整个页面收掉同级分区，不能只在当前 panel 内部找。 */
    const activeZone=selectedSubpanel?.closest?.('.perception-config-zone')||panel;
    for(const zone of page.querySelectorAll?.('.perception-config-zone') || []){
      zone.dataset.perceptionSingleHidden=zone.hidden?'1':'0';
      zone.hidden=zone!==activeZone;
    }
    const head=document.getElementById('perceptionSingleItemHead');
    if(head){
      head.hidden=false;
      const groupEl=document.getElementById('perceptionSingleItemGroup');
      if(groupEl){
        const groupIndex=page.querySelector?.('.perception-config-page-heading span')?.textContent?.trim()||'';
        const groupName=page.querySelector?.('.perception-config-page-heading h2')?.textContent?.trim()||'';
        const fallbackGroup=itemId==='env-calendar'||itemId==='env-time'?'01 时空 · 环境'
          :(groupName?`${groupIndex?`${groupIndex} `:''}${groupName}`:'单项配置');
        groupEl.textContent=itemGroup||fallbackGroup;
      }
      const title=document.getElementById('perceptionSingleItemTitle');
      if(title)title.textContent=itemTitle||selectedSubpanel?.querySelector?.('summary strong')?.textContent||'单项配置';
    }
    const realityKind=itemId==='device-location'||itemId==='device-phone'?'mobile'
      :itemId==='device-camera'?'camera':'';
    window.CompanionRealityAccess?.focus?.(realityKind);
    const editor=document.getElementById('perception-editor-'+itemId);
    if(editor){
      workspace.dataset.deviceItem=itemId;
      editor.hidden=false;
      window.CompanionNativeExtensionPanel?.mount(editor,{
        extensionId:'reality',device:editor.dataset.perceptionDevice,
        onApplied:()=>window.CompanionPerceptionOverviewPage?.refreshDevice?.(itemId),
      });
    }
    const previewHost=document.getElementById('perceptionSingleItemPreview');
    if(previewHost){
      const markup=window.CompanionPerceptionOverviewPage?.preview?.(itemId)||'';
      previewHost.hidden=!markup;
    }
  }else{
    const head=document.getElementById('perceptionSingleItemHead');
    if(head)head.hidden=true;
    const statusChip=document.getElementById('perceptionSingleItemStatus');
    if(statusChip){statusChip.hidden=true;statusChip.innerHTML='';}
    window.CompanionRealityAccess?.focus?.('');
    const previewHost=document.getElementById('perceptionSingleItemPreview');
    if(previewHost){previewHost.hidden=true;previewHost.innerHTML='';}
    window.CompanionPerceptionOverviewPage?.preview?.('');
  }
  const anchor=selectedSubpanel||panel;
  tabs.forEach(tab=>{
    const active=tab===target;
    tab.classList.toggle('active',active);
    tab.setAttribute('aria-selected',String(active));
    tab.tabIndex=active?0:-1;
  });
  if(id==='config-models'&&selectedSubpanel?.id==='perception-detail-model-route'&&['fn','voice','image','search','laya','pricing','quota'].includes(modelTab)){
    panel.querySelector(`#modelWorkspace [data-model-tab="${modelTab}"]`)?.click();
  }
  window.CompanionPerceptionOverviewPage?.select?.(`${id}${selectedSubpanel?':'+selectedSubpanel.id:''}`,{modelTab,itemId});
  if(focus){
    const focusTarget=single&&workspace?.dataset.deviceItem?document.getElementById('perceptionSingleItemTitle')
      :subpanelId?anchor.querySelector?.('summary')||target:target||anchor;
    focusTarget?.focus?.({preventScroll:true});
  }
  if(scroll){
    const reduced=state.reduceMotion||window.matchMedia('(prefers-reduced-motion: reduce)').matches
      ||['low','off'].includes(document.documentElement.dataset.motion);
    const scrollTarget=id==='config-screen'&&subpanelId&&!single?anchor:workspace||anchor;
    scrollTarget.scrollIntoView({behavior:reduced?'instant':'smooth',block:'start'});
  }
  icons();
  window.CompanionPageMotion?.reveal(page,{enabled:entering});
  /* 切分段也写进地址栏，刷新/收藏能回到同一屏。
     少数只挑函数出来跑的测试里没有 restoreNavigationPath，按存在性调用。 */
  if(typeof restoreNavigationPath==='function')restoreNavigationPath();
}
/* 仪表盘与其他页面入口共用配置定位；模型、TTS 与生图也在下方的同一工作区编辑。 */
/* 地址栏用的公开名是 openPerceptionTab；activate 留着兼容现有调用。 */
function openPerceptionSingleGroup(){
  const activePage=document.querySelector('[data-perception-page]:not([hidden])');
  const dest=activePage?.dataset?.perceptionPage;
  if(dest)activatePerceptionTab(dest,{focus:true,scroll:true});
}
window.CompanionPerceptionTabs={activate:activatePerceptionTab,openPerceptionTab:activatePerceptionTab,closeSingle:closePerceptionSingle,openSingleGroup:openPerceptionSingleGroup};
/* 现实触及页的竖列导航：左侧一条分组栏，右侧只显示当前分组。
   分组用的是页面内已有的挂载点，切换只改可见性，不动各自的读写通道。 */
function selectRealitySection(section){
  const shell=document.querySelector('[data-reality-config]');
  if(!shell||!section)return false;
  const tabs=[...shell.querySelectorAll('[data-reality-tab]')];
  if(!tabs.some(tab=>tab.dataset.realityTab===section))return false;
  tabs.forEach(tab=>{
    const active=tab.dataset.realityTab===section;
    tab.classList.toggle('active',active);
    tab.setAttribute('aria-selected',String(active));
    tab.tabIndex=active?0:-1;
  });
  shell.querySelectorAll('[data-reality-panel]').forEach(pane=>{
    pane.hidden=pane.dataset.realityPanel!==section;
  });
  window.__companionMountPerceptionSubpanels?.();
  icons();
  return true;
}
function renderPerceptionOriginal(){
  /* 缺目标时整页一条引导，而不是让四个挂载点各自渲染一遍空态。 */
  const guide = pageNeedsTarget('感知设置');
  if (guide) return `<div class="perception-page">${guide}</div>`;
  return `<div class="perception-page">
    <div id="perceptionOverviewWorkspace" class="perception-overview-workspace">${consoleLoading('正在读取此刻可用的上下文…')}</div>
    <div id="perceptionConfigEmpty" class="perception-config-empty">
      ${I('mouse-pointer-click')}<span><strong>点击上方任意感知卡片</strong>，在下方单独展开该项的实况详情与配置；也可点击分区右侧「分区设置」展开整组。</span>
    </div>
    <div id="perceptionConfigWorkspace" class="perception-config-workspace" hidden>
      <nav class="perception-config-nav" role="tablist" aria-label="感知设置">
        <button id="perception-tab-environment" type="button" role="tab" aria-selected="false" aria-controls="perception-page-environment" data-perception-tab="config-environment">${I('calendar-clock')}时空与环境</button>
        <button id="perception-tab-models" type="button" role="tab" aria-selected="false" aria-controls="perception-page-models" data-perception-tab="config-models">${I('cpu')}模型能力</button>
        <button id="perception-tab-reality" type="button" role="tab" aria-selected="false" aria-controls="perception-page-reality" data-perception-tab="config-screen">${I('scan-eye')}现实触及</button>
        <button id="perception-tab-health" type="button" role="tab" aria-selected="false" aria-controls="perception-page-health" data-perception-tab="config-health">${I('heart-pulse')}健康感知</button>
        <button id="perception-tab-external" type="button" role="tab" aria-selected="false" aria-controls="perception-page-external" data-perception-tab="config-news">${I('layers-3')}外部与记录</button>
      </nav>
      <div id="perceptionSingleItemHead" class="perception-single-item-head" hidden>
        <button type="button" class="perception-single-back" data-perception-close-single>${I('arrow-left')}<span>返回感知总览</span></button>
        <div class="perception-single-crumb" aria-label="当前位置">
          <span id="perceptionSingleItemGroup" class="perception-single-group">单项配置</span>
          <span class="perception-single-sep" aria-hidden="true">/</span>
          <strong id="perceptionSingleItemTitle" tabindex="-1"></strong>
        </div>
        <div class="perception-single-actions">
          <span id="perceptionSingleItemStatus" class="perception-single-status" hidden></span>
          <button type="button" class="perception-single-jump" data-perception-open-group><span>展开整组</span>${I('chevron-right')}</button>
        </div>
      </div>
      <div id="perceptionSingleItemPreview" class="perception-single-preview" hidden></div>
      ${['camera','location','phone','health'].map(device=>
        `<div id="perception-editor-device-${device}" class="perception-device-editor" data-perception-device="${device}" hidden></div>`).join('')}
    <div class="perception-config-panels">
      <section class="perception-config-page" id="perception-page-environment" role="tabpanel" aria-labelledby="perception-tab-environment" data-perception-page="config-environment" hidden>
        <header class="perception-config-page-heading"><span>01</span><h2>时空与环境</h2></header>
        <div class="perception-config-grid perception-config-grid-environment">
          <section class="perception-config-zone" id="config-environment" tabindex="0">
            <div class="perception-config-col perception-config-col-primary">
              <details class="perception-subpanel" id="perception-detail-place" open>
                <summary><span><strong>所在地、天气与预警</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body">
                  <div id="perceptionWeatherSourceWorkspace" class="perception-scope">${consoleLoading('正在读取天气数据源…')}</div>
                  <div id="nativeEnvironmentWorkspace" class="perception-scope">${consoleLoading('正在读取角色环境…')}</div>
                  <div id="perceptionRoleWeatherWorkspace" class="perception-scope">${consoleLoading('正在读取角色天气设置…')}</div>
                  <div id="perceptionWeatherConfigWorkspace" class="perception-scope">${consoleLoading('正在读取天气提醒设置…')}</div>
                </div>
              </details>
            </div>
            <div class="perception-config-col perception-config-col-secondary">
              <details class="perception-subpanel" id="perception-detail-calendar" open>
                <summary><span><strong>日期与历法</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body"><div id="nativeCalendarWorkspace" class="perception-scope">${consoleLoading('正在读取日期与历法设置…')}</div></div>
              </details>
              <details class="perception-subpanel" id="perception-detail-important-days" open>
                <summary><span><strong>重要日子与饭点</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body"><div id="perceptionDatesWorkspace" class="perception-scope">${consoleLoading('正在读取重要日子设置…')}</div></div>
              </details>
            </div>
          </section>
        </div>
      </section>
      <section class="perception-config-page" id="perception-page-models" role="tabpanel" aria-labelledby="perception-tab-models" data-perception-page="config-models" hidden>
        <header class="perception-config-page-heading">
          <span>02</span><h2>模型能力</h2>
          <nav class="perception-jump-pills" aria-label="模型能力分区跳转">
            <button type="button" class="perception-jump-pill" data-perception-section="detail-context">对话感知与表达</button>
            <button type="button" class="perception-jump-pill" data-perception-section="detail-model-route">模型能力与路由</button>
            <button type="button" class="perception-jump-pill" data-perception-section="detail-injection">本轮上下文材料</button>
          </nav>
        </header>
        <div class="perception-config-grid perception-config-grid-models">
          <section class="perception-config-zone" id="config-models" tabindex="0">
            <details class="perception-subpanel" id="perception-detail-context" open>
              <summary><span><strong>对话感知与表达偏好</strong></span>${I('chevron-down')}</summary>
              <div class="perception-subpanel-body"><div id="nativeModelWorkspace" class="perception-scope">${consoleLoading('正在读取对话感知设置…')}</div>
                <button type="button" class="button small" data-go="manage" data-manage="understanding" data-understanding-tab-target="image">图片理解设置 ${I('arrow-up-right')}</button>
              </div>
            </details>
            <details class="perception-subpanel" id="perception-detail-model-route" open>
              <summary><span><strong>模型能力与路由</strong></span>${I('chevron-down')}</summary>
              <div class="perception-subpanel-body"><div id="modelWorkspace" class="console-section" aria-label="任务模型配置">${consoleLoading('正在读取任务模型配置…')}</div><div class="perception-model-route-note"><button class="button small" type="button" data-manage-jump="models">打开模型管理 ${I('arrow-up-right')}</button></div></div>
            </details>
          </section>
          <section class="perception-config-zone perception-config-zone-wide" id="config-injection" tabindex="0">
            <details class="perception-subpanel" id="perception-detail-injection" open>
              <summary><span><strong>本轮上下文材料</strong></span>${I('chevron-down')}</summary>
              <div class="perception-subpanel-body"><div id="perceptionInjectionWorkspace" class="perception-injection-list" aria-live="polite"></div></div>
            </details>
          </section>
        </div>
      </section>
      <section class="perception-config-page" id="perception-page-reality" role="tabpanel" aria-labelledby="perception-tab-reality" data-perception-page="config-screen" hidden>
        <header class="perception-config-page-heading"><span>03</span><h2>现实触及功能</h2></header>
        <div class="reality-config-shell" id="config-screen" data-reality-config>
          <nav class="reality-config-rail" role="tablist" aria-label="现实触及设置" aria-orientation="vertical">
            <button type="button" role="tab" id="reality-tab-access" aria-selected="true" aria-controls="reality-panel-access" class="active" data-reality-tab="access">${I('shield-check')}<span>授权与隐私</span></button>
            <button type="button" role="tab" id="reality-tab-screen" aria-selected="false" aria-controls="reality-panel-screen" tabindex="-1" data-reality-tab="screen">${I('monitor-dot')}<span>屏幕与感知</span></button>
            <button type="button" role="tab" id="reality-tab-devices" aria-selected="false" aria-controls="reality-panel-devices" tabindex="-1" data-reality-tab="devices">${I('camera')}<span>设备与终端</span></button>
            <button type="button" role="tab" id="reality-tab-home" aria-selected="false" aria-controls="reality-panel-home" tabindex="-1" data-reality-tab="home">${I('house')}<span>米家与家居</span></button>
          </nav>
          <div class="reality-config-panes">
            <section class="reality-config-pane" id="reality-panel-access" role="tabpanel" aria-labelledby="reality-tab-access" data-reality-panel="access">
              <details class="perception-subpanel" id="perception-detail-device-access" open>
                <summary><span><strong>屏幕读取权限</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body">
                  <div data-screen-access class="reality-consent-workspace"></div>
                  <div data-screen-observation></div>
                </div>
              </details>
              <details class="perception-subpanel" id="perception-detail-reality-access" open>
                <summary><span><strong>手机读取与摄像头授权</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body">
                  <div data-reality-access class="reality-consent-workspace"></div>
                </div>
              </details>
            </section>
            <section class="reality-config-pane" id="reality-panel-screen" role="tabpanel" aria-labelledby="reality-tab-screen" data-reality-panel="screen" hidden>
              <details class="perception-subpanel" id="perception-detail-screen" open>
                <summary><span><strong>屏幕解读与观察契机</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body">
                  ${configEditors('screenConfigWorkspace',['screen'],'屏幕解读、桌面在场、入站看屏与日记素材')}
                  <div id="perceptionContactScreenWorkspace" class="perception-scope">${consoleLoading('正在读取设备观察契机…')}</div>
                </div>
              </details>
            </section>
            <section class="reality-config-pane" id="reality-panel-devices" role="tabpanel" aria-labelledby="reality-tab-devices" data-reality-panel="devices" hidden>
              <details class="perception-subpanel" id="perception-detail-providers" open>
                <summary><span><strong>摄像头、音响与手机终端</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body"><div class="perception-provider-list perception-scope" id="perceptionProviderWorkspace">${perceptionProviders.map(renderPerceptionProvider).join('')}</div></div>
              </details>
            </section>
            <section class="reality-config-pane" id="reality-panel-home" role="tabpanel" aria-labelledby="reality-tab-home" data-reality-panel="home" hidden>
              <details class="perception-subpanel perception-mihome-subpanel" id="perception-detail-mihome" open>
                <summary><span><strong>米家设备控制与管理</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body"><div id="mihomeStatusWorkspace" class="perception-device-editor" data-mihome-console></div></div>
              </details>
            </section>
          </div>
        </div>
      </section>
      <section class="perception-config-page" id="perception-page-health" role="tabpanel" aria-labelledby="perception-tab-health" data-perception-page="config-health" hidden>
        <header class="perception-config-page-heading"><span>04</span><h2>健康感知</h2></header>
        <div class="perception-config-grid perception-config-grid-models">
          <section class="perception-config-zone perception-config-zone-wide" id="config-health" tabindex="0">
            <details class="perception-subpanel" id="perception-detail-health" open>
              <summary><span><strong>运动健康与健康摘要</strong></span>${I('chevron-down')}</summary>
              <div class="perception-subpanel-body"><div id="huaweiHealthWorkspace" class="perception-scope">${consoleLoading('正在读取运动健康绑定…')}</div></div>
            </details>
          </section>
        </div>
      </section>
      <section class="perception-config-page" id="perception-page-external" role="tabpanel" aria-labelledby="perception-tab-external" data-perception-page="config-news" hidden>
        <header class="perception-config-page-heading"><span>05</span><h2>外部与记录</h2></header>
        <div class="perception-config-grid perception-config-grid-external">
          <div class="perception-config-col perception-config-col-primary">
            <section class="perception-config-zone" id="config-news" tabindex="0">
              <details class="perception-subpanel" id="perception-detail-external" open>
                <summary><span><strong>资讯来源与网络探索</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body"><div id="nativeNewsWorkspace" class="perception-scope">${consoleLoading('正在读取资讯配置…')}</div><div id="perceptionOnlineQueryWorkspace" class="perception-scope">${consoleLoading('正在读取网络探索配置…')}</div></div>
              </details>
            </section>
            <section class="perception-config-zone" id="config-recall" tabindex="0">
              <details class="perception-subpanel" id="perception-detail-recalls" open>
                <summary><span><strong>最近撤回记录</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body"><div id="perceptionRecallWorkspace" class="perception-recall-workspace" aria-live="polite"></div>${configEditors('recallConfigWorkspace',['recall'],'撤回消息转录')}</div>
              </details>
            </section>
          </div>
          <div class="perception-config-col perception-config-col-secondary">
            <section class="perception-config-zone" id="config-balance" tabindex="0">
              <details class="perception-subpanel" id="perception-detail-balance-source" open>
                <summary><span><strong>余额数据源</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body"><div id="perceptionBalanceSourceWorkspace" class="perception-scope">${consoleLoading('正在读取余额数据源…')}</div></div>
              </details>
              <details class="perception-subpanel" id="perception-detail-balance" open>
                <summary><span><strong>余额联系条件</strong></span>${I('chevron-down')}</summary>
                <div class="perception-subpanel-body"><div id="perceptionBalanceConfigWorkspace" class="perception-scope">${consoleLoading('正在读取余额感知设置…')}</div></div>
              </details>
            </section>
          </div>
        </div>
      </section>
    </div>
    </div>
    <div class="cep-slot-host" data-cep-slot="perception.external" hidden></div>
  </div>`;
}
/* 区块之间的指路行。有些设置按域的归属天然在另一个页里（比如联系节奏
   属于角色状态的 contact 段，控件在主动与联系页）。旧做法是放一张
   boundaryCard 解释「为什么这里没有控件」；现在只放一行入口，
   点过去就是真实控件——用户要的是到得了，不是被告知为什么到不了。 */
/* 「在别处编辑」的跳转行。
 *
 * 去掉了那枚箭头图标：它在每一行都一样，不携带任何信息，只是又一个小方块
 * 占着视线起点。去向靠末尾的按钮表达就够。 */
function settingsJump(label,tab,note=''){
  return `<div class="console-rows"><div class="console-row"><strong>${label}</strong>${button('打开',`data-go="manage" data-manage="${tab}"`,'small')}</div></div>`;
}
/* 配置页的卷首：一句主句 + 一排分区索引。
 *
 * 六个专题页（决策/行动/产出/表达/自我/关系）都是「若干分区 + 若干跳转」，
 * 有的滚过三四屏。原先它们直接以第一个分区开头，用户看不到这一页有哪几块，
 * 也回不到上面那一块。这里给一句主句和一条锚点索引。
 *
 * 索引项由调用方给 [分区 id, 图标, 名称]；分区自己带 scroll-margin-top
 * （见 console.css 的 .console-section），跳过去不会贴顶。
 * 主句只写「这一页管什么」，不写生效时机——时机是各分区自己的事，
 * 放这里会和分区副行重复一遍。 */
function pageLead(title,sentence,entries){
  const toc = entries?.length
    ? `<ul class="console-toc">${entries.map(([id,icon,label])=>
        `<li><a href="#${id}">${I(icon)}<span>${label}</span></a></li>`).join('')}</ul>`
    : '';
  return toc?`<nav class="console-lead" aria-label="分区导航">${toc}</nav>`:'';
}
/* 带卷首的分区列表。
 *
 * 存在的理由是一条**被实测抓到的布局约束**：卷首必须和分区在同一个
 * .console 里，否则两者之间没有可继承的间距——`.console` 是 flex 列，
 * 间距靠它的 gap；而第一个 `.console-section` 又去掉了上分隔线，
 * 于是卷首会紧贴第一个分区标题。当初写成 `pageLead(...) + consoleSections(...)`
 * 两个兄弟节点，看着没问题，实际视觉上挤在一起（冒烟脚本抓出来的）。
 *
 * 所以不让调用点自己拼：把拼接收进这一个函数，形状就不可能写错。
 * 参数与 consoleSections 一致，只是多了一个卷首。 */
function pageSections(title,sentence,sections,toc=[]){
  return `<div class="console">${pageLead(title,sentence,toc)}${consoleSections(sections)}</div>`;
}
/* 决策页。
 *
 * 分区说明只回答两件事：**这里管什么**、**改完什么时候生效**。
 * 早前写的是「…都有读写接口」「…有真实接口」「由各扩展负责」——
 * 那是开发自查语，回答「这块做到哪一步」，用户不关心；而且它和控件
 * 同字号同灰度地压在一起，就是「一坨文字」的主要来源。
 * 需要交代生效时机的，放在末尾一句，不放在开头。 */
function renderDecisionOriginal(){
  const role=product.role?.();
  if(typeof role?.reply_api!=='string')return pageNeedsTarget('群聊参与');
  const roleSettings=configEditors('groupParticipationConfigWorkspace',['group_participation'],'群聊参与');
  const gateSettings=configEditors('decisionGateWorkspace',['busy_gate','group_participation','life'],'沉默策略 · 忙碌与休息');
  const target=product.target?.();
  if(target?.scope_kind!=='group'||!role.reply_api.startsWith('/astrbot_plugin_private_companion/')
    ||!role.reply_api.endsWith('/reply'))return roleSettings+gateSettings;
  const endpoint=role.reply_api+'/participation';
  return `${roleSettings}${gateSettings}<div data-decision-group-only hidden>
    <section id="groupInterjectionConfigWorkspace" class="config-editors" data-config-api="${escapeHTML(endpoint)}"
      aria-label="本群主动插话设置">${consoleLoading('正在读取本群插话设置…')}</section>
  </div>`;
}
const actionDomains=[
  {id:'together',provider:'together',icon:'heart-handshake',title:'共处与陪伴',destination:'action'},
  {id:'game',provider:'game_companion',icon:'dices',title:'游玩与棋局',
   destination:'contact',destinationLabel:'邀请与联系节奏',destinationIcon:'heart-handshake'},
  {id:'reality',provider:'reality',icon:'radio',title:'现实设备',
   destination:'perception',destinationLabel:'设备接入与授权',destinationIcon:'scan-eye'}
];
function actionProviderStatus(id){
  const provider=product.capability(id);
  if(!provider)return {state:Array.isArray(integrationSnapshot?.extensions)?'unknown':'loading',label:Array.isArray(integrationSnapshot?.extensions)?'目录未返回':'正在读取'};
  const state=provider.integration_state||'unknown';
  return {state,label:product.statusLabel(state)};
}
/* ===== QQ 空间拓展（行动页主工作区） =====
 *
 * 把 V2 内置的 QQ 空间扩展接进行动页：安装与撤权、凭据与熔断状态、
 * 刷空间（好友动态 / 我的动态）、点赞、回复、发说说，以及这一组的开关与节流设置。
 *
 * 三条规矩写在最前面，后面的改动不要绕过：
 *   1) 三个写动作（点赞 / 回复 / 发布）每次点击都新生成一个 operation_key。
 *      后端把「结果未知」的操作留成 UNKNOWN，同一个 key 重试会被直接拒掉；
 *      换一个 key 才是安全的续做。所以 key 在点击那一刻生成、失败即作废，
 *      页面**从不**自动重发。
 *   2) accepted（已受理）不是完成。界面只显示后端返回的 message
 *      （「…等待 QQ 空间同步」），并把它标成「待同步」；这里不写「已确认 / 成功」。
 *   3) 所有接口文本一律走 escapeHTML。动态引用（post_ref）只留在内存里，
 *      DOM 上只有下标；页面上不出现凭据文件、token，也不出现 uin 原文
 *      ——后端在没有昵称时会退回号段，所以纯数字的作者名按宿主同一口径脱敏。
 */
const QZONE_ROUTE='qzone-extension';
const QZONE_SCOPES=[['friends','好友动态'],['own','我的动态']];
const QZONE_CAPABILITIES=[['qzone.feed.read','读取动态'],['qzone.post.like','点赞'],
  ['qzone.post.comment','回复'],['qzone.post.publish','发说说']];
const QZONE_COMMENT_LIMIT=120;
const QZONE_PUBLISH_LIMIT=300;
/* 日程建议的两个输入上限。结果引用走后端 source_refs 的契约（单条最长 256 字，
   超了整条请求会被判 qzone_request_invalid），所以输入框按同一数字截住；
   日历回执编号按 operation_key 同档取 160。 */
const QZONE_RECEIPT_LIMIT=160;
const QZONE_RESULT_REF_LIMIT=256;
/* 建议只是建议。这句话在每一条建议上原样出现，页面别处也不得改口说日程
   已经被修改——真正的改动发生在生活页（归日历域），这里只记录那次改动的回执。 */
const QZONE_SUGGESTION_NOTE='这只是建议，日程尚未修改；写回日程请在生活页完成，然后把回执编号填回来。';
const QZONE_CREDENTIAL_STATES={ready:'已就绪',failed:'读取失败',manual_failed:'手动凭据不可用',unknown:'尚未检查'};
/* 场景 id 的中文名。它只是**兜底**：真正的目录来自 status 的 catalogue.scenes，
   这里那份只在宿主还没升级、目录里恰好缺某个名字时不至于露出英文 id。 */
const QZONE_SCENE_NAMES={conversation:'对话',external_material:'外部资讯或材料',agenda:'日程与待办',
  role_activity:'角色活动与记录',relationship:'关系与互动',date_marker:'日期与纪念节点',
  free_expression:'自由表达'};
/* 凭据来源只说「从哪来」，不写宿主的文件名——那是实现细节，也提醒不了用户做什么。 */
const QZONE_CREDENTIAL_SOURCES={runtime:'取自当前 Bot 登录',manual:'取自手动放置的凭据',none:'没有可用来源'};
/* 「没有可用来源」只有真的失败时才是实话：unknown 只表示这个进程还没读过一次
   凭据（重启或重新装配后很正常），把它说成缺来源会让一个正常状态看起来像故障。 */
const QZONE_CREDENTIAL_FAILED_STATES=['failed','manual_failed'];
const QZONE_STATUS_REASONS={qzone_not_installed:'还没有安装',qzone_package_changed:'安装的不是内置的那个版本',
  qzone_not_active:'安装被暂停或丢弃了',qzone_role_disabled:'当前角色没有启用',
  qzone_consent_missing:'还没有授权任何能力',qzone_grant_missing:'缺少身份授权',
  qzone_conversation_changed:'QQ 空间发布授权属于此私聊的另一个对话'};
/* 本地结果状态。done/replayed/already/used 都是「这一类动作已经做过了」——
 * 后端在动态引用上记了账，同一个引用再点一次必然被拒，所以按钮要停在那里，
 * 而不是让用户点出一个注定失败的请求。 */
const QZONE_OUTCOME_TONES={done:'is-ok',replayed:'is-ok',already:'is-ok',
  accepted:'is-warn',used:'is-warn',unknown:'is-warn',stale:'is-warn'};
const QZONE_OUTCOME_LABELS={like:{done:'已点赞',replayed:'已点赞',already:'此前已赞',accepted:'待同步',
  used:'已提交过',unknown:'结果未知',stale:'引用已失效'},
  comment:{done:'已回复',replayed:'已回复',accepted:'待同步',used:'已提交过',unknown:'结果未知',stale:'引用已失效'},
  publish:{done:'已发布',replayed:'此前已发布',accepted:'待同步',used:'已提交过',unknown:'结果未知',stale:'引用已失效'}};
/* QQ 空间错误码的可读提示；未知结果仍需先核对实际发送状态。 */
const QZONE_ERRORS={
  qzone_not_installed:'QQ 空间扩展还没有安装。',
  qzone_package_changed:'安装的扩展包与内置版本不一致，需要先恢复内置版本。',
  qzone_not_active:'这个扩展已被暂停或丢弃，请先在能力目录里恢复。',
  qzone_role_disabled:'当前角色没有启用 QQ 空间。',
  qzone_consent_missing:'这个对象还没有授权任何 QQ 空间能力。',
  qzone_conversation_changed:'QQ 空间发布授权属于此私聊的另一个对话，请为当前对话授权。',
  qzone_grant_missing:'当前对象缺少 QQ 空间的身份授权。',
  qzone_access_changed:'安装设置已经变化，已重新读取，请再操作一次。',
  capability_operation_unresolved:'上一次安装操作的结果还没有确认，请先核对当前状态。',
  qzone_private_required:'QQ 空间只能在私聊对象下管理。',
  qzone_unavailable:'当前没有可用的 QQ 空间通道。',
  qzone_disabled:'QQ 空间总开关是关的。',
  qzone_auth_blocked:'QQ 空间登录状态异常，已自动暂停：请刷新凭据后再试。',
  qzone_action_blocked:'这次动作被挡住了：可能是对应开关没开、距离上次同类动作不到间隔，或今天的额度已经用完。',
  qzone_credential_missing:'没有读到 QQ 空间的登录凭据：请先在这个 Bot 账号上登录，或放置凭据后点「刷新凭据」。',
  qzone_credential_invalid:'QQ 空间的登录凭据无效，请重新获取后点「刷新凭据」。',
  qzone_request_invalid:'这次请求的内容不被接受，请核对后重试。',
  qzone_text_invalid:'正文不符合要求，请缩短后重试。',
  qzone_scope_invalid:'刷空间只能选好友动态或我的动态。',
  qzone_post_ref_invalid:'这条动态的引用已经失效。',
  qzone_post_ref_stale:'刷空间拿到的引用已经过期，请重新刷空间。',
  qzone_post_already_done:'这条动态已经做过同类操作。',
  qzone_delivery_unknown:'结果未知：请求已经发出但没有收到确认，页面不会自动重发。请先到 QQ 空间核对实际结果，再决定要不要用新的操作重试。',
  qzone_operation_unresolved:'上一次同类操作的结果还没有确认，请先到 QQ 空间核对再重试。',
  qzone_operation_failed:'QQ 空间拒绝了这次操作。',
  qzone_response_invalid:'QQ 空间的返回无法解析。',
  qzone_configuration_invalid:'QQ 空间的设置不合法。',
  /* 主题与场景的判定：发布接口现在必须带主题判定，这一族码说的是
     「哪一步没满足」，所以每条都要指出下一步怎么做，而不是一句「被拒了」。 */
  qzone_topic_required:'发布前必须先确定主题：在「发说说」里选一个主题再发。',
  qzone_scene_required:'必须先确定发送场景：在「发说说」里选一个场景再发。',
  qzone_topic_invalid:'主题不在可用目录中：请重新读取状态，再从下拉里选一个主题。',
  qzone_scene_invalid:'主题或场景不在目录中（也可能是这个场景不适合所选主题）：请重新选择主题与场景。',
  qzone_topic_disabled:'该主题未开启：请在下面的「QQ 空间设置」里打开这个主题，或换一个主题。',
  qzone_topic_not_allowed:'该场景没有在这个主题的设置里放行：请改这个主题的「允许的场景」，或换一个场景。',
  qzone_topic_confidence_invalid:'主题判定的置信度不是 0 到 1 之间的数字，这次没有发布。',
  qzone_topic_confidence_low:'置信度不足：没有达到该主题的置信度门槛，这次没有发布。',
  qzone_topic_confirmation_required:'需要确认主题与场景：请核对下拉里的选择后再发一次。',
  qzone_topic_daily_limit:'该主题今日额度已用完：今天换一个主题，或明天再发。',
  qzone_topic_cooldown:'该主题还在冷却中：还没到该主题的最短间隔，请过一会儿再发。',
  /* 日程建议的闭环。这几条码说的是「哪一步没满足」：标记已写回要能对上
     日历域那次改动（回执编号），忽略不需要；另外两条说明这条建议已经不在
     待处理列表里了，重读一次状态即可。 */
  qzone_suggestion_receipt_required:'标记已写回时必须带上日历回执编号：请先在生活页完成日程修改，再把那次改动给出的回执编号填回来。',
  qzone_suggestion_unavailable:'这条日程建议不存在，或已经不属于当前角色：请点「重新读取」核对当前列表。',
  qzone_suggestion_state_invalid:'日程建议只能标记为已写回或已忽略，没有第三种处理方式。',
  bridge_timeout:'等待超时，没有收到结果。结果未知，页面不会自动重发；请先刷新状态并到 QQ 空间核对。',
  bridge_unavailable:'页面连接暂不可用，请重新读取。',
  invalid_response:'服务返回的数据不完整，请刷新核对。',
  qzone_image_invalid:'图片无效、已不可用或超过大小限制。支持 PNG、JPEG、WebP、GIF，最多 9 张、合计 12 MiB。',
  qzone_image_upload_failed:'没有收到完整的图片上传回执，说说未发布。请稍后核对空间。',
  dashboard_identity_required:'当前登录状态不可用，请重新打开陪伴小屋。',
  core_access_required:'当前账号没有管理权限。',
  staging_not_initialized:'角色数据尚未加载，请重新读取。',
  staging_host_terminated:'陪伴服务已停止，请重新读取。',
  staging_provider_missing:'配置的模型提供方不存在（可能已被删除或改名）：请在「宿主管理」里重新绑定模型。',
};
/* 状态放在模块级：行动页的 DOM 每次渲染整块重写（面板 innerHTML），
 * 挂在节点上的状态会在切分区时丢掉。 */
const qzoneState={phase:'idle',status:null,feeds:{},scope:'friends',notice:null,
  busy:false,acting:null,loadedAt:0,replyFor:-1,replyDraft:'',replyDraftFor:-1,publishDraft:'',
  /* 发说说的主题与场景由人在界面上选，所以它们和草稿一样留在模块级状态里：
     动作结束后整块重画，选择不该跟着丢。目录本身不缓存——每份都从最近一次
     status 里取，宿主换了目录（升级、改配置）下次读取就会跟上。 */
  publishTopic:'',publishScene:'',confirmDisable:false,publishImages:[],album:null,albumOpen:false,
  albumAppendError:false,albumAppendErrorText:'',
  imageScope:'',imageLoading:false,
  /* 日程建议的处理态。回执框一次只开在一条建议上，输入留在这里而不是留在
     节点上——动作结束后整块重画，重画时填了一半的回执不该跟着丢。
     confirmSuggestionFor 与它互斥：同一条建议上不会同时开着回执框和忽略确认。 */
  suggestionReceiptFor:'',suggestionReceiptDraft:'',suggestionResultRefDraft:'',
  suggestionConfirmFor:''};
let qzoneAlbumAutoLoader=null;
function destroyQzoneAlbumAutoLoader(){
  try{qzoneAlbumAutoLoader?.destroy?.();}catch{}
  qzoneAlbumAutoLoader=null;
}
function syncQzoneAlbumAutoLoader(){
  const host=document.querySelector('#actionQzoneBody [data-qzone-album-autoscroll]');
  if(!host||!qzoneState.albumOpen||!window.CompanionAutoScroll){destroyQzoneAlbumAutoLoader();return;}
  if(!qzoneAlbumAutoLoader){
    qzoneAlbumAutoLoader=window.CompanionAutoScroll.mount({
      host,
      hasMore:()=>Boolean(qzoneState.album?.next_cursor),
      isLoading:()=>Boolean(qzoneState.busy&&qzoneState.acting==='album'),
      hasError:()=>Boolean(qzoneState.albumAppendError),
      errorMessage:()=>qzoneState.albumAppendErrorText||'读取相册图片失败，已保留已加载图片。',
      loadedCount:()=>(qzoneState.album?.items||[]).length,
      cursor:()=>qzoneState.album?.next_cursor||'',
      itemLabel:'张',
      manualButtonAttrs:()=>({'data-qzone-action':'album-next',...(qzoneState.busy||qzoneState.imageLoading?{disabled:''}:{})}),
      manualButtonLabel:'加载更多',
      scrollTopTarget:()=>document.querySelector('#actionQzoneBody [aria-label="选择相册图片"]'),
      onLoadMore:()=>qzoneRun('album',()=>qzoneLoadAlbum(qzoneState.album?.next_cursor)),
      onRetry:()=>{
        qzoneState.albumAppendError=false;
        qzoneState.albumAppendErrorText='';
        return qzoneRun('album',()=>qzoneLoadAlbum(qzoneState.album?.next_cursor));
      },
    });
  }else{
    qzoneAlbumAutoLoader.refresh(host);
  }
}
function qzoneStatus(){const status=qzoneState.status;return status&&typeof status==='object'?status:null;}
/* 凭据行的当前结论。缺字段按 unknown 处理：那是「不知道」，不是「失败」。 */
function qzoneCredentialState(){
  const credential=qzoneStatus()?.credential;
  return credential&&typeof credential==='object'&&typeof credential.state==='string'?credential.state:'unknown';
}
function qzoneSettings(){
  const runtime=qzoneStatus()?.runtime;
  const settings=runtime&&typeof runtime==='object'?runtime.settings:null;
  return settings&&typeof settings==='object'?settings:{};
}
function qzoneUsable(status){
  return Boolean(status)&&status.installed===true&&status.active===true&&status.role_enabled===true;
}
function qzoneCapabilityGranted(status,capability){
  const consented=status?.consented&&typeof status.consented==='object'?status.consented:{};
  return status?.invoke_granted===true&&consented[capability]===true
    &&(capability!=='qzone.post.publish'||status.publish_granted===true);
}
function qzoneAuthorizationComplete(status){
  return QZONE_CAPABILITIES.every(([capability])=>qzoneCapabilityGranted(status,capability));
}
/* 主题与场景的目录来自 status 的 catalogue，**不写死在页面里**：
 * 后端才是那份目录的持有者（主题、场景、每个主题放行哪些场景都随配置变），
 * 页面抄一份就会在升级后与后端对不上，而那种错的表现是「发布时被拒」。
 *
 * 读不到、或形状不对时返回 null。调用方必须把 null 当成「不能发布」并把原因
 * 说出来——**不要**退回空数组：那会渲染出一个没有选项的下拉和一个永远点不动
 * 的按钮，看起来像页面坏了，而不是像目录没读到。 */
function qzoneCatalogue(){
  const raw=qzoneStatus()?.catalogue;
  if(!raw||typeof raw!=='object'||Array.isArray(raw))return null;
  const topics=(Array.isArray(raw.topics)?raw.topics:[]).map(item=>{
    if(!item||typeof item!=='object')return null;
    const id=typeof item.id==='string'?item.id.trim():'';
    if(!id)return null;
    const scenes=(Array.isArray(item.scenes)?item.scenes:[])
      .map(scene=>String(scene).trim()).filter(Boolean);
    return {id,label:typeof item.label==='string'&&item.label.trim()?item.label:(QZONE_SCENE_NAMES[id]||id),
      scenes:[...new Set(scenes)]};
  }).filter(Boolean);
  const known=new Set(topics.map(topic=>topic.id));
  /* 主题 id 不能重复：重复会让「当前选的是哪一个」按第一份解释，选了什么说不清。 */
  if(!topics.length||known.size!==topics.length)return null;
  const scenes={};
  const source=raw.scenes&&typeof raw.scenes==='object'&&!Array.isArray(raw.scenes)?raw.scenes:{};
  /* 目录里缺某个场景名字时留空串，渲染时逐条退回页面那份兜底名：
     缺名字是显示问题，不该让整份目录作废，也不该把 id 当名字显示给用户。 */
  for(const [key,value] of Object.entries(source))
    scenes[String(key)]=typeof value==='string'?value:'';
  return {topics,scenes};
}
function qzoneSceneName(scene){
  if(!scene)return '未选';
  return qzoneCatalogue()?.scenes?.[scene]||QZONE_SCENE_NAMES[scene]||scene;
}
function qzoneTopicTopics(){
  return qzoneCatalogue()?.topics||[];
}
function qzoneTopic(){
  const id=qzoneState.publishTopic;
  return qzoneTopicTopics().find(topic=>topic.id===id)||null;
}
/* 某个主题放行的场景。目录里写的是 id，这里顺带把中文名取出来给下拉用。 */
function qzoneTopicScenes(topic){
  if(!topic)return [];
  const names=qzoneCatalogue()?.scenes||{};
  return topic.scenes.map(id=>({id,label:names[id]||QZONE_SCENE_NAMES[id]||id}));
}
/* 选择与目录对齐。宿主换了目录、或刚读完状态之后都要走这里：
 * 主题不在了就落到第一个；场景不属于当前主题时**自动选第一个**——
 * 「清空」会让下拉显示一个没选中的空态，用户得再点一次才知道缺什么。 */
function qzoneSyncPublishSelection(){
  const topics=qzoneTopicTopics();
  if(!topics.length){qzoneState.publishTopic='';qzoneState.publishScene='';return;}
  let topic=topics.find(item=>item.id===qzoneState.publishTopic);
  if(!topic)topic=topics[0];
  qzoneState.publishTopic=topic?topic.id:'';
  const scenes=topic?topic.scenes:[];
  qzoneState.publishScene=scenes.includes(qzoneState.publishScene)?qzoneState.publishScene:(scenes[0]||'');
}
/* 路由与同页的 integration/manifest、page/targets 同口径：插件相对路径，不带插件目录名。
 * 共享目录中的这一族路由挂在 targets/<id>/roles/<digest>/ 下并由目录下发
 * qzone_extension_api；目录里给了就用目录给的那条，没给（当前公开目录还没有这一项）
 * 就退回插件内的兼容地址。 */
function qzoneRoute(suffix){
  const fromDirectory=product.role()?.qzone_extension_api;
  let base=null;
  if(typeof fromDirectory==='string'&&fromDirectory.startsWith('/')){
    try{base=product.relative(fromDirectory);}catch{base=null;}
  }
  return `${base||QZONE_ROUTE}/${suffix}`;
}
/* 走本页既有的桥接助手（product.request＝product-page.js 的 api()）：
 * 同一套信封解包、15 秒上限与错误码翻译，不在这里另写一份。 */
async function qzoneRequest(method,suffix,body){
  if(!product.bridgeNow())await product.bridgeFor();
  const timeoutMs=suffix==='publish'?300000:['like','comment','feed'].includes(suffix)?180000:undefined;
  return await product.request(method,qzoneRoute(suffix),body,timeoutMs?{timeoutMs}:undefined);
}
/* 请求一律不抛：调用方拿到 {ok,data,error,text} 再决定说什么、画什么。 */
async function qzoneFetch(method,suffix,body,write){
  try{return {ok:true,data:await qzoneRequest(method,suffix,body)};}
  catch(error){
    if(!error?.code)console.warn('[陪伴小屋] QQ 空间请求失败',error);
    return {ok:false,error,text:qzoneFailureText(error,Boolean(write))};
  }
}
/* 失败要说清「有没有发出去」。读失败可以放心重试；写失败里「结果未知」
 * 和「超时」都不能说成功，也不能自动重发。 */
function qzoneFailureText(error,write){
  const code=typeof error?.code==='string'?error.code:'';
  if(write&&(code==='bridge_timeout'||code==='qzone_delivery_unknown'))return QZONE_ERRORS.qzone_delivery_unknown;
  if(code==='bridge_timeout')return '读取超时，没有拿到结果；可以重新读取。';
  if(code&&QZONE_ERRORS[code])return QZONE_ERRORS[code];
  return write?'这次操作没有完成：没有收到明确结果，页面不会自动重发，请刷新状态后核对。'
    :'读取失败，请重新读取。';
}
/* 一次写失败之后，这条动态还能不能再点。空串＝可以重试（什么都没发出去）。 */
function qzoneFailureState(error){
  const code=typeof error?.code==='string'?error.code:'';
  if(code==='qzone_delivery_unknown'||code==='bridge_timeout')return 'unknown';
  if(code==='qzone_post_ref_stale'||code==='qzone_post_ref_invalid')return 'stale';
  if(code==='qzone_post_already_done')return 'used';
  return '';
}
function qzoneOutcome(status,verified){
  if(status==='accepted')return 'accepted';
  if(status==='already')return 'already';
  if(status==='replayed')return 'replayed';
  if(status==='done')return verified===false?'accepted':'done';
  return 'unknown';
}
function qzoneOutcomeLabel(kind,state){
  const table=QZONE_OUTCOME_LABELS[kind]||QZONE_OUTCOME_LABELS.like;
  return table[state]||'';
}
function qzoneActing(action,index){
  const acting=qzoneState.acting;
  if(!acting)return false;
  if(typeof acting==='string')return acting===action;
  return acting.action===action&&(index===undefined||acting.index===index);
}
/* 一个动作现在能不能点，以及不能点是因为什么。判断顺序就是后端的顺序
 * （总开关 → 熔断 → 这一项开关），所以界面上那句话就是用户会遇到的那句话。 */
function qzoneGate(kind){
  const status=qzoneStatus();
  if(!status)return {ok:false,reason:'还没有读到 QQ 空间的当前状态。'};
  const capability={feed:'qzone.feed.read',like:'qzone.post.like',
    comment:'qzone.post.comment',publish:'qzone.post.publish'}[kind];
  if(capability&&!qzoneCapabilityGranted(status,capability)){
    const conversationChanged=status.reason==='qzone_conversation_changed';
    return {ok:false,reason:conversationChanged?QZONE_ERRORS.qzone_conversation_changed
      :'当前私聊目标尚未授权这项 QQ 空间能力，请先授权。'};
  }
  const runtime=status.runtime&&typeof status.runtime==='object'?status.runtime:null;
  const settings=runtime?.settings&&typeof runtime.settings==='object'?runtime.settings:{};
  if(!Object.keys(settings).length){
    return {ok:false,reason:runtime?.settings_error?`设置读取失败：${runtime.settings_error}`
      :'QQ 空间设置暂未读到。'};
  }
  const blocked=typeof runtime?.blocked_reason==='string'?runtime.blocked_reason.trim():'';
  if(blocked)return {ok:false,reason:`登录状态异常，已自动暂停：${blocked}`};
  if(!settings.enabled)return {ok:false,reason:'QQ 空间总开关是关的，先在下面的「QQ 空间设置」里打开。'};
  if(kind==='like'&&!settings.like_enabled)return {ok:false,reason:'点赞开关是关的。'};
  if(kind==='comment'&&!settings.comment_enabled)return {ok:false,reason:'回复开关是关的。'};
  if(kind==='publish'&&!settings.publish_enabled)return {ok:false,reason:'发说说开关是关的。'};
  return {ok:true,reason:''};
}
function qzoneNotice(text,error=false){
  qzoneState.notice=text?{text:String(text),error:Boolean(error)}:null;
  if(text)toast(String(text));
}
/* 作者的展示名。后端在平台没给昵称时会退回账号号段，所以纯数字的
 * 「昵称」按宿主 _mask_uin 的口径脱敏（留首末，中间打星），不漏 uin 原文。 */
function qzoneAuthor(value){
  const text=String(value??'').trim();
  if(!text)return '空间用户';
  if(!/^\d{5,12}$/.test(text))return text;
  if(text.length<=4)return '*'.repeat(text.length);
  return `${text.slice(0,1)}${'*'.repeat(text.length-3)}${text.slice(-2)}`;
}
function qzoneClock(ms){
  if(!Number.isFinite(ms))return '';
  try{return new Date(ms).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'});}
  catch{return '';}
}
/* 动态时间：可能是 ISO、秒级或毫秒级时间戳、平台自己的 14 位串，
 * 也可能已经是给人看的展示串。认不出来的照原样显示，不编一个时间。 */
function qzoneWhen(value){
  const text=String(value??'').trim();
  if(!text)return '';
  if(/^\d{9,10}$/.test(text))return qzoneClock(Number(text)*1000);
  if(/^\d{13}$/.test(text))return qzoneClock(Number(text));
  if(/^\d{14}$/.test(text)){
    const parsed=Date.parse(`${text.slice(0,4)}-${text.slice(4,6)}-${text.slice(6,8)}T`
      +`${text.slice(8,10)}:${text.slice(10,12)}:${text.slice(12,14)}+08:00`);
    return Number.isFinite(parsed)?qzoneClock(parsed):'';
  }
  const parsed=Date.parse(text);
  if(Number.isFinite(parsed))return qzoneClock(parsed);
  return text.length>24?`${text.slice(0,24)}…`:text;
}
function qzoneFeed(){
  const feed=qzoneState.feeds[qzoneState.scope];
  return feed&&Array.isArray(feed.items)?feed:null;
}
function qzoneFeedItem(index){
  const feed=qzoneFeed();
  return feed&&Number.isInteger(index)&&index>=0&&index<feed.items.length?feed.items[index]:null;
}
/* 待确认的日程建议：来自 status.runtime.agenda_suggestions，后端最多给 5 条。
 *
 * 只认 state === 'pending' 的记录，形状不对的整条丢掉：缺 suggestion_id 的条目
 * 点了也发不出请求，而一条永远点不动的卡片看起来像页面坏了——宁可不显示它。
 * 这些记录**不代表任何日程改动**，它们只是角色提出、还没闭合的问题。 */
function qzoneSuggestionList(){
  const raw=qzoneStatus()?.runtime?.agenda_suggestions;
  if(!Array.isArray(raw))return [];
  return raw.filter(item=>item&&typeof item==='object'&&!Array.isArray(item)
    &&item.state==='pending'&&typeof item.suggestion_id==='string'&&item.suggestion_id.trim());
}
function qzoneSuggestion(id){
  return qzoneSuggestionList().find(item=>item.suggestion_id===id)||null;
}
/* 闭合成功后把这一条从本地状态里摘掉。刷新状态是另一次请求，它可能失败；
   已经确认闭合的那一条不该等第二次请求才从界面上消失。 */
function qzoneDropSuggestion(id){
  const runtime=qzoneStatus()?.runtime;
  if(!runtime||!Array.isArray(runtime.agenda_suggestions))return;
  runtime.agenda_suggestions=runtime.agenda_suggestions
    .filter(item=>!(item&&typeof item==='object'&&item.suggestion_id===id));
}
function qzoneApplyStatus(data){
  if(!data||typeof data!=='object'||Array.isArray(data)||typeof data.installed!=='boolean'){
    qzoneNotice('服务返回的数据不完整，请刷新核对。',true);
    return false;
  }
  qzoneState.status=data;
  qzoneState.phase='ready';
  qzoneState.loadedAt=Date.now();
  const batch=data.runtime?.auto_feed;
  const previous=qzoneState.feeds.friends;
  const scannedAt=Date.parse(batch?.at);
  const canShow=qzoneUsable(data)&&qzoneGate('feed').ok&&qzoneSettings().auto_feed_enabled
    &&!batch?.error&&Number.isFinite(scannedAt)&&Array.isArray(batch?.items);
  if(previous?.automatic&&!canShow){
    delete qzoneState.feeds.friends;
  }else if(canShow&&(!previous||scannedAt>previous.scannedAt)&&qzoneState.replyFor<0){
    qzoneState.feeds.friends={scope:'friends',automatic:true,scannedAt,
      items:batch.items.map(item=>({...item,likeState:'',commentState:''}))};
  }
  /* 目录跟着状态一起换，所以选择也在这里对齐一次：上一轮选的主题可能已经
     被关掉或从目录里消失，留着它会让「发布」按钮面对一个后端不认的主题。 */
  qzoneSyncPublishSelection();
  return true;
}
/* 读一次状态。重画由调用方（qzoneRun 的 finally / mountQzoneSection）负责，
 * busyPaint 只在「用户明确点了重新读取」时先画一次在途态。 */
async function qzoneLoadStatus({busyPaint=false}={}){
  if(busyPaint){qzoneState.phase=qzoneState.status?'ready':'loading';paintQzone();}
  const result=await qzoneFetch('GET','status',undefined,false);
  if(!result.ok){
    /* 旧的授权、能力开关和动态引用不能在状态读取失败后继续可操作；
       失败态只保留错误与“重新读取”入口，避免用户把缓存当成当前真实状态。 */
    qzoneState.status=null;
    qzoneState.feeds={};
    qzoneState.replyFor=-1;
    qzoneState.replyDraftFor=-1;
    qzoneState.phase='error';
    qzoneNotice(result.text,true);
    return false;
  }
  if(!qzoneApplyStatus(result.data)){qzoneState.phase='error';return false;}
  return true;
}
/* 一次操作的统一外壳：在途期间整块按钮禁用（qzoneState.busy 参与渲染），
 * 结束时无论成败都重画一次。work 只负责「发请求 + 改状态」，不碰 DOM——
 * 重画是唯一的出口，这样界面永远等于状态。 */
async function qzoneRun(acting,work){
  if(qzoneState.busy)return;
  qzoneState.busy=true;
  qzoneState.acting=acting;
  paintQzone();
  try{await work();}
  catch(error){
    console.warn('[陪伴小屋] QQ 空间操作失败',error);
    qzoneNotice(qzoneFailureText(error,false),true);
  }
  finally{qzoneState.busy=false;qzoneState.acting=null;paintQzone();}
}
/* 点火即忘的入口。请求本身的失败已经被 qzoneRun 变成一句提示，这里再兜一层
 * 是为了「重画时抛出的意外」——面板挂载链上任何一次未捕获的异常都会变成
 * 一个没人处理的 promise，而那一层错误（与 guarded 同样的理由）要留在控制台。 */
function qzoneStart(acting,work){
  const run=qzoneRun(acting,work);
  if(run&&typeof run.catch==='function'){
    run.catch(error=>console.warn('[陪伴小屋] QQ 空间区块未能重画',error));
  }
}
async function qzoneScan(scope){
  const result=await qzoneFetch('GET','feed',{scope,limit:10,detail:scope==='own'?1:0},false);
  if(!result.ok){qzoneNotice(result.text,true);return;}
  const data=result.data&&typeof result.data==='object'?result.data:{};
  const items=(Array.isArray(data.items)?data.items:[])
    .filter(item=>item&&typeof item==='object')
    /* 每次刷空间都是新的引用：本地结果状态跟着新的一批一起重置。 */
    .map(item=>({...item,likeState:'',commentState:''}));
  qzoneState.feeds[scope]={scope:typeof data.scope==='string'?data.scope:scope,items,scannedAt:Date.now()};
  qzoneState.scope=scope;
  qzoneState.replyFor=-1;
  /* 新一批引用意味着旧的回复框已经不属于任何一条动态：解除关联，
     下次打开时它会重新开一个空的。 */
  qzoneState.replyDraftFor=-1;
  qzoneNotice(items.length?`读到 ${items.length} 条动态。`:'这次没有读到动态。',false);
}
async function qzoneLike(index){
  const item=qzoneFeedItem(index);
  if(!item)return;
  const result=await qzoneFetch('POST','like',
    {operation_key:crypto.randomUUID(),post_ref:item.post_ref},true);
  if(!result.ok){
    const state=qzoneFailureState(result.error);
    if(state)item.likeState=state;
    qzoneNotice(result.text,true);
    return;
  }
  const data=result.data&&typeof result.data==='object'?result.data:{};
  const outcome=qzoneOutcome(data.status,data.verified);
  item.likeState=outcome;
  /* 只有「已确认」这一类才把已赞标记点亮；accepted 只是受理，尚未同步。 */
  if(['done','already','replayed'].includes(outcome))item.liked=true;
  qzoneNotice(typeof data.message==='string'&&data.message.trim()?data.message:qzoneOutcomeLabel('like',outcome),false);
}
async function qzoneComment(index){
  const item=qzoneFeedItem(index);
  if(!item)return;
  const text=qzoneState.replyDraft.trim();
  if(!text){qzoneNotice('回复正文是空的，没有发送。',true);return;}
  if(text.length>QZONE_COMMENT_LIMIT){qzoneNotice(`回复最多 ${QZONE_COMMENT_LIMIT} 字，这条没有发送。`,true);return;}
  const result=await qzoneFetch('POST','comment',
    {operation_key:crypto.randomUUID(),post_ref:item.post_ref,text},true);
  if(!result.ok){
    const state=qzoneFailureState(result.error);
    if(state)item.commentState=state;
    qzoneNotice(result.text,true);
    return;
  }
  const data=result.data&&typeof result.data==='object'?result.data:{};
  const outcome=qzoneOutcome(data.status,data.verified);
  item.commentState=outcome;
  qzoneState.replyFor=-1;
  qzoneState.replyDraft='';
  qzoneState.replyDraftFor=-1;
  qzoneNotice(typeof data.message==='string'&&data.message.trim()?data.message:qzoneOutcomeLabel('comment',outcome),false);
}
/* 日程提案只是**待确认的建议**，不是日程变更。后端把它随结果一起带回来时，
 * 结果提示里必须把这一点说出来：说成「已改日程」就是把一个未确认的提案
 * 说成了既成事实，而用户可能正是照着这句话来判断要不要去核对日程的。
 *
 * 只认 status === 'pending_confirmation' 的提案：别的取值（后端约定里目前
 * 只有这一种，将来若加「已确认」）不能拿这句话去说，宁可不提。 */
function qzoneAgendaNote(data){
  const proposal=data?.agenda_proposal;
  if(!proposal||typeof proposal!=='object'||Array.isArray(proposal))return '';
  const status=typeof proposal.status==='string'?proposal.status:'pending_confirmation';
  if(status!=='pending_confirmation')return '';
  return '这次还带回了一条日程提案，它仍待确认，尚未修改日程。';
}
async function qzonePublish(){
  const text=qzoneState.publishDraft.trim();
  qzoneImageScope();
  if(!text&&!qzoneState.publishImages.length){qzoneNotice('请写正文或选择图片。',true);return;}
  if(text.length>QZONE_PUBLISH_LIMIT){qzoneNotice(`说说最多 ${QZONE_PUBLISH_LIMIT} 字，这条没有发布。`,true);return;}
  /* 发布接口现在必须带主题判定。没读完目录就别说「你还没选」——
     那是两回事：目录没读到是页面的问题，选没选是用户的操作。 */
  const catalogue=qzoneCatalogue();
  if(!catalogue){qzoneNotice('没有读到主题与场景目录，这次没有发布：请先点「重新读取」。',true);return;}
  const topic=qzoneState.publishTopic;
  const scene=qzoneState.publishScene;
  if(!topic){qzoneNotice(QZONE_ERRORS.qzone_topic_required,true);return;}
  if(!scene){qzoneNotice(QZONE_ERRORS.qzone_scene_required,true);return;}
  /* 人手选择就是明确判断，所以 topic_confirmed 送 true、confidence 送 1：
     界面上的选择比模型的置信度更强，而置信度门槛约束的是自动判定那一路。
     evidence_refs 留空——页面上的正文是人写的，没有「材料引用」可按。 */
  const selected=[...qzoneState.publishImages];
  const result=await qzoneFetch('POST','publish',{operation_key:crypto.randomUUID(),text,
    topic,scene,confidence:1,topic_confirmed:true,
    images:selected.map(item=>item.image_id?{image_id:item.image_id}:{data_url:item.data_url,name:item.name})},true);
  if(!result.ok){
    /* 失败（包括结果未知）都把正文留着：要不要用新的操作重发由用户决定。 */
    qzoneNotice(result.text,true);
    return;
  }
  const payload=result.data&&typeof result.data==='object'?result.data:{};
  // The publish API wraps its action receipt alongside optional share metadata.
  // Keep accepting direct receipts from older hosts.
  const data=payload.receipt&&typeof payload.receipt==='object'&&!Array.isArray(payload.receipt)
    ?payload.receipt:payload;
  const outcome=qzoneOutcome(data.status,data.verified);
  if(['done','accepted','replayed'].includes(outcome)){
    qzoneState.publishDraft='';
    qzoneState.publishImages=[];
    /* 发布与受理都会推进当日计数：把状态重读一次，让上限显示对得上。
       顺序要紧——重读失败会写一条错误提示，而这条说说到底有没有发出去
       是屏幕上更重要的一句话，所以它在最后说，不被重读盖掉。 */
    await qzoneLoadStatus();
  }
  const base=typeof data.message==='string'&&data.message.trim()?data.message:qzoneOutcomeLabel('publish',outcome);
  const note=qzoneAgendaNote(data);
  qzoneNotice(note?`${base} ${note}`:base,false);
}
/* 闭合一条待确认的日程建议：applied（已写回）或 dismissed（忽略）。
 *
 * 这里**不写日程**。日程改动在生活页（日历域）完成，页面只把那次改动的日历
 * 回执编号记在这条建议上；标 applied 时后端要求编号非空（否则回
 * qzone_suggestion_receipt_required），所以空编号在本地就挡下——那不是一个
 * 「失败」，是一个不该发出去的请求。
 *
 * operation_key 每次点击新生成：结果未知时后端把这条记成 UNKNOWN，同一个 key
 * 重发会被直接拒掉，换新 key 才是安全的续做，而重发与否由用户决定——页面
 * 从不自动重试。 */
async function qzoneResolveSuggestion(id,suggestionState){
  if(!qzoneSuggestion(id)){
    qzoneNotice(QZONE_ERRORS.qzone_suggestion_unavailable,true);
    return;
  }
  const body={operation_key:crypto.randomUUID(),suggestion_id:id,state:suggestionState};
  const applied=suggestionState==='applied';
  if(applied){
    const receipt=qzoneState.suggestionReceiptDraft.trim();
    if(!receipt){qzoneNotice(QZONE_ERRORS.qzone_suggestion_receipt_required,true);return;}
    body.calendar_operation_id=receipt;
    const ref=qzoneState.suggestionResultRefDraft.trim();
    /* 结果引用是可选的第二条线索，空就不送这个字段（后端按 source_refs 校验，
       空串会被判格式无效——那等于把一个「没填」说成了「填错了」）。 */
    if(ref)body.result_refs=[ref];
  }
  const result=await qzoneFetch('POST','agenda-suggestions/resolve',body,true);
  if(!result.ok){
    qzoneNotice(result.text,true);
    /* 失败（含结果未知）把回执框与填了一半的内容都留着：要不要用新的操作
       再试一次由用户决定。焦点放回去，省得重新点一遍。 */
    if(applied)requestAnimationFrame(()=>document.querySelector('#actionQzoneBody [data-qzone-receipt]')?.focus());
    return;
  }
  /* replayed 也是「这条已经记下了」：本次点击永远用新 key，真拿到重放回执
     说明后端答的是第一次的处理结果，同样按成功收尾，不编第二句话。 */
  qzoneDropSuggestion(id);
  if(qzoneState.suggestionReceiptFor===id)qzoneState.suggestionReceiptFor='';
  if(qzoneState.suggestionConfirmFor===id)qzoneState.suggestionConfirmFor='';
  qzoneState.suggestionReceiptDraft='';
  qzoneState.suggestionResultRefDraft='';
  /* 顺序要紧：重读失败会写一条错误提示，而「回执已经记下」是屏幕上更重要
     的一句话，所以它在最后说，不被重读盖掉（与发布同一条纪律）。 */
  await qzoneLoadStatus();
  qzoneNotice(applied?'已记录写回回执。':'已忽略这条日程建议。',false);
}
/* 凭据状态以**重读之后**的事实为准，不是这次 POST 的回执：刷新响应可能带的是
   请求开始时那份状态。所以成功后无条件再读一次 status；提示语也跟着最终状态走，
   不拿「请求成功」冒充「凭据可用」。 */
async function qzoneRefreshCredentials(){
  const result=await qzoneFetch('POST','refresh-credentials',{},false);
  if(!result.ok){qzoneNotice(result.text,true);return;}
  qzoneApplyStatus(result.data);
  if(!await qzoneLoadStatus())return;
  const state=qzoneCredentialState();
  if(state==='ready')qzoneNotice('凭据已刷新。',false);
  else if(state==='unknown')qzoneNotice('凭据还没有被读取，请稍后再试一次。',true);
  else qzoneNotice('刷新凭据没有成功，请按下方原因处理。',true);
}
async function qzoneConfigure(enabled){
  const token=typeof qzoneStatus()?.edit_token==='string'?qzoneStatus().edit_token:'';
  if(!token){qzoneNotice('没有读到可用的安装令牌，请先重新读取状态。',true);return;}
  /* edit_token 必须是最近一次 status 返回的那一个；configure 的 body
   * 只允许 operation_key / edit_token / enabled 三个字段（后端按集合判等）。 */
  const result=await qzoneFetch('POST','configure',
    {operation_key:crypto.randomUUID(),edit_token:token,enabled},false);
  if(!result.ok){
    qzoneNotice(result.text,true);
    /* 令牌过期时先把状态读回来，下一次点击用的就是新的令牌。 */
    if(result.error?.code==='qzone_access_changed')await qzoneLoadStatus();
    return;
  }
  const data=result.data&&typeof result.data==='object'?result.data:{};
  const applied=qzoneApplyStatus(data.status);
  if(!applied)await qzoneLoadStatus();
  qzoneNotice(enabled?'QQ 空间已启用。':'QQ 空间已停用：这个对象不再接入空间动态。',false);
  if(!enabled){
    qzoneState.feeds={};
    qzoneState.replyFor=-1;
    qzoneState.replyDraftFor=-1;
    qzoneState.confirmDisable=false;
  }
}
function qzoneNoticeMarkup(){
  const notice=qzoneState.notice;
  if(!notice?.text)return '';
  return `<p class="action-qzone-notice ${notice.error?'is-error':'is-done'}" role="status">`
    +`${I(notice.error?'circle-alert':'info')}<span>${escapeHTML(notice.text)}</span></p>`;
}
function qzoneBlockedMarkup(){
  const runtime=qzoneStatus()?.runtime;
  const blocked=typeof runtime?.blocked_reason==='string'?runtime.blocked_reason.trim():'';
  if(!blocked)return '';
  return `<p class="action-qzone-alert" role="alert">${I('triangle-alert')}`
    +`<span><strong>QQ 空间已自动暂停</strong>${escapeHTML(blocked)}</span></p>`;
}
const QZONE_TOPIC_SECTION_IDS=new Set([
  'life_documentary','emotion_reflection','interest_hobby','opinion_hot',
  'help_interaction','ritual_memory','meaningless_status',
]);
/* 顶部状态摘要卡上的开关、策略与频控芯片点击后，直接定位到下方「QQ 空间设置」里的精确模块与字段：
 * 若配置工作台已挂载并画出分区标签，立刻切到目标标签、平滑滚动、聚焦控件并触发一次高亮脉冲；
 * 若工作台仍在异步加载，退回 waitAndFocusTarget 轮询等待就绪后再定位。 */
function qzoneJumpToSetting({section='',field='',fallbackSection=''}={}){
  const root=document.getElementById('qzoneConfigWorkspace');
  if(!root)return false;
  const jump=++tokenTaskSettingsJump;
  const scopeHost=root.querySelector?.('[data-config-host="qzone"]')||root;
  const tabs=[...(scopeHost.querySelectorAll?.('[data-wb-section]')||[])];
  const groups=[...(scopeHost.querySelectorAll?.('[data-wb-group]')||[])];
  const findTab=id=>id?tabs.find(item=>item?.dataset?.wbSection===id)||null:null;
  const findGroup=id=>id?groups.find(item=>item?.dataset?.wbGroup===id)||null:null;
  const hasRendered=tabs.length>0||groups.length>0;
  if(hasRendered){
    let resolvedSection=section;
    let resolvedField=field;
    if(resolvedSection&&!findTab(resolvedSection)&&!findGroup(resolvedSection)&&fallbackSection){
      resolvedSection=fallbackSection;
      if(resolvedField&&!matchSearchField(scopeHost,resolvedField))resolvedField='';
    }
    const tab=findTab(resolvedSection);
    if(tab&&tab.getAttribute?.('aria-selected')!=='true')tab.click();
    let target=resolvedField?matchSearchField(scopeHost,resolvedField):null;
    const hiddenRow=target?.closest?.('.wb-field')?.hidden===true;
    if(hiddenRow){
      target=resolvedField==='publish_max_daily'
        ? (matchSearchField(scopeHost,'daily_limits_enabled')||null)
        : null;
    }
    if(!target&&resolvedSection){
      const safeSec=globalThis.CSS?.escape?.(resolvedSection)||String(resolvedSection).replace(/["\\]/g,'\\$&');
      target=scopeHost.querySelector?.(`[data-wb-section-panel="${safeSec}"] .wb-group`)
        ||findGroup(resolvedSection)||tab||scopeHost;
    }
    return focusTokenTaskElement(target||scopeHost,{highlight:true});
  }
  const waitSection=section||fallbackSection;
  const safeWait=waitSection?(globalThis.CSS?.escape?.(waitSection)||String(waitSection).replace(/["\\]/g,'\\$&')):'';
  waitAndFocusTarget({
    root:'#qzoneConfigWorkspace',
    group:'qzone',
    section:waitSection,
    field,
    selector:!field&&safeWait?`[data-wb-group="${safeWait}"]`:'',
    highlight:true,
    maxAttempts:30,
  },jump);
  return true;
}
function qzoneCredentialMarkup(credential){
  const row=credential&&typeof credential==='object'?credential:{};
  const state=typeof row.state==='string'?row.state:'unknown';
  const source=typeof row.source==='string'?row.source:'none';
  const masked=typeof row.uin_masked==='string'?row.uin_masked:'';
  const reason=typeof row.reason==='string'?row.reason.trim():'';
  const tone=state==='ready'?'is-ok':state==='unknown'?'is-off':'is-warn';
  /* 「没有可用来源」只在失败态出现；unknown 只意味着还没读过，不能替用户下结论。 */
  const failed=QZONE_CREDENTIAL_FAILED_STATES.includes(state);
  const showSource=state!=='unknown'&&(source!=='none'||failed);
  const facts=[];
  if(showSource)facts.push(escapeHTML(QZONE_CREDENTIAL_SOURCES[source]||'来源未知'));
  if(masked)facts.push(`账号 <b class="action-qzone-num">${escapeHTML(masked)}</b>`);
  if(state==='unknown'&&!facts.length)facts.push('尚未执行首次凭据读取');
  const note=state==='unknown'
    ? `<div class="action-qzone-tile-foot action-qzone-tile-foot--action"><span>刷新凭据或读一次空间即可确认。</span><button type="button" class="action-qzone-inline-link" data-qzone-action="refresh-credentials" ${qzoneState.busy?'disabled':''}><span>${qzoneActing('credentials')?'正在刷新…':'立即刷新'}</span>${I('arrow-up-right')}</button></div>`
    : (failed
      ? `<div class="action-qzone-tile-foot action-qzone-tile-foot--action"><span>可尝试重新拉取当前 Bot 登录态。</span><button type="button" class="action-qzone-inline-link" data-qzone-action="refresh-credentials" ${qzoneState.busy?'disabled':''}><span>${qzoneActing('credentials')?'正在刷新…':'重新刷新'}</span>${I('arrow-up-right')}</button></div>`
      : '');
  return `<article class="action-qzone-tile" data-qzone-tile="credential">
    <header class="action-qzone-tile-head">
      <span class="action-qzone-tile-title">${I('key-round')}<span>凭据状态</span></span>
      <span class="action-qzone-indicator ${tone}"><i aria-hidden="true"></i>${escapeHTML(QZONE_CREDENTIAL_STATES[state]||'状态未知')}</span>
    </header>
    <div class="action-qzone-tile-body">
      ${facts.length?`<p class="action-qzone-tile-line">${facts.join('<span class="action-qzone-sep" aria-hidden="true">·</span>')}</p>`:''}
      ${reason?`<p class="action-qzone-tile-reason${failed?' is-warn':''}">${escapeHTML(reason)}</p>`:''}
      ${note}
    </div>
  </article>`;
}
function qzoneConsentMarkup(status){
  const granted=QZONE_CAPABILITIES.filter(([id])=>qzoneCapabilityGranted(status,id));
  const flags=[['已安装',status.installed===true],['包版本一致',status.active===true],
    ['角色已启用',status.role_enabled===true],['身份授权',status.invoke_granted===true]];
  const allGranted=granted.length===QZONE_CAPABILITIES.length;
  const tone=allGranted?'is-ok':granted.length?'is-warn':'is-off';
  const canAuthorize=!allGranted&&qzoneUsable(status);
  const footText=granted.length
    ? `已授权：${escapeHTML(granted.map(([,name])=>name).join(' · '))}`
    : '尚未授权任何能力。';
  return `<article class="action-qzone-tile" data-qzone-tile="consent">
    <header class="action-qzone-tile-head">
      <span class="action-qzone-tile-title">${I('shield-check')}<span>授权与能力</span></span>
      <span class="action-qzone-tile-metric ${tone}">能力 ${granted.length} / ${QZONE_CAPABILITIES.length}</span>
    </header>
    <div class="action-qzone-tile-body">
      <ul class="action-qzone-checks">${flags.map(([label,on])=>
        `<li class="${on?'is-ok':'is-off'}"><i aria-hidden="true"></i><span>${label}</span></li>`).join('')}</ul>
      ${canAuthorize
        ? `<div class="action-qzone-tile-foot action-qzone-tile-foot--action"><span>${footText}</span><button type="button" class="action-qzone-inline-link" data-qzone-action="authorize" ${qzoneState.busy?'disabled':''}><span>${qzoneActing('authorize')?'正在授权…':'去授权'}</span>${I('arrow-up-right')}</button></div>`
        : `<p class="action-qzone-tile-foot">${footText}</p>`}
    </div>
  </article>`;
}
function qzoneSwitchMarkup(settings){
  /* 设置读不出来时（宿主还没给运行设置）这一张卡整块不渲染：
     一个只有标题、没有内容的空卡比没有这张卡更像坏了。 */
  if(!Object.keys(settings).length)return '';
  const rows=[
    ['总开关','enabled','启用 QQ 空间'],
    ['点赞','like_enabled','允许给空间动态点赞'],
    ['回复','comment_enabled','允许回复空间评论'],
    ['发说说','publish_enabled','允许在空间发说说'],
  ];
  const onCount=rows.filter(([,key])=>settings[key]===true).length;
  const masterOn=settings.enabled===true;
  const badgeText=masterOn?`${onCount} / ${rows.length} 开启`:'总开关已关';
  const badgeTone=masterOn?(onCount===rows.length?'is-ok':'is-warn'):'is-off';
  return `<article class="action-qzone-tile" data-qzone-tile="switches">
    <header class="action-qzone-tile-head">
      <span class="action-qzone-tile-title">${I('sliders-horizontal')}<span>能力开关</span></span>
      <button type="button" class="action-qzone-tile-metric is-interactive ${badgeTone}" data-qzone-jump-section="switches" data-qzone-jump-field="enabled" title="点击定位到下方「状态与动作」设置" aria-label="${escapeHTML(badgeText)}，点击定位到下方「状态与动作」设置"><span>${badgeText}</span>${I('arrow-up-right')}</button>
    </header>
    <div class="action-qzone-tile-body">
      <div class="action-qzone-switch-grid" role="group" aria-label="能力开关快捷定位">${rows.map(([label,key,settingName])=>{
        const on=settings[key]===true;
        return `<button type="button" class="action-qzone-switch-item is-interactive ${on?'is-ok':'is-off'}" data-qzone-jump-section="switches" data-qzone-jump-field="${key}" title="点击定位到下方「${settingName}」设置" aria-label="${label}：当前${on?'开启':'关闭'}，点击定位到下方「${settingName}」设置"><span class="action-qzone-switch-name">${label}</span><span class="action-qzone-switch-state"><strong><i aria-hidden="true"></i>${on?'开':'关'}</strong><span class="action-qzone-jump-cue" aria-hidden="true">${I('chevron-right')}</span></span></button>`;
      }).join('')}</div>
    </div>
  </article>`;
}
function qzoneLimitsMarkup(settings){
  const parts=[
    ['每次读取动态',settings.feed_recent_posts,'条','switches','feed_recent_posts','每次刷空间读取条数'],
    ['同类动作最短间隔',settings.action_min_interval_minutes,'分钟','throttle','action_min_interval_minutes','两次同类公开动作最短间隔（分钟）'],
    ['每轮最多动作',settings.max_actions_per_tick,'个','throttle','max_actions_per_tick','单轮公开动作上限'],
  ].filter(([,value])=>Number.isFinite(value));
  if(settings.daily_limits_enabled===false){
    parts.push(['每日说说次数','无限','','throttle','daily_limits_enabled','启用每日次数限制']);
  }else if(Number.isFinite(settings.publish_max_daily)){
    parts.push(['每日最多说说',settings.publish_max_daily,'条','throttle','publish_max_daily','每日说说上限']);
  }
  if(!parts.length)return '';
  return `<div class="action-qzone-limits" role="group" aria-label="频控策略快捷定位">${I('clock-3')}<div class="action-qzone-limit-chips">${parts.map(([label,value,unit,section,field,settingName])=>{
    const text=`${label} ${escapeHTML(String(value))}${unit?' '+unit:''}`;
    return `<button type="button" class="action-qzone-limit-chip" data-qzone-jump-section="${section}" data-qzone-jump-field="${field}" title="点击定位到下方「${settingName}」设置" aria-label="${text}，点击定位到下方「${settingName}」设置"><span>${text}</span></button>`;
  }).join('')}</div></div>`;
}
/* 主题策略与频控：说清「谁在决定主题」、目录里有几个主题是开着的，以及动作节流。
 * 措辞不能暗示「已经在自动发布」——自动发布要同时满足两项设置，光看
 * topic_auto_enabled 是不够的，所以这里只报取值，不做任何「已启用」的断言。 */
function qzoneTopicPolicyMarkup(settings){
  const hasSettings=Object.keys(settings).length>0;
  const limits=qzoneLimitsMarkup(settings);
  if(!hasSettings&&!limits)return '';
  const auto=settings.topic_auto_enabled===true;
  const confirm=settings.topic_require_confirmation!==false;
  const topics=qzoneTopicTopics();
  /* 目录没读到时不编「0 个已开启」：那是把「没读到」说成了「一个都没开」。 */
  const badge=topics.length?`已启用主题 ${topics.length} 个`:'目录未读取';
  const badgeTitle=topics.length
    ? `目录里当前可用的主题共 ${topics.length} 个，点击定位到下方主题设置`
    : '主题目录还没有读到，点击查看下方主题判定设置';
  const firstTopicId=topics.find(item=>QZONE_TOPIC_SECTION_IDS.has(item.id))?.id||'';
  const topicJumpSection=firstTopicId||'topics';
  const topicJumpField=firstTopicId?`${firstTopicId}_enabled`:'topic_auto_enabled';
  return `<article class="action-qzone-tile" data-qzone-tile="policy">
    <header class="action-qzone-tile-head">
      <span class="action-qzone-tile-title">${I('sparkles')}<span>频控与主题策略</span></span>
      ${hasSettings?`<button type="button" class="action-qzone-tile-metric is-interactive ${topics.length?'is-ok':'is-off'}" data-qzone-jump-section="${escapeHTML(topicJumpSection)}" data-qzone-jump-fallback="topics" data-qzone-jump-field="${escapeHTML(topicJumpField)}" title="${escapeHTML(badgeTitle)}" aria-label="${escapeHTML(badge)}，点击定位到下方主题设置"><span>${escapeHTML(badge)}</span>${I('arrow-up-right')}</button>`:''}
    </header>
    <div class="action-qzone-tile-body">
      ${hasSettings?`<div class="action-qzone-policy-list" role="group" aria-label="主题策略快捷定位">
        <button type="button" class="action-qzone-policy-item is-interactive" data-qzone-jump-section="topics" data-qzone-jump-field="topic_auto_enabled" title="点击定位到下方「允许模型自行发布」设置" aria-label="模型自行发布：当前${auto?'开启':'关闭'}（默认关），点击定位到下方设置"><span class="action-qzone-policy-label">模型自行发布</span><span class="action-qzone-policy-val"><span class="action-qzone-indicator ${auto?'is-warn':'is-off'}"><i aria-hidden="true"></i>${auto?'开':'关'}<em>（默认关）</em></span><span class="action-qzone-jump-cue" aria-hidden="true">${I('chevron-right')}</span></span></button>
        <button type="button" class="action-qzone-policy-item is-interactive" data-qzone-jump-section="topics" data-qzone-jump-field="topic_require_confirmation" title="点击定位到下方「主题必须人工确认」设置" aria-label="主题人工确认：当前${confirm?'开启':'关闭'}（默认开），点击定位到下方设置"><span class="action-qzone-policy-label">主题人工确认</span><span class="action-qzone-policy-val"><span class="action-qzone-indicator ${confirm?'is-ok':'is-warn'}"><i aria-hidden="true"></i>${confirm?'开':'关'}<em>（默认开）</em></span><span class="action-qzone-jump-cue" aria-hidden="true">${I('chevron-right')}</span></span></button>
      </div>${topics.length?'':'<p class="action-qzone-tile-note">主题目录还没有读到</p>'}`:''}
      ${limits}
    </div>
  </article>`;
}
function qzoneStateText(status){
  if(status.installed!==true)return '未安装';
  if(status.active!==true)return '安装未生效';
  if(status.role_enabled!==true)return '角色未启用';
  if(status.invoke_granted!==true)return '缺少身份授权';
  const consented=status.consented&&typeof status.consented==='object'?status.consented:{};
  if(!QZONE_CAPABILITIES.some(([id])=>consented[id]===true))return '尚未授权能力';
  if(consented['qzone.post.publish']===true&&status.publish_granted!==true)return '缺少发布授权';
  return '已启用';
}
function qzoneHeadMarkup(status){
  const hasStatus=Boolean(status);
  const blocked=typeof qzoneStatus()?.runtime?.blocked_reason==='string'&&qzoneStatus().runtime.blocked_reason.trim();
  const tone=!hasStatus
    ? (qzoneState.phase==='error'?'is-warn':'is-off')
    : (status.installed!==true?'is-off':qzoneUsable(status)&&qzoneAuthorizationComplete(status)&&!blocked?'is-ok':'is-warn');
  const stateLabel=!hasStatus
    ? (qzoneState.phase==='error'?'读取失败':'正在读取')
    : qzoneStateText(status);
  const reason=hasStatus?(QZONE_STATUS_REASONS[status.reason]||''):'';
  const version=hasStatus?`扩展版本 ${String(status.package_version||'未知')}`:'';
  const actions=hasStatus
    ? `<div class="action-qzone-head-actions">
        <button class="button small action-qzone-tool" type="button" data-qzone-action="refresh-credentials" ${qzoneState.busy?'disabled':''}>${I('key-round')}<span>${qzoneActing('credentials')?'正在刷新…':'刷新凭据'}</span></button>
        <button class="button small action-qzone-tool" type="button" data-qzone-action="refresh-status" ${qzoneState.busy?'disabled':''}>${I('refresh-cw')}<span>${qzoneActing('status')?'正在读取…':'重新读取'}</span></button>
      </div>`
    : (qzoneState.phase==='error'
      ? `<div class="action-qzone-head-actions">
          <button class="button small action-qzone-tool" type="button" data-qzone-action="refresh-status" ${qzoneState.busy?'disabled':''}>${I('refresh-cw')}<span>重新读取</span></button>
        </div>`
      : '');
  return `<header class="action-qzone-head">
    <div class="action-qzone-head-main">
      <span class="action-qzone-mark">${I('star')}</span>
      <div class="action-qzone-copy">
        <div class="action-qzone-eyebrow">
          <p class="action-kicker action-kicker-light">QQ 空间拓展</p>
          ${version?`<span class="action-qzone-sep" aria-hidden="true">·</span><span class="action-qzone-version">${escapeHTML(version)}</span>`:''}
        </div>
        <div class="action-qzone-title-row">
          <h2 id="action-qzone-title">QQ 空间</h2>
          <span class="action-qzone-badge ${tone}"><i aria-hidden="true"></i>${escapeHTML(stateLabel)}</span>
          ${reason?`<span class="action-qzone-head-reason">${escapeHTML(reason)}</span>`:''}
        </div>
        <p class="action-qzone-subtitle">动态、回复与发布</p>
      </div>
    </div>
    ${actions}
  </header>`;
}
function qzoneLifeGateMarkup(gate){
  if(!gate?.at||!qzoneSettings().life_publish_enabled)return '';
  const source={jev:'Laya',llm:'轻量模型',review:'轻量复核',rules:'本地规则',draft:'起草'}[gate.tier]||'素材评估';
  const reasons={private:'只有私密内容',duplicate:'和近期说说重复',planned:'只有计划',
    vague:'缺少具体经历',unavailable:'复核暂不可用',no_public_detail:'缺少适合公开的新细节'};
  const outcome=gate.choice==='post'?'通过，进入起草':('跳过 · '+(reasons[gate.reason]||'没有选出适合分享的片段'));
  return `<p class="action-qzone-meta">${escapeHTML(`生活说说 · ${qzoneWhen(gate.at)} · ${source} · ${outcome}`)}</p>`;
}
function qzoneStatusMarkup(status,full){
  const tiles=[
    qzoneCredentialMarkup(status.credential),
    full?qzoneConsentMarkup(status):'',
    full?qzoneSwitchMarkup(qzoneSettings()):'',
    full?qzoneTopicPolicyMarkup(qzoneSettings()):'',
  ].filter(Boolean);
  return `<div class="action-qzone-status">
    ${qzoneHeadMarkup(status)}
    <div class="action-qzone-grid${tiles.length===1?' is-single':''}">${tiles.join('')}</div>
    ${full?qzoneLifeGateMarkup(status.runtime?.life_gate):''}
  </div>`;
}
function qzoneInstallMarkup(installed){
  const reason=QZONE_STATUS_REASONS[qzoneStatus()?.reason]||'';
  return `<div class="action-qzone-empty">
    <p class="action-qzone-empty-copy">${I('plug-zap')}<span>${installed
      ?`QQ 空间已经安装，但当前还不可用${reason?`：${escapeHTML(reason)}`:''}。`
      :'还没有安装 QQ 空间扩展。装好之后，角色的空间动态才会接进小屋。'}</span></p>
    ${installed?'':`<p class="action-qzone-hint">${I('info')}<span>安装并启用后，可以在这里调整开关与节流。</span></p>`}
    <div class="action-qzone-row">
      <button class="button small primary" type="button" data-qzone-action="install" ${qzoneState.busy?'disabled':''}>${I('plug-zap')}<span>${qzoneActing('install')?'正在安装…':'安装并启用'}</span></button>
    </div>
  </div>`;
}
function qzoneAuthorizationMarkup(status){
  const reauthorize=status.reason==='qzone_conversation_changed'||status.reason==='qzone_grant_missing';
  const label=reauthorize?'为当前对话重新授权':'授权四项能力';
  return `<div class="action-qzone-empty">
    <p class="action-qzone-empty-copy">${I('shield-check')}<span>为当前对话授权后可读取动态、点赞、回复和发说说。公开动作仍受下方开关控制。</span></p>
    <div class="action-qzone-row">
      <button class="button small primary" type="button" data-qzone-action="authorize" ${qzoneState.busy?'disabled':''}>${I('shield-check')}<span>${qzoneActing('authorize')?'正在授权…':label}</span></button>
    </div>
  </div>`;
}
/* 配置分区只有「已安装」时才出现；未安装时上面那句已经说了安装后可调。
 * 工作台内部已有独立的分组白卡，这里不再套一层带边框的 .action-qzone-block 外壳，避免多层套娃。 */
function qzoneConfigMarkup(){
  return `<div class="action-qzone-config">${configEditors('qzoneConfigWorkspace',['qzone'],'QQ 空间设置')}</div>`;
}
/* 一条待确认的日程建议：意图、日程项、预期版本、创建时间，加一句说清「还没有
 * 改日程」的说明，以及两个就地操作。
 *
 * 日程项（agenda_id）只当文字读，**不做成链接**：这个页面上没有任何地方能改
 * 日程，把它做成可点的东西就是在暗示点下去会发生什么。写回在生活页做，回来
 * 把回执编号填进这里——所以两个操作是「标记已写回」「忽略」，而不是「应用」。
 *
 * 操作区照本页回复框的样子写：两个操作**始终**在行里，回执输入框展开在行的下面
 * （再点一次「标记已写回」收起，也另有「取消」），忽略的二次确认同理。回执框与
 * 忽略确认互斥——同一时刻只开一个，这样「填了半条回执又去点忽略」不会留下一个
 * 说不清属于哪次操作的回执。 */
function qzoneSuggestionMarkup(item){
  const id=String(item.suggestion_id);
  const busy=qzoneState.busy;
  const receiptOpen=qzoneState.suggestionReceiptFor===id;
  /* 两个子面板互斥：处理器的每一次切换都保证只有一个为真，这里再让回执框优先，
     万一将来有别的路径同时置上，也不会同时画出两个说不清先后的操作区。 */
  const dismissOpen=!receiptOpen&&qzoneState.suggestionConfirmFor===id;
  const receipt=qzoneState.suggestionReceiptDraft;
  const intent=typeof item.intent==='string'&&item.intent.trim()?item.intent.trim():'这条建议没有留下意图说明。';
  const agenda=typeof item.agenda_id==='string'&&item.agenda_id.trim()?item.agenda_id.trim():'未知';
  const revision=Number.isInteger(item.expected_revision)?String(item.expected_revision):'未知';
  const time=qzoneWhen(item.created_at);
  const owner=`data-qzone-suggestion="${escapeHTML(id)}"`;
  const row=`<div class="action-qzone-row">
      <button class="button small${receiptOpen?'':' primary'}" type="button" data-qzone-action="suggestion-apply-open" ${owner} ${busy?'disabled':''}>${I(receiptOpen?'chevron-up':'clipboard-check')}<span>${receiptOpen?'收起回执框':'标记已写回'}</span></button>
      <button class="button small" type="button" data-qzone-action="suggestion-dismiss" ${owner} ${busy?'disabled':''}>${I('x')}<span>忽略</span></button>
      <span class="action-qzone-meta">标记已写回要填日历回执编号；忽略不需要回执。</span>
    </div>`;
  const form=receiptOpen?`<div class="action-qzone-suggestion-form">
      <label class="action-qzone-field"><span>日历回执编号（在生活页完成写回后拿到的那个编号，必填）</span>
        <input type="text" data-qzone-receipt="${escapeHTML(id)}" maxlength="${QZONE_RECEIPT_LIMIT}" value="${escapeHTML(receipt)}" placeholder="粘贴日历回执编号" aria-label="日历回执编号" ${busy?'disabled':''}></label>
      <label class="action-qzone-field"><span>结果引用（可选，最多 ${QZONE_RESULT_REF_LIMIT} 字；留给以后核对用）</span>
        <input type="text" data-qzone-result="${escapeHTML(id)}" maxlength="${QZONE_RESULT_REF_LIMIT}" value="${escapeHTML(qzoneState.suggestionResultRefDraft)}" placeholder="可以不填" aria-label="结果引用" ${busy?'disabled':''}></label>
      <div class="action-qzone-row">
        <button class="button small primary" type="button" data-qzone-action="suggestion-apply" ${owner} ${busy||!receipt.trim()?'disabled':''}>${I('clipboard-check')}<span>${qzoneActing('suggestion',id)?'正在记录…':'确认标记已写回'}</span></button>
        <button class="button small" type="button" data-qzone-action="suggestion-apply-cancel" ${owner} ${busy?'disabled':''}>取消</button>
        <span class="action-qzone-suggestion-reason" data-qzone-receipt-hint${receipt.trim()?' hidden':''}>${I('info')}<span>要填日历回执编号才能标记已写回：写回是在生活页做的，这个编号就是那次改动的凭据。</span></span>
      </div>
    </div>`:'';
  const confirm=dismissOpen?`<div class="action-qzone-suggestion-form is-confirming">
      <p class="action-qzone-suggestion-confirm">${I('triangle-alert')}<span>忽略只是把这条建议从待确认里去掉，日程本身不会被修改，也不会替你写回。确认忽略？</span></p>
      <div class="action-qzone-row">
        <button class="button small danger" type="button" data-qzone-action="suggestion-dismiss-confirm" ${owner} ${busy?'disabled':''}>${I('x')}<span>${qzoneActing('suggestion',id)?'正在忽略…':'确认忽略'}</span></button>
        <button class="button small" type="button" data-qzone-action="suggestion-dismiss-cancel" ${owner} ${busy?'disabled':''}>取消</button>
      </div>
    </div>`:'';
  return `<article class="action-qzone-suggestion">
    <header class="action-qzone-suggestion-head">
      <strong>${I('calendar-clock')}<span>${escapeHTML(intent)}</span></strong>
      ${time?`<time>${escapeHTML(time)}</time>`:''}
    </header>
    <p class="action-qzone-suggestion-meta">
      <span>日程项 <b>${escapeHTML(agenda)}</b></span>
      <span>预期版本 <b>${escapeHTML(revision)}</b></span>
    </p>
    <p class="action-qzone-suggestion-note">${I('info')}<span>${escapeHTML(QZONE_SUGGESTION_NOTE)}</span></p>
    ${row}
    ${form}
    ${confirm}
  </article>`;
}
/* 小节本体：**只在真的有 pending 建议时才渲染**，没有就整块不出现——也不放一句
 * 「暂无」占位。它读的是 status.runtime.agenda_suggestions，所以只有后端给出了
 * 运行视图（已安装）才可能有内容；调用方仍然只在已安装时拼它，避免把「没读到」
 * 和「没有建议」画成同一个空块。 */
function qzoneSuggestionBlockMarkup(){
  const items=qzoneSuggestionList();
  if(!items.length)return '';
  return `<div class="action-qzone-block action-qzone-suggestions">
    <header class="action-qzone-block-head">
      <h3>${I('calendar-clock')}<span>待确认的日程建议</span></h3>
      <span class="action-qzone-count">${items.length} 条待处理</span>
    </header>
    <div class="action-qzone-suggestion-list">${items.map(qzoneSuggestionMarkup).join('')}</div>
  </div>`;
}
function qzoneReplyMarkup(index,gate){
  const draft=qzoneState.replyDraft;
  return `<div class="action-qzone-reply">
    <label class="action-qzone-field"><span>回复内容（最多 ${QZONE_COMMENT_LIMIT} 字，公开可见）</span>
      <textarea data-qzone-draft="reply" data-qzone-post="${index}" maxlength="${QZONE_COMMENT_LIMIT}" rows="2" placeholder="写一句回复…">${escapeHTML(draft)}</textarea></label>
    <div class="action-qzone-row">
      <span class="action-qzone-count" data-qzone-count="reply">${draft.length} / ${QZONE_COMMENT_LIMIT}</span>
      <button class="button small" type="button" data-qzone-action="reply-cancel" ${qzoneState.busy?'disabled':''}>取消</button>
      <button class="button small primary" type="button" data-qzone-action="reply-send" data-qzone-post="${index}" ${qzoneState.busy||!gate.ok||!draft.trim()?'disabled':''}>${I('send')}<span>${qzoneActing('comment',index)?'发送中…':'发送回复'}</span></button>
    </div>
  </div>`;
}
function qzonePostMarkup(item,index){
  const likeGate=qzoneGate('like');
  const commentGate=qzoneGate('comment');
  const own=item.own_post===true;
  const liked=item.liked===true;
  const likeState=typeof item.likeState==='string'?item.likeState:'';
  const commentState=typeof item.commentState==='string'?item.commentState:'';
  const likeLabel=likeState?qzoneOutcomeLabel('like',likeState):(qzoneActing('like',index)?'点赞中…':'点赞');
  const commentLabel=commentState?qzoneOutcomeLabel('comment',commentState):(qzoneActing('comment',index)?'发送中…':'回复');
  const comments=Array.isArray(item.comments)?item.comments.filter(entry=>entry&&typeof entry==='object'):[];
  const time=qzoneWhen(item.at);
  return `<article class="action-qzone-post${own?' is-own':''}">
    <header class="action-qzone-post-head">
      <strong>${escapeHTML(qzoneAuthor(item.author))}</strong>
      ${own?`<span class="action-qzone-chip is-own">我的动态</span>`:''}
      ${liked?`<span class="action-qzone-chip is-ok">已赞</span>`:''}
      ${likeState==='accepted'||likeState==='unknown'?`<span class="action-qzone-chip ${QZONE_OUTCOME_TONES[likeState]}">${qzoneOutcomeLabel('like',likeState)}</span>`:''}
      ${time?`<time>${escapeHTML(time)}</time>`:''}
    </header>
    <p class="action-qzone-excerpt">${escapeHTML(item.excerpt||'这条动态没有可显示的正文。')}</p>
    ${qzonePhotosMarkup(item.images)}
    ${comments.length?`<ul class="action-qzone-comments">${comments.slice(0,4).map(entry=>
      `<li><strong>${escapeHTML(qzoneAuthor(entry.author))}</strong><span>${escapeHTML(entry.text||'')}</span></li>`).join('')}</ul>`:''}
    <div class="action-qzone-post-actions">
      <button class="button small" type="button" data-qzone-action="like" data-qzone-post="${index}" ${qzoneState.busy||!likeGate.ok||liked||likeState?'disabled':''}>${I('heart')}<span>${escapeHTML(liked&&!likeState?'已赞':likeLabel)}</span></button>
      <button class="button small" type="button" data-qzone-action="reply" data-qzone-post="${index}" ${qzoneState.busy||!commentGate.ok||commentState?'disabled':''}>${I('message-circle')}<span>${escapeHTML(commentLabel)}</span></button>
    </div>
    ${qzoneState.replyFor===index&&!commentState?qzoneReplyMarkup(index,commentGate):''}
  </article>`;
}
function qzoneFeedBlockMarkup(feedGate,likeGate,commentGate){
  const scopeLabel=QZONE_SCOPES.find(([id])=>id===qzoneState.scope)?.[1]||'好友动态';
  const feed=qzoneFeed();
  const batch=qzoneState.scope==='friends'&&feedGate.ok?qzoneStatus()?.runtime?.auto_feed:null;
  const hints=[feedGate.ok?'':feedGate.reason,likeGate.ok?'':`点赞：${likeGate.reason}`,
    commentGate.ok?'':`回复：${commentGate.reason}`].filter(Boolean);
  return `<div class="action-qzone-block">
    <header class="action-qzone-block-head">
      <h3>${I('refresh-cw')}<span>刷空间</span></h3>
      <div class="action-qzone-scope" role="group" aria-label="刷空间范围">
        ${QZONE_SCOPES.map(([id,label])=>`<button class="button small${qzoneState.scope===id?' primary':''}" type="button" data-qzone-action="scope" data-qzone-scope="${id}" aria-pressed="${qzoneState.scope===id}" ${qzoneState.busy?'disabled':''}>${label}</button>`).join('')}
      </div>
      <button class="button small primary" type="button" data-qzone-action="scan" ${qzoneState.busy||!feedGate.ok?'disabled':''}>${I('refresh-cw')}<span>${qzoneActing('scan')?'正在刷空间…':'刷空间'}</span></button>
    </header>
    ${hints.map(text=>`<p class="action-qzone-hint">${I('info')}<span>${escapeHTML(text)}</span></p>`).join('')}
    ${batch?.at&&!feed?.automatic?`<p class="action-qzone-meta">${escapeHTML(`最近定时浏览 · ${qzoneWhen(batch.at)} · ${batch.error?'读取失败':`读取 ${batch.count} 条`}`)}</p>`:''}
    ${feed?`<p class="action-qzone-meta">${escapeHTML(`${scopeLabel} · ${feed.items.length} 条 · ${qzoneClock(feed.scannedAt)} ${feed.automatic?'定时浏览':'刷新'}`)}</p>
      ${feed.items.length?`<div class="action-qzone-feed">${feed.items.map(qzonePostMarkup).join('')}</div>`
        :'<p class="action-qzone-empty-line">这次没有读到动态。</p>'}`
      :`<p class="action-qzone-empty-line">${batch?.at?'点击「刷空间」读取最新动态。':`还没有刷过${scopeLabel}。`}</p>`}
  </div>`;
}
/* 发布前必须先定主题与场景，所以两个下拉排在正文前面：
 * 先决定「这条在讲什么、为什么现在值得发」，再写正文——顺序反了会让人写完
 * 一段话才发现主题要重挑。场景下拉只列当前主题放行的场景，随主题联动。
 *
 * 目录读不到时不画「空目录」：禁用发布，并把原因写在提示里（两个下拉都渲染成
 * 单个「目录未读取」选项，不给一个能点却没有任何选项的控件）。 */
function qzonePublishTopicMarkup(){
  const topics=qzoneTopicTopics();
  const scenes=qzoneTopicScenes(qzoneTopic());
  const disabled=qzoneState.busy?'disabled':'';
  const options=topics.length
    ? topics.map(topic=>`<option value="${escapeHTML(topic.id)}"${topic.id===qzoneState.publishTopic?' selected':''}>${escapeHTML(topic.label)}</option>`).join('')
    : '<option value="">主题目录没有读到</option>';
  const sceneOptions=scenes.length
    ? scenes.map(scene=>`<option value="${escapeHTML(scene.id)}"${scene.id===qzoneState.publishScene?' selected':''}>${escapeHTML(scene.label)}</option>`).join('')
    : '<option value="">没有可选场景</option>';
  return `<div class="action-qzone-scene">
    <label class="action-qzone-field"><span>主题（这条在讲什么，必选）</span>
      <select data-qzone-topic="publish" aria-label="说说主题" ${disabled||!topics.length?'disabled':''}>${options}</select></label>
    <label class="action-qzone-field"><span>场景（为什么现在值得发，只列该主题放行的场景）</span>
      <select data-qzone-scene="publish" aria-label="说说场景" ${disabled||!scenes.length?'disabled':''}>${sceneOptions}</select></label>
  </div>`;
}
/* 发布按钮现在要同时满足三件事：能力开关放行、目录读到、主题与场景都选好。
 * 提成一个函数是因为计数时（qzoneCounts）也要判同一份条件——两处各写一遍，
 * 迟早会出现「按钮看着能点、点下去被本地拦下」这种不一致。 */
function qzoneImageScope(){
  const scope=qzoneRoute('publish');
  if(qzoneState.imageScope!==scope){
    qzoneState.publishImages=[];qzoneState.album=null;qzoneState.albumOpen=false;
    qzoneState.albumAppendError=false;qzoneState.albumAppendErrorText='';
    destroyQzoneAlbumAutoLoader();
    qzoneState.imageScope=scope;
  }
  return scope;
}
function qzonePhotoURL(value){
  try{
    const url=new URL(value);
    return ['https:','http:'].includes(url.protocol)&&!url.username&&!url.password?url.href:'';
  }catch{return '';}
}
function qzonePhotosMarkup(images){
  if(!Array.isArray(images))return '';
  return `<div class="qzone-photos">${images.slice(0,9).map((item,index)=>{
    const url=qzonePhotoURL(item?.url);if(!url)return '';
    return `<a href="${escapeHTML(url)}" target="_blank" rel="noopener noreferrer"><img src="${escapeHTML(url)}" alt="动态配图 ${index+1}" loading="lazy" referrerpolicy="no-referrer"></a>`;
  }).join('')}</div>`;
}
async function qzoneChooseImages(files){
  if(qzoneState.busy||qzoneState.imageLoading)return;
  const scope=qzoneImageScope(),chosen=Array.from(files||[]);
  if(!chosen.length)return;
  if(chosen.length+qzoneState.publishImages.length>9){qzoneNotice('每条说说最多选择 9 张图片。',true);paintQzone();return;}
  const total=chosen.reduce((n,file)=>n+file.size,0)+qzoneState.publishImages.reduce((n,item)=>n+(item.size||0),0);
  if(total>12*1024*1024){qzoneNotice('所选本地图片合计不能超过 12 MiB，请缩小图片后再选。',true);paintQzone();return;}
  if(chosen.some(file=>!['image/png','image/jpeg','image/webp','image/gif'].includes(file.type))){
    qzoneNotice('请选择 PNG、JPEG、WebP 或 GIF 图片。',true);paintQzone();return;
  }
  qzoneState.imageLoading=true;paintQzone();
  try{
    const items=await Promise.all(chosen.map(file=>new Promise((resolve,reject)=>{
      const reader=new FileReader();
      reader.onload=()=>resolve({data_url:reader.result,name:file.name,size:file.size});
      reader.onerror=()=>reject(new Error('image_read_failed'));
      reader.readAsDataURL(file);
    })));
    if(scope===qzoneImageScope())qzoneState.publishImages.push(...items);
  }catch{qzoneNotice('图片读取失败，请重新选择。',true);}
  finally{qzoneState.imageLoading=false;paintQzone();}
}
async function qzoneLoadAlbum(cursor){
  const scope=qzoneImageScope();
  qzoneState.albumAppendError=false;
  qzoneState.albumAppendErrorText='';
  if(!cursor)qzoneAlbumAutoLoader?.reset?.();
  const result=await qzoneFetch('GET','album',cursor?{cursor}:undefined,false);
  if(scope!==qzoneImageScope())return;
  if(!result.ok){
    qzoneNotice(result.text,true);
    if(cursor){
      qzoneState.albumAppendError=true;
      qzoneState.albumAppendErrorText=result.text||'读取相册图片失败，请重试。';
    }
    return;
  }
  const data=result.data;
  if(!Array.isArray(data?.items)){
    qzoneNotice('没有读到相册图片，请重新读取。',true);
    if(cursor){
      qzoneState.albumAppendError=true;
      qzoneState.albumAppendErrorText='没有读到相册图片，请重新读取。';
    }
    return;
  }
  qzoneState.album={items:cursor?[...(qzoneState.album?.items||[]),...data.items]:data.items,next_cursor:data.next_cursor};
  qzoneState.albumOpen=true;
  qzoneState.albumAppendError=false;
  qzoneState.albumAppendErrorText='';
}
function qzoneImagePickerMarkup(){
  const disabled=qzoneState.busy||qzoneState.imageLoading;
  const pictures=qzoneState.publishImages;
  const preview=item=>/^data:image\/(png|jpeg|webp|gif);base64,[A-Za-z0-9+/=]+$/.test(item.data_url||item.thumbnail||'')
    ?item.data_url||item.thumbnail:'';
  return `<div class="qzone-image-picker">
    <div class="action-qzone-row"><label class="button small qzone-file-button">${I('image-plus')}<span>选择本地图片</span>
      <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" multiple data-qzone-images aria-label="选择说说图片" ${disabled?'disabled':''}></label>
      <button type="button" class="button small" data-qzone-action="album-open" ${disabled?'disabled':''}>从相册选择</button>
      <span class="action-qzone-meta">${qzoneState.imageLoading?'正在读取图片…':`${pictures.length} / 9 张 · 合计最多 12 MiB · 可在正文框粘贴图片 · 点击发布才上传`}</span></div>
    <div class="qzone-selected-images">${pictures.map((item,index)=>`<figure><img src="${escapeHTML(preview(item))}" alt="${escapeHTML(item.name||'说说配图')}">
      <figcaption>${escapeHTML(item.name||'相册图片')}</figcaption><button type="button" class="button small" data-qzone-action="image-remove" data-qzone-image="${index}" aria-label="移除第 ${index+1} 张图片" ${disabled?'disabled':''}>移除</button></figure>`).join('')}</div>
    ${qzoneState.albumOpen?`<section aria-label="选择相册图片"><div class="action-qzone-row"><strong>当前角色相册</strong><button type="button" class="button small" data-qzone-action="album-close" ${disabled?'disabled':''}>收起</button></div>
      <div class="qzone-album-images">${(qzoneState.album?.items||[]).map((item,index)=>`<button type="button" data-qzone-action="album-select" data-qzone-image="${index}" aria-label="选择相册图片 ${index+1}" ${disabled||pictures.some(p=>p.image_id===item.image_id)?'disabled':''}><img src="${escapeHTML(preview(item))}" alt="相册图片 ${index+1}"><span>${pictures.some(p=>p.image_id===item.image_id)?'已选择':'选择'}</span></button>`).join('')||'<p>相册里还没有图片，可先选择本地图片。</p>'}</div>
      ${window.CompanionAutoScroll
        ?(qzoneState.album?.next_cursor||qzoneState.album?.items?.length?'<div data-qzone-album-autoscroll></div>':'')
        :(qzoneState.album?.next_cursor?`<button type="button" class="button small" data-qzone-action="album-next" ${disabled?'disabled':''}>加载更多</button>`:'')}</section>`:''}
  </div>`;
}
function qzonePublishBlocked(){
  return Boolean(qzoneState.imageLoading||!qzoneGate('publish').ok||!qzoneCatalogue()||!qzoneState.publishTopic
    ||!qzoneState.publishScene);
}
function qzonePublishBlockMarkup(gate){
  qzoneImageScope();
  const draft=qzoneState.publishDraft;
  const reasons=[gate.ok?'':gate.reason,
    qzoneCatalogue()?'':'没有读到主题与场景目录，读不到时不能发布：请先点上面的「重新读取」。'].filter(Boolean);
  const blocked=qzonePublishBlocked();
  return `<div class="action-qzone-block">
    <header class="action-qzone-block-head"><h3>${I('send')}<span>发说说</span></h3>
      <span class="action-qzone-count" data-qzone-count="publish">${draft.length} / ${QZONE_PUBLISH_LIMIT}</span></header>
    ${reasons.map(text=>`<p class="action-qzone-hint">${I('info')}<span>${escapeHTML(text)}</span></p>`).join('')}
    ${qzonePublishTopicMarkup()}
    <label class="action-qzone-field"><span>以角色的口吻写一条说说</span>
      <textarea data-qzone-draft="publish" maxlength="${QZONE_PUBLISH_LIMIT}" rows="3" placeholder="今天想说点什么…" aria-label="说说正文">${escapeHTML(draft)}</textarea></label>
    ${qzoneImagePickerMarkup()}
    <div class="action-qzone-row">
      <button class="button small primary" type="button" data-qzone-action="publish" ${qzoneState.busy||blocked||(!draft.trim()&&!qzoneState.publishImages.length)?'disabled':''}>${I('send')}<span>${qzoneActing('publish')?'正在上传并确认发布…':'发布说说'}</span></button>
      <span class="action-qzone-meta">发布是公开动作：只有确认过的结果才算成功，未确认的结果不会自动重发。主题与场景按这里的选报送，并受该主题自己的开关、置信度门槛、每日上限与冷却约束。</span>
    </div>
  </div>`;
}
function qzoneDangerMarkup(){
  if(!qzoneState.confirmDisable){
    return `<div class="action-qzone-danger">
      <div class="action-qzone-row">
        <button class="button small" type="button" data-qzone-action="disable" ${qzoneState.busy?'disabled':''}>${I('power')}<span>停用</span></button>
        <span class="action-qzone-meta">停用只撤销这个对象的四项能力授权；扩展包与角色开关保留。</span>
      </div>
    </div>`;
  }
  return `<div class="action-qzone-danger is-confirming">
    <p class="action-qzone-danger-text">${I('triangle-alert')}<span>停用后这个对象不再接入空间动态，已授权的四项能力会被撤销。确认停用？</span></p>
    <div class="action-qzone-row">
      <button class="button small danger" type="button" data-qzone-action="disable-confirm" ${qzoneState.busy?'disabled':''}>确认停用</button>
      <button class="button small" type="button" data-qzone-action="disable-cancel" ${qzoneState.busy?'disabled':''}>取消</button>
    </div>
  </div>`;
}
function qzoneBody(){
  const status=qzoneStatus();
  if(!status){
    /* 还没有状态：要么在读，要么读失败。两种必须说得不一样——
       「正在读取…」停在一次失败之后是最容易骗人的界面。 */
    const failed=qzoneState.phase==='error';
    return `<div class="action-qzone-status">
        ${qzoneHeadMarkup(null)}
        ${failed?'':'<p class="action-qzone-loading" role="status">正在读取 QQ 空间的当前状态…</p>'}
        ${qzoneNoticeMarkup()}
      </div>`;
  }
  const installed=status.installed===true;
  const usable=qzoneUsable(status);
  return `${qzoneStatusMarkup(status,usable||installed)}
    ${qzoneBlockedMarkup()}
    ${qzoneNoticeMarkup()}
    ${usable?(qzoneAuthorizationComplete(status)?'':qzoneAuthorizationMarkup(status)):qzoneInstallMarkup(installed)}
    ${installed?qzoneSuggestionBlockMarkup():''}
    ${installed?qzoneConfigMarkup():''}
    ${usable?qzoneFeedBlockMarkup(qzoneGate('feed'),qzoneGate('like'),qzoneGate('comment')):''}
    ${usable?qzonePublishBlockMarkup(qzoneGate('publish')):''}
    ${usable?qzoneDangerMarkup():''}`;
}
function renderQzoneSection(){
  return `<section class="action-qzone" id="action-qzone" aria-labelledby="action-qzone-title">
    <div class="action-qzone-body" id="actionQzoneBody">${qzoneBody()}</div>
  </section>`;
}
function mountQzoneConfigEditor(){
  const host=document.getElementById('qzoneConfigWorkspace');
  if(!host||host.companionConfigEditor)return;
  const sections=window.CompanionConfigEditors?.spec?.qzone?.sections;
  const navigationLimit=Array.isArray(sections)&&sections.length?sections.length:16;
  const mount=mountConfigEditor('qzoneConfigWorkspace',['qzone'],{qzone:{navigationLimit}});
  if(mount)configEditorMounts.push(mount);else qzoneConfigUnavailable(host);
}
/* 只重画这一块：动作结果不该重建行动页的其他内容或丢失当前焦点。 */
function paintQzone(){
  const host=document.getElementById('actionQzoneBody');
  if(!host)return;
  /* QQ 空间的设置区是异步画出来的：配置分区先于它挂载，等它出现时
     已经没有代码再挂编辑器。这里补挂；重画时把已经挂好的编辑器节点
     搬回新位置，保留草稿、焦点和已读取的令牌。 */
  const previous=document.getElementById('qzoneConfigWorkspace');
  const mounted=previous?.companionConfigEditor||null;
  host.innerHTML=qzoneBody();
  const next=document.getElementById('qzoneConfigWorkspace');
  if(mounted&&next){
    next.replaceWith(previous);
  }else if(mounted){
    mounted.unmount?.();
    const index=configEditorMounts.indexOf(mounted);
    if(index>=0)configEditorMounts.splice(index,1);
  }else if(next){
    mountQzoneConfigEditor();
  }
  syncQzoneAlbumAutoLoader();
  enhanceEntityPickers(host);
  icons(host);
}
/* 挂载：面板每次重画都会走这里，所以这里不无条件重读——只有第一次、
 * 上次读失败、或上次读已超过一分钟才拉一次状态，免得来回切分区时反复请求。 */
function mountQzoneSection(){
  if(!document.getElementById('actionQzoneBody'))return;
  syncQzoneAlbumAutoLoader();
  const stale=qzoneState.phase==='ready'&&Date.now()-qzoneState.loadedAt>60000;
  if(qzoneState.phase==='idle'||qzoneState.phase==='error'||stale){
    qzoneStart('status',()=>qzoneLoadStatus({busyPaint:true}));
  }
}
/* 配置工作台还没有声明 qzone 分区时，configEditors 的容器会永远停在
 * 「正在读取设置…」——那是在撒谎（并没有在读取）。这时换成一句实话，
 * 并指回上面的状态行：那里的四个开关与节流就是当前生效的值。 */
function qzoneConfigUnavailable(host){
  if(!host?.isConnected)return;
  host.innerHTML=`<p class="config-editors-hint">${I('info')}<span>QQ 空间的开关与节流还没有接到配置工作台，暂时不能在这里修改；上面的状态行显示的是当前生效的值。</span></p>`;
  icons(host);
}
/* 字数只更新计数，不重画：重画会把光标位置丢掉。顺带把发送按钮的可用态
 * 跟着正文走，空正文不会点出一个必然失败的请求。 */
function qzoneCounts(){
  const publish=document.querySelector('#actionQzoneBody [data-qzone-draft="publish"]');
  if(publish){
    const counter=document.querySelector('#actionQzoneBody [data-qzone-count="publish"]');
    if(counter)counter.textContent=`${publish.value.length} / ${QZONE_PUBLISH_LIMIT}`;
    const button=document.querySelector('#actionQzoneBody [data-qzone-action="publish"]');
    if(button)button.disabled=qzoneState.busy||qzonePublishBlocked()||(!publish.value.trim()&&!qzoneState.publishImages.length);
  }
  const reply=document.querySelector('#actionQzoneBody [data-qzone-draft="reply"]');
  if(reply){
    const counter=document.querySelector('#actionQzoneBody [data-qzone-count="reply"]');
    if(counter)counter.textContent=`${reply.value.length} / ${QZONE_COMMENT_LIMIT}`;
    const button=document.querySelector('#actionQzoneBody [data-qzone-action="reply-send"]');
    if(button)button.disabled=qzoneState.busy||!qzoneGate('comment').ok||!reply.value.trim();
  }
}
/* 回执框的即时反馈，同样不重画（重画会把光标从输入框里挪走）：只把确认按钮的
 * 可用态和那句原因跟着输入走。空编号时按钮停着并把原因写出来——后端对空编号
 * 必然回 qzone_suggestion_receipt_required，那种请求不该发出去。 */
function qzoneSuggestionInput(){
  const field=document.querySelector('#actionQzoneBody [data-qzone-receipt]');
  if(!field)return;
  const filled=Boolean(field.value.trim());
  const button=document.querySelector('#actionQzoneBody [data-qzone-action="suggestion-apply"]');
  if(button)button.disabled=qzoneState.busy||!filled;
  const hint=document.querySelector('#actionQzoneBody [data-qzone-receipt-hint]');
  if(hint)hint.hidden=filled;
}
function qzoneClick(el){
  /* 在途期间不接第二次点击：这样 operation_key 也绝不可能被同一个动作复用。 */
  if(qzoneState.busy)return;
  const action=el.dataset.qzoneAction;
  if(action==='image-remove'){
    qzoneState.publishImages.splice(Number(el.dataset.qzoneImage),1);paintQzone();return;
  }
  if(action==='album-open'){qzoneStart('album',()=>qzoneLoadAlbum());return;}
  if(action==='album-next'){qzoneStart('album',()=>qzoneLoadAlbum(qzoneState.album?.next_cursor));return;}
  if(action==='album-close'){qzoneState.albumOpen=false;paintQzone();return;}
  if(action==='album-select'){
    const item=qzoneState.album?.items?.[Number(el.dataset.qzoneImage)];
    if(item&&!qzoneState.publishImages.some(image=>image.image_id===item.image_id)){
      if(qzoneState.publishImages.length>=9){qzoneNotice('每条说说最多选择 9 张图片。',true);paintQzone();return;}
      qzoneState.publishImages.push({...item,name:'相册图片'});
    }
    paintQzone();return;
  }
  if(action==='install'){qzoneStart('install',()=>qzoneConfigure(true));return;}
  if(action==='authorize'){qzoneStart('authorize',()=>qzoneConfigure(true));return;}
  if(action==='disable'){
    qzoneState.confirmDisable=true;
    paintQzone();
    requestAnimationFrame(()=>{
      const box=document.querySelector('#actionQzoneBody .action-qzone-danger.is-confirming');
      if(!box)return;
      const reduced=state.reduceMotion||document.documentElement?.dataset?.motion==='off'||Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
      box.scrollIntoView?.({behavior:reduced?'auto':'smooth',block:'nearest'});
      box.querySelector('[data-qzone-action="disable-cancel"], button')?.focus?.({preventScroll:true});
    });
    return;
  }
  if(action==='disable-cancel'){qzoneState.confirmDisable=false;paintQzone();return;}
  if(action==='disable-confirm'){qzoneStart('disable',()=>qzoneConfigure(false));return;}
  if(action==='refresh-status'){qzoneStart('status',()=>qzoneLoadStatus({busyPaint:true}));return;}
  if(action==='refresh-credentials'){qzoneStart('credentials',()=>qzoneRefreshCredentials());return;}
  if(action==='scope'){
    const scope=el.dataset.qzoneScope;
    if(QZONE_SCOPES.some(([id])=>id===scope)&&qzoneState.scope!==scope){
      qzoneState.scope=scope;
      qzoneState.replyFor=-1;
      qzoneState.replyDraftFor=-1;
      paintQzone();
    }
    return;
  }
  if(action==='scan'){qzoneStart('scan',()=>qzoneScan(qzoneState.scope));return;}
  if(action==='like'){
    const index=Number(el.dataset.qzonePost);
    if(Number.isInteger(index))qzoneStart({action:'like',index},()=>qzoneLike(index));
    return;
  }
  if(action==='reply'){
    const index=Number(el.dataset.qzonePost);
    if(!Number.isInteger(index))return;
    if(qzoneState.replyFor===index){qzoneState.replyFor=-1;paintQzone();return;}
    /* 换一条动态就换一个回复框：把上一条写了一半的正文带过去，
       等于让用户有机会把它发到另一条动态下面。 */
    if(qzoneState.replyDraftFor!==index){qzoneState.replyDraft='';qzoneState.replyDraftFor=index;}
    qzoneState.replyFor=index;
    paintQzone();
    requestAnimationFrame(()=>document.querySelector(`#actionQzoneBody [data-qzone-draft="reply"][data-qzone-post="${index}"]`)?.focus());
    return;
  }
  if(action==='reply-cancel'){
    qzoneState.replyFor=-1;
    paintQzone();
    return;
  }
  if(action==='reply-send'){
    const index=Number(el.dataset.qzonePost);
    if(Number.isInteger(index))qzoneStart({action:'comment',index},()=>qzoneComment(index));
    return;
  }
  if(action==='publish'){qzoneStart('publish',()=>qzonePublish());return;}
  /* 日程建议。开回执框与开忽略确认都是纯界面状态，直接重画；真正发请求的两条
     走 qzoneStart，在途期间整块按钮禁用（qzoneState.busy 参与渲染）。 */
  if(action==='suggestion-apply-open'){
    const id=el.dataset.qzoneSuggestion;
    if(!id)return;
    if(qzoneState.suggestionReceiptFor===id){qzoneState.suggestionReceiptFor='';paintQzone();return;}
    /* 换一条建议就清空输入：把上一条的回执编号带到另一条上，等于把回执记到
       别人的问题上，那是会写错账的。 */
    qzoneState.suggestionReceiptDraft='';
    qzoneState.suggestionResultRefDraft='';
    qzoneState.suggestionReceiptFor=id;
    qzoneState.suggestionConfirmFor='';
    paintQzone();
    requestAnimationFrame(()=>document.querySelector('#actionQzoneBody [data-qzone-receipt]')?.focus());
    return;
  }
  if(action==='suggestion-apply-cancel'){
    qzoneState.suggestionReceiptFor='';
    paintQzone();
    return;
  }
  if(action==='suggestion-apply'){
    const id=el.dataset.qzoneSuggestion;
    if(!id)return;
    /* 提交前以屏幕上的输入为准再同步一次状态：按钮的可用态是跟着输入框走的，
       送出去的正文也得是同一个值，免得两边各读一份、哪天读岔了。 */
    const receiptField=document.querySelector('#actionQzoneBody [data-qzone-receipt]');
    if(receiptField)qzoneState.suggestionReceiptDraft=receiptField.value;
    const refField=document.querySelector('#actionQzoneBody [data-qzone-result]');
    if(refField)qzoneState.suggestionResultRefDraft=refField.value;
    /* 按钮在空编号时就是禁用的，这里再挡一次：键盘或程序触发也不能绕过，
       空编号发出去必然被后端拒（qzone_suggestion_receipt_required）。 */
    if(!qzoneState.suggestionReceiptDraft.trim()){
      qzoneNotice(QZONE_ERRORS.qzone_suggestion_receipt_required,true);
      return;
    }
    qzoneStart({action:'suggestion',index:id},()=>qzoneResolveSuggestion(id,'applied'));
    return;
  }
  if(action==='suggestion-dismiss'){
    const id=el.dataset.qzoneSuggestion;
    if(!id)return;
    qzoneState.suggestionReceiptFor='';
    const opening=qzoneState.suggestionConfirmFor!==id;
    qzoneState.suggestionConfirmFor=opening?id:'';
    paintQzone();
    if(opening){
      requestAnimationFrame(()=>{
        const box=document.querySelector('#actionQzoneBody .action-qzone-suggestion-form.is-confirming');
        if(!box)return;
        const reduced=state.reduceMotion||document.documentElement?.dataset?.motion==='off'||Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
        box.scrollIntoView?.({behavior:reduced?'auto':'smooth',block:'nearest'});
        box.querySelector('[data-qzone-action="suggestion-dismiss-cancel"], button')?.focus?.({preventScroll:true});
      });
    }
    return;
  }
  if(action==='suggestion-dismiss-cancel'){
    qzoneState.suggestionConfirmFor='';
    paintQzone();
    return;
  }
  if(action==='suggestion-dismiss-confirm'){
    const id=el.dataset.qzoneSuggestion;
    if(id)qzoneStart({action:'suggestion',index:id},()=>qzoneResolveSuggestion(id,'dismissed'));
    return;
  }
}
function renderActionOriginal(){
  const manifestReady=Array.isArray(integrationSnapshot?.extensions);
  const statuses=actionDomains.map(item=>actionProviderStatus(item.provider));
  const connected=statuses.filter(item=>item.state==='connected').length;
  return `<div class="action-page" data-manifest-ready="${manifestReady}">
    <div id="actionCepPendingCallout" class="action-cep-callout" data-action-cep-callout role="region" aria-label="外部插件待确认提醒" hidden></div>
    ${renderQzoneSection()}
    <section id="cepAuthorizationWorkspace" aria-label="外部插件授权"></section>
    <section class="action-capabilities" aria-labelledby="action-capabilities-title">
      <header class="action-capabilities-heading">
        <div><p class="action-kicker action-kicker-light">行动能力</p><h2 id="action-capabilities-title">其他行动能力</h2></div>
        <span class="action-capabilities-count" role="status" aria-live="polite">${manifestReady?`${connected} / ${actionDomains.length} 已接入`:'正在读取状态'}</span>
      </header>
      <div class="action-capability-list">
        ${actionDomains.map((item,index)=>{
          const status=statuses[index];
          return `<article class="action-capability-row action-domain--${item.id}" id="action-config-${item.id}" data-state="${escapeHTML(status.state)}" aria-labelledby="action-title-${item.id}">
            <span class="action-capability-icon" aria-hidden="true">${I(item.icon)}</span>
            <h3 id="action-title-${item.id}">${item.title}</h3>
            <span class="action-capability-status action-status--${escapeHTML(status.state)}" title="${escapeHTML(status.label)}"><i aria-hidden="true"></i>${escapeHTML(status.label)}</span>
            <div class="action-capability-actions">
              <button class="button small action-provider-button" type="button" data-product-provider="${item.provider}" aria-label="查看${item.title}拓展详情">${I('blocks')}<span>拓展详情</span></button>
              ${item.destination!=='action'?`<button class="button small primary action-settings-button" type="button" data-manage-jump="${item.destination}">${I(item.destinationIcon)}<span>${item.destinationLabel}</span>${I('arrow-right')}</button>`:''}
            </div>
          </article>`;
        }).join('')}
      </div>
      <div class="cep-slot-host" data-cep-slot="action.capabilities" hidden></div>
    </section>
  </div>`;
}
function outputProviderLine(id,label){
  const provider=integrationProvider(id)||product.capability?.(id);
  const status=provider?.integration_state?product.statusLabel(provider.integration_state):'未读取';
  return `<div class="output-provider-line"><span class="output-provider-dot${provider?.integration_state==='connected'?' is-ready':''}" aria-hidden="true"></span><span>${escapeHTML(label||provider?.label||id)}</span><span class="output-status-chip${provider?.integration_state==='connected'?' is-ready':''}">${escapeHTML(status)}</span></div>`;
}
function renderOutputCapabilitiesPanel(){
  return `<section class="output-capabilities-panel" aria-label="模型路线">
    <section class="output-model-routing">
      <header class="output-panel-heading"><h2>模型路线</h2><button type="button" class="output-inline-link" data-go="manage" data-manage="models">模型与优先级 ${I('arrow-up-right')}</button></header>
      <div data-output-native-selector></div>
      <div class="output-native-notice" data-output-native-notice role="status" hidden></div>
    </section>
    <div id="outputNaiWorkspace"></div>
    <div id="outputBackendWorkspace"></div>
    <section class="output-derived-card output-prompt-capture" id="outputPromptCaptureWorkspace" aria-label="完整提示词对照"></section>
    <div class="output-capability-columns">
      <div id="outputLocalWorkspace"></div>
      <section class="output-capability-card output-prompt-card"><header><h2>画面风格与提示词</h2><button type="button" class="output-icon-button" data-output-native-action="refresh-preferences" aria-label="重新读取提示词配置" title="重新读取提示词配置">${I('refresh-cw')}</button></header><div id="outputPromptHost"></div></section>
    </div>
    <section class="output-derived-card output-scene-presets"><header><h2>场景预设</h2><button type="button" class="output-inline-link" data-output-native-action="manage-scenes">管理 ${I('arrow-up-right')}</button></header>
      <div class="output-scene-preset-list" id="outputScenePresetList" aria-live="polite"><span>正在读取场景预设…</span></div>
      <div class="output-scene-preset-editor" id="outputScenePresetEditor" hidden></div>
    </section>
    <div class="output-native-notice" data-output-native-notice role="status" hidden></div>
    <section class="output-derived-card"><header><h2>派生图片能力与观测</h2></header>
      <div class="output-derived-grid"><button type="button" data-output-open="materials"><small>每日穿搭</small><strong>参考图与衣柜设置</strong>${I('arrow-up-right')}</button><button type="button" data-output-open="creation"><small>作品与创作</small><strong>Content 作品库</strong>${I('arrow-up-right')}</button><button type="button" data-output-native-action="jump-observability"><small>生图观测</small><strong>查看最近调用</strong>${I('arrow-up-right')}</button></div>
    </section>
    <section class="output-derived-card output-observation-card" id="outputObservationSection"><header><h2>生图观测</h2><button type="button" class="output-icon-button" aria-label="刷新生图观测" title="刷新" data-output-native-action="observability">${I('refresh-cw')}</button></header>
      <div id="outputObservationWorkspace" role="status" aria-live="polite"><span>正在读取最近调用…</span></div>
    </section>
  </section>`;
}

function renderOutputOriginal(){
  const configTab=(id,label,icon,index,extra='')=>`<button type="button" role="tab" id="output-tab-${id}" aria-controls="output-panel-${id}" aria-selected="${index===0?'true':'false'}" tabindex="${index===0?'0':'-1'}" class="output-config-tab${extra}" data-output-tab="${id}">${I(icon)}<strong>${label}</strong></button>`;
  return `<div class="output-page" data-output-tab-active="visual" data-output-preview-active="image">
    <div class="output-config-tabs" role="tablist" aria-label="产出配置分区">
      ${configTab('visual','生图与审核','image',0)}
      ${configTab('capabilities','模型路线','route',1)}
      ${configTab('gallery','产出图库','images',2)}
      ${configTab('materials','参考素材','images',3)}
      ${configTab('creation','创作与作品','notebook-pen',4)}
    </div>
    <div class="output-overview">
      <section class="output-showcase output-hero-strip" aria-label="最近产出概览">
        <button type="button" class="output-hero-thumb" data-output-preview-open data-output-native-action="preview-open" aria-label="点击放大查看最近产出原图" title="点击查看高清原图" disabled>
          <figure class="output-image-frame">
            <img data-output-preview-image alt="最近生成的图片" width="72" height="72" loading="lazy" decoding="async" hidden>
            <figcaption class="output-image-status" role="status">${I('image')}<span>暂无产出</span></figcaption>
          </figure>
        </button>
        <div class="output-hero-body">
          <div class="output-hero-headline">
            <span class="output-preview-badge">最近产出</span>
            <h2>图像生成与审核</h2>
            <div class="output-hero-provider">${outputProviderLine('image','图像生成')}</div>
          </div>
          <div class="output-hero-meta">
            <span class="output-hero-story">
              ${I('notebook-pen')}
              <span data-output-content-preview>正在读取作品状态…</span>
              <span class="output-hero-sep" aria-hidden="true">·</span>
              <span data-output-content-preview-count>—</span>
              <span class="output-hero-sep" aria-hidden="true">·</span>
              <span data-output-content-preview-updated>—</span>
            </span>
          </div>
        </div>
        <div class="output-hero-actions">
          <button type="button" class="output-preview-action" data-output-open="gallery">产出图库 ${I('arrow-up-right')}</button>
          <button type="button" class="output-preview-action" data-output-open="creation">创作与作品 ${I('arrow-up-right')}</button>
        </div>
      </section>

      <section class="output-config" id="output-config" aria-label="产出配置">
        <div class="output-config-panels">
          <section class="output-config-panel" id="output-panel-visual" role="tabpanel" aria-labelledby="output-tab-visual" tabindex="0" data-output-panel>
            <section class="output-trigger-card">
              <header class="output-panel-heading"><h2>生图触发与权限</h2><span class="output-card-scope">按角色生效</span></header>
              <div id="outputTriggerPreferences"><div id="imageOutputWorkspace" class="output-workbench-block" data-output-config aria-label="生图触发与提示词设置">${consoleLoading('正在读取生图偏好…')}</div></div>
            </section>
            <div class="output-workbench-block" id="imageControlWorkspace" data-output-config aria-label="生图额度与审核配置">${consoleLoading('正在读取生图额度与审核设置…')}</div>
          </section>
          <section class="output-config-panel" id="output-panel-gallery" role="tabpanel" aria-labelledby="output-tab-gallery" tabindex="0" data-output-panel hidden>
            <section class="output-gallery-panel" aria-labelledby="output-gallery-heading">
              <header class="output-panel-heading output-gallery-heading"><div><h2 id="output-gallery-heading">产出图库</h2><p>当前角色已经生成并保存的图片。可多选导出；删除只从图库移除，不删除原始来源记录。</p></div><button type="button" class="button small output-gallery-refresh" data-output-native-action="album-refresh">刷新图库</button></header>
              <div id="outputAlbumWorkspace" class="output-album-workspace" role="status" aria-live="polite"></div>
            </section>
            <div id="outputAlbumLightbox" class="output-album-lightbox" role="dialog" aria-modal="true" aria-label="产出图片预览" hidden></div>
          </section>
          <section class="output-config-panel" id="output-panel-materials" role="tabpanel" aria-labelledby="output-tab-materials" tabindex="0" data-output-panel hidden>
            <div id="materialControlWorkspace" class="output-workbench-block output-material-settings" data-output-config aria-label="参考图与衣柜配置">${consoleLoading('正在读取参考图与衣柜设置…')}</div>
            <div id="imageMaterialsWorkspace" class="image-materials-workspace" aria-label="参考素材与衣柜工作区"></div>
          </section>
          <section class="output-config-panel" id="output-panel-creation" role="tabpanel" aria-labelledby="output-tab-creation" tabindex="0" data-output-panel hidden>
            <div class="output-creation-grid">
              <article class="output-content-library output-content-ribbon" aria-label="角色作品库概览">
                <div class="output-content-ribbon-brand">
                  <div class="output-content-ribbon-title">
                    ${I('book-open')}
                    <h2>角色作品库</h2>
                  </div>
                  <div class="output-content-status">${outputProviderLine('content','作品库状态')}${contentAssembleButton()}</div>
                </div>
                <div class="output-content-stats output-content-kpis">
                  <div class="output-content-kpi"><strong data-output-content-stat="works">—</strong><span>已收录作品</span></div>
                  <div class="output-content-kpi" data-output-content-kpi="candidates"><strong data-output-content-stat="candidates">—</strong><span>待审阅新稿</span></div>
                  <div class="output-content-kpi is-date"><strong data-output-content-stat="updated">—</strong><span>最近落笔</span></div>
                </div>
                <div class="output-content-ribbon-actions">
                  <button type="button" class="output-inline-link" data-go="manage" data-manage="models">模型与连接 ${I('arrow-up-right')}</button>
                </div>
              </article>
              <article class="output-authoring-card output-workbench-block" data-output-authoring-card>
                <header class="output-authoring-head">
                  <div class="output-authoring-titlewrap">
                    <h2>原生创作</h2>
                    <span class="output-status-chip">按角色生效 · 私聊</span>
                    <p class="output-authoring-summary" data-output-authoring-summary hidden></p>
                  </div>
                  <button type="button" class="output-authoring-toggle" data-output-native-action="authoring-toggle" aria-expanded="true" aria-controls="outputAuthoringBody">
                    <span>收起设置</span>${I('chevron-up')}
                  </button>
                </header>
                <div id="outputAuthoringBody" class="output-authoring-body" data-output-authoring-body>
                  <div id="contentAuthoringWorkspace" data-output-config aria-label="原生创作与方向">${consoleLoading('正在读取原生创作设置…')}</div>
                </div>
              </article>
            </div>
            <section class="output-works" aria-labelledby="output-works-title">
              <header class="output-works-head">
                <div class="output-works-titlegroup">
                  <h2 id="output-works-title">作品书架</h2>
                  <span class="output-works-total" data-output-works-total>0</span>
                </div>
                <div class="output-works-controls">
                  <div class="output-works-search" role="search">
                    ${I('search')}
                    <input type="search" data-output-works-search placeholder="搜索篇名或体裁…" aria-label="搜索篇名或体裁">
                    <button type="button" class="output-works-search-clear" data-output-native-action="works-search-clear" aria-label="清除搜索" hidden>${I('x')}</button>
                  </div>
                  <select class="output-works-sort" data-output-works-sort aria-label="排序方式">
                    <option value="recent">最近落笔</option>
                    <option value="oldest">最早落笔</option>
                    <option value="title">按篇名排序</option>
                  </select>
                  <div class="output-works-view-toggle" role="group" aria-label="切换书架视图">
                    <button type="button" class="output-works-view-btn is-active" data-output-native-action="works-view" data-works-view="grid" aria-pressed="true" title="书架视图">${I('layout-grid')}<span>书架</span></button>
                    <button type="button" class="output-works-view-btn" data-output-native-action="works-view" data-works-view="list" aria-pressed="false" title="目录视图">${I('list')}<span>目录</span></button>
                  </div>
                  <button type="button" class="button small output-works-refresh" data-output-native-action="works-refresh">${I('refresh-cw')}<span>刷新作品</span></button>
                </div>
              </header>
              <div class="output-works-filters" data-output-works-filters hidden></div>
              <div data-output-works-list>正在读取作品…</div>
              <dialog class="output-work-dialog" aria-label="作品正文" data-output-work-dialog data-reader-font="sans">
                <header class="output-work-dialog-head">
                  <div class="output-work-dialog-titlewrap">
                    <h2 data-output-work-title></h2>
                    <div class="output-work-dialog-submeta" data-output-work-submeta></div>
                  </div>
                  <div class="output-work-dialog-tools">
                    <button type="button" class="output-reader-tool" data-output-native-action="work-font-toggle" aria-pressed="false" title="切换书卷宋体（衬线）与清晰无衬线排版">${I('type')}<span>衬线</span></button>
                    <button type="button" class="output-reader-tool" data-output-native-action="work-copy" title="复制整篇作品标题与正文到剪贴板">${I('copy')}<span>复制全文</span></button>
                    <button type="button" class="output-reader-tool" data-output-native-action="work-export" title="将当前版本导出为 Markdown 文稿保存">${I('download')}<span>导出 .md</span></button>
                    <button type="button" class="output-reader-close" data-output-native-action="work-close" aria-label="合上作品阅读窗" title="关闭阅读窗 (Esc)">${I('x')}</button>
                  </div>
                </header>
                <div class="output-work-actions" data-output-work-actions></div>
                <div class="output-work-scroll" data-output-work-scroll>
                  <div class="output-work-cover-hero" data-output-work-cover hidden></div>
                  <nav class="output-work-toc" data-output-work-toc aria-label="章节目录" hidden></nav>
                  <article class="output-work-text" data-output-work-text></article>
                </div>
                <footer class="output-work-dialog-foot" data-output-work-foot>
                  <button type="button" class="output-reader-nav" data-output-native-action="work-prev" disabled>${I('chevron-left')}<span>上一篇</span></button>
                  <div class="output-reader-progress" data-output-work-progress></div>
                  <button type="button" class="output-reader-nav" data-output-native-action="work-next" disabled><span>下一篇</span>${I('chevron-right')}</button>
                </footer>
              </dialog>
            </section>
          </section>
          <section class="output-config-panel" id="output-panel-capabilities" role="tabpanel" aria-labelledby="output-tab-capabilities" tabindex="0" data-output-panel hidden>${renderOutputCapabilitiesPanel()}</section>
        </div>
      </section>
    </div>
    <div id="outputVisualSaveDock" class="output-floating-dock" data-sticky-action-bar role="region" aria-label="未保存修改" hidden></div>
  </div>`;
}

function mountOutputPreviewImage(){
  const frame=$('.output-image-frame');
  if(!frame)return;
  const image=$('[data-output-preview-image]',frame);
  const status=$('.output-image-status',frame);
  const settle=ready=>{
    if(image)image.hidden=!ready;
    status.hidden=ready;
    frame.dataset.imageState=ready?'ready':'unavailable';
  };
  if(!image){settle(false);return;}
  image.addEventListener('load',()=>settle(true),{once:true});
  image.addEventListener('error',()=>settle(false),{once:true});
  if(image.hasAttribute('src')&&image.complete)settle(image.naturalWidth>0);
}

function activateOutputPreview(id,{focus=false}={}){
  const tabs=$$('[data-output-mode]');
  const target=tabs.find(tab=>tab.dataset.outputMode===id);
  const panel=document.getElementById('output-preview-'+id);
  if(!target||!panel)return;
  const entering=panel.hidden;
  tabs.forEach(tab=>{const active=tab===target;tab.setAttribute('aria-selected',String(active));tab.tabIndex=active?0:-1;});
  $$('[data-output-view]').forEach(view=>{const active=view===panel;view.hidden=!active;});
  const page=$('.output-page');
  if(page)page.dataset.outputPreviewActive=id;
  if(focus)target.focus();
  window.CompanionPageMotion?.reveal(panel,{enabled:entering});
}

function activateOutputTab(id,{focus=false,scroll=false}={}){
  const tabs=$$('[data-output-tab]');
  const target=tabs.find(tab=>tab.dataset.outputTab===id);
  const panel=document.getElementById('output-panel-'+id);
  if(!target||!panel)return;
  const entering=panel.hidden;
  outputTabId=id;
  tabs.forEach(tab=>{const active=tab===target;tab.setAttribute('aria-selected',String(active));tab.tabIndex=active?0:-1;});
  $$('[data-output-panel]').forEach(view=>{const active=view===panel;view.hidden=!active;});
  const page=$('.output-page');
  if(page){
    page.dataset.outputTabActive=id;
    const preferences=page.querySelector('#imageOutputWorkspace');
    const destination=page.querySelector(id==='capabilities'?'#outputPromptHost':'#outputTriggerPreferences');
    if(preferences&&destination)destination.append(preferences);
    page.querySelector('.output-showcase').hidden=id!=='visual';
    page.querySelector('.output-config-tabs').hidden=false;
  }
  if(id==='creation')window.CompanionOutputPage?.showWorks?.();
  else window.CompanionOutputPage?.hideWorks?.();
  if(focus)target.focus();
  if(scroll){
    const reduced=state.reduceMotion||window.matchMedia('(prefers-reduced-motion: reduce)').matches
      ||['low','off'].includes(document.documentElement.dataset.motion);
    document.getElementById('output-config')?.scrollIntoView({behavior:reduced?'instant':'smooth',block:'start'});
  }
  window.CompanionPageMotion?.reveal(panel,{enabled:entering});
}
function activateExpressionModule(id,{focus=false}={}){
  /* 旧的「节奏时机」链接仍可打开，但它归入文字页的分段设置，
     页面不再为同一组分段控件保留第二个入口。 */
  if(id==='expression-timing')id='expression-text';
  const tabs=$$('[role="tab"][data-expression-module]');
  const target=tabs.find(tab=>tab.dataset.expressionModule===id);
  const panel=document.getElementById(`expression-panel-${id}`);
  if(!target||!panel)return false;
  const entering=panel.hidden;
  expressionModule=id;
  if(id==='expression-text'&&!['segment','style','cleanup'].includes(replyPane))replyPane='';
  if(id==='expression-voice')replyPane='voice';
  if(id==='expression-platform'&&!['components','checks'].includes(replyPane))replyPane='';
  if(id==='expression-reaction'||id==='expression-group')replyPane='';
  tabs.forEach(tab=>{
    const active=tab===target;
    tab.setAttribute('aria-selected',String(active));
    tab.tabIndex=active?0:-1;
  });
  $$('[data-expression-panel]').forEach(view=>{view.hidden=view!==panel;});
  const moduleMeta={
    'expression-text':'文字风格与分段',
    'expression-voice':'语音朗读',
    'expression-reaction':'表情配图',
    'expression-platform':'平台动作',
    'expression-group':'群聊表达',
  }[id];
  if(moduleMeta){
    const heading=document.querySelector('.expression-page-heading');
    if(heading){
      const title=heading.querySelector('h1');
      if(title)title.textContent=moduleMeta;
    }
  }
  syncExpressionReplyWorkspace(id);
  updateRoleContext();
  if(typeof target.scrollIntoView==='function'){
    const tablist=target.closest?.('[role="tablist"]');
    if(!tablist||tablist.scrollWidth>tablist.clientWidth+1){
      const reduced=state.reduceMotion
        ||Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches)
        ||['low','off'].includes(document.documentElement?.dataset?.motion);
      target.scrollIntoView({behavior:reduced?'instant':'smooth',inline:'center',block:'nearest'});
    }
  }
  if(focus)target.focus();
  window.CompanionPageMotion?.reveal(panel,{enabled:entering});
  return true;
}
function syncExpressionReplyWorkspace(id=expressionModule){
  const reply=$('#replyWorkspace');
  const textHost=$('#expressionReplyHost');
  const voiceHost=$('#expressionVoiceReplyHost');
  const platformHost=$('#expressionPlatformReplyHost');
  if(!reply||!textHost||!voiceHost||!platformHost)return;
  if(id==='expression-timing')id='expression-text';
  if(id==='expression-voice')voiceHost.append(reply);
  else if(id==='expression-platform')platformHost.append(reply);
  else textHost.append(reply);
  const liveModule=['expression-text','expression-voice','expression-platform'].includes(id);
  reply.hidden=!liveModule;
  reply.dataset.expressionModule=id;
  reply.classList.toggle('expression-voice-focus',id==='expression-voice');
  reply.classList.toggle('expression-text-focus',id==='expression-text');
  reply.classList.toggle('expression-platform-focus',id==='expression-platform');
  window.CompanionReplyPage?.setExpressionModule?.(id);
  if(id==='expression-voice')window.CompanionReplyPage?.selectSection?.('voice',{scroll:false});
  else if(id==='expression-platform')window.CompanionReplyPage?.selectSection?.(
    ['components','checks'].includes(replyPane)?replyPane:'components',{scroll:false});
  else if(id==='expression-text')window.CompanionReplyPage?.selectSection?.(
    ['segment','style','cleanup'].includes(replyPane)?replyPane:'segment',{scroll:false});
}
function replySectionJump(label,section,icon='settings-2'){
  return `<button class="expression-route-button" type="button" data-reply-section="${section}">${I(icon)}<span>${label}</span>${I('arrow-right')}</button>`;
}
function expressionLifeJump(label,tab,icon='arrow-up-right'){
  return `<button class="expression-route-button" type="button" data-expression-life-tab="${tab}">${I(icon)}<span>${label}</span>${I('arrow-right')}</button>`;
}
function expressionPerceptionJump(label,tab='recall',icon='message-square-quote'){
  return `<button class="expression-route-button" type="button" data-perception-config="${tab}">${I(icon)}<span>${label}</span>${I('arrow-right')}</button>`;
}
function renderExpressionOriginal(){
  const modules=[
    ['expression-text','message-square-more','文字风格与分段'],
    ['expression-voice','volume-2','语音朗读'],
    ['expression-reaction','smile','表情配图'],
    ['expression-platform','send','平台动作'],
    ['expression-group','speech','群聊表达'],
  ];
  const moduleMeta={
    'expression-text':'文字风格与分段',
    'expression-voice':'语音朗读',
    'expression-reaction':'表情配图',
    'expression-platform':'平台动作',
    'expression-group':'群聊表达',
  };
  const sections=[
    ['分段回复','',`<div class="expression-text-workspace"><div id="expressionReplyHost">${renderReply()}</div></div>`,'expression-text'],
    ['语音朗读','',`<div class="expression-voice-workspace"><div id="expressionVoiceReplyHost"></div><div id="voiceReplyPolicyWorkspace"></div></div>`,'expression-voice'],
    ['表情配图','',`<div class="expression-reaction-workspace">${configEditors('reactionConfigWorkspace',['reaction'],'表情检索')}
        <div id="semanticExpressionWorkspace" class="expression-semantic-workspace">${consoleLoading('正在读取表情素材…')}</div></div>`,'expression-reaction'],
    ['平台动作','',`<div class="expression-platform-workspace"><div id="expressionPlatformReplyHost"></div>
        ${expressionPerceptionJump('管理撤回原文转写（感知页）')}
        <div id="pokePolicyWorkspace"></div>
        ${settingsJump('管理主动联系中的平台动作','contact')}
        ${expressionLifeJump('QQ 自定义短状态','state','activity')}</div>`,'expression-platform'],
    ['群聊表达','',`<div class="expression-group-workspace">${configEditors('groupDenoiseWorkspace',['group_participation'],'群聊表达去噪')}</div>`,'expression-group'],
  ];
  if(!sections.some(section=>section[3]===expressionModule))expressionModule='expression-text';
  const pageTitle=moduleMeta[expressionModule]||moduleMeta['expression-text'];
  return `<div class="expression-page">
    <header class="expression-page-heading"><h1>${pageTitle}</h1></header>
    <nav class="expression-module-nav" role="tablist" aria-label="表达分区">
      ${modules.map(([id,icon,title])=>`<button type="button" role="tab" id="expression-tab-${id}"
        aria-controls="expression-panel-${id}" aria-selected="${id===expressionModule}" tabindex="${id===expressionModule?0:-1}"
        data-expression-module="${id}">${I(icon)}<span>${title}</span></button>`).join('')}
    </nav>
    <div class="console expression-module-panels">
      ${sections.map(([title,summary,body,id])=>`<div class="expression-module-panel" id="expression-panel-${id}"
        role="tabpanel" aria-labelledby="expression-tab-${id}" tabindex="0" data-expression-panel="${id}"${id===expressionModule?'':' hidden'}>
        ${consoleSection([title,summary,body,id])}
      </div>`).join('')}
    </div>
  </div>`;
}
const SELF_PROFILE_SECTIONS=[
  ['identity','user-round','身份',['name','species','birthday','age','gender','occupation','identity','key_lore','character_extra']],
  ['appearance','scan-face','外貌',['appearance_points','hair','eyes','clothing','image_identity_hint','appearance']],
  ['personality','sparkles','性格',['personality','daily_habits']],
  ['voice','audio-lines','口吻',['first_person','speech_style','emotional_style','social_distance','reaction_patterns','voice_examples','signature_phrases','persona_inner_voice_prompt']],
  ['motivations','compass','动机',['motivations','core_values','desire','hobbies']],
  ['boundaries','shield-check','边界',['boundaries','taboos']],
  ['world','globe-2','世界',['worldview_adaptation','worldview_custom_note','world_name','era','tone','rules','scenes','network','world_extra','world']],
  ['expression_learning','message-square-more','表达学习范围',['main_companion_subject','expression_private_source_mode','expression_private_source_subject_ids','expression_private_application_mode','expression_private_application_subject_ids']],
];
/* 档案章节的页眉说明：章节切换时由 selectSelfProfileSection 就地更新。 */
const SELF_CHAPTER_COPY={
  identity:['第 01 章','基础身份','姓名、种族、生日、年龄感、职业与关键经历。本页档案仅按角色供后台任务（日程、日记、主动规划、复盘与出图）使用，主对话只读取生日用于日期感知，绝不会与 AstrBot「人格设定」重复注入；填好后也可在页底一键整理为 AstrBot 人格文本复制使用。'],
  appearance:['第 02 章','外貌与识别','发型、瞳色、服饰与能稳定辨认角色的识别点；图像识别线索用于头像、截图和水印。'],
  personality:['第 03 章','性格与习惯','性格描述、日常习惯与稳定反应；写得越具体，角色在陌生场景里越不容易走样。'],
  voice:['第 04 章','表达口吻','自称、说话方式、情绪表达、口吻示例与日记/梦境专用的内心独白声线；内心声线只影响日记与复盘，不改动聊天缓存。'],
  motivations:['第 05 章','内在动机','重视的事、核心欲望、长期目标与爱好；用来解释角色为什么做选择。'],
  boundaries:['第 06 章','互动边界','互动边界与禁忌。它们优先于习惯和表达偏好，不被群聊里的临时要求覆盖。'],
  world:['第 07 章','世界与场景','世界观时代适配与所在世界、时代、基调、场景；让古风或奇幻角色在日程、天气与日记里保持沉浸不串戏。'],
  expression_learning:['第 08 章','表达学习范围','限定从哪些私聊或群聊对象学习表达；只影响表达样本，不改变身份、关系和授权。'],
};
function selfChapterIntroMarkup(section){
  const [kicker,title,detail]=SELF_CHAPTER_COPY[section]||SELF_CHAPTER_COPY.identity;
  return `<p class="self-chapter-kicker">${kicker}</p><div class="self-chapter-copy"><h3>${title}</h3><p>${detail}</p></div>`;
}
function selectSelfProfileSection(section){
  selfProfileSection=section;
  roleProfileConfigMount?.selectSection?.(section);
  const intro=document.getElementById('selfChapterIntro');
  if(intro)intro.innerHTML=selfChapterIntroMarkup(section);
  document.querySelectorAll('.section-chips [data-self-focus]').forEach(button=>{
    const active=button.dataset.selfFocus===section;
    button.classList.toggle('is-active',active);
    if(active)button.setAttribute('aria-current','location');else button.removeAttribute('aria-current');
  });
}
/* 自我页：紧凑角色卡（完成度环 + 速览贴纸）→ 四个工作区 → 档案章节词条条 +
   人格整理补充输入。容器 id 与挂载链保持不变（roleProfileConfigWorkspace 等），
   视觉与交互规范见 docs/page-designs/self-page-20261007/。 */
function renderGovernanceOriginal(){
  const role=product.role();
  const connection=product.connection();
  const roleValue=role?product.roleLabel(role):'';
  const roleLabel=roleValue|| (connection.state==='checking'?'正在识别角色':'尚未读取角色');
  const connectionLabel=(connection.label||'连接状态未知').replace(/^小屋\s*·\s*/,'');
  const emblem=roleValue?escapeHTML(Array.from(roleValue)[0]||''):I('user-round');
  const profileDraft=roleProfileConfigMount?.state?.instances?.find(instance=>instance.group==='role_profile')?.state?.draft;
  const avatarDataUrl=typeof profileDraft?.avatar_data_url==='string'?profileDraft.avatar_data_url:'';
  const canonNav=SELF_PROFILE_SECTIONS.map(([id,,label,fields],index)=>`<button type="button" class="section-chip${selfProfileSection===id?' is-active':''}" id="self-chapter-tab-${id}" aria-controls="self-chapter-panel-${id}"${selfProfileSection===id?' aria-current="location"':''} data-self-focus="${id}" data-profile-field="${id}" data-profile-fields='${escapeHTML(JSON.stringify(fields))}' data-profile-label="${label}" data-complete="false" aria-label="${label}，待补充，打开对应设定"><span class="section-chip-no">${String(index+1).padStart(2,'0')}</span>${label}<i class="section-chip-dot" aria-hidden="true"></i></button>`).join('');
  const relationshipEditor=`<section id="relationshipProfileConfigWorkspace" class="self-relationship-workspace" aria-label="核心用户关系资料"></section>`;
  const tabs=[
    ['profile','user-round-pen','角色档案'],
    ['relationship','heart-handshake','相处资料'],
    ['questionnaire','notebook-pen','人格处理'],
    ['knowledge','book-open-text','世界知识']];
  const liveLabel=role?'已识别当前角色':connectionLabel;
  /* 自我页直接切换角色：不必退回小屋首页的舞台选择器。只在目录里真有多个
     角色时出现；选中后走产品层同一个 chooseRole，工作区会随之重新绑定。 */
  const selfRoleChoices=typeof product.roleChoices==='function'?product.roleChoices():[];
  const selfRoleSwitch=selfRoleChoices.length>1
    ?`<label class="self-role-switch"><span>切换角色</span><select data-self-role aria-label="切换当前角色">${selfRoleChoices.map((item,index)=>`<option value="${escapeHTML(product.roleChoiceKey(item))}"${item.role.role_id===(role?role.role_id:'')&&item.target.bot_id===product.roleTarget()?.bot_id?' selected':''}>${escapeHTML(product.roleLabel(item.role,index)+' · '+product.accountLabel(item.target))}</option>`).join('')}</select></label>`
    :'';
  return `<div class="self-page${selfPane==='questionnaire'?' is-questionnaire-focus':''}">
    <section class="journal-cover" aria-label="当前角色">
      <div class="portrait${avatarDataUrl?' has-avatar':''}" data-profile-portrait>
        <img data-profile-avatar alt="" src="${escapeHTML(avatarDataUrl)}"${avatarDataUrl?'':' hidden'}>
        <span data-profile-emblem data-profile-fallback="${escapeHTML(roleValue?Array.from(roleValue)[0]||'':'设')}" aria-hidden="true"${avatarDataUrl?' hidden':''}>${emblem}</span>
        <label class="portrait-upload" title="上传或更换角色头像">
          <input id="profile-avatar-input" type="file" data-profile-avatar-file accept="image/png,image/jpeg,image/webp" aria-label="上传或更换角色头像">
          ${I('image-plus')}
        </label>
        <button type="button" class="portrait-remove" data-profile-avatar-remove aria-label="移除角色头像" title="移除头像"${avatarDataUrl?'':' hidden'}>${I('x')}</button>
      </div>
      <div class="journal-id">
        <div class="journal-name-row"><h2 data-profile-name data-profile-fallback="${escapeHTML(roleLabel)}">${escapeHTML(roleLabel)}</h2>
          <span class="live" data-state="${escapeHTML(connection.state||'unknown')}"><i aria-hidden="true"></i><span data-profile-status>${escapeHTML(liveLabel)}</span></span></div>
        ${selfRoleSwitch}
        <div class="journal-avatar-action"><label class="profile-avatar-upload" for="profile-avatar-input" data-profile-avatar-label>${avatarDataUrl?'更换头像':'上传头像'}</label></div>
        <div class="stickers" aria-label="角色速览">
          ${[['identity','身份'],['appearance','识别点'],['personality','性格'],['voice','口吻'],['world','所在世界']].map(([id,label])=>`<button type="button" class="sticker" data-self-focus="${id}"><b>${label}</b><span data-profile-signal="${id}">正在读取…</span></button>`).join('')}
        </div>
      </div>
      <div class="journal-side" data-profile-progress role="progressbar" aria-label="已有角色档案资料项" aria-valuemin="0" aria-valuemax="1" aria-valuenow="0">
        <span class="ring" aria-hidden="true"><svg viewBox="0 0 36 36"><circle cx="18" cy="18" r="15.5" fill="none" stroke="var(--t-line-firm)" stroke-width="3.5"/><circle data-profile-fill cx="18" cy="18" r="15.5" fill="none" stroke="var(--t-accent)" stroke-width="3.5" stroke-linecap="round" stroke-dasharray="0 97.39"/></svg></span>
        <span class="ring-num"><b data-profile-count>— / —</b><small> 项资料</small></span>
      </div>
    </section>
    <nav class="deck-tabs" role="tablist" aria-label="自我设定分区">${tabs.map(([id,icon,label])=>`<button type="button" role="tab" id="self-tab-${id}" aria-controls="self-panel-${id}" aria-selected="${selfPane===id}" tabindex="${selfPane===id?'0':'-1'}" data-self-pane="${id}" class="deck-tab${selfPane===id?' is-active':''}"><span class="deck-tab-icon">${I(icon)}</span><span class="deck-tab-copy"><strong>${label}</strong></span></button>`).join('')}</nav>
    <div class="deck-panels">
      <section class="deck-panel self-workspace-panel" id="self-panel-profile" role="tabpanel" aria-labelledby="self-tab-profile"${selfPane==='profile'?'':' hidden'}>
        <nav class="section-chips" aria-label="档案章节">${canonNav}<button type="button" class="section-chip" data-role-profile-organize-jump><span class="section-chip-no">✦</span>通过已有人格整理</button></nav>
        <section class="self-chapter-intro" id="selfChapterIntro" aria-live="polite">${selfChapterIntroMarkup(selfProfileSection)}</section>
        ${configEditors('roleProfileConfigWorkspace',['role_profile'],'角色稳定档案')}
        <section id="soulProfileWorkspace" class="soul-profile-workspace" aria-label="角色灵魂画像"></section>
        <section class="self-organizer" id="selfProfileOrganizer" aria-label="通过已有人格整理">
          <div class="self-organizer-head"><h3>通过已有人格整理</h3></div>
          <div class="self-organizer-actions">${button(I('sparkles')+'<span>从当前人格整理角色档案</span>','data-role-profile-draft-open="role_profile"','small primary')}${button(I('file-input')+'<span>迁入已有设定</span>','data-role-profile-migrate-open','small')}</div>
        </section>
      </section>
      <section class="deck-panel self-workspace-panel" id="self-panel-relationship" role="tabpanel" aria-labelledby="self-tab-relationship"${selfPane==='relationship'?'':' hidden'}>
        ${relationshipEditor}
      </section>
      <section class="deck-panel self-workspace-panel" id="self-panel-questionnaire" role="tabpanel" aria-labelledby="self-tab-questionnaire"${selfPane==='questionnaire'?'':' hidden'}>${renderPersonaPage()}</section>
      <section class="deck-panel self-workspace-panel" id="self-panel-knowledge" role="tabpanel" aria-labelledby="self-tab-knowledge"${selfPane==='knowledge'?'':' hidden'}>
        <div class="self-knowledge-heading"><div><span>世界 / 来源</span><h3>世界知识与来源</h3></div></div>
        ${configEditors('knowledgeConfigWorkspace',['knowledge'],'世界知识与来源')}
      </section>
    </div>
  </div>${window.CompanionRoleProfileDraft?.markup?.()||''}${window.CompanionRoleProfileMigration?.markup?.()||''}`;
}
function renderIdentityPageOriginal(){
  const networkSettings=`<details class="identity-network-settings"><summary><span>${I('sliders-horizontal')}关系网设置</span><small>熟人卡规则 · 群聊成员线索识别</small></summary><div class="identity-network-settings-body">${configEditors('personConfigWorkspace',['person'],'熟人卡默认设置')}${configEditors('memberClueWorkspace',['knowledge'],'群聊成员线索')}</div></details>`;
  return pageSections('人物与群聊关系',
    '在一张关系网中查看人物、群聊往来、熟人卡与成员线索；授权和关系记忆按各自规则管理。',
    [
    ['关系网','统一查看私聊成员、群成员与群内互动。熟人卡在人物资料中维护；成员线索只辅助识别发言者。',`${networkSettings}${renderIdentity()}`,
     'identity-network'],
    ['访问规则','管理新私聊成员的默认权限、未加白名单的私聊与群聊规则，以及跨窗口递话；逐人权限可在成员详情中调整。',`${configEditors('privateAccessWorkspace',['private_access'],'私聊默认权限')}${configEditors('strangerAccessWorkspace',['private_access_installation'],'陌生号处理','', '/astrbot_plugin_private_companion/config',true)}${configEditors('nonWhitelistedGroupAccessWorkspace',['group_access'],'非白名单群规则','', '/astrbot_plugin_private_companion/config',true)}${configEditors('relayConfigWorkspace',['relay'],'跨窗口递话')}`,
     'identity-access'],
    ['关系与情感','它对你和对别人的理解，以及它自己的感觉。待确认的先过你这一关才生效。',product.workspace('relationships'),
     'identity-feelings'],
    ],
    [['identity-network','network','关系网'],
     ['identity-access','shield-check','访问规则'],
     ['identity-feelings','heart-handshake','关系与情感']]);
}
/* 主动与联系保存全局默认值。个人覆盖与授权由私聊用户页管理。 */
function renderContactPageOriginal(){return consoleSections([
  ['联系节奏','全局默认设置',
   `${consoleMountHead('安静时段与沉默门槛','')}${renderRoleState('contact')}`],
  ['主动联系偏好','全局默认设置；单个用户在私聊用户页调整。',
   `${consoleMountHead('联系设置','')}${configEditors('contactPreferencesWorkspace',['proactive.contact'],'主动联系偏好')}`],
]);}
function renderMemoryPageOriginal(){return consoleSections([
  ['认知与事实','它记得的事实、整理进度、来源与冷归档，以及按范围清理。',`${consoleMountHead('事实与经历','整理与修复、事实治理、来源与经历、冷归档、迁移、范围清理。整理与事实视图每 8 秒自动刷新。')}${renderMemories()}`],
]);}
/* 模型页自带页头、页签与刷新控件；不再套配置控制台的子类统计与边界卡，
   避免「模型分配」说明块与真实工作区重复占据首屏。只保留分区卡片容器。 */
function renderModelsPage(){return `<div class="models-management-page"><section id="modelWorkspace" class="console-section" aria-label="任务模型配置">${consoleLoading('正在读取任务模型配置…')}</section><section class="models-budget-section" aria-labelledby="models-budget-heading"><header class="models-budget-head"><div class="models-budget-copy"><span class="models-budget-eyebrow">全局保护 · 每日 Token 软限额</span><h2 id="models-budget-heading">后台任务预算</h2><p>默认关闭；全局开启后角色设置才生效。达到限额后暂缓启动新的可选后台任务，已运行任务会正常收尾，交互回复不受影响。</p></div><span class="models-budget-status" data-budget-status="off" aria-live="polite">已关闭</span></header>${configEditors('budgetConfigWorkspace',['budget'],'后台任务预算')}</section></div>`;}
/* 治理与维护 = 账号与会话运行状态 + 备份与还原。风控与用量那两块本来就没有可写端点，
   旧版各放一张 boundaryCard 解释「为什么没有开关」；按「接不上就删」直接去掉。 */
function renderPhoneUsage(){
  if(typeof product.role()?.config_api!=='string')return pageNeedsTarget('手机使用')||
    `<div class="page-guide">${I('info')}<p>当前角色的手机使用工作区不可用。</p></div>`;
  return window.CompanionPhoneUsage.markup(`
    <section id="phoneSetupWorkspace" class="phone-setup" aria-labelledby="phoneSetupTitle"></section>
    <details class="phone-advanced"><summary><span class="phone-advanced-summary-main">${I('sliders-horizontal')}<span class="phone-advanced-summary-copy"><strong>高级设置</strong><small>日程使用、设备路径与操作授权</small></span></span></summary>
      <section id="phoneAdbWorkspace" aria-label="手机使用设置">${consoleLoading('正在读取手机使用设置…')}</section>
    </details>`);
}
function renderMobileConnection(){
  return `<div class="mobile-connection-page">
    <section id="mobileConnectionWorkspace" aria-label="手机端连接设置">${consoleLoading('正在读取手机端连接设置…')}</section>
  </div>`;
}
function renderMaintenancePageOriginal(){
  if(maintenancePane==='reply-diagnostics')return `<div class="maintenance-page">
    <nav class="maint-subnav" aria-label="回复诊断导航"><button type="button" data-go="manage" data-manage="maintenance" data-manage-subtab="delivery">返回排障 · 消息收口</button></nav>
    <section class="content-panel" aria-labelledby="reply-diagnostics-heading"><h3 id="reply-diagnostics-heading">当前会话的回复诊断</h3>
      <div id="replyDiagnosticsWorkspace">${consoleLoading('正在打开回复诊断…')}</div></section></div>`;
  if(maintenancePane==='patrol')return `<div class="maintenance-page"><nav class="maint-subnav" aria-label="治理与维护二级导航"><button type="button" data-go="manage" data-manage="maintenance">返回运行诊断</button><button type="button" aria-current="page">每日巡视</button></nav><section id="roleStateWorkspace" data-state-section="patrol" aria-label="每日巡视维护设置"></section></div>`;
  if(maintenancePane==='delivery-audit')return `<div class="maintenance-page"><nav class="maint-subnav" aria-label="治理与维护二级导航"><button type="button" data-go="manage" data-manage="maintenance">返回运行诊断</button><button type="button" data-go="manage" data-manage="maintenance" data-manage-subtab="system-prompts">系统提示词</button><button type="button" aria-current="page">投递账本</button></nav><section id="deliveryAuditWorkspace" aria-label="投递状态审计账本"></section></div>`;
  if(maintenancePane==='soul-sandbox')return `<div class="maintenance-page"><nav class="maint-subnav" aria-label="治理与维护二级导航"><button type="button" data-go="manage" data-manage="maintenance">返回运行诊断</button><button type="button" data-go="manage" data-manage="maintenance" data-manage-subtab="system-prompts">系统提示词</button><button type="button" aria-current="page">灵性沙盒</button></nav><section id="soulSandboxWorkspace" aria-label="灵性提示词对比沙盒"></section></div>`;
  if(maintenancePane==='context-editor')return `<div class="maintenance-page"><nav class="maint-subnav" aria-label="治理与维护二级导航"><button type="button" data-go="manage" data-manage="maintenance">返回运行诊断</button><button type="button" data-go="manage" data-manage="maintenance" data-manage-subtab="system-prompts">系统提示词</button><button type="button" aria-current="page">上下文编辑器</button></nav><section id="contextEditorWorkspace" aria-label="可视化上下文编辑器"></section></div>`;
  return `<div class="maintenance-page" data-cache-surface="${maintenancePane==='cache'?maintenanceCacheSurface:''}"><section id="maintenanceWorkspace" aria-label="运行诊断与排障"></section><div id="cacheSurfaceSwitch" class="tcd-surface-switch" role="group" aria-label="缓存诊断视图切换"${maintenancePane==='cache'?'':' hidden'}><button type="button" class="tcd-surface-btn" data-cache-surface-btn="telemetry" aria-pressed="${maintenanceCacheSurface==='telemetry'?'true':'false'}">四协议全链路缓存体检</button><button type="button" class="tcd-surface-btn" data-cache-surface-btn="ledger" aria-pressed="${maintenanceCacheSurface==='ledger'?'true':'false'}">V2 角色缓存账本</button></div><section id="tokenCacheDashboardWorkspace" class="maint-token-cache-workspace" aria-label="Token 与缓存诊断仪表盘"${(maintenancePane==='cache'&&maintenanceCacheSurface==='telemetry')?'':' hidden'}></section><section id="kvCompactionWorkspace" class="maint-kv-compaction-workspace" aria-label="热缓存异步对话压缩设置"${maintenancePane==='cache'?'':' hidden'}></section></div>`;
}
function renderExpressionLearning(){
  return `<section id="expressionWorkspace" aria-label="表达学习设置">${consoleLoading('正在读取表达学习设置…')}</section>`;
}
/* 技能域与日程影响属于角色默认值；逐用户授权在用户页单独配置。 */
function renderLearningPageOriginal(){
  return consoleSections([
    ['表达与说话习惯学习','',`${renderExpressionLearning()}${configEditors('growthConfigWorkspace',['role.growth.skills'],'成长与技能','')}${settingsJump('风格提示词与表达规则','expression','候选的采纳、驳回与退役，以及每条已采纳规则被用过多少次。')}`],
    ['事实沉淀与每日反思','把来源提炼为事实与经历摘要。',`${consoleMountHead('整理与反思','来源 → 新事实条目；增量、重复安全，不回写改写已成型事实。')}${settingsJump('查看本插件事实与经历','memory','查看沉淀下来的事实、经历与整理进度。')}`],
  ]);
}
/* 需要一个具体对象与角色的配置组：后端按会话或按安装/角色保存。
   没有可用对象时不渲染假控件，只说明到哪里改。 */
/* 配置编辑器要么给出真实控件，要么给一句简短的行内提示。
   这里**不再**退回 boundaryCard——那是给开发看的合同说明，
   放进内容块里就是用户说的「垃圾桶」。缺条件时只说明去哪儿补。 */
function configEditors(id,kinds,title,note,endpoint='',scoped=false){
  void note;
  const hint = (text,retry) => `<p class="config-editors-hint">${I('info')}<span>${text}</span></p>${retry?'<div class="dialog-actions"><button class="button small" type="button" data-workspace-retry>重新读取</button></div>':''}`;
  const current=product.role?.();
  if(!scoped&&(typeof endpoint!=='string'||!endpoint))endpoint=roleConfigApi(current);
  if(typeof endpoint!=='string'||!endpoint.startsWith('/astrbot_plugin_private_companion/')){
    /* 读不到就说明卡在哪一步：桥没到、目标没选、角色没映射、还是窗口没有该路由。 */
    const reason=product.workspaceHint?.()||`先在账号与会话中完成 Bot 账号与人格映射，${title}才会出现。`;
    return hint(reason,true);
  }
  return `<section id="${id}" class="config-editors" data-config-api="${escapeHTML(endpoint)}" aria-label="${title}">${consoleLoading('正在读取设置…')}</section>`;
}
/* 目标未选时的整页引导：替代让每个挂载点各渲染一遍自己的空态。
   「桥还没到」不再是一句「请从管理界面打开」——宿主注入连接晚于脚本执行
   是正常时序，所以这里只说明还没读到，并给一个重新读取的入口。 */
function pageNeedsTarget(what){
  if(typeof product.role()?.reply_api!=='string')return `<div class="page-guide">${I('info')}<div><h2>先完成账号与人格映射</h2><p>请在账号与会话中确认 Bot 账号已绑定对应人格。</p></div><div class="dialog-actions"><button class="button small" type="button" data-workspace-retry>重新读取</button><button class="button small" type="button" data-go="manage" data-manage="host">账号与会话</button></div></div>`;
  return "";
}
function mountConfigEditor(id,kinds,views){
  const root=document.getElementById(id);
  const mount=window.CompanionConfigEditors?.create(kinds,()=>root,views,root?.dataset.configApi||'');
  if(!mount){
    if(root?.hasAttribute('data-output-config'))root.innerHTML=`<div class="output-config-unavailable" role="status"><span>当前角色配置尚不可用</span><button type="button" class="output-inline-link" data-go="manage" data-manage="host">账号与会话 ${I('arrow-up-right')}</button></div>`;
    return null;
  }
  if(root)root.companionConfigEditor=mount;
  mount.restore();mount.paint();mount.read();
  return mount;
}
function mountSelfRelationshipEditor(root){
  window.CompanionSelfRelationship?.mount(root);
}
function outputConfigView(kind,overrides={}){
  return {note:'',embedded:true,navigationLimit:0,...overrides};
}
let learningPolicyDockCleanup=null;
let outputVisualDockCleanup=null;
let budgetStatusCleanup=null;
function unmountConfigEditors(){
  if(learningPolicyDockCleanup){learningPolicyDockCleanup();learningPolicyDockCleanup=null;}
  if(outputVisualDockCleanup){outputVisualDockCleanup();outputVisualDockCleanup=null;}
  if(budgetStatusCleanup){budgetStatusCleanup();budgetStatusCleanup=null;}
  for(const mount of configEditorMounts)mount?.unmount?.();
  configEditorMounts=[];
  roleProfileConfigMount=null;
}
function mountOutputVisualSaveDock(){
  const dock=$('#outputVisualSaveDock');
  if(!dock)return;
  const groups=new Set(['image.output','quota','image_review','content.authoring','photo.reference','wardrobe']);
  let busy=false,inner=null,countEl=null,namesEl=null,discardBtn=null,saveBtn=null;
  const dirtyVisual=()=>(window.CompanionWorkbench?.dirtyEditors?.()||[]).filter(item=>groups.has(item.group));
  const ensureInner=()=>{
    if(inner&&inner.parentNode===dock)return;
    const wrap=document.createElement('div');
    wrap.className='output-floating-dock-inner';
    const copy=document.createElement('div');
    copy.className='output-floating-dock-copy';
    const dot=document.createElement('span');
    dot.className='output-floating-dock-dot';
    dot.setAttribute('aria-hidden','true');
    countEl=document.createElement('strong');
    namesEl=document.createElement('span');
    copy.appendChild(dot);copy.appendChild(countEl);copy.appendChild(namesEl);
    const actions=document.createElement('div');
    actions.className='output-floating-dock-actions';
    discardBtn=document.createElement('button');
    discardBtn.type='button';discardBtn.className='button small';
    discardBtn.dataset.outputVisualDock='discard';discardBtn.textContent='撤销';
    saveBtn=document.createElement('button');
    saveBtn.type='button';saveBtn.className='button small primary';
    saveBtn.dataset.outputVisualDock='save';
    actions.appendChild(discardBtn);actions.appendChild(saveBtn);
    wrap.appendChild(copy);wrap.appendChild(actions);
    dock.textContent='';
    dock.appendChild(wrap);
    inner=wrap;
  };
  const sync=()=>{
    if(!dock.isConnected)return;
    const dirty=dirtyVisual();
    if(!dirty.length&&!busy){
      dock.hidden=true;
      dock.classList.remove('is-visible');
      if(inner){
        inner.remove?.();
        dock.textContent='';
        inner=countEl=namesEl=discardBtn=saveBtn=null;
      }
      return;
    }
    ensureInner();
    const count=dirty.reduce((sum,item)=>sum+(Array.isArray(item.fields)?item.fields.length:0),0);
    const names=dirty.map(item=>item.title).join('、');
    if(countEl)countEl.textContent=busy?'正在保存修改…':`${count||dirty.length} 项未保存修改`;
    if(namesEl){namesEl.textContent=names;namesEl.hidden=!names;}
    if(discardBtn)discardBtn.disabled=busy;
    if(saveBtn){
      saveBtn.textContent=busy?'保存中…':dirty.length>1?'保存全部':'保存更改';
      saveBtn.disabled=busy;
    }
    dock.hidden=false;
    dock.classList.add('is-visible');
  };
  const onClick=async event=>{
    const btn=event.target?.closest?.('[data-output-visual-dock]');
    if(!btn||busy)return;
    const action=btn.dataset.outputVisualDock;
    const targets=dirtyVisual();
    if(!targets.length){sync();return;}
    if(action==='discard'){
      for(const item of targets)item.discard?.();
      sync();
      return;
    }
    if(action==='save'){
      busy=true;sync();
      try{
        for(const item of targets)await item.save?.();
      }finally{
        busy=false;sync();
      }
    }
  };
  dock.addEventListener('click',onClick);
  window.addEventListener('companion:workbench-state',sync);
  sync();
  outputVisualDockCleanup=()=>{
    dock.removeEventListener('click',onClick);
    window.removeEventListener('companion:workbench-state',sync);
  };
}
function mountLearningPolicyDock(){
  const dock=$('#learningPolicySaveDock');
  if(!dock)return;
  const groups=new Set(['role.growth.skills','expression.learning']);
  let busy=false,inner=null,countEl=null,namesEl=null,discardBtn=null,saveBtn=null;
  const dirtyPolicies=()=>(window.CompanionWorkbench?.dirtyEditors?.()||[]).filter(item=>groups.has(item.group));
  const ensureInner=()=>{
    if(inner&&inner.parentNode===dock)return;
    const wrap=document.createElement('div');
    wrap.className='learning-policy-dock-inner';
    const copy=document.createElement('div');
    copy.className='learning-policy-dock-copy';
    const dot=document.createElement('span');
    dot.className='learning-policy-dock-dot';
    dot.setAttribute('aria-hidden','true');
    countEl=document.createElement('strong');
    namesEl=document.createElement('span');
    copy.appendChild(dot);copy.appendChild(countEl);copy.appendChild(namesEl);
    const actions=document.createElement('div');
    actions.className='learning-policy-dock-actions';
    discardBtn=document.createElement('button');
    discardBtn.type='button';discardBtn.className='button small';
    discardBtn.dataset.policyDock='discard';discardBtn.textContent='放弃修改';
    saveBtn=document.createElement('button');
    saveBtn.type='button';saveBtn.className='button small primary';
    saveBtn.dataset.policyDock='save';
    actions.appendChild(discardBtn);actions.appendChild(saveBtn);
    wrap.appendChild(copy);wrap.appendChild(actions);
    dock.textContent='';
    dock.appendChild(wrap);
    inner=wrap;
  };
  const sync=()=>{
    if(!dock.isConnected)return;
    const dirty=dirtyPolicies();
    if(!dirty.length&&!busy){
      dock.hidden=true;
      dock.classList.remove('is-visible');
      if(inner){
        inner.remove?.();
        dock.textContent='';
        inner=countEl=namesEl=discardBtn=saveBtn=null;
      }
      return;
    }
    ensureInner();
    const count=dirty.reduce((sum,item)=>sum+(Array.isArray(item.fields)?item.fields.length:0),0);
    const names=dirty.map(item=>item.title).join('、');
    if(countEl)countEl.textContent=busy?'正在保存修改…':`已修改 ${count||dirty.length} 项`;
    if(namesEl){namesEl.textContent=names;namesEl.hidden=!names;}
    if(discardBtn)discardBtn.disabled=busy;
    if(saveBtn){
      saveBtn.textContent=busy?'保存中…':dirty.length>1?'保存全部更改':'保存更改';
      saveBtn.disabled=busy;
    }
    dock.hidden=false;
    dock.classList.add('is-visible');
  };
  const onClick=async event=>{
    const btn=event.target?.closest?.('[data-policy-dock]');
    if(!btn||busy)return;
    const action=btn.dataset.policyDock;
    const targets=dirtyPolicies();
    if(!targets.length){sync();return;}
    if(action==='discard'){
      for(const item of targets)item.discard?.();
      sync();
      return;
    }
    if(action==='save'){
      busy=true;sync();
      try{
        for(const item of targets)await item.save?.();
      }finally{
        busy=false;sync();
      }
    }
  };
  dock.addEventListener('click',onClick);
  window.addEventListener('companion:workbench-state',sync);
  sync();
  learningPolicyDockCleanup=()=>{
    dock.removeEventListener('click',onClick);
    window.removeEventListener('companion:workbench-state',sync);
  };
}
function mountPerceptionConfigEditors(){
  const lazySpecs=[
    ['recallConfigWorkspace',['recall']],
    ['screenConfigWorkspace',['screen']],
    ['perceptionDatesWorkspace',['proactive.contact'],{
      'proactive.contact':{sectionIds:['meal','date'],title:'重要日子与饭点',note:'日期和饭点只提供联系素材，是否主动联系仍受主动联系总开关与免打扰规则约束。'}
    }],
    ['perceptionBalanceConfigWorkspace',['proactive.contact'],{
      'proactive.contact':{sectionIds:['balance'],title:'余额联系条件',note:'只控制已核验余额是否作为主动联系素材，不保存数据源令牌。'}
    }],
    ['perceptionWeatherConfigWorkspace',['proactive.contact'],{
      'proactive.contact':{sectionIds:['weather']}
    }],
    ['perceptionOnlineQueryWorkspace',['proactive.contact'],{
      'proactive.contact':{sectionIds:['news','web','selflink']}
    }],
    ['perceptionContactScreenWorkspace',['proactive.contact'],{
      'proactive.contact':{sectionIds:['screen'],title:'设备观察契机',note:'这里只控制已授权设备结果能否成为主动联系素材；设备授权本身在本页上方管理。'}
    }],
  ];
  for(const [id,kinds,views] of lazySpecs){
    const el=document.getElementById(id);
    if(!el||isHiddenPerceptionHost(el)||mountedPerceptionHosts.has(el))continue;
    mountedPerceptionHosts.add(el);
    guarded('配置分区:'+id,()=>{
      const m=mountConfigEditor(id,kinds,views);
      if(m)configEditorMounts.push(m);
    });
  }
}
function renderConfigEditors(){
  unmountConfigEditors();
  if($('#imageOutputWorkspace'))configEditorMounts.push(mountConfigEditor('imageOutputWorkspace',['image.output'],{
    'image.output':outputConfigView('image.output',{onStatus:value=>{
      window.CompanionImageMaterialsPage?.reload?.();
      window.CompanionOutputPage?.configUpdated?.(value);
    }}),
  }));
  if($('#imageControlWorkspace'))configEditorMounts.push(mountConfigEditor('imageControlWorkspace',['quota','image_review'],{
    quota:outputConfigView('quota',{onStatus:value=>{
      $$('[data-output-quota-summary]').forEach(node=>{
        const count=value.settings?.[node.dataset.outputQuotaSummary];
        node.textContent=count===undefined?'—':count===-1?'不限':count===0?'禁止':`${count} 张 / 天`;
      });
    }}),
    image_review:outputConfigView('image_review',{
      segmentedChoices:['group_nsfw_image_review_mode','group_nsfw_image_review_sensitivity'],
      rows:{group_nsfw_image_review_custom_prompt:2},
    }),
  }));
  if($('#outputVisualSaveDock'))mountOutputVisualSaveDock();
  if($('#reactionConfigWorkspace'))configEditorMounts.push(mountConfigEditor('reactionConfigWorkspace',['reaction']));
  if($('#budgetConfigWorkspace')){
    if(budgetStatusCleanup){budgetStatusCleanup();budgetStatusCleanup=null;}
    const budgetHost=$('#budgetConfigWorkspace');
    let savedBudgetEnabled=false;
    const updateBudgetBadge=(enabled,dirty=false)=>{
      const badge=$('[data-budget-status]');
      if(!badge)return;
      const on=Boolean(enabled);
      badge.dataset.budgetStatus=on?'on':'off';
      badge.textContent=on?(dirty?'已启用 · 待保存':'已启用'):(dirty?'已关闭 · 待保存':'已关闭');
    };
    const syncBudgetDraft=()=>{
      const toggle=budgetHost.querySelector('input[data-wb-field="enable_daily_token_soft_limit"]');
      if(toggle)updateBudgetBadge(toggle.checked,toggle.checked!==savedBudgetEnabled);
    };
    const onWorkbenchState=event=>{
      if(!event?.detail?.group||event.detail.group==='budget')syncBudgetDraft();
    };
    configEditorMounts.push(mountConfigEditor('budgetConfigWorkspace',['budget'],{
      budget:{onStatus:value=>{
        savedBudgetEnabled=Boolean(value?.settings?.enable_daily_token_soft_limit);
        updateBudgetBadge(savedBudgetEnabled,false);
      }},
    }));
    budgetHost.addEventListener('change',syncBudgetDraft);
    window.addEventListener('companion:workbench-state',onWorkbenchState);
    budgetStatusCleanup=()=>{
      budgetHost.removeEventListener('change',syncBudgetDraft);
      window.removeEventListener('companion:workbench-state',onWorkbenchState);
    };
  }
  if($('#busyGateWorkspace'))configEditorMounts.push(mountConfigEditor('busyGateWorkspace',['busy_gate']));
  if($('#recallConfigWorkspace')&&!isHiddenPerceptionHost($('#recallConfigWorkspace'))){mountedPerceptionHosts.add($('#recallConfigWorkspace'));configEditorMounts.push(mountConfigEditor('recallConfigWorkspace',['recall']));}
  if($('#screenConfigWorkspace')&&!isHiddenPerceptionHost($('#screenConfigWorkspace'))){mountedPerceptionHosts.add($('#screenConfigWorkspace'));configEditorMounts.push(mountConfigEditor('screenConfigWorkspace',['screen']));}
  if($('#voxelScreenConfigWorkspace'))configEditorMounts.push(mountConfigEditor('voxelScreenConfigWorkspace',['screen']));
  if($('#voxelScreenContactWorkspace'))configEditorMounts.push(mountConfigEditor('voxelScreenContactWorkspace',['proactive.contact'],{
    'proactive.contact':{
      sectionIds:['master','screen'],
      title:'屏幕主动观察',
      note:'需同时开启“允许主动联系”和“后台自动联系”。这两项是全局总开关，也影响其他主动联系来源。',
    },
  }));
  if($('#webUnderstandingWorkspace'))configEditorMounts.push(mountConfigEditor('webUnderstandingWorkspace',['web_understanding']));
  if($('#perceptionDatesWorkspace')&&!isHiddenPerceptionHost($('#perceptionDatesWorkspace'))){mountedPerceptionHosts.add($('#perceptionDatesWorkspace'));configEditorMounts.push(mountConfigEditor('perceptionDatesWorkspace',['proactive.contact'],{
    'proactive.contact':{sectionIds:['meal','date'],title:'重要日子与饭点',note:'日期和饭点只提供联系素材，是否主动联系仍受主动联系总开关与免打扰规则约束。'}
  }));}
  if($('#perceptionBalanceConfigWorkspace')&&!isHiddenPerceptionHost($('#perceptionBalanceConfigWorkspace'))){mountedPerceptionHosts.add($('#perceptionBalanceConfigWorkspace'));configEditorMounts.push(mountConfigEditor('perceptionBalanceConfigWorkspace',['proactive.contact'],{
    'proactive.contact':{sectionIds:['balance'],title:'余额联系条件',note:'只控制已核验余额是否作为主动联系素材，不保存数据源令牌。'}
  }));}
  if($('#perceptionWeatherConfigWorkspace')&&!isHiddenPerceptionHost($('#perceptionWeatherConfigWorkspace'))){mountedPerceptionHosts.add($('#perceptionWeatherConfigWorkspace'));configEditorMounts.push(mountConfigEditor('perceptionWeatherConfigWorkspace',['proactive.contact'],{
    'proactive.contact':{sectionIds:['weather']}
  }));}
  if($('#perceptionOnlineQueryWorkspace')&&!isHiddenPerceptionHost($('#perceptionOnlineQueryWorkspace'))){mountedPerceptionHosts.add($('#perceptionOnlineQueryWorkspace'));configEditorMounts.push(mountConfigEditor('perceptionOnlineQueryWorkspace',['proactive.contact'],{
    'proactive.contact':{sectionIds:['news','web','selflink']}
  }));}
  if($('#perceptionContactScreenWorkspace')&&!isHiddenPerceptionHost($('#perceptionContactScreenWorkspace'))){mountedPerceptionHosts.add($('#perceptionContactScreenWorkspace'));configEditorMounts.push(mountConfigEditor('perceptionContactScreenWorkspace',['proactive.contact'],{
    'proactive.contact':{sectionIds:['screen'],title:'设备观察契机',note:'这里只控制已授权设备结果能否成为主动联系素材；设备授权本身在本页上方管理。'}
  }));}
  if($('#personConfigWorkspace'))configEditorMounts.push(mountConfigEditor('personConfigWorkspace',['person']));
  /* 兼容旧的访问规则深链接仍保留挂载；正式入口由用户页标题按钮打开弹窗。 */
  if($('#privateAccessWorkspace'))configEditorMounts.push(mountConfigEditor('privateAccessWorkspace',['private_access']));
  if($('#strangerAccessWorkspace'))configEditorMounts.push(mountConfigEditor('strangerAccessWorkspace',['private_access_installation']));
  if($('#nonWhitelistedGroupAccessWorkspace'))configEditorMounts.push(mountConfigEditor('nonWhitelistedGroupAccessWorkspace',['group_access'],{group_access:{onStatus:syncNonwlGroupPolicyCache}}));
  if($('#identityGroupsNonwlPolicy'))refreshIdentityGroupsNonwlSummary();
  /* 跨窗口递话是窗口级设置：谁能通过本窗口让 bot 带话给白名单私聊。
     与私聊默认权限同页，缺挂载点会让这组字段在页面上完全点不到。 */
  if($('#relayConfigWorkspace'))configEditorMounts.push(mountConfigEditor('relayConfigWorkspace',['relay']));
  if($('#growthConfigWorkspace'))configEditorMounts.push(mountConfigEditor('growthConfigWorkspace',['role.growth.skills'],{
    'role.growth.skills':{
      title:'技能与日程影响',
      note:'按角色保存，控制技能成长提案、自定义领域及排定日程时的参考权重。',
      scopeNote:'全会话共享',
      presentation:'policy',
      navigationLimit:0,
      resetKey:'reset',
      labels:{enabled:'启用技能域',custom_skills:'自定义技能域',schedule_influence_strength:'日程影响强度'},
      helps:{schedule_influence_strength:'决定已激活的技能与成长目标在排定每日日程时的参考强度。'},
      inputs:{custom_skills:'word-list'},
      listFields:{custom_skills:{maxItems:8,maxLength:24,trim:true,placeholder:'输入技能领域后按 Enter 添加…'}},
    },
  }));
  if($('#expressionLearningConfigWorkspace'))configEditorMounts.push(mountConfigEditor(
    'expressionLearningConfigWorkspace',['expression.learning'],{
      'expression.learning':{
        title:'表达学习策略',
        note:'按角色保存，控制表达学习强度、采样门槛与每轮回复中的规则注入上限。',
        scopeNote:'全会话共享',
        presentation:'policy',
        navigationLimit:0,
        resetKey:'reset',
        segmentedChoices:['learning_mode'],
        helps:{learning_mode:'轻量更克制，均衡适合日常，深入会更积极归纳语气与句式。'},
      },
    }));
  if($('#learningPolicySaveDock'))mountLearningPolicyDock();
  if($('#knowledgeConfigWorkspace'))configEditorMounts.push(mountConfigEditor('knowledgeConfigWorkspace',['knowledge'],{
    knowledge:{sectionIds:['import','inject'],presentation:'journal',navigationLimit:0}
  }));
  if($('#memberClueWorkspace'))configEditorMounts.push(mountConfigEditor('memberClueWorkspace',['knowledge'],{
    knowledge:{sectionIds:['members'],title:'群聊成员线索',note:'按账号读取群成员的人物描述、相处边界与重要印象；群范围资料只用于对应群。'}
  }));
  if($('#roleProfileConfigWorkspace')){
    roleProfileConfigMount=mountConfigEditor('roleProfileConfigWorkspace',['role_profile'],{
      role_profile:{presentation:'journal',sectionTabPrefix:'self-chapter-',initialSection:selfProfileSection,navigationLimit:9}
    });
    configEditorMounts.push(roleProfileConfigMount);
    window.CompanionRoleProfileTransfer?.refresh?.(()=>{
      const instance=roleProfileConfigMount?.state?.instances?.find(item=>item.group==='role_profile');
      if(!instance?.state?.draft||typeof instance.state.draft!=='object')return null;
      return {
        fields:{...instance.state.draft},
        dirty:typeof instance.state.dirty==='function'?Boolean(instance.state.dirty()):false,
      };
    });
  }
  if($('#relationshipProfileConfigWorkspace')){
    mountSelfRelationshipEditor($('#relationshipProfileConfigWorkspace'));
  }
  if($('#lifeConfigWorkspace'))configEditorMounts.push(mountConfigEditor('lifeConfigWorkspace',['life'],{
    life:{sectionIds:['routine','sleep','writing','homeostasis'],title:'生活例程与写作',note:'日记、睡眠、阅读、写作与生理稳态偏好在这里维护；休息时段如何回应集中放在下方的开口闸门。'}
  }));
  if($('#libraryConfigWorkspace'))configEditorMounts.push(mountConfigEditor('libraryConfigWorkspace',['library']));
  if($('#contentAuthoringWorkspace'))configEditorMounts.push(mountConfigEditor('contentAuthoringWorkspace',['content.authoring'],{
    'content.authoring':{
      presentation:'policy',
      embedded:true,
      note:'',
      navigationLimit:0,
      resetKey:'reset',
      rows:{direction_prompt:2},
      onStatus:status=>window.CompanionOutputPage?.syncAuthoringSummary?.(status),
    },
  }));
  if($('#materialControlWorkspace'))configEditorMounts.push(mountConfigEditor('materialControlWorkspace',['photo.reference','wardrobe'],{
    'photo.reference':outputConfigView('photo.reference',{presentation:'policy',resetKey:'reset',onStatus:()=>window.CompanionImageMaterialsPage?.reload?.()}),
    wardrobe:outputConfigView('wardrobe',{presentation:'policy',resetKey:'reset',rows:{tendency:2,image_prompt:2},onStatus:()=>window.CompanionImageMaterialsPage?.reload?.()}),
  }));
  if($('#groupParticipationConfigWorkspace'))configEditorMounts.push(mountConfigEditor('groupParticipationConfigWorkspace',['group_participation'],{
    group_participation:{sectionIds:['topics','atmosphere','joke_guard','repeat','history'],navigationLimit:0,
      /* 角色层默认：上报整组 28 个字段。挂载点必须点名——两处共用一个回调，不点名
         就只能靠猜，而这两份值绝不能进同一个槽（见 decision-page.js 的 participationSource）。 */
      onStatus:status=>window.CompanionDecisionPage?.updateParticipationStatus?.(status,'role')}
  }));
  if($('#groupInterjectionConfigWorkspace'))configEditorMounts.push(mountConfigEditor('groupInterjectionConfigWorkspace',['group_participation'],{
    group_participation:{sectionIds:['interjection'],title:'本群主动插话',scopeNote:'当前群聊',navigationLimit:0,
      query:null,requestSection:null,resetKey:'reset_to_inherit',
      /* 本群窗口：只上报 5 个插话键，按挂载点单存，合并时压住角色层同名键。 */
      onStatus:status=>window.CompanionDecisionPage?.updateParticipationStatus?.(status,'window')}
  }));
  if($('#behaviorLearningConfigWorkspace'))configEditorMounts.push(mountConfigEditor('behaviorLearningConfigWorkspace',['group_participation'],{
    group_participation:{sectionIds:['behavior'],title:'行为模仿策略',note:'',scopeNote:'角色默认设置',navigationLimit:0}
  }));
  if($('#groupDenoiseWorkspace'))configEditorMounts.push(mountConfigEditor('groupDenoiseWorkspace',['group_participation'],{
    group_participation:{sectionIds:['denoise'],title:'群聊表达去噪',note:'只影响群聊回复的表达腔调。'}
  }));
  if($('#phoneAdbWorkspace')){
    const workspace=$('#phoneUsageWorkspace');
    const setup=$('#phoneSetupWorkspace');
    const adbRoot=$('#phoneAdbWorkspace');
    const roleTarget=product.roleTarget();
    const label=[product.roleLabel(),roleTarget?.scope_kind==='private'&&product.subjectLabel(roleTarget)].filter(Boolean).join(' · ');
    const diary=window.CompanionPhoneUsage.mount(workspace,{
      configApi:product.role().config_api,scope:product.scopeKey(),label
    });
    if(diary)configEditorMounts.push(diary);
    const editor=mountConfigEditor('phoneAdbWorkspace',['device.phone'],{
      'device.phone':{navigationLimit:0,onStatus:status=>{
        setup?.phoneSetup?.syncStatus(status);
        diary?.settingsChanged();
      }}
    });
    if(editor)configEditorMounts.push(editor);
    const phoneSetup=window.CompanionPhoneSetup?.mount(setup,{editor,adbRoot});
    if(phoneSetup)configEditorMounts.push(phoneSetup);
  }
   /* proactive.contact（160 项、四层）同样长期是「编辑器与声明都在、却没有挂载点」
      的缺口——它连编辑器与声明都没有。主动联系页保留完整直接配置；感知页按来源
      筛选同一合同的相关分段，两个入口共用编辑器与令牌。 */
  if($('#contactPreferencesWorkspace'))configEditorMounts.push(mountConfigEditor('contactPreferencesWorkspace',['proactive.contact']));
  function mountReplyGateWorkspace(workspaceId,busyTitle){
    const host=document.getElementById(workspaceId);
    if(!host)return null;
    let autoSleepEnabled=null;
    let gateMount=null;
    const role=product.role?.();
    const target=product.target?.();
    const groupParticipationEndpoint=(target?.scope_kind==='group'
      &&typeof role?.reply_api==='string'
      &&role.reply_api.startsWith('/astrbot_plugin_private_companion/')
      &&role.reply_api.endsWith('/reply'))
      ?role.reply_api+'/participation':'';
    const busyNote='管理忙碌时的私聊回复与主动联系。群聊静默可在下方单独设置。';
    gateMount=mountConfigEditor(workspaceId,['busy_gate','group_participation','life'],{
      busy_gate:{
        sectionIds:['reply','contact'],
        title:busyTitle,
        note:busyNote,
        restrictionAction:{
          code:'configuration_window_selection_mismatch',
          label:'前往群聊睡眠静默',
          onClick:()=>window.CompanionConfigEditors?.focusSleepMuteCard?.(document.getElementById(workspaceId)),
        },
      },
      group_participation:{
        sectionIds:['sleep_mute'],
        title:'群聊睡眠静默',
        note:'入睡后暂停群聊互动，醒来后自动恢复。',
        scopeBadge:'仅作用于群聊 · 层级 安装 · 角色 · 窗口',
        navigationLimit:0,
        ...(groupParticipationEndpoint
          ?{endpoint:groupParticipationEndpoint,query:null,requestSection:null,resetKey:'reset_to_inherit'}
          :{}),
        fieldNotes:{
          sleep_mute_group_enabled:value=>window.CompanionConfigEditors?.sleepMuteBannerMarkup?.(value,autoSleepEnabled)||'',
        },
      },
      life:{
        sectionIds:['rest','backlog'],
        title:'休息时的回复与补看',
        note:'下方为私聊休息时段判定与醒后补看；睡眠作息仍在日记与生活页维护。',
        onStatus:status=>{
          const enabled=status?.settings?.sleep_enabled;
          autoSleepEnabled=typeof enabled==='boolean'?enabled:null;
          gateMount?.refreshFieldNotes?.('group_participation');
        },
      },
    });
    return gateMount;
  }
  const replyGateMount=mountReplyGateWorkspace('replyGateConfigWorkspace','忙碌时的回复与主动联系');
  if(replyGateMount)configEditorMounts.push(replyGateMount);
  const decisionGateMount=mountReplyGateWorkspace('decisionGateWorkspace','忙碌时的回复与联系');
  if(decisionGateMount)configEditorMounts.push(decisionGateMount);
  /* QQ 空间的开关与节流（qzone 组）只挂在行动页的 QQ 空间区块里。
     挂不上时不留一个永远转圈的「正在读取设置…」——换成一句实话，
     见 qzoneConfigUnavailable。 */
  const qzoneConfigHost=$('#qzoneConfigWorkspace');
  if(qzoneConfigHost){
    const mount=mountConfigEditor('qzoneConfigWorkspace',['qzone']);
    if(mount)configEditorMounts.push(mount);else qzoneConfigUnavailable(qzoneConfigHost);
  }
}
document.addEventListener('companion:role-profile-updated',()=>roleProfileConfigMount?.read?.());
const PERSONA_HUB_MODES=[
  {id:'questionnaire',label:'规范人格',subtitle:'整理已有设定',kicker:'结构化核对',icon:'notebook-pen',
    summary:'手里已有完整人设，想一键理清结构并逐段对照修改。'},
  {id:'create',label:'创建人格',subtitle:'从零聊出角色',kicker:'从零共创',icon:'sparkles',
    summary:'脑子里只有一个模糊想法，像聊天一样 5 步捏出完整人设。'},
  {id:'optimize',label:'拟人优化',subtitle:'去 AI 味更像真人',kicker:'痛点微调',icon:'sliders-horizontal',
    summary:'已有设定但觉得说话像机器或容易 OOC，点选痛点逐段微调。'},
];
function syncPersonaGuideUI(mode=personaRecreationMode){
  const strip=document.getElementById('persona-helper-strip');
  const toggle=document.getElementById('persona-guide-toggle');
  if(toggle){
    toggle.setAttribute('aria-expanded',String(personaGuideOpen));
    toggle.classList.toggle('is-open',personaGuideOpen);
  }
  if(strip){
    strip.hidden=!personaGuideOpen;
    strip.querySelectorAll?.('[data-persona-guide-pick]')?.forEach(card=>{
      const active=card.dataset.personaGuidePick===mode;
      card.classList.toggle('is-current',active);
      card.setAttribute('aria-pressed',String(active));
      const badge=card.querySelector?.('.persona-helper-current');
      if(badge)badge.hidden=!active;
      const cta=card.querySelector?.('.persona-helper-card-cta');
      if(cta){
        const info=PERSONA_HUB_MODES.find(item=>item.id===card.dataset.personaGuidePick);
        cta.textContent=active?'正在使用此模式':(info?`切换到「${info.label}」`:'切换到此模式');
      }
    });
  }
}
function setPersonaGuideOpen(open,{focusTrigger=false}={}){
  personaGuideOpen=Boolean(open);
  syncPersonaGuideUI(personaRecreationMode);
  if(!personaGuideOpen&&focusTrigger){
    document.getElementById('persona-guide-toggle')?.focus?.({preventScroll:true});
  }
}
function syncPersonaModeUI(mode){
  if(!PERSONA_MODE_IDS.includes(mode))return;
  document.querySelectorAll('[role="tab"][data-persona-recreation]').forEach(button=>{
    const active=button.dataset.personaRecreation===mode;
    button.classList.toggle('is-active',active);
    button.setAttribute('aria-selected',String(active));
    button.setAttribute('tabindex',active?'0':'-1');
  });
  const panel=document.getElementById('persona-workspace-panel');
  if(panel)panel.setAttribute('aria-labelledby','persona-mode-'+mode);
  syncPersonaGuideUI(mode);
}
function switchPersonaMode(mode,focusSelector){
  if(!PERSONA_MODE_IDS.includes(mode))return;
  personaGuideOpen=false;
  personaRecreationMode=mode;
  savePersonaRecreationMode(mode);
  paintPanel();
  product.mountWorkspace();
  if(focusSelector)requestAnimationFrame(()=>document.querySelector(focusSelector)?.focus({preventScroll:true}));
}
function renderPersonaPage(){
  const current=PERSONA_HUB_MODES.find(mode=>mode.id===personaRecreationMode)||PERSONA_HUB_MODES[0];
  const workspace=current.id==='questionnaire'?product.workspace('persona'):product.workspace('designer',current.id);
  const modeTabs=PERSONA_HUB_MODES.map(mode=>{
    const active=mode.id===current.id;
    return `<button type="button" role="tab" id="persona-mode-${mode.id}" class="persona-bar-tab${active?' is-active':''}" data-persona-recreation="${mode.id}" data-persona-switch="${mode.id}" aria-selected="${active}" tabindex="${active?'0':'-1'}" aria-controls="persona-workspace-panel">${I(mode.icon)}<span>${mode.label}</span></button>`;
  }).join('');
  const guideCards=PERSONA_HUB_MODES.map(mode=>{
    const active=mode.id===current.id;
    return `<button type="button" class="persona-helper-card${active?' is-current':''}" data-persona-guide-pick="${mode.id}" aria-pressed="${active}">
      <div class="persona-helper-card-top">
        <span class="persona-helper-card-ico" aria-hidden="true">${I(mode.icon)}</span>
        <div class="persona-helper-card-titles"><strong>${mode.label}</strong><span>${mode.subtitle}</span></div>
        <span class="persona-helper-current"${active?'':' hidden'}>${I('check')}<span>当前模式</span></span>
      </div>
      <p class="persona-helper-card-desc">${mode.summary}</p>
      <span class="persona-helper-card-foot"><span class="persona-helper-card-cta">${active?'正在使用此模式':`切换到「${mode.label}」`}</span>${I('arrow-right')}</span>
    </button>`;
  }).join('');
  return `<div class="persona-hub">
    <header class="persona-hub-bar" aria-label="人格处理导航">
      <div class="persona-hub-bar-lead">
        <button type="button" class="persona-hub-back" data-self-pane="profile">${I('arrow-left')}<span>返回自我页</span></button>
        <span class="persona-hub-divider" aria-hidden="true"></span>
        <div class="persona-hub-bar-title"><h2>人格处理</h2><span class="persona-hub-role">${roleName()}</span></div>
      </div>
      <div class="persona-hub-bar-controls">
        <div class="persona-bar-switch" role="tablist" aria-label="人格处理方式">${modeTabs}</div>
        <button type="button" id="persona-guide-toggle" class="persona-helper-trigger${personaGuideOpen?' is-open':''}" data-persona-guide-toggle aria-expanded="${personaGuideOpen}" aria-controls="persona-helper-strip">${I('help-circle')}<span>怎么选</span></button>
      </div>
    </header>
    <section id="persona-helper-strip" class="persona-helper-strip" aria-label="人格处理模式选择向导"${personaGuideOpen?'':' hidden'}>
      <div class="persona-helper-strip-head">
        <div class="persona-helper-strip-title"><strong>不知道选哪个？按你手头的情况直接点一张卡片</strong><span>点击任意卡片即可立即切换并收起向导</span></div>
        <button type="button" class="persona-helper-close" data-persona-guide-close aria-label="收起模式选择向导">${I('x')}<span>收起</span></button>
      </div>
      <div class="persona-helper-cards">${guideCards}</div>
      <p class="persona-helper-note">${I('shield-check')}<span>三种模式都只生成可编辑草稿，绝不会直接覆盖正在使用的线上人设。</span></p>
    </section>
    <section class="persona-workspace" id="persona-workspace-panel" role="tabpanel" aria-labelledby="persona-mode-${current.id}">${workspace}</section>
  </div>`;
}
document.addEventListener('companion:persona-mode-change',event=>{
  const mode=event.detail?.mode;
  if(!['create','optimize'].includes(mode))return;
  personaRecreationMode=mode;
  savePersonaRecreationMode(mode);
  // A restored draft already lives in the iframe. Update the entry without
  // remounting it and interrupting the restore operation.
  syncPersonaModeUI(mode);
});
document.addEventListener('companion:persona-handoff',()=>{
  if(route!=='manage'||manageTab!=='governance'||selfPane!=='questionnaire'){
    route='manage';manageTab='governance';selfPane='questionnaire';
  }
  switchPersonaMode('questionnaire');
});
function renderHostWorkspace(){return product.workspace("host");}
function renderAppearancePageOriginal(){
  return `<div class="settings-heading"><div><h2>外观与设置</h2></div>${chip('仅影响拓展页','lavender')}</div><section class="panel content-panel appearance-card"><div data-appearance-inline>${appearancePanel()}</div></section>`;
}
/* 每页一句用户语言说明它管什么；不再用「配置子类/读写合同」这类内部词汇。 */
const manageSubtitles={
  help:'',
  all:'按功能整理全部入口；点卡片进入主页面，点标签直接到对应分段。',
  perception:'',
  understanding:'把消息、图片与关系线索整理成可核对的理解。',
  decision:'群聊中判断何时回应、如何参与并守住边界。',
  action:'主动发起的生活、游玩、设备与空间互动。',
  contact:'角色何时主动联系，以及如何安排联系节奏。',
  output:'角色产出的内容：画面、作品与文本。',
  expression:'角色怎么说话：文字风格、语音、表情与投递方式。',
  governance:'角色人格草稿与它可以引用的世界资料。',
  identity:'只查看用户与群聊之间的连接关系。',
  'identity-people':'查看用户目录、逐人资料与私聊默认权限。',
  'identity-groups':'查看群聊目录、群内成员与成员线索。',
  'identity-access':'管理新私聊成员的默认权限。',
  'identity-feelings':'审阅角色对用户和群聊形成的关系理解。',
  memory:'查看事实、经历、来源与整理状态。',
  learning:'审核表达学习，并管理角色成长与技能。',
  models:'分配各类任务使用的模型与后台工作预算。',
  setup:'',
  host:'发现 Bot 账号、人格和会话窗口，并管理它们的绑定与运行。',
  maintenance:'查看运行诊断与排障状态。',
  phone:'',
  mobile:'',
  data:'',
  appearance:'',
};
/* 「全部功能」页的功能目录。每一项对应一个真实入口；subs 是同一页里的分段，
   直接落到工作台的具体分区，避免用户先打开页面再找标签。 */
const allFunctionsGroups=[
  ['开始与账号',[
    ['setup','rocket','开始使用','首次连接、选择对象与决定发送方式'],
    ['help','message-circle-question','我有问题','插件 Wiki、QQ 交流群、GitHub 仓库、问题反馈与二次开发指引'],
    ['host','power','账号与会话','Bot 账号、人格映射与会话窗口'],
    ['models','sliders-horizontal','模型与连接','任务模型、备用模型与后台预算'],
    ['phone','smartphone','手机使用','ADB 设备、输入方式与操作范围'],
    ['mobile','link-2','手机端连接','陪伴终端配对、网关与上报'],
    ['appearance','palette','外观与设置','主题、密度、圆角、字号与动效'],
  ]],
  ['人物与关系',[
    ['identity','network','关系网','用户与群聊之间的连接关系'],
    ['identity-people','users-round','用户','用户目录、逐人资料与私聊默认权限'],
    ['identity-groups','messages-square','群聊','群聊目录、群成员与成员线索'],
    ['identity-access','shield-check','访问规则','新私聊成员的默认权限与跨窗口递话'],
    ['identity-feelings','heart-handshake','关系与情感','角色对用户和群聊的关系理解'],
    ['memory','orbit','事实与经历','本插件事实、原话与整理策略',[
      ['记录','records'],['设置','settings']]],
  ]],
  ['对话与感知',[
    ['perception','scan-eye','感知','环境、消息与媒体来源',[
      ['环境','environment'],['模型','models'],['资讯','news'],['屏幕','screen'],
      ['余额','balance'],['召回','recall'],['注入','injection']]],
    ['understanding','brain-circuit','理解','消息、图片、文件与转发理解',[
      ['总览','overview'],['图片','image'],['视频','video'],['文件','file'],['转发','forwards']]],
    ['decision','brain','决策','群聊中何时回应、如何参与并守住边界'],
    ['action','play','行动','生活行为、社交发布与设备互动'],
    ['contact','heart-handshake','主动联系','主动契机、联系节奏与免打扰'],
    ['expression','message-square-more','表达','文字风格、语音、表情与投递',[
      ['文字与分段','text'],['语音','voice'],['表情与配图','reaction'],
      ['平台动作','platform'],['群聊表达','group']]],
  ]],
  ['生活与成长',[
    ['life:home','house','首页与小屋','生活总览、今日安排与家具入口'],
    ['life:state','activity','状态与日程','角色状态、日程、天气与位置'],
    ['life:diary','notebook-pen','日记与生活','日记、睡眠、阅读与归档',[
      ['归档','archive'],['阅读','reading'],['睡眠','sleep'],['回执','receipts']]],
    ['life:directory','armchair','家具与能力','基础生活与拓展家具目录'],
    ['life:observation','scan-eye','生活观察','角色生活轨迹与交互影响'],
    ['learning','graduation-cap','学习与反思','表达学习、成长链路、行为模仿与语义',[
      ['总览','overview'],['角色策略','strategy'],['审阅中心','review'],['成长链路','chain'],
      ['表达学习','expression'],['行为模仿','behavior'],['语义目录','semantic'],['每日复盘','reflection']]],
  ]],
  ['角色与产出',[
    ['governance','user-round','自我','角色档案、人格处理与世界知识',[
      ['角色档案','profile'],['相处资料','relationship'],['人格处理','questionnaire'],['世界知识','knowledge']]],
    ['output','shapes','产出','图像生成、作品、素材与创作'],
  ]],
  ['数据与维护',[
    ['maintenance','settings-2','治理与维护','运行诊断、缓存、效率、投递账本、提示词沙盒、上下文编辑与巡护',[
      ['诊断','diagnostics'],['缓存','cache'],['效率','efficiency'],['最近','recent'],
      ['提示词','prompts'],['投递账本','delivery-audit'],['灵性沙盒','soul-sandbox'],['上下文编辑','context-editor'],['巡护','patrol']]],
    ['data','database','资料与维护','存储、性能调优、备份与迁移',[
      ['存储','storage'],['性能调优','tuning'],['备份','backup'],['迁移','migration']]],
  ]],
];
function renderAllFunctionsPage(){
  /* 全部功能页就是「按 6.7.0 功能开关总表重做」的那一版：分组布尔开关 + 行内修改 +
     页内保存。不要再跳 catalog.html：整页导航只带页面加载时的 asset_token，
     而宿主给插件页的 asset token 只有 60 秒有效期，晚一点打开就只剩 Token 过期。 */
  return renderAllFeatureBoard();
}
/* 全部功能：以 config-editor.js 与各专题模块为文案真源，收录配置总线的全部真实布尔开关
   及常用专题/全局核心布尔开关，按 V2 功能领域归组，复合键索引避免重名覆盖；
   配置总线开关支持行内切换与按作用域分流保存，专题开关展示实时状态并一键直达编辑。 */
const allFeatureDomainOrder=[
  '跨窗口与跨群递话',
  '表达、语音与平台互动',
  '群聊参与与行为',
  '日记、睡眠与休息',
  '生活节奏与防打扰',
  'QQ 空间互动',
  '图像、穿搭与创作',
  '学习与成长',
  '用户关系与准入',
  '理解、知识与感知',
  '全局检索与预算',
  '其他功能',
];
const allFeatureDomainNotes={
  '跨窗口与跨群递话':'跨私聊与群聊向外递话、接收他人递话与发送前确认规则。',
  '表达、语音与平台互动':'文字分段与表达风格、语音朗读总闸与戳一戳互动回应开关。',
  '群聊参与与行为':'群聊话题线、氛围参考、主动插话、复读处理与互动习惯学习。',
  '日记、睡眠与休息':'每日日记、角色状态与作息入睡、休息时段回复判定与书架阅读。',
  '生活节奏与防打扰':'忙碌时回复顺延，以及主动联系总闸、节律、免打扰与各类契机开关。',
  'QQ 空间互动':'定时浏览好友动态、点赞、评论回复、生活说说与素材复核。',
  '图像、穿搭与创作':'对话生图与群图审核、角色参考图、衣柜穿搭与原生创作。',
  '学习与成长':'私聊与群聊表达学习、记忆整理策略、每日复盘及技能成长模拟。',
  '用户关系与准入':'熟人卡、跨窗口在场、新用户默认权限与未绑定陌生号婉拒。',
  '理解、知识与感知':'图片/视频/文件/网页理解、撤回转写、屏幕解读、历法感知、手机操作授权与世界知识。',
  '全局检索与预算':'插件安装全局的表情检索策略、性能调优、自动备份与每日模型预算总闸。',
  '其他功能':'来自配置但暂未归入固定分组的开关。',
};
const allFeatureDomainSections={
  '跨窗口与跨群递话':['relay'],
  '表达、语音与平台互动':['reply_expression','host_voice_poke'],
  '群聊参与与行为':['group_participation','reply_group_decision'],
  '日记、睡眠与休息':['life','library','role_state_extra'],
  '生活节奏与防打扰':['busy_gate','proactive.contact','reply_private_decision'],
  'QQ 空间互动':['qzone'],
  '图像、穿搭与创作':['image.output','image_review','quota','photo.reference','wardrobe','content.authoring'],
  '学习与成长':['expression.learning','role.growth.skills','memory_extra','self_review_extra'],
  '用户关系与准入':['person','private_access','private_access_installation','group_access','role_profile','relationship_profile'],
  '理解、知识与感知':['web_understanding','recall','screen','knowledge','device.phone','reply_understanding','perception_native_extra','host_forward_extra'],
  '全局检索与预算':['reaction','budget','plugin_global_extra'],
};
const allFeatureDomainOf=Object.fromEntries(
  Object.entries(allFeatureDomainSections).flatMap(([domain,sections])=>sections.map(section=>[section,domain]))
);
const ALL_FEATURE_INSTALLATION_SECTIONS=new Set(['proactive.contact','reaction','budget','private_access_installation','group_access']);
const ALL_FEATURE_NATIVE_EXTENSIONS=[
  {id:'live',name:'直播与表演',icon:'mic-vocal',desc:'VTube Studio、Live2D、OBS 与字幕表演',defaultBoolCount:59,detail:'cap-live'},
  {id:'reality',name:'现实触及',icon:'radio-tower',desc:'本机语音叫醒、摄像头、米家家居与手机端',defaultBoolCount:19,detail:'cap-reality'},
  {id:'together',name:'一起房间',icon:'phone',desc:'实时语音房间、一起看视频与一起读小说',defaultBoolCount:17,detail:'cap-together'},
];
const allFeaturesState={roleKey:'',ticket:0,loading:false,loaded:false,attempted:false,error:'',notice:'',sections:{},endpoints:{},draft:{},extraRows:[],extensionsMeta:[],saving:false,domain:'all',status:'all',query:''};
function pluginRelativePath(path){
  const prefix='/astrbot_plugin_private_companion/';
  return typeof path==='string'&&path.startsWith(prefix)?path.slice(prefix.length):'';
}
/* 防骚扰接口只在私聊窗口给。
 *
 * 两件事在这里收口，缺一件都会得到「未找到该路由」：
 *   1. 作用域。防骚扰是私聊入站守卫，这组接口挂在私聊 reply 路由族下；
 *      群聊 reply 路由族（group_reply_api）只注册了 status/preview/configure
 *      和表达、参与那几组，从来没有 /harassment。而群聊窗口里
 *      product.role().reply_api 是用群目标换出来的，拼上 /harassment 之后
 *      宿主匹配不到路由，请求根本没进插件——重试、刷新都是同一句话。
 *   2. 路径口径。目录给的是绝对地址（/astrbot_plugin_private_companion/host/…），
 *      页面桥要的是插件相对路径，宿主会自己补插件名。原样交过去会被拼两次，
 *      同样是「未找到该路由」。切前缀复用同一处实现，不另抄一份。
 * 不适合的作用域返回空串，决策页据此按「不适用」呈现：不露页签、不发请求。 */
function harassmentEndpoint(){
  if(product.target?.()?.scope_kind!=='private')return '';
  const route=pluginRelativePath(product.role?.()?.reply_api);
  return route?route+'/harassment':'';
}
function allFeatureFieldSpec(sectionName,field){
  const spec=window.CompanionConfigEditors?.spec?.[sectionName]||{};
  return {label:spec.labels?.[field]||field,help:spec.helps?.[field]||'',groupTitle:spec.title||sectionName};
}
function allFeatureKey(sectionName,field){
  return `${sectionName}.${field}`;
}
function allFeatureIsInstallation(sectionName,section,field){
  const layer=section?.fields?.[field]?.write_layer||section?.scope||'';
  return layer==='installation'||ALL_FEATURE_INSTALLATION_SECTIONS.has(sectionName);
}
function allFeatureRows(section,sectionName=''){
  const name=sectionName||section?.section||section?.group_id||'';
  const fields=section?.fields||{},settings=section?.settings||{};
  const specOrder=window.CompanionConfigEditors?.spec?.[name]?.order||[];
  const boolFields=Object.entries(fields)
    .filter(([field,meta])=>meta?.kind==='boolean'&&field in settings)
    .map(([field])=>field);
  const ordered=[];
  const seen=new Set();
  for(const field of specOrder){
    if(boolFields.includes(field)&&!seen.has(field)){ordered.push(field);seen.add(field);}
  }
  for(const field of boolFields.sort()){
    if(!seen.has(field)){ordered.push(field);seen.add(field);}
  }
  const endpoint=allFeaturesState.endpoints?.[name]||'';
  return ordered.map(field=>{
    const spec=allFeatureFieldSpec(name,field);
    const isInstallation=allFeatureIsInstallation(name,section,field);
    return {
      key:allFeatureKey(name,field),
      name,
      field,
      label:spec.label,
      help:spec.help,
      groupTitle:spec.groupTitle,
      endpoint,
      isInstallation,
      scopeLabel:isInstallation?'所有角色共用':'当前角色/窗口',
      editable:true,
    };
  });
}
function allFeatureIndex(){
  const index={};
  for(const [name,section] of Object.entries(allFeaturesState.sections||{})){
    for(const row of allFeatureRows(section,name))index[row.key]=row;
  }
  for(const row of (allFeaturesState.extraRows||[]))index[row.key]=row;
  return index;
}
function allFeatureGroupHeaderLinks(domain,sections){
  const links=[];
  if(domain==='跨窗口与跨群递话'&&Object.hasOwn(sections,'relay')){
    links.push({
      label:'递话目标与规则',
      title:'私聊目标、群聊白名单、确认、字数与成员权限',
      attrs:'data-go="manage" data-manage="identity-access" data-page-anchor="identity-relay"',
    });
  }
  return links;
}
function allFeatureBoardGroups(){
  const sections=allFeaturesState.sections||{};
  const buckets=new Map(allFeatureDomainOrder.map(domain=>[domain,[]]));
  const consumed=new Set();
  for(const domain of allFeatureDomainOrder){
    const preferred=allFeatureDomainSections[domain]||[];
    for(const name of preferred){
      if(!Object.hasOwn(sections,name))continue;
      consumed.add(name);
      buckets.get(domain).push(...allFeatureRows(sections[name],name));
    }
  }
  for(const name of Object.keys(sections).sort()){
    if(consumed.has(name))continue;
    const domain=allFeatureDomainOf[name]||'其他功能';
    const target=buckets.get(domain)||buckets.get('其他功能');
    target.push(...allFeatureRows(sections[name],name));
  }
  for(const extra of (allFeaturesState.extraRows||[])){
    const domain=extra.domain||allFeatureDomainOf[extra.name]||'其他功能';
    const target=buckets.get(domain)||buckets.get('其他功能');
    target.push(extra);
  }
  return allFeatureDomainOrder
    .map(domain=>({
      domain,
      note:allFeatureDomainNotes[domain]||'',
      headerLinks:allFeatureGroupHeaderLinks(domain,sections),
      rows:buckets.get(domain)||[],
    }))
    .filter(group=>group.rows.length>0);
}
function allFeatureDirty(group,field,value){
  const section=allFeaturesState.sections?.[group];
  return section?Boolean(value)!==Boolean(section.settings?.[field]):false;
}
function allFeatureDirtyCount(){
  let count=0;
  for(const [group,fields] of Object.entries(allFeaturesState.draft||{}))
    for(const [field,value] of Object.entries(fields))
      if(allFeatureDirty(group,field,value))count+=1;
  return count;
}
function allFeatureErrorText(error){
  const code=typeof error?.code==='string'?error.code:'';
  const message=typeof error?.message==='string'?error.message:'';
  const wbErrors=window.CompanionWorkbench?.errors||{};
  if(code&&wbErrors[code])return wbErrors[code];
  if(message&&wbErrors[message])return wbErrors[message];
  if(message&&!/^[a-z][a-z0-9_]{2,60}$/.test(message))return message;
  if(code&&window.CompanionProduct?.errorLabel)return window.CompanionProduct.errorLabel(code);
  if(message&&window.CompanionProduct?.errorLabel)return window.CompanionProduct.errorLabel(message);
  return '读取配置失败，请稍后重试。';
}
function updateAllFeatureSaveState(){
  const button=document.querySelector('[data-all-feature-save]');
  if(!button)return;
  const count=allFeatureDirtyCount();
  button.disabled=allFeaturesState.saving||count===0;
  button.textContent=allFeaturesState.saving?'正在保存…':count?`保存更改（${count}）`:'保存更改';
}
function extractDedicatedAllFeatureRows({replyPayload,statePayload,memoryPayload,perceptionPayload,hostOptionsPayload,selfReviewPayload,catalogPayload}){
  const extras=[];
  const seen=new Set();
  const pushRow=(row)=>{
    if(!row?.key||seen.has(row.key))return;
    seen.add(row.key);
    extras.push(row);
  };
  /* 1. 表达与回复 + 媒体理解 + 决策 (reply_api: {settings, configuration_token, ...}) */
  if(replyPayload?.settings&&typeof replyPayload.settings==='object'){
    const replyFields=replyPayload.fields&&typeof replyPayload.fields==='object'?replyPayload.fields:null;
    const metaByField=new Map((window.CompanionReplyPage?.searchEntries?.()||[]).map(item=>[item.field,item]));
    const understandingSections=new Set(['media_permissions','context_image','native_image','image_narration','video_narration','file_understanding','forwards']);
    const groupDecisionSections=new Set(['wakeup_direct','wakeup_interest','wakeup_members','group_continuation','group_debounce','wakeup_cold_group','wakeup_fatigue','group_air_guard','group_content_safety']);
    const privateDecisionSections=new Set(['private_debounce','silence_policy','private_closing']);
    for(const [field,rawValue] of Object.entries(replyPayload.settings)){
      if(replyFields&&replyFields[field]?.kind!=='boolean')continue;
      if(typeof rawValue!=='boolean')continue;
      const info=metaByField.get(field);
      if(!info?.label)continue;
      const domain=understandingSections.has(info.section)?'理解、知识与感知'
        :groupDecisionSections.has(info.section)?'群聊参与与行为'
        :privateDecisionSections.has(info.section)?'生活节奏与防打扰'
        :'表达、语音与平台互动';
      pushRow({
        key:`reply.${field}`,name:'reply_expression',field,domain,
        label:info.label,help:info.help||`${info.sectionTitle||'表达与回复'}专题开关`,
        groupTitle:info.sectionTitle||'表达与回复',
        scopeLabel:'表达/理解专题',sourceTag:'专题页',
        value:Boolean(rawValue),editable:false,
        jumpEntry:info,
      });
    }
  }
  /* 2. 角色状态与日程 (state_api) */
  if(statePayload?.settings&&typeof statePayload.settings==='object'){
    const stateEntries=window.CompanionStateMaintenance?.searchEntries?.()||[];
    for(const info of stateEntries){
      if(!(info.field in statePayload.settings)||typeof statePayload.settings[info.field]!=='boolean')continue;
      pushRow({
        key:`role_state.${info.field}`,name:'role_state_extra',field:info.field,
        domain:info.field.includes('weather')?'理解、知识与感知':'日记、睡眠与休息',
        label:info.label,help:info.help||`${info.sectionTitle||'角色状态'}专题开关`,
        groupTitle:info.sectionTitle||'角色状态',
        scopeLabel:'角色状态专题',sourceTag:'专题页',
        value:Boolean(statePayload.settings[info.field]),editable:false,
        jumpEntry:info,
      });
    }
  }
  /* 3. 原生感知 (perception_native_api) */
  if(perceptionPayload&&typeof perceptionPayload==='object'){
    const envSet=perceptionPayload.environment?.settings||{};
    const modelSet=perceptionPayload.model?.settings||{};
    const newsSet=perceptionPayload.news?.settings||{};
    const percEntries=window.CompanionNativePerceptionPage?.searchEntries?.()||[];
    for(const info of percEntries){
      const rawVal=info.field in modelSet?modelSet[info.field]
        :info.field in newsSet?newsSet[info.field]
        :info.field in envSet?envSet[info.field]:undefined;
      if(typeof rawVal!=='boolean')continue;
      pushRow({
        key:`perception_native.${info.field}`,name:'perception_native_extra',field:info.field,
        domain:'理解、知识与感知',label:info.label,help:info.help||`${info.sectionTitle||'感知'}专题开关`,
        groupTitle:info.sectionTitle||'感知',scopeLabel:'感知专题',sourceTag:'专题页',
        value:Boolean(rawVal),editable:false,jumpEntry:info,
      });
    }
  }
  /* 4. 记忆整理 (memory_api/settings: {fields, values}) */
  const memValues=memoryPayload?.values||memoryPayload?.settings;
  if(memValues&&typeof memValues==='object'){
    const memFields=memoryPayload.fields&&typeof memoryPayload.fields==='object'?memoryPayload.fields:null;
    const memEntries=new Map((window.CompanionMemorySettingsSection?.searchEntries?.()||[]).map(item=>[item.field,item]));
    for(const [field,rawValue] of Object.entries(memValues)){
      if(memFields&&memFields[field]?.kind!=='boolean')continue;
      if(typeof rawValue!=='boolean')continue;
      const info=memEntries.get(field);
      if(!info?.label)continue;
      pushRow({
        key:`memory_settings.${field}`,name:'memory_extra',field,domain:'学习与成长',
        label:info.label,help:info.help||`${info.sectionTitle||'记忆整理'}专题开关`,
        groupTitle:info.sectionTitle||'整理策略',scopeLabel:'记忆整理专题',sourceTag:'专题页',
        value:Boolean(rawValue),editable:false,jumpEntry:info,
      });
    }
  }
  /* 5. 宿主选项 (host-options: {voice_reply, poke, forward_intake}) */
  if(hostOptionsPayload&&typeof hostOptionsPayload==='object'){
    const hostEntries=window.CompanionHostOptionsPage?.searchEntries?.()||[];
    const bucketMap={
      voice_reply:hostOptionsPayload.voice_reply||hostOptionsPayload.voice,
      poke:hostOptionsPayload.poke,
      forward_intake:hostOptionsPayload.forward_intake,
    };
    for(const info of hostEntries){
      const src=bucketMap[info.group];
      if(!src||typeof src[info.field]!=='boolean')continue;
      pushRow({
        key:`host_options.${info.group}.${info.field}`,
        name:info.group==='forward_intake'?'host_forward_extra':'host_voice_poke',
        field:`${info.group}.${info.field}`,
        domain:info.group==='forward_intake'?'理解、知识与感知':'表达、语音与平台互动',
        label:info.label,help:info.help||`${info.groupTitle||'宿主选项'}全局开关`,
        groupTitle:info.groupTitle||'宿主选项',scopeLabel:'全局专题',sourceTag:'全局专题',
        value:Boolean(src[info.field]),editable:false,jumpEntry:info,
      });
    }
  }
  /* 6. 每日自我复盘 (self-review/settings) */
  if(selfReviewPayload&&typeof selfReviewPayload.enabled==='boolean'){
    pushRow({
      key:'self_review.enabled',name:'self_review_extra',field:'self_review_enabled',
      domain:'学习与成长',label:'启用每日自我复盘',
      help:'开启后角色每天从近期执行与互动记录中提炼待确认的改进建议。',
      groupTitle:'每日复盘',scopeLabel:'学习与反思专题',sourceTag:'专题页',
      value:Boolean(selfReviewPayload.enabled),editable:false,
      jumpEntry:{group:'self.review',section:'reflection',field:'self_review_enabled',label:'启用每日自我复盘',
        location:{next:'manage',tab:'learning',subtab:'reflection',root:'#selfReviewWorkspace',selector:'[data-review-enabled]'}},
    });
  }
  /* 7. 插件全局 _conf_schema.json 核心布尔开关（去重已在上面展示的 poke/segmentation/soft_limit） */
  if(Array.isArray(catalogPayload?.plugin_config)){
    const globalAllow=new Set([
      'storage.auto_backup_enabled',
      'model.fallback_on_refusal','model.streaming','runtime.enable_daily_model_hard_limit',
    ]);
    for(const item of catalogPayload.plugin_config){
      if(!globalAllow.has(item.path)||typeof item.current_value!=='boolean')continue;
      const loc=window.CompanionSearchRegistry?.pluginConfigLocation?.(item)||{next:'manage',tab:'host'};
      pushRow({
        key:`plugin_global.${item.path}`,name:'plugin_global_extra',field:item.path,
        domain:'全局检索与预算',label:item.label||item.path,
        help:item.hint||'插件全局配置项（AstrBot 插件配置 / 陪伴小屋联动）',
        groupTitle:item.section_title||'插件全局配置',scopeLabel:'插件全局配置',sourceTag:'插件配置',
        value:Boolean(item.current_value),editable:false,
        jumpEntry:{group:`plugin_config.${item.section||'global'}`,section:item.section||'global',field:item.path,label:item.label||item.path,location:loc},
      });
    }
  }
  return extras;
}
async function loadAllFeatures(){
  const roleKey=window.CompanionProduct?.scopeKey?.()||'';
  if(allFeaturesState.loading&&allFeaturesState.roleKey===roleKey)return;
  const ticket=(allFeaturesState.ticket=(allFeaturesState.ticket||0)+1);
  const roleObj=window.CompanionProduct?.role?.()||{};
  const endpoint=pluginRelativePath(roleObj.config_api);
  allFeaturesState.loading=true;allFeaturesState.attempted=true;allFeaturesState.error='';allFeaturesState.loaded=false;
  if(allFeaturesState.roleKey!==roleKey){
    allFeaturesState.roleKey=roleKey;
    allFeaturesState.sections={};
    allFeaturesState.endpoints={};
    allFeaturesState.draft={};
    allFeaturesState.extraRows=[];
    allFeaturesState.notice='';
  }
  if(manageTab==='all')paintPanel();
  try{
    if(!endpoint)throw new Error('当前角色没有配置入口');
    const requests=[window.CompanionProduct.request('GET',endpoint).then(payload=>({endpoint,payload}))];
    if(endpoint!=='config'){
      requests.push(
        window.CompanionProduct.request('GET','config')
          .then(payload=>({endpoint:'config',payload}))
          .catch(()=>null)
      );
    }
    const results=await Promise.all(requests);
    if(ticket!==allFeaturesState.ticket)return;
    const sections={},endpoints={};
    for(const result of results){
      if(!result?.payload?.sections||typeof result.payload.sections!=='object')continue;
      for(const [name,section] of Object.entries(result.payload.sections)){
        if(Object.hasOwn(sections,name))continue;
        sections[name]=section;
        endpoints[name]=result.endpoint;
      }
    }
    allFeaturesState.sections=sections;
    allFeaturesState.endpoints=endpoints;
    allFeaturesState.draft={};
    for(const [name,section] of Object.entries(sections)){
      allFeaturesState.draft[name]={};
      for(const [field,meta] of Object.entries(section.fields||{}))
        if(meta?.kind==='boolean'&&field in (section.settings||{}))
          allFeaturesState.draft[name][field]=Boolean(section.settings[field]);
    }
    /* Optional supplementary reads for dedicated workbenches & global plugin booleans:
       only fire when the role exposes dedicated APIs or when hosted() is available,
       keeping minimal /config-only callers clean and deterministic. */
    const replyPath=pluginRelativePath(roleObj.reply_api);
    const statePath=pluginRelativePath(roleObj.state_api);
    const memoryPath=pluginRelativePath(roleObj.memory_api);
    const percPath=pluginRelativePath(roleObj.perception_native_api);
    const growthPath=pluginRelativePath(roleObj.growth_api);
    const hasExtras=Boolean(replyPath||statePath||memoryPath||percPath||growthPath||window.CompanionProduct?.hosted?.());
    if(hasExtras){
      const safeGet=route=>route?window.CompanionProduct.request('GET',route).catch(()=>null):Promise.resolve(null);
      const [replyPayload,statePayload,memoryPayload,perceptionPayload,hostOptionsPayload,selfReviewPayload,catalogPayload]=await Promise.all([
        safeGet(replyPath),
        safeGet(statePath),
        safeGet(memoryPath?`${memoryPath}/settings`:''),
        safeGet(percPath),
        safeGet(window.CompanionProduct?.hosted?.()?'host-options':''),
        safeGet(growthPath?`${growthPath}/self-review/settings`:''),
        typeof ensureSearchCatalog==='function'?ensureSearchCatalog().catch(()=>null):safeGet(window.CompanionProduct?.hosted?.()?'search/catalog':''),
      ]);
      if(ticket!==allFeaturesState.ticket)return;
      allFeaturesState.extraRows=extractDedicatedAllFeatureRows({
        replyPayload,statePayload,memoryPayload,perceptionPayload,hostOptionsPayload,selfReviewPayload,catalogPayload,
      });
      if(Array.isArray(catalogPayload?.native_extensions)){
        allFeaturesState.extensionsMeta=catalogPayload.native_extensions;
      }
    }else{
      allFeaturesState.extraRows=[];
    }
    allFeaturesState.loaded=true;
  }catch(error){
    if(ticket===allFeaturesState.ticket)allFeaturesState.error=allFeatureErrorText(error);
  }
  finally{
    if(ticket===allFeaturesState.ticket){
      allFeaturesState.loading=false;
      if(manageTab==='all')paintPanel();
    }
  }
}
async function saveAllFeatures(){
  const {roleKey,ticket}=allFeaturesState;
  const isCurrent=()=>allFeaturesState.ticket===ticket&&
    (window.CompanionProduct?.scopeKey?.()||'')===roleKey;
  if(allFeaturesState.saving||!isCurrent())return;
  const fallbackEndpoint=pluginRelativePath(window.CompanionProduct?.role?.()?.config_api);
  const pending=[];
  for(const [group,fields] of Object.entries(allFeaturesState.draft||{})){
    const changes={};
    for(const [field,value] of Object.entries(fields))
      if(allFeatureDirty(group,field,value))changes[field]=Boolean(value);
    const targetEndpoint=allFeaturesState.endpoints?.[group]||fallbackEndpoint;
    if(Object.keys(changes).length&&targetEndpoint)
      pending.push({group,changes,endpoint:targetEndpoint,section:allFeaturesState.sections[group]});
  }
  if(!pending.length)return;
  allFeaturesState.saving=true;allFeaturesState.notice='';allFeaturesState.error='';
  updateAllFeatureSaveState();
  try{
    for(const {group,changes,endpoint,section} of pending){
      if(!isCurrent())return;
      const key=(globalThis.crypto?.randomUUID?.()||`${Date.now()}-${Math.random()}`).replace(/-/g,'');
      const saved=await window.CompanionProduct.request('POST',endpoint+'/configure',{
        section:group,operation_key:key,edit_token:section.edit_token,changes});
      if(!isCurrent())return;
      if(section.settings)Object.assign(section.settings,changes);
      const nextToken=saved?.result?.edit_token||saved?.edit_token||'';
      if(nextToken)section.edit_token=nextToken;
    }
    allFeaturesState.notice='已保存';
    await loadAllFeatures();
  }catch(error){
    if(isCurrent()){
      allFeaturesState.error=allFeatureErrorText(error);
      if(manageTab==='all')paintPanel();
    }
  }
  finally{allFeaturesState.saving=false;updateAllFeatureSaveState();}
}
function allFeatureRowIsOn(row){
  return row.editable===false?Boolean(row.value):Boolean(allFeaturesState.draft?.[row.name]?.[row.field]);
}
let allFeaturePreparedCache=null;
let allFeatureFilterTimer=0;
function allFeatureFuzzyFilter(rows,rawQuery){
  const query=String(rawQuery??'').trim();
  if(!query)return rows.map(row=>({row,reason:'',matchedTerms:[]}));
  const engine=window.CompanionSearchEngine;
  if(engine&&typeof engine.prepare==='function'&&typeof engine.search==='function'){
    const sig=rows.map(r=>`${r.key}\u0001${r.label}`).join('\u0000');
    let prepared=allFeaturePreparedCache&&allFeaturePreparedCache.engine===engine&&allFeaturePreparedCache.sig===sig
      ?allFeaturePreparedCache.prepared:null;
    if(!prepared){
      prepared=engine.prepare(rows,{
        getTitle:r=>r.label,
        getDesc:r=>r.help,
        getKey:r=>`${r.field} ${r.key}`,
        getAliases:r=>[r.groupTitle,r.domain,r.scopeLabel,r.sourceTag].filter(Boolean),
        getGroup:r=>r.domain||r.groupTitle||'',
      });
      allFeaturePreparedCache={engine,sig,prepared};
    }
    return engine.search(prepared,query).map(hit=>({
      row:hit.item,
      reason:hit.reason||'',
      matchedTerms:hit.matchedTerms||[],
    }));
  }
  const norm=normalizeSearchText(query);
  const terms=norm.split(/[\s,，;；、\/|]+/).filter(Boolean);
  return rows.filter(row=>{
    const hay=normalizeSearchText([row.label,row.help,row.field,row.key,row.groupTitle,row.scopeLabel,row.domain,row.name].join(' '));
    return terms.every(term=>hay.includes(term));
  }).map(row=>({row,reason:'',matchedTerms:terms}));
}
function allFeatureHighlight(text,matchedTerms){
  const engine=window.CompanionSearchEngine;
  if(engine&&typeof engine.highlight==='function')return engine.highlight(text,matchedTerms,escapeHTML);
  const raw=String(text??'');
  const terms=(Array.isArray(matchedTerms)?matchedTerms:[]).filter(Boolean);
  if(!terms.length)return escapeHTML(raw);
  const escRe=s=>String(s).replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  const pattern=new RegExp(`(${terms.map(escRe).join('|')})`,'gi');
  return raw.split(pattern).map((part,idx)=>idx%2?`<mark>${escapeHTML(part)}</mark>`:escapeHTML(part)).join('');
}
let allFeatureExtPreparedCache={engine:null,prepared:null};
function renderAllFeatureExtensionsStrip(rawQuery=''){
  const norm=s=>typeof normalizeSearchText==='function'?normalizeSearchText(s):String(s??'').normalize('NFKC').toLocaleLowerCase();
  const extMeta=new Map((allFeaturesState.extensionsMeta||[]).map(item=>[item.id,item]));
  const query=norm(rawQuery).trim();
  const engine=window.CompanionSearchEngine;
  let fuzzyMatchedExtIds=null;
  if(query&&engine&&typeof engine.prepare==='function'&&typeof engine.search==='function'){
    if(allFeatureExtPreparedCache.engine!==engine||!allFeatureExtPreparedCache.prepared){
      allFeatureExtPreparedCache={
        engine,
        prepared:engine.prepare(ALL_FEATURE_NATIVE_EXTENSIONS,{getTitle:x=>x.name,getDesc:x=>x.desc,getKey:x=>x.id}),
      };
    }
    fuzzyMatchedExtIds=new Set(engine.search(allFeatureExtPreparedCache.prepared,rawQuery,{limit:ALL_FEATURE_NATIVE_EXTENSIONS.length}).map(h=>h.item.id));
  }
  const cards=ALL_FEATURE_NATIVE_EXTENSIONS.map(ext=>{
    const meta=extMeta.get(ext.id);
    const boolCount=meta?.bool_count||ext.defaultBoolCount;
    const runtimeExt=window.CompanionProduct?.extension?.(ext.id);
    const statusText=runtimeExt?.state?window.CompanionProduct?.statusLabel?.(runtimeExt.state)||'可配置':'专属面板';
    const matchesQuery=!query||norm(`${ext.name} ${ext.id} ${ext.desc}`).includes(query)
      ||Boolean(fuzzyMatchedExtIds?.has(ext.id));
    if(query&&!matchesQuery)return '';
    return `<button type="button" class="all-feature-ext-card" data-detail="${escapeHTML(ext.detail)}">
      <span class="all-feature-ext-icon" aria-hidden="true">${I(ext.icon)}</span>
      <span class="all-feature-ext-body">
        <strong>${escapeHTML(ext.name)}</strong>
        <small>${escapeHTML(ext.desc)}</small>
        <span class="all-feature-ext-meta"><span class="all-feature-ext-count">${boolCount} 项开关</span><span class="all-feature-ext-status">${escapeHTML(statusText)}</span><span class="all-feature-open-hint">打开配置 ↗</span></span>
      </span>
    </button>`;
  }).filter(Boolean).join('');
  if(!cards)return '';
  const totalExtBools=ALL_FEATURE_NATIVE_EXTENSIONS.reduce((sum,ext)=>sum+(extMeta.get(ext.id)?.bool_count||ext.defaultBoolCount),0);
  const extCount=ALL_FEATURE_NATIVE_EXTENSIONS.length;
  return `<section class="all-feature-extensions" aria-label="原生扩展独立设置">
    <header><div><b>原生扩展功能</b><p>${extCount} 项原生扩展共含 ${totalExtBools} 个细项开关，各自在专属面板管理，不计入上方功能开关总数。</p></div><small>${extCount} 项扩展</small></header>
    <div class="all-feature-ext-grid">${cards}</div>
  </section>`;
}
function renderAllFeatureSectionsMarkup(board,domain,status,rawQuery){
  const domainHit=row=>domain==='all'||row.domain===domain;
  const statusHit=row=>status==='all'||(status==='enabled'?allFeatureRowIsOn(row):!allFeatureRowIsOn(row));
  const query=String(rawQuery??'').trim();
  const tiersApi=window.CompanionConfigTiers||null;
  const activeTier=tiersApi?.getTier?.()||'expert';
  const tierEvalByKey=new Map();
  const baseRows=board.flatMap((group,index)=>group.rows
    .map(row=>({...row,domain:group.domain,groupIndex:index}))
    .filter(row=>domainHit(row)&&statusHit(row)));
  const rawHits=allFeatureFuzzyFilter(baseRows,query);
  const hits=rawHits.filter(hit=>{
    if(!tiersApi||activeTier==='expert')return true;
    const row=hit.row;
    const isDirty=row.editable!==false&&allFeatureDirty(row.name,row.field,allFeatureRowIsOn(row));
    const evalResult=tiersApi.evaluateFieldVisibility({
      tier:activeTier,
      group:row.name,
      field:row.field,
      isDirty,
      searchQuery:query,
      matchesSearch:Boolean(query),
    });
    tierEvalByKey.set(row.key,evalResult);
    return evalResult.visible;
  });
  const hitMap=new Map(hits.map((h,rank)=>[h.row.key,{...h,rank}]));
  const visibleBoard=board.map((group,index)=>{
    const matchedRows=group.rows
      .map(row=>({...row,domain:group.domain}))
      .filter(row=>hitMap.has(row.key))
      .map(row=>({row,hit:hitMap.get(row.key)}));
    if(query)matchedRows.sort((a,b)=>a.hit.rank-b.hit.rank);
    return {...group,index,matchedRows};
  }).filter(group=>group.matchedRows.length>0);

  if(!visibleBoard.length){
    const emptyHtml=query
      ?`<div class="all-functions-empty" role="status">
          <p>在当前「全部功能」开关中未找到「<strong>${escapeHTML(query)}</strong>」。</p>
          <div class="all-functions-empty-actions">
            <button type="button" class="button small" data-all-feature-clear-filter>清空筛选</button>
            <button type="button" class="button small primary" data-all-feature-global-search>带此词搜全站配置</button>
          </div>
        </div>`
      :`<div class="all-functions-empty" role="status"><p>没有符合当前筛选条件的功能开关。</p>${tiersApi&&activeTier!=='expert'?'<div class="all-functions-empty-actions"><button type="button" class="button small primary" data-cfg-tier="expert">切到专家实验室查看全部</button></div>':''}</div>`;
    return {markup:emptyHtml+renderAllFeatureExtensionsStrip(query),visibleCount:0};
  }

  const sections=visibleBoard.map(({domain:domName,note,headerLinks,matchedRows,index})=>{
    const id='all-feature-'+index;
    const headerLinkMarkup=(headerLinks||[]).map(link=>
      `<button type="button" class="all-feature-header-link" ${link.attrs} title="${escapeHTML(link.title||link.label)}"><span>${escapeHTML(link.label)}</span>${I('arrow-up-right')}</button>`
    ).join('');
    const rowsHtml=matchedRows.map(({row,hit})=>{
      const checked=allFeatureRowIsOn(row);
      const dirty=row.editable!==false&&allFeatureDirty(row.name,row.field,checked);
      const terms=hit?.matchedTerms||[];
      const reasonBadge=hit?.reason?`<span class="all-feature-match-badge">${escapeHTML(hit.reason)}</span>`:'';
      const tierEval=tierEvalByKey.get(row.key);
      const tierBadge=tiersApi&&tierEval&&(tierEval.pinnedByDirty||tierEval.penetratedBySearch)
        ?tiersApi.renderTierBadge(tierEval.fieldTier,{
          dirtyPinned:tierEval.pinnedByDirty,
          penetrated:tierEval.penetratedBySearch,
          compact:true,
        })
        :'';
      const labelHtml=allFeatureHighlight(row.label,terms);
      const fieldHtml=allFeatureHighlight(row.field,terms);
      const helpHtml=row.help?`<small>${allFeatureHighlight(row.help,terms)}</small>`:'';
      if(row.editable===false){
        return `<div class="all-feature-row all-feature-row-external${checked?' is-on':' is-off'}" data-all-feature-key="${escapeHTML(row.key)}">
          <span class="all-feature-indicator" aria-label="${checked?'已开启':'已关闭'}" title="此项由专题页管理，点击右侧直达编辑"><span class="all-feature-indicator-dot" aria-hidden="true"></span></span>
          <button type="button" class="all-feature-copy" data-all-feature-jump-setting="${escapeHTML(row.key)}">
            <strong>${labelHtml}${tierBadge}${reasonBadge}</strong><code>${fieldHtml}</code>${helpHtml}
            <span class="all-feature-meta"><span class="all-feature-state">${checked?'已开启':'已关闭'}</span><span class="all-feature-source-badge">${escapeHTML(row.scopeLabel||'专题页')}</span><span class="all-feature-open-hint">前往调整 ›</span></span>
          </button></div>`;
      }
      return `<div class="all-feature-row${checked?' is-on':' is-off'}${dirty?' is-dirty':''}" data-all-feature-key="${escapeHTML(row.key)}">
        <label class="all-feature-toggle" aria-label="${escapeHTML(row.label)}"><input type="checkbox" data-all-feature-toggle data-all-feature-group="${escapeHTML(row.name)}" data-all-feature-field="${escapeHTML(row.field)}" ${checked?'checked':''}><span class="all-feature-toggle-visual" aria-hidden="true"></span></label>
        <button type="button" class="all-feature-copy" data-all-feature-open="${escapeHTML(row.name)}" data-all-feature-open-field="${escapeHTML(row.field)}">
          <strong>${labelHtml}${tierBadge}${reasonBadge}</strong><code>${fieldHtml}</code>${helpHtml}
          <span class="all-feature-meta"><span class="all-feature-state">${checked?'已开启':'已关闭'}</span><span class="all-feature-scope">${escapeHTML(row.scopeLabel||'当前角色/窗口')}</span><span class="all-feature-open-hint">查看配置 ›</span></span>
        </button></div>`;
    }).join('');
    return `<section class="all-feature-domain" id="${id}">
      <header><div><b>${escapeHTML(domName)}</b>${note?`<p>${escapeHTML(note)}</p>`:''}</div><div class="all-feature-domain-tools">${headerLinkMarkup}<small>${matchedRows.length} 项</small></div></header>
      <div class="all-feature-list">${rowsHtml}</div></section>`;
  }).join('');
  return {markup:sections+renderAllFeatureExtensionsStrip(query),visibleCount:hits.length};
}
function renderAllFeatureBoard(){
  const currentRoleKey=window.CompanionProduct?.scopeKey?.()||'';
  if(allFeaturesState.loaded&&allFeaturesState.roleKey&&currentRoleKey&&allFeaturesState.roleKey!==currentRoleKey){
    allFeaturesState.loaded=false;allFeaturesState.attempted=false;
  }
  if(!allFeaturesState.loaded&&!allFeaturesState.loading&&!allFeaturesState.attempted)setTimeout(loadAllFeatures,0);
  const dirtyCount=allFeatureDirtyCount();
  const head=`<header class="all-functions-head"><div><p class="eyebrow">配置与功能</p><h1>全部功能</h1>
    <p>按功能领域整理配置总线与各专题页的全部核心布尔开关（含当前角色/窗口与安装全局开关）；总线开关支持行内切换与页内保存，专题开关实时显示状态并一键直达编辑。</p></div>
    <div class="all-functions-actions">${button('回到小屋','data-shell-home','small')}
      ${button('重新读取','data-all-feature-reload','small')}
      ${button(dirtyCount?`保存更改（${dirtyCount}）`:'保存更改',`data-all-feature-save ${dirtyCount?'':'disabled'}`,'small primary')}</div></header>`;
  if(allFeaturesState.loading&&!allFeaturesState.loaded)
    return `<div class="all-functions-page">${head}<div class="all-functions-loading" role="status">正在读取全部配置…</div></div>`;
  if(allFeaturesState.error)
    return `<div class="all-functions-page">${head}<div class="all-functions-error" role="alert">${escapeHTML(allFeaturesState.error)}<button type="button" class="button small" data-all-feature-reload>重新读取</button></div></div>`;
  const board=allFeatureBoardGroups();
  const domainNames=[...new Set(board.map(group=>group.domain))];
  const domain=allFeaturesState.domain&&domainNames.includes(allFeaturesState.domain)?allFeaturesState.domain:'all';
  const status=allFeaturesState.status||'all';
  const query=String(allFeaturesState.query||'');
  const allRows=board.flatMap(group=>group.rows.map(row=>({...row,domain:group.domain})));
  const enabledCount=allRows.filter(allFeatureRowIsOn).length;
  const disabledCount=allRows.length-enabledCount;
  const domainCounts=Object.fromEntries(domainNames.map(name=>[name,allRows.filter(row=>row.domain===name).length]));
  const statusCounts={all:allRows.length,enabled:enabledCount,disabled:disabledCount};
  const summary=`<div class="all-functions-summary">
    <section class="all-functions-summary-card is-on"><span>已开启</span><b>${enabledCount} / ${allRows.length}</b><small>当前功能开关</small></section>
    <section class="all-functions-summary-card"><span>未保存</span><b>${dirtyCount}</b><small>${dirtyCount?'保存后按作用域写入':'与已保存一致'}</small></section>
    <section class="all-functions-summary-card"><span>功能领域</span><b>${domainNames.length}</b><small>按使用场景分组</small></section></div>`;
  const domainChips=[['all','全部领域',allRows.length],...domainNames.map(name=>[name,name,domainCounts[name]])]
    .map(([id,label,count])=>`<button type="button" class="all-functions-chip${domain===id?' is-active':''}" data-all-feature-domain="${escapeHTML(id)}" aria-pressed="${domain===id}"><span>${escapeHTML(label)}</span><small>${count}</small></button>`).join('');
  const statusChips=[['all','全部状态'],['enabled','已开启'],['disabled','已关闭']]
    .map(([id,label])=>`<button type="button" class="all-functions-chip${status===id?' is-active':''}" data-all-feature-status="${id}" aria-pressed="${status===id}"><span>${label}</span><small>${statusCounts[id]}</small></button>`).join('');
  const {markup:resultsMarkup,visibleCount}=renderAllFeatureSectionsMarkup(board,domain,status,query);
  const nav=board.map(({domain:domName},index)=>`<button type="button" data-all-feature-jump="all-feature-${index}">${escapeHTML(domName)}</button>`).join('');
  return `<div class="all-functions-page">${head}
    ${allFeaturesState.notice?`<p class="all-functions-notice" role="status">${escapeHTML(allFeaturesState.notice)}</p>`:''}
    ${summary}
    <div class="all-functions-filter">
      <div class="all-functions-filter-line"><span>功能领域</span><div class="all-functions-chips">${domainChips}</div></div>
      <div class="all-functions-filter-line"><span>当前状态</span><div class="all-functions-chips">${statusChips}</div></div>
      <div class="all-functions-search"><label for="allFeatureFilterInput">筛选功能</label>
        <input id="allFeatureFilterInput" type="search" data-all-feature-filter value="${escapeHTML(query)}" placeholder="功能名、说明、别名、拼音或字段键…" autocomplete="off" />
        <button type="button" class="button small all-functions-search-clear" data-all-feature-clear-filter ${query.trim()?'':'hidden'}>清空</button>
        <small data-all-feature-count>${visibleCount} 项</small></div>
    </div>
    <nav class="all-functions-section-nav" aria-label="功能领域">${nav}</nav>
    <div id="allFeatureResultsHost" class="all-functions-results-host">${resultsMarkup}</div>
  </div>`;
}
function openAllFeatureDetail(group, field=''){
  const section=allFeaturesState.sections?.[group];
  if(!section)return;
  const spec=window.CompanionConfigEditors?.spec?.[group]||{};
  const title=spec.title||group;
  const id='allFeatureDetailWorkspace';
  const body=`<p class="all-feature-detail-note">${escapeHTML(spec.note||'修改后会回到「全部功能」页显示；复杂字段在下方完整配置中编辑。')}</p>`
    +configEditors(id,[group],title);
  if(!openDetailDialog(title,body))return;
  document.querySelector?.('#detailDialog')?.classList?.add('detail-dialog-settings');
  const targetSection=field?(spec.sections||[]).find(item=>Array.isArray(item.fields)&&item.fields.includes(field)):null;
  const views=targetSection?.id?{[group]:{initialSection:targetSection.id}}:{};
  allFeatureDialogMount?.unmount?.();
  allFeatureDialogMount=mountConfigEditor(id,[group],views);
  if(allFeatureDialogMount)configEditorMounts.push(allFeatureDialogMount);
  if(field){
    if(targetSection?.id)allFeatureDialogMount?.selectSection?.(targetSection.id);
    const scrollToField=(attempt=0)=>{
      const safe=globalThis.CSS?.escape?.(field)||field.replace(/["\\]/g,'\\$&');
      const row=document.querySelector(`#${id} [data-wb-field="${safe}"], #${id} [data-wb-row="${safe}"], #${id} [data-config-field="${safe}"], #${id} [name="${safe}"]`);
      if(row){
        if(row.closest?.('[hidden]')){
          if(targetSection?.id)allFeatureDialogMount?.selectSection?.(targetSection.id);
        }else{
          row.scrollIntoView?.({block:'center',behavior:'smooth'});
          return;
        }
      }
      if(attempt<15&&document.querySelector(`#${id}`))setTimeout(()=>scrollToField(attempt+1),80);
    };
    requestAnimationFrame(()=>scrollToField());
  }
}

function scheduleAllFeatureFilter(value){
  if(typeof clearTimeout==='function')clearTimeout(allFeatureFilterTimer);
  if(typeof setTimeout!=='function'){filterAllFeatures(value);return;}
  allFeatureFilterTimer=setTimeout(()=>{allFeatureFilterTimer=0;filterAllFeatures(value);},90);
  allFeatureFilterTimer?.unref?.();
}
function filterAllFeatures(value){
  if(typeof clearTimeout==='function')clearTimeout(allFeatureFilterTimer);
  allFeatureFilterTimer=0;
  allFeaturesState.query=String(value??'');
  const board=allFeatureBoardGroups();
  const domainNames=[...new Set(board.map(group=>group.domain))];
  const domain=allFeaturesState.domain&&domainNames.includes(allFeaturesState.domain)?allFeaturesState.domain:'all';
  const status=allFeaturesState.status||'all';
  const {markup,visibleCount}=renderAllFeatureSectionsMarkup(board,domain,status,allFeaturesState.query);
  const host=document.querySelector?.('#allFeatureResultsHost');
  if(host){
    host.innerHTML=markup;
    if(typeof icons==='function')icons();
  }
  const count=document.querySelector?.('[data-all-feature-count]');
  if(count)count.textContent=`${visibleCount} 项`;
  const clearBtn=document.querySelector?.('[data-all-feature-clear-filter]');
  if(clearBtn)clearBtn.hidden=!allFeaturesState.query.trim();
}
/* 分发表只保留 manageTabs 里的十六个页签。
   growth/base/state/reply/preferences 五个死键已删——它们既不在侧栏、
   也不被 configLink() 指向，留着只会让旧深链接渲染出重复页。
   renderRoleState 由状态页、生活挂历与主动联系页挂载；renderReply 由表达页挂载，
   其中的群聊回应分区通过同一适配器单独挂到决策页。
   它们的宿主仍在使用，不要随已清理的旧路由入口一起删除。 */
/* 2026-09-29 整理：除「首页」与「模型与连接」外，各页内容暂时清空，
   等待按新设计稿逐页重排。原实现整份备份于
   data/companion_v2_page_backups/20260929-before-page-clear/（插件扫描目录之外）。
   清空方式：原渲染函数整体更名保留（*Original），页签、manageSubtitles、
   mountConfigEditor 挂载链与页面模块原样保留——恢复时把函数名换回即可。 */
function clearedConsole(label){
  return consoleSections([[label,'这一页的内容已暂时清空，等待按新设计稿重排。',
    `<div class="console-note-inline">${I('info')}<span>原功能已完整备份，可随时恢复；当前请使用小屋首页与模型与连接页。</span></div>`]]);
}
function clearedNote(){
  return `<div class="console-note-inline" style="margin:18px 0">${I('info')}<span>这一页的内容已暂时清空，等待按新设计稿重排；原功能已完整备份，可随时恢复。</span></div>`;
}
/* 2026-09-30 接回：内容清空期间这一页只渲染一句占位，实现整体保留在 renderPerceptionOriginal。挂载点与挂载链从未动过，所以换回名字即可恢复。 */
function renderPerception(){return renderPerceptionOriginal();}
function renderUnderstanding(){
  const guide=pageNeedsTarget('理解设置');
  if(guide)return `<div class="understanding-page">${guide}</div>`;
  return `<div id="understandingPage" class="understanding-page" data-understanding-page data-understanding-active="overview" aria-label="图片、视频与文件理解">
    <nav class="understanding-tabs" role="tablist" aria-label="理解类型">
      <button type="button" role="tab" aria-selected="true" data-understanding-tab="overview">${I('layout-grid')}总览</button>
      <button type="button" role="tab" aria-selected="false" data-understanding-tab="image">${I('image')}图片理解</button>
      <button type="button" role="tab" aria-selected="false" data-understanding-tab="video">${I('video')}视频理解</button>
      <button type="button" role="tab" aria-selected="false" data-understanding-tab="file">${I('file-text')}文件理解</button>
      <button type="button" role="tab" aria-selected="false" data-understanding-tab="web">${I('globe')}网页理解</button>
      <button type="button" role="tab" aria-selected="false" data-understanding-tab="forwards">${I('corner-up-right')}合并转发</button>
      <span class="understanding-tabs-scope">窗口配置 · 角色许可</span>
    </nav>
    <section class="understanding-panel" role="tabpanel" data-understanding-panel="overview">
      <div class="understanding-stats" data-understanding-stats="overview" aria-live="polite"></div>
      <div class="understanding-shortcuts">
        <button type="button" class="understanding-shortcut" data-go="manage" data-manage="decision">
          <span><strong>群聊回应理解</strong><small>调整群聊唤醒、旁听与回应判断</small></span>${I('arrow-up-right')}
        </button>
        <button type="button" class="understanding-shortcut" data-go="manage" data-manage="identity">
          <span><strong>关系站位</strong><small>查看角色与私聊、群聊成员关系</small></span>${I('arrow-up-right')}
        </button>
        <button type="button" class="understanding-shortcut" data-understanding-scroll="permissions">
          <span><strong>角色级理解许可</strong><small>定位到下方私聊与群聊许可开关</small></span>${I('arrow-up-right')}
        </button>
      </div>
      <section id="understandingPermissions" class="understanding-permissions" aria-label="适用范围">
        <header class="understanding-panel-heading">
          <div><span>角色级默认</span><h3>适用范围</h3></div>
          <span class="understanding-scope-badge">角色级 · 与角色共用</span>
        </header>
        <div data-understanding-editor-slot="overview"><div id="contextImageWorkspace" class="understanding-editor-workspace"></div></div>
      </section>
    </section>
    <section class="understanding-panel" role="tabpanel" data-understanding-panel="image" hidden>
      <div class="understanding-stats" data-understanding-stats="image" aria-live="polite"></div>
      <div data-understanding-editor-slot="image"></div>
      <div class="cep-slot-host" data-cep-slot="understanding.image" hidden></div>
      <div id="layeredImageHostWorkspace" class="understanding-forward-workspace"></div>
      <div class="understanding-shortcuts understanding-shortcuts-two">
        <button type="button" class="understanding-shortcut" data-go="manage" data-manage="decision">
          <span><strong>身份与现实承诺护栏</strong><small>管理看图与现实承诺的安全边界</small></span>${I('arrow-up-right')}
        </button>
        <button type="button" class="understanding-shortcut" data-go="manage" data-manage="models">
          <span><strong>识图模型</strong><small>配置图像理解与视觉转述路由</small></span>${I('arrow-up-right')}
        </button>
      </div>
    </section>
    <section class="understanding-panel" role="tabpanel" data-understanding-panel="video" hidden>
      <div class="understanding-stats" data-understanding-stats="video" aria-live="polite"></div>
      <div data-understanding-editor-slot="video"></div>
      <div class="cep-slot-host" data-cep-slot="understanding.video" hidden></div>
      <div class="understanding-shortcuts understanding-shortcuts-one">
        <button type="button" class="understanding-shortcut" data-go="manage" data-manage="models">
          <span><strong>视频转述模型</strong><small>配置原生视频理解与抽帧视觉模型</small></span>${I('arrow-up-right')}
        </button>
      </div>
    </section>
    <section class="understanding-panel" role="tabpanel" data-understanding-panel="file" hidden>
      <div class="understanding-stats" data-understanding-stats="file" aria-live="polite"></div>
      <div data-understanding-editor-slot="file"></div>
      <div class="cep-slot-host" data-cep-slot="understanding.file" hidden></div>
    </section>
    <section class="understanding-panel" role="tabpanel" data-understanding-panel="web" hidden>
      <div class="understanding-stats" data-understanding-stats="web" aria-live="polite"></div>
      <div data-understanding-editor-slot="web">${configEditors('webUnderstandingWorkspace',['web_understanding'],'网页理解')}</div>
      <div class="cep-slot-host" data-cep-slot="understanding.web" hidden></div>
    </section>
    <section class="understanding-panel" role="tabpanel" data-understanding-panel="forwards" hidden>
      <div class="understanding-stats understanding-stats-compact" data-understanding-stats="forwards" aria-live="polite"></div>
      <section class="understanding-card understanding-forward-window-card" aria-label="当前窗口合并转发改写">
        <header class="understanding-panel-heading">
          <div><span>当前窗口</span><h3>合并转发改写开关</h3></div>
          <span class="understanding-scope-badge">可按窗口覆盖 · 可继承角色默认</span>
        </header>
        <div data-understanding-editor-slot="forwards"></div>
      </section>
      <div id="forwardIntakeWorkspace" class="understanding-forward-workspace"></div>
      <div class="understanding-shortcuts understanding-shortcuts-one">
        <button type="button" class="understanding-shortcut understanding-host-link" data-go="manage" data-manage="host">
          <span><strong>账号与会话</strong><small>检查宿主连接、V2 初始化与运行状态</small></span>${I('arrow-up-right')}
        </button>
      </div>
    </section>
  </div>`;
}
/* 2026-09-30 接回：内容清空期间这一页只渲染一句占位，实现整体保留在 renderDecisionOriginal。挂载点与挂载链从未动过，所以换回名字即可恢复。 */
function renderDecision(){return `<section id="decisionWorkspace" class="decision-workspace" aria-label="决策与对话上下文">${consoleLoading('正在读取当前角色…')}</section>`;}
/* 2026-09-30 接回：内容清空期间这一页只渲染一句占位，实现整体保留在 renderActionOriginal。挂载点与挂载链从未动过，所以换回名字即可恢复。 */
function renderAction(){return renderActionOriginal();}
/* 2026-09-30 接回：内容清空期间这一页只渲染一句占位，实现整体保留在 renderOutputOriginal。挂载点与挂载链从未动过，所以换回名字即可恢复。 */
function renderOutput(){return renderOutputOriginal();}
/* 2026-09-30 接回：内容清空期间这一页只渲染一句占位，实现整体保留在 renderExpressionOriginal。挂载点与挂载链从未动过，所以换回名字即可恢复。 */
function renderExpression(){return renderExpressionOriginal();}
/* 2026-09-30 接回：内容清空期间这一页只渲染一句占位，实现整体保留在 renderGovernanceOriginal。挂载点与挂载链从未动过，所以换回名字即可恢复。 */
function renderGovernance(){return renderGovernanceOriginal();}
/* 关系管理拆成三个真正的页面：
 *
 * - 关系网只负责连接图；
 * - 用户负责用户目录、逐人资料和私聊默认规则；
 * - 群聊负责群目录、群内成员和成员线索。
 *
 * 旧的 renderIdentityPageOriginal 保留给兼容审计和旧深链接使用，但不再作为
 * 「关系网」正文渲染。这样父级工作区不会把三种目录、访问规则和关系记忆
 * 全部压进一个长页面；每个入口通过 workspace tab 只挂载自己的面板。 */
function renderIdentityWorkspacePage(tab){
  const workspace=product.workspace('identity', tab);
  return workspace||`<div class="page-guide">${I('info')}<div><h2>${({network:'关系网',people:'用户',groups:'群聊'}[tab]||'关系管理')}</h2><p>角色与会话目录暂未读到，这个页面暂时无法加载。</p></div><div class="dialog-actions"><button class="button small" type="button" data-workspace-retry>重新读取</button><button class="button small" type="button" data-go="manage" data-manage="host">账号与会话</button></div></div>`;
}
function renderIdentityPage(){return renderIdentityWorkspacePage('network');}
function renderIdentityPeoplePage(){
  return `<div class="identity-directory-page identity-people-page">${renderIdentityWorkspacePage('people')}</div>`;
}
const NONWL_POLICY_LABELS={
  off:'严格遵循白名单（默认）',
  admin_split_voice:'管理员触发：仅分段与语音',
  admin_full_companion:'管理员触发：完整陪伴（推荐）',
};
let cachedNonwlGroupPolicy='off';
function syncNonwlGroupPolicyCache(status){
  const val=status?.settings?.non_whitelisted_policy;
  if(typeof val==='string'&&Object.hasOwn(NONWL_POLICY_LABELS,val)){
    cachedNonwlGroupPolicy=val;
    const el=$('#identityGroupsNonwlPolicy');
    if(el)el.textContent=NONWL_POLICY_LABELS[val];
  }
}
function refreshIdentityGroupsNonwlSummary(){
  const labelEl=$('#identityGroupsNonwlPolicy');
  if(!labelEl)return;
  labelEl.textContent=NONWL_POLICY_LABELS[cachedNonwlGroupPolicy]||NONWL_POLICY_LABELS.off;
  if(typeof product?.request!=='function')return;
  Promise.resolve(product.request('GET','config',{sections:'group_access'})).then(payload=>{
    syncNonwlGroupPolicyCache(payload?.sections?.group_access);
  }).catch(()=>{});
}
function renderIdentityGroupsPage(){
  const summary=`<aside class="identity-nonwl-summary" role="status" aria-label="非白名单群策略摘要"><div class="identity-nonwl-summary-copy"><span>未加入白名单群目标的群聊当前策略：</span><strong id="identityGroupsNonwlPolicy">${escapeHTML(NONWL_POLICY_LABELS[cachedNonwlGroupPolicy]||NONWL_POLICY_LABELS.off)}</strong></div><button type="button" class="identity-nonwl-summary-jump" data-go="manage" data-manage="identity-access" data-page-anchor="identity-nonwl-groups">前往「访问规则」调整 →</button></aside>`;
  return `<div class="identity-directory-page identity-groups-page">${summary}${renderIdentityWorkspacePage('groups')}</div>`;
}
function renderIdentityAccessPage(){
  return pageSections('访问规则','管理新私聊成员的默认权限、未加白名单的私聊与群聊规则，以及跨窗口与跨群递话。',[
    ['私聊默认权限','新用户进入目录时使用的默认准入规则。',configEditors('privateAccessWorkspace',['private_access'],'私聊默认权限'),'identity-access'],
    ['陌生号处理','没有绑定的账号使用插件安装全局设置。',configEditors('strangerAccessWorkspace',['private_access_installation'],'陌生号处理','', '/astrbot_plugin_private_companion/config',true),'identity-strangers'],
    ['非白名单群规则','未加入「账号与会话 → 群聊目标」的群，在管理员 @ 或引用机器人时的处理方式；保存即生效。',configEditors('nonWhitelistedGroupAccessWorkspace',['group_access'],'非白名单群规则','', '/astrbot_plugin_private_companion/config',true),'identity-nonwl-groups'],
    ['跨窗口与跨群递话','设置递话目标、确认规则与成员权限。',configEditors('relayConfigWorkspace',['relay'],'跨窗口与跨群递话'),'identity-relay'],
  ],[['identity-access','shield-check','私聊默认权限'],['identity-strangers','user-x','陌生号处理'],
     ['identity-nonwl-groups','messages-square','非白名单群规则'],
     ['identity-relay','corner-up-right','跨窗口递话']]);
}
function renderIdentityFeelingsPage(){
  const workspace=product.workspace('relationships');
  return workspace||`<div class="page-guide">${I('info')}<div><h2>关系与情感</h2><p>关系记录工作区暂未读到，请重新读取角色与会话。</p></div><div class="dialog-actions"><button class="button small" type="button" data-workspace-retry>重新读取</button></div></div>`;
}
const identitySettingsSpecs={
  person:{title:'用户默认资料',intro:'新用户会从这里继承默认资料；已经登记的用户仍以用户详情里的资料为准。',id:'identityPersonSettingsWorkspace',kinds:['person']},
  'private-access':{title:'私聊用户权限',intro:'这里只设置新私聊用户的默认准入。已有用户的单独权限仍在用户详情中调整。',id:'identityPrivateAccessSettingsWorkspace',kinds:['private_access']},
  'stranger-access':{title:'陌生号处理',intro:'这组设置对插件安装内所有未绑定的私聊账号生效。',id:'identityStrangerAccessSettingsWorkspace',kinds:['private_access_installation'],endpoint:'/astrbot_plugin_private_companion/config'},
  'group-access':{title:'非白名单群规则',intro:'这组设置对插件安装内所有未加入「群聊目标」的群聊生效，保存后立即生效。',id:'identityGroupAccessSettingsWorkspace',kinds:['group_access'],endpoint:'/astrbot_plugin_private_companion/config',views:{group_access:{onStatus:syncNonwlGroupPolicyCache}}},
  'group-clues':{title:'群成员线索',intro:'为群聊提供已登记成员的线索，辅助理解发言来源，不自动确认身份或授予权限。',id:'identityMemberClueSettingsWorkspace',kinds:['knowledge'],views:{knowledge:{sectionIds:['members'],title:'群聊成员线索',note:'按账号读取群成员的人物描述、相处边界与重要印象；群范围资料只用于对应群。'}}},
};
function identitySettingsTarget(kind,field='',section=''){
  const spec=identitySettingsSpecs[kind];
  return spec?{root:`#${spec.id}`,field,section}:null;
}
function openIdentitySettings(kind){
  const spec=identitySettingsSpecs[kind];
  if(!spec)return false;
  const views=spec.views||{};
  const opened=openDetailDialog(spec.title,`<div class="identity-settings-dialog"><p>${escapeHTML(spec.intro)}</p>${configEditors(spec.id,spec.kinds,spec.title,'',spec.endpoint||'',Boolean(spec.endpoint))}</div>`);
  const dialog=$('#detailDialog');
  if(!opened||!dialog)return false;
  dialog.classList.add('detail-dialog-settings');
  if(document.getElementById(spec.id)){
    identityDialogMount=mountConfigEditor(spec.id,spec.kinds,views);
    if(identityDialogMount)configEditorMounts.push(identityDialogMount);
  }
  icons();
  return true;
}
/* 用户目录自己的「新用户默认权限」入口：工作区标题旁的按钮只负责转发，
   弹窗和配置控件仍由外壳这一份实现，避免两套控件写同一个配置组。 */
window.CompanionIdentitySettings = {open: openIdentitySettings};
/* 主动与联系。整页交给 contact-page.js：它的主体是一个钟面（一天 24 格的节律），
   套进配置控制台的分区卡片会把钟面压成一张卡里的图，所以它自带页头与轨道。
   挂载点在 render() 的 manage 分支里，与事实与经历同一套处理。 */
function renderContactPage(){return `<section id="soulPresetsWorkspace" class="soul-presets-workspace" aria-label="开箱即活灵魂预设"></section>`
  +`<section id="contactWorkspace" class="contact-workspace" aria-label="主动与联系工作区"></section>`
  +`<div id="contact-gate-settings-area" hidden>${consoleSections([['开口闸门设置','先看此刻哪些条件挡住了主动联系，再集中调整忙碌、群聊睡眠静默与私聊休息时的回复方式。联系节奏、契机与额度仍在上方工作台维护。',
    configEditors('replyGateConfigWorkspace',['busy_gate','group_participation','life'],'开口闸门设置'),'contact-gate-settings']])}</div>`;}
/* 事实与经历。与主动与联系同一套处理：整页交给 memory-page.js
   （左侧视图轨道 + 右侧档案库，自带页头，套进配置控制台的分区卡片
   会把它压成卡里的一张图），这里只渲染挂载容器，
   mount/unmount 由 mountPanelWorkspaces() 统一负责。 */
function chooseMemoryRoute(value){
  if(!['records','settings'].includes(value)||value===memoryWorkspaceRoute)return;
  return afterPageLeave(++navigationIntent,()=>{
    memoryWorkspaceRoute=value;
    if(route==='memories')render();else renderShell();
    document.querySelector(`[data-memory-route="${value}"]`)?.focus({preventScroll:true});
  });
}
function renderMemoryPage(){
  const records=memoryWorkspaceRoute==='records';
  return `<div class="memory-route">
    <div class="memory-route-tabs" role="tablist" aria-label="事实与经历页面">
      <button id="memory-route-records" type="button" role="tab" class="memory-route-tab${records?' is-active':''}" data-memory-route="records" aria-selected="${records}" aria-controls="memoryWorkspace" tabindex="${records?'0':'-1'}">事实与经历</button>
      <button id="memory-route-settings" type="button" role="tab" class="memory-route-tab${records?'':' is-active'}" data-memory-route="settings" aria-selected="${!records}" aria-controls="memorySettingsHost" tabindex="${records?'-1':'0'}">整理策略</button>
    </div>
    ${records
      ? '<section id="memoryWorkspace" class="memory-workspace" aria-label="事实与经历工作区"></section>'
      : `<section id="memorySettingsHost" class="memory-settings-workspace" aria-label="整理策略设置">${consoleLoading('正在读取整理策略…')}</section>`}
  </div>`;
}
function learningRoleApi(target,role,key){
  if(key==='semantic')return target?.scope_kind==='group'?role?.group_memory_api:role?.reply_api;
  if(key==='expression')return role?.reply_api;
  if(target?.scope_kind!=='private')return null;
  return role?.growth_api;
}
function roleConfigApi(role){
  const direct=role?.config_api;
  if(typeof direct==='string'&&direct.startsWith('/astrbot_plugin_private_companion/'))return direct;
  return '';
}
function matchesCottageRole(target,role){
  const owner=product.roleTarget?.(),selected=product.role?.();
  return Boolean(owner&&selected&&target.bot_id===owner.bot_id&&role.role_id===selected.role_id);
}
function learningChoices(key){
  return (product.targets?.()||[]).flatMap(target=>(target.roles||[])
    .filter(role=>matchesCottageRole(target,role)&&learningRoleApi(target,role,key))
    .map(role=>({target,role:{...role,bot_id:target.bot_id}})));
}
function learningScope(key,selection=key==='expression'?product.roleSelection?.():product.selection()){
  const choices=learningChoices(key);
  const found=choices.find(item=>item.target.target_id===selection?.target_id&&item.role.role_id===selection?.role_id);
  return found?{...found,key:JSON.stringify([key,found.target.bot_id,found.target.target_id,found.role.role_id])}:null;
}
function learningRecordLabel(product,target,role,index){
  const raw=product.targetLabel?.(target)||product.subjectLabel?.(target)||target.target_id;
  const subject=String(raw).replace(/^(?:私聊|群聊)\s*/,"");
  const owner=target.scope_kind==='group'?'群聊':'用户';
  const roleName=product.roleLabel?.(role,index)||role.role_name||role.role_id;
  return `${owner} · ${subject||target.target_id} · ${roleName}`;
}
function learningRecordTargets(product,includeGroups=true){
  return (product?.targets?.()||[]).flatMap(target=>{
    if(target.scope_kind!=='group')return [target];
    if(!includeGroups)return [];
    if(target.group_id!=='*')return [target];
    // A wildcard is an admission rule. Each readable group has its own
    // server-issued endpoint, also used for decisions and imports.
    return (target.roles||[]).flatMap(role=>(role.expression_groups||[]).map(group=>({
      ...target,target_id:group.target_id,group_id:group.group_id,
      display_name:group.display_name||'',group_name:group.group_name||'',
      roles:[{...role,reply_api:group.reply_api}]
    })));
  });
}
function learningReviewSources({includeGroups=false,scopeKey=null}={}){
  const product=window.CompanionProduct;
  const sources=learningRecordTargets(product,includeGroups).flatMap(target=>{
    const group=target.scope_kind==='group';
    return (target.roles||[]).filter(role=>matchesCottageRole(target,role)&&typeof role.reply_api==='string'&&role.reply_api
      &&(group||typeof role.growth_api==='string'&&role.growth_api))
      .map((role,index)=>({api:group?'':(role.growth_api||''),growthApi:group?'':(role.growth_api||''),replyApi:role.reply_api,
        key:JSON.stringify([target.target_id,role.role_id]),target,role,
        scope_kind:group?'group':'private',isPrivate:!group,
        label:learningRecordLabel(product,target,role,index)}));
  });
  if(!scopeKey)return sources;
  const selected=learningScope(scopeKey);
  return selected?sources.filter(item=>item.target.target_id===selected.target.target_id
    &&item.role.role_id===selected.role.role_id):[];
}
function learningExpressionSources(){
  const product=window.CompanionProduct;
  const sources=learningRecordTargets(product).flatMap(target=>(target.roles||[])
    .filter(role=>matchesCottageRole(target,role)&&typeof role.reply_api==='string'&&role.reply_api)
    .map((role,index)=>({key:JSON.stringify([target.target_id,role.role_id]),
      scopeKey:JSON.stringify([target.target_id,role.role_id]),replyApi:role.reply_api,target,role,
      label:learningRecordLabel(product,target,role,index)})));
  const selected=learningScope('expression');
  return selected?sources.filter(item=>item.role.role_id===selected.role.role_id
    &&item.target.bot_id===selected.target.bot_id):[];
}
window.addEventListener('companion:learning-open',async event=>{
  const detail=event.detail||{};
  const source=learningChoices('growth').find(item=>item.target.target_id===detail.target_id
    &&item.role.role_id===detail.role_id);
  if(!source||await product.choose(source.target.target_id,source.role.role_id,true)===false)return;
  learningRecordFocus={target_id:detail.target_id,role_id:detail.role_id,growth_id:detail.growth_id};
  navigate('manage','learning','chain');
});
/* 策略按当前角色保存；记录页按来源汇总，不把某个私聊当作策略归属。 */
function renderLearningPage(){
  const sections=[['overview','总览'],['strategy','角色策略'],['review','审阅中心'],['chain','成长链路'],['expression','表达学习'],['behavior','行为模仿'],['semantic','语义目录'],['reflection','每日复盘']];
  const titles=Object.fromEntries(sections);
  const nav=`<nav class="learning-hub-nav" aria-label="学习与反思"><div class="learning-hub-tabs">${sections.map(([key,label])=>
    `<a class="learning-hub-tab${learningTab===key?' is-active':''}" href="${navHref('manage','learning',key)}" ${learningTab===key?'aria-current="page"':''}><span>${label}</span></a>`).join('')}</div></nav>`;
  let content='';
  if(learningTab==='overview'){
    content=`<section id="learningOverviewWorkspace" class="learning-overview-workspace" aria-label="学习总览">${consoleLoading('正在读取学习状态…')}</section>`;
  }else if(learningTab==='strategy'){
    content=`<div class="learning-policy-workspaces">
      ${configEditors('growthConfigWorkspace',['role.growth.skills'],'成长与技能')}
      ${configEditors('expressionLearningConfigWorkspace',['expression.learning'],'表达学习策略')}
      <div id="learningPolicySaveDock" class="learning-policy-dock" role="region" aria-label="未保存的角色策略更改" hidden></div>
    </div>`;
  }else if(learningTab==='review'){
    content=`<section id="learningReviewWorkspace" class="learning-review-workspace" aria-label="学习审阅中心">${consoleLoading('正在汇总待审阅内容…')}</section>`;
  }else if(learningTab==='expression'){
    const selectedTarget=learningScope('expression',product.selection())?.target;
    const group=selectedTarget?.scope_kind==='group'&&selectedTarget.group_id!=='*';
    content=learningExpressionSources().length?`
        ${group?renderExpressionLearning():''}
        <section id="expressionSignalsWorkspace" class="expression-signals-workspace" aria-label="表达规则库">${consoleLoading('正在读取表达规则…')}</section>
        <section id="expressionSamplesWorkspace" class="expression-samples-workspace" aria-label="表达学习观察素材">${consoleLoading('正在读取观察素材…')}</section>`
      :`<div class="learning-hub-empty" role="status">暂无表达学习记录</div>`;
  }else if(learningTab==='behavior'){
    content=`${configEditors('behaviorLearningConfigWorkspace',['group_participation'],'行为模仿策略','')}
      <section id="behaviorLearningWorkspace" class="behavior-learning-workspace" aria-label="学到的群聊互动">${consoleLoading('正在读取互动习惯…')}</section>`;
  }else if(learningTab==='semantic'){
    content=`<section id="semanticLearningWorkspace" class="learning-semantic-workspace" aria-label="全局语义策略">${consoleLoading('正在读取全局语义设置…')}</section>`;
  }else if(learningTab==='reflection'){
    content=learningReviewSources().length
      ?`<section id="selfReviewWorkspace" class="self-review-workspace" aria-label="插件每日复盘">${consoleLoading('正在汇总每日复盘…')}</section>`
      :`<div class="learning-hub-empty" role="status">暂无可读取复盘的角色。</div>`;
  }else{
    content=learningReviewSources({scopeKey:'growth'}).length
      ?`<section class="learning-chain-top" aria-label="成长记录工作台"><section id="learningWorkspace" class="learning-workspace" aria-label="成长记录与进展"></section></section>`
      :`<div class="learning-hub-empty" role="status">请选择当前角色的私聊窗口以查看成长记录。</div>`;
  }
  const reviewClass=learningTab==='review'?' is-review':'';
  return `<div class="learning-hub${reviewClass}">${nav}<header class="learning-hub-head"><h1>学习与反思 <span>· ${escapeHTML(titles[learningTab]||'总览')}</span></h1></header><section class="learning-hub-panel" aria-label="${escapeHTML(titles[learningTab]||'总览')}">${content}</section></div>`;
}
/* 2026-09-30 接回：内容清空期间这一页只渲染一句占位，实现整体保留在 renderMaintenancePageOriginal。挂载点与挂载链从未动过，所以换回名字即可恢复。 */
function renderMaintenancePage(){return renderMaintenancePageOriginal();}
/* 2026-09-30 接回：内容清空期间这一页只渲染一句占位，实现整体保留在 renderSetupPageOriginal。挂载点与挂载链从未动过，所以换回名字即可恢复。 */
function renderSetupPage(){return renderSetupPageOriginal();}
/* 2026-09-30 接回：内容清空期间这一页只渲染一句占位，实现整体保留在 renderHostPageOriginal。挂载点与挂载链从未动过，所以换回名字即可恢复。 */
function renderHostPage(){return renderHostPageOriginal();}
function renderHelpPage(){
  const wiki='https://vue.syuan.org';
  const repo='https://github.com/menglimi/astrbot_plugin_private_companion';
  const donation='https://ifdian.net/a/xuhaun';
  const docs=repo+'/blob/main/docs/';
  const group='1097283005';
  const external=(url,label,style='help-link')=>
    `<a class="${style}" href="${url}" target="_blank" rel="noopener noreferrer"><strong>${label}</strong>${I('arrow-up-right')}</a>`;
  const address=(value,label)=>`<div class="help-address">
    <span class="help-value">${value}</span>
    <button type="button" class="icon-button" data-help-copy="${label}" aria-label="复制${label}" title="复制${label}">${I('copy')}</button>
  </div>`;
  const guides=[
    ['folder-tree','源码结构','定位插件入口、宿主适配层和核心逻辑',docs+'REPOSITORY_LAYOUT.md'],
    ['panels-top-left','小屋前端','修改页面、构建资源和本地预览',repo+'/blob/main/pages/陪伴小屋/README.md'],
    ['blocks','独立扩展','通过 CEP v2 联动，独立实现可自选许可',docs+'extension-development.md'],
    ['git-pull-request','贡献指南','请求合入即默认认可项目许可，保留著作权',docs+'CONTRIBUTING.md'],
  ];
  const licenseText=$('#companionLicense')?.content?.textContent?.trim();
  const qr=window.CompanionLocalQr?.renderSvg(wiki,{ariaLabel:'插件 Wiki 二维码'});
  return `<div class="help-page">
    <div class="help-start">
      <section class="help-wiki">
        <div>
          <h3>
            <a class="help-link" href="${wiki}" target="_blank" rel="noopener noreferrer">
              <span class="help-wiki-book">${I('book-open')}</span>
              <strong>先看插件 Wiki</strong>${I('arrow-up-right')}
            </a>
          </h3>
          ${address(wiki,'Wiki 地址')}
        </div>
        ${qr?`<figure>${qr}<figcaption>扫码看 Wiki</figcaption></figure>`:''}
        <div class="help-actions">
          ${external(wiki+'/guide/quick-start/','首次配置')}
          ${external(wiki+'/guide/config-location/','查找设置')}
          ${external(wiki+'/guide/troubleshooting/','故障排查')}
        </div>
      </section>
      <section class="help-group">
        <h3>${I('messages-square')}QQ 交流群</h3>
        <div class="help-address">
          <span class="help-value">${group}</span>
          <button type="button" class="button primary" data-help-copy="群号">${I('copy')}复制群号</button>
        </div>
        <p>打开 QQ，在「找群」里粘贴群号。</p>
      </section>
    </div>
    <section class="help-project">
      <div class="help-row">
        <div>
          <h3>${I('git-branch')}${external(repo,'GitHub 仓库')}</h3>
          ${address(repo,'仓库地址')}
        </div>
        <div class="help-actions">
          ${external(repo+'/releases','版本发布')}
          ${external(repo+'/issues','查看已有问题')}
        </div>
      </div>
      <div class="help-row">
        <div>
          <h3>${I('bug')}问题反馈</h3>
          <p>请附上插件和 AstrBot 版本、出错时间、复现步骤及脱敏日志。</p>
        </div>
        <div class="help-actions">
          <a href="#manage/maintenance/diagnostics" class="help-link">${I('stethoscope')}小屋诊断</a>
          ${external(wiki+'/guide/contact/','反馈模板')}
          ${external(repo+'/issues/new','提交 Issue','button primary')}
        </div>
      </div>
      <div class="help-row help-support" id="helpSupport">
        <div>
          <h3>${I('coffee')}欢迎投喂或点个 Star</h3>
          ${address(donation,'爱发电地址')}
        </div>
        <div class="help-actions">
          <a class="button" href="${repo}" target="_blank" rel="noopener noreferrer">${I('star')}<strong>去点 Star</strong></a>
          <a class="button" href="${donation}" target="_blank" rel="noopener noreferrer">${I('heart')}<strong>爱发电自愿投喂</strong></a>
        </div>
      </div>
    </section>
    <section class="help-development" id="helpDevelopment">
      <div class="help-row">
        <h3>${I('code-xml')}二次开发指引</h3>
        ${external(docs+'README.md','开发文档索引')}
      </div>
      <aside class="help-requirements" aria-label="二次开发许可">
        <details>
          <summary class="help-row">
            <strong>${I('scale')}非商业源码共享许可 1.0</strong>
            <span>许可全文${I('chevron-down')}</span>
          </summary>
          ${licenseText
            ?`<div class="help-license-text" role="region" aria-label="本版本许可全文" tabindex="0">${escapeHTML(licenseText)}</div>`
            :external(repo+'/blob/main/LICENSE','查看仓库许可')}
        </details>
        <ul>
          <li>对外提供修改版须公开源码</li>
          <li>仅限非商业用途</li>
          <li>仅支持自愿捐助</li>
          <li>不得作为产品卖点</li>
        </ul>
      </aside>
      <div class="help-guides">
        ${guides.map(([icon,title,description,url])=>`
          <a href="${url}" target="_blank" rel="noopener noreferrer">
            ${I(icon)}<div><strong>${title}</strong><p>${description}</p></div>${I('arrow-up-right')}
          </a>`).join('')}
      </div>
    </section>
  </div>`;
}

async function copyHelpValue(button){
  const source=button.closest('.help-address').querySelector('.help-value');
  const label=button.dataset.helpCopy;
  if(await copyTextSafe(source.textContent)){
    toast(label+'已复制');
    return;
  }
  window.getSelection()?.selectAllChildren(source);
  toast('请手动复制选中的'+label);
}

function renderAppearancePage(){
  /* 容器 + 挂载点。真正的界面在 appearance-page.js。
     与旧内联面板的差别：那一版把六个主题平铺成两列，选了之后除了色卡上
     的小方块变色，屏幕上没有任何别的反馈——密度、圆角、字号三项更是完全
     看不到效果。新页用一块"预览窗"承载四个维度，改一下就能看见。 */
  return `<section id="appearanceWorkspace" class="appearance-workspace" aria-label="外观与设置"></section>`;
}
/* 2026-09-30 接回：内容清空期间这一页只渲染一句占位，实现整体保留在 renderDataOriginal。挂载点与挂载链从未动过，所以换回名字即可恢复。 */
function renderData(){return renderDataOriginal();}
/* 旧路由 memories 的整页视图（生活观察里的「查看事实与经历」按钮仍指向它）：
   与 renderMemoryPage 同一个容器，挂载逻辑在 render() 的 fullPage 分支。 */
function renderMemories(){
  return renderMemoryPage();
}
function manageHeadingActions(){
  const actions=[];
  if(manageTab==='identity')actions.push(button(I('heart-handshake')+'<span>关系与情感</span>','data-go="manage" data-manage="identity-feelings"','small'));
  if(manageTab==='identity-people'){
    actions.push(button(I('user-round-pen')+'<span>用户默认资料</span>','data-identity-settings="person" aria-haspopup="dialog"','small'));
    actions.push(button(I('shield-check')+'<span>私聊用户权限</span>','data-identity-settings="private-access" aria-haspopup="dialog"','small'));
    actions.push(button(I('user-x')+'<span>陌生号处理</span>','data-identity-settings="stranger-access" aria-haspopup="dialog"','small'));
  }
  if(manageTab==='identity-groups'){
    actions.push(button(I('users-round')+'<span>群成员线索</span>','data-identity-settings="group-clues" aria-haspopup="dialog"','small'));
    actions.push(button(I('shield-check')+'<span>非白名单群规则</span>','data-go="manage" data-manage="identity-access" data-page-anchor="identity-nonwl-groups"','small'));
  }
  actions.push(button(I('house')+'<span>回到小屋</span>','data-go="life"','small'));
  return `<div class="page-actions">${actions.join('')}</div>`;
}
function renderManage(){
  const label=manageTabs.find(([id])=>id===manageTab)?.[2]||'账号与会话';
  const subtitle=manageSubtitles[manageTab]||'当前对象与角色的专题设置。';
  const renderers={
    perception:renderPerception,understanding:renderUnderstanding,decision:renderDecision,
    action:renderAction,output:renderOutput,expression:renderExpression,governance:renderGovernance,
    identity:renderIdentityPage,'identity-people':renderIdentityPeoplePage,'identity-groups':renderIdentityGroupsPage,
    'identity-access':renderIdentityAccessPage,'identity-feelings':renderIdentityFeelingsPage,
    contact:renderContactPage,memory:renderMemoryPage,models:renderModelsPage,maintenance:renderMaintenancePage,
    phone:renderPhoneUsage,mobile:renderMobileConnection,
    learning:renderLearningPage,setup:renderSetupPage,host:renderHostPage,appearance:renderAppearancePage,data:renderData,
    help:renderHelpPage,
  };
  const renderer=renderers[manageTab]||renderHostPage;
  if(manageTab==='learning')return `<div class="workspace workspace-learning">${renderer()}</div>`;
  if(manageTab==='output')return pageHeading(label,'',manageHeadingActions())+`<div class="workspace workspace-output">${renderer()}</div>`;
  if(manageTab==='help')return pageHeading(label,'',manageHeadingActions())+renderer();
  return pageHeading(label,subtitle,manageHeadingActions())+`<div class="workspace">${renderer()}</div>`;
}
/* 首次使用：渲染壳，真正的步骤由 setup-guide.js 在挂载后填进来。
 *
 * 这里原先有一个 product 的 hosted 早退分支，会渲染「从管理界面打开就能开始设置 /
 * 当前是静态预览」。那句话描述的是页面自己没接上，而不是用户需要做什么——
 * 而桥只是注入得比脚本晚，所以它在正经的拓展页里也出现过。
 * 现在直接渲染外壳：setup-guide 自己会去等桥、并在真的等不到时给出重试，
 * 那是这个页面唯一该说的话。 */
function renderSetupPageOriginal(){
  return `<div id="setupGuideHost" class="setup-guide-host">${consoleLoading('正在读取设置状态…')}</div>`;
}
/* 两种向导都会在填写过程中重绘，提示播完后记在各自的挂载点上。 */
document.addEventListener('animationend',event=>{
  if(event.animationName!=='wiki-underline'||!event.target.matches('.wiki-guide-link'))return;
  event.target.closest('#setupQuickstartHost, #setupGuideHost')?.setAttribute('data-wiki-shown','');
});
function mountSetupGuide(){
  const node=$('#setupGuideHost');
  if(node&&window.CompanionSetup)window.CompanionSetup.mount(node,{onState:({upgrading})=>{
    const heading=node.closest('#shellPanel')?.querySelector('.shell-panel-head h2');
    if(heading)heading.textContent=upgrading?'升级到 7.0.0':'开始使用';
  }});
}
function unmountSetupGuide(){window.CompanionSetup?.unmount();}
function renderHostPageOriginal(){
  /* 缺宿主目录时 renderHostWorkspace 自己会给一条引导，不再用
     consoleSections 在外面再包一层——那会渲染出「分区里套分区」。
     账号、人格与窗口统一由共享宿主管理。 */
  return renderHostWorkspace();
}
/* 资料与维护保留存储、备份和旧版资料迁入工作区。
 *
 * 备份那一块曾经只是一张 boundaryCard 解释「为什么没有入口」——但后端
 * backup_api.py 有六条真实路由和一台两阶段状态机，从来没被任何页面调过。
 * 属于「能接却没接」，所以接上：真实工作区在 backup-page.js。
 *
 * 备份入口属于整个共享安装；加载路径会在开库前应用暂存还原
 * （`multi_controller._open`），所以入口不按目标数量分支——范围由还原预览里
 * 那句「会影响 N 个目标 / M 个角色」说清（后端随预览一并下发）。 */
function renderDataOriginal(){
  const pages=[
    ['storage','01','database','存储位置与清理策略'],
    ['tuning','02','gauge','性能调优'],
    ['backup','03','archive','备份与还原'],
    ['migration','04','arrow-right-left','旧版资料迁入'],
    ['port','05','archive','配置导入导出'],
    ['layers','06','layers','设置层管理'],
  ];
  const navigation=`<nav class="data-page-nav" aria-label="资料与维护子页面">${pages.map(([id,index,icon,label])=>
    `<a href="#manage/data/${id}"${dataPane===id?' aria-current="page"':''}><span class="data-page-nav-index">${index}</span>${I(icon)}<span class="data-page-nav-label">${label}</span></a>`).join('')}</nav>`;
  let content='';
  if(dataPane==='tuning'){
    content=`<section class="data-page-view" aria-labelledby="data-page-title"><header class="data-page-view-head"><span>02</span><h3 id="data-page-title">性能调优</h3></header><div id="tuningWorkspace">${consoleLoading('正在识别本机硬件与性能策略…')}</div></section>`;
  }else if(dataPane==='backup'){
    content=`<section class="data-page-view" aria-labelledby="data-page-title"><header class="data-page-view-head"><span>03</span><h3 id="data-page-title">备份与还原</h3></header><div id="backupWorkspace">${consoleLoading('正在读取快照列表…')}</div></section>`;
  }else if(dataPane==='migration'){
    /* 迁入工作区自带页面抬头；这里保留一份仅供读屏与路由锚点的标题，
       避免视觉上出现「04 旧版资料迁入」和抬头标题两份。 */
    content=`<section class="data-page-view" aria-labelledby="data-page-title"><header class="data-page-view-head sr-only"><span>04</span><h3 id="data-page-title">旧版资料迁入</h3></header><div id="legacyMigrationWorkspace"></div></section>`;
  }else if(dataPane==='port'){
    content=`<div id="configPortWorkspace"></div>`;
  }else if(dataPane==='layers'){
    content=`<section class="data-page-view" aria-labelledby="data-page-title"><header class="data-page-view-head"><span>06</span><h3 id="data-page-title">设置层管理</h3></header><div id="layersWorkspace">${consoleLoading('正在扫描全部设置层…')}</div></section>`;
  }else{
    content=`<section class="data-page-view" aria-labelledby="data-page-title"><header class="data-page-view-head"><span>01</span><h3 id="data-page-title">存储位置与清理策略</h3></header><div id="storageWorkspace">${consoleLoading('正在读取插件存储…')}</div></section>`;
  }
  return `<div class="data-page">${navigation}${content}</div>`;
}

function renderIdentity(){
  /* 内部身份标识用于请求隔离；页面只展示相识目录与逐人授权。 */
  const workspace=product.workspace('identity', 'network');
  return workspace||`<div class="page-guide">${I('info')}<div><h2>身份与权限</h2><p>角色与会话目录暂未读到。</p></div><div class="dialog-actions"><button class="button small" type="button" data-workspace-retry>重新读取</button></div></div>`;
}
/* 这里曾有第二份 renderData 定义（settings-heading 风格，与上面那一份同名）。
   同名顶层函数声明不报错，后声明的静默覆盖先声明的——两份都在时上面那份
   是死代码，页面实际渲染的是旧风格。已删除，只保留上面 consoleSections 那一份。 */

/* Capability settings and lifecycle are managed in the cottage. */
const bundledExtensionBusy=new Set();
const pendingExtensionOperations=new Map();
function newExtensionOperationKey(){
  if(window.crypto?.randomUUID)return window.crypto.randomUUID();
  return `furniture-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}
async function runBundledExtensionAction(capabilityId,action){
  const item=product.extension(capabilityId);
  if(!item||!['content','image','screen'].includes(capabilityId))return;
  const revision=Number.isInteger(item.installed_revision)?item.installed_revision:0;
  const signature=`${capabilityId}:${action}:${revision}`;
  if(bundledExtensionBusy.has(capabilityId))return;
  if(!pendingExtensionOperations.has(signature))pendingExtensionOperations.set(signature,newExtensionOperationKey());
  bundledExtensionBusy.add(capabilityId);
  const pageIsOpen=activeExtensionPage?.capabilityId===capabilityId&&window.CompanionShell?.view==='extension';
  if(pageIsOpen)renderShell();
  else if($('#detailDialog')?.open)showDetail(`cap-${capabilityId}`);
  try{
    await product.manageExtension(capabilityId,action,revision,pendingExtensionOperations.get(signature));
    pendingExtensionOperations.delete(signature);
    const labels={assemble:'已装配',update:'已同步到 V2 内置版',pause:'已暂停',resume:'已恢复',uninstall:'已卸载'};
    toast(`${item.label||'拓展'}${labels[action]}；关联数据已保留`);
  }catch(error){
    if(error?.code==='capability_revision_conflict')pendingExtensionOperations.delete(signature);
    toast(product.errorLabel(error?.code)||'拓展状态未确认，请重新读取后核对。');
  }finally{
    bundledExtensionBusy.delete(capabilityId);
    syncFurnitureScene();
    renderShell();
    if($('#detailDialog')?.open)showDetail(`cap-${capabilityId}`);
    else if(action==='assemble'&&!pageIsOpen)render();
  }
}
function extensionShortcut({icon,label,attrs}){
  return `<button type="button" class="furniture-brief-tile" data-go="manage" ${attrs}>
    <span class="furniture-brief-tile-icon" aria-hidden="true">${I(icon)}</span>
    <span class="furniture-brief-tile-copy"><strong>${label}</strong></span>
    <span class="furniture-brief-tile-arrow" aria-hidden="true">${I('chevron-right')}</span>
  </button>`;
}
function bundledCapabilitySurface(key){
  const item=product.extension(key);
  if(!item)return '';
  const assembled=item.assembled===true&&item.desired_state!=='discarded';
  const paused=item.desired_state==='paused';
  const busy=bundledExtensionBusy.has(key);
  const command=(action,label,kind='small')=>button(label,`data-builtin-extension="${key}" data-builtin-extension-action="${action}" ${busy?'disabled':''}`,kind);
  const lifecycle=item.update_available===true
    ?command('update','同步到 V2 内置版','small primary')
      +(paused?command('resume','恢复使用'):command('pause','暂停'))+command('uninstall','卸载')
    :!assembled
    ?command('assemble','装配拓展','small primary')
    :paused
      ?command('resume','恢复使用')+command('uninstall','卸载')
      :command('pause','暂停')+command('uninstall','卸载');
  const info=product.providerDetail(key,{embedded:true});
  const notice=item.reason&&(item.integration_state!=='connected'||item.runtime_ready!==true||item.update_available)
    ?`<p class="extension-notice">${escapeHTML(item.reason)}</p>`:'';
  return `<div class="extension-overview">
    <nav class="extension-shortcuts" aria-label="${escapeHTML(info.title)}">${extensionLinks[key].map(extensionShortcut).join('')}</nav>
    <section class="extension-controls">
      <div class="extension-toolbar">
        <div class="extension-state">
          <h3>V2 内置能力</h3>
          ${assembled?'<p class="product-muted">卸载后保留已有数据。</p>':''}
        </div>
        <div class="extension-commands">${lifecycle}</div>
      </div>
      ${notice}
      ${info.body}
    </section>
  </div>`;
}
function contentWorkspaceSurface(){
  const surface=bundledCapabilitySurface('content');
  if(!surface)return `<section class="extension-live-panel"><p>尚未读取创作能力。</p>
    <div class="dialog-actions">${button('打开 Content 作品库','data-go="manage" data-manage="output" data-output-target="creation"','small')}${button('模型与连接','data-go="manage" data-manage="models"','small')}</div></section>`;
  return surface+`<section class="extension-live-panel extension-works">
    <h3>在架作品</h3>
    <div id="contentWorksList">${button('读取作品列表','data-content-works','small')}</div>
  </section>`;
}
function contentWorkTypeLabel(type){
  const raw=String(type||'').trim();
  if(!raw)return '未分类作品';
  const labels={
    story:'故事',short_story:'短篇故事',novel:'小说',fiction:'小说',
    essay:'随笔',prose:'散文',article:'文章',note:'札记',notes:'札记',
    poem:'诗歌',poetry:'诗歌',lyrics:'歌词',
    script:'剧本',drama:'短剧',dialogue:'对白',storyboard:'分镜',
    diary:'日记',journal:'日志',letter:'书信',review:'评论',
    setting:'设定集',worldbook:'世界观设定',lore:'背景设定',character:'角色档案',
    comic:'漫画',draft:'草稿',other:'其他作品',
  };
  return labels[raw.toLowerCase()]||raw;
}
function contentWorksErrorText(error){
  const code=typeof error?.code==='string'?error.code:'';
  const message=typeof error?.message==='string'?error.message:'';
  const worksErrors={
    works_request_invalid:'请先选择有效的私聊角色后再读取作品列表。',
    works_target_unavailable:'当前所选角色或私聊目标不可用，请重新选择。',
    works_scope_unavailable:'作品库属于私聊角色，请在私聊角色下查看。',
    works_unavailable:'作品库当前不可用，请确认 Content 拓展已装配并稍后重试。',
    content_provider_unavailable:'内置 Content 服务未运行，请稍后重试。',
    stale_candidate:'候选稿版本已过期，请刷新后核对。',
    content_append_only:'旧版续写候选仅包含追加片段，暂不支持直接采用。',
  };
  const wbErrors=window.CompanionWorkbench?.errors||{};
  if(code&&(worksErrors[code]||wbErrors[code]))return worksErrors[code]||wbErrors[code];
  if(message&&(worksErrors[message]||wbErrors[message]))return worksErrors[message]||wbErrors[message];
  if(message&&!/^[a-z][a-z0-9_]{2,60}$/.test(message))return message;
  return '作品列表读取失败，请稍后重试。';
}
async function loadContentWorks(){
  const host=$('#contentWorksList');
  if(!host)return;
  host.innerHTML='<p class="muted-text">正在读取作品列表…</p>';
  try{
    const selection=product.roleSelection?.()||{};
    if(!selection.target_id||!selection.role_id)throw Object.assign(new Error('works_request_invalid'),{code:'works_request_invalid'});
    const data=await product.request('GET','works',{target_id:selection.target_id,role_id:selection.role_id});
    if(!data||typeof data!=='object')throw Object.assign(new Error('works_unavailable'),{code:'works_unavailable'});
    if(!data.available){host.innerHTML='<p class="muted-text">还没有可读的作品库，或 Content 拓展尚未装配。</p>';return;}
    if(!data.works?.length){host.innerHTML='<p class="muted-text">这个角色还没有在架作品。</p>';return;}
    host.innerHTML=`<dl class="definition-list">${data.works.map(work=>`<div class="definition-row"><dt>${escapeHTML(work.title)}</dt><dd>${escapeHTML(contentWorkTypeLabel(work.work_type))} · 修订 ${Number(work.revision)||0}</dd></div>`).join('')}</dl>`;
  }catch(error){
    host.innerHTML=`<p class="muted-text">${escapeHTML(contentWorksErrorText(error))}</p>`;
  }
}
function contentAssembleButton(){
  const item=product.extension('content');
  if(!item)return button('打开能力目录','data-home-section="furniture"','small');
  const assembled=item.assembled===true&&item.desired_state!=='discarded';
  if(assembled)return '';
  return button('装配 Content 拓展','data-builtin-extension="content" data-builtin-extension-action="assemble"','small primary');
}
function capabilitySurface(key){
  if(key==='content')return contentWorkspaceSurface();
  if(key==='image'||key==='screen')return bundledCapabilitySurface(key);
  if(['reality','together','live'].includes(key))return `<div data-native-extension-host="${key}">${consoleLoading('正在读取内置能力设置…')}</div>`;
  return '';
}
function definitions(rows){return `<dl class="definition-list">${rows.map(([label,value])=>`<div class="definition-row"><dt>${label}</dt><dd>${value}</dd></div>`).join('')}</dl>`;}
function closeDetail(){
  const d=$('#detailDialog');
  if(d.open)d.close();
  if(d.hasAttribute?.('data-resident-desk'))window.CompanionRoomAnimation?.sync();
}
function worldGlobeDetailMarkup(){
  const prov=primaryWorldProvider();
  const wg=typeof product.worldGlobe==='function'?product.worldGlobe():null;
  const tele=wg?.telemetry||null;
  const astro=localAstronomicalSummary();
  const lightLabel=sceneTimes.find(item=>item[0]===state.scene)?.[1]||astro.phase;
  if(prov){
    const title=prov.furniture?.label||prov.display_name||prov.title||'世界地球仪';
    const primary=tele?.primary;
    const peer=tele?.companion_peer;
    const place=formatGlobeLocation(primary);
    const pWeather=formatGlobeWeather(primary?.weather);
    const dist=formatGlobeDistance(tele);
    const rows=[
      ['世界扩展',escapeHTML(title)],
      ['当前状态',escapeHTML(place||String(prov.display_name||prov.title||'已连接'))],
      ...(pWeather?[['当地天气',escapeHTML(pWeather)]]:[]),
      ...(peer?.label||peer?.region?[['另一端坐标',escapeHTML(peer.label||peer.region)+(dist?`（${escapeHTML(dist)}）`:'')]] : []),
    ];
    const cta=prov.furniture?.action_label||prov.action_label||'前往探索';
    const actions=prov.route
      ?`<div class="dialog-actions"><button type="button" class="button primary small" data-ext-card-route="${escapeHTML(prov.route)}" data-ext-card-id="${escapeHTML(prov.provider_id||prov.id||'world-globe')}" data-ext-theme-sync="${prov.supports_theme_sync!==false?'1':'0'}">${I('globe-2')}${escapeHTML(cta)} ↗</button><button type="button" class="button small" data-detail="arrange">${I('armchair')}布置与收纳</button></div>`
      :`<div class="dialog-actions"><button type="button" class="button small" data-detail="arrange">${I('armchair')}布置与收纳</button></div>`;
    return `<div class="world-globe-card">${definitions(rows)}${actions}</div>`;
  }
  return `<div class="world-globe-card">
    <p>这只 3D 体素地球仪正以离线天文模式运行，依据实时太阳直射角度渲染白昼海洋、晨昏霞光与夜半球灯火。</p>
    <div class="world-globe-kpis">
      <div class="world-globe-kpi"><span>当地时间</span><strong>${escapeHTML(astro.time)}</strong></div>
      <div class="world-globe-kpi"><span>此刻天光</span><strong>${escapeHTML(lightLabel)}</strong></div>
      <div class="world-globe-kpi"><span>所在时区</span><strong>${escapeHTML(astro.tz)}</strong></div>
    </div>
    <p class="world-globe-hint">支持接入符合 CEP v1 协议的外部世界扩展，自动点亮实时双城坐标、跨城航线与一键直达。</p>
    <div class="dialog-actions">
      <button type="button" class="button small" data-detail="arrange">${I('armchair')}在布置中移动或收纳</button>
    </div>
  </div>`;
}
function openExtensionPage(page){
  activeExtensionPage=page;
  closeDetail();
  const shell=window.CompanionShell;
  if(!shell?.selectView)return false;
  const ticket=++navigationIntent;
  shell.selectView('extension');
  const needed=routeAssetsForCurrentState();
  renderShell();
  const reveal=()=>{
    requestAnimationFrame(()=>{
      const host=$('#shellPanel');
      const heading=host?.querySelector('.shell-panel-head h2');
      if(heading){heading.tabIndex=-1;heading.focus({preventScroll:true});}
      if(host&&!host.hidden){
        const behavior=state.reduceMotion||matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth';
        host.scrollIntoView({behavior,block:'nearest'});
      }
    });
  };
  if(areRouteAssetsReady(needed.bundles,needed.styles)){
    reveal();
    return true;
  }
  void ensureRouteAssets(needed.bundles,{styles:needed.styles}).then(()=>{
    if(ticket!==navigationIntent||window.CompanionShell?.view!=='extension')return;
    renderShell();
    reveal();
  },error=>{
    console.warn('[陪伴小屋] 拓展工作台模块加载失败',error);
    if(ticket===navigationIntent)paintRouteLoadError($('#shellPanel'),error);
  });
  return true;
}
function showDetail(id){
  if(id==='world-globe'){
    const prov=primaryWorldProvider();
    const title=prov?(prov.furniture?.label||prov.display_name||prov.title||'世界地球仪'):'世界地球仪 · 天文昼夜';
    openExtensionPage({key:'world-globe',title,icon:'globe-2',description:'查看当地时间、世界连接与昼夜状态。',
      status:()=>{
        const current=typeof product.worldGlobe==='function'?product.worldGlobe():null;
        return current?.connected?['已连接','']:primaryWorldProvider()?['已配置','amber']:['离线天文模式','gray'];
      },render:worldGlobeDetailMarkup});
    return;
  }
  if(id==='arrange'){
    void openRoomEditorWhenReady();
    return;
  }
  /* 详情入口的**两种去向**，没有第三种：
       1. 这件事有真实工作区（life / identity / memory / 内置能力设置）
          → 关掉弹窗、跳到那一页，把标签也带上。
       2. 本页只有一个入口（「去哪儿做这件事」）
          → 说清去哪儿，链接就是那个入口。

     这里原先是一大串 if/else，每个分支渲染一份写死的示例内容：示例日记
     「阳光落在书页上」、示例原稿、两张示例照片、「望 Shu（示例）」角色、
     「仅保存到此预览」的编辑表单……宿主接上之后它们照样显示，用户分不清
     哪些是真实记录。现在凡是能接的都跳真实工作区，接不上的直接不到位。 */
  const lifeEntries={desk:'archive',diary:'archive','diary-edit':'archive',sleep:'sleep',bed:'sleep',reading:'reading',lounge:'reading'};
  const openLife=tab=>navigate('life','diary',tab);
  /* 工作区还没挂上（宿主目录没读到）时，不弹一份假的，只说清状态。 */
  const waiting=(what,tab='')=>{
    const address=tab?product.workspaceAddress('life',tab):'';
    return {title:what,body:`<p>角色与会话目录暂未读到，${what}暂时无法加载。</p><div class="dialog-actions"><button class="button small" type="button" data-workspace-retry>重新读取</button><button class="button small" type="button" data-go="manage" data-manage="host">账号与会话</button></div>${address?`<p class="muted-text"><a href="${escapeHTML(address)}">打开${what}工作区</a></p>`:''}`};
  };
  if(lifeEntries[id]){
    if(product.workspace('life',lifeEntries[id])){openLife(lifeEntries[id]);return;}
    const detail=waiting(({desk:'日记与便签',diary:'日记与生活','diary-edit':'日记与生活',sleep:'睡眠与梦境',bed:'睡眠与梦境',reading:'阅读记录',lounge:'阅读记录'})[id],lifeEntries[id]);
    openDetailDialog(detail.title,detail.body);
    if(id==='desk'){
      $('#detailDialog').setAttribute('data-resident-desk','');
      window.CompanionRoomAnimation?.sync();
    }
    return;
  }
  if(id==='growth'){navigate('manage','learning','chain');return;}
  if(id==='profile'||id==='person-self'){navigate('manage','governance','profile');return;}
  if(id==='world'){navigate('manage','governance','knowledge');return;}
  if(id==='roles'||id==='permissions'||id.startsWith('person-')){navigate('manage','identity');return;}
  if(id==='discoveries'){navigate('manage','perception');activatePerceptionTab('config-news',{scroll:true});return;}
  if(id==='album'){navigate('manage','output');activateOutputTab('materials',{focus:true,scroll:true});return;}
  /* 书架和目录共用作品列表和装配操作。 */
  const cap=id==='books'?'content':id.startsWith('cap-')?id.slice(4):'';
  if(cap){
    const item=product.capability(cap);
    const icon=({content:'book-open',image:'image',screen:'monitor-dot',reality:'shield-check',together:'users-round',live:'mic-vocal',news:'newspaper'})[cap]||'puzzle';
    const native=['reality','together','live'].includes(cap);
    if(native||cap==='content'||(extensionLinks[cap]&&product.extension(cap))){
      const title=cap==='content'?'创作书架':item?.label||({reality:'现实触及',together:'一起房间',live:'直播与表演'})[cap];
      openExtensionPage({key:cap,capabilityId:cap,title,icon,native,
        description:'',status:()=>capabilityStatus(cap),render:()=>{
          const panel=capabilitySurface(cap);
          return native&&product.extension(cap)?panel+product.providerDetail(cap,{embedded:true}).body:panel;
        }});
      return;
    }
    const provider=product.providerDetail(cap);
    if(provider){
      openExtensionPage({key:cap,capabilityId:cap,title:provider.title,icon,
        description:'查看运行状态、连接与拓展提供的设置。',status:()=>capabilityStatus(cap),
        render:()=>`<section class="extension-live-panel extension-provider-overview" aria-label="拓展概况">
          <h3>运行与版本</h3>
          <div class="extension-provider-overview-copy">${product.providerDetail(cap)?.body||provider.body}</div>
        </section>`});
      return;
    }
  }
  /* 兜底：说清这件事在哪做，而不是编一段内容。 */
  openDetailDialog('这件事在别处',`<p>这个入口指向的工作区还没有读到。可以先去下面这几处：</p><div class="dialog-actions">${button('日记与生活','data-life="diary"')}${button('事实与经历','data-go="memories"')}${button('能力目录','data-home-section="furniture"')}</div>`);
}
/* 弹窗的统一出口。所有分支都从这里渲染，免得每条分支各写一遍头部。 */
let detailCloseTimer=0;
function openDetailDialog(title,body){
  const dialog=$('#detailDialog');
  if(!dialog||!dialog.classList||!$('#dialogContent'))return false;
  if(dialog.hasAttribute?.('data-resident-desk')){
    dialog.removeAttribute('data-resident-desk');
    window.CompanionRoomAnimation?.sync();
  }
  if(detailCloseTimer){clearTimeout(detailCloseTimer);detailCloseTimer=0;}
  identityDialogMount?.unmount?.();
  identityDialogMount=null;
  allFeatureDialogMount?.unmount?.();
  allFeatureDialogMount=null;
  const previousNativeHost=$('#dialogContent').querySelector('[data-native-extension-host]');
  if(previousNativeHost)window.CompanionNativeExtensionPanel?.unmount(previousNativeHost);
  dialog.classList.remove('detail-dialog-settings','detail-dialog-native-extension');
  if(!dialog.open){dialogReturnFocus=document.activeElement;dialogReturnFurniture=dialogReturnFocus?.dataset?.furniture||'';}
  lastDetail=title;
  $('#dialogContent').innerHTML=`<header class="dialog-head"><h2 id="dialogTitle">${escapeHTML(title)}</h2><button class="icon-button" data-close-detail aria-label="关闭详情">${I('x')}</button></header><div class="dialog-body">${body}</div>`;
  const nativeHost=$('#dialogContent').querySelector('[data-native-extension-host]');
  if(nativeHost){
    dialog.classList.add('detail-dialog-native-extension');
    window.CompanionNativeExtensionPanel?.mount(nativeHost,{extensionId:nativeHost.dataset.nativeExtensionHost});
  }
  icons();if(!dialog.open)dialog.showModal();dialog.scrollTop=0;
  return true;
}

const searchIndex=[
  ['首页与小屋','生活总览、观察与家具能力','house','life','home',{aliases:['首页','小屋','总览']}],
  ['布置房间','切换小屋场景主题、房屋样式与家具摆放','sofa','life','home',{roomEditor:true,aliases:['房间布置','家具摆放','场景主题','房屋样式','装修小屋','小屋布局']}],
  ['状态与日程','身体与心情状态、生理期、睡眠与日程规划细化','activity','life','state',{aliases:['角色状态','日程','生理期','能量','健康','心情','日程细化','日程密度']}],
  ['日记与生活','日记、睡眠、阅读与作息配置','notebook-pen','life','diary',{aliases:['日记','睡眠','阅读','作息','梦境']}],
  ['生活观察','日记、梦境、生活轨迹、状态与交互影响','scan-eye','home-section','observation',{aliases:['轨迹','观察']}],
  ['家具与能力','基础生活与拓展家具，启用状态和连接','armchair','home-section','furniture',{aliases:['能力目录','拓展','一起活动','共读']}],
  ['自我','角色档案、外貌口吻、相处资料与世界知识','user-round','manage','governance',{subtab:'profile',aliases:['角色档案','人设','角色设定','人设工坊','配置层级','窗口覆盖']}],
  ['相处资料','核心用户称呼、关系定位与相处方式','heart-handshake','manage','governance',{subtab:'relationship',aliases:['关系资料','核心用户']}],
  ['人格处理','规范人格、创建人格与拟人优化','notebook-pen','manage','governance',{subtab:'questionnaire',aliases:['人格问卷','创建人格','拟人优化','人设工坊','长人设']}],
  ['世界知识','世界设定、导入来源与注入上限','book-open-text','manage','governance',{subtab:'knowledge',aliases:['世界观','知识库']}],
  ['关系网','查看用户与群聊之间的连接关系','network','manage','identity',{aliases:['人物关系']}],
  ['用户','用户目录、人工关系资料与私聊默认权限','users-round','manage','identity-people',{aliases:['用户目录','私聊权限','陌生号','核心用户资料','修改核心资料','人工关系资料']}],
  ['群聊','群聊目录、群内成员与成员线索','messages-square','manage','identity-groups',{aliases:['群聊目录','群成员','成员线索']}],
  ['跨窗口与跨群递话','私聊与群聊目标、确认和成员权限','corner-up-right','manage','identity-access',{aliases:['访问规则','递话','转告']}],
  ['关系与情感','角色关系记录、好感与情感状态','heart-handshake','manage','identity-feelings',{aliases:['情感','好感','关系记录']}],
  ['事实与经历','本插件事实、原话、经历、事实治理与冷归档','orbit','manage','memory',{subtab:'records',aliases:['记忆','共同经历','事实','冷归档','整理与修复','来源与经历']}],
  ['事实治理','已保存事实的更正、钉选、撤回与遗忘治理','shield-check','manage','memory',{subtab:'records',memoryArea:'facts',aliases:['事实更正','钉选事实','遗忘事实','撤回事实']}],
  ['整理策略','事实反思、对话情节与习惯学习设置','sliders-horizontal','manage','memory',{subtab:'settings',aliases:['记忆设置','反思设置','习惯学习']}],
  ['学习与反思','成长进展、表达学习、行为学习与每日复盘','graduation-cap','manage','learning',{subtab:'overview',aliases:['复盘','成长','表达学习','行为学习','学习总览']}],
  ['角色学习策略','技能成长与表达学习的角色级策略','sliders-horizontal','manage','learning',{subtab:'strategy',aliases:['角色策略','技能策略','自定义技能域','表达学习策略','skill','skills','技能']}],
  ['审阅中心','集中审阅待确认的成长、表达与记忆提案','clipboard-check','manage','learning',{subtab:'review',aliases:['学习审阅','待审阅','审阅','审核中心']}],
  ['成长链路','查看与推进角色的成长记录与技能阶段','git-branch','manage','learning',{subtab:'chain',aliases:['成长记录','技能成长','成长进展','skill','skills','技能']}],
  ['表达学习','管理表达规则库与观察素材样本','sparkles','manage','learning',{subtab:'expression',aliases:['表达规则库','观察素材','表达样本','说话习惯']}],
  ['行为模仿','群聊行为模仿策略与习得互动习惯','users','manage','learning',{subtab:'behavior',aliases:['行为学习','群聊习惯','模仿策略']}],
  ['语义目录','全局语义模型策略与观察素材分类','library','manage','learning',{subtab:'semantic',aliases:['全局语义策略','语义素材']}],
  ['每日复盘','角色每日自我复盘开关与历史复盘记录','history','manage','learning',{subtab:'reflection',aliases:['自我复盘','每日反思','插件复盘','self_review']}],
  ['感知','感知仪表盘、时空环境、模型能力、现实触及、外部资讯、健康与撤回记录','scan-eye','manage','perception',{aliases:['感知仪表盘','感知总览','环境','历法','撤回','余额','健康感知','时空与环境']}],
  ['日期与历法','当前日期时区、节假日、调休、农历、节气与黄历上下文设置','calendar-days','manage','perception',{perceptionTab:'config-environment:perception-detail-calendar',aliases:['历法','日历','节气','黄历','农历','日期设置','节假日调休','海外时区','夏令时','本地时间策略']}],
  ['外部资讯','外部资讯来源、网络探索与每日资讯池配置','newspaper','manage','perception',{perceptionTab:'config-news:perception-detail-external',aliases:['资讯来源','AI 资讯','网络探索','外部资讯与检索','每日资讯']}],
  ['现实触及','屏幕读取、手机摄像头授权与米家家居','radio','manage','perception',{perceptionTab:'config-screen',aliases:['屏幕','摄像头','米家','设备授权']}],
  ['理解','图片、视频、文件、网页与合并转发理解','brain-circuit','manage','understanding',{understandingTab:'overview',aliases:['图片理解','视频理解','文件理解','网页理解','合并转发']}],
  ['决策','本轮唤醒、回复节奏、安全防护与群聊参与判断','brain','manage','decision',{decisionView:'overview',aliases:['群聊参与','唤醒','插话','安全防护']}],
  ['Laya 决策控制中心','统一管理全部 Laya / JEV 模块开关、一键预设与内置联动门控','cpu','manage','decision',{subtab:'laya',decisionView:'laya',aliases:['Laya 控制中心','决策控制中心','控制中心','决策中心','统一配置','Laya 统一配置','Laya','JEV','laya','jev']}],
  ['行动','QQ 空间能力开关、频控与主题策略、发说说与拓展行动能力','play','manage','action',{aliases:['QQ 空间','说说','好友动态','空间','空间能力开关','频控与主题策略']}],
  ['主动联系','主动契机、强度档位、联系节律盘、晨间唤醒与开口闸门','heart-handshake','manage','contact',{contactView:'dial',aliases:['节律盘','免打扰','晨间唤醒','契机','开口闸门','强度档位','主动联系强度','联系节奏']}],
  ['主动检视','查看主动联系素材池、外部素材、历史主动记录与触发诊断','sparkles','manage','contact',{contactView:'materials',aliases:['素材与主动检视','外部素材','主动记录','主动素材池','内部记录']}],
  ['表达','文字风格与分段、语音朗读、表情配图、群聊降噪与平台动作','message-square-more','manage','expression',{subtab:'text',aliases:['文字风格','分段','语音朗读','表情配图','平台动作','戳一戳']}],
  ['群聊降噪','控制群聊高频刷屏与无效噪音触发的去噪策略','volume-x','manage','expression',{expressionModule:'expression-group',aliases:['群消息降噪','群聊表达去噪','群聊表达']}],
  ['产出','图像生成触发、额度审核与模型路线','shapes','manage','output',{outputTab:'visual',aliases:['生图','图像生成','生图触发']}],
  ['产出图库','查看、筛选、导出与管理当前角色与群聊已生成的图片','images','manage','output',{outputTab:'gallery',aliases:['相册','图库','生图相册','群聊相册','来源筛选','图库导出']}],
  ['参考素材与衣柜','参考图、衣柜穿搭与素材管理','shirt','manage','output',{outputTab:'materials',aliases:['参考图','衣柜','穿搭','素材']}],
  ['创作与作品','Content 作品库、原生创作与作品预览','book-open','manage','output',{outputTab:'creation',aliases:['作品库','创作书架','Content','原稿','小说']}],
  ['模型与连接','功能任务路由、主备模型、替换策略、失效模型体检与后台任务预算','sliders-horizontal','manage','models',{subtab:'fn',aliases:['任务模型','功能模型','模型路由','模型管理','陪伴通用模型','备用模型','替换策略','高价时段','失效模型替换','模型体检']}],
  ['语音模型','TTS 语音服务、分渠道覆盖、发音人音色与试听','audio-lines','manage','models',{subtab:'voice',aliases:['TTS','发音人','音色','语音服务','语音渠道覆盖']}],
  ['生图模型','在线生图、ComfyUI 与 SD WebUI 连接','image','manage','models',{subtab:'image',aliases:['ComfyUI','SD WebUI','文生图','改图','画图']}],
  ['联网搜索模型','DeepSeek 与外置联网搜索服务配置','globe','manage','models',{subtab:'search',aliases:['联网搜索','搜索服务','DeepSeek 搜索','网页搜索']}],
  ['计价与汇率','模型单价配置、阶梯定价、按次计价、币种显示与实时汇率','coins','manage','models',{subtab:'pricing',aliases:['模型单价','单价','汇率','费用','价格','成本','太费钱','省钱','阶梯定价','按调用轮次计价']}],
  ['额度看板','多站点余额监控、订阅余量与滚动窗口、指定主站、双单位切换与陪伴余额感知联动','wallet-cards','manage','models',{subtab:'quota',aliases:['多站点余额','中转站余额','NewAPI 额度','神人站','余额看板','指定主站','主站','主站点','切换主站','账户余额','订阅余量','订阅窗口','滚动窗口','5小时窗口','quota']}],
  ['Laya 决策模型','Laya / Gemini Decision 决策接口、AstrBot 原生判断接入、连接测试与运行日志','cpu','manage','models',{subtab:'laya',aliases:['Laya','外置决策','Gemini Decision','gemini-decision-1','gemini_decision','AstrBot判断','AstrBot判断提供商']}],
  ['治理与维护','Token 费用统计、阶段观测 P50 延迟、运行诊断、投递排障与缓存状态','settings-2','manage','maintenance',{aliases:['Token 统计','费用统计','维护总览','治理总览']}],
  ['回复效率与阶段观测','近 7 日阶段耗时分布、P50 / P95 响应延迟、Laya 决策耗时与阶段观测覆盖','gauge','manage','maintenance',{subtab:'efficiency',aliases:['回复效率','阶段观测','阶段耗时','P50','P95','延迟分布','耗时分布','P50 Laya 决策']}],
  ['缓存诊断','提示词前缀缓存命中率、缓存写入与成本节省诊断','database','manage','maintenance',{subtab:'cache',aliases:['前缀缓存','KV-Cache','缓存命中率','Prompt Cache','缓存分析']}],
  ['运行诊断与排障','连接状态检测、主动消息试算、内存采样与异常排查','activity','manage','maintenance',{subtab:'diagnostics',aliases:['运行诊断','排障','运行状态','连接测试','内存诊断','为什么不回消息']}],
  ['最近调用记录','按任务与时间筛选最近模型调用、延迟、Token 与失败记录','history','manage','maintenance',{subtab:'recent',aliases:['最近调用','调用记录','调用明细','模型请求记录']}],
  ['运行日志','检索与筛选陪伴插件运行期日志与错误堆栈','scroll-text','manage','maintenance',{subtab:'logs',aliases:['插件日志','错误日志','日志检索','logs']}],
  ['任务提示词','查看与自定义各后台模型任务的运行提示词模板','file-code-2','manage','maintenance',{subtab:'prompts',aliases:['提示词模板','任务提示','模型提示词']}],
  ['系统提示词','编辑角色级系统提示词并按场景预览上下文与预算','scroll-text','manage','maintenance',{subtab:'system-prompts',aliases:['提示词预览','场景预览','核心回复策略','reply_policy','proactive_judge','上下文预算','系统提示']}],
  ['每日巡视','每日状态巡视时刻、记录与保留时长','scan-heart','manage','maintenance',{subtab:'patrol',aliases:['巡视','状态巡视']}],
  ['回复诊断','当前会话最近回复的组成、耗时与诊断详情','stethoscope','manage','maintenance',{subtab:'reply-diagnostics',aliases:['消息诊断','回复排障','为什么不回消息']}],
  ['投递状态审计账本','统一查看入站、回复与主动投递的送达状态、跳过原因与耗时','scroll-text','manage','maintenance',{subtab:'delivery-audit',aliases:['投递账本','收发审计','投递统计','为什么不回消息']}],
  ['灵性提示词对比沙盒','并排对比当前角色提示词与候选方案的差异、Token 与缓存指纹','flask-conical','manage','maintenance',{subtab:'soul-sandbox',aliases:['灵性沙盒','A/B 对比','提示词沙盒','导演版对比']}],
  ['上下文编辑器','可视化检索、编辑、插入、删除原生对话历史并支持 30 份快照回滚','file-pen-line','manage','maintenance',{subtab:'context-editor',aliases:['对话历史编辑','上下文回滚','快照回滚']}],
  ['资料与维护','插件存储空间占用、数据库体检与一键瘦身','database','manage','data',{subtab:'storage',aliases:['存储管理','插件存储','数据清理','数据库瘦身','数据库体检','一键瘦身','VACUUM']}],
  ['性能调优','五档性能预设（自动/省内存/平衡/高性能/兼容稳妥）与高级微调','gauge','manage','data',{subtab:'tuning',aliases:['性能档位','极简','极简模式','极简网页模式','省内存','低配机','平衡推荐','高性能','兼容稳妥','机械硬盘','HDD','卡顿','防卡顿']}],
  ['备份与还原','创建、校验与还原插件数据备份','archive','manage','data',{subtab:'backup',aliases:['备份','还原','恢复']}],
  ['旧版资料迁入','从旧版数据目录迁入角色与历史资料','folder-input','manage','data',{subtab:'migration',aliases:['迁移','旧版数据']}],
  ['配置导入导出','导出脱敏配置快照或从文件导入','arrow-up-down','manage','data',{subtab:'port',aliases:['导出配置','导入配置']}],
  ['设置层管理','查看全局/角色/关系/会话覆盖差异，安全删除多余设置层与一键清理空壳层','layers','manage','data',{subtab:'layers',aliases:['删除设置层','设置层','配置层级','空壳层清理','空壳层','幽灵层','恢复继承','清除覆盖','清除窗口覆盖']}],
  ['账号与会话','陪伴通用模型（全局默认）、Bot 账号、角色映射与跨平台共享窗口绑定','power','manage','host',{aliases:['Bot 账号','角色映射','会话','私聊目标','陪伴通用模型','共享启动模型','插件启动模型','全局默认模型','跨平台','跨平台共用','共享角色','微信']}],
  ['开始使用','首次连接、陪伴通用模型、选择对象、内置部署技能与快速配置','rocket','manage','setup',{aliases:['首次连接','引导','新手配置','陪伴通用模型','快速配置','部署指南']}],
  ['内置部署技能','插件内置中文 Agent Skill（companion-deployment），覆盖安装升级、绑定与排障','book-open-text','manage','setup',{aliases:['skill','skills','技能','内置技能','agent skill','companion-deployment','部署技能','SKILL.md']}],
  ['手机使用','ADB 设备、输入方式与操作范围','smartphone','manage','phone',{aliases:['ADB','手机操作','安卓']}],
  ['手机端连接','陪伴终端扫码配对、网关与上报','link-2','manage','mobile',{aliases:['二维码','扫码','扫码配对','二维码配对','扫一扫','手机配对','连接手机','陪伴终端','配对','网关','手机上报','已配对设备','Tailscale']}],
  ['外观与设置','主题、密度、圆角、字号、动效、配置视图与提示引导','palette','manage','appearance',{aliases:['主题','字号','圆角','动效','深色模式','放大辅助文字','记忆搭档提醒','配置视图','新手核心','新手核心 6 项','常用进阶','专家实验室']}],
  ['自定义左上角图标','上传、裁剪并更换陪伴小屋左上角品牌图标，支持一键恢复默认','image-plus','manage','appearance',{openBrandIcon:true,aliases:['自定义图标','左上角图标','面板图标','陪伴小屋图标','更换图标','brand icon','zdytb','zsjtb']}],
  ['全部功能','全局功能开关地图与分域总览','layout-grid','manage','all',{aliases:['全部功能地图','功能开关','功能总览']}],
  ['我有问题','插件 Wiki、QQ 交流群、GitHub 仓库、问题反馈与二次开发指引','message-circle-question','manage','help',
    {aliases:['帮助','求助','加群','QQ群','群号','交流群','Wiki','插件 Wiki','使用教程','教程','故障排查','仓库地址','GitHub','Issue','反馈','提问']}],
  ['支持陪伴小屋','前往爱发电自愿投喂，或给 GitHub 仓库点 Star','heart','manage','help',
    {anchor:'helpSupport',aliases:['爱发电','投喂','赞助','打赏','捐赠','Star','点星','ifdian','afdian']}],
  ['二次开发指引','二次开发要求、源码结构、小屋前端、独立扩展与贡献指南','code-xml','manage','help',
    {anchor:'helpDevelopment',aliases:['扩展开发','拓展开发','CEP','二次开发','贡献指南','开发文档','源码结构',
      '二次开发要求','维护者要求','开源','公开源码','非商业用途','商用','自愿捐助','产品卖点','许可证',
      '源码共享许可','许可全文','贡献授权','独立联动','LicenseRef-Private-Companion-NC-1.0']}],
];
const configSearchLocations={
  'device.phone':{next:'manage',tab:'phone',root:'#phoneAdbWorkspace'},
  quota:{next:'manage',tab:'output',outputTab:'visual',root:'#imageControlWorkspace'},
  image_review:{next:'manage',tab:'output',outputTab:'visual',root:'#imageControlWorkspace'},
  'image.output':{next:'manage',tab:'output',outputTab:'visual',root:'#imageOutputWorkspace'},
  reaction:{next:'manage',tab:'expression',expressionModule:'expression-reaction',root:'#reactionConfigWorkspace'},
  busy_gate:{next:'manage',tab:'contact',contactView:'gates',root:'#replyGateConfigWorkspace',scopeRequirement:'private',scopeHint:'忙碌顺延与开口闸门为私聊专属设置；请切换到私聊窗口后编辑。'},
  budget:{next:'manage',tab:'models',modelsTab:'fn',root:'#budgetConfigWorkspace'},
  recall:{next:'manage',tab:'perception',perceptionTab:'config-recall:perception-detail-recalls',root:'#recallConfigWorkspace'},
  screen:{next:'manage',tab:'perception',perceptionTab:'config-screen:perception-detail-screen',root:'#screenConfigWorkspace'},
  web_understanding:{next:'manage',tab:'understanding',understandingTab:'web',root:'#webUnderstandingWorkspace'},
  person:{next:'manage',tab:'identity-people',identitySettings:'person',root:'#personConfigWorkspace',scopeRequirement:'private',scopeHint:'人物与私聊授权为私聊专属设置；请切换到私聊窗口后编辑。'},
  private_access:{next:'manage',tab:'identity-people',identitySettings:'private-access',root:'#privateAccessWorkspace',scopeRequirement:'private',scopeHint:'私聊访问规则为私聊专属设置；请切换到私聊窗口后编辑。'},
  private_access_installation:{next:'manage',tab:'identity-people',identitySettings:'stranger-access',root:'#identityStrangerAccessSettingsWorkspace'},
  group_access:{next:'manage',tab:'identity-access',root:'#nonWhitelistedGroupAccessWorkspace',pageAnchor:'identity-nonwl-groups'},
  relay:{next:'manage',tab:'identity-access',root:'#relayConfigWorkspace'},
  'role.growth.skills':{next:'manage',tab:'learning',subtab:'strategy',root:'#growthConfigWorkspace'},
  'expression.learning':{next:'manage',tab:'learning',subtab:'strategy',root:'#expressionLearningConfigWorkspace'},
  role_profile:{next:'manage',tab:'governance',subtab:'profile',root:'#roleProfileConfigWorkspace'},
  relationship_profile:{next:'manage',tab:'governance',subtab:'relationship',root:'#relationshipProfileConfigWorkspace',focusSection:'',fieldAttr:'data-self-relationship-field',scopeRequirement:'private',scopeHint:'相处资料为私聊专属设置；请切换到私聊窗口后编辑。'},
  library:{next:'life',tab:'diary',subtab:'archive',root:'#libraryConfigWorkspace',scopeRequirement:'private',scopeHint:'书架与阅读为私聊专属设置；请切换到私聊窗口后编辑。'},
  'content.authoring':{next:'manage',tab:'output',outputTab:'creation',root:'#contentAuthoringWorkspace'},
  wardrobe:{next:'manage',tab:'output',outputTab:'materials',root:'#materialControlWorkspace'},
  'photo.reference':{next:'manage',tab:'output',outputTab:'materials',root:'#materialControlWorkspace'},
  'proactive.contact':{next:'manage',tab:'contact',contactView:'dial',contactFocus:true,root:'#contactWorkspace',scopeRequirement:'private',scopeHint:'主动联系为私聊专属设置；请切换到私聊窗口后编辑。'},
  voice_reply:{next:'manage',tab:'expression',subtab:'voice',expressionModule:'expression-voice',root:'#voiceReplyPolicyWorkspace'},
  poke:{next:'manage',tab:'expression',subtab:'platform',expressionModule:'expression-platform',root:'#pokePolicyWorkspace'},
  forward_intake:{next:'manage',tab:'understanding',understandingTab:'forwards',root:'#forwardIntakeWorkspace'},
  group_tool_budget:{next:'manage',tab:'decision',decisionView:'tempo',root:'#groupToolBudgetWorkspace'},
  group_banter_fast_path:{next:'manage',tab:'decision',decisionView:'tempo',root:'#groupToolBudgetWorkspace'},
  kv_history_compaction:{next:'manage',tab:'maintenance',subtab:'cache',root:'#kvCompactionWorkspace'},
  'host.model_runtime':{next:'manage',tab:'decision',decisionView:'tempo',root:'#groupToolBudgetWorkspace'},
  'host.reasoning_trim':{next:'manage',tab:'maintenance',subtab:'cache',root:'#kvCompactionWorkspace'},
  'host.layered_image':{next:'manage',tab:'understanding',understandingTab:'image',root:'#contextImageWorkspace',selector:'#layeredImageSection, #layeredImageHostWorkspace'},
  'host.model_resilience':{next:'manage',tab:'models',modelsTab:'fn',modelsSub:'cfg',root:'#modelWorkspace',selector:'#modelResilienceSection, #modelRuntimeHostWorkspace'},
  qzone:{next:'manage',tab:'action',root:'#qzoneConfigWorkspace'},
};
function contactSearchView(entry){
  const field=entry?.field||'';
  const section=entry?.section||'';
  if(typeof window!=='undefined'&&typeof window.CompanionContactPage?.viewForField==='function'){
    return window.CompanionContactPage.viewForField(field,section);
  }
  return 'dial';
}
function configSearchLocation(entry){
  /* 专用编辑器与多子签分区统一在此归口解析，确保全局搜索单一真源。 */
  if(entry.group==='role.state')return {next:'life',tab:'state',stateKind:entry.section,stateField:entry.field,
    scopeRequirement:'private',scopeHint:'角色状态与日程维护为私聊专属设置；请切换到私聊窗口后编辑。'};
  if(entry.group==='memory')return {next:'manage',tab:'memory',subtab:'settings',memoryRoute:'settings',
    root:'#memorySettingsHost',focusSection:entry.section};
  if(entry.group==='conversation.perception'){
    const nativeRoute=window.CompanionNativePerceptionPage?.routeForField?.(entry.field,entry.section);
    if(nativeRoute)return {...nativeRoute};
    const dynamicCal=window.CompanionNativePerceptionPage?.CALENDAR_FIELDS;
    const isCalendar=entry.section==='environment'||(Array.isArray(dynamicCal)&&dynamicCal.includes(entry.field));
    return isCalendar
      ?{next:'manage',tab:'perception',perceptionTab:'config-environment:perception-detail-calendar',
        perceptionSection:'environment',perceptionField:entry.field,root:'#nativeCalendarWorkspace',fieldAttr:'data-native-field'}
      :{next:'manage',tab:'perception',perceptionTab:'config-models:perception-detail-context',
        perceptionSection:'models',perceptionField:entry.field,root:'#nativeModelWorkspace',fieldAttr:'data-native-field'};
  }
  if(entry.group==='proactive.contact')return {next:'manage',tab:'contact',
    contactView:contactSearchView(entry),contactFocus:true,contactField:entry.field,
    contactSection:entry.section||'',root:'#contactWorkspace',
    scopeRequirement:'private',scopeHint:'主动联系为私聊专属设置；请切换到私聊窗口后编辑。'};
  if(entry.group==='image.output'){
    if(entry.section==='scenes')return {next:'manage',tab:'output',outputTab:'capabilities',
      root:'.output-scene-presets',focusSection:''};
    if(entry.section==='style'||entry.section==='prompts')return {next:'manage',tab:'output',outputTab:'capabilities',
      root:'#imageOutputWorkspace',focusSection:entry.section};
    return {next:'manage',tab:'output',outputTab:'visual',root:'#imageOutputWorkspace',focusSection:entry.section||'triggers'};
  }
  if(entry.group==='role_profile'){
    const knownRoleSections=window.CompanionConfigEditors?.sectionIdsFor?.('role_profile')||[];
    const selfSection=knownRoleSections.includes(entry.section)?entry.section:(knownRoleSections[0]||'identity');
    return {next:'manage',tab:'governance',subtab:'profile',selfSection,
      root:'#roleProfileConfigWorkspace',focusSection:selfSection};
  }
  if(entry.group==='knowledge')return entry.section==='members'
    ?{next:'manage',tab:'identity-groups',identitySettings:'group-clues',root:'#memberClueWorkspace',focusSection:''}
    :{next:'manage',tab:'governance',subtab:'knowledge',root:'#knowledgeConfigWorkspace'};
  if(entry.group==='life')return ['rest','backlog'].includes(entry.section)
    ?{next:'manage',tab:'contact',contactView:'gates',root:'#replyGateConfigWorkspace',
      scopeRequirement:'private',scopeHint:'作息与积压门控为私聊专属设置；请切换到私聊窗口后编辑。'}
    :{next:'life',tab:'diary',subtab:'archive',root:'#lifeConfigWorkspace',
      scopeRequirement:'private',scopeHint:'日记、梦境与生活作息为私聊专属设置；请切换到私聊窗口后编辑。'};
  if(entry.group==='group_participation'&&entry.section==='behavior')return {next:'manage',tab:'learning',subtab:'behavior',root:'#behaviorLearningConfigWorkspace'};
  if(entry.group==='group_participation'&&entry.section==='sleep_mute')return {next:'manage',tab:'contact',contactView:'gates',root:'#replyGateConfigWorkspace',focusSection:'sleep_mute'};
  if(entry.group==='group_participation')return entry.section==='denoise'
    ?{next:'manage',tab:'expression',expressionModule:'expression-group',root:'#groupDenoiseWorkspace',focusSection:''}
    :entry.section==='interjection'
      ?{next:'manage',tab:'decision',decisionView:'group',root:'#groupInterjectionConfigWorkspace',
        scopeRequirement:'group',scopeHint:'本群主动插话为群聊专属设置；请先切换到群聊窗口后再编辑。'}
      :{next:'manage',tab:'decision',decisionView:entry.section==='joke_guard'?'safety':'group',
        root:'#groupParticipationConfigWorkspace'};
  return configSearchLocations[entry.group] || null;
}
function replySearchLocation(entry){
  const section=entry?.section||'';
  const route=window.CompanionReplyPage?.sectionRouteFor?.(section);
  if(route)return {...route};
  return null;
}
function resolveSettingTarget(entry){
  if(!entry||typeof entry!=='object')return null;
  if(entry.location&&typeof entry.location==='object')return entry.location;
  return entry.group==='conversation.presentation'
    ?replySearchLocation(entry)
    :configSearchLocation(entry);
}
let visibleSearchResults=[];
let activeSearchResultIndex=0;
let searchScope='all';
let searchExpandedAll=false;
let isSearchComposing=false;
let lastInlinePreferenceUndo=null;
let searchEntryCache=null;
let searchEntryCacheAt=0;
let searchEntryCacheProviders=[];
let searchEntryCacheRegistryRef=null;
let searchPreparedPagesCache=null;
let searchPreparedSettingsCache=null;
let searchPreparedActionsCache=null;
let searchPreparedActionsSig='';
let searchRenderTimer=0;
const SEARCH_RESULT_LIMIT=50;
const SEARCH_ENTRY_CACHE_MS=1500;
const SEARCH_INPUT_DELAY_MS=90;
const SEARCH_RECENT_STORAGE_KEY='companion-v2-search-recent';
const SEARCH_RECENT_MAX=5;
const SEARCH_SCOPE_ORDER=['all','settings','pages','actions'];
const SEARCH_QUICK_ACTIONS=[
  {id:'toggle_simple_private',title:'切换精简私聊视图',desc:'单人私聊一键折叠或展开群聊与高阶分区（不丢配置）',icon:'sparkles',inlineAction:'simple_private',aliases:['精简私聊','单人私聊视图','完整视图','折叠分区','simple_private'],
   available:()=>{const prod=typeof product!=='undefined'?product:window.CompanionProduct;return typeof prod?.setViewMode==='function'&&Array.isArray(window.CompanionShell?.SIMPLE_PRIVATE_HIDDEN_SECTIONS);}},
  {id:'cycle_theme',title:'切换深浅配色主题',desc:'在日间庭院与夜间深色主题间一键切换，即时同步工作区',icon:'palette',inlineAction:'theme',aliases:['切换主题','深色模式','浅色模式','夜间模式','配色主题'],
   available:()=>{const prod=typeof product!=='undefined'?product:window.CompanionProduct;return typeof prod?.setAppearance==='function';}},
  {id:'toggle_follow_light',title:'开关跟随小屋光照切主题',desc:'小屋进入夜晚时自动切换深色主题，昼夜过渡更自然',icon:'sun-moon',inlineAction:'follow_light',aliases:['跟随光照','自动深色','昼夜主题','follow_light'],
   available:()=>{const prod=typeof product!=='undefined'?product:window.CompanionProduct;return typeof prod?.setFollowLight==='function';}},
  {id:'toggle_large_text',title:'开关放大辅助文字',desc:'同步放大陪伴小屋与工作区的辅助说明与详情字号',icon:'a-large-small',inlineAction:'large_text',aliases:['放大辅助文字','大字模式','可读性','large_text'],
   available:()=>typeof window.CompanionDisplayPreferences?.setLargeText==='function'},
  {id:'cycle_config_tier',title:'切换 3 档配置视图',desc:'在新手核心 6 项 / 常用进阶 / 专家实验室间快速轮换',icon:'layers',inlineAction:'config_tier',aliases:['配置视图','新手核心','常用进阶','专家实验室','3档配置视图'],
   available:()=>typeof window.CompanionConfigTiers?.setTier==='function'},
  {id:'toggle_lite_3d',title:'开关 3D 小屋场景渲染',desc:'仅在当前浏览器关闭或恢复首页 3D 画布，低配流畅不重载',icon:'box',inlineAction:'lite_3d',aliases:['关闭 3D','3D 渲染','轻量文字入口','低配模式','lite_3d'],
   available:()=>typeof window.CompanionDisplayPreferences?.setLiteRoom3D==='function'},
  {id:'open_quickstart_wizard',title:'打开 4 步极速开箱向导',desc:'3 分钟完成模型、人设称呼与陪伴性格预设引导',icon:'rocket',inlineAction:'',aliases:['极速向导','极速开箱','4步向导','新手引导'],
   available:()=>typeof window.CompanionSetup?.openQuickstart==='function'},
  {id:'open_laya_center',title:'打开 Laya 决策控制中心',desc:'一屏管理全站模块 Laya / JEV 决策引擎与一键预设',icon:'cpu',inlineAction:'',aliases:['Laya 控制中心','决策控制中心','Laya','JEV','一键预设'],
   available:()=>true},
  {id:'open_models_fn',title:'打开模型与连接路由',desc:'管理陪伴通用模型、功能任务主备路由与替换策略',icon:'sliders-horizontal',inlineAction:'',aliases:['模型与连接','任务模型','功能模型','模型路由','替换策略'],
   available:()=>true},
  {id:'open_maintenance_efficiency',title:'查看回复效率与阶段观测',desc:'查看近 7 日阶段耗时分布、P50 / P95 响应延迟与观测覆盖',icon:'gauge',inlineAction:'',aliases:['回复效率','阶段观测','P50','响应延迟','阶段耗时'],
   available:()=>true},
];
function getAvailableSearchQuickActions(){
  return SEARCH_QUICK_ACTIONS.filter(action=>{
    try{return typeof action.available==='function'?Boolean(action.available()):true;}
    catch{return false;}
  });
}
function readSearchRecent(){
  try{
    const raw=safeLocalGet(SEARCH_RECENT_STORAGE_KEY);
    if(!raw)return [];
    const parsed=JSON.parse(raw);
    if(!Array.isArray(parsed))return [];
    return parsed.filter(item=>item&&typeof item==='object'&&['setting','page','action'].includes(item.kind)&&typeof item.key==='string'&&item.key.length<=160).slice(0,SEARCH_RECENT_MAX);
  }catch{return [];}
}
function writeSearchRecent(list){
  safeLocalSet(SEARCH_RECENT_STORAGE_KEY,JSON.stringify(list.slice(0,SEARCH_RECENT_MAX)));
}
function recordSearchRecent(result){
  if(!result||!result.kind)return;
  let key='',label='';
  if(result.kind==='setting'&&result.entry){
    key=`${result.entry.group||''}|${result.entry.section||''}|${result.entry.field||''}`;
    label=String(result.entry.label||result.entry.field||'').slice(0,80);
  }else if(result.kind==='page'&&Array.isArray(result.data)){
    key=`${result.data[3]||''}|${result.data[4]||''}|${result.data[0]||''}`;
    label=String(result.data[0]||'').slice(0,80);
  }else if(result.kind==='action'&&result.action){
    key=String(result.action.id||'');
    label=String(result.action.title||'').slice(0,80);
  }
  if(!key||!label)return;
  const next=[{kind:result.kind,key,label},...readSearchRecent().filter(item=>!(item.kind===result.kind&&item.key===key))].slice(0,SEARCH_RECENT_MAX);
  writeSearchRecent(next);
}
function clearSearchRecent(){
  safeLocalRemove(SEARCH_RECENT_STORAGE_KEY);
}
function resolveSearchRecentResults(){
  const saved=readSearchRecent();
  if(!saved.length)return [];
  const allSettings=searchableConfigEntries();
  const settingMap=new Map(allSettings.map(r=>[`${r.entry.group||''}|${r.entry.section||''}|${r.entry.field||''}`,r]));
  const pageMap=new Map(searchIndex.map((d,order)=>[`${d[3]||''}|${d[4]||''}|${d[0]||''}`,{kind:'page',data:d,score:0,order,matchKind:'recent',reason:'',matchedTerms:[]}]));
  const actionMap=new Map(getAvailableSearchQuickActions().map((a,order)=>[a.id,{kind:'action',action:a,score:0,order,matchKind:'recent',reason:'',matchedTerms:[]}]));
  const out=[];
  for(const rec of saved){
    if(rec.kind==='setting'&&settingMap.has(rec.key))out.push({...settingMap.get(rec.key),matchKind:'recent',reason:'',matchedTerms:[]});
    else if(rec.kind==='page'&&pageMap.has(rec.key))out.push(pageMap.get(rec.key));
    else if(rec.kind==='action'&&actionMap.has(rec.key))out.push(actionMap.get(rec.key));
  }
  return out;
}
function isCollapsedBySimplePrivate(tab){
  if(!tab)return false;
  try{
    const prod=typeof product!=='undefined'?product:window.CompanionProduct;
    const simple=typeof isSimplePrivateView==='function'?isSimplePrivateView():(prod?.viewMode?.()==='simple_private');
    if(!simple)return false;
    const keepGroup=typeof keepsGroupInSimplePrivate==='function'
      ?keepsGroupInSimplePrivate()
      :(prod?.simplePrivateShowGroup?.()===true);
    const groupSections=window.CompanionShell?.SIMPLE_PRIVATE_GROUP_SECTIONS||['decision','identity-groups'];
    if(keepGroup&&groupSections.includes(tab))return false;
    const hiddenList=window.CompanionShell?.SIMPLE_PRIVATE_HIDDEN_SECTIONS||[];
    return hiddenList.includes(tab)||tab==='identity-groups';
  }catch{return false;}
}
function readSafeInlinePreferenceStatus(actionId){
  try{
    const prod=typeof product!=='undefined'?product:window.CompanionProduct;
    if(actionId==='simple_private'){
      if(typeof prod?.setViewMode!=='function')return null;
      const on=prod?.viewMode?.()==='simple_private';
      return {label:on?'已开启':'已关闭',on,inlineAction:'simple_private',toggleLabel:on?'切回完整':'一键开启'};
    }
    if(actionId==='lite_3d'){
      if(typeof window.CompanionDisplayPreferences?.setLiteRoom3D!=='function')return null;
      const on=Boolean(window.CompanionDisplayPreferences?.liteRoom3D?.()||(typeof document!=='undefined'&&document.documentElement?.dataset?.performanceMode==='lite'));
      return {label:on?'已关闭 3D':'3D 已开启',on,inlineAction:'lite_3d',toggleLabel:on?'恢复 3D':'关闭 3D'};
    }
    if(actionId==='follow_light'){
      if(typeof prod?.setFollowLight!=='function')return null;
      const on=Boolean(prod?.followLight?.());
      return {label:on?'已开启':'已关闭',on,inlineAction:'follow_light',toggleLabel:on?'关闭':'开启'};
    }
    if(actionId==='large_text'){
      if(typeof window.CompanionDisplayPreferences?.setLargeText!=='function')return null;
      const on=Boolean(window.CompanionDisplayPreferences?.largeText?.());
      return {label:on?'已开启':'已关闭',on,inlineAction:'large_text',toggleLabel:on?'关闭':'开启'};
    }
    if(actionId==='config_tier'){
      const tiersApi=window.CompanionConfigTiers;
      if(typeof tiersApi?.setTier!=='function')return null;
      const cur=tiersApi?.getTier?.()||'expert';
      const meta=tiersApi?.tierMeta?.(cur);
      return {label:`当前：${meta?.label||cur}`,on:cur!=='expert',inlineAction:'config_tier',toggleLabel:'切换档位'};
    }
    if(actionId==='theme'){
      if(typeof prod?.setAppearance!=='function')return null;
      const cur=prod?.appearance?.()?.theme||'courtyard';
      const info=(window.CompanionTheme?.THEMES||[]).find(t=>t.id===cur);
      const isDark=info?.mode==='dark'||cur==='night'||cur==='walnut';
      return {label:`当前：${info?.label||cur}`,on:isDark,inlineAction:'theme',toggleLabel:isDark?'切日间':'切夜间'};
    }
  }catch{}
  return null;
}
function readSearchLiveStatus(entry){
  if(!entry)return null;
  if(entry.inlineAction)return readSafeInlinePreferenceStatus(entry.inlineAction);
  if(typeof entry.currentValue==='boolean'){
    return {label:entry.currentValue?'已开启':'已关闭',on:entry.currentValue,inlineAction:''};
  }
  try{
    if(typeof allFeaturesState!=='undefined'&&allFeaturesState?.saved&&entry.group&&entry.field){
      const val=allFeaturesState.saved[entry.group]?.[entry.field];
      if(typeof val==='boolean')return {label:val?'已开启':'已关闭',on:val,inlineAction:''};
    }
  }catch{}
  return null;
}
function runSafeInlinePreference(actionId,{isUndo=false}={}){
  try{
    const prod=typeof product!=='undefined'?product:window.CompanionProduct;
    if(actionId==='simple_private'){
      if(typeof prod?.setViewMode!=='function')return false;
      const prev=prod?.viewMode?.()==='simple_private'?'simple_private':'full';
      const next=prev==='simple_private'?'full':'simple_private';
      void prod.setViewMode(next);
      if(!isUndo)lastInlinePreferenceUndo={actionId,undo:()=>void prod.setViewMode(prev),label:next==='simple_private'?'精简私聊视图':'完整视图'};
      if(typeof toast==='function')toast(next==='simple_private'?'已开启精简私聊视图（已保存配置全部保留）':'已切回完整视图，全部功能分区均已展开');
      return true;
    }
    if(actionId==='lite_3d'){
      if(typeof window.CompanionDisplayPreferences?.setLiteRoom3D!=='function')return false;
      const prev=Boolean(window.CompanionDisplayPreferences?.liteRoom3D?.());
      const next=!prev;
      window.CompanionDisplayPreferences.setLiteRoom3D(next);
      if(!isUndo)lastInlinePreferenceUndo={actionId,undo:()=>window.CompanionDisplayPreferences.setLiteRoom3D(prev),label:'3D 场景渲染'};
      if(typeof toast==='function')toast(next?'已关闭首页 3D 场景渲染（仅保留轻量文字入口）':'已恢复首页 3D 小屋场景渲染');
      return true;
    }
    if(actionId==='follow_light'){
      if(typeof prod?.setFollowLight!=='function')return false;
      const prev=Boolean(prod?.followLight?.());
      const next=prod.setFollowLight(!prev);
      if(!isUndo)lastInlinePreferenceUndo={actionId,undo:()=>prod.setFollowLight(prev),label:'跟随小屋光照'};
      if(typeof toast==='function')toast(next?'已开启：小屋进入夜晚时自动切深色主题':'已关闭：主题不再自动跟随光照');
      return true;
    }
    if(actionId==='large_text'){
      if(typeof window.CompanionDisplayPreferences?.setLargeText!=='function')return false;
      const prev=Boolean(window.CompanionDisplayPreferences?.largeText?.());
      const next=window.CompanionDisplayPreferences.setLargeText(!prev);
      if(!isUndo)lastInlinePreferenceUndo={actionId,undo:()=>window.CompanionDisplayPreferences.setLargeText(prev),label:'放大辅助文字'};
      if(typeof toast==='function')toast(next?'已开启放大辅助文字':'已关闭放大辅助文字');
      return true;
    }
    if(actionId==='config_tier'){
      const tiersApi=window.CompanionConfigTiers;
      if(typeof tiersApi?.setTier!=='function')return false;
      const order=['core','advanced','expert'];
      const prev=tiersApi.getTier();
      const next=order[(order.indexOf(prev)+1)%order.length];
      tiersApi.setTier(next,{reason:'search_inline'});
      const nextMeta=tiersApi.tierMeta(next);
      if(!isUndo)lastInlinePreferenceUndo={actionId,undo:()=>tiersApi.setTier(prev,{reason:'search_inline_undo'}),label:'配置视图档位'};
      if(typeof toast==='function')toast(`配置视图已切换为「${nextMeta?.label||next}」`);
      return true;
    }
    if(actionId==='theme'){
      if(typeof prod?.setAppearance!=='function')return false;
      const prev=prod?.appearance?.()?.theme||'courtyard';
      const info=(window.CompanionTheme?.THEMES||[]).find(t=>t.id===prev);
      const isDark=info?.mode==='dark'||prev==='night'||prev==='walnut';
      const next=isDark?'courtyard':'night';
      prod.setAppearance('theme',next);
      if(!isUndo)lastInlinePreferenceUndo={actionId,undo:()=>prod.setAppearance('theme',prev),label:'配色主题'};
      if(typeof toast==='function')toast(next==='night'?'已切换至夜间「夜读」深色主题':'已切换至日间「庭院」浅色主题');
      return true;
    }
  }catch{}
  return false;
}
function runSearchQuickAction(action){
  if(!action)return false;
  if(action.inlineAction){
    const ok=runSafeInlinePreference(action.inlineAction);
    if(ok&&$('#searchDialog')?.open)renderSearch();
    return ok;
  }
  if(action.id==='open_quickstart_wizard'){
    if(typeof closeSearch==='function')closeSearch({restoreFocus:false});
    void openSearchSetting({entry:{group:'setup.guide',section:'quickstart',field:'quickstart_wizard',label:action.title},location:{next:'manage',tab:'setup',openQuickstart:true,root:'#setupGuideHost',selector:'[data-setup-action="open-quickstart"], #setupGuideHost'}});
    return true;
  }
  if(action.id==='open_laya_center'){
    if(typeof closeSearch==='function')closeSearch({restoreFocus:false});
    void openSearchPage(['Laya 决策控制中心','','cpu','manage','decision',{subtab:'laya',decisionView:'laya'}]);
    return true;
  }
  if(action.id==='open_models_fn'){
    if(typeof closeSearch==='function')closeSearch({restoreFocus:false});
    void openSearchPage(['模型与连接','','sliders-horizontal','manage','models',{subtab:'fn'}]);
    return true;
  }
  if(action.id==='open_maintenance_efficiency'){
    if(typeof closeSearch==='function')closeSearch({restoreFocus:false});
    void openSearchPage(['回复效率与阶段观测','','gauge','manage','maintenance',{subtab:'efficiency'}]);
    return true;
  }
  return false;
}
function rankedSearchActions(query){
  const available=getAvailableSearchQuickActions();
  const terms=searchTerms(query);
  if(!terms.length)return available.map((action,order)=>({kind:'action',action,score:0,order,matchKind:'empty',reason:'',matchedTerms:[]}));
  const engine=window.CompanionSearchEngine;
  if(engine&&typeof engine.prepare==='function'&&typeof engine.search==='function'){
    const sig=available.map(a=>a.id).join('|');
    if(!searchPreparedActionsCache||searchPreparedActionsSig!==sig){
      searchPreparedActionsSig=sig;
      searchPreparedActionsCache=engine.prepare(available,{
        getTitle:a=>a.title,getDesc:a=>a.desc,getKey:a=>a.id,
        getAliases:a=>a.aliases||[],getGroup:()=>'快捷操作',
      });
    }
    return engine.search(searchPreparedActionsCache,query).map(hit=>({
      kind:'action',action:hit.item,score:hit.score,order:hit.order,
      matchKind:hit.matchKind,reason:hit.reason,matchedTerms:hit.matchedTerms,
    }));
  }
  const norm=normalizeSearchText(query).trim();
  return available.map((action,order)=>{
    let score=0;
    for(const term of terms){
      let best=Math.max(textSearchScore(action.title,term,[114,88,64]),textSearchScore(action.desc,term,[24,19,15]));
      for(const al of (action.aliases||[]))best=Math.max(best,textSearchScore(al,term,[84,64,46]));
      if(!best)return {kind:'action',action,score:-1,order};
      score+=best;
    }
    if(normalizeSearchText(action.title)===norm)score+=28;
    return {kind:'action',action,score,order};
  }).filter(r=>r.score>0);
}
const SEARCH_PAGE_LABELS={all:'全部功能',home:'首页与小屋',state:'状态与日程',diary:'日记与生活',identity:'关系网','identity-people':'用户','identity-groups':'群聊','identity-access':'访问规则','identity-feelings':'关系与情感',memory:'事实与经历',understanding:'理解',contact:'主动联系',expression:'表达',governance:'自我',output:'产出',models:'模型与连接',perception:'感知',decision:'决策',action:'行动',learning:'学习与反思',host:'账号与会话',maintenance:'治理与维护',data:'资料与维护',phone:'手机使用',mobile:'手机端连接',setup:'开始使用',persona:'人格处理',appearance:'外观与设置'};
function normalizeSearchText(text){return String(text??'').normalize('NFKC').toLocaleLowerCase();}
function searchTerms(query){return normalizeSearchText(query).trim().split(/[\s,，;；、\/|]+/).filter(Boolean);}
function escapeSearchPattern(value){return String(value).replace(/[.*+?^${}()|[\]\\]/g,'\\$&');}
function highlightSearchText(value,terms){
  const text=String(value??'');
  const parts=(Array.isArray(terms)?terms:[]).filter(Boolean);
  if(!parts.length)return escapeHTML(text);
  if(window.CompanionSearchEngine?.highlight)return window.CompanionSearchEngine.highlight(text,parts,escapeHTML);
  const pattern=new RegExp(`(${parts.map(escapeSearchPattern).join('|')})`,'gi');
  return text.split(pattern).map((part,index)=>index%2?`<mark>${escapeHTML(part)}</mark>`:escapeHTML(part)).join('');
}
function searchableConfigEntries(){
  const now=Date.now();
  const providers=[window.CompanionConfigEditors,window.CompanionReplyPage,window.CompanionHostOptionsPage,
    window.CompanionStateMaintenance,window.CompanionMemorySettingsSection,window.CompanionNativePerceptionPage,
    window.CompanionLayaControlCenter];
  const registry=window.CompanionSearchRegistry||null;
  const catalogRef=registry?.getCatalog?.()||null;
  if(searchEntryCache&&now-searchEntryCacheAt<SEARCH_ENTRY_CACHE_MS
      &&registry===searchEntryCacheRegistryRef?.registry
      &&catalogRef===searchEntryCacheRegistryRef?.catalog
      &&providers.length===searchEntryCacheProviders.length
      &&providers.every((provider,index)=>provider===searchEntryCacheProviders[index]))return searchEntryCache;
  searchEntryCacheProviders=providers;
  searchEntryCacheRegistryRef={registry,catalog:catalogRef};
  const editors=window.CompanionConfigEditors?.searchEntries?.()||[];
  const replies=window.CompanionReplyPage?.searchEntries?.()||[];
  const hostOptions=window.CompanionHostOptionsPage?.searchEntries?.()||[];
  /* 三个由专用编辑器承接的分区，此前整组不在索引里（role.state 85、memory 30、
     conversation.perception 11，共 126 个可编辑字段搜不到）。 */
  const states=window.CompanionStateMaintenance?.searchEntries?.()||[];
  const memories=window.CompanionMemorySettingsSection?.searchEntries?.()||[];
  const perceptions=window.CompanionNativePerceptionPage?.searchEntries?.()||[];
  const layaHub=window.CompanionLayaControlCenter?.searchEntries?.()||[];
  const registered=registry?.collectSettings?.()||[];
  const nonPluginRegistered=[];
  const pluginConfigRegistered=[];
  for(const item of registered){
    if(String(item?.group||'').startsWith('plugin_config.'))pluginConfigRegistered.push(item);
    else nonPluginRegistered.push(item);
  }
  const seen=new Set();
  const byCanonical=new Map();
  const entries=[];
  const appendEntry=entry=>{
    const location=resolveSettingTarget(entry);
    if(!location)return null;
    const key=JSON.stringify([entry.group,entry.section,entry.field]);
    if(seen.has(key))return null;
    seen.add(key);
    const breadcrumb=[entry.groupTitle||SEARCH_PAGE_LABELS[location.tab]||location.tab,entry.sectionTitle].filter((part,idx,arr)=>part&&arr.indexOf(part)===idx).join(' › ');
    const paths=Array.isArray(entry.paths)?entry.paths:[];
    const originalKey=(entry.group&&entry.field&&!String(entry.field).includes('.')&&!String(entry.group).startsWith('plugin_config.'))
      ?`${entry.group}.${entry.field}`:'';
    const dottedKey=registry?.canonicalSettingPath?.(entry)||originalKey;
    const aliases=[...new Set([...(Array.isArray(entry.aliases)?entry.aliases:[]),...paths,
      ...paths.map(path=>path.slice(path.lastIndexOf('.')+1))].filter(value=>typeof value==='string'&&value))];
    const expApi=window.CompanionExperiencePresets;
    const expAliases=[
      ...(dottedKey?expApi?.settingAliases?.(dottedKey)||[]:[]),
      ...(expApi?.settingAliases?.(entry.group,entry.field)||[]),
    ];
    for(const alias of expAliases){
      if(!aliases.includes(alias))aliases.push(alias);
    }
    if(originalKey&&originalKey!==dottedKey&&!aliases.includes(originalKey))aliases.push(originalKey);
    if(dottedKey&&!aliases.includes(dottedKey))aliases.push(dottedKey);
    const wrapped={kind:'setting',entry:{...entry,aliases,dottedKey:dottedKey||entry.field},location,breadcrumb,
      schemaPaths:[...new Set([...(String(entry.field||'').includes('.')?[entry.field]:(dottedKey?[dottedKey]:[])),...paths])],
      texts:{
        label:normalizeSearchText(entry.label),
        field:normalizeSearchText(dottedKey?`${entry.field} ${dottedKey}`:entry.field),
        sectionTitle:normalizeSearchText(entry.sectionTitle),
        groupTitle:normalizeSearchText(entry.groupTitle),
        help:normalizeSearchText(entry.help),
        aliases:aliases.map(normalizeSearchText),
      }};
    entries.push(wrapped);
    const canonicalKey=`${entry.group}\0${entry.field}`;
    if(!byCanonical.has(canonicalKey))byCanonical.set(canonicalKey,wrapped);
    return wrapped;
  };
  for(const entry of [...editors,...replies,...hostOptions,...states,...memories,...perceptions,...layaHub,...nonPluginRegistered]){
    appendEntry(entry);
  }
  const resolveCanonicalOwner=registry?.pluginConfigCanonicalOwner;
  for(const entry of pluginConfigRegistered){
    const ownerSpec=typeof resolveCanonicalOwner==='function'?resolveCanonicalOwner(entry.field):null;
    const owner=ownerSpec?byCanonical.get(`${ownerSpec.group}\0${ownerSpec.field}`):null;
    if(owner){
      const extraAliases=[entry.field,entry.label,...(Array.isArray(entry.aliases)?entry.aliases:[])].filter(Boolean);
      const existingNorm=new Set(owner.texts.aliases);
      for(const alias of extraAliases){
        const norm=normalizeSearchText(alias);
        if(!norm||existingNorm.has(norm))continue;
        existingNorm.add(norm);
        owner.entry.aliases.push(alias);
        owner.texts.aliases.push(norm);
      }
      if(!owner.schemaPaths.includes(entry.field))owner.schemaPaths.push(entry.field);
      continue;
    }
    const wrapped=appendEntry(entry);
    if(wrapped&&!wrapped.schemaPaths.includes(entry.field))wrapped.schemaPaths.push(entry.field);
  }
  searchEntryCache=entries;
  searchEntryCacheAt=now;
  searchPreparedSettingsCache=null;
  return entries;
}
function invalidateSearchCache(){searchEntryCache=null;searchEntryCacheAt=0;searchPreparedSettingsCache=null;searchPreparedPagesCache=null;}
bindSearchRegistryInvalidation();
function textSearchScore(value,term,weights){
  const text=normalizeSearchText(value);
  if(!text)return 0;
  if(text===term)return weights[0];
  if(text.startsWith(term))return weights[1];
  if(text.includes(term))return weights[2];
  return 0;
}
/* 索引里的配置项是 {entry,location,texts} 包装对象，预归一化文本挂在包装对象上；
   打分函数历史上还被直接传过原始条目（原始条目没有 texts）。两种形状都要能打分：
   先取包装对象的 entry/texts，包装对象缺 texts 时就地从条目归一化一份。 */
function settingSearchScore(result,terms,query,location){
  const entry=result?.entry||result||{};
  const texts=result?.texts||entry.texts||{
    label:normalizeSearchText(entry.label),
    field:normalizeSearchText(entry.field),
    sectionTitle:normalizeSearchText(entry.sectionTitle),
    groupTitle:normalizeSearchText(entry.groupTitle),
    help:normalizeSearchText(entry.help),
    aliases:(Array.isArray(entry.aliases)?entry.aliases:[]).map(normalizeSearchText),
  };
  const fields=[
    [texts.label,[120,94,72]],
    [texts.field,[84,68,50]],
    [texts.sectionTitle,[62,48,36]],
    [texts.groupTitle,[54,42,30]],
    [texts.help,[22,18,14]],
  ];
  let score=0;
  for(const term of terms){
    let best=0;
    for(const [value,weights] of fields)best=Math.max(best,textSearchScore(value,term,weights));
    for(const alias of (texts.aliases||[]))best=Math.max(best,textSearchScore(alias,term,[82,62,46]));
    if(!best)return -1;
    score+=best;
  }
  if(normalizeSearchText(entry.label)===query)score+=32;
  const currentTab=route==='manage'?manageTab:route==='life'?lifeTab:'';
  if(location&&currentTab&&location.tab===currentTab)score+=18;
  return score;
}
function pageSearchScore(data,terms,query){
  const [title,description,,,,opts]=data;
  const aliases=Array.isArray(opts?.aliases)?opts.aliases:[];
  let score=0;
  for(const term of terms){
    let best=Math.max(textSearchScore(title,term,[112,86,62]),textSearchScore(description,term,[24,19,15]));
    for(const alias of aliases)best=Math.max(best,textSearchScore(alias,term,[82,62,46]));
    if(!best)return -1;
    score+=best;
  }
  if(normalizeSearchText(title)===query)score+=28;
  return score;
}
function rankedSearchResults(query){
  const terms=searchTerms(query);
  const normalized=normalizeSearchText(query).trim();
  if(!terms.length)return searchIndex.map((data,order)=>({kind:'page',data,score:0,order,matchKind:'empty',reason:'',matchedTerms:[]}));
  const engine=window.CompanionSearchEngine;
  if(engine&&typeof engine.prepare==='function'&&typeof engine.search==='function'){
    const currentTab=route==='manage'?manageTab:route==='life'?lifeTab:'';
    if(!searchPreparedPagesCache){
      searchPreparedPagesCache=engine.prepare(searchIndex,{
        getTitle:d=>d[0],
        getDesc:d=>d[1],
        getKey:d=>d[4]||'',
        getAliases:d=>Array.isArray(d[5]?.aliases)?d[5].aliases:[],
        getGroup:()=>'页面',
      });
    }
    const allSettings=searchableConfigEntries();
    if(!searchPreparedSettingsCache){
      searchPreparedSettingsCache=engine.prepare(allSettings,{
        getTitle:r=>r.entry.label,
        getDesc:r=>r.entry.help,
        getKey:r=>r.entry.dottedKey&&r.entry.dottedKey!==r.entry.field?`${r.entry.field} ${r.entry.dottedKey}`:r.entry.field,
        getAliases:r=>Array.isArray(r.entry.aliases)?r.entry.aliases:[],
        getGroup:r=>`${r.entry.groupTitle||''} ${r.entry.sectionTitle||''}`.trim(),
        getBreadcrumb:r=>r.breadcrumb||'',
      });
    }
    const pages=engine.search(searchPreparedPagesCache,query).map(hit=>({
      kind:'page',data:hit.item,score:hit.score,order:hit.order,
      matchKind:hit.matchKind,reason:hit.reason,matchedTerms:hit.matchedTerms,
    }));
    const settings=engine.search(searchPreparedSettingsCache,query,{
      bonus:r=>(r.location&&currentTab&&r.location.tab===currentTab?18:0),
    }).map(hit=>({
      ...hit.item,score:hit.score,order:hit.order,
      matchKind:hit.matchKind,reason:hit.reason,matchedTerms:hit.matchedTerms,
    }));
    return [...pages,...settings].sort((left,right)=>right.score-left.score
      ||(left.kind===right.kind?left.order-right.order:left.kind==='setting'?-1:1));
  }
  const pages=searchIndex.map((data,order)=>({kind:'page',data,score:pageSearchScore(data,terms,normalized),order}))
    .filter(result=>result.score>0);
  const settings=searchableConfigEntries().map((result,order)=>({...result,
    score:settingSearchScore(result,terms,normalized,result.location),order})).filter(result=>result.score>0);
  return [...pages,...settings].sort((left,right)=>right.score-left.score
    ||(left.kind===right.kind?left.order-right.order:left.kind==='setting'?-1:1));
}
function updateSearchSelection(){
  const options=$('#searchResults')?.querySelectorAll?.('[data-search-result]')||[];
  options.forEach((option,index)=>option.setAttribute?.('aria-selected',String(index===activeSearchResultIndex)));
  const active=activeSearchResultIndex>=0?options[activeSearchResultIndex]:null;
  const input=$('#globalSearch');
  input?.setAttribute?.('aria-activedescendant',active?.id||'');
  active?.scrollIntoView?.({block:'nearest'});
}
function moveSearchSelection(direction){
  const resultCount=visibleSearchResults.length;
  if(!resultCount)return false;
  const nextIndex=(activeSearchResultIndex+direction)%resultCount;
  activeSearchResultIndex=(nextIndex+resultCount)%resultCount;
  updateSearchSelection();
  return true;
}
function activateSearchSelection(){
  if(activeSearchResultIndex<0||activeSearchResultIndex>=visibleSearchResults.length)return false;
  const options=$('#searchResults')?.querySelectorAll?.('[data-search-result]')||[];
  options[activeSearchResultIndex]?.click?.();
  return true;
}
function handleGlobalSearchKeydown(event){
  if(isSearchComposing||event.isComposing||event.keyCode===229)return;
  if(event.key==='Escape'){
    if(searchRenderTimer){clearTimeout(searchRenderTimer);searchRenderTimer=0;}
    const input=$('#globalSearch');
    if(input&&String(input.value||'').length>0){
      event.preventDefault();
      input.value='';
      searchExpandedAll=false;
      renderSearch();
      input.focus?.();
      return;
    }
    event.preventDefault();
    if(typeof closeSearch==='function')closeSearch({restoreFocus:true});
    else $('#searchDialog')?.close?.();
    return;
  }
  if(event.key==='Tab'&&event.target===$('#globalSearch')){
    event.preventDefault();
    const curIdx=SEARCH_SCOPE_ORDER.indexOf(searchScope);
    const nextIdx=(curIdx+(event.shiftKey?SEARCH_SCOPE_ORDER.length-1:1))%SEARCH_SCOPE_ORDER.length;
    setSearchScope(SEARCH_SCOPE_ORDER[nextIdx]);
    $('#globalSearch')?.focus?.();
    return;
  }
  if(event.key==='ArrowDown'||event.key==='ArrowUp'){
    event.preventDefault();flushSearchRender();moveSearchSelection(event.key==='ArrowDown'?1:-1);return;
  }
  if(event.key==='PageDown'||event.key==='PageUp'){
    event.preventDefault();flushSearchRender();moveSearchSelection(event.key==='PageDown'?5:-5);return;
  }
  if(event.key==='Home'||event.key==='End'){
    const inputVal=$('#globalSearch')?.value||'';
    if(!inputVal||event.altKey){
      event.preventDefault();flushSearchRender();
      if(visibleSearchResults.length){
        activeSearchResultIndex=event.key==='Home'?0:visibleSearchResults.length-1;
        updateSearchSelection();
      }
    }
    return;
  }
  if(event.key==='Enter'){
    event.preventDefault();flushSearchRender();
    if(event.shiftKey&&!event.altKey){
      const active=visibleSearchResults[activeSearchResultIndex];
      if(active?.kind==='setting'){
        const expField=window.CompanionExperiencePresets?.lookupFieldByPath?.(active.location?.nativeConfig?.path||active.entry?.dottedKey||'')
          ||window.CompanionExperiencePresets?.lookupFieldByPath?.(active.entry?.group,active.entry?.field)||null;
        if(expField?.canonicalPath&&window.CompanionExperiencePresets?.openExperiencePresetDialog){
          closeSearch({restoreFocus:false,immediate:true});
          void window.CompanionExperiencePresets.openExperiencePresetDialog('natural_upgraded',{field:expField.canonicalPath})
            .then(outcome=>{if(outcome?.message)toast(outcome.message);});
          return;
        }
      }
    }
    if(event.altKey){
      const active=visibleSearchResults[activeSearchResultIndex];
      const inlineAct=active?.kind==='setting'?active.entry?.inlineAction:active?.kind==='action'?active.action?.inlineAction:'';
      if(inlineAct&&runSafeInlinePreference(inlineAct)){
        renderSearch();
        return;
      }
    }
    activateSearchSelection();
  }
}
function scheduleSearchRender(){
  clearTimeout(searchRenderTimer);
  searchRenderTimer=setTimeout(()=>{searchRenderTimer=0;renderSearch();},SEARCH_INPUT_DELAY_MS);
}
function flushSearchRender(){
  if(!searchRenderTimer)return;
  clearTimeout(searchRenderTimer);searchRenderTimer=0;renderSearch();
}
function setSearchScope(scope){
  if(!SEARCH_SCOPE_ORDER.includes(scope))return false;
  if(searchRenderTimer){clearTimeout(searchRenderTimer);searchRenderTimer=0;}
  searchScope=scope;searchExpandedAll=false;activeSearchResultIndex=0;renderSearch();return true;
}
function renderSearchRowMarkup(result,index,terms,selected,options={}){
  const hlTerms=Array.isArray(result.matchedTerms)&&result.matchedTerms.length?result.matchedTerms:terms;
  const reasonBadge=result.reason?`<span class="search-reason-badge">${escapeHTML(result.reason)}</span>`:'';
  const hideActionBadge=Boolean(options&&options.hideActionBadge);
  const tiersApi=window.CompanionConfigTiers;
  const currentTier=tiersApi?.getTier?.()||'expert';
  if(result.kind==='action'){
    const act=result.action;
    const live=act.inlineAction?readSafeInlinePreferenceStatus(act.inlineAction):null;
    const statusPill=live?`<span class="search-live-pill ${live.on?'is-on':'is-off'}">${escapeHTML(live.label)}</span>`:'';
    const inlineBtn=live&&live.inlineAction
      ?`<span class="search-inline-action" role="button" tabindex="-1" data-search-inline-toggle="${escapeHTML(live.inlineAction)}" title="Alt+Enter 直接切换（零后端副作用）">${escapeHTML(live.toggleLabel||'切换')}</span>`
      :'';
    const metaHtml=(statusPill||inlineBtn)?`<span class="search-result-meta">${statusPill}${inlineBtn}</span>`:'';
    const actionBadge=hideActionBadge?'':'<span class="search-action-badge">快捷操作</span>';
    return `<button id="search-option-${index}" class="search-result is-action" type="button" role="option" aria-selected="${selected}" data-search-result="${index}"><span class="search-result-icon" aria-hidden="true">${I(act.icon||'zap')}</span><span class="search-result-body"><strong><span class="search-result-title">${highlightSearchText(act.title,hlTerms)}</span>${actionBadge}${reasonBadge}</strong><small class="search-result-path">${highlightSearchText(act.desc,hlTerms)}</small></span>${metaHtml}<span class="search-result-arrow" aria-hidden="true">${I('chevron-right')}</span></button>`;
  }
  if(result.kind==='setting'){
    const {entry,location}=result;
    const pageLabels={all:'全部功能',home:'首页与小屋',state:'状态与日程',diary:'日记与生活',identity:'关系网','identity-people':'用户','identity-groups':'群聊','identity-access':'访问规则','identity-feelings':'关系与情感',memory:'事实与经历',understanding:'理解',contact:'主动联系',expression:'表达',governance:'自我',output:'产出',models:'模型与连接',perception:'感知',decision:'决策',action:'行动',learning:'学习与反思',host:'账号与会话',maintenance:'治理与维护',data:'资料与维护',phone:'手机使用',mobile:'手机端连接',setup:'开始使用',persona:'人格处理',appearance:'外观与设置'};
    const rootLabel=location.nativeConfig
      ?(location.nativeConfig.plugin==='astrbot_plugin_private_companion'?'陪伴 · 安装默认'
        :nativePluginTitles()[location.nativeConfig.plugin]||'插件配置')
      :location.nativeExtension
      ?(entry.groupTitle||'原生扩展')
      :(String(entry.group||'').startsWith('plugin_config.')?'插件全局配置':(pageLabels[location.tab]||(typeof manageTabs!=='undefined'&&manageTabs.find(([tab])=>tab===location.tab)?.[2])||location.tab));
    const breadcrumb=[rootLabel,entry.sectionTitle].filter((part,idx,arr)=>part&&arr.indexOf(part)===idx).join(' › ');
    const prefix=location.nativeExtension||String(entry.group||'').startsWith('plugin_config.')?'':'配置项 · ';
    const context=[`${prefix}${breadcrumb}`,entry.field].filter(Boolean).join(' · ');
    const iconName=location.nativeExtension?'puzzle':location.modelsTab||location.modelsTask?'cpu':location.workspaceFocus?'power':'sliders-horizontal';
    const helpPreview=entry.help&&terms.length?`<small class="search-result-help">${highlightSearchText(entry.help,hlTerms)}</small>`:'';
    const itemTier=tiersApi?.classifyField?.({group:entry.group,section:entry.section,field:entry.field,navTab:location.tab});
    const tierBadge=tiersApi&&itemTier
      ?tiersApi.renderTierBadge(itemTier,{
        penetrated:tiersApi.tierRank(itemTier)>tiersApi.tierRank(currentTier),
        compact:true,
      })
      :'';
    const collapsedBadge=isCollapsedBySimplePrivate(location.tab)?'<span class="search-collapsed-badge">精简视图已折叠</span>':'';
    const expField=window.CompanionExperiencePresets?.lookupFieldByPath?.(location.nativeConfig?.path||entry.dottedKey||'')
      ||window.CompanionExperiencePresets?.lookupFieldByPath?.(entry.group,entry.field)||null;
    const expBadge=expField
      ?`<span class="search-exp-badge" role="button" tabindex="-1" data-search-exp-preview="${escapeHTML(expField.canonicalPath)}" title="已收录进「✨ 灵动升级」· 点击或按 Shift+Enter 直达单行对比">✨ 灵动升级</span>`
      :'';
    const live=location.nativeConfig?null:readSearchLiveStatus(entry);
    const statusPill=live?`<span class="search-live-pill ${live.on?'is-on':'is-off'}">${escapeHTML(live.label)}</span>`:'';
    const inlineBtn=live&&live.inlineAction
      ?`<span class="search-inline-action" role="button" tabindex="-1" data-search-inline-toggle="${escapeHTML(live.inlineAction)}" title="Alt+Enter 直接切换（零后端副作用）">${escapeHTML(live.toggleLabel||'切换')}</span>`
      :'';
    const metaHtml=(expBadge||statusPill||inlineBtn)?`<span class="search-result-meta">${expBadge}${statusPill}${inlineBtn}</span>`:'';
    return `<button id="search-option-${index}" class="search-result" type="button" role="option" aria-selected="${selected}" data-search-result="${index}"><span class="search-result-icon" aria-hidden="true">${I(iconName)}</span><span class="search-result-body"><strong><span class="search-result-title">${highlightSearchText(entry.label,hlTerms)}</span>${tierBadge}${collapsedBadge}${reasonBadge}</strong><small class="search-result-path">${highlightSearchText(context,hlTerms)}</small>${helpPreview}</span>${metaHtml}<span class="search-result-arrow" aria-hidden="true">${I('chevron-right')}</span></button>`;
  }
  const [title,description,icon,,tab]=result.data;
  const pageTier=tiersApi?.classifyNavSection?.(tab);
  const pageTierBadge=tiersApi&&pageTier&&tiersApi.tierRank(pageTier)>tiersApi.tierRank(currentTier)
    ?tiersApi.renderTierBadge(pageTier,{penetrated:true,compact:true})
    :'';
  const collapsedBadge=isCollapsedBySimplePrivate(tab)?'<span class="search-collapsed-badge">精简视图已折叠</span>':'';
  return `<button id="search-option-${index}" class="search-result" type="button" role="option" aria-selected="${selected}" data-search-result="${index}"><span class="search-result-icon" aria-hidden="true">${I(icon)}</span><span class="search-result-body"><strong><span class="search-result-title">${highlightSearchText(title,hlTerms)}</span>${pageTierBadge}${collapsedBadge}${reasonBadge}</strong><small class="search-result-path">${highlightSearchText(`页面 › ${description}`,hlTerms)}</small></span><span class="search-result-arrow" aria-hidden="true">${I('chevron-right')}</span></button>`;
}
function renderSearch(){
  const query=normalizeSearchText($('#globalSearch')?.value||'').trim();
  const terms=searchTerms(query);
  const clearButton=$('[data-clear-search]');
  if(clearButton)clearButton.hidden=!query;
  const undoBtn=$('[data-search-inline-undo]');
  if(undoBtn)undoBtn.hidden=!lastInlinePreferenceUndo;
  const syncEl=$('[data-search-catalog-sync]');
  if(syncEl)syncEl.hidden=!(typeof searchCatalogPromise!=='undefined'&&Boolean(searchCatalogPromise)&&!window.CompanionSearchRegistry?.getCatalog?.());

  if(!terms.length){
    const pageMatches=rankedSearchResults('');
    const actionMatches=rankedSearchActions('');
    const recentMatches=resolveSearchRecentResults();
    const counts={all:pageMatches.length+actionMatches.length,settings:0,pages:pageMatches.length,actions:actionMatches.length};
    document.querySelectorAll?.('[data-search-filter]').forEach(button=>{
      const selected=button.dataset.searchFilter===searchScope;
      button.setAttribute('aria-pressed',String(selected));
      const count=button.querySelector?.('[data-search-filter-count]');
      if(count)count.textContent='';
    });
    const searchCount=$('#searchCount');
    if(searchScope==='settings'){
      visibleSearchResults=[];
      activeSearchResultIndex=-1;
      if(searchCount)searchCount.textContent='输入关键词查找配置项';
      const resultsEl=$('#searchResults');
      if(resultsEl)resultsEl.innerHTML=`<div class="search-empty"><p>输入设置名称、别名、拼音或字段键查找全站配置项。</p><div class="search-empty-suggestions">${['陪伴通用模型','备用模型','私聊接话判断','回复效率','Laya 控制中心','pbtymx'].map(s=>`<button type="button" class="search-suggestion-chip" data-search-suggestion="${s}">${s}</button>`).join('')}</div></div>`;
      updateSearchSelection();
      icons();
      return;
    }
    if(searchScope==='actions'){
      visibleSearchResults=actionMatches;
      activeSearchResultIndex=visibleSearchResults.length?0:-1;
      if(searchCount)searchCount.textContent=`${actionMatches.length} 项常用快捷操作`;
      const html=actionMatches.map((r,i)=>renderSearchRowMarkup(r,i,[],i===activeSearchResultIndex,{hideActionBadge:true})).join('');
      $('#searchResults').innerHTML=html;
      updateSearchSelection();
      icons();
      return;
    }
    if(searchScope==='pages'){
      visibleSearchResults=pageMatches.slice(0,SEARCH_RESULT_LIMIT);
      activeSearchResultIndex=visibleSearchResults.length?0:-1;
      if(searchCount)searchCount.textContent=`${pageMatches.length} 个页面入口`;
      const html=visibleSearchResults.map((r,i)=>renderSearchRowMarkup(r,i,[],i===activeSearchResultIndex)).join('')
        +(pageMatches.length>SEARCH_RESULT_LIMIT&&!searchExpandedAll?`<button type="button" class="search-expand-more" data-search-show-all>展开剩余 ${pageMatches.length-SEARCH_RESULT_LIMIT} 个页面</button>`:'');
      if(searchExpandedAll){
        visibleSearchResults=pageMatches;
        $('#searchResults').innerHTML=visibleSearchResults.map((r,i)=>renderSearchRowMarkup(r,i,[],i===activeSearchResultIndex)).join('');
      }else{
        $('#searchResults').innerHTML=html;
      }
      updateSearchSelection();
      icons();
      return;
    }
    /* Empty-state Command Palette home: Recent Opened + Quick Actions + All Pages */
    const sections=[];
    const ordered=[];
    const pushSection=(title,items,extraHeader='',rowOpts={})=>{
      if(!items.length)return;
      const startIdx=ordered.length;
      for(const it of items)ordered.push(it);
      const rows=items.map((it,offset)=>renderSearchRowMarkup(it,startIdx+offset,[],startIdx+offset===0,rowOpts)).join('');
      sections.push(`<div class="search-group"><div class="search-group-head"><span>${escapeHTML(title)}</span>${extraHeader}</div>${rows}</div>`);
    };
    if(recentMatches.length){
      pushSection('最近打开',recentMatches,'<button type="button" class="search-group-clear" data-search-clear-recent>清空</button>');
    }
    pushSection('常用快捷操作',actionMatches,'',{hideActionBadge:true});
    const displayedPages=searchExpandedAll?pageMatches:pageMatches.slice(0,Math.max(12,SEARCH_RESULT_LIMIT-ordered.length));
    pushSection('全部页面目录',displayedPages);
    visibleSearchResults=ordered;
    activeSearchResultIndex=visibleSearchResults.length?0:-1;
    if(searchCount)searchCount.textContent=`${counts.pages} 个页面 · ${counts.actions} 项快捷操作`;
    const expandBtn=!searchExpandedAll&&pageMatches.length>displayedPages.length
      ?`<button type="button" class="search-expand-more" data-search-show-all>展开全部页面（剩余 ${pageMatches.length-displayedPages.length} 项）</button>`:'';
    $('#searchResults').innerHTML=sections.join('')+expandBtn;
    updateSearchSelection();
    icons();
    return;
  }

  const baseMatches=rankedSearchResults(query);
  const actionMatches=rankedSearchActions(query);
  const allMatches=actionMatches.length
    ?[...baseMatches,...actionMatches].sort((left,right)=>right.score-left.score||(left.kind===right.kind?left.order-right.order:left.kind==='setting'?-1:1))
    :baseMatches;
  const counts={
    all:allMatches.length,
    settings:allMatches.filter(result=>result.kind==='setting').length,
    pages:allMatches.filter(result=>result.kind==='page').length,
    actions:actionMatches.length,
  };
  const matches=allMatches.filter(result=>searchScope==='all'
    ||(searchScope==='settings'?result.kind==='setting':searchScope==='pages'?result.kind==='page':result.kind==='action'));
  const cap=searchExpandedAll?matches.length:SEARCH_RESULT_LIMIT;
  visibleSearchResults=matches.slice(0,cap);
  activeSearchResultIndex=visibleSearchResults.length?0:-1;
  document.querySelectorAll?.('[data-search-filter]').forEach(button=>{
    const selected=button.dataset.searchFilter===searchScope;
    button.setAttribute('aria-pressed',String(selected));
    const count=button.querySelector?.('[data-search-filter-count]');
    if(count)count.textContent=terms.length?String(counts[button.dataset.searchFilter]||0):'';
  });
  const searchCount=$('#searchCount');
  if(searchCount)searchCount.textContent=!terms.length
    ?(searchScope==='settings'?'输入关键词查找配置项':`${matches.length} 个页面入口`)
    :matches.length>cap?`显示前 ${cap} 项，共 ${matches.length} 项`:`${matches.length} 项结果`;
  const resultMarkup=visibleSearchResults.map((result,index)=>renderSearchRowMarkup(result,index,terms,index===activeSearchResultIndex,{hideActionBadge:searchScope==='actions'})).join('');
  const expandMore=matches.length>cap
    ?`<button type="button" class="search-expand-more" data-search-show-all>展开剩余 ${matches.length-cap} 项结果</button>`
    :'';
  const emptyMessage=searchScope==='settings'&&!terms.length
    ?'输入设置名称、别名、拼音或字段键查找全站配置项。'
    :terms.length?'没有找到匹配内容，试试更短的关键词、大白话、拼音首字母或常用别名。':'没有可显示的页面入口。';
  const suggestions=terms.length
    ?`<div class="search-empty-suggestions">${['陪伴通用模型','备用模型','私聊接话判断','回复效率','为什么不回消息','pbtymx'].map(s=>`<button type="button" class="search-suggestion-chip" data-search-suggestion="${s}">${s}</button>`).join('')}</div>`
    :'';
  $('#searchResults').innerHTML=resultMarkup?(resultMarkup+expandMore):`<div class="search-empty"><p>${escapeHTML(emptyMessage)}</p>${suggestions}</div>`;
  updateSearchSelection();
  icons();
}
const tokenTaskSettings={
  'conversation.reply':{next:'manage',tab:'identity-people',identitySettings:'private-access',identityField:'dialogue_default'},
  'conversation.group.review':{next:'manage',tab:'decision',decisionView:'group',
    workbench:{root:'#groupInterjectionConfigWorkspace',field:'enable_group_interjection'}},
  'proactive.plan':{next:'manage',tab:'contact',contactView:'sources'},
  'proactive.compose':{next:'manage',tab:'contact',contactView:'purposes'},
  'proactive.judge':{next:'manage',tab:'contact',contactView:'gates'},
  'memory.reflect':{next:'manage',tab:'memory',memorySection:'reflection',memoryField:'reflection_enabled'},
  'memory.reflection':{next:'manage',tab:'memory',memorySection:'reflection',memoryField:'reflection_enabled'},
  'role.state.maintain':{next:'life',tab:'state',anchor:'#roleStateWorkspace'},
  'role.state.maintenance':{next:'life',tab:'state',anchor:'#roleStateWorkspace'},
  'calendar.plan':{next:'life',tab:'state',anchor:'#roleStateWorkspace'},
  'role.calendar.plan':{next:'life',tab:'state',anchor:'#roleStateWorkspace'},
  'role.reading.consume':{next:'life',tab:'diary',subtab:'reading',workbench:{root:'#lifeConfigWorkspace',section:'routine',field:'reading_enabled'}},
  'role.journal.diary':{next:'life',tab:'diary',subtab:'archive',workbench:{root:'#lifeConfigWorkspace',section:'routine',field:'diary_enabled'}},
  'role.journal.dream':{next:'life',tab:'diary',subtab:'sleep',workbench:{root:'#lifeConfigWorkspace',section:'sleep',field:'sleep_enabled'}},
  'role.journal.derive':{next:'life',tab:'diary',subtab:'archive',workbench:{root:'#lifeConfigWorkspace',section:'routine',field:'derive_enabled'}},
  'role.journal.select':{next:'life',tab:'diary',subtab:'archive',workbench:{root:'#lifeConfigWorkspace',section:'routine',field:'diary_enabled'}},
  'role.growth.progress':{next:'manage',tab:'learning',subtab:'chain'},
  'role.self_review':{next:'manage',tab:'learning',subtab:'reflection'},
  'role.expression.learn':{next:'manage',tab:'learning',subtab:'expression'},
  'role.expression.review':{next:'manage',tab:'learning',subtab:'expression'},
  'role.expression.contact_review':{next:'manage',tab:'learning',subtab:'expression'},
  'content.authoring.draft':{next:'manage',tab:'output',outputTab:'creation',workbench:{root:'#contentAuthoringWorkspace',section:'availability',field:'enabled'}},
  'image.prompt_authoring':{next:'manage',tab:'output',outputTab:'visual',anchor:'#imageControlWorkspace'},
  'conversation.context_image_caption':{next:'manage',tab:'understanding',understandingTab:'image',anchor:'#contextImageWorkspace'},
  'conversation.image_narration':{next:'manage',tab:'understanding',understandingTab:'image',anchor:'#contextImageWorkspace'},
  'conversation.video_narration':{next:'manage',tab:'understanding',understandingTab:'video',anchor:'#contextImageWorkspace'},
  'conversation.image_review':{next:'manage',tab:'output',outputTab:'visual',anchor:'#imageControlWorkspace'},
  image_review:{next:'manage',tab:'output',outputTab:'visual',anchor:'#imageControlWorkspace'},
  'screen.interpretation':{next:'manage',tab:'perception',perceptionTab:'config-screen:perception-detail-device-access',workbench:{root:'#screenConfigWorkspace',field:'interpretation_enabled'}},
  'screen.peek':{next:'manage',tab:'perception',perceptionTab:'config-screen:perception-detail-device-access',workbench:{root:'#screenConfigWorkspace',field:'interpretation_enabled'}},
};
function tokenTaskSettingsFor(kind){return tokenTaskSettings[kind]||{next:'manage',tab:'models'};}
function expandAncestorDetails(node){
  if(!node)return false;
  let expanded=false;
  const visited=new Set();
  const openOne=details=>{
    if(!details||visited.has(details))return;
    visited.add(details);
    const wasOpen=Boolean(details.open);
    const groupId=details.dataset?.wbGroup||details.getAttribute?.('data-wb-group')||'';
    const layaGroupId=details.dataset?.layaCollapsible||details.getAttribute?.('data-laya-collapsible')||'';
    if(layaGroupId||groupId.startsWith('laya_')){
      window.CompanionLayaControlCenter?.openCollapsibleGroup?.(layaGroupId||groupId);
    }
    if(groupId){
      window.CompanionWorkbench?.openCollapsibleGroup?.(groupId,details);
      if(details.closest?.('#replyWorkspace, #decisionReplyWorkspace, #contextImageWorkspace')){
        window.CompanionReplyPage?.openCollapsibleGroup?.(groupId);
      }
    }
    const collapsibleId=details.dataset?.collapsibleId||details.getAttribute?.('data-collapsible-id')||'';
    if(collapsibleId){
      window.CompanionCollapsibleState?.setOpen?.(collapsibleId,true);
    }
    if(!details.open)details.open=true;
    if(!wasOpen&&details.open)expanded=true;
  };
  if(node.tagName==='DETAILS')openOne(node);
  const nearest=node.closest?.('details');
  if(nearest)openOne(nearest);
  for(let parent=node.parentElement;parent;parent=parent.parentElement){
    if(parent.tagName==='DETAILS')openOne(parent);
  }
  return expanded;
}
function stickyHeaderClearance(){
  let clearance=0;
  try{
    const docEl=document.documentElement;
    if(docEl&&typeof window.getComputedStyle==='function'){
      const cs=window.getComputedStyle(docEl);
      const padTop=parseFloat(cs.getPropertyValue('--shell-scroll-pad-top'));
      const stickyTop=parseFloat(cs.getPropertyValue('--shell-sticky-top'));
      if(Number.isFinite(padTop)&&padTop>0)clearance=Math.max(clearance,padTop);
      else if(Number.isFinite(stickyTop)&&stickyTop>0)clearance=Math.max(clearance,stickyTop+16);
    }
    const rail=document.querySelector?.('#homeShell > .rail');
    const railRect=rail?.getBoundingClientRect?.();
    if(railRect&&railRect.height>0&&railRect.width>railRect.height&&railRect.top<=4){
      clearance=Math.max(clearance,Math.ceil(railRect.bottom)+12);
    }
  }catch(_){}
  return clearance;
}
const SEARCH_ANCHOR_DURATION_MS=1800;
const SEARCH_ANCHOR_CHECKPOINTS_MS=[180,450,900,1500];
const SEARCH_ANCHOR_NAV_KEYS=new Set(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','PageUp','PageDown','Space',' ','Home','End']);
const searchHighlightTimers=new WeakMap();
let activeSearchAnchorToken=0;
let activeSearchAnchorCleanup=null;
function cancelActiveSearchScrollAnchor(){
  activeSearchAnchorToken+=1;
  if(typeof activeSearchAnchorCleanup==='function'){
    const cleanup=activeSearchAnchorCleanup;
    activeSearchAnchorCleanup=null;
    cleanup();
  }
}
function resolveSearchHighlightTarget(element){
  if(!element)return null;
  return element.closest?.('.wb-field, .wb-row, .host-options-row, .self-relationship-field, .self-contact-switch, .self-affect-settings, .soul-slider-card, .soul-subbox, .soul-lock-toggle, .ap-switch-row, .maint-efficiency-panel, .perception-field, .native-perception-field, .ct-src-row, .ct-field, .ct-quota, .ct-purpose, .state-field, .state-edit-field, .setup-model-field, .setup-model-default-editor, .model-fncard, .model-rrow, .native-extension-field, .all-feature-row, label')||element;
}
function applySearchHighlight(element){
  if(!element)return;
  const target=resolveSearchHighlightTarget(element);
  if(!target?.classList)return;
  const prevTimer=searchHighlightTimers.get(target);
  if(prevTimer)clearTimeout(prevTimer);
  target.classList.remove('is-search-target');
  void target.offsetWidth;
  target.classList.add('is-search-target');
  const timer=setTimeout(()=>{
    if(searchHighlightTimers.get(target)===timer)searchHighlightTimers.delete(target);
    target.classList?.remove?.('is-search-target');
  },2400);
  timer?.unref?.();
  searchHighlightTimers.set(target,timer);
}
function settleAndScrollTarget(element,{
  reduced=false,
  hadDetailsExpanded=false,
  resolveElement=null,
  highlight=false,
  observeRoot=null,
  anchorDurationMs=SEARCH_ANCHOR_DURATION_MS,
  checkpointsMs=SEARCH_ANCHOR_CHECKPOINTS_MS,
}={}){
  if(!element)return null;
  cancelActiveSearchScrollAnchor();
  const jumpToken=activeSearchAnchorToken;
  const startNav=navigationIntent;
  const startJump=tokenTaskSettingsJump;
  const behavior=reduced?'instant':'smooth';
  let currentEl=element;
  let active=true;
  let rafScheduled=false;
  let reanchoring=false;
  let resizeObserver=null;
  let mutationObserver=null;
  const timers=[];

  const cleanup=()=>{
    if(!active)return;
    active=false;
    while(timers.length){
      clearTimeout(timers.pop());
    }
    if(resizeObserver){
      try{resizeObserver.disconnect();}catch(_){}
      resizeObserver=null;
    }
    if(mutationObserver){
      try{mutationObserver.disconnect();}catch(_){}
      mutationObserver=null;
    }
    if(typeof window.removeEventListener==='function'){
      window.removeEventListener('wheel',onUserScrollIntent,true);
      window.removeEventListener('touchstart',onUserScrollIntent,true);
      window.removeEventListener('pointerdown',onUserScrollIntent,true);
      window.removeEventListener('keydown',onUserKeyIntent,true);
    }
    if(activeSearchAnchorCleanup===cleanup){
      activeSearchAnchorCleanup=null;
    }
  };
  const onUserScrollIntent=()=>cleanup();
  const onUserKeyIntent=ev=>{
    if(SEARCH_ANCHOR_NAV_KEYS.has(ev?.code)||SEARCH_ANCHOR_NAV_KEYS.has(ev?.key)){
      cleanup();
    }
  };
  activeSearchAnchorCleanup=cleanup;

  const isStale=()=>!active||jumpToken!==activeSearchAnchorToken||navigationIntent!==startNav||tokenTaskSettingsJump!==startJump;

  const resolveLiveTarget=({initialVerify=false}={})=>{
    let replaced=false;
    const disconnected=!currentEl||currentEl.isConnected===false;
    if(typeof resolveElement==='function'&&(disconnected||!initialVerify)){
      let queried=null;
      try{queried=resolveElement();}catch(_){queried=null;}
      if(queried&&queried.isConnected!==false&&(disconnected||queried!==currentEl)){
        currentEl=queried;
        replaced=true;
      }else if(disconnected){
        return {el:null,replaced:false};
      }
    }else if(disconnected){
      return {el:null,replaced:false};
    }
    if(!currentEl||currentEl.isConnected===false)return {el:null,replaced:false};
    if(replaced){
      expandAncestorDetails(currentEl);
    }
    if(highlight){
      const highlightHost=resolveSearchHighlightTarget(currentEl);
      if(replaced||(typeof highlightHost?.classList?.contains==='function'&&!highlightHost.classList.contains('is-search-target'))){
        applySearchHighlight(currentEl);
      }
    }
    return {el:currentEl,replaced};
  };

  const reanchorElement=(el,{initialVerify=false}={})=>{
    if(!el||el.isConnected===false)return;
    const rect=el.getBoundingClientRect?.();
    const stickyBottom=stickyHeaderClearance();
    const vh=Number(window.innerHeight)||0;
    if(!rect||!(rect.height>0))return;
    if(initialVerify){
      if(stickyBottom>0&&rect.top<stickyBottom){
        if(typeof window.scrollBy==='function'){
          window.scrollBy({top:rect.top-stickyBottom,behavior});
        }else{
          el.scrollIntoView?.({behavior,block:'center'});
        }
        return;
      }
      if(hadDetailsExpanded&&vh>0&&(rect.top<0||rect.bottom>vh)){
        el.scrollIntoView?.({behavior,block:'center'});
      }
      return;
    }
    const topThreshold=stickyBottom>0?stickyBottom+8:8;
    const bottomThreshold=vh>0?vh-16:0;
    const driftedAbove=rect.top<topThreshold;
    const driftedBelow=vh>0&&rect.bottom>bottomThreshold;
    if(!driftedAbove&&!driftedBelow)return;
    el.scrollIntoView?.({block:'center',behavior:'instant'});
    const settledRect=el.getBoundingClientRect?.();
    const clampTop=stickyBottom>0?stickyBottom+12:0;
    if(clampTop>0&&settledRect&&settledRect.height>0&&settledRect.top<clampTop){
      if(typeof window.scrollBy==='function'){
        window.scrollBy({top:settledRect.top-clampTop,behavior:'instant'});
      }
    }
  };

  const checkAndReanchor=({initialVerify=false}={})=>{
    if(isStale()){
      cleanup();
      return;
    }
    if(reanchoring)return;
    reanchoring=true;
    try{
      const {el}=resolveLiveTarget({initialVerify});
      if(el)reanchorElement(el,{initialVerify});
    }finally{
      reanchoring=false;
    }
  };

  const scheduleReanchor=()=>{
    if(isStale()||rafScheduled)return;
    if(typeof requestAnimationFrame==='function'){
      rafScheduled=true;
      requestAnimationFrame(()=>{
        rafScheduled=false;
        checkAndReanchor({initialVerify:false});
      });
    }else{
      checkAndReanchor({initialVerify:false});
    }
  };

  currentEl.scrollIntoView?.({behavior,block:'center'});
  if(typeof requestAnimationFrame==='function'){
    requestAnimationFrame(()=>{
      if(isStale())return;
      requestAnimationFrame(()=>checkAndReanchor({initialVerify:true}));
    });
  }else{
    checkAndReanchor({initialVerify:true});
  }

  if(typeof window.addEventListener==='function'){
    window.addEventListener('wheel',onUserScrollIntent,{capture:true,passive:true});
    window.addEventListener('touchstart',onUserScrollIntent,{capture:true,passive:true});
    window.addEventListener('pointerdown',onUserScrollIntent,{capture:true,passive:true});
    window.addEventListener('keydown',onUserKeyIntent,{capture:true,passive:true});
  }

  if(typeof ResizeObserver==='function'){
    const resizeTargets=[];
    const addResizeTarget=node=>{
      if(node&&typeof node==='object'&&!resizeTargets.includes(node))resizeTargets.push(node);
    };
    addResizeTarget(document.querySelector?.('#shellPanel'));
    addResizeTarget(observeRoot);
    addResizeTarget(document.body);
    addResizeTarget(document.documentElement);
    if(resizeTargets.length){
      try{
        resizeObserver=new ResizeObserver(()=>scheduleReanchor());
        for(const node of resizeTargets){
          try{resizeObserver.observe(node);}catch(_){}
        }
      }catch(_){
        resizeObserver=null;
      }
    }
  }

  if(typeof MutationObserver==='function'&&typeof resolveElement==='function'){
    const mutationTarget=observeRoot||document.querySelector?.('#shellPanel')||document.body;
    if(mutationTarget&&typeof mutationTarget==='object'){
      try{
        mutationObserver=new MutationObserver(()=>{
          if(isStale()){cleanup();return;}
          if(!currentEl||currentEl.isConnected===false){
            scheduleReanchor();
          }else if(highlight){
            const highlightHost=resolveSearchHighlightTarget(currentEl);
            if(typeof highlightHost?.classList?.contains==='function'&&!highlightHost.classList.contains('is-search-target')){
              scheduleReanchor();
            }
          }
        });
        mutationObserver.observe(mutationTarget,{childList:true,subtree:true});
      }catch(_){
        mutationObserver=null;
      }
    }
  }

  if(Array.isArray(checkpointsMs)){
    for(const delay of checkpointsMs){
      const ms=Number(delay);
      if(!Number.isFinite(ms)||ms<=0||ms>=anchorDurationMs)continue;
      const timer=setTimeout(()=>checkAndReanchor({initialVerify:false}),ms);
      timer?.unref?.();
      timers.push(timer);
    }
  }
  const endMs=Number(anchorDurationMs);
  if(Number.isFinite(endMs)&&endMs>0){
    const endTimer=setTimeout(cleanup,endMs);
    endTimer?.unref?.();
    timers.push(endTimer);
  }
  return cleanup;
}
window.CompanionSearchScrollSettle=settleAndScrollTarget;
window.CompanionSearchScrollAnchorCancel=cancelActiveSearchScrollAnchor;
window.CompanionSearchHighlight=applySearchHighlight;
window.CompanionSettingJump=entry=>openSearchSetting({entry});
function showSimplePrivateSearchBanner(tab){
  if(!isCollapsedBySimplePrivate(tab))return false;
  const host=$('#shellPanel');
  if(!host||typeof document==='undefined'||typeof host.querySelector!=='function')return false;
  host.querySelector('[data-search-simple-private-banner]')?.remove?.();
  const label=SEARCH_PAGE_LABELS[tab]||(typeof manageTabs!=='undefined'&&manageTabs.find(([t])=>t===tab)?.[2])||tab;
  const markup=`<aside class="search-simple-private-banner" data-search-simple-private-banner role="status" aria-live="polite">
    <div class="search-simple-private-copy"><strong>当前为精简私聊视图</strong><span>「${escapeHTML(label)}」分区平时已收起，你的全部已保存配置均完整保留。</span></div>
    <div class="search-simple-private-actions">
      <button type="button" class="button small primary" data-search-switch-full-view>切回完整视图</button>
      <button type="button" class="icon-button" data-search-dismiss-banner aria-label="关闭提示">${I('x')}</button>
    </div>
  </aside>`;
  const body=host.querySelector(':scope > .shell-panel-body')||host.querySelector('.shell-panel-body')||host.querySelector('.role-context')||host.querySelector('.shell-panel-head');
  if(body&&body.classList?.contains?.('shell-panel-body'))body.insertAdjacentHTML('afterbegin',markup);
  else if(body)body.insertAdjacentHTML('afterend',markup);
  else host.insertAdjacentHTML('afterbegin',markup);
  icons(host.querySelector('[data-search-simple-private-banner]')||host);
  return true;
}
function clearSimplePrivateSearchBanner(){
  document.querySelector?.('[data-search-simple-private-banner]')?.remove?.();
  document.querySelector?.('[data-search-rail-hidden-banner]')?.remove?.();
}
function showRailHiddenSearchBanner(tab){
  if(!tab||!Array.isArray(railHidden)||!railHidden.includes(tab)||isCollapsedBySimplePrivate(tab))return false;
  const host=$('#shellPanel');
  if(!host||typeof document==='undefined'||typeof host.querySelector!=='function')return false;
  host.querySelector('[data-search-rail-hidden-banner]')?.remove?.();
  const label=SEARCH_PAGE_LABELS[tab]||(typeof manageTabs!=='undefined'&&manageTabs.find(([t])=>t===tab)?.[2])||tab;
  const markup=`<aside class="search-simple-private-banner" data-search-rail-hidden-banner role="status" aria-live="polite">
    <div class="search-simple-private-copy"><strong>此页面已在左栏隐藏</strong><span>已通过搜索直接打开「${escapeHTML(label)}」，可正常修改设置或前往「外观与设置 → 左栏导航」恢复显示。</span></div>
    <div class="search-simple-private-actions">
      <button type="button" class="button small" data-go="manage" data-manage="appearance">管理左栏显示</button>
      <button type="button" class="icon-button" data-search-dismiss-banner aria-label="关闭提示">${I('x')}</button>
    </div>
  </aside>`;
  const body=host.querySelector(':scope > .shell-panel-body')||host.querySelector('.shell-panel-body')||host.querySelector('.role-context')||host.querySelector('.shell-panel-head');
  if(body&&body.classList?.contains?.('shell-panel-body'))body.insertAdjacentHTML('afterbegin',markup);
  else if(body)body.insertAdjacentHTML('afterend',markup);
  else host.insertAdjacentHTML('afterbegin',markup);
  icons(host.querySelector('[data-search-rail-hidden-banner]')||host);
  return true;
}
function lookupFieldDependency(fieldName,preferredGroup=''){
  if(!fieldName)return null;
  if(preferredGroup==='conversation.presentation'){
    return window.CompanionReplyPage?.dependencyOf?.(fieldName)
      ||window.CompanionConfigEditors?.dependencyOf?.(fieldName,preferredGroup)||null;
  }
  return window.CompanionConfigEditors?.dependencyOf?.(fieldName,preferredGroup)
    ||window.CompanionReplyPage?.dependencyOf?.(fieldName)||null;
}
function collectDependencyChain(fieldName,preferredGroup='',maxDepth=5){
  if(!fieldName)return [];
  const chain=[];
  const visited=new Set([String(fieldName)]);
  const queue=[{field:String(fieldName),group:String(preferredGroup||''),depth:0}];
  while(queue.length){
    const current=queue.shift();
    if(current.depth>=maxDepth)continue;
    const dep=lookupFieldDependency(current.field,current.group);
    if(!dep||!Array.isArray(dep.conditions)||!dep.conditions.length)continue;
    for(const cond of dep.conditions){
      const parentField=String(cond?.field||'');
      if(!parentField||visited.has(parentField))continue;
      visited.add(parentField);
      const parentGroup=String(cond.group||dep.group||current.group||'');
      const parentSection=String(
        cond.section
        ||(parentGroup==='conversation.presentation'
          ?window.CompanionReplyPage?.sectionOfField?.(parentField)
          :window.CompanionConfigEditors?.sectionOfField?.(parentGroup,parentField))
        ||''
      );
      chain.push({
        field:parentField,
        group:parentGroup,
        section:parentSection,
        label:cond.label||parentField,
        expected:cond.expected,
        expectedLabel:cond.expectedLabel||'',
        depth:current.depth+1,
      });
      queue.push({field:parentField,group:parentGroup,depth:current.depth+1});
    }
  }
  return chain;
}
function isConditionSatisfiedInDom(control,expected){
  if(!control)return false;
  if(control.type==='checkbox')return Boolean(control.checked)===Boolean(expected);
  if(typeof control.value==='string')return control.value===String(expected);
  return false;
}
function isFieldOwnRowHidden(control){
  const row=control?.closest?.('[data-wb-row], .wb-field');
  if(!row)return Boolean(control?.closest?.('[hidden]'));
  if(row.hidden||row.hasAttribute?.('hidden'))return true;
  let parent=row.parentElement;
  while(parent){
    if(parent.hidden||parent.hasAttribute?.('hidden')){
      if(parent.dataset?.wbSectionPanel||parent.hasAttribute?.('data-wb-section-panel'))return false;
      return true;
    }
    parent=parent.parentElement;
  }
  return false;
}
function resolveHiddenFieldDependency(element,scopeHost,explicitField='',preferredGroup=''){
  const fieldName=explicitField||element?.dataset?.wbField||element?.getAttribute?.('name')||'';
  if(!fieldName||(typeof window.CompanionReplyPage?.dependencyOf!=='function'&&typeof window.CompanionConfigEditors?.dependencyOf!=='function'))return null;
  const root=scopeHost||element?.closest?.('[data-config-host], #replyWorkspace, #decisionReplyWorkspace, #contextImageWorkspace, #shellPanel')||document;
  let cursor=fieldName;
  let cursorGroup=preferredGroup||'';
  let targetLabel='';
  let lastBlocker=null;
  const visited=new Set();
  for(let depth=0;depth<5;depth+=1){
    if(visited.has(cursor))break;
    visited.add(cursor);
    const dep=lookupFieldDependency(cursor,cursorGroup);
    if(!dep||!Array.isArray(dep.conditions)||!dep.conditions.length)break;
    if(!targetLabel)targetLabel=dep.label||fieldName;
    let foundUnsatisfiedVisible=null;
    let foundAnyVisible=null;
    let foundSwitchableTab=null;
    let hiddenParent=null;
    for(const cond of dep.conditions){
      const parentEl=matchSearchField(root,cond.field,'data-wb-field');
      if(parentEl&&!parentEl.closest?.('[hidden]')){
        if(!isConditionSatisfiedInDom(parentEl,cond.expected)&&!foundUnsatisfiedVisible){
          foundUnsatisfiedVisible={cond,parentEl};
        }
        if(!foundAnyVisible)foundAnyVisible={cond,parentEl};
        continue;
      }
      if(parentEl&&!isFieldOwnRowHidden(parentEl)){
        const panel=parentEl.closest?.('[data-wb-section-panel]');
        const panelId=panel?.dataset?.wbSectionPanel||panel?.getAttribute?.('data-wb-section-panel')||'';
        if(panelId&&!foundSwitchableTab&&!isConditionSatisfiedInDom(parentEl,cond.expected)){
          foundSwitchableTab={cond,parentEl,panelId};
          continue;
        }
      }
      if(!hiddenParent)hiddenParent={cond,parentEl,group:cond.group||dep.group||cursorGroup};
    }
    const chosen=foundUnsatisfiedVisible||foundSwitchableTab||foundAnyVisible;
    if(chosen){
      const {cond,parentEl,panelId}=chosen;
      if(panelId){
        const sectionTab=[...(root.querySelectorAll?.('[data-wb-section]')||[])].find(t=>t.dataset?.wbSection===panelId);
        if(sectionTab&&sectionTab.getAttribute?.('aria-selected')!=='true')sectionTab.click?.();
      }
      const hint=cond.expected===true
        ?`「${targetLabel}」当前已折叠；请先开启「${cond.label}」后再编辑（不会自动改写你的配置）。`
        :`「${targetLabel}」当前已折叠；请先将「${cond.label}」设为「${cond.expectedLabel}」后再编辑（不会自动改写你的配置）。`;
      return {parentEl,hint,condition:cond,targetLabel};
    }
    if(hiddenParent){
      lastBlocker={cond:hiddenParent.cond,targetLabel};
      cursor=hiddenParent.cond.field;
      cursorGroup=hiddenParent.group||cursorGroup;
    }else break;
  }
  if(lastBlocker){
    const {cond}=lastBlocker;
    const hint=cond.expected===true
      ?`「${targetLabel}」当前已折叠；请先开启「${cond.label}」后再编辑（不会自动改写你的配置）。`
      :`「${targetLabel}」当前已折叠；请先将「${cond.label}」设为「${cond.expectedLabel}」后再编辑（不会自动改写你的配置）。`;
    return {parentEl:null,hint,condition:cond,targetLabel};
  }
  return null;
}
const CompanionSearchPenetrator={
  isCollapsedBySimplePrivate,
  showSimplePrivateBanner:showSimplePrivateSearchBanner,
  clearSimplePrivateBanner:clearSimplePrivateSearchBanner,
  collectDependencyChain,
  revealPage(tab){
    const tiersApi=window.CompanionConfigTiers;
    if(tiersApi&&tiersApi.getTier()!=='expert'&&tab){
      const targetTier=tiersApi.classifyNavSection?.(tab)||tiersApi.classifyField?.({navTab:tab});
      if(targetTier&&tiersApi.tierRank(targetTier)>tiersApi.tierRank(tiersApi.getTier())){
        tiersApi.penetrate({tab});
      }
    }
    return {collapsedBySimplePrivate:isCollapsedBySimplePrivate(tab)};
  },
  revealSetting(entry,location){
    const tiersApi=window.CompanionConfigTiers;
    const targetField=location?.targetField||entry?.field||'';
    const dependencyChain=targetField?collectDependencyChain(targetField,entry?.group||'',5):[];
    let penetratedCount=0;
    if(tiersApi&&tiersApi.getTier()!=='expert'&&entry&&location){
      const currentRank=tiersApi.tierRank(tiersApi.getTier());
      const targets=[];
      const targetTier=tiersApi.classifyField({
        group:entry.group,
        section:entry.section,
        field:targetField,
        navTab:location.tab,
      });
      if(tiersApi.tierRank(targetTier)>currentRank){
        targets.push({
          group:entry.group,
          section:location.focusSection!==undefined?location.focusSection:entry.section,
          field:targetField,
          tab:location.tab,
        });
      }
      for(const parent of dependencyChain){
        const parentLoc=resolveSettingTarget({group:parent.group,section:parent.section,field:parent.field})||location;
        const parentTier=tiersApi.classifyField({
          group:parent.group,
          section:parent.section,
          field:parent.field,
          navTab:parentLoc?.tab||location.tab,
        });
        if(tiersApi.tierRank(parentTier)>currentRank){
          targets.push({
            group:parent.group,
            section:parent.section,
            field:parent.field,
            tab:parentLoc?.tab||location.tab,
          });
        }
      }
      penetratedCount=targets.length;
      if(targets.length){
        if(typeof tiersApi.penetrateMany==='function')tiersApi.penetrateMany(targets);
        else targets.forEach(t=>tiersApi.penetrate(t));
      }
    }
    return {collapsedBySimplePrivate:isCollapsedBySimplePrivate(location?.tab||''),penetratedCount,dependencyChain};
  },
  revealElement(element,{scopeHost=null,fieldName='',preferredGroup='',highlight=false}={}){
    if(!element)return {revealed:false,redirectedToParent:false};
    expandAncestorDetails(element);
    if(element.closest?.('[hidden]')){
      const resolved=resolveHiddenFieldDependency(element,scopeHost,fieldName,preferredGroup);
      if(resolved){
        if(resolved.parentEl){
          focusTokenTaskElement(resolved.parentEl,{highlight,skipHiddenCheck:true});
        }
        if(resolved.hint&&typeof toast==='function')toast(resolved.hint);
        return {revealed:true,redirectedToParent:true,parentElement:resolved.parentEl,hint:resolved.hint};
      }
    }
    return {revealed:false,redirectedToParent:false};
  },
};
window.CompanionSearchPenetrator=CompanionSearchPenetrator;
function focusTokenTaskElement(element,{highlight=false,scopeHost=null,fieldName='',preferredGroup='',skipHiddenCheck=false,resolveElement=null}={}){
  if(!element)return false;
  const hadDetailsExpanded=expandAncestorDetails(element);
  if(!skipHiddenCheck&&element.closest?.('[hidden]')){
    const redirected=CompanionSearchPenetrator.revealElement(element,{scopeHost,fieldName,preferredGroup,highlight});
    if(redirected.redirectedToParent)return true;
  }
  const reduced=Boolean(state.reduceMotion||document.body?.classList?.contains('reduce-motion')
    ||window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
    ||['low','off'].includes(document.documentElement?.dataset?.motion));
  const fallbackResolver=typeof resolveElement==='function'
    ?resolveElement
    :(fieldName?()=>matchSearchField(scopeHost||document,fieldName):null);
  if(highlight)applySearchHighlight(element);
  settleAndScrollTarget(element,{
    reduced,
    hadDetailsExpanded,
    resolveElement:fallbackResolver,
    highlight:Boolean(highlight),
    observeRoot:scopeHost,
  });
  if(element.matches?.('button,input,select,textarea,a'))element.focus?.({preventScroll:true});
  else if(typeof element.focus==='function'){
    if(!element.hasAttribute?.('tabindex'))element.tabIndex=-1;
    element.focus({preventScroll:true});
  }
  return true;
}
const SEARCH_EXTENDED_FIELD_SELECTOR='[data-search-key],[data-global-default-field],[data-im-retention-field],[data-access],[data-self-relationship-field],[data-self-contact-field],[data-self-affect-field],[data-soul-slider],[data-native-field],[data-perception-field],[data-field],[data-state-field],[data-guard-field],[data-balance-field],[data-hw-perception-field],[data-output-native-field],[data-output-scene-field],[data-native-wake-field],[data-qw-field],[data-qw-aw-field],[data-tuning-field],[data-model-field],[data-tts-field],[data-img-config-field],[data-laya-field],[data-laya-decision],[data-calendar-field],[data-profile-field]';
const SEARCH_EXTENDED_FIELD_DATA_KEYS=['searchKey','globalDefaultField','imRetentionField','access','selfRelationshipField','selfContactField','selfAffectField','soulSlider','nativeField','perceptionField','field','stateField','guardField','balanceField','hwPerceptionField','outputNativeField','outputSceneField','nativeWakeField','qwField','qwAwField','tuningField','modelField','ttsField','imgConfigField','layaField','layaDecision','calendarField','profileField'];
function matchSearchField(host,fieldName,fieldAttr=''){
  if(!host||!fieldName)return null;
  const safe=globalThis.CSS?.escape?.(fieldName)||String(fieldName).replace(/["\\]/g,'\\$&');
  if(fieldAttr&&typeof host.querySelector==='function'){
    const direct=host.querySelector(`[${fieldAttr}="${safe}"]`);
    if(direct)return direct;
  }
  const wbFields=[...(host.querySelectorAll?.('[data-wb-field]')||[])];
  const wbMatch=wbFields.find(item=>item?.dataset?.wbField===fieldName);
  if(wbMatch)return wbMatch;
  const candidates=[...(host.querySelectorAll?.(SEARCH_EXTENDED_FIELD_SELECTOR)||[])];
  return candidates.find(item=>SEARCH_EXTENDED_FIELD_DATA_KEYS.some(key=>item?.dataset?.[key]===fieldName))||null;
}
function ensureWeatherAuthPanelVisible(host,weatherAuthMode){
  if(!host||!weatherAuthMode||typeof host.querySelector!=='function')return;
  const radio=host.querySelector(`input[name="auth_mode"][value="${weatherAuthMode}"]`);
  if(radio&&!radio.checked){
    radio.checked=true;
    radio.click?.();
    if(typeof Event==='function')radio.dispatchEvent?.(new Event('change',{bubbles:true}));
  }
}
function splitCssSelectorList(selector){
  const src=String(selector||'');
  const parts=[];
  let buf='';
  let quote='';
  let bracketDepth=0;
  let parenDepth=0;
  let escaped=false;
  for(let i=0;i<src.length;i+=1){
    const ch=src[i];
    if(escaped){buf+=ch;escaped=false;continue;}
    if(ch==='\\'){buf+=ch;escaped=true;continue;}
    if(quote){
      buf+=ch;
      if(ch===quote)quote='';
      continue;
    }
    if(ch==='"'||ch==="'"){quote=ch;buf+=ch;continue;}
    if(ch==='['){bracketDepth+=1;buf+=ch;continue;}
    if(ch===']'){bracketDepth=Math.max(0,bracketDepth-1);buf+=ch;continue;}
    if(ch==='('){parenDepth+=1;buf+=ch;continue;}
    if(ch===')'){parenDepth=Math.max(0,parenDepth-1);buf+=ch;continue;}
    if(ch===','&&bracketDepth===0&&parenDepth===0){
      const trimmed=buf.trim();
      if(trimmed)parts.push(trimmed);
      buf='';
      continue;
    }
    buf+=ch;
  }
  const tail=buf.trim();
  if(tail)parts.push(tail);
  return parts;
}
function queryPrioritySelector(scopeHost,selector,{allowFallback=false}={}){
  if(!scopeHost||typeof scopeHost.querySelector!=='function')return null;
  const parts=splitCssSelectorList(selector);
  if(!parts.length)return null;
  const limit=parts.length>1&&!allowFallback?1:parts.length;
  for(let i=0;i<limit;i+=1){
    let found=null;
    try{found=scopeHost.querySelector(parts[i]);}catch(_){found=null;}
    if(found)return found;
  }
  if(parts.length===1||allowFallback){
    for(let i=0;i<parts.length;i+=1){
      try{if(scopeHost.matches?.(parts[i]))return scopeHost;}catch(_){}
    }
  }
  return null;
}
function waitAndFocusTarget(spec,jump,attempt=0){
  if(jump!==tokenTaskSettingsJump||!spec)return;
  if(spec.navigationTicket!==undefined&&spec.navigationTicket!==navigationIntent)return;
  const maxAttempts=spec.maxAttempts||50;
  const host=spec.root?document.querySelector(spec.root):null;
  if(!host){
    const shouldRetryHost=spec.root&&spec.waitForHost!==false&&(Boolean(document.body)||spec.waitForHost===true);
    if(shouldRetryHost&&attempt<(spec.hostAttempts??25)){
      const timer=setTimeout(()=>waitAndFocusTarget(spec,jump,attempt+1),80);
      timer?.unref?.();
    }
    return;
  }
  expandAncestorDetails(host);
  const safeGroup=spec.group?(globalThis.CSS?.escape?.(spec.group)||String(spec.group).replace(/["\\]/g,'\\$&')):'';
  const scopeHost=(safeGroup&&typeof host.querySelector==='function'&&host.querySelector(`[data-config-host="${safeGroup}"]`))||host;
  if(spec.section){
    window.CompanionWorkbench?.openCollapsibleGroup?.(spec.section,scopeHost);
  }
  const tabs=[...(scopeHost.querySelectorAll?.('[data-wb-section]')||[])];
  const tab=spec.section?tabs.find(item=>item.dataset.wbSection===spec.section):null;
  const groups=[...(scopeHost.querySelectorAll?.('[data-wb-group]')||[])];
  const group=spec.section?groups.find(item=>item.dataset.wbGroup===spec.section):null;
  if(group)expandAncestorDetails(group);
  if(spec.section&&!tab&&!group){
    if(attempt<maxAttempts){
      const timer=setTimeout(()=>waitAndFocusTarget(spec,jump,attempt+1),80);
      timer?.unref?.();
      return;
    }
    focusTokenTaskElement(scopeHost,{highlight:Boolean(spec.highlight)});
    if(spec.hostConfigHint)toast(spec.hostConfigHint);
    return;
  }
  if(tab&&tab.getAttribute?.('aria-selected')!=='true')tab.click();
  if(spec.weatherAuthMode)ensureWeatherAuthPanelVisible(scopeHost,spec.weatherAuthMode);
  if(spec.selector&&typeof scopeHost.querySelector==='function'){
    spec.reveal?.();
    const fallbackReady=spec.readySelector&&scopeHost.querySelector(spec.readySelector);
    const directNode=queryPrioritySelector(scopeHost,spec.selector,{allowFallback:Boolean(fallbackReady)||attempt>=maxAttempts,enabledOnly:spec.enabledOnly})
      ||(spec.selector.includes('#')?queryPrioritySelector(document,spec.selector,{allowFallback:Boolean(fallbackReady)||attempt>=maxAttempts,enabledOnly:spec.enabledOnly}):null);
    if(directNode){
      if(typeof spec.selectTarget==='function'){
        spec.selectTarget();
        return;
      }
      const focusResult=directNode.closest?.('[hidden]')
        ?CompanionSearchPenetrator.revealElement(directNode,{scopeHost,fieldName:spec.targetField||spec.field||'',preferredGroup:spec.group||'',highlight:Boolean(spec.highlight)})
        :{redirectedToParent:false};
      if(!focusResult.redirectedToParent){
        const resolveSelectorNode=()=>{
          const liveHost=spec.root?document.querySelector(spec.root):host;
          if(!liveHost)return null;
          const liveScope=(safeGroup&&typeof liveHost.querySelector==='function'&&liveHost.querySelector(`[data-config-host="${safeGroup}"]`))||liveHost;
          spec.reveal?.();
          return queryPrioritySelector(liveScope,spec.selector,{allowFallback:false,enabledOnly:spec.enabledOnly})
            ||(spec.selector.includes('#')?queryPrioritySelector(document,spec.selector,{allowFallback:false,enabledOnly:spec.enabledOnly}):null)
            ||queryPrioritySelector(liveScope,spec.selector,{allowFallback:true,enabledOnly:spec.enabledOnly})
            ||(spec.selector.includes('#')?queryPrioritySelector(document,spec.selector,{allowFallback:true,enabledOnly:spec.enabledOnly}):null);
        };
        focusTokenTaskElement(directNode,{
          highlight:Boolean(spec.highlight),
          scopeHost,
          fieldName:spec.targetField||spec.field||'',
          preferredGroup:spec.group||'',
          resolveElement:resolveSelectorNode,
        });
        const matchedTargetField=spec.targetField&&(
          directNode.dataset?.balanceField===spec.targetField
          ||directNode.dataset?.imgConfigField===spec.targetField
          ||directNode.dataset?.globalDefaultField===spec.targetField
          ||directNode.dataset?.outputNativeField===spec.targetField
          ||directNode.dataset?.imRetentionField===spec.targetField
          ||directNode.dataset?.searchKey===spec.targetField
          ||directNode.dataset?.wbField===spec.targetField
          ||directNode.dataset?.field===spec.targetField
          ||directNode.getAttribute?.('data-img-config-field')===spec.targetField
          ||directNode.getAttribute?.('data-balance-field')===spec.targetField
          ||directNode.getAttribute?.('data-global-default-field')===spec.targetField
          ||directNode.getAttribute?.('data-output-native-field')===spec.targetField
          ||directNode.getAttribute?.('data-search-key')===spec.targetField
        );
        if(spec.conditionalParentHint&&spec.targetField&&!matchedTargetField){
          toast(spec.conditionalParentHint);
        }else if(spec.hostConfigHint&&!(spec.hostConfigHintOnlyWhenMissing&&matchedTargetField)){
          toast(spec.hostConfigHint);
        }
      }
      return;
    }
    if(attempt<maxAttempts){
      const timer=setTimeout(()=>waitAndFocusTarget(spec,jump,attempt+1),80);
      timer?.unref?.();
      return;
    }
  }
  const field=spec.field?matchSearchField(scopeHost,spec.field,spec.fieldAttr):null;
  if(field){
    const redirected=field.closest?.('[hidden]')
      ?CompanionSearchPenetrator.revealElement(field,{scopeHost,fieldName:spec.targetField||spec.field||'',preferredGroup:spec.group||'',highlight:Boolean(spec.highlight)})
      :{redirectedToParent:false};
    if(!redirected.redirectedToParent){
      const resolveFieldNode=()=>{
        const liveHost=spec.root?document.querySelector(spec.root):host;
        if(!liveHost)return null;
        const liveScope=(safeGroup&&typeof liveHost.querySelector==='function'&&liveHost.querySelector(`[data-config-host="${safeGroup}"]`))||liveHost;
        return matchSearchField(liveScope,spec.field,spec.fieldAttr);
      };
      focusTokenTaskElement(field,{
        highlight:Boolean(spec.highlight),
        scopeHost,
        fieldName:spec.targetField||spec.field||'',
        preferredGroup:spec.group||'',
        resolveElement:resolveFieldNode,
      });
      if(spec.hostConfigHint)toast(spec.hostConfigHint);
    }
    return;
  }
  if(spec.field&&attempt<maxAttempts){
    const timer=setTimeout(()=>waitAndFocusTarget(spec,jump,attempt+1),80);
    timer?.unref?.();
    return;
  }
  focusTokenTaskElement(field||tab||group||scopeHost,{highlight:Boolean(spec.highlight)});
  if(spec.hostConfigHint)toast(spec.hostConfigHint);
}
function focusTokenTaskWorkbench(target,jump,attempt=0){
  return waitAndFocusTarget(target,jump,attempt);
}
async function openSearchPage(data){
  if(!Array.isArray(data))return false;
  const [,,,routeKind,tab,opts={}]=data;
  if(opts.nativeExtension){
    await ensureRouteAssets(['shared','native-extensions'],{styles:true});
    window.CompanionNativeExtensionPanel?.focusField?.(opts.nativeExtension.id,opts.nativeExtension.field||'',{onlyGroup:opts.nativeExtension.inline?'mobile':''});
    showDetail('cap-'+opts.nativeExtension.id);
    return true;
  }
  if(routeKind==='home-section'){goHomeSection(tab);return true;}
  if(!routeKind){showDetail(tab);return true;}
  const penetration=CompanionSearchPenetrator.revealPage(tab);
  const jump=++tokenTaskSettingsJump;
  const subtab=opts.modelsTab||opts.subtab||'';
  const nav=navigate(routeKind,tab,subtab);
  const allowed=nav&&typeof nav.then==='function'?await nav:nav;
  if(allowed===false||jump!==tokenTaskSettingsJump)return false;
  requestAnimationFrame(()=>{
    if(jump!==tokenTaskSettingsJump)return;
    if(penetration.collapsedBySimplePrivate)showSimplePrivateSearchBanner(tab);
    else showRailHiddenSearchBanner(tab);
    if(opts.modelsTab)window.CompanionModelsPage?.selectTab?.(opts.modelsTab,{notify:false});
    if(opts.modelsSub)window.CompanionModelsPage?.selectSub?.(opts.modelsSub,opts.modelsPolMode?{mode:opts.modelsPolMode}:undefined);
    if(opts.outputTab)activateOutputTab(opts.outputTab,{focus:true,scroll:true});
    if(opts.expressionModule)activateExpressionModule(opts.expressionModule);
    if(opts.perceptionTab)activatePerceptionTab(opts.perceptionTab,{focus:true,scroll:true});
    if(opts.understandingTab)window.CompanionUnderstandingPage?.select?.(opts.understandingTab,{focus:true});
    if(opts.decisionView)window.CompanionDecisionPage?.setView?.(opts.decisionView);
    if(opts.contactView){
      if(!window.CompanionContactPage?.selectView?.(opts.contactView)){
        document.querySelector(`#contactWorkspace [data-view="${opts.contactView}"]`)?.click();
      }
    }
    if(opts.memoryArea){
      const areaBtn=document.getElementById(`memory-area-${opts.memoryArea}`);
      if(areaBtn){areaBtn.click?.();focusTokenTaskElement(areaBtn,{highlight:true});}
      else waitAndFocusTarget({root:'#memoryWorkspace',selector:`#memory-area-${opts.memoryArea}`,highlight:true},jump);
    }
    if(opts.maintenancePreviewTab){
      const applyMaintPagePreview=()=>{
        if(jump!==tokenTaskSettingsJump)return;
        window.CompanionMaintenancePage?.setSystemPromptPreviewTab?.(opts.maintenancePreviewTab);
        waitAndFocusTarget({root:'#maintenanceWorkspace',selector:opts.selector||'#maintenanceWorkspace',highlight:true},jump);
      };
      if(!window.CompanionMaintenancePage&&window.CompanionPanelKit?.assets?.ensureLazyGroup){
        void window.CompanionPanelKit.assets.ensureLazyGroup('maintenance').then(()=>{
          if(jump!==tokenTaskSettingsJump)return;
          mountPanelWorkspaces();
          requestAnimationFrame(applyMaintPagePreview);
        }).catch(()=>{});
      }else{
        applyMaintPagePreview();
      }
    }
    if(opts.roomEditor)void openRoomEditorWhenReady();
    if(opts.openBrandIcon)window.CompanionBrandIcon?.openModal?.();
    if(opts.anchor)scrollToPageAnchor(opts.anchor);
  });
  return true;
}
async function openSearchSetting(result){
  if(!result?.entry)return false;
  const entry=result.entry;
  const location=result.location||resolveSettingTarget(entry);
  if(!location)return false;
  const jump=++tokenTaskSettingsJump;
  cancelActiveSearchScrollAnchor();
  window.CompanionNativeExtensionPanel?.cancelFieldFocus?.();
  window.CompanionProduct?.cancelWorkspaceFocus?.();
  document.querySelector?.('.config-path-dialog[open]')?.close?.();
  if(location.compatibility){
    const replacement=location.replacement&&searchResultForPath(location.replacement);
    if(replacement&&!replacement.location?.compatibility){
      const opened=await openSearchSetting(replacement);
      if(opened)toast(location.hostConfigHint);
      return opened;
    }
    return showConfigPath(entry,entry.field,location.hostConfigHint,location.related);
  }
  if(location.nativeConfig)return openNativeConfig(location.nativeConfig,entry,jump,location);
  if(location.requiresAlbumCapability
    &&window.CompanionImageMaterialsPage?.supportsAlbumCapability?.(location.requiresAlbumCapability)===false){
    toast('当前版本不支持这项相册操作。');
    return false;
  }
  const penetration=CompanionSearchPenetrator.revealSetting(entry,location);
  /* 原生扩展弹窗项（game/live/reality/together）：直接打开其专属配置弹窗并滚定位字段。 */
  if(location.nativeExtension){
    const {id:extId,field:extField,inline}=location.nativeExtension;
    if(inline){
      const nav=navigate('manage','mobile');
      const allowed=nav&&typeof nav.then==='function'?await nav:nav;
      if(allowed===false)return false;
      requestAnimationFrame(()=>{
        if(penetration.collapsedBySimplePrivate)showSimplePrivateSearchBanner('mobile');
        else showRailHiddenSearchBanner('mobile');
        window.CompanionNativeExtensionPanel?.focusField?.(extId,extField,{onlyGroup:extId==='reality'?'mobile':''});
      });
      return true;
    }
    await ensureRouteAssets(['shared','native-extensions'],{styles:true});
    window.CompanionNativeExtensionPanel?.focusField?.(extId,extField,{onlyGroup:''});
    showDetail('cap-'+extId);
    if(location.hostConfigHint)toast(location.hostConfigHint);
    return true;
  }
  const targetSubtab=location.modelsTab||location.subtab||(location.memoryRoute||'');
  const nav=navigate(location.next,location.tab,targetSubtab);
  const navigationTicket=navigationIntent;
  const allowed=nav&&typeof nav.then==='function'?await nav:nav;
  if(allowed===false||jump!==tokenTaskSettingsJump)return false;
  if(location.openExperiencePreset&&window.CompanionExperiencePresets?.openExperiencePresetDialog){
    const outcome=await window.CompanionExperiencePresets.openExperiencePresetDialog(
      location.openExperiencePreset,
      location.experienceField?{field:location.experienceField}:undefined,
    );
    if(outcome.message)toast(outcome.message);
    return true;
  }
  if(location.memoryRoute&&memoryWorkspaceRoute!==location.memoryRoute){
    memoryWorkspaceRoute=location.memoryRoute;
    if(route==='manage'&&manageTab==='memory')render();
  }
  /* 作用域提示：私聊搜群聊专属设置时落到决策页并提示；群聊搜私聊专属设置时仍完成定位并弹轻量提示。 */
  const currentScope=product?.target?.()?.scope_kind;
  if(location.scopeRequirement==='group'){
    if(currentScope&&currentScope!=='group'){
      if(location.decisionView)window.CompanionDecisionPage?.setView?.(location.decisionView);
      toast(location.scopeHint||'此项为群聊专属设置；请先切换到群聊窗口后再编辑。');
      return true;
    }
  }
  if(location.scopeRequirement==='private'&&currentScope&&currentScope!=='private'){
    toast(location.scopeHint||'此项为私聊专属设置；请先切换到私聊窗口后再编辑。');
  }
  requestAnimationFrame(()=>{
    if(jump!==tokenTaskSettingsJump)return;
    if(penetration.collapsedBySimplePrivate)showSimplePrivateSearchBanner(location.tab);
    else showRailHiddenSearchBanner(location.tab);
    /* 嵌入工作区 iframe（如账号与会话中的陪伴通用模型 / 备用模型）：发消息滚动高亮。 */
    if(location.workspaceFocus){
      product?.focusWorkspace?.(location.workspaceFocus.workspace,location.workspaceFocus.selector,{highlight:true});
      if(location.hostConfigHint)toast(location.hostConfigHint);
      return;
    }
    if(location.roomEditor){
      void openRoomEditorWhenReady().then(opened=>{
        if(opened&&location.selector){
          waitAndFocusTarget({root:location.root||'#roomEditor',selector:location.selector,highlight:true},jump);
        }
      });
      return;
    }
    /* 开始使用快速配置分区（如快速配置 → 模型）或 4 步极速向导。 */
    if(location.openQuickstart){
      window.CompanionSetup?.openQuickstart?.();
      if(location.selector){
        waitAndFocusTarget({root:location.root||'#setupGuideHost',selector:location.selector,hostConfigHint:location.hostConfigHint||'',highlight:true},jump);
      }
      return;
    }
    if(location.setupQuickBlock){
      window.CompanionSetup?.openQuickBlock?.(location.setupQuickBlock);
      if(location.selector){
        waitAndFocusTarget({root:location.root||'#setupGuideHost',selector:location.selector,highlight:true},jump);
      }
      return;
    }
    const applyModelJump=()=>{
      if(jump!==tokenTaskSettingsJump)return true;
      if(location.modelsTab)window.CompanionModelsPage?.selectTab?.(location.modelsTab,{notify:false});
      if(location.modelsTab==='voice'&&location.targetField&&/^voice_/.test(String(location.targetField))){
        if(window.CompanionModelsPage?.focusVoiceField?.(location.targetField))return true;
      }
      if(location.modelsSub)window.CompanionModelsPage?.selectSub?.(location.modelsSub,location.modelsPolMode?{mode:location.modelsPolMode}:undefined);
      if(location.quotaFocus){
        const handled=window.CompanionModelsPage?.focusQuota?.(location.quotaFocus,location.quotaField||'');
        if(!handled&&location.selector){
          waitAndFocusTarget({root:location.root||'#modelWorkspace',selector:location.selector,conditionalParentHint:location.conditionalParentHint||'',hostConfigHint:location.hostConfigHint||'',highlight:true},jump);
        }
        return true;
      }
      if(location.modelsTask){
        if(window.CompanionModelsPage?.focusTask?.(location.modelsTask))return true;
        const safeTask=globalThis.CSS?.escape?.(location.modelsTask)||String(location.modelsTask).replace(/["\\]/g,'\\$&');
        const taskSel=`[data-fncard="${safeTask}"], [data-model-open="${safeTask}"], [data-model-kind="${safeTask}"], [data-task-kind="${safeTask}"], [data-model-task="${safeTask}"]`;
        waitAndFocusTarget({root:location.root||'#modelWorkspace',selector:taskSel,highlight:true},jump);
        return true;
      }
      return false;
    };
    const buildModelFocusSpec=()=>location.selector
      ?{
        root:location.root||'#modelWorkspace',
        selector:location.selector,
        targetField:location.targetField||'',
        conditionalParentHint:location.conditionalParentHint||'',
        hostConfigHint:location.hostConfigHint||'',
        highlight:true,
      }
      :{
        root:location.root||'#modelWorkspace',
        group:entry.group,
        section:location.focusSection!==undefined?location.focusSection:(entry.sectionCount>1?entry.section:''),
        field:location.targetField||entry.field,
        targetField:location.targetField||'',
        fieldAttr:location.fieldAttr||'',
        conditionalParentHint:location.conditionalParentHint||'',
        hostConfigHint:location.hostConfigHint||'',
        highlight:true,
      };
    const finishModelJump=()=>{
      if(jump!==tokenTaskSettingsJump)return;
      if(!applyModelJump())waitAndFocusTarget(buildModelFocusSpec(),jump);
    };
    if(location.modelsTab||location.modelsSub||location.quotaFocus||location.modelsTask){
      if(!window.CompanionModelsPage&&window.CompanionPanelKit?.assets?.ensureLazyGroup){
        void window.CompanionPanelKit.assets.ensureLazyGroup('models').then(()=>{
          if(jump!==tokenTaskSettingsJump)return;
          mountPanelWorkspaces();
          requestAnimationFrame(()=>{
            if(jump!==tokenTaskSettingsJump)return;
            if(!applyModelJump())waitAndFocusTarget(buildModelFocusSpec(),jump);
          });
        }).catch(()=>{});
        return;
      }
      finishModelJump();
      return;
    }
    if(location.maintenancePreviewTab||location.systemPromptKey){
      const applyMaintPreview=()=>{
        if(jump!==tokenTaskSettingsJump)return;
        if(location.maintenancePreviewTab)window.CompanionMaintenancePage?.setSystemPromptPreviewTab?.(location.maintenancePreviewTab);
        waitAndFocusTarget({
          root:location.root||'#maintenanceWorkspace',
          selector:location.selector||'#maintenanceWorkspace',
          hostConfigHint:location.hostConfigHint||'',
          highlight:true,
          ...(location.systemPromptKey?{
            navigationTicket,
            selectTarget:()=>window.CompanionMaintenancePage?.selectSystemPrompt?.(location.systemPromptKey,{focus:true}),
          }:{}),
        },jump);
      };
      if(!window.CompanionMaintenancePage&&window.CompanionPanelKit?.assets?.ensureLazyGroup){
        void window.CompanionPanelKit.assets.ensureLazyGroup('maintenance').then(()=>{
          if(jump!==tokenTaskSettingsJump||(location.systemPromptKey&&navigationTicket!==navigationIntent))return;
          mountPanelWorkspaces();
          requestAnimationFrame(applyMaintPreview);
        }).catch(()=>{});
        return;
      }
      applyMaintPreview();
      return;
    }
    if(location.outputTab)activateOutputTab(location.outputTab,{scroll:false});
    if(location.understandingTab)window.CompanionUnderstandingPage?.select?.(location.understandingTab);
    if(location.decisionView)window.CompanionDecisionPage?.setView?.(location.decisionView);
    if(location.selfSection)selectSelfProfileSection(location.selfSection);
    /* 状态页：切到对应图块并打开它的编辑表单（支持加载中排队与周期子视图自动切换）。 */
    if(location.stateKind){window.CompanionStatePage?.openEditor?.(location.stateKind,location.stateField);return;}
    /* 感知页：先切到对应分段并展开子面板，再统一走 waitAndFocusTarget（兼容 data-native-field 与 data-wb-field）。 */
    if(location.perceptionTab){
      activatePerceptionTab(location.perceptionTab,{scroll:false});
      const perceptionRoot=location.root||`#perception-page-${location.perceptionSection}`;
      waitAndFocusTarget({
        root:perceptionRoot,
        section:location.focusSection||'',
        field:location.perceptionField||location.targetField||entry.field,
        targetField:location.targetField||'',
        fieldAttr:location.fieldAttr||'',
        selector:location.selector||'',
        weatherAuthMode:location.weatherAuthMode||'',
        conditionalParentHint:location.conditionalParentHint||'',
        hostConfigHint:location.hostConfigHint||'',
        highlight:true,
      },jump);
      return;
    }
    if(location.identitySettings){
      /* 旧的单元测试与极简嵌入上下文可能没有详情弹窗；保留旧挂载点作为
         无弹窗环境的兼容焦点，正式小屋始终走标题按钮打开的设置弹窗。 */
      if(!$('#detailDialog')?.classList){waitAndFocusTarget({root:location.root,section:location.focusSection!==undefined?location.focusSection:entry.section,field:entry.field,fieldAttr:location.fieldAttr||'',highlight:true},jump);return;}
      openIdentitySettings(location.identitySettings);
      const identityTarget=identitySettingsTarget(location.identitySettings,entry.field,location.focusSection||'');
      if(identityTarget)waitAndFocusTarget({...identityTarget,highlight:true},jump);
      return;
    }
    if(location.expressionModule)activateExpressionModule(location.expressionModule);
    if(location.contactFocus&&typeof window.CompanionContactPage?.focusField==='function'){
      window.CompanionContactPage.focusField(location.contactField||entry.field,location.contactSection||entry.section||'');
      return;
    }
    if(location.contactView){
      if(!window.CompanionContactPage?.selectView?.(location.contactView)){
        document.querySelector(`#contactWorkspace [data-view="${location.contactView}"]`)?.click();
      }
    }
    if(entry.group==='conversation.presentation'){
      if(!location.understandingTab)window.CompanionReplyPage?.selectSection?.(entry.section,{scroll:false});
    }
    if(entry.group==='device.phone'){
      $('#phoneUsageWorkspace')?.phoneUsage?.select('settings');
      const details=$('.phone-advanced');
      if(details)details.open=true;
    }
    if(location.tuningField&&typeof window.CompanionTuningPage?.focusField==='function'){
      window.CompanionTuningPage.focusField(location.tuningField);
    }
    if(location.selector){
      waitAndFocusTarget({
        root:location.root||'#shellPanel',
        selector:location.selector,
        targetField:location.targetField||'',
        conditionalParentHint:location.conditionalParentHint||'',
        hostConfigHint:location.hostConfigHint||'',
        highlight:true,
      },jump);
      return;
    }
    const section=location.understandingTab||location.selfSection?'':location.focusSection!==undefined?location.focusSection
      :entry.sectionCount>1?entry.section:'';
    waitAndFocusTarget({
      root:location.root,
      group:entry.group,
      section,
      field:location.targetField||entry.field,
      targetField:location.targetField||'',
      fieldAttr:location.fieldAttr||'',
      hostConfigHint:location.hostConfigHint||'',
      highlight:true,
    },jump);
  });
  return true;
}
function nativePluginTitles(){
  const dynamicTitles={};
  const registerTitle=(pluginId,title)=>{
    const id=typeof pluginId==='string'?pluginId.trim():'';
    const label=typeof title==='string'?title.trim():'';
    if(id&&label&&label!==id&&!dynamicTitles[id])dynamicTitles[id]=label;
  };
  const cards=typeof product.extensionCards==='function'?product.extensionCards():[];
  for(const list of [cards,integrationSnapshot?.extensions,integrationSnapshot?.providers,product.manifest?.extensions]){
    if(!Array.isArray(list))continue;
    for(const item of list){
      const routePlugin=parsePluginViewRoute(item?.route||item?.config_route||'')?.plugin;
      registerTitle(item?.plugin_id||item?.provider_id||item?.extension_id||routePlugin,item?.display_name||item?.label||item?.title);
    }
  }
  const services=window.CompanionCepCapabilitySlots?.getServices?.();
  if(Array.isArray(services)){
    for(const svc of services){
      registerTitle(svc?.plugin_id||svc?.provider_id,svc?.display_name);
    }
  }
  const panels=window.CompanionCepCapabilitySlots?.getPanels?.()
    ||window.CompanionCepCapabilitySlots?.getSnapshot?.()?.panels;
  if(Array.isArray(panels)){
    for(const panel of panels){
      registerTitle(panel?.plugin_id||panel?.provider_id,panel?.display_name||panel?.title);
    }
  }
  return {
    astrbot_plugin_memory_companion:'我会牢牢记住你',
    astrbot_plugin_map_companion:'陪伴地图',
    ...Object.fromEntries((window.CompanionExperiencePresets?.ECOSYSTEM_UPGRADE_LINKS||[])
      .filter(card=>card.actionType==='plugin_config'&&card.plugin)
      .map(card=>[card.plugin,card.badge])),
    ...dynamicTitles,
    astrbot_plugin_private_companion:'我会永远陪着你',
  };
}
const LEGACY_CROSS_PLUGIN_PANEL_TARGETS=Object.freeze({
  astrbot_plugin_memory_companion:{page:'记忆面板',title:'记忆面板'},
  astrbot_plugin_map_companion:{page:'陪伴地图',title:'陪伴地图'},
});
function parsePluginViewRoute(route){
  if(typeof route!=='string')return null;
  const match=route.trim().match(/^(?:\/?#)?\/plugin-(?:page|view)\/([^/?#]+)\/([^?#]+)/);
  if(!match)return null;
  const safeDecode=part=>{try{return decodeURIComponent(part);}catch(_){return part;}};
  const plugin=safeDecode(match[1]).trim();
  const page=safeDecode(match[2]).trim().replace(/\/+$/,'');
  return plugin&&page?{plugin,page}:null;
}
function resolveCrossPluginPanelTarget(plugin,fallbackLocation=null){
  const cleanPlugin=typeof plugin==='string'?plugin.trim():'';
  if(!cleanPlugin||cleanPlugin==='astrbot_plugin_private_companion')return null;
  const explicitPage=typeof fallbackLocation?.panelPage==='string'?fallbackLocation.panelPage.trim():'';
  if(explicitPage){
    return {page:explicitPage,title:String(fallbackLocation?.panelTitle||explicitPage).trim()||explicitPage};
  }
  const cards=typeof product.extensionCards==='function'?product.extensionCards():[];
  const panels=window.CompanionCepCapabilitySlots?.getPanels?.()
    ||window.CompanionCepCapabilitySlots?.getSnapshot?.()?.panels;
  const sources=[cards,panels,integrationSnapshot?.extensions,integrationSnapshot?.providers,product.manifest?.extensions];
  for(const list of sources){
    if(!Array.isArray(list))continue;
    for(const item of list){
      if(!item||typeof item!=='object')continue;
      const itemPlugin=String(item.plugin_id||item.extension_id||item.provider_id||'').trim();
      const parsedRoute=parsePluginViewRoute(item.route||item.config_route||'');
      const matches=itemPlugin===cleanPlugin||(parsedRoute&&parsedRoute.plugin===cleanPlugin);
      if(!matches)continue;
      const page=String(item.panel_page||item.view_page||item.page||parsedRoute?.page||'').trim();
      if(page){
        const title=String(item.panel_title||item.title||item.display_name||page).trim()||page;
        return {page,title};
      }
    }
  }
  return Object.prototype.hasOwnProperty.call(LEGACY_CROSS_PLUGIN_PANEL_TARGETS,cleanPlugin)
    ? LEGACY_CROSS_PLUGIN_PANEL_TARGETS[cleanPlugin]
    : null;
}
const CONFIG_PATH_PATTERN=/^[a-zA-Z_]\w*(?:\[\d{1,6}\])?(?:\.[a-zA-Z_]\w*(?:\[\d{1,6}\])?)*$/;
function dismissGlobalConfigBanner(){
  document.getElementById?.('globalConfigGuideBanner')?.remove?.();
}
function showGlobalConfigBanner(entry,path,message,{routeHint=''}={}){
  if(!document.body||typeof document.createElement!=='function')return false;
  dismissGlobalConfigBanner();
  const host=document.querySelector?.('#homeShell .shell-panel-body, #homeShell .shell-main, #homeShell')||document.body;
  const banner=document.createElement('aside');
  banner.id='globalConfigGuideBanner';
  banner.className='global-config-guide-banner';
  banner.setAttribute('role','status');
  banner.setAttribute('aria-live','polite');
  const titleText=entry?.label||path;
  banner.innerHTML=`<div class="global-config-guide-copy">
    <div class="global-config-guide-head">
      <span class="global-config-guide-eyebrow">插件全局路径定位</span>
      <strong>${escapeHTML(titleText)}</strong>
    </div>
    <p>${escapeHTML(message)}${routeHint?` <span class="global-config-guide-route">${escapeHTML(routeHint)}</span>`:''}</p>
  </div>
  <div class="global-config-guide-actions">
    <code class="global-config-guide-path" data-search-key="${escapeHTML(path)}" title="${escapeHTML(path)}">${escapeHTML(path)}</code>
    <button type="button" class="button small primary" data-copy-guide-path>复制路径</button>
    <button type="button" class="button small" data-close-guide-banner aria-label="关闭引导条">收起</button>
  </div>`;
  banner.querySelector('[data-copy-guide-path]')?.addEventListener('click',async ev=>{
    const btn=ev.currentTarget;
    const copied=await copyTextSafe(path,banner);
    btn.textContent=copied?'已复制 ✓':'请手动复制';
    if(copied)toast(`已复制配置路径：${path}`);
  });
  banner.querySelector('[data-close-guide-banner]')?.addEventListener('click',()=>banner.remove());
  host.prepend?.(banner);
  banner.scrollIntoView?.({behavior:'smooth',block:'nearest'});
  return true;
}
function renderConfigPathForm(entry,path,message){
  return `<form class="config-path-form" method="dialog"><h3 id="configPathTitle">${escapeHTML(entry.label)}</h3>
    <p>${escapeHTML(message)}</p>
    <label>设置路径<input type="text" readonly data-search-key="${escapeHTML(path)}" value="${escapeHTML(path)}"></label>
    <div class="config-path-actions"><button type="button" class="button" data-copy-config-path>复制路径</button>
      <button type="submit" class="button primary">关闭</button></div></form>`;
}
function showConfigPath(entry,path,message,related){
  if(!document.body||typeof document.createElement!=='function')return false;
  if($('#searchDialog')?.open)closeSearch({restoreFocus:false,immediate:true});
  const dialog=document.createElement('dialog');
  if(typeof dialog.showModal!=='function'){toast(message);return false;}
  dialog.className='external-url-dialog config-path-dialog';
  dialog.setAttribute('aria-labelledby','configPathTitle');
  dialog.innerHTML=renderConfigPathForm(entry,path,message);
  if(related){
    const button=document.createElement('button');
    button.type='button';
    button.className='button';
    button.textContent=related.label;
    button.addEventListener('click',()=>{
      dialog.close();
      window.CompanionSettings.openPath(related.path);
    });
    dialog.querySelector('.config-path-actions').prepend(button);
  }
  dialog.querySelector('[data-copy-config-path]').addEventListener('click',async event=>{
    const button=event.currentTarget;
    const input=dialog.querySelector('input');
    input.focus();input.select();
    const copied=await copyTextSafe(path,dialog);
    button.textContent=copied?'已复制 ✓':'已选中，请手动复制';
  });
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});
  document.body.append(dialog);
  dialog.showModal();
  const input=dialog.querySelector('input');
  input.focus({preventScroll:true});
  input.select?.();
  return false;
}
async function openNearestWorkspaceForGlobalConfig(fallbackLocation,jump){
  if(!fallbackLocation?.tab)return false;
  const next=fallbackLocation.next||'manage';
  const subtab=fallbackLocation.modelsTab||fallbackLocation.decisionView||fallbackLocation.understandingTab||fallbackLocation.subtab||'';
  const nav=navigate(next,fallbackLocation.tab,subtab||undefined);
  const allowed=nav&&typeof nav.then==='function'?await nav:nav;
  if(allowed===false||jump!==tokenTaskSettingsJump)return false;
  requestAnimationFrame(()=>{
    if(jump!==tokenTaskSettingsJump)return;
    if(fallbackLocation.modelsTab)window.CompanionModelsPage?.selectTab?.(fallbackLocation.modelsTab,fallbackLocation.modelsSub||'');
    if(fallbackLocation.decisionView)window.CompanionDecisionPage?.setView?.(fallbackLocation.decisionView);
    if(fallbackLocation.understandingTab)window.CompanionUnderstandingPage?.select?.(fallbackLocation.understandingTab);
    if(fallbackLocation.expressionModule)activateExpressionModule?.(fallbackLocation.expressionModule);
    if(fallbackLocation.selector)waitAndFocusTarget({root:fallbackLocation.root||'',selector:fallbackLocation.selector,highlight:true},jump);
  });
  return true;
}
async function openNativeConfig({plugin,path},entry,jump,fallbackLocation=null){
  const titles=nativePluginTitles();
  const panelTarget=resolveCrossPluginPanelTarget(plugin,fallbackLocation);
  if((!Object.prototype.hasOwnProperty.call(titles,plugin)&&!panelTarget)||!CONFIG_PATH_PATTERN.test(path))return false;
  const title=titles[plugin]||(plugin==='astrbot_plugin_private_companion'?'我会永远陪着你':panelTarget?.title||plugin);
  const route=`AstrBot → 插件 → ${title} → 插件配置`;
  const bridge=window.AstrBotPluginPage;
  const ticket=navigationIntent;
  let ready;
  try{ready=await bridge?.ready?.();}catch{}
  if(ticket!==navigationIntent||jump!==tokenTaskSettingsJump)return false;
  /* 1. 优先通过已注册 CEP 扩展卡片或面板清单动态深链直达对应可视化控件。 */
  if(panelTarget&&typeof bridge?.navigatePluginView==='function'){
    if(!await pageLeaveDecision()||ticket!==navigationIntent||jump!==tokenTaskSettingsJump)return false;
    try{
      const viewResult=await bridge.navigatePluginView(plugin,panelTarget.page,{config_path:path});
      if(viewResult===true||viewResult?.navigated===true)return true;
    }catch{}
    if(ticket!==navigationIntent||jump!==tokenTaskSettingsJump)return false;
  }
  /* 2. 其次尝试宿主原生插件配置深链定位。 */
  if(ready?.supportsConfigNavigation&&typeof bridge?.navigatePluginConfig==='function'){
    if(!await pageLeaveDecision()||ticket!==navigationIntent||jump!==tokenTaskSettingsJump)return false;
    try{
      const result=await bridge.navigatePluginConfig(plugin,path);
      if(result?.navigated===true)return true;
    }catch{}
    if(ticket!==navigationIntent||jump!==tokenTaskSettingsJump)return false;
  }
  /* 3. 旧版宿主回退：绝不弹出阻塞死胡同弹窗——跳到最近工作区并展示轻盈的顶部引导条 + 一键复制路径。 */
  if(panelTarget){
    const msg=`请在左侧导航打开「${panelTarget.title} → 设置」直接可视化编辑此项（升级 AstrBot 宿主后支持一键直达高亮）。`;
    if(showGlobalConfigBanner(entry,path,msg,{routeHint:`或前往「${route}」`}))return true;
    return showConfigPath(entry,path,`${msg} 也可前往「${route}」按路径查找。`);
  }
  const customHint=fallbackLocation?.hostConfigHint||'';
  const msg=customHint||`此项为插件全局安装级默认参数，可在「${route}」中按下方路径查找并修改。`;
  if(plugin==='astrbot_plugin_private_companion'&&fallbackLocation?.tab){
    await openNearestWorkspaceForGlobalConfig(fallbackLocation,jump);
    if(ticket!==navigationIntent||jump!==tokenTaskSettingsJump)return false;
  }
  if(showGlobalConfigBanner(entry,path,msg,{routeHint:`配置入口：${route}`}))return true;
  return showConfigPath(entry,path,msg);
}

// Presets, typed paths and Dashboard deep links share one registry.
function searchResultForPath(path,options={}){
  const key=String(path||'').replace(/^astrbot_plugin_private_companion\./,'');
  if(!CONFIG_PATH_PATTERN.test(key))return null;
  const preferRoot=typeof options?.preferRoot==='string'?options.preferRoot.trim():'';
  const entries=searchableConfigEntries();
  const candidates=entries.filter(result=>result.schemaPaths?.includes(key));
  if(preferRoot){
    const preferred=candidates.find(item=>item.location?.root===preferRoot&&item.entry?.field===key)
      ||entries.find(item=>item.location?.root===preferRoot&&item.entry?.field===key)
      ||candidates.find(item=>item.location?.root===preferRoot)
      ||entries.find(item=>item.location?.root===preferRoot&&item.entry?.aliases?.includes(key));
    if(preferred)return preferred;
  }
  /* 优先命中陪伴小屋内原生可视化控件，绝不被同名 installation/nativeConfig 劫持进全局路径引导。 */
  const direct=candidates.find(item=>!item.location?.nativeConfig&&!item.location?.compatibility)
    ||candidates.find(item=>item.location?.nativeConfig?.path===key)
    ||candidates[0];
  if(direct)return direct;
  if(key.includes("[")){
    const field=key.replace(/^role\.state\./,"").replace(/\.weeks\[([01])\]$/,(_,index)=>index==="0"?".weekFrom":".weekTo");
    const pattern=field.replace(/\[\d+\]/g,"[]");
    const target=entries.find(result=>result.entry.indexedPath===pattern&&result.location.stateKind);
    if(target)return {...target,location:{...target.location,stateField:field}};
  }
  const indexed=/^(.+)\[(\d+)\]\.(.+)$/.exec(key);
  if(indexed){
    const template=indexed[1]==="endpoints"?"native_v2.output.endpoints":indexed[1];
    const options=entries.filter(result=>result.location?.template===template&&result.entry.field.endsWith('.'+indexed[3]));
    if(options.length!==1)return null;
    const match=options[0],location={...match.location,bindingPath:key,templateIndex:Number(indexed[2])};
    if(location.nativeConfig)location.nativeConfig={...location.nativeConfig,path:key};
    if(location.nativeExtension){
      const target=location.nativeExtension;
      location.nativeExtension={...target,field:target.field.replace('[]',`[${indexed[2]}]`)};
    }
    return {...match,location};
  }
  const aliases=entries.filter(result=>result.entry.aliases?.includes(key));
  return aliases.length===1?aliases[0]:null;
}
window.CompanionSettings={
  async openPath(path,options={}){
    await ensureRouteAssets(['search','shared'],{styles:true});
    const result=searchResultForPath(path,options);
    if(result)return openSearchSetting(result);
    toast('当前版本未提供此设置，请核对已安装的功能。');
    return false;
  },
  async openPluginConfig(plugin,path,{label='',hint=''}={}){
    const cleanPlugin=String(plugin||'').trim();
    const cleanPath=String(path||'').trim();
    if(!CONFIG_PATH_PATTERN.test(cleanPath)){
      toast('配置路径格式无效，请检查后重试。');
      return false;
    }
    await ensureRouteAssets(['search','shared'],{styles:false});
    const entry={label:label||cleanPath};
    if(Object.prototype.hasOwnProperty.call(nativePluginTitles(),cleanPlugin)||Boolean(resolveCrossPluginPanelTarget(cleanPlugin))){
      const jump=++tokenTaskSettingsJump;
      return openNativeConfig({plugin:cleanPlugin,path:cleanPath},entry,jump);
    }
    return showConfigPath(entry,cleanPath,hint||'请在对应端设置中粘贴此路径查找。');
  },
};
async function followConfigurationLink(){
  const bridge=window.AstrBotPluginPage;
  let context=null;
  if(bridge?.ready){
    try{context=await bridge.ready();}catch{context=null;}
  }
  const deepLink=parseCepDeepLinkParams(window.location.search)||parseCepDeepLinkParams(context?.query);
  if(deepLink){
    if(document.readyState==='loading')await new Promise(resolve=>document.addEventListener('DOMContentLoaded',resolve,{once:true}));
    void openCepDeepLink(deepLink,{replace:true});
    return;
  }
  if(!bridge?.ready)return;
  const path=new URLSearchParams(window.location.search).get('config_path')||context?.query?.config_path;
  if(typeof path!=='string'||!CONFIG_PATH_PATTERN.test(path))return;
  if(document.readyState==='loading')await new Promise(resolve=>document.addEventListener('DOMContentLoaded',resolve,{once:true}));
  await ensureRouteAssets(['search','shared'],{styles:true});
  const result=searchResultForPath(path);
  if(!result||result.location?.nativeConfig){
    showConfigPath(result?.entry||{label:'设置暂不可用'},path,'此版本没有对应的小屋控件，请在插件配置中核对。');
    return;
  }
  await openSearchSetting(result);
}
function openTokenTaskSettings(kind){
  if(typeof kind!=='string'||!kind)return false;
  const target=tokenTaskSettingsFor(kind),jump=++tokenTaskSettingsJump;
  let navResult=true;
  if(target.memorySection){
    const samePage=route==='manage'&&manageTab==='memory';
    memoryWorkspaceRoute='settings';
    if(samePage){render();navigationInitialized=true;}
    else navResult=navigate('manage','memory');
  }else navResult=navigate(target.next,target.tab,target.subtab||'');
  const finish=()=>{
    requestAnimationFrame(()=>{
      if(jump!==tokenTaskSettingsJump)return;
      if(target.decisionView)window.CompanionDecisionPage?.setView?.(target.decisionView);
      if(target.identitySettings){
        openIdentitySettings(target.identitySettings);
        const identityTarget=identitySettingsTarget(target.identitySettings,target.identityField||'',target.identitySection||'');
        if(identityTarget)focusTokenTaskWorkbench(identityTarget,jump);
        return;
      }
      if(target.contactView)document.querySelector(`#contactWorkspace [data-view="${target.contactView}"]`)?.click();
      if(target.outputTab)activateOutputTab(target.outputTab,{focus:true,scroll:true});
      if(target.perceptionTab)activatePerceptionTab(target.perceptionTab,{focus:true,scroll:true});
      if(target.memorySection||target.workbench)focusTokenTaskWorkbench({root:target.memorySection?'#memorySettingsHost':target.workbench.root,
        section:target.memorySection||target.workbench.section,field:target.memoryField||target.workbench.field},jump);
      if(target.anchor)focusTokenTaskElement(document.querySelector(target.anchor));
    });
  };
  if(navResult&&typeof navResult.then==='function')navResult.then(allowed=>{if(allowed)finish();});
  else if(navResult!==false)finish();
  return true;
}
let searchCatalogPromise=null;
function ensureSearchCatalog(){
  const existing=window.CompanionSearchRegistry?.getCatalog?.();
  const source=window.CompanionSearchRegistry?.getCatalogSource?.()||(existing?'live':'none');
  if(existing&&source==='live')return Promise.resolve(existing);
  if(searchCatalogPromise)return searchCatalogPromise;
  if(!window.CompanionProduct?.hosted?.()||typeof window.CompanionProduct?.request!=='function'){
    return Promise.resolve(existing||null);
  }
  searchCatalogPromise=window.CompanionProduct.request('GET','search/catalog')
    .then(data=>{
      if(data&&typeof data==='object'){
        window.CompanionSearchRegistry?.setCatalog?.(data,'live');
        invalidateSearchCache();
      }
      return data||existing||null;
    })
    .catch(()=>existing||null)
    .finally(()=>{
      searchCatalogPromise=null;
      if($('#searchDialog')?.open)renderSearch();
    });
  if($('#searchDialog')?.open&&!existing){
    const syncEl=$('[data-search-catalog-sync]');
    if(syncEl)syncEl.hidden=false;
  }
  return searchCatalogPromise;
}
function warmSearchCatalogWhenIdle(){
  if(document.hidden||!window.CompanionSearchRegistry||!product?.hosted?.()||typeof product.request!=='function')return;
  const source=window.CompanionSearchRegistry?.getCatalogSource?.();
  if(source==='live'||searchCatalogPromise)return;
  const run=()=>{
    if(!document.hidden)void ensureSearchCatalog();
  };
  if(typeof window.requestIdleCallback==='function'){
    window.requestIdleCallback(run,{timeout:2500});
  }else{
    const timer=setTimeout(run,1200);
    timer?.unref?.();
  }
}
let searchDialogAnimToken=0;
let searchCloseTimer=0;
let searchReturnFocus=null;
function isSearchMotionReduced(){
  return Boolean(state?.reduceMotion
    ||document.body?.classList?.contains?.('reduce-motion')
    ||document.documentElement?.dataset?.motion==='off'
    ||window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches);
}
function closeSearch({restoreFocus=true,immediate=false}={}){
  const dlg=$('#searchDialog');
  if(!dlg)return false;
  if(searchRenderTimer){clearTimeout(searchRenderTimer);searchRenderTimer=0;}
  if(!immediate&&dlg.open&&dlg.classList?.contains?.('is-closing'))return true;
  const token=++searchDialogAnimToken;
  if(searchCloseTimer){clearTimeout(searchCloseTimer);searchCloseTimer=0;}
  const targetFocus=restoreFocus?(searchReturnFocus?.isConnected?searchReturnFocus:$('#searchButton')):null;
  if(!dlg.open){
    dlg.classList?.remove?.('is-closing');
    if(restoreFocus)searchReturnFocus=null;
    return false;
  }
  const finalize=()=>{
    if(token!==searchDialogAnimToken)return;
    if(searchCloseTimer){clearTimeout(searchCloseTimer);searchCloseTimer=0;}
    dlg.classList?.remove?.('is-closing');
    if(dlg.open)dlg.close?.();
    searchReturnFocus=null;
    if(restoreFocus&&targetFocus?.isConnected&&typeof targetFocus.focus==='function'){
      try{targetFocus.focus({preventScroll:true});}catch{targetFocus.focus();}
    }
  };
  if(immediate||isSearchMotionReduced()||typeof dlg.classList?.add!=='function'){
    finalize();
    return true;
  }
  dlg.classList.add('is-closing');
  const onEnd=event=>{
    if(event&&event.target!==dlg)return;
    finalize();
  };
  dlg.addEventListener?.('animationend',onEnd,{once:true});
  searchCloseTimer=setTimeout(()=>{
    dlg.removeEventListener?.('animationend',onEnd);
    finalize();
  },190);
  searchCloseTimer?.unref?.();
  return true;
}
function openSearch(initialQuery=''){
  if($('#detailDialog')?.open)closeDetail();
  const dlg=$('#searchDialog');
  const token=++searchDialogAnimToken;
  if(searchCloseTimer){clearTimeout(searchCloseTimer);searchCloseTimer=0;}
  if(dlg){
    const wasClosing=Boolean(dlg.classList?.contains?.('is-closing'));
    dlg.classList?.remove?.('is-closing');
    if(wasClosing)void dlg.offsetWidth;
  }
  const active=document.activeElement;
  if(active&&active!==document.body&&(!dlg||!dlg.contains?.(active))){
    searchReturnFocus=active;
  }else if(!searchReturnFocus||!searchReturnFocus.isConnected){
    searchReturnFocus=$('#searchButton')||null;
  }
  const preset=typeof initialQuery==='string'?initialQuery:'';
  searchScope='all';
  searchExpandedAll=false;
  isSearchComposing=false;
  invalidateSearchCache();
  clearTimeout(searchRenderTimer);searchRenderTimer=0;
  const input=$('#globalSearch');
  if(input)input.value=preset;
  renderSearch();
  if(dlg&&!dlg.open)dlg.showModal?.();
  if(token===searchDialogAnimToken){
    try{input?.focus?.({preventScroll:true});}catch{input?.focus?.();}
    if(preset)input?.setSelectionRange?.(preset.length,preset.length);
  }
  function warmSearchProviders(){
    void ensureSearchCatalog();
    void window.CompanionCepCapabilitySlots?.warmSearch?.().then(()=>{
      if(dlg?.open)renderSearch();
    });
    if(searchProvidersWarmStarted||areRouteAssetsReady(SEARCH_PROVIDER_BUNDLES,false))return;
    searchProvidersWarmStarted=true;
    void ensureRouteAssets(SEARCH_PROVIDER_BUNDLES,{styles:false}).then(()=>{
      invalidateSearchCache();
      if(dlg?.open)renderSearch();
    }).catch(()=>{searchProvidersWarmStarted=false;});
  }
  if(!areRouteAssetsReady(['search','shared'],true)){
    const syncEl=$('[data-search-catalog-sync]');
    if(syncEl)syncEl.hidden=false;
    void ensureRouteAssets(['search','shared'],{styles:true}).then(()=>{
      bindSearchRegistryInvalidation();
      invalidateSearchCache();
      if(dlg?.open)renderSearch();
      warmSearchProviders();
    }).catch(error=>{
      console.warn('[陪伴小屋] 搜索模块加载失败',error);
    });
    return;
  }
  warmSearchProviders();
}
if(typeof activatePerceptionTab==='function')window.CompanionActivatePerceptionTab=activatePerceptionTab;
window.CompanionOpenSearch=({toggle=false,query=''}={})=>{
  const dlg=$('#searchDialog');
  if(toggle&&dlg?.open&&!dlg.classList?.contains?.('is-closing')){
    closeSearch({restoreFocus:true});
    return false;
  }
  openSearch(typeof query==='string'?query:'');
  return true;
};
function isPopupSandboxed(){
  if(typeof window==='undefined'||window.self===window.top)return false;
  try{
    if(window.location?.origin==='null'||window.origin==='null')return true;
    const sandbox=window.frameElement?.getAttribute?.('sandbox');
    if(typeof sandbox==='string'&&!sandbox.split(/\s+/).includes('allow-popups'))return true;
  }catch{return true;}
  return false;
}
async function copyTextSafe(text,container=null){
  const value=String(text??'');
  if(!value)return false;
  if(typeof window!=='undefined'&&typeof window.CompanionClipboard?.copyText==='function'&&window.CompanionClipboard.copyText!==copyTextSafe){
    return window.CompanionClipboard.copyText(value,container);
  }
  const doc=typeof document!=='undefined'?document:null;
  const host=(container&&typeof container.appendChild==='function')?container:doc?.body;
  if(host&&typeof doc?.createElement==='function'&&typeof doc?.execCommand==='function'){
    const prevFocus=doc.activeElement;
    let area=null;
    try{
      area=doc.createElement('textarea');
      area.value=value;
      area.setAttribute?.('readonly','');
      area.setAttribute?.('aria-hidden','true');
      area.tabIndex=-1;
      if(area.style)area.style.cssText='position:fixed;left:-9999px;top:0;opacity:0;pointer-events:none';
      host.appendChild(area);
      area.focus?.({preventScroll:true});
      area.select?.();
      area.setSelectionRange?.(0,value.length);
      if(doc.execCommand('copy'))return true;
    }catch{}finally{
      try{if(typeof area?.remove==='function')area.remove();else if(area)host.removeChild?.(area);}catch{}
      try{if(prevFocus&&prevFocus!==area&&typeof prevFocus.focus==='function')prevFocus.focus({preventScroll:true});}catch{}
    }
  }
  if(typeof navigator==='undefined'||typeof navigator?.clipboard?.writeText!=='function')return false;
  const policy=doc?.permissionsPolicy||doc?.featurePolicy;
  if(typeof policy?.allowsFeature==='function'){
    try{if(!policy.allowsFeature('clipboard-write'))return false;}catch{return false;}
  }
  let inIframe=false;
  try{inIframe=typeof window!=='undefined'&&window.self!==window.top;}catch{inIframe=true;}
  if(inIframe){
    let allowed=false;
    try{
      const allowAttr=window.frameElement?.getAttribute?.('allow');
      if(typeof allowAttr==='string'&&/\bclipboard-write\b/i.test(allowAttr))allowed=true;
    }catch{}
    if(!allowed&&typeof navigator?.permissions?.query==='function'){
      try{const perm=await navigator.permissions.query({name:'clipboard-write'});allowed=perm?.state==='granted';}catch{allowed=false;}
    }
    if(!allowed)return false;
  }else if(typeof navigator?.permissions?.query==='function'){
    try{const perm=await navigator.permissions.query({name:'clipboard-write'});if(perm?.state==='denied')return false;}catch{}
  }
  try{await navigator.clipboard.writeText(value);return true;}catch{return false;}
}
if(typeof window!=='undefined'&&!window.CompanionClipboard){
  window.CompanionClipboard={copyText:copyTextSafe};
}
function copyExternalUrl(url,container=null){
  return copyTextSafe(url,container);
}
function showExternalUrlFallback(url){
  if(typeof document==='undefined'||!document.body)return;
  const existing=document.getElementById('externalUrlDialog');
  const dialog=existing||document.createElement('dialog');
  if(!existing){
    dialog.id='externalUrlDialog';
    dialog.className='external-url-dialog';
    dialog.addEventListener('click',ev=>{if(ev.target===dialog)dialog.close();});
    document.body.appendChild(dialog);
  }
  dialog.innerHTML=`<div class="external-url-dialog-card">
    <header><strong>外部原文链接</strong><button type="button" class="button small" data-ext-close aria-label="关闭">关闭</button></header>
    <p>当前宿主安全沙箱限制直接弹出新标签页，请复制下方链接在浏览器地址栏打开：</p>
    <input type="text" readonly value="${escapeHTML(url)}" aria-label="外部链接地址">
    <div class="external-url-dialog-actions"><button type="button" class="button primary small" data-ext-copy>复制链接</button></div>
  </div>`;
  dialog.querySelector('[data-ext-close]')?.addEventListener('click',()=>dialog.close());
  dialog.querySelector('[data-ext-copy]')?.addEventListener('click',async()=>{
    const ok=await copyExternalUrl(url,dialog);
    toast(ok?'已复制原文链接，粘贴到地址栏即可打开':'请全选上方链接按 Ctrl+C 复制');
    if(ok)dialog.close();
  });
  if(!dialog.open&&typeof dialog.showModal==='function')dialog.showModal();
  const input=dialog.querySelector('input');
  try{input?.focus?.({preventScroll:true});}catch{input?.focus?.();}
  input?.select?.();
}
function openExternalUrl(url,triggerEl){
  const safe=typeof url==='string'&&/^https?:\/\//i.test(url.trim())?url.trim():'';
  if(!safe)return false;
  if(!isPopupSandboxed()){
    window.open?.(safe,'_blank','noopener,noreferrer');
    return true;
  }
  void copyExternalUrl(safe).then(copied=>{
    if(copied){
      toast('当前宿主沙箱限制直接弹出新标签页，已自动复制原文链接，粘贴到浏览器地址栏即可打开');
      if(triggerEl&&triggerEl.isConnected&&!triggerEl.querySelector?.('img,strong')){
        if(!triggerEl.dataset.extOrigLabel)triggerEl.dataset.extOrigLabel=triggerEl.textContent||'';
        triggerEl.textContent='已复制链接 ✓';
        clearTimeout(triggerEl._extCopyTimer);
        triggerEl._extCopyTimer=setTimeout(()=>{
          if(triggerEl.isConnected&&triggerEl.dataset.extOrigLabel){
            triggerEl.textContent=triggerEl.dataset.extOrigLabel;
          }
        },2200);
      }
    }else{
      showExternalUrlFallback(safe);
    }
  });
  return true;
}
window.CompanionExternalLink={open:openExternalUrl,isPopupSandboxed};
document.addEventListener('click',event=>{
  const el=event.target.closest('button,a');if(!el)return;
  if(el.dataset.helpCopy&&el.closest('.help-address')){void copyHelpValue(el);return;}
  if(el.matches?.('a[target="_blank"][href]')&&!event.defaultPrevented&&event.button===0
      &&!event.metaKey&&!event.ctrlKey&&!event.shiftKey&&!event.altKey){
    const href=el.getAttribute('href')||'';
    if(/^https?:\/\//i.test(href.trim())&&isPopupSandboxed()){
      event.preventDefault();
      openExternalUrl(href.trim(),el);
      return;
    }
  }
  if(el.dataset.extCardRoute){
    event.preventDefault();
    const row=el.closest?.('[data-ext-theme-sync]');
    const themeSyncFlag=el.dataset.extThemeSync??row?.dataset?.extThemeSync;
    const supportsThemeSync=themeSyncFlag!=='0';
    navigateExtensionRoute(el.dataset.extCardRoute,{
      id:el.dataset.extCardId||'',
      supportsThemeSync,
      triggerEl:el,
    });
    return;
  }
  if(el.dataset.mcHintAction&&window.CompanionMemoryCompanionHint?.handleAction){
    if(!el.closest('#memoryWorkspace')&&!el.closest('.setup-shell')){
      event.preventDefault();
      void window.CompanionMemoryCompanionHint.handleAction(el.dataset.mcHintAction,{
        onUpdate:()=>renderShellSide(),
        notify:message=>{if(message)toast(message);},
      });
      return;
    }
  }
  if(el.hasAttribute('data-agenda-regenerate-plan')){
    event.preventDefault();
    void product.regenerateSchedule?.({mode:'daily',refresh:true}).then(outcome=>{
      if(outcome?.message&&!outcome.stale)toast(outcome.message);
    });
    return;
  }
  if(el.hasAttribute('data-sleep-schedule-jump')){
    event.preventDefault();
    if(typeof window.CompanionSettingJump==='function'){
      window.CompanionSettingJump({group:'life',section:'sleep',field:'sleep_enabled'});
    }else{
      navigate('life','diary');
    }
    return;
  }
  if(el.hasAttribute('data-profile-avatar-remove')){
    event.preventDefault();setProfileAvatar('');toast('头像已移除，保存角色档案后生效');return;
  }
  if(el.hasAttribute('data-state-open-home-settings')){window.CompanionStatePage?.openSettings?.(el);return;}
  if(el.hasAttribute('data-content-works')){loadContentWorks();return;}
  if(el.hasAttribute('data-maint-open-patrol')){navigate('manage','maintenance','patrol');return;}
  if(el.dataset.identitySettings){
    event.preventDefault();
    const routeTarget=el.dataset.go
      ?{next:el.dataset.go,tab:el.dataset.lifeTarget||el.dataset.manage,subtab:el.dataset.manageSubtab||''}
      :null;
    if(routeTarget){
      navigate(routeTarget.next,routeTarget.tab,routeTarget.subtab);
      requestAnimationFrame(()=>openIdentitySettings(el.dataset.identitySettings));
    }else openIdentitySettings(el.dataset.identitySettings);
    return;
  }
  if(el.dataset.taskSettingsKind){event.preventDefault();openTokenTaskSettings(el.dataset.taskSettingsKind);return;}
  if(arrangementDraft&&handleRoomEditorClick(el))return;
  if(el.dataset.expressionModule){activateExpressionModule(el.dataset.expressionModule);return;}
  if(el.matches('a[href^="#"]')&&!el.target&&!el.hasAttribute('download')){
    const hash=el.getAttribute('href').slice(1),[next,tab,subtab]=hash.split('/');
    if(['life','manage','people','memories','library','activities'].includes(next)){
      event.preventDefault();navigate(next,tab,subtab);return;
    }
    if(scrollToPageAnchor(hash)){event.preventDefault();return;}
  }
  if(el.dataset.personaGuideToggle!==undefined){
    setPersonaGuideOpen(!personaGuideOpen);
    return;
  }
  if(el.dataset.personaGuideClose!==undefined){
    setPersonaGuideOpen(false,{focusTrigger:true});
    return;
  }
  if(el.dataset.personaGuidePick){
    const nextMode=el.dataset.personaGuidePick;
    if(nextMode===personaRecreationMode){
      setPersonaGuideOpen(false,{focusTrigger:true});
    }else{
      switchPersonaMode(nextMode,'[role="tab"][data-persona-recreation="'+nextMode+'"]');
    }
    return;
  }
  if(el.dataset.personaRecreation){
    switchPersonaMode(el.dataset.personaRecreation,'[data-persona-recreation="'+el.dataset.personaRecreation+'"]');
    return;
  }
  if(el.dataset.personaSwitch){
    switchPersonaMode(el.dataset.personaSwitch,'[data-persona-switch="'+el.dataset.personaSwitch+'"]');
    return;
  }
  if(el.dataset.selfPane){
    const pane=el.dataset.selfPane;
    if(!['profile','relationship','questionnaire','knowledge'].includes(pane))return;
    if(route==='manage'&&manageTab==='governance'&&selfPane===pane){el.focus({preventScroll:true});return;}
    navigate('manage','governance',pane);
    requestAnimationFrame(()=>document.getElementById('self-tab-'+pane)?.focus({preventScroll:true}));
    return;
  }
  if(el.dataset.selfFocus){
    const section=el.dataset.selfFocus;
    if(!SELF_PROFILE_SECTIONS.some(([id])=>id===section))return;
    navigate('manage','governance','profile');
    requestAnimationFrame(()=>{
      selectSelfProfileSection(section);
      const target=document.getElementById('selfChapterIntro')||document.getElementById('roleProfileConfigWorkspace');
      const reduced=state.reduceMotion||matchMedia('(prefers-reduced-motion: reduce)').matches||document.documentElement?.dataset?.motion==='off';
      target?.scrollIntoView({block:'start',behavior:reduced?'instant':'smooth'});
    });
    return;
  }
  if(el.dataset.roleProfileOrganizeJump){
    navigate('manage','governance','profile');
    requestAnimationFrame(()=>{
      const card=document.getElementById('selfProfileOrganizer');
      if(!card)return;
      const reduced=state.reduceMotion||matchMedia('(prefers-reduced-motion: reduce)').matches;
      card.scrollIntoView({behavior:reduced?'instant':'smooth',block:'start'});
    });
    return;
  }
  if(el.dataset.perceptionConfig){
    const id=`config-${el.dataset.perceptionConfig}`;
    if(!perceptionToc.some(([section])=>section===id))return;
    closeDetail();navigate('manage','perception');
    requestAnimationFrame(()=>activatePerceptionTab(id,{scroll:true}));
    return;
  }
  if(el.dataset.memoryRoute){
    chooseMemoryRoute(el.dataset.memoryRoute);
    return;
  }
  if(el.dataset.outputMode){activateOutputPreview(el.dataset.outputMode);return;}
  if(el.dataset.outputTab){activateOutputTab(el.dataset.outputTab);return;}
  if(el.dataset.outputOpen){activateOutputTab(el.dataset.outputOpen,{focus:true,scroll:true});return;}
  /* QQ 空间拓展区块。快捷定位是纯前端只读跳转，不阻塞在途动作；
     其余动作各有自己的在途与重画逻辑（见 qzoneRun），这里只做转发。 */
  if(el.dataset.qzoneJumpSection||el.dataset.qzoneJumpField){
    qzoneJumpToSetting({
      section:el.dataset.qzoneJumpSection||'',
      field:el.dataset.qzoneJumpField||'',
      fallbackSection:el.dataset.qzoneJumpFallback||'',
    });
    return;
  }
  if(el.dataset.qzoneAction){qzoneClick(el);return;}
  if(el.dataset.manageJump){closeDetail();navigate('manage',el.dataset.manageJump);return;}
  if(el.dataset.expressionLifeTab){
    if(!['state','diary'].includes(el.dataset.expressionLifeTab))return;
    closeDetail();navigate('life',el.dataset.expressionLifeTab);return;
  }
  if(el.dataset.replySection){
    const section=el.dataset.replySection;
    const module=section==='voice'?'expression-voice':(['components','checks'].includes(section)?'expression-platform':'expression-text');
    replyPane=section;
    activateExpressionModule(module);
    if(!window.CompanionReplyPage?.selectSection?.(section))toast('回复设置尚未就绪，请稍后重试。');
    return;
  }
  if(el.dataset.configSection){document.getElementById('config-'+el.dataset.configSection)?.scrollIntoView({behavior:state.reduceMotion?'instant':'smooth',block:'start'});return;}
  if(el.dataset.perceptionSection){
    const target=document.getElementById('perception-'+el.dataset.perceptionSection);
    if(target){
      if(target.tagName==='DETAILS')target.open=true;
      const reduced=state.reduceMotion||window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches||['low','off'].includes(document.documentElement.dataset.motion);
      target.scrollIntoView({behavior:reduced?'instant':'smooth',block:'start'});
    }
    return;
  }
  if(el.hasAttribute('data-perception-close-single')){closePerceptionSingle();return;}
  if(el.hasAttribute('data-perception-open-group')){openPerceptionSingleGroup();return;}
  if(el.dataset.realityTab){selectRealitySection(el.dataset.realityTab);return;}
  if(el.dataset.perceptionFocus || el.dataset.perceptionTab){
    const id=el.dataset.perceptionFocus||el.dataset.perceptionTab;
    activatePerceptionTab(id,{scroll:true});
    if(el.dataset.modelTaskFocus)window.CompanionModelsPage?.focusTask?.(el.dataset.modelTaskFocus);
    return;
  }
  if(el.dataset.copyPerception||el.dataset.copyAddress){const input=document.getElementById(el.dataset.copyPerception?'perception-url-'+el.dataset.copyPerception:el.dataset.copyAddress);if(!input)return;const message=el.dataset.copyPerception?'配置地址已复制':'页面地址已复制';const copy=async()=>{const copied=await copyTextSafe(input.value,el.closest?.('dialog'));if(copied){toast(message);}else{input.focus();input.select();toast('地址已选中，请手动复制');}};copy();return;}
  if(el.dataset.builtinExtensionAction){runBundledExtensionAction(el.dataset.builtinExtension,el.dataset.builtinExtensionAction);return;}
  if(el.dataset.productProvider){showDetail('cap-'+el.dataset.productProvider);return;}
  if(el.dataset.productLife){showDetail(el.dataset.productLife==='sleep'?'sleep':'reading');return;}
  /* 各工作区的「重新读取」。这些按钮出现在「宿主还没接上」的提示旁边，
     点它就是重走一遍连接 + 重挂工作区，而不是刷新整页——
     刷新整页会连小屋的入场序列一起重播。 */
  if(el.dataset.workspaceRetry!==undefined){
    closeDetail();
    product.connect(onProductChanged);
    toast('正在重新读取…');
    return;
  }
  if(el.dataset.allGo){const [next,tab,subtab='']=el.dataset.allGo.split('|');navigate(next,tab,subtab);return;}
  if(el.dataset.allJump){const target=document.getElementById(el.dataset.allJump);if(target){target.open=true;target.scrollIntoView({behavior:'smooth',block:'start'});}return;}
  if(el.dataset.allFeatureReload!==undefined){allFeaturesState.error='';allFeaturesState.attempted=false;loadAllFeatures();return;}
  if(el.dataset.allFeatureSave!==undefined){saveAllFeatures();return;}
  if(el.dataset.allFeatureDomain!==undefined){allFeaturesState.domain=el.dataset.allFeatureDomain||'all';paintPanel();return;}
  if(el.dataset.allFeatureStatus!==undefined){allFeaturesState.status=el.dataset.allFeatureStatus||'all';paintPanel();return;}
  if(el.dataset.allFeatureClearFilter!==undefined){
    allFeaturesState.query='';
    const filterInput=document.querySelector('[data-all-feature-filter]');
    if(filterInput){filterInput.value='';filterInput.focus();}
    filterAllFeatures('');
    return;
  }
  if(el.dataset.allFeatureGlobalSearch!==undefined){
    openSearch(allFeaturesState.query||'');
    return;
  }
  if(el.dataset.allFeatureJumpSetting){
    const row=(allFeaturesState.extraRows||[]).find(item=>item.key===el.dataset.allFeatureJumpSetting);
    if(row?.jumpEntry)void openSearchSetting({entry:row.jumpEntry,location:row.jumpEntry.location||resolveSettingTarget(row.jumpEntry)});
    return;
  }
  if(el.dataset.allFeatureOpen){openAllFeatureDetail(el.dataset.allFeatureOpen,el.dataset.allFeatureOpenField||'');return;}
  if(el.dataset.allFeatureJump){const target=document.getElementById(el.dataset.allFeatureJump);if(target){target.open=true;target.scrollIntoView({behavior:'smooth',block:'start'});}return;}
  if(el.dataset.searchSuggestion){
    const input=$('#globalSearch');
    if(input){input.value=el.dataset.searchSuggestion;searchExpandedAll=false;renderSearch();input.focus();}
    return;
  }
  if(el.hasAttribute('data-search-show-all')){
    searchExpandedAll=true;renderSearch();return;
  }
  if(el.hasAttribute('data-search-clear-recent')){
    clearSearchRecent();renderSearch();$('#globalSearch')?.focus?.();return;
  }
  if(el.hasAttribute('data-search-inline-undo')){
    if(lastInlinePreferenceUndo?.undo){
      const undoLabel=lastInlinePreferenceUndo.label||'偏好';
      const fn=lastInlinePreferenceUndo.undo;
      lastInlinePreferenceUndo=null;
      fn();
      toast(`已撤销「${undoLabel}」切换`);
      if($('#searchDialog')?.open)renderSearch();
    }
    return;
  }
  if(el.hasAttribute('data-search-switch-full-view')){
    void product.setViewMode?.('full');
    clearSimplePrivateSearchBanner();
    toast('已切回完整视图，全部功能分区均已展开');
    return;
  }
  if(el.hasAttribute('data-search-dismiss-banner')){
    clearSimplePrivateSearchBanner();
    return;
  }
  if(el.dataset.openSearch!==undefined){openSearch();return;}
  if(el.dataset.openNavigation!==undefined){navigate('manage','all');return;}
  if(el.dataset.closeNavigation!==undefined){$('#navigationDialog').close();return;}
  if(el.dataset.navRoute){$('#navigationDialog').close();navigate(el.dataset.navRoute,el.dataset.navTab);return;}
  if(el.dataset.closeDetail!==undefined){closeDetail();return;}
  if(el.dataset.searchFilter){setSearchScope(el.dataset.searchFilter);return;}
  if(el.dataset.clearSearch!==undefined){$('#globalSearch').value='';searchExpandedAll=false;renderSearch();$('#globalSearch').focus();return;}
  if(el.dataset.closeSearch!==undefined){closeSearch({restoreFocus:true});return;}
  if(el.dataset.homeSection){goHomeSection(el.dataset.homeSection);return;}
  if(el.dataset.furniture){openFurniture(el.dataset.furniture);return;}
  if(el.dataset.routeBundleRetry!==undefined){
    void retryCurrentRoute();
    return;
  }
  if(el.dataset.locateFurniture){
    const item=stageFurnitureDirectory().find(item=>item.id===el.dataset.locateFurniture);if(!item?.station||!voxelController)return;
    if(voxelController.getState().storedFurniture.includes(item.station)){void openRoomEditorWhenReady(item.station);return;}
    goHomeSection('overview');voxelController.focus(item.station);toast('正在查看'+item.name+'，点击家具打开内容');return;
  }
  if(el.dataset.observation){
    if(!observationFilters.some(([id])=>id===el.dataset.observation))return;
    observationFilter=el.dataset.observation;$('#observationBody').innerHTML=observationContent();
    $$('[data-observation]').forEach(button=>{const active=button.dataset.observation===observationFilter;button.classList.toggle('active',active);button.setAttribute('aria-pressed',String(active));});icons();return;
  }
  if(el.dataset.furnitureFilter){furnitureFilter=el.dataset.furnitureFilter;updateFurnitureDirectory();return;}
  if(el.dataset.clearFurniture!==undefined){furnitureFilter='all';furnitureQuery='';$('[data-directory-search]').value='';updateFurnitureDirectory();return;}
  if(el.dataset.detail){showDetail(el.dataset.detail);return;}
  if(window.CompanionConfigTiers?.handleTierInteraction?.(el)){
    event.preventDefault();
    return;
  }
  if(el.dataset.go){
    const modelTabs=['fn','voice','image','search','laya','pricing','quota'];
    const outputTarget=el.dataset.outputTarget||'';
    const decisionView=el.dataset.decisionView||'';
    const contactView=el.dataset.contactView||'';
    const stateView=el.dataset.stateView||'';
    const stateField=el.dataset.stateField||'';
    const modelTabTarget=el.dataset.modelTabTarget||'';
    const understandingTabTarget=el.dataset.understandingTabTarget||'';
    const perceptionTabTarget=el.dataset.perceptionTabTarget||'';
    const anchorTarget=el.dataset.pageAnchor||'';
    const anchorFallback=el.dataset.pageAnchorFallback||'';
    const runPostNav=()=>{
      // 跨页导航已经回到页首，继续滚到配置区会把分区标签推到屏幕外。
      if(outputTarget)activateOutputTab(outputTarget,{focus:true});
      if(decisionView)requestAnimationFrame(()=>window.CompanionDecisionPage?.setView?.(decisionView));
      if(contactView)requestAnimationFrame(()=>{
        if(!window.CompanionContactPage?.selectView?.(contactView)){
          document.querySelector(`#contactWorkspace [data-view="${contactView}"]`)?.click();
        }
      });
      if(stateView)requestAnimationFrame(()=>window.CompanionStatePage?.openEditor?.(stateView,stateField));
      if(modelTabs.includes(modelTabTarget))requestAnimationFrame(()=>document.querySelector(`#modelWorkspace [data-model-tab="${modelTabTarget}"]`)?.click());
      if(understandingTabTarget)requestAnimationFrame(()=>window.CompanionUnderstandingPage?.select?.(el.dataset.understandingTabTarget||understandingTabTarget,{focus:true}));
      if(perceptionTabTarget)requestAnimationFrame(()=>activatePerceptionTab(perceptionTabTarget,{focus:true,scroll:true}));
      if(anchorTarget){
        if(anchorTarget==='main'){
          requestAnimationFrame(()=>scrollToPageAnchor('main'));
        }else if(typeof waitAndFocusTarget==='function'){
          const safeAnchor=globalThis.CSS?.escape?.(anchorTarget)||String(anchorTarget).replace(/["\\]/g,'\\$&');
          const safeFallback=anchorFallback?(globalThis.CSS?.escape?.(anchorFallback)||String(anchorFallback).replace(/["\\]/g,'\\$&')):'';
          const selector=safeFallback?`#${safeAnchor}, #${safeFallback}`:`#${safeAnchor}`;
          const jump=++tokenTaskSettingsJump;
          requestAnimationFrame(()=>{
            if(jump!==tokenTaskSettingsJump)return;
            if($$('[data-expression-panel]').some(panel=>panel.dataset.expressionPanel===anchorTarget)){
              activateExpressionModule(anchorTarget);
            }
            const rootSel=document.querySelector?.('#shellPanel:not([hidden])')?'#shellPanel':'#homeShell';
            waitAndFocusTarget({root:rootSel,selector,highlight:true},jump);
          });
        }else{
          requestAnimationFrame(()=>{if(!scrollToPageAnchor(anchorTarget)&&anchorFallback)scrollToPageAnchor(anchorFallback);});
        }
      }
    };
    const navResult=el.dataset.setupReplySection
      ?navigateToReplySection(el.dataset.go,el.dataset.lifeTarget||el.dataset.manage,
        el.dataset.manageSubtab,el.dataset.setupReplySection)
      :navigate(el.dataset.go,el.dataset.lifeTarget||el.dataset.manage,el.dataset.manageSubtab);
    if(navResult&&typeof navResult.then==='function'){
      navResult.then(allowed=>{if(allowed)runPostNav();});
    }else if(navResult!==false){
      runPostNav();
    }
    return;
  }
  if(el.dataset.life){navigate('life',el.dataset.life);return;}
  if(el.dataset.role){return;}
  if(el.dataset.weather){if(!weatherModes.some(item=>item.id===el.dataset.weather))return;state.weather=el.dataset.weather;syncEnvironment();if(!persist())toast('天气已切换；此环境仅保留至页面关闭');return;}
  if(el.dataset.voxelReset!==undefined){voxelController?.reset();return;}
  if(el.dataset.voxelRetry!==undefined){render();return;}
  if(el.dataset.voxelTour!==undefined){if(state.reduceMotion||window.matchMedia('(prefers-reduced-motion: reduce)').matches){toast('已开启减少动态效果，可手动旋转和点选家具');return;}voxelController?.toggleTour();return;}
  if(el.dataset.display){const key=el.dataset.display;if(!['largeText','reduceMotion'].includes(key))return;state[key]=!state[key];el.setAttribute('aria-checked',String(state[key]));updateAppearance();if(key==='reduceMotion')voxelController?.setReducedMotion(state.reduceMotion);persist();if(key==='largeText')window.CompanionProduct?.displayPreferencesChanged?.();return;}
  /* 跟随光照是外观维度，存在 product 侧（与主题同组键），不进 state。 */
  if(el.dataset.followLight!==undefined){const on=product.setFollowLight(!product.followLight());el.setAttribute('aria-checked',String(on));toast(on?'已开启：小屋进入夜晚时会自动切到深色主题':'已关闭：主题不再自动跟随');return;}
  if(el.dataset.libraryFilter){libraryFilter=el.dataset.libraryFilter;render();return;}
  if(el.dataset.memoryView){memoryView=el.dataset.memoryView;render();return;}
  /* === 外壳交互 ===
     点家具：面板换成它的说明、右栏换成它的状态、镜头飞过去。
     点左栏分区：面板换成配置编辑器，镜头不动。
     两者的状态都在 shell.js 里，这里只做转发。 */
  if(el.dataset.vitalityRefresh!==undefined){
    void product.refreshProactiveVitality?.({force:true});
    return;
  }
  if(el.dataset.shellFurniture){
    /* 再点一次同一件 = 取消选中，回到全景与总览面板。 */
    const same=window.CompanionShell?.furniture===el.dataset.shellFurniture;
    void Promise.resolve(chooseFurniture(same?null:el.dataset.shellFurniture)).then(ok=>{
      if(ok&&same)voxelController?.focus?.('overview');});
    return;
  }
  if(el.dataset.shellView){
    navigate('life',el.dataset.shellView);return;
  }
  /* 小屋退到背景时点它 = 回到首页。缩略态下整个小屋区都是返回入口，
     不要求用户去点那个小按钮。 */
  if(el.closest('#stageScene')&&window.CompanionShell?.section){
    backHome();
    return;
  }
  if(el.dataset.shellHome!==undefined){
    void Promise.resolve(backHome()).then(ok=>{if(ok)voxelController?.focus?.('overview');});
    return;
  }
  if(el.dataset.shellSection){
    chooseSection(el.dataset.shellSection);
    return;
  }
  if(el.dataset.manageTab){
    navigate('manage',el.dataset.manageTab);
    return;
  }
  if(el.dataset.actionCepJump!==undefined){
    const jumped=window.CompanionCepAuthorization?.focusPending?.();
    if(!jumped){
      const ws=$('#cepAuthorizationWorkspace');
      if(ws){
        const reduced=state.reduceMotion||matchMedia('(prefers-reduced-motion: reduce)').matches;
        ws.scrollIntoView?.({behavior:reduced?'auto':'smooth',block:'start'});
        ws.classList?.remove?.('is-cep-focus-pulse');
        void ws.offsetWidth;
        ws.classList?.add?.('is-cep-focus-pulse');
        window.setTimeout(()=>ws.classList?.remove?.('is-cep-focus-pulse'),1700);
      }
    }
    return;
  }
  if(el.dataset.albumPage!==undefined){showDetail('album');return;}
  if(el.dataset.capAction){const [key,action]=el.dataset.capAction.split(':');if(!capabilities.some(c=>c[0]===key)||state.modules[key]==='planned')return;state.modules[key]=({pause:'paused',enable:initial.modules[key],restore:initial.modules[key],remove:'removed'})[action]||state.modules[key];saved('本地预览状态已更新，真实插件配置未改变');refreshHomeCapabilities();showDetail('cap-'+key);return;}
  if(el.dataset.toggleActivity!==undefined){state.activityPaused=!state.activityPaused;saved(state.activityPaused?'示例活动已暂停，阅读位置保留':'示例活动已继续');render();showDetail('activity-reading');return;}
  if(el.dataset.searchResult!==undefined){
    const expPreview=event.target?.closest?.('[data-search-exp-preview]');
    if(expPreview){
      event.preventDefault();
      event.stopPropagation();
      const previewPath=expPreview.dataset.searchExpPreview||'';
      closeSearch({restoreFocus:false,immediate:true});
      if(previewPath&&window.CompanionExperiencePresets?.openExperiencePresetDialog){
        void window.CompanionExperiencePresets.openExperiencePresetDialog('natural_upgraded',{field:previewPath})
          .then(outcome=>{if(outcome?.message)toast(outcome.message);});
      }
      return;
    }
    const inlineToggle=event.target?.closest?.('[data-search-inline-toggle]');
    if(inlineToggle){
      event.preventDefault();
      event.stopPropagation();
      const actId=inlineToggle.dataset.searchInlineToggle;
      if(actId&&runSafeInlinePreference(actId))renderSearch();
      return;
    }
    const result=visibleSearchResults[Number(el.dataset.searchResult)];
    if(result)recordSearchRecent(result);
    if(result?.kind==='action'){
      runSearchQuickAction(result.action);
      return;
    }
    const opensDetail=Boolean(
      (result?.kind==='page'&&!result.data?.[3])
      ||(result?.kind==='setting'&&(
        (result.location?.nativeExtension&&!result.location.nativeExtension.inline)
        ||result.location?.nativeConfig
        ||result.location?.compatibility
        ||result.location?.openExperiencePreset
        ||result.location?.openBrandIcon
      ))
    );
    closeSearch({restoreFocus:false,immediate:opensDetail});
    if(result?.kind==='setting')void openSearchSetting(result);
    else if(result?.kind==='page')void openSearchPage(result.data);
    return;
  }
  if(el.dataset.confirmReset!==undefined){state=structuredClone(initial);persist();libraryFilter='all';memoryView='list';observationFilter='records';furnitureFilter='all';furnitureQuery='';navigate('life');toast('已恢复初始预览');return;}
  if(el.dataset.export!==undefined){const blob=new Blob([JSON.stringify({kind:'ui-preview-only',version:2,configSnapshotVersion:configSnapshot.version,configSource:configSnapshot.source,settings:state},null,2)],{type:'application/json;charset=utf-8'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='陪伴拓展页V2-脱敏设置.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);toast('已导出预览设置');}
});
document.addEventListener('change',event=>{
  const el=event.target;
  if(arrangementDraft&&handleRoomEditorChange(el))return;
  if(el.dataset.allFeatureToggle!==undefined){
    const group=el.dataset.allFeatureGroup;
    const field=el.dataset.allFeatureField;
    allFeaturesState.draft[group][field]=el.checked;
    const rowEl=el.closest?.('.all-feature-row');
    if(rowEl){
      rowEl.classList.toggle('is-on',el.checked);
      rowEl.classList.toggle('is-off',!el.checked);
      rowEl.classList.toggle('is-dirty',allFeatureDirty(group,field,el.checked));
      const stateEl=rowEl.querySelector?.('.all-feature-state');
      if(stateEl)stateEl.textContent=el.checked?'已开启':'已关闭';
    }
    const board=allFeatureBoardGroups();
    const allRows=board.flatMap(g=>g.rows);
    const enabledCount=allRows.filter(allFeatureRowIsOn).length;
    const disabledCount=allRows.length-enabledCount;
    const dirtyCount=allFeatureDirtyCount();
    const onCard=document.querySelector('.all-functions-summary-card.is-on b');
    if(onCard)onCard.textContent=`${enabledCount} / ${allRows.length}`;
    const summaryCards=document.querySelectorAll('.all-functions-summary-card');
    if(summaryCards[1]){
      const dirtyB=summaryCards[1].querySelector('b');
      const dirtySmall=summaryCards[1].querySelector('small');
      if(dirtyB)dirtyB.textContent=String(dirtyCount);
      if(dirtySmall)dirtySmall.textContent=dirtyCount?'保存后按作用域写入':'与已保存一致';
    }
    const enChip=document.querySelector('[data-all-feature-status="enabled"] small');
    const disChip=document.querySelector('[data-all-feature-status="disabled"] small');
    if(enChip)enChip.textContent=String(enabledCount);
    if(disChip)disChip.textContent=String(disabledCount);
    updateAllFeatureSaveState();
    return;
  }
  if(el.matches?.('[data-role-window]')){
    const changing=el.value?product.choose(el.value,product.selection().role_id):product.clearWindow();
    void changing.then(ok=>{if(!ok)updateRoleContext();});
    return;
  }
  /* 发说说的主题与场景：都是「选择」而不是「输入」，所以走 change。
     换主题后当前场景可能不属于新主题，这里重新对齐一次（不合法就自动选第一个），
     再重画——重画是这个页面唯一的出口，界面必须等于状态。 */
  if(el.matches('[data-qzone-images]')){void qzoneChooseImages(el.files);return;}
  if(el.dataset.qzoneTopic==='publish'){
    const topic=qzoneTopicTopics().find(item=>item.id===el.value);
    if(topic){
      qzoneState.publishTopic=topic.id;
      qzoneSyncPublishSelection();
      paintQzone();
    }
    return;
  }
  if(el.dataset.qzoneScene==='publish'){
    const scenes=qzoneTopicScenes(qzoneTopic()).map(scene=>scene.id);
    if(scenes.includes(el.value))qzoneState.publishScene=el.value;
    paintQzone();
    return;
  }
  if(el.matches('[data-scene-time]')&&(el.value==='auto'||sceneTimes.some(item=>item[0]===el.value))){
    state.sceneMode=el.value==='auto'?'auto':'manual';
    if(state.sceneMode==='auto')state.scene=window.CompanionHomeEnvironment?.sceneForTime(Date.now(),product.data.state,product.data.life)||state.scene;
    else state.scene=el.value;
    syncEnvironment();if(!persist())toast('时段偏好已切换；此环境仅保留至页面关闭');
  }
});
document.addEventListener('paste',event=>{
  if(!event.target.closest?.('#actionQzoneBody'))return;
  const files=Array.from(event.clipboardData?.files||[]).filter(file=>file.type.startsWith('image/'));
  if(!files.length)return;
  event.preventDefault();void qzoneChooseImages(files);
});
document.addEventListener('input',event=>{
  const el=event.target;
  if(el.dataset.allFeatureFilter!==undefined){if(!event.isComposing)scheduleAllFeatureFilter(el.value);return;}
  /* QQ 空间的草稿只在这里同步进状态：动作结束后整块重画，正文才不会丢。 */
  if(el.dataset.qzoneDraft==='publish'){qzoneState.publishDraft=el.value;qzoneCounts();}
  if(el.dataset.qzoneDraft==='reply'){qzoneState.replyDraft=el.value;qzoneState.replyDraftFor=Number(el.dataset.qzonePost);qzoneCounts();}
  /* 日程建议的回执框：输入同步进状态（重画后还在），并即时更新确认按钮。 */
  if(el.dataset.qzoneReceipt!==undefined){qzoneState.suggestionReceiptDraft=el.value;qzoneSuggestionInput();}
  if(el.dataset.qzoneResult!==undefined){qzoneState.suggestionResultRefDraft=el.value;qzoneSuggestionInput();}
  if(el.dataset.directorySearch!==undefined){furnitureQuery=el.value.trim();updateFurnitureDirectory();}
  if(el.dataset.memorySearch!==undefined){
    /* 记忆检索原来打在一个已删除的 #memoryList 上——那是示例记录列表。
       现在转发给记忆工作区自己的检索框，由它去查真实端点。 */
    const target=$('#memoryWorkspace input[type="search"]');
    if(target){target.value=el.value;target.dispatchEvent(new Event('input',{bubbles:true}));}
  }
});
document.addEventListener('compositionend',event=>{
  const el=event.target;
  if(el?.dataset?.allFeatureFilter!==undefined)filterAllFeatures(el.value);
});
document.addEventListener('submit',event=>{
  /* 这里原先有三个「保存到预览」的表单处理器：示例日记、示例便签、示例
     反馈，都写进 localStorage 并提示「已保存」。真实内容的保存走各工作区
     （life 工作区的日记、记忆工作区的修订），所以这三个已随示例一起删除。
     弹窗里现在不会有 data-form 表单，保留这条兜底防止未捕获的提交刷新页面。 */
  const form=event.target;if(!form.dataset.form)return;event.preventDefault();
});
$('#detailDialog').addEventListener('close',()=>{identityDialogMount?.unmount?.();identityDialogMount=null;allFeatureDialogMount?.unmount?.();allFeatureDialogMount=null;const nativeHost=$('#dialogContent').querySelector('[data-native-extension-host]');if(nativeHost)window.CompanionNativeExtensionPanel?.unmount(nativeHost);const d=$('#detailDialog');const finishClasses=()=>{if(detailCloseTimer){clearTimeout(detailCloseTimer);detailCloseTimer=0;}if(!d.open)d.classList.remove('detail-dialog-settings','detail-dialog-native-extension');};const reduced=document.documentElement?.dataset?.motion==='off'||document.body?.classList?.contains?.('reduce-motion')||window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;if(reduced){finishClasses();}else{if(detailCloseTimer)clearTimeout(detailCloseTimer);d.addEventListener('transitionend',event=>{if(event.target===d&&event.propertyName==='transform'&&!d.open)finishClasses();},{once:true});detailCloseTimer=setTimeout(finishClasses,260);}if(dialogReturnFocus?.isConnected)dialogReturnFocus.focus({preventScroll:true});else if(dialogReturnFurniture)document.querySelector('[data-furniture="'+dialogReturnFurniture+'"]')?.focus({preventScroll:true});else document.querySelector('[data-detail="'+lastDetail+'"]')?.focus({preventScroll:true});});
$('#detailDialog').addEventListener('click',event=>{if(event.target!==event.currentTarget)return;const r=event.currentTarget.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)closeDetail();});
$('#searchDialog')?.addEventListener?.('cancel',event=>{
  event.preventDefault();
  if(isSearchComposing)return;
  const input=$('#globalSearch');
  if(input&&String(input.value||'').length>0){
    input.value='';
    searchExpandedAll=false;
    renderSearch();
    input.focus?.();
    return;
  }
  closeSearch({restoreFocus:true});
});
$('#searchDialog')?.addEventListener?.('click',event=>{if(event.target===event.currentTarget){const r=event.currentTarget.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)closeSearch({restoreFocus:true});}});
$('#searchDialog')?.addEventListener?.('keydown',handleGlobalSearchKeydown);
$('#searchButton').addEventListener('click',openSearch);
/* 缩略态下点小屋 = 回到首页。单独绑一个监听而不是靠 document 上的委托：
   委托那层开头会 closest('button,a') 过滤，而小屋区里没有按钮，
   落在 .room-stage 上的点击在那里就被丢掉了。 */
$('#stageScene')?.addEventListener('click',event=>{
  if(event.target.closest('button, a, select, input, label'))return;
  if(window.CompanionShell?.section)backHome();
});
/* 键盘可达：缩略态的小屋要能 Tab 到并按 Enter 返回。
   canvas 本身不可聚焦，所以给容器加 tabindex 与键盘处理。 */
$('#stageScene')?.addEventListener('keydown',event=>{
  if(event.target!==event.currentTarget)return;
  if(!window.CompanionShell?.section)return;
  if(event.key==='Enter'||event.key===' '){event.preventDefault();backHome();}
});
/* 重置入口随页脚一起去掉了，但 data-confirmReset 的委托处理还在
   （详情弹窗里仍会走到）。这里只在按钮存在时才绑，不硬取节点——
   硬取一个不存在的节点会在启动时抛错，整个页面脚本都不再执行。 */
$('#resetButton')?.addEventListener('click',()=>showDetail('reset'));
$('#globalSearch').addEventListener('compositionstart',()=>{isSearchComposing=true;});
$('#globalSearch').addEventListener('input',event=>{if(isSearchComposing||event.isComposing)return;searchExpandedAll=false;scheduleSearchRender();});
$('#globalSearch').addEventListener('compositionend',()=>{isSearchComposing=false;clearTimeout(searchRenderTimer);searchRenderTimer=0;searchExpandedAll=false;renderSearch();});
document.addEventListener('keydown',event=>{
  if(arrangementDraft&&handleRoomEditorKey(event))return;
  const personaTab=event.target.closest?.('[role="tab"][data-persona-recreation]');
  if(personaTab&&['ArrowRight','ArrowLeft','Home','End'].includes(event.key)){
    const tabs=$$('.persona-bar-switch [role="tab"][data-persona-recreation]');
    const index=tabs.indexOf(personaTab);
    if(index>=0&&tabs.length){
      event.preventDefault();
      const next=event.key==='Home'?0:event.key==='End'?tabs.length-1
        :(index+(event.key==='ArrowRight'?1:tabs.length-1))%tabs.length;
      const mode=tabs[next].dataset.personaRecreation;
      switchPersonaMode(mode,'[role="tab"][data-persona-recreation="'+mode+'"]');
    }
    return;
  }
  const selfTab=event.target.closest?.('[role="tab"][data-self-pane]');
  if(selfTab&&['ArrowRight','ArrowLeft','Home','End'].includes(event.key)){
    const tabs=$$('.deck-tabs [data-self-pane]');
    const index=tabs.indexOf(selfTab);
    if(index>=0&&tabs.length){
      event.preventDefault();
      const next=event.key==='Home'?0:event.key==='End'?tabs.length-1
        :(index+(event.key==='ArrowRight'?1:tabs.length-1))%tabs.length;
      const pane=tabs[next].dataset.selfPane;
      navigate('manage','governance',pane);
      requestAnimationFrame(()=>document.getElementById('self-tab-'+pane)?.focus({preventScroll:true}));
    }
    return;
  }
  const outputTab=event.target.closest?.('[data-output-mode],[data-output-tab]');
  if(outputTab&&['ArrowRight','ArrowLeft','Home','End'].includes(event.key)){
    const preview=outputTab.hasAttribute('data-output-mode');
    const tabs=preview?$$('[data-output-mode]'):$$('[data-output-tab]');
    const index=tabs.indexOf(outputTab);
    if(index>=0&&tabs.length){
      event.preventDefault();
      const next=event.key==='Home'?0:event.key==='End'?tabs.length-1
        :(index+(event.key==='ArrowRight'?1:tabs.length-1))%tabs.length;
      if(preview)activateOutputPreview(tabs[next].dataset.outputMode,{focus:true});
      else activateOutputTab(tabs[next].dataset.outputTab,{focus:true});
    }
    return;
  }
  const expressionTab=event.target.closest?.('[role="tab"][data-expression-module]');
  if(expressionTab&&['ArrowRight','ArrowLeft','Home','End'].includes(event.key)){
    const tabs=$$('[role="tab"][data-expression-module]');
    const index=tabs.indexOf(expressionTab);
    if(index>=0&&tabs.length){
      event.preventDefault();
      const next=event.key==='Home'?0:event.key==='End'?tabs.length-1
        :(index+(event.key==='ArrowRight'?1:tabs.length-1))%tabs.length;
      activateExpressionModule(tabs[next].dataset.expressionModule,{focus:true});
    }
    return;
  }
  const perceptionTab=event.target.closest?.('[role="tab"][data-perception-tab]');
  if(perceptionTab&&['ArrowRight','ArrowLeft','Home','End'].includes(event.key)){
    const tabs=$$('.perception-config-nav [data-perception-tab]').filter(tab=>!tab.hidden);
    const index=tabs.indexOf(perceptionTab);
    if(index>=0&&tabs.length){
      event.preventDefault();
      const next=event.key==='Home'?0:event.key==='End'?tabs.length-1
        :(index+(event.key==='ArrowRight'?1:tabs.length-1))%tabs.length;
      activatePerceptionTab(tabs[next].dataset.perceptionTab,{focus:true});
    }
    return;
  }
  const memoryTab=event.target.closest?.('[role="tab"][data-memory-route]');
  if(memoryTab&&['ArrowRight','ArrowLeft','Home','End'].includes(event.key)){
    const tabs=$$('.memory-route-tabs [data-memory-route]');
    const index=tabs.indexOf(memoryTab);
    if(index>=0&&tabs.length){
      event.preventDefault();
      const next=event.key==='Home'?0:event.key==='End'?tabs.length-1
        :(index+(event.key==='ArrowRight'?1:tabs.length-1))%tabs.length;
      chooseMemoryRoute(tabs[next].dataset.memoryRoute);
    }
    return;
  }
  if(event.key==='Escape'&&personaGuideOpen
     &&!$('#searchDialog')?.open&&!$('#detailDialog')?.open&&!$('#navigationDialog')?.open){
    if(event.defaultPrevented||event.target?.closest?.('dialog')||document.querySelector('dialog[open]'))return;
    const strip=document.getElementById('persona-helper-strip');
    if(strip&&!strip.hidden){
      event.preventDefault();
      setPersonaGuideOpen(false,{focusTrigger:true});
      return;
    }
  }
  /* Esc：从配置分区回到小屋。只在没有原生弹窗打开且事件未被弹窗消费时接管——
     搜索、详情、导航、预设对比等 <dialog> 自己的 Esc 关闭优先，
     否则用户按 Esc 想关弹窗，结果连配置页一起退掉。 */
  if(event.key==='Escape'&&window.CompanionShell?.section
     &&!event.defaultPrevented&&!event.target?.closest?.('dialog')&&!document.querySelector('dialog[open]')){
    event.preventDefault();backHome();return;
  }
  if((event.metaKey||event.ctrlKey)&&event.key.toLowerCase()==='k'){event.preventDefault();const dlg=$('#searchDialog');if(!dlg?.open||dlg.classList?.contains?.('is-closing'))openSearch();else closeSearch({restoreFocus:true});return;}
  if(event.key==='/'&&!event.ctrlKey&&!event.metaKey&&!event.altKey&&!event.isComposing&&event.keyCode!==229
     &&!document.querySelector('dialog[open]')){
    const t=event.target;
    const tag=String(t?.tagName||'').toUpperCase();
    const editable=tag==='INPUT'||tag==='TEXTAREA'||tag==='SELECT'||Boolean(t?.isContentEditable)||Boolean(t?.closest?.('input,textarea,select,[contenteditable=""],[contenteditable="true"]'));
    if(!editable){event.preventDefault();openSearch();}
  }
});
window.addEventListener('hashchange',syncFromHash);
window.addEventListener('popstate',syncFromHash);
/* 状态页打开功能图块后把地址栏对齐（它自己不知道路由，只发一个事件）。 */
window.addEventListener('companion:state-route',()=>{if(route==='life'&&lifeTab==='state')restoreNavigationPath();});
/* 切标签页回来时重启帧循环——但只有在首页才重启。
   无条件写 setActive(!document.hidden) 会在小屋已退到缩略态时
   把它重新唤醒，等于白付一场渲染。 */
document.addEventListener('visibilitychange',()=>{
  const away=Boolean(window.CompanionShell?.section);
  voxelController?.setActive?.(!document.hidden&&!away&&!window.CompanionRoomAnimation?.opened);
  if(document.hidden)entranceHandle?.skip();
  else if(!stageMounted&&!litePerformanceMode&&!arrangementDraft)mountStage();
  if(litePerformanceMode){
    renderHomeEnvironment();
    // A home panel opened or changed while hidden has no current sidebar to refresh yet.
    if(!document.hidden)renderShellSide();
  }
  if(document.hidden){clearTimeout(homeAgendaClockTimer);homeAgendaClockTimer=null;}
  else{refreshHomeAgendaClock(true);armHomeAgendaClock();}
});
document.addEventListener('companion:cottage-return',event=>{
  closeDetail();
  const detail=event?.detail;
  const deepLink=parseCepDeepLinkParams(detail);
  if(deepLink){
    void openCepDeepLink(deepLink);
    return;
  }
  goHomeSection('overview');
  if(voxelController)voxelController.reset?.();
});
/* 先接桥，再渲染。
 *
 * 反过来的话，首次 render() → renderShell() → paintPanel() → mountPanelWorkspaces()
 * 会在 probeHost() 之前就把当前路由的子页面挂上，它们立刻发请求、于是在桥
 * 还没就位时各自去拉一次 SDK。虽然各页现在都会等桥，但那样每个子页面都要
 * 自己经历一次「等」，而且等待窗口里界面上是「正在读取…」。
 *
 * probeHost() 不 await：它内部是异步的，这里不能阻塞首屏渲染。它先跑只是
 * 为了尽早启动 whenBridgeReady()，让 SDK 的加载与 render 的 DOM 工作在
 * 同一段时间里并行。桥到位后它自己会回调 render() 重画一遍。 */
probeHost();
syncFromHash();
armHomeAgendaClock();
/* The split-asset layout keeps Home scripts minimal and loads route bundles on demand.
   Re-render when subpage modules register via companion:modules-ready (skipped on idle Home). */
window.addEventListener("companion:modules-ready", () => {
  const onHome = route === 'life' && !window.CompanionShell?.section && !window.CompanionShell?.view
    && ['home', 'directory', 'observation'].includes(lifeTab);
  if (onHome) {
    window.CompanionRoomAnimation?.sync?.();
  } else if (!routeBundleRenderSuppressed) {
    try { render(); } catch (error) { console.warn("[CompanionV2] 页面模块补载后重绘失败", error); }
  }
  scheduleSearchCatalogWarm();
  void refreshCepPendingBadge(false);
});
