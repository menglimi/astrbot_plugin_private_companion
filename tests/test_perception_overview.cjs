"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const source = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/perception-overview.js"), "utf8");
const styles = fs.readFileSync(path.resolve(__dirname, "../pages/陪伴小屋/semantic-page.css"), "utf8");
const fixedNow = new Date("2026-10-01T10:00:00Z");
class FixedDate extends Date {
  constructor(...args) { super(...(args.length ? args : [fixedNow])); }
  static now() { return fixedNow.getTime(); }
}

function harness({windowKind="private",balanceSource=null,runtimeWeatherState="available",mihomeEnabled=true,balanceEnabled=true,automaticAllowed=true,balanceConfigured=false,balanceResponse=null,otherInjections=[{label:"参考资料",detail:"本轮加入 1 项"}],recallEnabled=true,recallEntries=[{local_time:"17:42",withdrawn_at:"2026-10-01T09:42:00Z",author:"user-1",text:"周末去公园走走"}],imageTask=true,imageProviderId="image-live",imagePreferred=null,huaweiBound=false,huaweiLatest=null,mobileHealthSnapshots=null,materialPool={state:"ready",checked_at:"2026-10-01T09:50:00Z",count:2,items:[{title:"AI 早报一",detail:"摘要一",note:"橘鸦 AI 早报",captured_at:"2026-10-01T09:50:00Z"},{title:"AI 早报二",detail:"摘要二",note:"橘鸦 AI 早报",captured_at:"2026-10-01T09:48:00Z"}]},contactDates=[{calendar:"gregorian",month:10,day:3,label:"相识纪念日"}],contactLookaheadDays=3}={}) {
  let listener = null, intervalCallback = null, cleared = false, requested = [], bridgeRequests = [];
  const runtimeQueries = [];
  const failedRequests = new Set(), tabActivations = [], focused = [];
  const currentBalance = balanceResponse || (balanceConfigured
    ? {configured:true,available:true,provider:"newapi",provider_label:"NewAPI",currency_label:"额度",
      amount:"123.45",observed_at:"2026-10-01T09:59:00Z",state:"available"}
    : {configured:false,available:false,provider:"newapi",provider_label:"NewAPI",currency_label:"额度",
      amount:null,observed_at:null,state:"not_configured"});
  const parentNodes = {
    '[data-perception-tab="config-injection"]': {hidden:false},
    "#perception-detail-mihome": {hidden:true},
    "#mihomeStatusWorkspace": {innerHTML:""},
    "#perceptionRecallWorkspace": {innerHTML:""},
    "#perceptionInjectionWorkspace": {innerHTML:""},
    "#perceptionBalanceSourceWorkspace": {innerHTML:"",handlers:{},
      addEventListener(type,handler){this.handlers[type]=handler;},querySelector(){return null;}},
  };
  const root = {isConnected:true, innerHTML:"", handlers:{},
    addEventListener(type, handler) { this.handlers[type] = handler; },
    removeEventListener(type) { delete this.handlers[type]; },
    querySelector(selector) {
      const match = /\[data-context-clock-(time|date|zone|lunar|tag)\]/.exec(selector);
      if (!match) return {focus(options) {focused.push({selector,options});}};
      const key = match[1];
      return this.clockNodes?.[key] || (this.clockNodes ||= {}, this.clockNodes[key] = {textContent:"", hidden:false});
    },
    parentElement:{querySelector(selector) { return parentNodes[selector] || null; }}};
  let snapshot = {ready:true,
    environment:{weatherReady:true, alertsReady:true, locationName:"用户配置区域", weatherEnabled:true, timezone:"Asia/Shanghai"},
    model:{calendarEnabled:true, timezone:"Asia/Shanghai", modalitiesEnabled:true},
    contact:{dateCheckinEnabled:true, lookaheadDays:contactLookaheadDays, timezone:"Asia/Shanghai",
      balanceAwarenessEnabled:balanceEnabled, automaticAllowed,
      dates:JSON.stringify(contactDates)},
    news:{ready:true,assembled:true,networkStatus:"succeeded",itemCount:2,label:"AstrBot 网页搜索",sourceKind:"search",explorationEnabled:true,
      explorationInterests:"科技,生活",explorationIntervalHours:8,explorationResultCount:6,
      externalSelfLinkEnabled:true,lastCheckedAt:"2026-10-01 17:50"}};
  const status = {tasks:[
    {kind:"conversation.reply",fields:{provider:{value:"provider-main"},fallback:{value:"provider-backup"}}},
    ...(imageTask ? [{kind:"image.generate",fields:{provider:{value:"provider-image"}}}] : []),
    {kind:"vision.review",fields:{provider:{value:"provider-vision"}}}],
    providers:[{id:"provider-main",model:"model-live"},{id:"provider-backup",model:"model-safe"},
      {id:"provider-image",model:"image-live"},{id:"provider-vision",model:"vision-live"}]};
  const runtime = {observed_at:"2026-10-01T10:00:00Z",
    weather:{state:runtimeWeatherState,location:"用户配置区域",provider:"open-meteo",condition:"晴",temperature_c:22,observed_at:"2026-10-01T09:58:00Z",
      alerts:[{title:"大风蓝色预警",severity:"蓝色",ends_at:"2026-10-01T20:00:00Z"}]},
    screen:{state:"available",purpose:"reply",interpretation:"用户正在查看代码编辑器。",surface:"编辑器",captured_at:"2026-10-01T09:55:00Z",created_at:"2026-10-01T09:56:00Z"},
    reality:{state:"available",captured_at:"2026-10-01T09:50:00Z",snapshot:{
      location:{available:true,label:"上海市·徐汇区",captured_at:1790848200},
      device:{available:true,battery_percent:68,charging:true,app_state:"foreground",last_report_at:1790848200},
      health:{available:true,measurements:[{label:"心率",value:72,unit:"次/分"}],captured_at:1790848200}}},
    /* 服务端日历要齐全才有意义：缺 local_date 会被判定为"没有可用日历"而整体降级。 */
    calendar:{status:"available",timezone:"Asia/Shanghai",local_date:"2026-10-01",weekday:"星期四",local_time:"18:00",
      holiday:{status:"available",kind:"workday",label:"工作日",source:"weekday_fallback"},
      lunar_status:"available",lunar_date:"农历八月二十",automatic_solar_terms:{status:"available",today:[],upcoming:[]},
      almanac:{status:"available",yi:"读书",ji:"熬夜"}},
    other_injections:otherInjections,
    camera:{state:"available",status:"success",answer_available:true,purpose:"看看我现在在做什么",
      captured_at:"2026-10-01T09:57:00Z",observation:{summary:"桌面上有打开的笔记本电脑。",confidence:0.9}}};
  const product = {scopeKey:() => "role-1", role:() => ({role_id:"role-1",model_api:"/astrbot_plugin_private_companion/model",
      perception_native_api:"/astrbot_plugin_private_companion/perception-native", reply_api:"reply"}),
    provider:id => id === "screen" ? {integration_state:"connected",runtime_ready:true,reason:"屏幕扩展运行正常"}
      : {integration_state:"missing",reason:"未安装"},
    statusLabel:value => value, data:{state:{state:{values:{},settings:{}}}},
    stateValues:() => null, selection:()=>({target_id:windowKind==="none"?null:"target-1",bot_id:"bot-1",role_id:"role-1"}),
    roleSelection:()=>({target_id:"representative-target",bot_id:"bot-1",role_id:"role-1"}),
    target:()=>windowKind==="none"?null:({target_id:"target-1",bot_id:windowKind==="other_bot"?"bot-2":"bot-1",scope_kind:windowKind==="group"?"group":"private"}),
    windowRole:()=>product.role(), relative:value => value, unwrap:value => value,
    request:async(_method,route,query) => {
      requested.push(route);
      if (failedRequests.has(route)) throw new Error("读取超时");
      if (route.endsWith("/runtime")) {
        runtimeQueries.push(query);
        return query?.scope === "role" ? {observed_at:runtime.observed_at,weather:runtime.weather,calendar:runtime.calendar} : runtime;
      }
      if (route.endsWith("/balance")) return currentBalance;
      if (route.endsWith("/voice")) return {languages:[{k:"zh-CN",n:"中文",bind:"tts-main"}],
        providers:[{id:"tts-main",label:"TTS 主路由",model:"tts-live"}],catalog_state:"ready",voice_enabled:true};
      if (route.endsWith("/image")) return {actions:[{action:"image.generate",enabled:true,
        owner:"Image 扩展",provider_id:imageProviderId,state:"ready"}],preferred_image:imagePreferred};
      if (route === "huawei-health/status") return {bound:huaweiBound,latest:huaweiLatest,mobile_snapshots:mobileHealthSnapshots,
        summary_available:huaweiLatest?.available,
        token:{cached:false,left:0},cookie:{exists:false,count:0},credentials:{state:huaweiBound?"ok":"absent"},
        login:{state:"IDLE"},browser:{found:true}};
      if (route === "reply/recalls") return {enabled:recallEnabled,entries:recallEntries};
      if (route.endsWith("/materials")) return materialPool;
      return status;
    },
    bridgeNow:() => ({apiGet:async (route, query) => {
      bridgeRequests.push(route==="semantic"?["GET",route,query]:["GET", route]);
      if (failedRequests.has(route)) throw new Error("读取超时");
      if (route === "semantic") return {settings:{analysis_provider:"vision-analysis"}};
      if (route === "extensions") return {extensions:{reality:{settings:{enabled:true,mihome:{enabled:true}},management:{mihome:{
        tool_settings:{enable_readonly_tool:mihomeEnabled},snapshot_at:"2026-10-01 17:55",devices:[
          {did:"sensitive-device-id-1",configured:true,name:"客厅灯",aliases:["living_light"],online:true},
          {did:"sensitive-device-id-2",configured:true,name:"书房插座",aliases:["study_plug"],online:false}]}}}}};
      if (route === "host-options/balance") return {service_balance:balanceSource || {source:balanceConfigured?"plugin":"none",source_state:balanceConfigured?"configured":"not_configured",
        provider:"newapi",url:balanceConfigured?"https://newapi.example.com":"",user_id:"",value_divisor:"500000",has_api_key:balanceConfigured},
        edit_tokens:{balance:"b".repeat(64)}};
      return {enabled:recallEnabled,entries:recallEntries};
    },apiPost:async(route,body) => {
      bridgeRequests.push(["POST", route, body]);
      if (failedRequests.has(route)) throw Object.assign(new Error("连接失败"),{code:"balance_test_failed"});
      if (route === "host-options/balance/test") return {tested:true,available:true,provider:"newapi",
        provider_label:"NewAPI",currency_label:"额度",amount:"123.45",observed_at:"2026-10-01T09:59:00Z"};
      return {saved:true,apply_mode:"immediate",service_balance:{source:"plugin",source_state:"configured",
        provider:body.changes.advanced_enabled ? "script" : "newapi",url:body.changes.url,user_id:body.changes.user_id,
        value_divisor:body.changes.value_divisor,has_api_key:true,
        advanced_enabled:body.changes.advanced_enabled === true,
        advanced_base_url:body.changes.advanced_base_url || "",
        advanced_script:body.changes.advanced_script || "",
        has_advanced_api_key:!!body.changes.advanced_api_key,
        has_advanced_proxy_url:!!body.changes.advanced_proxy_url},edit_tokens:{balance:"c".repeat(64)}};
    }})};
  const native = {subscribe(callback) { listener=callback; callback(snapshot); return () => {listener=null;}; },
    refresh() {}};
  const window = {CompanionProduct:product,CompanionNativePerceptionPage:native,
    CompanionPerceptionTabs:{activate(...args) {tabActivations.push(args);window.CompanionPerceptionOverviewPage.select(...args);}},
    };
  const intervals = new Map(); let intervalId=0;
  vm.runInNewContext(source, {window, Date:FixedDate, Intl, JSON, Number, String, Array, Object, RegExp,
    AbortController, setInterval(callback) { intervalCallback=callback; intervals.set(++intervalId,callback); return intervalId; },
    clearInterval(id) { intervals.delete(id); cleared=true; }, setTimeout, clearTimeout});
  return {page:window.CompanionPerceptionOverviewPage, product, runtimeQueries, root, runtime, snapshot, intervals,parentNodes,tabActivations,focused,
    balanceWorkspace:parentNodes["#perceptionBalanceSourceWorkspace"],
    failRequest(route) {failedRequests.add(route);}, recoverRequests() {failedRequests.clear();},
    emit(next) { snapshot=next; listener?.(next); }, get requested(){return requested;},
    get bridgeRequests(){return bridgeRequests;},
    get intervalCallback(){return intervalCallback;}, get cleared(){return cleared;}};
}

