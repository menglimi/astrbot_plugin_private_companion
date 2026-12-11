/* 状态页配置项（周期能量/提示词、心情动力学、每日巡视、日程与天气）的单元测试。
 *
 * 这些字段此前只存在于后端注册表，页面没有控件。接入时发现两个页面自身的坑，
 * 各锁一条：
 *   1. normalized()/field() 的数字下限写死为 1，而阶段能量是 −50–30，
 *      负值会被**页面自己**拦下或在浏览器层判定非法；
 *   2. cycle 分组的顺序被 form() 的 slice(0,6)/slice(6,12) 依赖，
 *      新字段插在前面会让「阶段时长」渲染到别的字段上。
 * planning 字段按完整组读写，旧宿主缺少必要字段时整套设置保持只读。
 */
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const vm=require("node:vm");
const {test}=require("node:test");

const pageRoot=path.resolve(__dirname,"../pages/陪伴小屋");
const stateStyles=fs.readFileSync(path.join(pageRoot,"state-page.css"),"utf8");
function load(){
  const context=vm.createContext({window:{},Intl,Date,TextEncoder});
  vm.runInContext(fs.readFileSync(path.join(pageRoot,"state-maintenance.js"),"utf8"),context,
    {filename:"state-maintenance.js"});
  return context.window.CompanionStateMaintenance;
}
const PHASES=["menstrual","follicular","pre_ovulation","ovulation","luteal","pms"];
/* 一份能被 normalized 接受的完整 cycle 取值，字段名与 shape 都照后端 DEFAULTS。
   mood 三项虽不渲染控件，仍在 groups.cycle 里，必须一并提供。 */
function cycleValues(){
  return {cycle_enabled:true,cycle_mode:"basic",cycle_timezone:"Asia/Shanghai",
    cycle_initialization:"natural",cycle_variation_enabled:false,cycle_discomfort_enabled:false,
    cycle_expression_prompt:"",cycle_link_intensity:false,cycle_discomfort_chance:55,
    cycle_discomfort_types:"痛经,头痛,腰酸,乏力",
    ...Object.fromEntries(PHASES.map(phase=>[`cycle_${phase}_days`,3])),
    ...Object.fromEntries(PHASES.flatMap(phase=>[[`cycle_${phase}_energy`,0],
      [`cycle_${phase}_prompt`,"正常"],[`cycle_${phase}_mood`,"平稳"]]))};
}
/* vm 里造出来的数组是另一个 realm 的 Array，deepEqual 会因原型不同而失败。 */
const sameList=(left,right)=>{
  assert.equal(left.length,right.length);
  left.forEach((value,index)=>assert.equal(value,right[index],`第 ${index} 项`));
};

test("QQ 展示开关保存角色级优先策略，输入提示仍属于当前私聊窗口",async()=>{
  for(const windowSelected of [false,true]){
    const context=vm.createContext({window:{},Intl,Date,TextEncoder,structuredClone,
      crypto:{randomUUID:()=>"operation-1"}});
    for(const module of ["state-maintenance.js","state-editor.js"]){
      vm.runInContext(fs.readFileSync(path.join(pageRoot,module),"utf8"),context,{filename:module});
    }
    const writes=[];
    const editor=context.window.CompanionStateEditor.create({
      api:async(method,path,body)=>{
        writes.push({method,path,body});
        return {operation_id:"operation-1"};
      },
      changed(){},refresh:async()=>{},failed(){},
    });
    editor.setScope({installation_id:"install",operator_id:"operator",path:"state/target",window_selected:windowSelected});
    editor.setStatus({
      role_edit_token:"role-edit",edit_token:windowSelected?"window-edit":null,
      settings:{presence_enabled:true,online_status_enabled:false,
        ...(windowSelected?{typing_enabled:true,typing_refresh_seconds:4}:{})},
    });
    assert.equal(editor.open("settings"),true);
    const html=editor.markup({feature:"presentation"});
    assert.match(html,/data-state-field="online_status_enabled" type="checkbox"/);
    assert.match(html,/data-state-field="presence_priority"/);
    assert.match(html,/<option value="custom_first" selected>/);
    assert.match(html,/<option value="online_first"/);
    assert.equal(html.includes('data-state-field="typing_enabled"'),windowSelected);
    assert.equal(html.includes('data-state-field="typing_refresh_seconds"'),windowSelected);

    const change=(name,properties)=>editor.input({
      target:{matches:selector=>selector==="[data-state-field]",dataset:{stateField:name},...properties},
    });
    change("online_status_enabled",{type:"checkbox",checked:true});
    change("presence_priority",{type:"select-one",value:"online_first"});
    if(windowSelected)change("typing_refresh_seconds",{type:"number",value:"6"});
    editor.submit({target:{id:"state-edit-form"},preventDefault(){}});
    await new Promise(setImmediate);
    assert.equal(writes.length,1);
    const {method,path:route,body}=writes[0];
    assert.equal(method,"POST");
    assert.equal(route,"state/target/command");
    assert.equal(body.action,windowSelected?"configure":"configure_role");
    assert.equal(body.role_edit_token,"role-edit");
    assert.equal(body.edit_token,windowSelected?"window-edit":undefined);
    assert.deepEqual(body.changes,{online_status_enabled:true,presence_priority:"online_first",
      ...(windowSelected?{typing_refresh_seconds:6}:{})});
    editor.destroy();
  }
});

