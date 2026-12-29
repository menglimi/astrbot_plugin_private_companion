"use strict";

window.CompanionRoomAnimation=(()=>{
  const local=new Map();
  const endpoint="page/room-animation";
  let session;
  let editor;
  let mounted;
  let applied;
  let desk=false;

  function currentScope() {
    return product.roomLayoutScope() || null;
  }
  async function documentFor(room,key,value,version) {
    if (!room.temporary) {
      const body={scope:room.scope,key};
      if (value) Object.assign(body,{value,version});
      try {
        return await product.request(value?"POST":"GET",endpoint,body,{bypassCache:true,timeoutMs:90000});
      } catch (error) {
        if (error.code==="room_animation_conflict") {
          if (key==="resident") {
            room.actor=await documentFor(room,"resident");
            render(room);
          }
          throw Error("另一窗口已更新，请重新打开角色工作台");
        }
        throw Error("角色动画存储暂时无法访问，请重新打开工作台");
      }
    }
    const id=JSON.stringify([room.scope,key]);
    if (value) {
      if ((local.get(id)?.version || "")!==version) throw Error("请重新打开工作台");
      local.set(id,{value,version:String(Date.now())});
    }
    return local.get(id) || {value:null,version:""};
  }
  function paperActor(value) {
    return value?.ysm ? value.paper : value;
  }
  function activeActor(value) {
    return value?.ysm && !value.enabled ? value.paper : value;
  }
  function render(room) {
    if (room!==session) return;
    const actor=activeActor(room.actor?.value);
    const module=actor?.ysm || actor?.module;
    const visible=!!actor?.enabled && module?.atlas?.startsWith("data:image/png;base64,");
    document.querySelectorAll(".stage-overlay [data-room-animation]").forEach(button=>{
      button.setAttribute("aria-pressed",String(!!visible));
    });
    if (!voxelController?.setResident) return;
    const atDesk=!!document.querySelector("#detailDialog[open][data-resident-desk]") || window.CompanionShell?.furniture==="desk" ||
      (route==="life" && lifeTab==="diary" && ["archive","reading"].includes(lifeWorkspaceTab));
    if (mounted===voxelController && applied===actor && desk===atDesk) return;
    mounted=voxelController;
    applied=actor;
    desk=atDesk;
    voxelController.setResident(visible?{
      appearance:{height:1},
      presentation:{mode:actor.ysm?"ysm":"paper",id:actor.id,module},
      work:desk?{title:"日记",ref:{id:"desk"}}:null
    }:null);
  }
  function close({resumeRoom=true}={}) {
    if (!editor) return;
    editor.dispose?.();
    editor.port?.close();
    editor.dialog.close();
    editor.dialog.remove();
    editor=null;
    if (resumeRoom) voxelController?.setActive?.(!document.hidden && !window.CompanionShell?.section);
  }
  function sync() {
    const scope=currentScope();
    if (session?.scope!==scope) {
      close();
      const room={scope,temporary:!scope,actor:null};
      session=room;
      applied=null;
      mounted=null;
      room.ready=(async()=>{
        try { room.actor=await documentFor(room,"resident"); }
        catch {
          room.temporary=true;
          room.actor=await documentFor(room,"resident");
        }
        render(room);
      })();
    }
    render(session);
    return session.ready;
  }
  async function process(room,msg) {
    if (room!==session || currentScope()!==room.scope) throw Error("小屋角色已切换");
    const path=product.role()?.image_material_api;
    const modelApi=product.role()?.model_api;
    const options={bypassCache:true,timeoutMs:90000};
    switch (msg.action) {
      case "info":
        return {temporary:room.temporary,lite:litePerformanceMode,gallery:!!path,
          downloads:!room.temporary && typeof window.AstrBotPluginPage?.download==="function"};
      case "download": {
        const route=endpoint+"/export";
        const {ticket}=await product.request("POST",route,{data:msg.data},options);
        if (room===session) await window.AstrBotPluginPage.download(route,{ticket},msg.filename);
        return;
      }
      case "document": {
        if (msg.key!=="resident") return documentFor(room,msg.key,msg.value,msg.version);
        // The 2D template editor owns the paper selection only.
        const previous=room.actor?.value;
        const value=msg.value && previous?.ysm ? {...previous,enabled:false,paper:msg.value} : msg.value;
        const doc=await documentFor(room,msg.key,value,msg.version);
        room.actor=value?{value,version:doc.version}:doc;
        render(room);
        return value?doc:{...doc,value:paperActor(doc.value)};
      }
      case "references": {
        if (!path) return [];
        const inventory=await product.request("GET",product.relative(path),{},options);
        const refs=Array.isArray(inventory?.references)?inventory.references:[];
        return refs.filter(item=>item && item.state==="active").map(item=>({
          asset_id:item.asset_id,label:item.label || "参考图",roles:item.roles,role:product.roleLabel()
        }));
      }
      case "reference": {
        const result=await product.request("GET",product.relative(path)+"/references/image",{asset_id:msg.asset_id},options);
        return result.data_url;
      }
      case "image-models": {
        if (!modelApi) throw Error("当前小屋角色没有模型管理接口");
        return product.request("GET",product.relative(modelApi)+"/image/animation-studio/models",{},options);
      }
      case "image-generate": {
        if (!modelApi) throw Error("当前小屋角色没有模型管理接口");
        if (!msg.request || typeof msg.request!=="object") throw Error("生成任务数据无效");
        return product.request("POST",product.relative(modelApi)+"/image/animation-studio/generate",msg.request,
          {...options,timeoutMs:360000});
      }
      case "close":
        close();
        return;
      default: throw Error("工作台请求无效");
    }
  }
  window.addEventListener("message",event=>{
    if (!editor?.frame || event.source!==editor.frame.contentWindow || event.data!=="animation-ready") return;
    const room=session;
    const {port1,port2}=new MessageChannel();
    editor.port?.close();
    editor.port=port1;
    port1.onmessage=async({data})=>{
      if (editor?.port!==port1) return;
      try {
        const result=await process(room,data);
        if (editor?.port===port1 && room===session) port1.postMessage({id:data.id,result});
      } catch (error) {
        port1.postMessage({id:data.id,error:error.message,code:error.code || "",confirmed:error.confirmed===true});
      }
    };
    event.source.postMessage("cottage-animation","*",[port2]);
  });
  function openYsm(room) {
    const hub=editor;
    if (hub?.kind!=="hub" || hub.busy || room!==session) return;
    if (!window.CompanionYsmStudio) {
      hub.feedback.textContent="请刷新小屋以加载 YSM 工作台。";
      return;
    }
    const current=()=>editor===hub && room===session && currentScope()===room.scope;
    const actor=room.actor?.value;
    const version=room.actor?.version;
    hub.kind="ysm";
    hub.dialog.setAttribute("aria-label","YSM 角色入屋");
    hub.dispose=window.CompanionYsmStudio.open(hub.dialog,{
      current, close, room, lite:litePerformanceMode,
      back() {
        close({resumeRoom:false});
        showRoleHub(room);
      },
      process:msg=>process(room,msg),
      async build(body) {
        if (!current()) throw Error("小屋角色已切换");
        if (room.temporary) throw Error("请先登录管理面板并选择小屋角色。");
        const result=await product.request("POST",endpoint+"/ysm",{...body,scope:room.scope},
          {bypassCache:true,timeoutMs:90000});
        if (!current()) return;
        if (body.action==="handoff") {
          await window.AstrBotPluginPage.download(endpoint+"/export",{ticket:result.ticket},"YSM-agent-task.zip");
        }
        return result;
      },
      async save(model) {
        if (!current() || room.temporary) throw Error("请重新选择小屋角色。");
        const value=model ? {id:model.id,name:model.name,enabled:true,ysm:model.module,paper:paperActor(actor) || null}
          : {...actor,enabled:false};
        const saved=await documentFor(room,"resident",value,version);
        room.actor={value,version:saved.version};
        render(room);
        if (current()) close();
      }
    });
    hub.dialog.scrollTop=0;
  }
  function roleActionCard({title,description,label,kind,primary=false,action}) {
    const card=document.createElement("section");
    card.className="role-action-card"+(primary?" is-primary":"");
    const heading=document.createElement("h3");
    heading.textContent=title;
    const detail=document.createElement("p");
    detail.textContent=description;
    const button=document.createElement("button");
    button.type="button";
    button.className=primary?"role-action-button is-primary":"role-action-button";
    button.textContent=label;
    button.addEventListener("click",()=>action ? action(button) : openStudio(kind,button));
    card.append(heading,detail,button);
    return card;
  }
  async function checkStudioUpdate(hub,{force=false}={}) {
    const checker=window.CompanionOptionalModules?.checkUpdate;
    if (typeof checker!=="function" || !hub?.status) return;
    let info=null;
    try {
      info=await checker("role-animation-studio",{force});
    } catch {
      return;
    }
    if (hub!==editor || hub.kind!=="hub") return;
    const existing=hub.dialog.querySelector("[data-role-studio-update]");
    if (!info?.updateAvailable || !info.availableVersion) {
      existing?.remove();
      return;
    }
    const banner=document.createElement("section");
    banner.className="role-hub-modules";
    banner.dataset.roleStudioUpdate=info.availableVersion;
    const copy=document.createElement("div");
    const heading=document.createElement("h2");
    heading.textContent="角色动画工作台有新版本";
    const detail=document.createElement("p");
    detail.textContent=`当前已安装 v${info.installedVersion}，可更新至 v${info.availableVersion}，已保存的模板和草稿会自动保留。`;
    copy.append(heading,detail);
    const upgradeButton=document.createElement("button");
    upgradeButton.type="button";
    upgradeButton.className="role-action-button is-primary";
    upgradeButton.textContent=`更新到 v${info.availableVersion}`;
    upgradeButton.addEventListener("click",async()=>{
      try {
        const result=await window.CompanionOptionalModules?.open({focusId:"role-animation-studio"});
        if (result?.installedId==="role-animation-studio") {
          banner.remove();
        } else if (hub===editor && hub.kind==="hub") {
          void checkStudioUpdate(hub,{force:true});
        }
      } catch (error) {
        toast(error.message);
      }
    });
    banner.append(copy,upgradeButton);
    if (existing) existing.replaceWith(banner);
    else hub.status.after(banner);
  }
  function showRoleHub(room) {
    if (editor || room!==session) return;
    const actor=activeActor(room.actor?.value) || null;
    const module=actor?.ysm || actor?.module;
    const hasTemplate=typeof module?.atlas==="string" && module.atlas.startsWith("data:image/png;base64,");
    const dialog=document.createElement("dialog");
    dialog.className="cottage-animation cottage-role-picker";
    dialog.setAttribute("aria-label","角色管理与生成入口");
    const shell=document.createElement("main");
    shell.className="role-hub";
    const content=document.createElement("div");
    content.className="role-hub-content";

    const header=document.createElement("header");
    header.className="role-hub-header";
    const eyebrow=document.createElement("p");
    eyebrow.textContent="陪伴小屋 · 角色工坊";
    const closeButton=document.createElement("button");
    closeButton.type="button";
    closeButton.className="role-hub-close";
    closeButton.setAttribute("aria-label","关闭角色工坊");
    closeButton.textContent="×";
    closeButton.addEventListener("click",close);
    header.append(eyebrow,closeButton);

    const status=document.createElement("section");
    status.className="role-hub-status"+(hasTemplate?" has-character":" is-empty");
    const stateLabel=document.createElement("p");
    stateLabel.className="role-hub-kicker";
    stateLabel.textContent=actor?.ysm?"当前 YSM 角色":hasTemplate?"当前模板":"角色模板";
    const title=document.createElement("h1");
    title.textContent=hasTemplate?(actor.name || "已选模板"):"暂未选择模板";
    const description=document.createElement("p");
    description.textContent=hasTemplate
      ? (actor.enabled?"小屋正在使用这个模板。":"模板已保存，可随时在小屋中使用。")
      : "选择生成方式，再挑选参考图、生图模型和动作模板。";
    if (actor?.ysm) description.textContent="小屋正在使用这个 3D 角色，可在 YSM 工作台切回原角色。";
    status.append(stateLabel,title,description);

    const sectionTitle=document.createElement("div");
    sectionTitle.className="role-hub-section-title";
    const manageTitle=document.createElement("h2");
    manageTitle.textContent="模板管理";
    const manageCopy=document.createElement("p");
    manageCopy.textContent="浏览内置模板，管理已保存的模板和草稿。";
    sectionTitle.append(manageTitle,manageCopy);

    const actions=document.createElement("div");
    actions.className="role-hub-actions role-hub-generation";
    actions.append(roleActionCard({
      title:"YSM 角色入屋",
      description:"从三视图准备建模任务，或导入 YSM 模型包，在小屋试动作。",
      label:"打开 YSM 工作台",
      primary:true,
      action:()=>openYsm(room),
    }));
    actions.append(roleActionCard({
      title:"角色模板库",
      description:"选择小屋使用的模板，调整形象和动作。",
      label:"打开模板库",
      kind:"",
    }));

    const generationTitle=document.createElement("div");
    generationTitle.className="role-hub-section-title role-hub-generation-title";
    const generationHeading=document.createElement("h2");
    generationHeading.textContent="角色生成入口";
    const generationCopy=document.createElement("p");
    generationCopy.textContent="小屋角色功能尚处于探索阶段，目前效果不佳。";
    generationTitle.append(generationHeading,generationCopy);
    const generationCards=document.createElement("div");
    generationCards.className="role-hub-actions role-hub-generation";
    generationCards.append(
      roleActionCard({title:"新建角色形象",description:"选择身份参考图，再为动作模板生成角色候选。",label:"新建角色形象",kind:"character",primary:true}),
      roleActionCard({title:"添加服装形象",description:"选择服饰参考图，为当前模板生成换装候选。",label:"添加服装形象",kind:"outfit"})
    );

    const moduleSection=document.createElement("section");
    moduleSection.className="role-hub-modules";
    const moduleCopy=document.createElement("div");
    const moduleHeading=document.createElement("h2");
    moduleHeading.textContent="可选模块";
    const moduleDescription=document.createElement("p");
    moduleDescription.textContent="按需下载角色工作台或 MiSans 字体，管理已安装模块。";
    moduleCopy.append(moduleHeading,moduleDescription);
    const moduleButton=document.createElement("button");
    moduleButton.type="button";
    moduleButton.className="role-action-button";
    moduleButton.textContent="管理模块";
    moduleButton.addEventListener("click",()=>{
      window.CompanionOptionalModules?.open()
        .then(()=>{if (editor?.kind==="hub") void checkStudioUpdate(editor,{force:true});})
        .catch(error=>toast(error.message));
    });
    moduleSection.append(moduleCopy,moduleButton);

    const feedback=document.createElement("p");
    feedback.className="role-hub-message";
    feedback.setAttribute("role","status");
    content.append(header,status,sectionTitle,actions,generationTitle,generationCards,feedback,moduleSection);
    shell.append(content);
    dialog.append(shell);
    dialog.addEventListener("cancel",event=>{event.preventDefault();close();});
    const hub={dialog,frame:null,port:null,kind:"hub",feedback,status};
    editor=hub;
    document.body.append(dialog);
    voxelController?.setActive?.(false);
    dialog.showModal();
    void checkStudioUpdate(hub);
  }
  async function openStudio(generationType,button) {
    const hub=editor;
    if (hub?.kind!=="hub" || hub.busy) return;
    const label=button.textContent;
    hub.busy=true;
    hub.feedback.textContent="";
    button.textContent="正在打开…";
    try {
      const modules=window.CompanionOptionalModules;
      if (!modules) throw Error("请刷新小屋后重试。");
      let html=await modules.buildStudioDocument(generationType);
      if (hub!==editor) return;
      if (!html) {
        const result=await modules.open({focusId:"role-animation-studio"});
        if (hub!==editor || !result?.installedId) return;
        html=await modules.buildStudioDocument(generationType);
        if (hub!==editor) return;
        if (!html) throw Error("请在模块管理中重新下载工作台。");
      }
      const frame=document.createElement("iframe");
      frame.title="角色动画工作台";
      frame.name="companion-cottage-studio";
      frame.setAttribute("sandbox","allow-scripts allow-forms");
      frame.srcdoc=html;
      hub.frame=frame;
      hub.kind="studio";
      hub.dialog.classList.remove("cottage-role-picker");
      hub.dialog.setAttribute("aria-label",frame.title);
      hub.dialog.replaceChildren(frame);
      frame.focus();
    } catch (error) {
      if (hub!==editor) return;
      hub.feedback.textContent=error.message || "工作台加载失败，请重新下载模块。";
      button.after(hub.feedback);
      hub.feedback.scrollIntoView({block:"nearest"});
    } finally {
      hub.busy=false;
      button.textContent=label;
    }
  }
  async function open() {
    await sync();
    if (editor?.kind==="studio") {
      editor.frame?.focus();
      return;
    }
    if (!editor) showRoleHub(session);
  }
  document.addEventListener("click",event=>{
    if (event.target.closest("[data-room-animation]")) open().catch(error=>toast(error.message));
  });
  document.getElementById("detailDialog")?.addEventListener("close",()=>sync());
  return {open,sync,get opened(){return !!editor;}};
})();