for(const windowKind of ["none","group","other_bot"])test(`overview does not read private window records for ${windowKind}`,async()=>{
  const h=harness({windowKind});h.page.mount(h.root);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(h.requested.some(route=>route.endsWith("/recalls")),false);
  assert.deepEqual(JSON.parse(JSON.stringify(h.runtimeQueries)),[{scope:"role"}]);
  assert.match(h.page.preview("env-weather"),/晴 · 22°C/);
  assert.match(h.page.preview("env-calendar"),/农历八月二十/);
  assert.match(h.page.preview("device-screen"),/请选择私聊窗口/);
  assert.ok(h.requested.some(route=>route.endsWith("/materials")),"the role material pool remains available");
  assert.match(h.root.innerHTML,/未选择私聊窗口/);
  assert.match(h.parentNodes["#perceptionRecallWorkspace"].innerHTML,/请先选择当前角色的私聊窗口/);
  assert.doesNotMatch(h.root.innerHTML,/周末去公园走走|用户正在查看代码编辑器|上海市·徐汇区|相识纪念日/);
  const semantic=h.bridgeRequests.find(([,route])=>route==="semantic");
  assert.deepEqual(JSON.parse(JSON.stringify(semantic[2])),{target_id:"representative-target",role_id:"role-1",kind:"reaction"});
  h.page.unmount();
});

test("role weather failure clears old weather without reporting window records as failed", async () => {
  const h=harness({windowKind:"none"});h.page.mount(h.root);
  await new Promise(resolve=>setImmediate(resolve));
  h.failRequest("/astrbot_plugin_private_companion/perception-native/runtime");
  await h.page.refresh();
  assert.doesNotMatch(h.page.preview("env-weather"),/晴 · 22°C|大风蓝色预警/);
  assert.match(h.root.innerHTML,/读取失败/);
  assert.match(h.page.preview("device-screen"),/请选择私聊窗口/);
  assert.doesNotMatch(h.page.preview("device-screen"),/读取失败/);
  h.recoverRequests();await h.page.refresh();
  assert.match(h.page.preview("env-weather"),/晴 · 22°C/);
  h.page.unmount();
});