test("阶段能量接受负数，且拒绝超出 −50–30 的值",()=>{
  const m=load();
  for(const [name,value,ok] of [["cycle_menstrual_energy",-12,true],["cycle_pms_energy",-8,true],
      ["cycle_ovulation_energy",30,true],["cycle_ovulation_energy",31,false],
      ["cycle_menstrual_energy",-51,false],["cycle_menstrual_energy",1.5,false]]){
    assert.equal(m.validField(name,value),ok,`${name}=${value} 期望 ${ok}`);
  }
  /* 真实回归点：负值此前被写死的 `value>=1` 判为非法。 */
  const values={...cycleValues(),cycle_menstrual_energy:-12};
  assert.equal(m.normalized("cycle",values).cycle_menstrual_energy,-12);
});

test("六个阶段都有能量与提示词，提示词上限 512 字",()=>{
  const m=load();
  for(const phase of PHASES){
    assert.equal(m.validField(`cycle_${phase}_energy`,0),true,phase);
    assert.equal(m.validField(`cycle_${phase}_prompt`,"正常"),true,phase);
    assert.equal(m.validField(`cycle_${phase}_prompt`,"长".repeat(512)),true,phase);
    assert.equal(m.validField(`cycle_${phase}_prompt`,"长".repeat(513)),false,phase);
  }
  /* 六个 _mood 氛围词刻意不接控件，但仍必须声明后端真正用的 80 字上限：
     闭包检查会读它们，页面按默认 2048 放行会让整份周期设置被后端退回。 */
  for(const phase of PHASES){
    assert.equal(m.validField(`cycle_${phase}_mood`,"疲惫"),true,phase);
    assert.equal(m.validField(`cycle_${phase}_mood`,"长".repeat(80)),true,phase);
    assert.equal(m.validField(`cycle_${phase}_mood`,"长".repeat(81)),false,phase);
  }
});

test("周期不适概率与体感清单有界，状态强度联动可编辑",()=>{
  const m=load();
  for(const value of [0,55,100])assert.equal(m.validField("cycle_discomfort_chance",value),true,String(value));
  for(const value of [-1,101,55.5,"55"])assert.equal(m.validField("cycle_discomfort_chance",value),false,String(value));
  for(const value of ["", "痛经,腰酸", "恶心,情绪低落"])
    assert.equal(m.validField("cycle_discomfort_types",value),true,value);
  for(const value of ["胃痛", "痛经,痛经", "痛经,未知"])
    assert.equal(m.validField("cycle_discomfort_types",value),false,value);
  assert.equal(m.validField("cycle_link_intensity",true),true);
  assert.equal(m.normalized("cycle",{...cycleValues(),cycle_discomfort_chance:"72"}).cycle_discomfort_chance,72);
  assert.equal(m.normalized("cycle",{...cycleValues(),cycle_discomfort_types:"恶心,痛经"}).cycle_discomfort_types,"痛经,恶心");
  assert.equal(m.toggleChecklist("cycle_discomfort_types","痛经,头痛","恶心",true),"痛经,头痛,恶心");
  assert.equal(m.toggleChecklist("cycle_discomfort_types","痛经,头痛","痛经",false),"头痛");
});

