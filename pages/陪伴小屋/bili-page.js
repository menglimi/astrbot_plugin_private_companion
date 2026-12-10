/* 陪伴小屋 · B站。
 *
 * 内容分六块：总览 / 历史 / 回复 / 动态 / 兴趣画像 / 能力设置。
 * 配置不在这里——67 个键全部在「能力设置」面板里（schema 驱动）。
 *
 * 数据接口：GET bili/overview · history · replies · dynamics · taste · taste/profile
 * 取数优先走宿主端点（CompanionProduct.request），端点没就绪时退到同目录的导出 JSON。
 * 两者字段名与 repository 返回一致，所以渲染层不区分数据来源。
 */
"use strict";
window.CompanionBiliPage=(()=>{
  const esc=value=>String(value??"").replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const TABS=[
    ["overview","总览"],
    ["history","历史"],
    ["replies","回复"],
    ["dynamics","动态"],
    ["taste","兴趣画像"],
    ["config","能力设置"],
  ];

  /* ── 页面状态 ───────────────────────────────────────────────────── */
  let root=null,tab="overview",data={},notice="",events=null,loading=true;
  /* 是否已经发起过一次读取。与 root 解耦：宿主会反复 mount、host 元素也会换。 */
  let started=false;

  /* ── 取数 ───────────────────────────────────────────────────────── */
  /* 首选走宿主端点（bili/overview · history · replies · dynamics · taste · taste/profile），
     与小屋其它页同一套桥接与错误翻译。端点没就绪时退到同目录的导出 JSON，
     这样后端没起或没建角色时页面仍能看数据，只是数据不会自动更新。 */
  const API_BASE="bili/";
  const DATA_URL="./bili-data.json", TASTE_URL="./bili-taste.json";

  const request=(method,suffix,params)=>{
    const product=window.CompanionProduct;
    if(!product||typeof product.request!=="function")throw new Error("bridge_unavailable");
    return product.request(method,API_BASE+suffix,params||{});
  };

  /* 桥没到时 product.request 会先等 whenBridgeReady（默认 10 秒）。
     页面不能跟着空等这么久——等不到就早一点落到兜底，先把数据给出来。 */
  const LIVE_BUDGET_MS=4000;
  const withinBudget=p=>Promise.race([p,
    new Promise((_,reject)=>setTimeout(()=>reject(new Error("live_timeout")),LIVE_BUDGET_MS))]);

  async function readLive(){
    const [overview,history,replies,dynamics,taste,tasteProfile]=await withinBudget(Promise.all([
      request("GET","overview"),
      request("GET","history",{limit:100}),
      request("GET","replies",{limit:100}),
      request("GET","dynamics",{limit:100}),
      request("GET","taste"),
      request("GET","taste/profile"),
    ]));
    return {
      overview:Object.assign({}, overview.environment||{}, overview.management||{}, {
        today_watched:(overview.today||{}).watched,
        today_rated:(overview.today||{}).rated,
        today_failed:0,
        last_at:(overview.today||{}).last_at||"",
      }),
      history:Array.isArray(history.items)?history.items:[],
      replies:Array.isArray(replies.items)?replies.items:[],
      dynamics:Array.isArray(dynamics.items)?dynamics.items:[],
      dynamic_quota:{today:0,limit:0,min_interval_hours:0,last_at:"—"},
      taste:taste,
      /* 可编辑的那份意向画像；和上面的 taste（从记录实时算）不是一回事。 */
      tasteProfile:(tasteProfile&&tasteProfile.profile)||null,
      tastePrompt:(tasteProfile&&tasteProfile.prompt_block)||"",
      live:true,
    };
  }

  async function readExported(){
    const [records, tasteRaw] = await Promise.all([
      fetch(DATA_URL,{cache:"no-store"}).then(r=>{if(!r.ok)throw new Error("records_http_"+r.status);return r.json();}),
      fetch(TASTE_URL,{cache:"no-store"}).then(r=>r.ok?r.json():null).catch(()=>null),
    ]);
    const value=normalize(records, tasteRaw);
    value.tasteProfile=tasteRaw||null;
    value.tastePrompt="";
    value.live=false;
    return value;
  }

  /* 端点可用就用端点；不可用（没建角色、桥没到、端点未注册）就退到导出 JSON。 */
  async function read(){
    try{
      return await readLive();
    }
    catch(error){
      const fallback=await readExported();
      fallback.fallbackReason=String(error&&error.code||error&&error.message||"");
      return fallback;
    }
  }

  /* 把导出的记录转成各视图直接可用的形状。 */
  function normalize(records, tasteRaw){
    const history=Array.isArray(records.history)?records.history:[];
    const overview=Object.assign({}, records.overview||{}, {
      enabled:true,
      logged_in:false,
      self_mid:"",
      can_refresh:false,
      pending:false,
      missing_tools:[],
      visual_ready:true,
      last_at:history.length?when(history[0].watched_at):"—",
    });
    return {
      overview,
      history,
      replies:Array.isArray(records.replies)?records.replies:[],
      dynamics:Array.isArray(records.dynamics)?records.dynamics:[],
      dynamic_quota:{today:0,limit:0,min_interval_hours:0,last_at:"—"},
      taste:tasteFromProfile(tasteRaw, history),
    };
  }

  /* 旧插件的口味画像是 interests/dislikes/explore_seeds，
     页面要的是 partition_stats + weighted_signals 的形状，这里换算。 */
  function tasteFromProfile(profile, history){
    if(!profile)return {window_days:7,partitions:[],signals:[],exploration_ratio:0};
    const interests=Array.isArray(profile.interests)?profile.interests:[];
    const dislikes=Array.isArray(profile.dislikes)?profile.dislikes:[];
    const seeds=Array.isArray(profile.explore_seeds)?profile.explore_seeds:[];

    /* 分区偏好：记录库里的 tname 是真分区，画像里没有，按记录现算 */
    const buckets=new Map();
    history.forEach(item=>{
      const name=String(item.tname||"").trim();
      if(!name)return;
      const bucket=buckets.get(name)||{tname:name,count:0,sum:0,high_count:0,low_count:0};
      bucket.count+=1;
      if(hasScore(item.score)){const score=Number(item.score);bucket.sum+=score;if(score>=7.5)bucket.high_count+=1;if(score<6)bucket.low_count+=1;}
      buckets.set(name,bucket);
    });
    const partitions=[...buckets.values()].map(b=>({
      tname:b.tname,count:b.count,
      average:b.count&&b.sum?Math.round(b.sum/b.count*10)/10:0,
      high_count:b.high_count,low_count:b.low_count,
    })).sort((a,b)=>b.average-a.average);

    /* 关键词倾向：画像的 interests 按 weight 定档，dislikes 全归避开 */
    const signals=[];
    interests.forEach(item=>{
      const weight=Number(item.weight)||0;
      const tendency=weight>=0.85?"like":weight>=0.7?"curious":"curious";
      signals.push({type:"topic",value:String(item.topic||""),tendency,
        count:Math.max(1,Math.round(weight*8)),positive:Math.max(1,Math.round(weight*8)),negative:0});
    });
    dislikes.forEach(item=>{
      signals.push({type:"topic",value:String(item.topic||""),tendency:"dislike",
        count:Math.max(1,Math.round((Number(item.weight)||0)*8)),positive:0,
        negative:Math.max(1,Math.round((Number(item.weight)||0)*8))});
    });
    signals.sort((a,b)=>b.count-a.count);

    return {window_days:7,partitions,signals:signals.slice(0,24),
      exploration_ratio:seeds.length?Math.min(1,seeds.length/40):0,
      generated_at:String(profile.generated_at||""),source:String(profile.source||"")};
  }

  const SOURCE_LABEL={proactive:"主动浏览",shared:"主人分享",local:"本地视频"};
  const KIND_LABEL={reply:"回评论",at:"回复 @",private:"回私信"};
  const OUTCOME_LABEL={replied:"已发送",send_failed:"发送失败",model_ignore:"她选择不回",
    skipped_by_dice:"按概率跳过",similar_to_previous:"与之前重复",first_poll:"首次轮询"};
  const OUTCOME_TONE={replied:"ok",send_failed:"risk",model_ignore:"muted",
    skipped_by_dice:"muted",similar_to_previous:"muted",first_poll:"muted"};
  const TENDENCY_LABEL={like:"喜欢",curious:"好奇",dislike:"避开",fatigue:"看腻了"};
  const TENDENCY_TONE={like:"ok",curious:"accent",dislike:"risk",fatigue:"muted"};

  const when=value=>{
    const t=Date.parse(value);
    if(!Number.isFinite(t))return esc(value||"—");
    const d=new Date(t),now=new Date();
    const sameDay=d.toDateString()===now.toDateString();
    const yesterday=new Date(now.getTime()-86400000).toDateString()===d.toDateString();
    const hm=String(d.getHours()).padStart(2,"0")+":"+String(d.getMinutes()).padStart(2,"0");
    if(sameDay)return "今天 "+hm;
    if(yesterday)return "昨天 "+hm;
    return (d.getMonth()+1)+"月"+d.getDate()+"日 "+hm;
  };
  const duration=sec=>{
    const n=Number(sec);
    if(!Number.isFinite(n)||n<=0)return "";
    const m=Math.round(n/60);
    return m>=60?Math.floor(m/60)+"小时"+(m%60?m%60+"分":""):m+"分钟";
  };
  /* 「有没有分」不能只靠 Number.isFinite：Number(null) 是 0、isFinite(0) 为真，
     会把「没评分」算成 0.0（实测 181 条里 73 条就是 NULL，全被显示成 0.0）。
     先排除空值再谈数值。 */
  const hasScore=value=>value!==null&&value!==undefined&&value!==""&&Number.isFinite(Number(value));
  const scoreText=value=>hasScore(value)?Number(value).toFixed(1):"—";

  /* ── 总览 ───────────────────────────────────────────────────────── */
  function overviewView(){
    const o=data.overview||{};
    const tools=[];
    if(!o.visual_ready)tools.push("画面分析未就绪");
    (o.missing_tools||[]).forEach(name=>tools.push(String(name)));
    return `
      <section class="bili-card">
        <header class="bili-card-head">
          <h3>账号</h3>
          <span class="bili-pill ${o.logged_in?"is-on":"is-off"}">${o.logged_in?"已登录":o.pending?"等待扫码":"尚未登录"}</span>
          ${!o.enabled?'<span class="bili-pill is-off">总开关已关</span>':""}
        </header>
        <dl class="bili-facts">
          <div><dt>UID</dt><dd>${o.logged_in?esc(o.self_mid||"—"):"登录后才会显示"}</dd></div>
          <div><dt>续期</dt><dd>${o.logged_in?(o.can_refresh?"凭据快过期时会自动续期":"缺续期凭据，过期要重新扫码"):"—"}</dd></div>
        </dl>
        <p class="bili-hint">扫码登录在「能力设置」里操作；这里只显示状态。</p>
      </section>

      <section class="bili-card">
        <header class="bili-card-head"><h3>今天</h3>
          <span class="bili-card-note">最近一条 ${esc(o.last_at||"—")}</span></header>
        <div class="bili-metrics">
          <div class="bili-metric"><strong>${esc(o.today_watched??"—")}</strong><span>看过视频</span></div>
          <div class="bili-metric"><strong>${esc(o.today_rated??"—")}</strong><span>写下评价</span></div>
          <div class="bili-metric${o.today_failed?' is-risk':''}"><strong>${esc(o.today_failed??"—")}</strong><span>失败</span></div>
        </div>
      </section>

      <section class="bili-card">
        <header class="bili-card-head"><h3>工具就绪</h3></header>
        ${tools.length
          ? `<ul class="bili-warnings">${tools.map(item=>`<li>${esc(item)}</li>`).join("")}</ul>
             <p class="bili-hint">缺工具时画面分析会失败，但不影响看视频本身。</p>`
          : '<p class="bili-hint">外部工具与画面分析都已就绪。</p>'}
        <p class="bili-hint">Cookie 剩余天数与风控状态后端没有对外接口，这里不做显示。</p>
      </section>

      <section class="bili-card">
        <header class="bili-card-head"><h3>最近看过</h3>
          <button type="button" class="bili-link" data-bili-tab="history">全部 ${esc((data.history||[]).length)} 条</button></header>
        ${(data.history||[]).length
          ? `<div class="bili-mini">${data.history.slice(0,3).map(item=>`
              <div class="bili-mini-row">
                <span class="bili-mini-title">${esc(item.title)}</span>
                <span class="bili-score">${scoreText(item.score)}</span>
                <time>${when(item.watched_at)}</time>
              </div>`).join("")}</div>`
          : '<p class="bili-hint">还没有看过视频。</p>'}
      </section>`;
  }

  /* ── 看视频 ─────────────────────────────────────────────────────── */
  /* 卡片网格，不是行列表。原插件的看视频页就是这么排的（history.js:449
     `repeat(auto-fill, minmax(244px,1fr))`）：封面 + 分数角标 + 标题两行 +
     UP·时间·分区 + 理由两行。扫一眼就知道「这条是什么、多少分、她怎么想」，
     行列表只能读标题，认不出是哪条。 */
  function historyView(){
    const rows=data.history||[];
    if(!rows.length)return `<div class="bili-empty" role="status">还没有看过视频</div>`;
    return `<div class="bili-grid">${rows.map(item=>historyCard(item)).join("")}</div>`;
  }

  function historyCard(item){
    const scored=hasScore(item.score);
    const score=scored?Number(item.score):0;
    /* 同一条视频不同天会被看多次（UNIQUE(bvid, local_day)），键要用
       record_id，不能只用 bvid——否则一次会选中好几张卡。 */
    const key=String(item.record_id||item.bvid||"");
    /* 分数角标：没分时写「未评分」而不是 0.0——0 分会被读成「很差」。 */
    const badge=scored?scoreText(score):"未评分";
    const tone=!scored?"is-muted":score>=8?"is-high":score<6?"is-low":"";
    const meta=[item.author,when(item.watched_at),item.tname].filter(Boolean);
    /* 理由优先用打分理由，其次观感，最后内容概要——原插件同一个优先级。 */
    const why=String(item.score_reason||item.review||item.content_summary||"").trim();
    const tags=[];
    (Array.isArray(item.actions)?item.actions:[]).forEach(a=>tags.push(`<span class="bili-tag-plain">${esc(a)}</span>`));
    if(item.mood)tags.push(`<span class="bili-tag-plain">${esc(item.mood)}</span>`);
    if(item.recommend_reason)tags.push('<span class="bili-tag-plain is-accent">推荐过</span>');
    return `
      <article class="bili-vwrap">
        <button type="button" class="bili-vcard${scored?"":" is-unscored"}" data-bili-open="${esc(key)}">
          <span class="bili-thumb">
            ${item.pic?`<img loading="lazy" referrerpolicy="no-referrer" alt="" src="${esc(thumbUrl(item.pic))}">`:""}
            <span class="bili-badge ${tone}">${esc(badge)}</span>
          </span>
          <span class="bili-vbody">
            <span class="bili-vtitle">${esc(item.title||item.bvid)}</span>
            <span class="bili-vmeta">${meta.map(esc).join(" · ")}${duration(item.duration_seconds)?` · ${esc(duration(item.duration_seconds))}`:""}</span>
            ${why?`<span class="bili-vwhy">${esc(why)}</span>`:""}
            ${tags.length?`<span class="bili-vtags">${tags.join("")}</span>`:""}
          </span>
        </button>
      </article>`;
  }

  /* 封面地址：B 站给的是 //i2.hdslb.com/... 这种协议相对地址，
     页面是 http 托管时必须补 https，否则浏览器按 http 去取会失败。 */
  function thumbUrl(value){
    const text=String(value||"").trim();
    if(!text)return "";
    if(text.startsWith("//"))return "https:"+text;
    if(text.startsWith("http://"))return "https://"+text.slice(7);
    return text;
  }

  /* ── 详情：复用小屋的右侧抽屉 ─────────────────────────────────────
     小屋的 #detailDialog 本身就是右侧抽屉（bundle.css 里
     `.detail-dialog{position:fixed;right:20px;width:440px}`），层级、遮罩、
     关闭动画都是现成的。自己不另写一套抽屉，免得两套弹层打架。
     这里只填 #dialogContent，不碰 app.js 内部状态。 */
  function openDrawer(item){
    const dialog=document.getElementById("detailDialog");
    const content=document.getElementById("dialogContent");
    if(!dialog||!content)return false;
    content.innerHTML=`
      <header class="dialog-head">
        <h2 id="dialogTitle">${esc(item.title||item.bvid||"视频详情")}</h2>
        <button class="icon-button" type="button" data-close-detail aria-label="关闭详情">×</button>
      </header>
      <div class="dialog-body">${detailBody(item)}</div>`;
    if(!dialog.open)dialog.showModal();
    dialog.scrollTop=0;
    return true;
  }

  /* 关窗只是 close()。清理（卸配置面板、去掉宽版类、焦点回收）由 app.js 的
     close 事件监听负责——它本来就管这些，这里再做一遍会重复。 */
  function closeDrawer(){
    const dialog=document.getElementById("detailDialog");
    if(dialog&&dialog.open)dialog.close();
  }

  /* 完整时间：抽屉里要给准确日期（原插件就是 2026-12-08 17:45），
     卡片上才用「昨天」这种相对说法。 */
  function fullTime(value){
    const t=Date.parse(value);
    if(!Number.isFinite(t))return String(value||"");
    const d=new Date(t),p=n=>String(n).padStart(2,"0");
    return `${d.getFullYear()}-${p(d.getMonth()+1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }

  /* 旧数据把「评价失败」写进了 comment 字段当占位符（181 条里 72 条）。
     它不是评论，不该出现在「她的评论」里。 */
  const COMMENT_PLACEHOLDERS=new Set(["评价失败","未知",""]);
  function herComment(value){
    const text=String(value||"").trim();
    return COMMENT_PLACEHOLDERS.has(text)?"":text;
  }
  function detailBody(item){
    const diag=item.diagnostic&&typeof item.diagnostic==="object"?item.diagnostic:{};
    const failed=item.evaluation_status==="failed"||(!hasScore(item.score)&&Object.keys(diag).length>0);
    /* 分数一栏要分清「评价失败」与「还没评」：前者要告诉人为什么失败，
       后者只是还没轮到。原插件写「评价失败」，照它。 */
    const scoreCell=failed?"评价失败":hasScore(item.score)?scoreText(item.score):"未评价";
    const recommended=item.recommended_at||item.recommend_reason;
    const rows=[
      ["UP",item.author],
      ["时间",fullTime(item.watched_at)],
      ["分数",scoreCell],
      ["分区",item.tname],
      ["来源",item.source_detail||(SOURCE_LABEL[item.source]||item.source)],
      ["心情",item.mood],
      ["推荐过",recommended?(item.recommended_at||"是"):"否"],
      ["看过",item.seen_times?`${item.seen_times} 次`:""],
    ].filter(([,value])=>String(value||"").trim());
    const sections=[
      ["为什么值得",item.score_reason],
      ["它的感想",item.review],
      /* 这是她自己发出去的那句评论，不是「评论区里别人说的」。原插件那段
         标签叫「评论区说的」，照抄过来会让人以为是别人的话。
         另外旧数据里 72 条把这个字段写成「评价失败」占位符——那不是评论，
         显示出来只会让人困惑，滤掉。 */
      ["她的评论",herComment(item.comment)],
      ["推荐给主人的理由",item.recommend_reason],
      ["内容概要",item.content_summary],
      ["做过的事",Array.isArray(item.actions)?item.actions.join(" / "):""],
      ["分析依据",item.analysis_basis],
    ].filter(([,value])=>String(value||"").trim());
    const failures=Array.isArray(diag.media_errors)?diag.media_errors:[];
    /* 失败要说清是哪一环断的，否则用户不知道重试有没有用。 */
    const failMeta=[];
    if(diag.stage)failMeta.push(`环节 ${diag.stage}`);
    if(diag.elapsed_seconds)failMeta.push(`耗时 ${diag.elapsed_seconds}s`);
    if(diag.from_cache)failMeta.push("来自缓存");
    return `
      ${item.pic?`<img class="dialog-image" loading="lazy" referrerpolicy="no-referrer" alt="" src="${esc(thumbUrl(item.pic))}">`:""}
      <dl class="definition-list">${rows.map(([label,value])=>
        `<div class="definition-row"><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`).join("")}</dl>
      ${sections.map(([title,value])=>
        `<h3>${esc(title)}</h3><div class="dialog-quote">${esc(value)}</div>`).join("")}
      ${failed&&(diag.reason||failures.length)?`<h3>失败详情</h3>
        ${diag.reason?`<div class="dialog-quote">${esc(diag.reason)}</div>`:""}
        ${failures.length?`<ul class="bili-warnings">${failures.slice(0,6).map(err=>
          `<li>${esc(err&&err.stage||"未知环节")}：${esc(String(err&&err.reason||"").slice(0,120))}</li>`).join("")}</ul>`:""}
        ${failMeta.length?`<p class="meta">${esc(failMeta.join(" · "))}</p>`:""}`:""}
      <div class="dialog-actions">
        ${item.bvid?`<a class="button small" href="https://www.bilibili.com/video/${encodeURIComponent(item.bvid)}" target="_blank" rel="noreferrer">在 B站 打开</a>`:""}
      </div>`;
  }

  /* ── 回复 ───────────────────────────────────────────────────────── */
  function repliesView(){
    const rows=data.replies||[];
    if(!rows.length)return `<div class="bili-empty" role="status">她还没有回过任何人</div>`;
    return `<div class="bili-list">${rows.map(item=>{
      const tone=OUTCOME_TONE[item.outcome]||"muted";
      const said=String(item.content||"").trim();
      return `
      <article class="bili-row is-flat">
        <div class="bili-row-main">
          <p class="bili-row-meta">
            <span class="bili-chip bili-chip-${tone}">${esc(KIND_LABEL[item.kind]||item.kind)}</span>
            <span>${esc(item.username||"UID "+esc(item.mid))}</span>
            <span>·</span><time>${when(item.replied_at)}</time>
          </p>
          ${said?`<p class="bili-quote-text">${esc(said)}</p>`:""}
          <p class="bili-row-meta"><span class="bili-outcome is-${tone}">${esc(OUTCOME_LABEL[item.outcome]||item.outcome||"—")}</span></p>
        </div>
      </article>`;
    }).join("")}</div>`;
  }

  /* ── 动态 ───────────────────────────────────────────────────────── */
  function dynamicsView(){
    const rows=data.dynamics||[];
    const q=data.dynamic_quota||{};
    return `
      <section class="bili-card">
        <header class="bili-card-head"><h3>今日配额</h3>
          <span class="bili-card-note">${esc(q.today??"—")} / ${esc(q.limit??"—")} 条</span></header>
        <p class="bili-hint">两条之间至少隔 ${esc(q.min_interval_hours??"—")} 小时；上一条 ${esc(q.last_at||"—")}。</p>
      </section>
      ${rows.length?`<div class="bili-list">${rows.map(item=>`
        <article class="bili-quote">
          <p class="bili-quote-text">${esc(item.text)}</p>
          ${dynamicImage(item)}
          <p class="bili-row-meta"><time>${when(item.posted_at)}</time></p>
        </article>`).join("")}</div>`
        :`<div class="bili-empty" role="status">她还没有发过动态</div>`}`;
  }

  /* 动态配图。原插件把图存成临时文件、本地路径，页面读不到；pc 侧此前只记
     张数、图片发完即弃。现在库里存 image_path，有可读文件就随数据带上
     data URL（image_data），能点开看大图。
     文件已被清理（旧插件的 temp_images 会被清）时明说，不装作没配过图。 */
  function dynamicImage(item){
    const count=Number(item.image_count)||0;
    if(!count&&!item.image_data)return "";
    if(item.image_data){
      return `<button type="button" class="bili-dyn-image" data-bili-image="${esc(item.dynamic_id)}"
        aria-label="查看配图"><img loading="lazy" alt="" src="${esc(item.image_data)}"></button>`;
    }
    return `<p class="bili-dyn-missing">配了 ${esc(count)} 张图，原图已被清理，看不到内容。</p>`;
  }

  /* 点配图看大图：复用同一个抽屉，只放一张图。 */
  function openImage(item){
    const dialog=document.getElementById("detailDialog");
    const content=document.getElementById("dialogContent");
    if(!dialog||!content||!item||!item.image_data)return false;
    content.innerHTML=`
      <header class="dialog-head">
        <h2 id="dialogTitle">${esc(when(item.posted_at))} 的动态配图</h2>
        <button class="icon-button" type="button" data-close-detail aria-label="关闭">×</button>
      </header>
      <div class="dialog-body"><img class="dialog-image" alt="" src="${esc(item.image_data)}"></div>`;
    if(!dialog.open)dialog.showModal();
    return true;
  }

  /* ── 兴趣画像 ───────────────────────────────────────────────────── */
  /* 两件事分开放：
       上半是「打算多看点 / 少看点」的意向清单，可编辑、会落盘；
       下半是从观看记录实时算出来的分区偏好与关键词，只读。
     两者数据来源不同，混在一起会让人以为改上面的字就会改动下面的统计。 */
  /* 画像编辑状态。dirty 单独记，避免把「改了两处」也算成整份重绘。 */
  let profileDraft=null,profileDirty=false,profileSaving=false,profileNotice="";
  /* 从人设总结出来但还没采用的候选；不落盘，用户点「用这版」才并进草稿。 */
  let profileCandidate=null,profileSummarizing=false;
  /* 候选里勾上的条目：`kind:index` 形式，默认全不选。 */
  let profilePicked=new Set();

  /* 旧画像的 explore_seeds 是「字符串化的 dict」——文件里存的是
     "{'topic': '…', 'weight': 0.6" 这种被截断的字面量，不是真对象。
     后端 load_profile 会还原，但兜底路径（直接读导出 json）不经过后端，
     所以这里再兜一道；对已经干净的值是幂等的。 */
  const topicOf=item=>{
    if(typeof item==="object"&&item)return String(item.topic||item.value||"");
    const text=String(item||"");
    if(text.startsWith("{")){
      const matched=text.match(/['"]?(?:topic|value|name)['"]?\s*:\s*['"]([^'"]+)['"]/);
      if(matched)return matched[1];
    }
    return text;
  };

  /* 进入兴趣画像页时才把 data 里的 profile 拷成草稿；切走不丢（用户可能改了一半）。 */
  function profileDraftRef(){
    if(!profileDraft){
      const source=data.tasteProfile||{};
      const clone=value=>Array.isArray(value)?value.map(item=>
        (typeof item==="object"&&item?{...item}:item)):[];
      profileDraft={
        interests:clone(source.interests),
        dislikes:clone(source.dislikes),
        explore_seeds:clone(source.explore_seeds).map(item=>topicOf(item)),
      };
    }
    return profileDraft;
  }

  function profileEditor(){
    const draft=profileDraftRef();
    const source=data.tasteProfile||{};
    const meta=source.generated_at
      ? `来源：${source.source||"未知"} · 更新于 ${source.generated_at}`
      : "还没有保存过画像";
    return `
      <section class="bili-card">
        <header class="bili-card-head"><h3>兴趣画像</h3>
          <button type="button" class="bili-btn-small" data-bili-profile-summarize ${profileSummarizing?"disabled":""}>${profileSummarizing?"总结中…":"从人设总结"}</button>
          <span class="bili-card-note">${esc(meta)}</span></header>
        <p class="bili-hint">这里写的是「打算多看点 / 少看点」，和「看过什么」是两回事。改完点下面的保存。</p>
        ${profileCandidate?`
        <div class="bili-profile-candidate">
          <p class="bili-profile-candidate-head">模型从人设推断的这一版（还没加进画像）</p>
          <p class="bili-hint">点条目勾上再决定全加还是只加勾选的；已经存在的会跳过，不会重复。探索种子存的是纯字符串，其余带权重与「人设总结」来源。</p>
          ${PROFILE_SECTIONS.map(([kind,title])=>{
            const rows=Array.isArray(profileCandidate[kind])?profileCandidate[kind]:[];
            if(!rows.length)return "";
            return `<div class="bili-profile-section">
              <h4>${esc(title)}<em>${esc(rows.length)}</em></h4>
              <div class="bili-chips">${rows.map((item,index)=>{
                const picked=profilePicked.has(`${kind}:${index}`);
                return `<button type="button" class="bili-chip bili-chip-pick${picked?" is-picked":""}" data-bili-profile-pick="${kind}" data-index="${index}" aria-pressed="${picked}">${esc(topicOf(item))}</button>`;
              }).join("")}</div>
            </div>`;
          }).join("")}
          <div class="bili-profile-actions">
            <button type="button" class="bili-btn-small is-primary" data-bili-profile-adopt-all>全部增加</button>
            <button type="button" class="bili-btn-small" data-bili-profile-adopt-picked>选择增加 (${profilePicked.size})</button>
            <button type="button" class="bili-btn-small" data-bili-profile-discard>放弃</button>
          </div>
        </div>`:""}
        ${PROFILE_SECTIONS.map(([kind,title,hint,placeholder])=>{
          const items=Array.isArray(draft[kind])?draft[kind]:[];
          return `
          <div class="bili-profile-section">
            <h4>${esc(title)}<em>${esc(items.length)}</em></h4>
            <p class="bili-hint">${esc(hint)}</p>
            ${items.length?`<div class="bili-chips">${items.map((item,index)=>
              `<span class="bili-chip bili-chip-draft">${esc(topicOf(item))}<button type="button" class="bili-chip-x" data-bili-profile-remove="${kind}" data-index="${index}" aria-label="移除 ${esc(topicOf(item))}">×</button></span>`
            ).join("")}</div>`:`<p class="bili-hint bili-hint-muted">还没有条目。</p>`}
            <div class="bili-profile-add">
              <input type="text" data-bili-profile-input="${kind}" placeholder="${esc(placeholder)}" aria-label="${esc(title)}">
              <button type="button" class="bili-btn-small" data-bili-profile-add="${kind}">添加</button>
            </div>
          </div>`;
        }).join("")}
        ${data.tastePrompt?`<details class="bili-profile-preview"><summary>实际喂给模型的文字</summary><pre>${esc(data.tastePrompt)}</pre></details>`:""}
        <div class="bili-profile-actions">
          <button type="button" class="bili-btn-small is-primary" data-bili-profile-save ${profileSaving?"disabled":""}>${profileSaving?"保存中…":"保存画像"}</button>
          ${profileDirty?'<button type="button" class="bili-btn-small" data-bili-profile-reset>撤销改动</button>':""}
          ${profileNotice?`<span class="bili-profile-notice">${esc(profileNotice)}</span>`:""}
        </div>
      </section>`;
  }

  function profileAdd(kind){
    const input=root&&root.querySelector(`[data-bili-profile-input="${kind}"]`);
    const value=String((input&&input.value)||"").trim();
    if(!value){profileNotice="先写点内容";render();return;}
    const draft=profileDraftRef();
    const list=Array.isArray(draft[kind])?draft[kind]:(draft[kind]=[]);
    if(list.some(item=>topicOf(item).toLowerCase()===value.toLowerCase())){
      profileNotice="已经有了";render();return;
    }
    /* 和原插件一致：种子存纯字符串，其余存带权重与来源的结构。 */
    list.push(kind==="explore_seeds"?value:{topic:value,type:"theme",weight:0.6,evidence:"手动添加"});
    profileDirty=true;profileNotice="";
    render();
  }

  function profileRemove(kind,index){
    const draft=profileDraftRef();
    const list=draft[kind];
    if(!Array.isArray(list)||!Number.isInteger(index)||index<0||index>=list.length)return;
    list.splice(index,1);
    profileDirty=true;profileNotice="";
    render();
  }

  function profileReset(){
    profileDraft=null;profileDirty=false;profileNotice="";
    render();
  }

  async function profileSummarize(){
    if(profileSummarizing)return;
    profileSummarizing=true;profileNotice="";render();
    try{
      const result=await window.CompanionProduct.request("POST","bili/taste/summarize",{});
      profileCandidate=(result&&result.profile)||null;
      profilePicked=new Set();
      if(!profileCandidate)profileNotice="模型没有给出可用的画像";
    }catch(error){
      const code=error&&error.code;
      profileNotice=code==="bili_taste_summarize_failed"
        ? "总结失败："+String(error.message||"").slice(0,80)
        : "总结失败："+(code||error&&error.message||"未知原因");
    }finally{
      profileSummarizing=false;
      render();
    }
  }

  /* 候选条目的勾选。只切换，不改草稿——草稿要等「增加」那一下才动。 */
  function profileTogglePick(kind,index){
    const key=`${kind}:${index}`;
    if(profilePicked.has(key))profilePicked.delete(key);
    else profilePicked.add(key);
    render();
  }

  /* 并入候选：按 topic 去重，已存在的跳过；探索种子存纯字符串，其余带权重与来源。
     pickedOnly=true 时只并入勾选的，「全部增加」传 false。 */
  function profileAdopt(pickedOnly){
    if(!profileCandidate)return;
    const draft=profileDraftRef();
    let added=0,skipped=0;
    for(const [kind] of PROFILE_SECTIONS){
      const rows=Array.isArray(profileCandidate[kind])?profileCandidate[kind]:[];
      const list=Array.isArray(draft[kind])?draft[kind]:(draft[kind]=[]);
      rows.forEach((item,index)=>{
        if(pickedOnly&&!profilePicked.has(`${kind}:${index}`))return;
        const topic=topicOf(item);
        if(!topic)return;
        if(list.some(existing=>topicOf(existing).toLowerCase()===topic.toLowerCase())){skipped+=1;return;}
        list.push(kind==="explore_seeds"
          ?topic
          :{topic,type:(item&&item.type)||"theme",weight:(item&&item.weight)||0.6,evidence:"人设总结"});
        added+=1;
      });
    }
    profileCandidate=null;
    profilePicked=new Set();
    if(added){
      profileDirty=true;
      profileNotice=`加进 ${added} 条${skipped?`，${skipped} 条已存在跳过`:""}；记得保存`;
    }else{
      profileNotice=skipped?`这些都已经在画像里了（${skipped} 条），没有新增`:"没有可加的条目";
    }
    render();
  }

  function profileDiscard(){
    profileCandidate=null;profilePicked=new Set();profileNotice="";
    render();
  }
  async function profileSave(){
    if(profileSaving)return;
    const draft=profileDraftRef();
    profileSaving=true;profileNotice="";
    render();
    try{
      const result=await window.CompanionProduct.request("POST","bili/taste/profile",{profile:draft});
      const saved=(result&&result.profile)||null;
      if(saved)data.tasteProfile=saved;
      data.tastePrompt=(result&&result.prompt_block)||"";
      profileDraft=null;profileDirty=false;
      profileNotice="已保存";
    }catch(error){
      profileNotice="保存失败："+(error&&(error.code||error.message)||"未知原因");
    }finally{
      profileSaving=false;
      render();
    }
  }
  const PROFILE_SECTIONS=[
    ["interests","多留意","挑视频时会优先往这些方向找。","例如：独立游戏开发幕后"],
    ["dislikes","少看或不看","只会降低权重，不会硬性拦截。","例如：标题党营销号"],
    ["explore_seeds","探索种子","故意试试的新方向。","例如：冷门语言学"],
  ];

  function tasteView(){
    const t=data.taste||{};
    const parts=(t.partitions||[]).slice().sort((a,b)=>(b.average||0)-(a.average||0));
    /* 分区可能有几十个，全列出来一屏放不下。只留前 10，其余给一行说明。 */
    const shown=parts.slice(0,10),rest=parts.slice(10);
    const top=parts.length?Math.max(...parts.map(p=>p.average||0),10):10;
    const signals=(t.signals||[]).slice();
    return `
      ${profileEditor()}
      <section class="bili-card">
        <header class="bili-card-head"><h3>分区偏好</h3>
          <span class="bili-card-note">${esc(t.sample?`${t.sample} 条样本 · `:"")}近 ${esc(t.window_days??"—")} 天</span></header>
        ${shown.length?`<div class="bili-bars">${shown.map(item=>{
          const pct=Math.max(4,Math.round((item.average||0)/top*100));
          return `<div class="bili-bar-row">
            <span class="bili-bar-label">${esc(item.tname||"未分区")}</span>
            <span class="bili-bar-track"><i style="width:${pct}%"></i></span>
            <span class="bili-bar-value">${scoreText(item.average)}</span>
            <span class="bili-bar-count">${esc(item.count)} 条</span>
          </div>`;
        }).join("")}</div>
        ${rest.length?`<p class="bili-hint">还有 ${esc(rest.length)} 个分区均分更低，未列出。</p>`:""}`
        :'<p class="bili-hint">还没有足够的数据。</p>'}
      </section>

      <section class="bili-card">
        <header class="bili-card-head"><h3>关键词倾向</h3></header>
        ${signals.length?`<div class="bili-chips">${signals.slice(0,24).map(item=>
          `<span class="bili-chip bili-chip-${TENDENCY_TONE[item.tendency]||"muted"}" title="出现 ${esc(item.count)} 次">${esc(item.value)}<em>${esc(TENDENCY_LABEL[item.tendency]||item.tendency)}</em></span>`
        ).join("")}</div>`:'<p class="bili-hint">还没有归纳出关键词。</p>'}
        <p class="bili-hint">口味只用来给选片排序，不会改变她的主动行为开关。探索比例 ${esc(Math.round((t.exploration_ratio||0)*100))}%。</p>
      </section>`;
  }

  const VIEWS={overview:overviewView,history:historyView,replies:repliesView,
    dynamics:dynamicsView,taste:tasteView,config:configView};

  function render(){
    if(!root)return;
    /* 每次重绘前先卸掉配置面板：容器节点会被换掉，不先 stop 会留一个
       还在轮询的旧会话。 */
    unmountConfig();
    /* 数据来源要写在脸上：端点读的是实时记录，兜底读的是一次性导出。
       两者内容一样但时效不同，不说清会让人以为记录在自动更新。 */
    const source=data.live
      ? '<span class="bili-source is-live">实时记录</span>'
      : loading?'':'<span class="bili-source is-snapshot">导出快照 · 不会自动更新</span>';
    root.innerHTML=`
      <div class="bili-page">
        <nav class="bili-subnav" aria-label="B站二级导航">
          ${TABS.map(([id,label])=>
            `<button type="button" data-bili-tab="${id}" ${tab===id?'aria-current="page"':''}>${label}</button>`).join("")}
          ${source}
        </nav>
        ${notice?`<p class="bili-notice" role="status">${esc(notice)}</p>`:""}
        <div class="bili-body">${loading
          ?'<div class="bili-empty" role="status">正在读取 B站 记录…</div>'
          :(VIEWS[tab]||overviewView)()}</div>
      </div>`;
    if(tab==="config")mountConfig();
  }

  /* ── 能力设置（第 7 个页签，不是弹窗） ──────────────────────────────
     67 个配置项全在这里。挂小屋现成的原生能力面板
     （native-extension-panel.js），不另写一套表单——字段类型、分组、
     保存回执都在那边，重复实现只会两边不一致。
     那个面板原本只从家具面板的「相关配置」进，而 bili 没有对应的家具条目，
     所以从记录页自己给一个页签。 */
  /* 用专门写的 bili-config-page（照原插件 pages/config 的布局：顶栏 + 搜索 +
     展开收起 + 未保存计数 + 可折叠分组），不再挂 5 个能力共用的通用面板。
     理由：通用面板对 67 个扁平键只能按 key 硬分组，且它的样式要迁就其他
     能力；这个页面专为 bili 写，分组与文案都能说准。 */
  function configView(){
    return `<div class="bili-config-host" data-bili-config-host></div>`;
  }

  function mountConfig(){
    const host=root&&root.querySelector("[data-bili-config-host]");
    /* 画面分析用哪个模型在「模型与连接」页配，这里只留「要不要分析画面」。 */
    if(host&&window.CompanionBiliConfigPage?.mount)window.CompanionBiliConfigPage.mount(host,{excludeKeys:["video_vision_provider_id"]});
  }

  function unmountConfig(){
    window.CompanionBiliConfigPage?.unmount?.();
  }



  function onClick(event){
    const tabButton=event.target.closest("[data-bili-tab]");
    if(tabButton){tab=tabButton.dataset.biliTab;closeDrawer();render();return;}

    const add=event.target.closest("[data-bili-profile-add]");
    if(add){profileAdd(add.dataset.biliProfileAdd);return;}
    const remove=event.target.closest("[data-bili-profile-remove]");
    if(remove){profileRemove(remove.dataset.biliProfileRemove,Number.parseInt(remove.dataset.index,10));return;}
    if(event.target.closest("[data-bili-profile-save]")){void profileSave();return;}
    if(event.target.closest("[data-bili-profile-reset]")){profileReset();return;}
    if(event.target.closest("[data-bili-profile-summarize]")){void profileSummarize();return;}
    const pick=event.target.closest("[data-bili-profile-pick]");
    if(pick){profileTogglePick(pick.dataset.biliProfilePick,Number.parseInt(pick.dataset.index,10));return;}
    if(event.target.closest("[data-bili-profile-adopt-all]")){profileAdopt(false);return;}
    if(event.target.closest("[data-bili-profile-adopt-picked]")){
      if(!profilePicked.size){profileNotice="还没勾选：先点几条，或者直接用「全部增加」";render();return;}
      profileAdopt(true);return;
    }
    if(event.target.closest("[data-bili-profile-discard]")){profileDiscard();return;}
    const pic=event.target.closest("[data-bili-image]");
    if(pic){
      const id=pic.dataset.biliImage;
      const item=(data.dynamics||[]).find(row=>row.dynamic_id===id);
      if(item)openImage(item);
      return;
    }
    const toggle=event.target.closest("[data-bili-open]");
    if(toggle){
      const key=toggle.dataset.biliOpen;
      const item=(data.history||[]).find(row=>String(row.record_id||row.bvid||"")===key);
      if(item&&!openDrawer(item))notice="没能打开详情（小屋的详情窗口不可用）。";
    }
  }

  let searchRegistered=false;

  function mount(host){
    if(!host)return;
    /* 搜索注册要等 CompanionSearchRegistry 就位：脚本加载顺序不保证它先到，
       所以在挂载时补一次（幂等，重复调只注册一次）。 */
    if(!searchRegistered){searchRegistered=true;registerBiliSearch();}
    /* 宿主每次导航都会重建工作区容器并重跑挂载表（app.js 的
       mountPanelWorkspaces），所以 mount 会被反复调用、host 元素也未必是同一个。
       以前这里无条件重置状态，后果是点二级 tab 时整页被拽回总览、数据重读一遍。
       现在把「是否已发起加载」与 DOM 元素解耦：已经读过就只把当前状态重画到
       新容器里，不重置 tab、不重复发请求。 */
    if(root&&events&&root!==host)root.removeEventListener("click",events);
    root=host;events=onClick;
    root.addEventListener("click",events);
    if(started){render();return;}
    started=true;
    tab="overview";notice="";data={};loading=true;
    render();
    read().then(value=>{
      data=value;loading=false;
      /* 落到兜底时把原因说出来：没建角色与端点没注册，下一步完全不同。 */
      if(!value.live&&value.fallbackReason){
        notice=value.fallbackReason.includes("staging_not_initialized")
          ? "还没建立角色，页面显示的是导出快照。在「账号与会话」保存角色映射后刷新即可看到实时记录。"
          : "没连上 B站 记录接口，页面显示的是导出快照，不会自动更新。";
      }
      render();
    }).catch(error=>{
      loading=false;
      notice="记录读取失败："+(error&&error.message?error.message:"未知原因");
      render();
    });
  }

  function unmount(){
    if(root&&events)root.removeEventListener("click",events);
    root=null;events=null;
  }

  /* ── 把 B站 的配置项并进小屋的全局搜索 ─────────────────────────────
     小屋搜索用 CompanionSearchRegistry.register(id, provider) 收编各页面的条目。
     组级条目常驻（不依赖登录），字段级要等配置页真的读过 schema 才有——
     所以配置页 boot 成功后会把 schema 挂到 window.__biliSchemaCache 上。 */
  function registerBiliSearch(){
    const registry=window.CompanionSearchRegistry;
    if(!registry||typeof registry.register!=="function")return;
    const GROUP_ORDER=["account","vision","reply","proactive","private","security"];
    const GROUP_TITLES={account:"基础与账号",vision:"模型与能力",reply:"回复与互动",
      proactive:"主动与日常",private:"私信与分享",security:"安全与写操作"};
    const locationFor=selector=>({next:"manage",tab:"bili",root:"#biliWorkspace",selector});
    registry.register("module.bili",()=>{
      const entries=[];
      /* 页面级：五个页签都能跳到。 */
      for(const [id,title] of TABS){
        entries.push({
          group:"bili.page",groupTitle:"B站",section:"bili",sectionTitle:"页面",
          field:`bili.tab.${id}`,label:`B站 · ${title}`,
          help:`打开 B站 页面的「${title}」`,
          aliases:["B站",`B站${title}`,title],
          location:{next:"manage",tab:"bili",root:"#biliWorkspace"},
        });
      }
      /* 组级：搜索到组名能落到能力设置页。 */
      for(const id of GROUP_ORDER){
        const title=GROUP_TITLES[id];
        entries.push({
          group:"bili.config",groupTitle:"B站 · 配置",section:id,sectionTitle:title,
          field:`bili.group.${id}`,label:`B站 配置 · ${title}`,
          help:"B站 能力设置里的一个分组",
          aliases:["B站",title,`B站${title}`,"刷B站","看视频配置"],
          location:locationFor(`[data-group="${id}"]`),
        });
      }
      /* 字段级：配置页读过 schema 之后才有。 */
      const cache=window.__biliSchemaCache;
      if(cache&&cache.schema){
        for(const [key,field] of Object.entries(cache.schema)){
          const label=String(field.description||"").trim()||key;
          const groupId=cache.groupOf?cache.groupOf(key):"";
          entries.push({
            group:"bili.config.field",groupTitle:"B站 · 配置项",
            section:groupId,sectionTitle:(GROUP_TITLES[groupId]||"其它")+(cache.subTitleOf?` / ${cache.subTitleOf(groupId,key)}`:""),
            field:key,label:`B站 · ${label}`,help:String(field.hint||""),
            aliases:[key,label,`B站 ${label}`,"刷B站","看视频"],
            location:locationFor(`[data-key="${key}"]`),
          });
        }
      }
      return entries;
    });
  }
  registerBiliSearch();
  return {mount,unmount};
})();