test("late weather responses cannot overwrite the newly selected role", async () => {
  const h=harness({windowKind:"none"});const request=h.product.request;
  let release;
  h.product.request=(method,route,query)=>route.endsWith("/runtime")
    ? new Promise(resolve=>{release=resolve;}) : request(method,route,query);
  h.page.mount(h.root);
  await new Promise(resolve=>setImmediate(resolve));
  h.page.unmount();
  const role=h.product.role();
  h.product.role=()=>({...role,role_id:"role-2",perception_native_api:"/astrbot_plugin_private_companion/role-2/perception-native"});
  h.product.scopeKey=()=>"role-2";
  h.product.request=request;
  h.runtime.weather={...h.runtime.weather,condition:"雨",temperature_c:15};
  h.page.mount(h.root);
  await new Promise(resolve=>setImmediate(resolve));
  release({weather:{state:"available",condition:"旧角色天气",temperature_c:99}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(h.page.preview("env-weather"),/雨 · 15°C/);
  assert.doesNotMatch(h.root.innerHTML,/旧角色天气/);
  h.page.unmount();
});

test("overview shows the requested context, live routes, authorized devices and only in-window dates", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  assert.deepEqual(page.requested.sort(), [
    "/astrbot_plugin_private_companion/model",
    "/astrbot_plugin_private_companion/model/balance",
    "/astrbot_plugin_private_companion/model/image",
    "/astrbot_plugin_private_companion/model/voice",
    "/astrbot_plugin_private_companion/perception-native/materials",
    "/astrbot_plugin_private_companion/perception-native/runtime",
    "huawei-health/status",
    "reply/recalls",
  ]);
  assert.match(page.root.innerHTML, /用户配置区域/);
  assert.match(page.root.innerHTML, /晴 · 22°C/);
  assert.match(page.root.innerHTML, /大风蓝色预警/);
  assert.match(page.root.innerHTML, /服务余额联系已启用/);
  assert.match(page.root.innerHTML, /data-board-goto="config-balance:perception-detail-balance-source"/);
  assert.doesNotMatch(page.root.innerHTML, /data-go="manage" data-manage="contact"/);
  assert.match(page.root.innerHTML, /不会持续注入日常对话/);
  assert.doesNotMatch(page.root.innerHTML, /余额(?:\s|&nbsp;)*\d+(?:\.\d+)?/);
  assert.match(page.root.innerHTML, /所在地/);
  const locationCard = /id="perception-channel-env-location"[^>]*title="([^"]*)"/.exec(page.root.innerHTML);
  assert.ok(locationCard, "所在地卡片应带可读标题");
  assert.equal(locationCard[1], "已配置 · 用户配置区域",
    "说明句被删掉后，标题与 aria 不应留下尾随的「 · 」");
  assert.match(page.root.innerHTML, /天气实况/);
  assert.match(page.root.innerHTML, /model-live/);
  assert.match(page.root.innerHTML, /Provider provider-main · 备用 model-safe/);
  for (const model of ["model-live", "tts-live", "image-live", "vision-live"])
    assert.match(page.root.innerHTML, new RegExp('<span class="perception-setting-value">' + model + '</span>'));
  assert.match(page.root.innerHTML, /image-live/);
  assert.match(page.root.innerHTML, /中文 · 已就绪/);
  assert.match(page.root.innerHTML, /Image 扩展 · image-live · 已就绪/);
  assert.doesNotMatch(page.root.innerHTML.replace(/<[^>]*>/g, ''), /\bready\b/);
  assert.match(page.root.innerHTML, /vision-live/);
  assert.match(page.root.innerHTML, /外部资讯/);
  assert.match(page.root.innerHTML, /AstrBot 网页搜索/);
  assert.match(page.root.innerHTML, /用户正在查看代码编辑器/);
  assert.match(page.root.innerHTML, /上海市·徐汇区/);
  assert.match(page.root.innerHTML, /摄像头/);
  assert.match(page.root.innerHTML, /运动健康/);
  assert.match(page.root.innerHTML, /心率 72 次\/分/);
  /* 农历与星期属于服务端日历语义，由运行时写入日期行，不在服务端渲染的 HTML 里。 */
  assert.match(page.root.clockNodes.date.textContent, /农历八月二十/);
  assert.match(page.root.clockNodes.date.textContent, /星期四/);
  assert.match(page.root.clockNodes.date.textContent, /10 月 1 日/);
  assert.match(page.root.innerHTML, /宜 读书 · 忌 熬夜/);
  assert.match(page.root.innerHTML, /桌面上有打开的笔记本电脑/);
  assert.match(page.root.innerHTML, /看看我现在在做什么/);
  assert.match(page.root.innerHTML, /相识纪念日 · 2 天后/);
  /* 明细行现在是就地展开（data-perception-toggle），旧的“跳去重日期 tab”属性已废弃。 */
  assert.match(page.root.innerHTML, /data-board-goto="config-models:perception-detail-context"/);
  assert.match(page.root.innerHTML, /日期与历法/);
  assert.match(page.root.innerHTML, /感知仪表盘/);
  assert.match(page.root.innerHTML, /项实况在线/);
  assert.match(page.root.innerHTML, /data-context-clock-time/);
  assert.match(page.root.innerHTML, /data-context-clock-date/);
  assert.doesNotMatch(page.root.innerHTML, /perception-group|perception-stream-container|perception-stream-details|perception-board-config/);
  assert.equal((page.root.innerHTML.match(/class="perception-settings-group/g) || []).length, 4);
  for (const item of ["所在地", "天气实况", "天气预警", "余额感知", "对话模型", "语音模型", "生图模型",
    "视觉模型", "外部资讯", "当前定位", "识屏", "摄像头", "撤回记录", "运动健康", "语音模型",
    "米家设备", "其他注入"]) {
    assert.match(page.root.innerHTML, new RegExp(item));
  }
  assert.match(page.root.innerHTML, /撤回记录/);
  assert.match(page.root.innerHTML, /米家设备/);
  assert.match(page.parentNodes["#perceptionRecallWorkspace"].innerHTML, /周末去公园走走/);
  assert.match(page.parentNodes["#mihomeStatusWorkspace"].innerHTML, /客厅灯/);
  assert.match(page.parentNodes["#mihomeStatusWorkspace"].innerHTML, /离线/);
  assert.doesNotMatch(page.parentNodes["#mihomeStatusWorkspace"].innerHTML, /sensitive-device-id/);
  assert.match(page.parentNodes["#perceptionInjectionWorkspace"].innerHTML, /参考资料/);
  assert.deepEqual(page.bridgeRequests.filter(([method, route]) => method === "GET" && route === "extensions"),
    [["GET", "extensions"]]);
  assert.match(page.root.clockNodes.time.textContent, /18:00:00/);
  /* 今天是工作日就不该挂节假日标签：不是节日就空着，不替它找一个标签。 */
  assert.equal(page.root.clockNodes.tag.textContent, "");
  assert.equal(page.root.clockNodes.tag.hidden, true);

  const outsideWindow = {...page.snapshot, contact:{...page.snapshot.contact, lookaheadDays:1}};
  assert.equal(page.page.upcomingDates(outsideWindow, new FixedDate()).length, 0);
  assert.equal(page.page.upcomingDates({...page.snapshot, contact:{...page.snapshot.contact, dateCheckinEnabled:false}}, new FixedDate()).length, 1);
  assert.equal(page.page.upcomingDates({...page.snapshot, model:{...page.snapshot.model, calendarEnabled:false}}, new FixedDate()).length, 1);

  page.page.unmount();
  assert.equal(page.intervals.size, 0);
  assert.equal(page.cleared, true);
});

test("upcoming dates use the server-projected profile date without manual month/day parsing", async () => {
  const page = harness({contactLookaheadDays:7,
    contactDates:[{basis:"profile_role_birthday", label:"角色生日", date:"2026-10-03",
      days_until:2, calendar:"gregorian"},
      {basis:"profile_relationship_date", label:"相识纪念日", date:"2026-10-01",
       days_until:0, calendar:"gregorian"}]});
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  assert.match(page.root.innerHTML, /角色生日 · 2 天后/);
  assert.match(page.root.innerHTML, /相识纪念日 · 今天/);
  assert.doesNotMatch(page.root.innerHTML, /暂无近期生日与纪念日/);
  page.page.unmount();
});

test("image card shows the configured preferred model instead of the native owner id", async () => {
  const page = harness({imageTask:false,imageProviderId:"image.native",
    imagePreferred:{model:"gpt-image-2",name:"备选在线 API",route:"online:legacy-image-01",enabled:true}});
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  for (const model of ["model-live", "tts-live", "gpt-image-2", "vision-live"])
    assert.match(page.root.innerHTML, new RegExp('<span class="perception-setting-value">' + model + '</span>'));
  assert.match(page.root.innerHTML, /备选在线 API · 首选/);
  assert.doesNotMatch(page.root.innerHTML, /image\.native/);
  page.page.unmount();
});

test("dashboard prefers an actual Huawei health summary when the account is bound", async () => {
  const page = harness({huaweiBound:true,huaweiLatest:{observed_at:"2026-10-01T09:55:00Z",
    summary:"【睡眠】昨晚睡了 7 小时 12 分\n【静息心率】62 次/分"}});
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  assert.match(page.root.innerHTML, /昨晚睡了 7 小时 12 分/);
  assert.match(page.root.innerHTML, /运动健康 · 5 分钟前/);
  assert.match(page.root.innerHTML, /class="perception-reading-badge is-ready"[^>]*>.*?已同步/);
  const preview = page.page.preview("device-health");
  assert.match(preview, /health-preview-section/);
  assert.match(preview, /昨晚睡了 7 小时 12 分/);
  assert.match(preview, /静息心率/);
  page.page.unmount();
});

test("expired Huawei and mobile snapshots yield to the authorized phone reading", async () => {
  const page = harness({
    huaweiBound:true, huaweiLatest:{available:false, observed_at:"2026-09-01T07:00:00Z", summary:"历史健康数据"},
    mobileHealthSnapshots:{available:true, fresh:false, latest_source:"healthkit", total_days:3},
  });
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  const preview = page.page.preview("device-health");
  assert.doesNotMatch(preview, /历史健康数据|华为已同步|手机跨平台/);
  assert.match(preview, /心率 72/);
  page.page.unmount();
});

test("overview shows mobile snapshot sync without a Huawei account", async () => {
  const page = harness({mobileHealthSnapshots: {
    available: true, latest_source: "healthkit", total_days: 2,
    latest_date: "2026-10-01", latest_captured_at: fixedNow.getTime() / 1000 - 300,
  }});
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  const row = page.root.innerHTML.match(/<button[^>]*id="perception-channel-device-health"[\s\S]*?<\/button>/)[0];
  assert.match(row, /Apple 健康 · 已同步 2 天/);
  assert.match(row, /手机跨平台/);
  assert.match(page.page.preview("device-health"), /跨平台健康快照 · 5 分钟前/);
  page.page.unmount();
});

test("dashboard provides narrow-screen rows, focus states and reduced motion", () => {
  assert.match(styles, /@media\(max-width:900px\)\{\.perception-board\{grid-template-columns:minmax\(0,1fr\)\}/);
  assert.match(styles, /\.perception-reading-row>\.perception-reading-value\{grid-column:2\/-1/);
  assert.match(styles, /\[data-board-goto\]:focus-visible/);
  assert.match(styles, /prefers-reduced-motion:reduce\).*?\.perception-board/);
  assert.match(styles, /\.perception-balance-actions button:focus-visible/);
});

test("single item previews show the item's current content, not only its form", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  const news = page.page.preview("ext-external");
  assert.match(news, /AI 早报一/);
  assert.match(news, /AI 早报二/);
  assert.match(news, /AstrBot 网页搜索/);
  assert.match(news, /科技,生活/);

  const weather = page.page.preview("env-weather");
  assert.match(weather, /26|22/);
  assert.match(weather, /大风蓝色预警/);

  const recall = page.page.preview("device-recalls");
  assert.match(recall, /周末去公园走走/);
  page.page.unmount();
});

test("the two lower cards show source-backed readings and explain absent snapshots", async () => {
  const page=harness({mihomeEnabled:false});
  page.page.mount(page.root);
  await new Promise(resolve=>setImmediate(resolve));
  const html=page.root.innerHTML;
  assert.match(html,/当前定位/);
  assert.match(html,/上海市·徐汇区/);
  assert.match(html,/电量 68% · 充电中 · 前台运行/);
  assert.match(html,/用户正在查看代码编辑器/);
  assert.match(html,/最近检查 2 条/);
  assert.match(html,/当前窗口 1 条可读记录/);
  assert.match(html,/4 分钟前/);
  assert.doesNotMatch(html,/已静音|累计 12 条|已读取摘要|￥|¥/);
  page.page.unmount();

  page.runtime.reality={state:"ready",reason:"no_recent_snapshot"};
  page.runtime.camera={state:"ready",reason:"no_recent_observation"};
  page.runtime.screen={state:"empty"};
  page.page.mount(page.root);
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(page.root.innerHTML,/授权已就绪，尚无最近快照/);
  const cameraPreview = page.page.preview("device-camera");
  assert.match(cameraPreview,/尚无最近单帧结果/);
  assert.doesNotMatch(cameraPreview,/已开启|授权已就绪|开关状态/);
  assert.doesNotMatch(page.root.innerHTML,/上海市·徐汇区|电量 68%|用户正在查看代码编辑器/);
  const locationRow = page.root.innerHTML.match(/<button[^>]*id="perception-channel-device-location"[\s\S]*?<\/button>/)[0];
  assert.match(locationRow,/is-pending/);
  page.page.unmount();
});

test("configured balance is read through the model balance route and failed reads clear the amount", async () => {
  const page=harness({balanceConfigured:true});
  page.page.mount(page.root);
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(page.root.innerHTML,/class="perception-setting-row is-ready" id="perception-channel-ext-balance"/);
  assert.match(page.root.innerHTML,/123\.45 额度/);
  assert.ok(page.requested.includes("/astrbot_plugin_private_companion/model/balance"));
  assert.equal(page.bridgeRequests.some(([method,route])=>method==="POST"&&route==="host-options/balance/test"),false,
    "打开仪表盘复用 Token 页的模型余额接口");
  page.page.select("config-balance:perception-detail-balance-source");
  const controls={url:{value:"https://newapi.example.com"},api_key:{value:""},user_id:{value:""},value_divisor:{value:"500000"},clear_configuration:{checked:false}};
  const resultStatus={hidden:false};
  const form={querySelector(selector){return selector==="[data-balance-test-result]"?resultStatus:controls[selector.match(/^\[name="(.+)"\]$/)?.[1]]||null;}};
  const testButton={closest(selector){return selector==="[data-balance-form]"?form:null;}};
  const query=async()=>{
    page.balanceWorkspace.handlers.click({target:{closest(selector){return selector==="[data-balance-test]"?testButton:null;}},preventDefault(){}});
    await new Promise(resolve=>setImmediate(resolve));
  };
  await query();
  assert.match(page.root.innerHTML,/最近查询/);
  assert.match(page.root.innerHTML,/123\.45 额度/);
  page.failRequest("/astrbot_plugin_private_companion/model/balance");
  await query();
  assert.match(page.root.innerHTML,/读取超时/);
  assert.doesNotMatch(page.root.innerHTML,/123\.45/);
  page.recoverRequests();
  await query();
  const field={dataset:{balanceField:"url"},value:"https://other.example.com",closest(){return form;}};
  page.balanceWorkspace.handlers.input({target:{closest(selector){return selector==="[data-balance-field]"?field:null;}}});
  assert.match(page.root.innerHTML,/123\.45/,"编辑草稿配置不影响已保存数据源的当前余额");
  assert.equal(resultStatus.hidden,false,"当前数据源读数与草稿测试结果分开维护");
  page.page.unmount();
});

test("the latest balance reading survives switching away from the dashboard", async () => {
  const page = harness({balanceConfigured:true});
  page.page.mount(page.root);
  await new Promise(resolve=>setImmediate(resolve));
  page.page.select("config-balance:perception-detail-balance-source");
  const form={querySelector(selector){
    const name=selector.match(/^\[name="(.+)"\]$/)?.[1];
    return name === "url" ? {value:"https://newapi.example.com"}
      : name === "user_id" ? {value:""}
      : name === "value_divisor" ? {value:"500000"}
      : name === "api_key" ? {value:""}
      : name === "clear_configuration" ? {checked:false} : null;
  }};
  const testButton={closest(selector){return selector==="[data-balance-form]"?form:null;}};
  page.balanceWorkspace.handlers.click({target:{closest(selector){
    return selector==="[data-balance-test]"?testButton:null;
  }},preventDefault(){}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(page.root.innerHTML,/123\.45 额度/);

  page.page.unmount();
  page.page.mount(page.root);
  await new Promise(resolve=>setImmediate(resolve));
  assert.match(page.root.innerHTML,/123\.45 额度/);

  /* Route changes keep the successful observation and safe draft fields, but
     never carry a typed nap_ token into the next mount. */
  page.page.select("config-balance:perception-detail-balance-source");
  const tokenField={dataset:{balanceField:"api_key"},value:"draft-nap-secret",closest(){return form;}};
  page.balanceWorkspace.handlers.input({target:{closest(selector){
    return selector==="[data-balance-field]"?tokenField:null;
  }}});
  page.page.unmount();
  page.page.mount(page.root);
  page.page.select("config-balance:perception-detail-balance-source");
  assert.doesNotMatch(page.balanceWorkspace.innerHTML,/draft-nap-secret/);
  page.page.unmount();
});

test("successful perception readings are visible immediately after a route remount", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  assert.match(page.root.innerHTML, /晴 · 22°C/);
  assert.match(page.root.innerHTML, /model-live/);

  page.page.unmount();
  page.page.mount(page.root);
  /* mount() starts the refresh requests asynchronously. The cached snapshot is
     rendered first, so routing away and back does not turn known readings into
     an empty loading board. */
  assert.match(page.root.innerHTML, /晴 · 22°C/);
  assert.match(page.root.innerHTML, /model-live/);
  await new Promise(resolve => setImmediate(resolve));
  assert.match(page.root.innerHTML, /真实状态已同步|正在读取实况/);
  page.page.unmount();
});

test("dashboard regions directly select the configuration and model subtab below", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  const click = (selector, dataset) => page.root.handlers.click({target:{closest(value) {
    return value === selector ? {dataset} : null;
  }}});

  for (const destination of [
    "config-screen:perception-detail-device-access", "config-recall:perception-detail-recalls",
    "config-screen:perception-detail-mihome", "config-injection:perception-detail-injection",
    "config-models:perception-detail-context", "config-environment:perception-detail-important-days",
  ]) {
    assert.match(page.root.innerHTML, new RegExp(`data-board-goto="${destination}"`));
    click("[data-board-goto]", {boardGoto:destination});
    assert.equal(page.tabActivations.at(-1)[0], destination);
    assert.deepEqual({...page.tabActivations.at(-1)[1]}, {focus:true,scroll:true,modelTab:"",single:false,itemId:"",itemTitle:""});
    assert.doesNotMatch(page.root.innerHTML, /perception-stream-details|perception-board-config/);
  }

  for (const [id, tab] of [["model-tts", "voice"], ["model-image", "image"]]) {
    assert.match(page.root.innerHTML, new RegExp(`id="perception-channel-${id}"[^>]*data-board-model-tab="${tab}"`));
    click("[data-board-goto]", {boardGoto:"config-models:perception-detail-model-route",boardModelTab:tab});
    assert.equal(page.tabActivations.at(-1)[1].modelTab, tab);
  }
  click("[data-board-goto]", {boardGoto:"config-screen:perception-detail-device-access",
    boardSingle:"true",perceptionItem:"device-location",itemTitle:"当前定位"});
  assert.deepEqual({...page.tabActivations.at(-1)[1]}, {focus:true,scroll:true,modelTab:"",
    single:true,itemId:"device-location",itemTitle:"当前定位"});
  page.page.unmount();
});

test("balance awareness distinguishes the active opportunity from a disabled setting", async () => {
  const disabled = harness({balanceEnabled:false});
  disabled.page.mount(disabled.root);
  await new Promise(resolve => setImmediate(resolve));
  assert.match(disabled.root.innerHTML, /服务余额联系契机未启用/);
  disabled.page.unmount();

  const gated = harness({balanceEnabled:true,automaticAllowed:false});
  gated.page.mount(gated.root);
  await new Promise(resolve => setImmediate(resolve));
  assert.match(gated.root.innerHTML, /余额契机已开，但后台自动联系未开启/);
  assert.match(gated.root.innerHTML, /总开关受限/);
  gated.page.unmount();
});

test("balance settings stay in one lower workspace and save without token echo", async () => {
  const page = harness({balanceEnabled:false});
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  const clickEvent = {target:{closest(selector) { return selector === "[data-board-goto]" ? {dataset:{boardGoto:"config-balance:perception-detail-balance-source"}} : null; }}};
  page.root.handlers.click(clickEvent);
  await new Promise(resolve => setImmediate(resolve));

  const workspace = page.balanceWorkspace;
  assert.match(workspace.innerHTML, /data-balance-form/);
  assert.match(workspace.innerHTML, /name="api_key"[^>]*type="password"/);
  assert.match(workspace.innerHTML, /name="user_id"/);
  assert.match(workspace.innerHTML, /name="value_divisor"/);
  assert.match(workspace.innerHTML, /data-balance-test/);
  assert.match(workspace.innerHTML, /data-go="manage" data-manage="contact" data-contact-view="sources"/);
  assert.match(workspace.innerHTML, /前往主动联系 · 外部触发源/);
  const externalCard = page.root.innerHTML.split('data-perception-board="external"')[1].split("</article>")[0];
  assert.doesNotMatch(externalCard, /data-balance-form|perception-board-config/);
  assert.doesNotMatch(page.root.innerHTML, /data-balance-form/);
  assert.equal((workspace.innerHTML.match(/data-balance-form/g) || []).length, 1);
  assert.equal(page.tabActivations.at(-1)[0], "config-balance:perception-detail-balance-source");
  assert.ok(page.bridgeRequests.some(([method, route]) => method === "GET" && route === "host-options/balance"));

  const form = {querySelector(selector) {
    if (selector === '[name="url"]') return {value:"https://newapi.example.com"};
    if (selector === '[name="user_id"]') return {value:"1234"};
    if (selector === '[name="value_divisor"]') return {value:"1000000"};
    if (selector === '[name="api_key"]') return {value:"visible-only-while-typing"};
    if (selector === '[name="clear_configuration"]') return {checked:false};
    if (selector === 'button[type="submit"]') return {disabled:false,textContent:"保存数据源"};
    return null;
  }};
  await workspace.handlers.submit({target:{closest(selector) { return selector === "[data-balance-form]" ? form : null; }},
    preventDefault() {}});
  assert.deepEqual(JSON.parse(JSON.stringify(page.bridgeRequests[page.bridgeRequests.length - 1])), ["POST", "host-options/balance", {
    edit_token:"b".repeat(64), changes:{url:"https://newapi.example.com",api_key:"visible-only-while-typing",
      user_id:"1234",value_divisor:"1000000"},
  }]);
  assert.match(workspace.innerHTML, /已保存并立即生效/);
  assert.match(page.root.innerHTML, /数据源已配置，余额联系未开启/);
  assert.doesNotMatch(workspace.innerHTML + page.root.innerHTML, /visible-only-while-typing/);
  page.page.unmount();
});

test("opening the external and records page loads its single balance source form", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(page.bridgeRequests.filter(([method, route]) => method === "GET" && route === "host-options/balance").length, 1);

  page.page.select("config-news:perception-detail-external");
  await new Promise(resolve => setImmediate(resolve));

  assert.equal(page.bridgeRequests.filter(([method, route]) => method === "GET" && route === "host-options/balance").length, 1);
  assert.match(page.balanceWorkspace.innerHTML, /data-balance-form/);
  assert.equal((page.balanceWorkspace.innerHTML.match(/data-balance-form/g) || []).length, 1);
  page.page.unmount();
});

test("balance form keeps an unsaved token through redraw and tests the draft without saving", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  page.page.select("config-balance:perception-detail-balance-source");
  await new Promise(resolve => setImmediate(resolve));

  const draft = {url:"https://newapi.example.com", user_id:"1234", value_divisor:"1000000",
    api_key:"draft-token-kept", clear_configuration:false};
  for (const [name, value] of Object.entries(draft)) {
    const field = {dataset:{balanceField:name}, value, checked:value};
    page.balanceWorkspace.handlers.input({target:{closest(selector) {
      return selector === "[data-balance-field]" ? field : null;
    }}});
  }
  page.emit({...page.snapshot, contact:{...page.snapshot.contact, balanceAwarenessEnabled:false}});
  assert.match(page.balanceWorkspace.innerHTML, /value="draft-token-kept"/);

  const click = (selector, dataset) => page.root.handlers.click({target:{closest(value) {
    return value === selector ? {dataset} : null;
  }}});
  click("[data-board-goto]", {boardGoto:"config-models:perception-detail-model-route"});
  click("[data-board-goto]", {boardGoto:"config-balance:perception-detail-balance-source"});
  assert.doesNotMatch(page.root.innerHTML, /data-balance-form|draft-token-kept/);
  assert.match(page.balanceWorkspace.innerHTML, /value="draft-token-kept"/);
  assert.equal((page.balanceWorkspace.innerHTML.match(/data-balance-form/g) || []).length, 1);
  assert.equal(page.bridgeRequests.filter(([method,route]) => method === "GET" && route === "host-options/balance").length, 1);

  const controls = Object.fromEntries(Object.entries(draft).map(([name, value]) => [name,
    name === "clear_configuration" ? {checked:value} : {value}]));
  const form = {querySelector(selector) {
    const name = selector.match(/^\[name="(.+)"\]$/)?.[1];
    return name ? controls[name] : null;
  }};
  const testButton = {closest(selector) { return selector === "[data-balance-form]" ? form : null; }};
  page.balanceWorkspace.handlers.click({target:{closest(selector) {
    return selector === "[data-balance-test]" ? testButton : null;
  }}, preventDefault() {}});
  await new Promise(resolve => setImmediate(resolve));

  const testCall = page.bridgeRequests.find(([method, route]) => method === "POST" && route === "host-options/balance/test");
  assert.deepEqual(JSON.parse(JSON.stringify(testCall)), ["POST", "host-options/balance/test", {
    edit_token:"b".repeat(64), changes:{url:"https://newapi.example.com",api_key:"draft-token-kept",
      user_id:"1234",value_divisor:"1000000"},
  }]);
  assert.equal(page.bridgeRequests.some(([method, route]) => method === "POST" && route === "host-options/balance"), false);
  assert.match(page.balanceWorkspace.innerHTML, /草稿测试成功：123\.45 额度/);
  assert.match(page.balanceWorkspace.innerHTML, /value="draft-token-kept"/);
  assert.match(page.root.innerHTML, /草稿测试/);
  assert.match(page.root.innerHTML, /123\.45 额度/);
  assert.doesNotMatch(page.root.innerHTML, /￥|¥|draft-token-kept/);
  page.page.unmount();
});