test("cycle 分组前十二位保持开关/模式/天数/表达偏好的既有顺序",()=>{
  const m=load();
  const names=m.fields("cycle");
  sameList(names.slice(0,6),["cycle_enabled","cycle_mode","cycle_timezone","cycle_initialization",
    "cycle_variation_enabled","cycle_discomfort_enabled"]);
  sameList(names.slice(6,12),PHASES.map(phase=>`cycle_${phase}_days`));
  assert.equal(names[12],"cycle_expression_prompt");
  /* 第十二位之后：六阶段 × (能量 + 提示词 + 氛围词) + 普通聊天阶段表达建议。 */
  assert.equal(names.length,17+PHASES.length*3);
  sameList(names.slice(13,16),["cycle_link_intensity","cycle_discomfort_chance","cycle_discomfort_types"]);
  assert.equal(names[names.length-1],"reply_cycle_hint_mode");
});

test("心情动力学三项有界，概率按 0–1 判定",()=>{
  const m=load();
  assert.equal(m.validField("mood_update_probability",0.6),true);
  assert.equal(m.validField("mood_update_probability",0.6*1),true);
  for(const value of [-0.1,1.1,"0.6",null])assert.equal(m.validField("mood_update_probability",value),false,String(value));
  assert.equal(m.validField("mood_update_max_delta",1),true);
  assert.equal(m.validField("mood_update_max_delta",4),true);
  assert.equal(m.validField("mood_update_max_delta",5),false);
  assert.equal(m.validField("mood_decay_half_life_minutes",5),true);
  assert.equal(m.validField("mood_decay_half_life_minutes",1440),true);
  assert.equal(m.validField("mood_decay_half_life_minutes",4),false);
  /* 总闸必须在分组里，否则三项参数没有开关可依赖。 */
  assert.equal(m.fields("mood")[0],"mood_enabled");
});

test("每日巡视的时刻必须是 HH:MM，保留天数 3–180",()=>{
  const m=load();
  for(const value of ["04:00","23:59","00:00"])assert.equal(m.validField("daily_state_patrol_time",value),true,value);
  /* 后端的 parse_patrol_time 拒绝秒与时区后缀，页面要在本地就拦下。 */
  for(const value of ["4:00","04:00:00","24:00","04:60","","04:00Z"])assert.equal(m.validField("daily_state_patrol_time",value),false,value);
  assert.equal(m.validField("daily_state_patrol_retention_days",3),true);
  assert.equal(m.validField("daily_state_patrol_retention_days",180),true);
  assert.equal(m.validField("daily_state_patrol_retention_days",2),false);
  assert.equal(m.validField("daily_state_patrol_retention_days",181),false);
});

test("范围提示按字段下限生成，负值字段不显示成 1–30",()=>{
  const m=load();
  const values={...cycleValues(),cycle_pms_energy:99};
  assert.throws(()=>m.normalized("cycle",values),/-50–30 之间/);
});

test("新分区都注册了标题，且字段都能读出标签",()=>{
  const m=load();
  for(const kind of ["health","hunger","mood","patrol"])assert.equal(typeof m.titles[kind],"string",kind);
  for(const name of ["mood_update_probability","daily_state_patrol_time","cycle_ovulation_prompt"])
    assert.notEqual(m.label(name),name,`${name} 缺标签`);
});

