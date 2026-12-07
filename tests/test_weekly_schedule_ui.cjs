"use strict";
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const test=require("node:test");
const vm=require("node:vm");

const repoRoot=path.resolve(__dirname,"..");
const pageDir=path.join(repoRoot,"pages","陪伴小屋");

function loadMaintenance() {
  const window={};
  const context={window,TextEncoder,Intl,Date,Number,String,Array,Object,Set,Map,JSON,Error,Math,RegExp,Boolean};
  vm.runInNewContext(fs.readFileSync(path.join(pageDir,"state-maintenance.js"),"utf8"),context);
  return window.CompanionStateMaintenance;
}

const BASE_PLANNING={
  schedule_simulation_mode:"orchestrated",
  planning_timezone:"Asia/Shanghai",
  planning_horizon_days:90,
  planning_refine_minutes:15,
  planning_max_items:12,
  planning_outfit_prompt_enabled:false,
  planning_prompt:"",
  planning_annual_calendars:"",
  planning_weekly_schedule:"",
  planning_weather_enabled:false,
  planning_weather_location:"",
  planning_weather_max_age_minutes:120,
  planning_enabled:true,
  calendar_enabled:true,
};

test("周期课表字段注册、全局搜索别名与基础校验对齐后端契约",()=>{
  const m=loadMaintenance();
  assert.ok(m.fields("planning").includes("planning_weekly_schedule"));
  assert.equal(m.label("planning_weekly_schedule"),"周期课表与固定排班");
  assert.equal(m.validField("planning_weekly_schedule",""),true);
  assert.equal(m.validField("planning_weekly_schedule",undefined),true);
  assert.equal(m.validField("planning_weekly_schedule","not-json"),false);
  assert.equal(m.validField("planning_weekly_schedule",JSON.stringify({schema:"wrong.v1",entries:[]})),false);

  const valid=JSON.stringify({
    schema:"companion.weekly-schedule.v1",
    term_start:"2026-09-01",
    term_end:"2027-01-20",
    skip_holidays:true,
    slots:{"1-2":{start:"08:00",end:"09:40"}},
    entries:[
      {weekday:1,slot:"1-2",title:"高等数学",location:"A201",parity:"odd",weeks:[1,16]},
      {weekday:1,slot:"1-2",title:"大学物理",parity:"even",weeks:[1,16]},
    ],
  });
  assert.equal(m.validField("planning_weekly_schedule",valid),true);

  const overlap=JSON.stringify({
    schema:"companion.weekly-schedule.v1",
    entries:[
      {weekday:1,start:"08:00",end:"09:30",title:"A"},
      {weekday:1,start:"09:00",end:"10:00",title:"B"},
    ],
  });
  assert.equal(m.validField("planning_weekly_schedule",overlap),false);
  assert.match(m.weeklyScheduleProblem(overlap),/时间重叠/);

  const missingTerm=JSON.stringify({
    schema:"companion.weekly-schedule.v1",
    entries:[{weekday:2,start:"08:00",end:"09:00",title:"实验课",parity:"odd"}],
  });
  assert.equal(m.validField("planning_weekly_schedule",missingTerm),false);
  assert.match(m.weeklyScheduleProblem(missingTerm),/学期开始日期/);

  const searchEntry=m.searchEntries().find(item=>item.field==="planning_weekly_schedule");
  assert.ok(searchEntry);
  assert.ok(searchEntry.aliases.includes("课表"));
  assert.ok(searchEntry.aliases.includes("固定排班"));
});

test("可视化周课表交互（新建、节次、周几切换、条目编辑、逐日覆盖与清空）可双向同步并正常归一化",()=>{
  const m=loadMaintenance();
  let raw=m.weeklyAction("","init");
  assert.ok(m.weeklySchedule(raw));

  raw=m.applyWeeklyInput(raw,"term_start","2026-09-01");
  raw=m.applyWeeklyInput(raw,"term_end","2027-01-20");
  raw=m.applyWeeklyInput(raw,"skip_holidays","",true);

  raw=m.weeklyAction(raw,"add-slot");
  raw=m.applyWeeklyInput(raw,"slot.0.key","1-2");
  raw=m.applyWeeklyInput(raw,"slot.0.start","08:00");
  raw=m.applyWeeklyInput(raw,"slot.0.end","09:40");

  raw=m.weeklyAction(raw,"select-day",{day:"3"});
  raw=m.weeklyAction(raw,"add-entry",{day:"3"});
  raw=m.applyWeeklyInput(raw,"entry.0.title","数据结构");
  raw=m.applyWeeklyInput(raw,"entry.0.location","教学楼 B102");
  raw=m.applyWeeklyInput(raw,"entry.0.parity","odd");
  raw=m.applyWeeklyInput(raw,"entry.0.week_start","1");
  raw=m.applyWeeklyInput(raw,"entry.0.week_end","16");

  raw=m.weeklyAction(raw,"add-override");
  raw=m.applyWeeklyInput(raw,"override.0.date","2026-10-10");
  raw=m.applyWeeklyInput(raw,"override.0.action","replace");
  raw=m.applyWeeklyInput(raw,"override.0.reason","按学校通知补周三课");
  raw=m.weeklyAction(raw,"add-override-entry",{index:"0"});
  raw=m.applyWeeklyInput(raw,"override.0.entry.0.title","数据结构（补课）");
  raw=m.applyWeeklyInput(raw,"override.0.entry.0.slot","1-2");

  assert.equal(m.weeklyScheduleProblem(raw),"");
  const norm=m.normalized("planning",{...BASE_PLANNING,planning_weekly_schedule:raw});
  const parsed=JSON.parse(norm.planning_weekly_schedule);
  assert.equal(parsed.schema,"companion.weekly-schedule.v1");
  assert.equal(parsed.term_start,"2026-09-01");
  assert.deepEqual(parsed.slots["1-2"],{start:"08:00",end:"09:40"});
  assert.equal(parsed.entries.length,1);
  assert.equal(parsed.entries[0].weekday,3);
  assert.equal(parsed.entries[0].slot,"1-2");
  assert.equal(parsed.entries[0].title,"数据结构");
  assert.deepEqual(parsed.entries[0].weeks,[1,16]);
  assert.equal(parsed.overrides["2026-10-10"].action,"replace");
  assert.equal(parsed.overrides["2026-10-10"].entries[0].title,"数据结构（补课）");

  const formHtml=m.form({kind:"planning",values:{...BASE_PLANNING,planning_weekly_schedule:raw}},String);
  assert.match(formHtml,/周期课表与固定排班/);
  assert.match(formHtml,/state-weekly-day-3/);
  assert.match(formHtml,/数据结构/);
  assert.match(formHtml,/逐日覆盖/);

  const summaryHtml=m.planningSummary({settings:{...BASE_PLANNING,planning_weekly_schedule:raw},planning:{enabled:true,running:false}},String);
  assert.match(summaryHtml,/固定周课表/);
  assert.match(summaryHtml,/1 条周期安排/);
  assert.match(summaryHtml,/1 项逐日覆盖/);

  assert.equal(m.weeklyAction(raw,"clear"),"");
  const emptySummary=m.planningSummary({settings:{...BASE_PLANNING,planning_weekly_schedule:""},planning:{enabled:true,running:false}},String);
  assert.match(emptySummary,/未配置/);
});