test("readiness count reflects available signals, and optional rows stay absent", async () => {
  const page = harness({mihomeEnabled:false,otherInjections:[],recallEnabled:false,recallEntries:[]});
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  /* 通道数与实况在线数全程由当前 percepts 现算，不为"看起来完整"写死总数。 */
  assert.match(page.root.innerHTML, /个感知通道 · \d+ 项实况在线/);
  assert.match(page.root.innerHTML, /\d+ 项/);
  assert.doesNotMatch(page.root.innerHTML, /id="perception-channel-ext-injection"/);
  /* 未启用的通道不作为"感知通道"列出（与没有路由的视觉模型同处理），
     也不展示任何设备明细；对应详情分区保持隐藏，且只发一次能力查询。 */
  assert.doesNotMatch(page.root.innerHTML, /id="perception-channel-device-mihome"/);
  assert.equal(page.parentNodes["#perception-detail-mihome"].hidden, true);
  assert.deepEqual(page.bridgeRequests.filter(([method, route]) => method === "GET" && route === "extensions"),
    [["GET", "extensions"]]);
  page.page.unmount();
});

test("the MiHome dashboard uses the authenticated V2 page bridge", () => {
  assert.doesNotMatch(source, /window\.fetch\s*\(/);
  assert.doesNotMatch(source, /\/api\/plugin\/astrbot_plugin_mihome\//);
});

test("the weather off state names its conversation and planning behavior", async () => {
  const page = harness({runtimeWeatherState:"disabled"});
  page.page.mount(page.root);
  page.emit({...page.snapshot, environment:{...page.snapshot.environment, weatherEnabled:false}});
  await new Promise(resolve => setImmediate(resolve));

  assert.match(page.root.innerHTML, /天气感知未启用/);
  assert.match(page.root.innerHTML, /私聊询问天气时按需读取/);
  assert.match(page.root.innerHTML, /日常计划也可参考/);
  page.page.unmount();
});

test("overview does not claim unavailable camera results or retain data after a failed refresh", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  page.emit({ready:false,loading:false,error:"读取超时"});
  assert.match(page.root.innerHTML, /桌面上有打开的笔记本电脑/);
  assert.match(page.root.innerHTML, /读取未完成/);
  page.page.unmount();
});

test("context updates render through the subscription and preserve explicit unavailable states", async () => {
  const page = harness();
  page.page.mount(page.root);
  page.emit({ready:false,loading:false,error:"读取超时"});
  assert.match(page.root.innerHTML, /读取未完成/);
  assert.match(page.root.innerHTML, /正在读取天气实况/);
  assert.equal(typeof page.intervalCallback, "function");
  page.page.unmount();
});

test("failed reads clear stale results, name the failed settings and recover on retry", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  page.failRequest("/astrbot_plugin_private_companion/perception-native/runtime");
  page.failRequest("/astrbot_plugin_private_companion/model/voice");
  page.failRequest("/astrbot_plugin_private_companion/model/image");
  page.emit({...page.snapshot, ready:false, loading:false, error:"读取超时", environment:{}, news:{}});
  page.root.handlers.click({target:{closest(selector) {return selector === "[data-context-refresh]" ? {} : null;}}});
  await new Promise(resolve => setImmediate(resolve));

  assert.match(page.root.innerHTML, /读取未完成/);
  assert.match(page.root.innerHTML, /余额联系设置读取失败/);
  assert.match(page.root.innerHTML, /外部来源设置读取失败/);
  assert.match(page.root.innerHTML, /角色地点读取失败/);
  assert.match(page.root.innerHTML, /预警读取失败/);
  assert.doesNotMatch(page.root.innerHTML, /正在读取|桌面上有打开的笔记本电脑|大风蓝色预警|晴 · 22°C/);
  const balanceRow = page.root.innerHTML.match(/<button[^>]*id="perception-channel-ext-balance"[\s\S]*?<\/button>/)[0];
  assert.match(balanceRow, /is-pending/);
  const imageRow = page.root.innerHTML.match(/<button[^>]*id="perception-channel-model-image"[\s\S]*?<\/button>/)[0];
  assert.match(imageRow, /is-pending/);
  assert.match(imageRow, /读取失败/);
  assert.doesNotMatch(imageRow, /已分配|可调用/);

  page.recoverRequests();
  page.emit(page.snapshot);
  page.root.handlers.click({target:{closest(selector) {return selector === "[data-context-refresh]" ? {} : null;}}});
  await new Promise(resolve => setImmediate(resolve));
  assert.match(page.root.innerHTML, /真实状态已同步/);
  assert.match(page.root.innerHTML, /晴 · 22°C/);
  assert.match(page.root.innerHTML, /tts-live/);
  assert.match(page.root.innerHTML, /服务余额联系已启用/);
  page.page.unmount();
});