test("后台维护授权范围只接受 window/role，并在状态设置中可选",()=>{
  const m=load();
  assert.equal(m.validField("maintenance_grant_scope","window"),true);
  assert.equal(m.validField("maintenance_grant_scope","role"),true);
  assert.equal(m.validField("maintenance_grant_scope","all"),false);
  assert.equal(m.label("maintenance_grant_scope"),"后台维护授权范围");
  assert.ok(m.fields("home").includes("maintenance_grant_scope"));
  const form=m.form({kind:"home",values:{enabled:true,maintenance_grant_scope:"role",maintenance_minutes:30}},String);
  assert.match(form,/仅当前私聊窗口/);
  assert.match(form,/整个角色/);
});

test("睡眠模拟与按角色作息自动入睡在状态设置中明确区分",()=>{
  const m=load();
  const form=m.form({kind:"home",values:{enabled:true,maintenance_minutes:30,sleep_enabled:true,
    home_show_sleep:true,home_only_special_sleep:false}},String);
  assert.match(form,/状态模拟与首页展示/);
  assert.match(form,/睡眠状态模拟与按角色作息自动入睡是两个独立开关/);
  assert.match(form,/自动作息需在「日记与生活」同时开启生活日程总开关和「按角色作息自动入睡」/);
  assert.match(form,/状态模拟/);
  assert.match(form,/首页展示/);
});

test("健康和饥饿分别暴露自己的配置字段",()=>{
  const m=load();
  assert.deepEqual([...m.fields("health")],["health_enabled","health_expression_prompt"]);
  assert.deepEqual([...m.fields("hunger")],["hunger_enabled","hunger_expression_prompt"]);
  assert.deepEqual([...m.fields("intensity")],["humanized_state_intensity","humanized_state_max_facets","humanized_state_max_chars","energy_expression_prompt"]);
  assert.equal(m.validField("health_expression_prompt","温和表达主观感受"),true);
  assert.equal(m.validField("hunger_expression_prompt","日常自然起伏"),true);
  assert.equal(m.validField("energy_expression_prompt","结合活动表达精力"),true);
  assert.equal(m.validField("health_expression_prompt","x".repeat(513)),false);
  const health=m.form({kind:"health",values:{health_enabled:true,health_expression_prompt:"温和表达主观感受"}},String);
  const hunger=m.form({kind:"hunger",values:{hunger_enabled:true,hunger_expression_prompt:"日常自然起伏"}},String);
  assert.match(health,/模拟健康感受/);
  assert.match(health,/health_expression_prompt/);
  assert.doesNotMatch(health,/模拟饥饿感受|hunger_expression_prompt/);
  assert.match(hunger,/模拟饥饿感受/);
  assert.match(hunger,/hunger_expression_prompt/);
  assert.doesNotMatch(hunger,/模拟健康感受|health_expression_prompt/);
});

test("日程设置明确提供连续 HDSI 与日程编排两种模式",()=>{
  const m=load();
  assert.equal(m.label("schedule_simulation_mode"),"日程模式");
  assert.equal(m.label("calendar_enabled"),"启用角色日程");
  assert.ok(m.fields("planning").includes("calendar_enabled"));
  assert.equal(m.fields("calendar").length,0);
  assert.ok(m.fields("planning").includes("schedule_simulation_mode"));
  assert.equal(m.validField("schedule_simulation_mode","continuous"),true);
  assert.equal(m.validField("schedule_simulation_mode","orchestrated"),true);
  assert.equal(m.validField("schedule_simulation_mode","unsupported"),false);
  assert.ok(m.fields("planning").includes("planning_annual_calendars"));
  assert.ok(m.fields("planning").includes("planning_outfit_prompt_enabled"));
  assert.deepEqual([...m.fields("weather")],["planning_weather_enabled","planning_weather_location","planning_weather_max_age_minutes"]);
  assert.equal(m.fields("planning").some(name=>name.startsWith("planning_weather_")),false);
  assert.equal(m.validField("planning_weather_location", ""), true);
  assert.equal(m.validField("planning_weather_location", JSON.stringify({name:"杭州"})), true);
  assert.equal(m.validField("planning_weather_location", JSON.stringify({name:"杭州",latitude:31.23,longitude:121.47,
    alert_city:"浙江省",alert_area:"杭州市"})), true);
  assert.equal(m.validField("planning_weather_location", JSON.stringify({name:"杭州",latitude:31.23})), false);
  assert.equal(m.weatherLocationValue({name:"杭州",latitude:"31.23",longitude:"121.47",alert_city:"",alert_area:""}),
    JSON.stringify({name:"杭州",latitude:31.23,longitude:121.47}));
  assert.equal(m.validField("planning_annual_calendars",""),true);
  assert.equal(m.validField("planning_annual_calendars","not-json"),false);
  assert.equal(m.validField("planning_weather_max_age_minutes",5),true);
  assert.equal(m.validField("planning_weather_max_age_minutes",121),false);
  const settings={schedule_simulation_mode:"orchestrated",planning_timezone:"Asia/Shanghai",planning_horizon_days:90,planning_refine_minutes:15,
    planning_max_items:12,planning_outfit_prompt_enabled:false,planning_prompt:"",planning_annual_calendars:"",planning_weather_enabled:false,
    planning_weather_location:JSON.stringify({name:"杭州"}),planning_weather_max_age_minutes:120,planning_enabled:true,calendar_enabled:true};
  const continuous=m.planningSummary({settings:{...settings,schedule_simulation_mode:"continuous"}},String);
  assert.match(continuous,/连续日程（HDSI）/);
  assert.match(continuous,/自动编排暂停/);
  assert.match(continuous,/state-planning-statusbar/);
  assert.match(continuous,/state-maintenance-summary/);
  const orchestrated=m.planningSummary({settings:{...settings,schedule_simulation_mode:"orchestrated"},
    planning:{enabled:true,calendar_enabled:true,running:false}},String);
  assert.match(orchestrated,/等待下次检查/);
  const form=m.form({kind:"planning",values:{...settings,schedule_simulation_mode:"continuous"}},String);
  assert.equal((form.match(/type="radio" name="schedule_simulation_mode"/g)||[]).length,2);
  assert.match(form,/围绕已接受的角色计划自然回应/);
  assert.match(form,/每天规划安排，每周补充长期节点/);
  assert.match(form,/编排范围/);
  assert.doesNotMatch(form,/data-state-field="planning_timezone"/);
  assert.match(form,/时区在「时间与日期」设置/);
  const datetime=m.form({kind:"datetime",values:settings},String);
  assert.match(datetime,/data-state-field="planning_timezone"[^>]*list="state-timezone-suggestions"/);
  assert.match(datetime,/<option value="Asia\/Tokyo">/);
  assert.equal(m.searchEntries().find(item=>item.field==="planning_timezone").section,"datetime");
  assert.match(form,/生活偏好/);
  assert.match(form,/年度日历/);
  assert.match(form,/年度日历/);
  assert.match(form,/调休/);
  assert.doesNotMatch(form,/天气与地点|角色所在地|坐标与官方预警区域|planning_weather_enabled/);
  assert.match(form,/对同一角色的所有私聊生效/);
  assert.match(form,/每个私聊的安排仍相互隔离/);
  assert.doesNotMatch(form,/当前窗口权限|此会话的日程读写/);
  assert.match(stateStyles,/\.state-feature-content-planning\{display:grid/);
  assert.match(stateStyles,/\.state-feature-content-planning>\.state-planning-panel,\.state-feature-content-planning>\.state-calendar-section\{[^}]*border:1px solid/);
  assert.match(stateStyles,/\.state-feature-detail\.state-feature-detail-planning\{padding:0;border:0/);
  assert.match(stateStyles,/\.state-feature-content-planning \.memory-button\{[^}]*border:1px solid var\(--t-line-firm\)/);
  assert.match(stateStyles,/\.state-planning-panel \.state-edit-actions>\.memory-button\[type=submit\]\{[^}]*background:var\(--t-ok-ink\)/);
  assert.match(stateStyles,/\.state-maintenance-summary>div\{[^}]*border:1px solid/);
  assert.match(stateStyles,/\.state-planning-group\{[^}]*border:1px solid/);
  assert.match(stateStyles,/@media\(max-width:900px\)\{\.state-feature-content-planning\{grid-template-columns:minmax\(0,1fr\)[^}]*\}/);
  const weatherForm=m.form({kind:"weather",values:{planning_weather_enabled:false,planning_weather_location:"",
    planning_weather_max_age_minutes:120}},String);
  assert.match(weatherForm,/天气信息最长沿用/);
  assert.match(weatherForm,/角色所在地/);
  assert.match(weatherForm,/坐标与官方预警区域/);
  assert.match(weatherForm,/同一角色的所有私聊共用此开关/);
});

test("日程密度支持简约留白、均衡日常与充实全天，并向后兼容缺省快照",()=>{
  const m=load();
  assert.equal(m.label("planning_density"),"日程密度");
  assert.ok(m.fields("planning").includes("planning_density"));
  assert.equal(m.validField("planning_density","sparse"),true);
  assert.equal(m.validField("planning_density","balanced"),true);
  assert.equal(m.validField("planning_density","full_day"),true);
  assert.equal(m.validField("planning_density","unsupported"),false);

  const base={schedule_simulation_mode:"orchestrated",planning_timezone:"Asia/Shanghai",planning_horizon_days:90,planning_refine_minutes:15,
    planning_max_items:12,planning_outfit_prompt_enabled:false,planning_prompt:"",planning_annual_calendars:"",planning_weather_enabled:false,
    planning_weather_location:"",planning_weather_max_age_minutes:120,planning_enabled:true,calendar_enabled:true};
  // Omitted planning_density defaults to balanced; explicit legacy sparse remains selectable.
  assert.equal(m.normalized("planning",base).planning_density,"balanced");
  assert.equal(m.normalized("planning",{...base,planning_density:"full_day"}).planning_density,"full_day");
  const form=m.form({kind:"planning",values:{...base,planning_density:"balanced"}},String);
  assert.match(form,/data-state-field="planning_density"/);
  assert.match(form,/简约留白（1–3 项）/);
  assert.match(form,/均衡日常（4–6 项）/);
  assert.match(form,/充实全天（6–10 项）/);
  assert.match(form,/value="balanced" selected/);
  const summary=m.planningSummary({settings:{...base,planning_density:"full_day"},planning:{enabled:true,running:false}},String);
  assert.match(summary,/充实全天（6–10 项）/);
});

test("普通私聊与主动联系状态注入模式支持完整状态与仅带当前感受，并兼容缺省快照",()=>{
  const m=load();
  for(const key of ["reply_state_injection_mode","proactive_state_injection_mode"]){
    assert.ok(m.fields("home").includes(key),key);
    assert.equal(m.validField(key,"full"),true,key);
    assert.equal(m.validField(key,"feeling_only"),true,key);
    assert.equal(m.validField(key,"compact"),false,key);
  }
  const homeBase={enabled:true,maintenance_grant_scope:"role",maintenance_minutes:30,
    energy_enabled:true,home_show_energy:true,health_enabled:true,home_show_health:true,home_only_special_health:false,
    hunger_enabled:true,home_show_hunger:true,home_only_special_hunger:false,sleep_enabled:true,home_show_sleep:true,home_only_special_sleep:false,
    cycle_enabled:false,home_show_cycle:true,home_only_special_cycle:false,mood_enabled:true,home_show_mood:true,
    busy_enabled:true,home_show_busy:true,home_only_special_busy:false,location_enabled:true,home_show_location:true};
  const normalizedDefault=m.normalized("home",homeBase);
  assert.equal(normalizedDefault.reply_state_injection_mode,"full");
  assert.equal(normalizedDefault.proactive_state_injection_mode,"full");
  const normalizedCustom=m.normalized("home",{...homeBase,reply_state_injection_mode:"feeling_only",proactive_state_injection_mode:"feeling_only"});
  assert.equal(normalizedCustom.reply_state_injection_mode,"feeling_only");
  assert.equal(normalizedCustom.proactive_state_injection_mode,"feeling_only");
  const form=m.form({kind:"home",values:{...homeBase,reply_state_injection_mode:"feeling_only",proactive_state_injection_mode:"full"}},String);
  assert.match(form,/前台状态注入模式/);
  assert.match(form,/data-state-field="reply_state_injection_mode"/);
  assert.match(form,/data-state-field="proactive_state_injection_mode"/);
  assert.match(form,/仅带当前感受/);
  const search=m.searchEntries();
  assert.ok(search.some(item=>item.field==="reply_state_injection_mode"&&item.aliases.includes("仅带当前感受")));
  assert.ok(search.some(item=>item.field==="proactive_state_injection_mode"&&item.aliases.includes("主动联系仅带当前感受")));
});

test("普通私聊状态投影样式支持结构化与自然体感描写并保留结构化缺省",()=>{
  const m=load();
  assert.ok(m.fields("home").includes("state_projection_style"));
  assert.equal(m.validField("state_projection_style","structured"),true);
  assert.equal(m.validField("state_projection_style","embodied_prose"),true);
  assert.equal(m.validField("state_projection_style","other"),false);
  const values={enabled:true,maintenance_grant_scope:"role",maintenance_minutes:30,
    energy_enabled:true,home_show_energy:true,health_enabled:true,home_show_health:true,home_only_special_health:false,
    hunger_enabled:true,home_show_hunger:true,home_only_special_hunger:false,sleep_enabled:true,home_show_sleep:true,home_only_special_sleep:false,
    cycle_enabled:false,home_show_cycle:true,home_only_special_cycle:false,mood_enabled:true,home_show_mood:true,
    busy_enabled:true,home_show_busy:true,home_only_special_busy:false,location_enabled:true,home_show_location:true};
  assert.equal(m.normalized("home",values).state_projection_style,"structured");
  const form=m.form({kind:"home",values:{...values,state_projection_style:"embodied_prose"}},String);
  assert.match(form,/data-state-field="state_projection_style"/);
  assert.match(form,/自然体感描写/);
  assert.ok(m.searchEntries().some(item=>item.field==="state_projection_style"&&item.aliases.includes("embodied_prose")));
});

test("普通聊天阶段表达建议支持默认/仅角色阶段偏好/关闭，且兼容缺省快照",()=>{
  const m=load();
  assert.ok(m.fields("cycle").includes("reply_cycle_hint_mode"));
  assert.equal(m.validField("reply_cycle_hint_mode","default"),true);
  assert.equal(m.validField("reply_cycle_hint_mode","phase_preference"),true);
  assert.equal(m.validField("reply_cycle_hint_mode","off"),true);
  assert.equal(m.validField("reply_cycle_hint_mode","invalid"),false);

  // Legacy cycle snapshot omitting reply_cycle_hint_mode defaults cleanly to "default".
  const legacy=cycleValues();
  assert.equal(m.normalized("cycle",legacy).reply_cycle_hint_mode,"default");
  assert.equal(m.normalized("cycle",{...legacy,reply_cycle_hint_mode:"phase_preference"}).reply_cycle_hint_mode,"phase_preference");
  assert.equal(m.normalized("cycle",{...legacy,reply_cycle_hint_mode:"off"}).reply_cycle_hint_mode,"off");

  m.selectCycleView("expression");
  const form=m.form({kind:"cycle",values:{...legacy,reply_cycle_hint_mode:"phase_preference"}},String);
  assert.match(form,/普通聊天阶段表达建议（仅影响聊天）/);
  assert.match(form,/data-state-field="reply_cycle_hint_mode"/);
  assert.match(form,/仅用角色阶段偏好/);
  assert.match(form,/关闭额外阶段建议/);
  const search=m.searchEntries();
  assert.ok(search.some(item=>item.field==="reply_cycle_hint_mode"&&item.section==="cycle"&&item.aliases.includes("仅用角色阶段偏好")));
});

test("后台状态与日记智能预筛引擎支持三模式、状态与治理维护双入口、缺省兼容与唯一全局搜索",()=>{
  const m=load();
  assert.equal(m.label("background_gate_engine"),"后台状态与日记智能预筛引擎");
  assert.ok(m.fields("home").includes("background_gate_engine"));
  assert.ok(m.fields("patrol").includes("background_gate_engine"));
  for(const mode of ["auto_jev","llm","rules_only"])assert.equal(m.validField("background_gate_engine",mode),true,mode);
  for(const bad of ["","jev","auto",null,123])assert.equal(m.validField("background_gate_engine",bad),false,String(bad));

  const patrolBase={daily_state_patrol_enabled:true,daily_state_patrol_time:"04:00",daily_state_patrol_retention_days:30};
  assert.equal(m.normalized("patrol",patrolBase).background_gate_engine,"auto_jev");
  assert.equal(m.normalized("patrol",{...patrolBase,background_gate_engine:"llm"}).background_gate_engine,"llm");

  const homeForm=m.form({kind:"home",values:{enabled:true,maintenance_grant_scope:"role",maintenance_minutes:30}},String);
  assert.match(homeForm,/data-state-field="background_gate_engine"/);
  assert.match(homeForm,/自动优先 Laya JEV/);
  assert.match(homeForm,/轻量 LLM 辅助/);
  assert.match(homeForm,/仅本地规则/);
  assert.match(homeForm,/value="auto_jev" selected/);

  const patrolForm=m.form({kind:"patrol",values:{...patrolBase,background_gate_engine:"rules_only"}},String);
  assert.match(patrolForm,/后台智能预筛/);
  assert.match(patrolForm,/data-state-field="background_gate_engine"/);
  assert.match(patrolForm,/value="rules_only" selected/);

  const matches=m.searchEntries().filter(item=>item.field==="background_gate_engine");
  assert.equal(matches.length,1,"background_gate_engine 在全局搜索中应仅保留唯一入口");
  assert.equal(matches[0].label,"后台状态与日记智能预筛引擎");
  assert.equal(matches[0].section,"home");
  assert.ok(matches[0].aliases.includes("Laya JEV"));
  assert.ok(matches[0].aliases.includes("后台预筛"));
});

test("后台状态对话预算与状态表达预算支持边界校验、缺省兼容与安全上限展示",()=>{
  const m=load();
  for(const [name,okVal,badVal] of [
    ["maintenance_dialogue_lookback_days",14,15],
    ["maintenance_dialogue_limit",0,65],
    ["maintenance_dialogue_max_chars",20000,20001],
    ["humanized_state_max_facets",0,9],
    ["humanized_state_max_chars",1200,1201],
  ]){
    assert.equal(m.validField(name,okVal),true,`${name}=${okVal}`);
    assert.equal(m.validField(name,badVal),false,`${name}=${badVal}`);
  }
  const legacyIntensity=m.normalized("intensity",{humanized_state_intensity:50,energy_expression_prompt:""});
  assert.equal(legacyIntensity.humanized_state_max_facets,0);
  assert.equal(legacyIntensity.humanized_state_max_chars,0);

  const intensityForm=m.form({kind:"intensity",values:{humanized_state_intensity:50,humanized_state_max_facets:3,humanized_state_max_chars:480,energy_expression_prompt:""}},String);
  assert.match(intensityForm,/状态表达预算/);
  assert.match(intensityForm,/你的设置 3 项 · 安全上限 8 项 · 实际生效 3 项/);
  assert.match(intensityForm,/你的设置 480 字 · 安全上限 1200 字 · 实际生效 480 字/);

  const homeForm=m.form({kind:"home",values:{enabled:true,maintenance_grant_scope:"role",maintenance_minutes:30,maintenance_dialogue_lookback_days:5,maintenance_dialogue_limit:20,maintenance_dialogue_max_chars:6000}},String);
  assert.match(homeForm,/后台维护对话预算/);
  assert.match(homeForm,/你的设置 5 天 · 安全上限 14 天 · 实际生效 5 天/);
  assert.match(homeForm,/你的设置 20 条 · 安全上限 64 条 · 实际生效 20 条/);
  assert.match(homeForm,/你的设置 6000 字 · 安全上限 20000 字 · 实际生效 6000 字/);
});