test("perception board enumerates real perception items and keeps every count consistent", async () => {
  const page = harness({mihomeEnabled:false,otherInjections:[],recallEnabled:false,recallEntries:[]});
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  const html = page.root.innerHTML;
  for (const id of ["environment", "models", "devices", "external"])
    assert.match(html, new RegExp(`data-perception-board="${id}"`));

  const headline = /(\d+) 个感知通道 · (\d+) 项实况在线/.exec(html);
  assert.ok(headline, "页头应给出通道数与实况在线数");
  const total = Number(headline[1]), live = Number(headline[2]);
  assert.ok(total >= 1 && live <= total, "实况在线数不应多于通道总数");

  const rows = [...html.matchAll(/class="perception-setting-row is-(\w+)" id="perception-channel-([^"]+)"/g)];
  assert.equal(rows.length, total);
  assert.equal(rows.filter(row => row[1] === "ready").length, live);
  assert.equal(new Set(rows.map(row => row[2])).size, total);

  assert.doesNotMatch(html, /data-perception-toggle|data-balance-toggle|perception-stream-container|perception-group/);
  assert.equal((html.match(/class="perception-settings-group/g) || []).length, 4);
  page.page.unmount();
});

test("perception dashboard uses theme tokens and flat, individually clickable settings", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  const html = page.root.innerHTML;
  assert.doesNotMatch(html, /perception-v9-page|perception-v9-hub|四象素面/);
  assert.match(html, /class="perception-board-bar"/);
  assert.match(html, /class="perception-board perception-settings-list"/);
  assert.equal((html.match(/class="perception-board-open"/g) || []).length, 4);
  assert.match(html, /<li><button type="button" class="perception-setting-row /);
  assert.doesNotMatch(html, /class="perception-(?:board-card|hero|mini)\b/);
  assert.doesNotMatch(styles, /--pv9-paper|--pv9-ink|#EFECE4/);
  page.page.unmount();
});


function balanceForm(controls) {
  return {querySelector(selector) {
    const name = selector.match(/^\[name="(.+)"\]$/)?.[1];
    return name ? controls[name] || null : null;
  }};
}
function editBalanceField(page, name, value, form=null, change=false) {
  const field = {dataset:{balanceField:name}, name, value, checked:value === true,
    closest(selector) {return selector === "[data-balance-form]" ? form : null;}};
  const event = {target:{closest(selector) {return selector === "[data-balance-field]" ? field : null;}}};
  page.balanceWorkspace.handlers[change ? "change" : "input"](event);
}

test("advanced switch disables the entire legacy form and restores its draft when disabled", async () => {
  const page = harness();page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  page.page.select("config-balance:perception-detail-balance-source");
  await new Promise(resolve => setImmediate(resolve));
  editBalanceField(page, "url", "https://legacy.example.test");
  editBalanceField(page, "api_key", "legacy-draft-secret");
  editBalanceField(page, "advanced_enabled", true, null, true);
  assert.match(page.balanceWorkspace.innerHTML, /<fieldset class="perception-balance-legacy"[^>]*disabled/);
  assert.match(page.balanceWorkspace.innerHTML, /name="advanced_script"/);
  assert.match(page.balanceWorkspace.innerHTML, /name="advanced_base_url"/);
  editBalanceField(page, "advanced_script", "({request:{url:'https://advanced.example.test'},extractor:r=>({remaining:1})})");
  editBalanceField(page, "advanced_enabled", false, null, true);
  assert.doesNotMatch(page.balanceWorkspace.innerHTML, /<fieldset class="perception-balance-legacy"[^>]*disabled/);
  assert.doesNotMatch(page.balanceWorkspace.innerHTML, /name="advanced_script"/);
  assert.match(page.balanceWorkspace.innerHTML, /value="https:\/\/legacy.example.test"/);
  assert.match(page.balanceWorkspace.innerHTML, /value="legacy-draft-secret"/);
  editBalanceField(page, "advanced_enabled", true, null, true);
  assert.match(page.balanceWorkspace.innerHTML, /https:\/\/advanced.example.test/);
  page.page.unmount();
});

test("advanced draft testing and saving submit only advanced fields", async () => {
  const page = harness();page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  page.page.select("config-balance:perception-detail-balance-source");
  await new Promise(resolve => setImmediate(resolve));
  const values = {url:"http://invalid-legacy.example.test",api_key:"ignored-legacy-secret",user_id:"bad-id",
    value_divisor:"invalid", advanced_enabled:true, advanced_base_url:"https://advanced.example.test",
    advanced_script:"({request:{url:'{{baseUrl}}'},extractor:r=>({remaining:0})})",
    advanced_api_key:"advanced-draft-secret",advanced_proxy_url:"socks5://name:proxy-secret@localhost:1080",
    clear_advanced_api_key:false,clear_advanced_proxy_url:false};
  const controls = Object.fromEntries(Object.entries(values).map(([name,value]) => [name,
    typeof value === "boolean" ? {checked:value} : {value}]));
  const form = balanceForm(controls);
  const button = {closest(selector) {return selector === "[data-balance-form]" ? form : null;}};
  page.balanceWorkspace.handlers.click({target:{closest(selector) {
    return selector === "[data-balance-test]" ? button : null;
  }},preventDefault(){}});
  await new Promise(resolve => setImmediate(resolve));
  const tested = page.bridgeRequests.find(([method,route]) => method === "POST" && route === "host-options/balance/test");
  assert.ok(tested);
  assert.equal(tested[2].changes.advanced_enabled, true);
  assert.equal(tested[2].changes.advanced_api_key, "advanced-draft-secret");
  assert.equal(tested[2].changes.url, undefined);
  assert.equal(tested[2].changes.api_key, undefined);
  assert.equal(tested[2].changes.value_divisor, undefined);
  page.balanceWorkspace.handlers.submit({target:{closest(selector) {
    return selector === "[data-balance-form]" ? form : null;
  }},preventDefault(){}});
  await new Promise(resolve => setImmediate(resolve));
  const saved = page.bridgeRequests.find(([method,route]) => method === "POST" && route === "host-options/balance");
  assert.ok(saved);
  assert.deepEqual(JSON.parse(JSON.stringify(saved[2].changes)), JSON.parse(JSON.stringify(tested[2].changes)));
  assert.doesNotMatch(page.balanceWorkspace.innerHTML, /advanced-draft-secret|proxy-secret|ignored-legacy-secret/);
  page.page.unmount();
});

test("advanced credentials are discarded on unmount and the saved script is restored", async () => {
  const script = "({request:{url:'https://saved.example.test'},extractor:r=>({remaining:1})})";
  const page = harness({balanceSource:{source:"plugin",source_state:"configured",provider:"script",
    advanced_enabled:true,advanced_base_url:"https://saved.example.test",advanced_script:script,
    has_advanced_api_key:true,has_advanced_proxy_url:true}});
  page.page.mount(page.root);await new Promise(resolve => setImmediate(resolve));
  page.page.select("config-balance:perception-detail-balance-source");
  await new Promise(resolve => setImmediate(resolve));
  editBalanceField(page,"advanced_api_key","transient-secret");
  editBalanceField(page,"advanced_access_token","transient-access-secret");
  editBalanceField(page,"advanced_proxy_url","socks5://name:transient-proxy@localhost:1080");
  page.page.unmount();page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  page.page.select("config-balance:perception-detail-balance-source");
  await new Promise(resolve => setImmediate(resolve));
  assert.doesNotMatch(page.balanceWorkspace.innerHTML, /transient-secret|transient-access-secret|transient-proxy/);
  assert.match(page.balanceWorkspace.innerHTML, /https:\/\/saved.example.test/);
  assert.match(page.balanceWorkspace.innerHTML, /<fieldset class="perception-balance-legacy"[^>]*disabled/);
  page.page.unmount();
});


test("preset selection waits for load and restore default only replaces the script", async () => {
  const page = harness();page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  page.page.select("config-balance:perception-detail-balance-source");
  await new Promise(resolve => setImmediate(resolve));
  editBalanceField(page,"advanced_enabled",true,null,true);
  assert.match(page.balanceWorkspace.innerHTML,/value="generic"[^>]*>通用/);
  assert.match(page.balanceWorkspace.innerHTML,/value="newapi"/);
  assert.match(page.balanceWorkspace.innerHTML,/value="sub2api"/);
  assert.match(page.balanceWorkspace.innerHTML,/\{\{baseUrl\}\}\/user\/balance/);
  assert.match(page.balanceWorkspace.innerHTML,/astrbot_plugin_private_companion/);
  editBalanceField(page,"advanced_api_key","keep-api-key");
  editBalanceField(page,"advanced_access_token","keep-access-token");
  editBalanceField(page,"advanced_proxy_url","socks5://name:keep-proxy@localhost:1080");
  editBalanceField(page,"advanced_script","CUSTOM-SCRIPT");
  let selected = "newapi";
  const form = balanceForm({advanced_preset:{get value(){return selected;}}});
  const preset = {value:selected};
  page.balanceWorkspace.handlers.change({target:{closest(selector){return selector==="[data-balance-preset]"?preset:null;}}});
  // Redraw after selection to inspect the stored draft, not stale markup.
  editBalanceField(page,"advanced_enabled",true,null,true);
  // Only the dropdown changed; choosing alone must not replace the draft.
  assert.match(page.balanceWorkspace.innerHTML,/CUSTOM-SCRIPT/);
  assert.doesNotMatch(page.balanceWorkspace.innerHTML,/response.data.quota \/ 500000/);
  const button = {closest(selector){return selector==="[data-balance-form]"?form:null;}};
  const click = selector => page.balanceWorkspace.handlers.click({target:{closest(value){return value===selector?button:null;}},preventDefault(){}});
  click("[data-balance-load-preset]");
  assert.match(page.balanceWorkspace.innerHTML,/response.data.quota \/ 500000/);
  assert.match(page.balanceWorkspace.innerHTML,/Bearer \{\{accessToken\}\}/);
  selected = "sub2api";click("[data-balance-load-preset]");
  assert.match(page.balanceWorkspace.innerHTML,/\/v1\/usage/);
  click("[data-balance-restore-default]");
  assert.match(page.balanceWorkspace.innerHTML,/\{\{baseUrl\}\}\/user\/balance/);
  assert.doesNotMatch(page.balanceWorkspace.innerHTML,/response.data.quota \/ 500000|cc-switch/);
  for (const secret of ["keep-api-key","keep-access-token","keep-proxy"]) assert.match(page.balanceWorkspace.innerHTML,new RegExp(secret));
  assert.equal(page.bridgeRequests.some(([method])=>method==="POST"),false);
  page.page.unmount();
});


test("AstrBot connection switch defaults to the default source, lists sources and excludes manual credentials from test and save", async () => {
  const script = "({request:{url:'{{baseUrl}}/user/balance'},extractor:r=>({remaining:1})})";
  const page = harness({balanceSource:{source:"plugin",source_state:"configured",advanced_enabled:true,
    advanced_script:script,advanced_base_url:"https://manual.example.test",advanced_from_astrbot:false,
    astrbot_default_provider_id:"source-a",astrbot_providers:[{id:"source-a",enabled:true},{id:"source-b",enabled:true}]}});
  page.page.mount(page.root);await new Promise(resolve => setImmediate(resolve));
  page.page.select("config-balance:perception-detail-balance-source");
  await new Promise(resolve => setImmediate(resolve));
  editBalanceField(page,"advanced_api_key","manual-secret");
  editBalanceField(page,"advanced_proxy_url","http://user:manual-proxy@localhost:1080");
  editBalanceField(page,"advanced_from_astrbot",true,null,true);
  assert.match(page.balanceWorkspace.innerHTML,/跟随 AstrBot 默认模型所属供应商（source-a）/);
  assert.match(page.balanceWorkspace.innerHTML,/value="source-b"/);
  assert.doesNotMatch(page.balanceWorkspace.innerHTML,/name="advanced_base_url"|name="advanced_api_key"|name="advanced_proxy_url"|manual-secret|manual-proxy/);
  editBalanceField(page,"advanced_provider_id","source-b",null,true);
  const form = balanceForm({});
  const button = {closest(selector){return selector==="[data-balance-form]"?form:null;}};
  page.balanceWorkspace.handlers.click({target:{closest(selector){return selector==="[data-balance-test]"?button:null;}},preventDefault(){}});
  await new Promise(resolve => setImmediate(resolve));
  const tested = page.bridgeRequests.find(([method,route])=>method==="POST"&&route==="host-options/balance/test");
  assert.ok(tested);
  assert.equal(tested[2].changes.advanced_from_astrbot,true);
  assert.equal(tested[2].changes.advanced_provider_id,"source-b");
  for (const key of ["advanced_base_url","advanced_api_key","advanced_proxy_url","clear_advanced_api_key","clear_advanced_proxy_url"])
    assert.equal(Object.hasOwn(tested[2].changes,key),false);
  // Toggling off restores the exact manual draft and makes it editable again.
  editBalanceField(page,"advanced_from_astrbot",false,null,true);
  assert.match(page.balanceWorkspace.innerHTML,/manual-secret/);
  assert.match(page.balanceWorkspace.innerHTML,/manual-proxy/);
  assert.match(page.balanceWorkspace.innerHTML,/name="advanced_base_url"/);
  editBalanceField(page,"advanced_from_astrbot",true,null,true);
  page.balanceWorkspace.handlers.submit({target:{closest(selector){return selector==="[data-balance-form]"?form:null;}},preventDefault(){}});
  await new Promise(resolve => setImmediate(resolve));
  const saved = page.bridgeRequests.find(([method,route])=>method==="POST"&&route==="host-options/balance");
  assert.ok(saved);
  assert.equal(saved[2].changes.advanced_provider_id,"source-b");
  assert.equal(Object.hasOwn(saved[2].changes,"advanced_api_key"),false);
  page.page.unmount();
});

test("deleted AstrBot source remains visible as invalid and cannot submit a query", async () => {
  const page = harness({balanceSource:{source:"plugin",source_state:"invalid",advanced_enabled:true,
    advanced_script:"SCRIPT",advanced_from_astrbot:true,advanced_provider_id:"deleted-source",
    astrbot_default_provider_id:"source-a",astrbot_providers:[{id:"source-a",enabled:true}]}});
  page.page.mount(page.root);await new Promise(resolve => setImmediate(resolve));
  page.page.select("config-balance:perception-detail-balance-source");
  await new Promise(resolve => setImmediate(resolve));
  assert.match(page.balanceWorkspace.innerHTML,/deleted-source（已失效，请重新选择）/);
  const form = balanceForm({});
  page.balanceWorkspace.handlers.submit({target:{closest(selector){return selector==="[data-balance-form]"?form:null;}},preventDefault(){}});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(page.bridgeRequests.some(([method])=>method==="POST"),false);
  assert.match(page.balanceWorkspace.innerHTML,/所选 AstrBot 供应商不可用/);
  page.page.unmount();
});

test("overview shows parallel web exploration alongside AI daily RSS without conflict", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  page.emit({
    ...page.snapshot,
    news: {
      ready: true, assembled: true, networkStatus: "succeeded", itemCount: 8,
      label: "橘鸦AI早报", sourceKind: "rss",
      explorationEnabled: true, explorationInterests: "古典钢琴,甜品",
      explorationIntervalHours: 8, explorationResultCount: 6,
      explorationSearchReady: true, explorationSearchLabel: "AstrBot 网页搜索",
      explorationNoteCount: 2,
      externalSelfLinkEnabled: true, lastCheckedAt: "2026-10-01 17:50",
    },
  });
  assert.match(page.root.innerHTML, /AI 日报已装配/);
  assert.match(page.root.innerHTML, /已并行开启网络探索/);
  assert.match(page.page.preview("ext-external"), /并行启用 · AstrBot 网页搜索 · 已记 2 条笔记/);
  page.page.unmount();
});

test("overview shows the host default UID repair alongside usable web exploration", async () => {
  const page = harness();
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));
  page.emit({...page.snapshot, news:{
    ready:false, assembled:false, label:"B 站动态", sourceKind:"bilibili",
    networkStatus:"configuration_error", failureCode:"news_bilibili_uid_invalid",
    failureMessage:"请填写有效的 B 站 UID。修改位置为 AstrBot 插件配置的「AI 资讯来源（宿主级默认）」。",
    explorationEnabled:true, explorationSearchReady:true,
  }});
  assert.match(page.root.innerHTML, /B 站动态已暂停/);
  assert.match(page.root.innerHTML, /请填写有效的 B 站 UID/);
  assert.match(page.root.innerHTML, /已并行开启网络探索/);
  assert.doesNotMatch(page.root.innerHTML, /news_bilibili_uid_invalid/);
  const preview = page.page.preview("ext-external");
  assert.match(preview, /修复方式/);
  assert.match(preview, /AstrBot 插件配置/);
  page.page.unmount();
});

test("four-state model classifies camera, screen, recalls, and mihome accurately without false pending or off", async () => {
  const page = harness({recallEnabled:true, recallEntries:[]});
  // Override runtime to test: camera disabled, screen empty, recalls enabled+0.
  page.runtime.camera = {state:"disabled", reason:"camera_disabled", enabled:false};
  page.runtime.screen = {state:"empty"};
  // Override extensions bridge to return 0 mapped MiHome devices while enabled.
  const origBridge = page.product.bridgeNow;
  page.product.bridgeNow = () => {
    const b = origBridge();
    return {
      ...b,
      apiGet: async (route, query) => {
        if (route === "extensions") {
          return {extensions:{reality:{settings:{enabled:true,mihome:{enabled:true}},management:{mihome:{
            tool_settings:{enable_readonly_tool:true},snapshot_at:"2026-10-01 17:55",devices:[]}}}}};
        }
        return b.apiGet(route, query);
      },
    };
  };
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  const html = page.root.innerHTML;
  const card = id => html.match(new RegExp(`<button[^>]*id="perception-channel-${id}"[\\s\\S]*?<\\/button>`))?.[0] || "";
  assert.match(card("device-camera"), /is-off/);
  assert.match(card("device-camera"), /已关闭/);
  assert.doesNotMatch(card("device-camera"), /is-pending/);

  assert.match(card("device-screen"), /is-standby/);
  assert.match(card("device-screen"), /已就绪·暂无解读/);

  assert.match(card("device-recalls"), /is-standby/);
  assert.match(card("device-recalls"), /已开启·暂无撤回/);
  assert.doesNotMatch(card("device-recalls"), /is-off/);

  assert.match(card("device-mihome"), /is-standby/);
  assert.match(card("device-mihome"), /已开启·未映射设备/);
  assert.doesNotMatch(card("device-mihome"), /is-pending/);

  // Now switch camera to enabled + awaiting request -> standby (not pending).
  page.runtime.camera = {state:"ready", reason:"no_recent_observation", enabled:true};
  await page.page.refresh();
  const cameraStandby = page.root.innerHTML.match(/<button[^>]*id="perception-channel-device-camera"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(cameraStandby, /is-standby/);
  assert.match(cameraStandby, /全局已开启/);

  // Camera missing consent -> pending.
  page.runtime.camera = {state:"blocked", reason:"camera_consent_missing", enabled:true};
  await page.page.refresh();
  const cameraPending = page.root.innerHTML.match(/<button[^>]*id="perception-channel-device-camera"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(cameraPending, /is-pending/);
  assert.match(cameraPending, /需授权/);
  assert.match(cameraPending, /等待此私聊授权/);
  page.page.unmount();
});

test("top summary pills open a compact popover and jump directly to matching perception items", async () => {
  const page = harness({recallEnabled:true, recallEntries:[]});
  page.runtime.screen = {state:"empty"};
  page.runtime.camera = {state:"disabled", reason:"camera_disabled", enabled:false};
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  assert.match(page.root.innerHTML, /data-summary-state="standby"/);
  assert.match(page.root.innerHTML, /data-summary-state="pending"/);
  assert.match(page.root.innerHTML, /data-summary-state="off"/);
  assert.doesNotMatch(page.root.innerHTML, /id="perception-summary-popover"/);

  const click = (selector, dataset) => page.root.handlers.click({target:{closest(value) {
    return value === selector ? {dataset} : null;
  }}});

  // Click standby pill -> opens popover listing screen & recalls.
  click("[data-summary-state]", {summaryState:"standby"});
  assert.match(page.root.innerHTML, /id="perception-summary-popover"/);
  assert.match(page.root.innerHTML, /已开待命/);
  assert.match(page.root.innerHTML, /data-summary-jump="device-screen"/);
  assert.match(page.root.innerHTML, /data-summary-jump="device-recalls"/);

  // Clicking jump activates the target item and closes the popover.
  click("[data-board-goto]", {
    boardGoto:"config-device:perception-detail-screen",
    boardSingle:"true",
    perceptionItem:"device-screen",
    itemTitle:"识屏",
    summaryJump:"device-screen",
  });
  assert.doesNotMatch(page.root.innerHTML, /id="perception-summary-popover"/);
  assert.equal(page.tabActivations.at(-1)[1].itemId, "device-screen");

  // Open off pill and close with close button.
  click("[data-summary-state]", {summaryState:"off"});
  assert.match(page.root.innerHTML, /data-summary-jump="device-camera"/);
  click("[data-summary-close]", {});
  assert.doesNotMatch(page.root.innerHTML, /id="perception-summary-popover"/);
  page.page.unmount();
});

test("important dates card distinguishes year-round configured dates from unconfigured empty state", async () => {
  const page = harness({contactDates:[], contactLookaheadDays:7});
  page.page.mount(page.root);
  await new Promise(resolve => setImmediate(resolve));

  // Configured dates exist outside the 7-day lookahead window -> standby + countdown, never off.
  page.emit({
    ...page.snapshot,
    contact: {
      ...page.snapshot.contact,
      dates: "[]",
      lookaheadDays: 7,
      lookahead_days: 7,
      configured_count: 2,
      configured_items: [
        {label:"角色生日", date_text:"11月15日", source:"角色档案", days_until:45, calendar:"gregorian"},
        {label:"相识纪念日", date_text:"12月20日", source:"自定义重要日期", days_until:80, calendar:"gregorian"},
      ],
      next_upcoming: {label:"角色生日", date_text:"11月15日", source:"角色档案", days_until:45, calendar:"gregorian"},
    },
  });
  const datesCard = page.root.innerHTML.match(/<button[^>]*id="perception-channel-env-dates"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(datesCard, /is-standby/);
  assert.match(datesCard, /已配置 2 项/);
  assert.match(datesCard, /近 7 天无节日 · 下一项：角色生日（45 天后）/);
  const datesPreview = page.page.preview("env-dates");
  assert.match(datesPreview, /角色生日/);
  assert.match(datesPreview, /相识纪念日/);
  assert.match(datesPreview, /角色档案 · 11月15日 · 45 天后/);

  // Truly zero configured dates -> off + 未配置.
  page.emit({
    ...page.snapshot,
    contact: {
      ...page.snapshot.contact,
      dates: "[]",
      lookaheadDays: 7,
      lookahead_days: 7,
      configured_count: 0,
      configured_items: [],
      next_upcoming: null,
    },
  });
  const emptyCard = page.root.innerHTML.match(/<button[^>]*id="perception-channel-env-dates"[\s\S]*?<\/button>/)?.[0] || "";
  assert.match(emptyCard, /is-off/);
  assert.match(emptyCard, /未配置/);
  page.page.unmount();
});
