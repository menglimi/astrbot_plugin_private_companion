/* Opaque-origin compatible bridge for bundled workspaces. */
"use strict";
(() => {
  const target = globalThis.crypto;
  if (!target || typeof target.randomUUID === "function") return;
  const randomUUID = () => {
    const bytes = new Uint8Array(16);
    if (typeof target.getRandomValues === "function") target.getRandomValues(bytes);
    else for (let index = 0; index < bytes.length; index++) bytes[index] = Math.floor(Math.random() * 256);
    bytes[6] = (bytes[6] & 0x0f) | 0x40;
    bytes[8] = (bytes[8] & 0x3f) | 0x80;
    const hex = [...bytes].map(value => value.toString(16).padStart(2, "0")).join("");
    return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
  };
  try { Object.defineProperty(target, "randomUUID", {value: randomUUID, configurable: true}); }
  catch { target.randomUUID = randomUUID; }
})();
(() => {
  const pending=new Map(),pendingConfirms=new Map(),readingSources=new Map();let count=0,context=null,readyResolve,draftHandler=null,hostViewport=null;
  const DEFAULT_REQUEST_TIMEOUT_MS=18000,MAX_REQUEST_TIMEOUT_MS=300000;
  const ready=new Promise(resolve=>{readyResolve=resolve;});
  const send=payload=>parent.postMessage({channel:"companion-workspace",...payload},"*");
  /* 外观维度：主题沿用原有通道，另外四项按 name/value 应用。
     工作区各自的样式表只用得上其中一部分，未声明的维度不会产生副作用。
     主题列表取自 theme.js 注册表，不在这里再抄一份——抄一份就会飘，
     主页面加主题而工作区不认，值会被这个白名单挡掉、主题静默不生效。 */
  const themeIds = globalThis.CompanionTheme?.IDS || ["courtyard","dawn","dusk","night","walnut","contrast"];
  const appearanceDimensions={
    theme:{dataset:"theme",values:themeIds},
    density:{dataset:"density",values:["compact","standard","roomy"]},
    radius:{dataset:"radius",values:["sharp","standard","round"]},
    typeScale:{dataset:"typeScale",values:["s","m","l","xl"]},
    motion:{dataset:"motion",values:["full","low","off"]},
  };
  const suppressThemeTransitions=()=>{
    const root=document.documentElement;
    if(!root?.classList)return;
    root.classList.add("is-theme-switching");
    const clear=()=>root.classList.remove("is-theme-switching");
    if(typeof window.requestAnimationFrame==="function"){
      window.requestAnimationFrame(()=>window.requestAnimationFrame(clear));
    }else setTimeout(clear,32);
  };
  const applyHostViewport=raw=>{
    if(!raw||typeof raw!=="object")return null;
    const viewportHeight=Number(raw.viewportHeight??raw.height);
    const iframeTop=Number(raw.iframeTop);
    const scrollTop=Number(raw.scrollTop);
    if(!Number.isFinite(viewportHeight)||viewportHeight<=0)return null;
    const clampedVh=Math.max(240,Math.round(viewportHeight));
    const safeIframeTop=Number.isFinite(iframeTop)?iframeTop:0;
    const safeScrollTop=Number.isFinite(scrollTop)?Math.max(0,scrollTop):0;
    const visibleTop=Number.isFinite(Number(raw.visibleTop))
      ?Math.max(0,Number(raw.visibleTop))
      :Math.max(0,-safeIframeTop);
    const visibleHeight=Number.isFinite(Number(raw.visibleHeight))
      ?Math.max(180,Math.min(clampedVh,Number(raw.visibleHeight)))
      :Math.max(180,Math.min(clampedVh,clampedVh-Math.max(0,safeIframeTop)));
    hostViewport={
      viewportHeight:clampedVh,
      iframeTop:safeIframeTop,
      scrollTop:safeScrollTop,
      visibleTop,
      visibleHeight,
    };
    document.documentElement?.style?.setProperty?.("--host-vh",`${clampedVh}px`);
    document.dispatchEvent(new CustomEvent("companion-viewport-change",{detail:hostViewport}));
    return hostViewport;
  };
  const applyDimension=(name,value)=>{
    const spec=appearanceDimensions[name];
    // 主题额外走一次旧名迁移：工作区若被单独打开，localStorage 里可能还是 mist/grove/coral。
    if(name==="theme"&&globalThis.CompanionTheme)value=globalThis.CompanionTheme.migrate(value);
    if(!spec||!spec.values.includes(value))return false;
    if(name==="theme"&&document.documentElement?.dataset?.theme!==value)suppressThemeTransitions();
    document.documentElement.dataset[spec.dataset]=value;
    document.dispatchEvent(new CustomEvent("companion-appearance-change",{detail:{name,value}}));
    return true;
  };
  window.addEventListener("message",event=>{
    if(event.source!==parent||event.data?.channel!=="companion-workspace")return;
    const message=event.data;
    if(message.kind==="context"){
      context=message.context;
      if(context?.viewport)applyHostViewport(context.viewport);
      readyResolve(context);
      document.dispatchEvent(new CustomEvent("companion-context-change",{detail:context}));return;
    }
    if(message.kind==="viewport"){
      applyHostViewport(message.viewport||message);
      return;
    }
    if(message.kind==="draft-action"){
      Promise.resolve().then(()=>draftHandler?.[message.action]?.()).then(result=>
        send({kind:"draft-action-result",requestId:message.requestId,result:result===true?true:{error:result?.error||"改动仍未处理，请回到成员详情核对。"}}),
        ()=>send({kind:"draft-action-result",requestId:message.requestId,result:{error:"操作未完成，草稿仍保留。"}}));
      return;
    }
    if(message.kind==="host-mappings-refreshed"){
      document.dispatchEvent(new CustomEvent("companion-mappings-change",{detail:message}));return;
    }
    if(message.kind==="host-mappings-refresh-failed"){
      document.dispatchEvent(new CustomEvent("companion-mappings-refresh-failed",{detail:message}));return;
    }
    if(message.kind==="theme"&&appearanceDimensions.theme.values.includes(message.theme)){
      applyDimension("theme",message.theme);
      document.dispatchEvent(new CustomEvent("companion-theme-change",{detail:{theme:message.theme}}));
      return;
    }
    if(message.kind==="appearance"){
      if(message.appearance)for(const [name,value] of Object.entries(message.appearance))applyDimension(name,value);
      else applyDimension(message.name,message.value);
      return;
    }
    if(message.kind==="navigate-failed"){
      document.dispatchEvent(new CustomEvent("companion-navigate-failed",{detail:message}));return;
    }
    if(message.kind==="focus-selector"&&typeof message.selector==="string"&&message.selector){
      const tryFocus=(attempt=0)=>{
        let node=null;
        try{node=document.querySelector(message.selector);}catch(_){return;}
        if(!node){
          if(attempt<25){const t=setTimeout(()=>tryFocus(attempt+1),80);t?.unref?.();}
          return;
        }
        for(let p=node.parentElement;p;p=p.parentElement){if(p.tagName==="DETAILS")p.open=true;}
        const target=node.closest?.(".shared-model-select, .shared-model-panel, section, label")||node;
        const reduced=window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
          ||["low","off"].includes(document.documentElement?.dataset?.motion);
        node.scrollIntoView?.({behavior:reduced?"instant":"smooth",block:"center"});
        const rect=(target||node).getBoundingClientRect?.();
        if(rect&&Number.isFinite(rect.top)){
          const scrollY=Number.isFinite(window.scrollY)?window.scrollY:0;
          send({
            kind:"focus-scroll",
            top:rect.top+scrollY,
            height:Number.isFinite(rect.height)?rect.height:0,
            reduced:Boolean(reduced),
          });
        }
        if(node.matches?.("button,input,select,textarea,a"))node.focus?.({preventScroll:true});
        else if(typeof node.focus==="function"){
          if(!node.hasAttribute?.("tabindex"))node.tabIndex=-1;
          node.focus({preventScroll:true});
        }
        if(message.highlight!==false&&target?.classList){
          target.classList.remove("is-search-target");
          void target.offsetWidth;
          target.classList.add("is-search-target");
          const timer=setTimeout(()=>target.classList?.remove?.("is-search-target"),2400);
          timer?.unref?.();
        }
      };
      tryFocus();
      return;
    }
    if(message.kind==="confirm-result"&&pendingConfirms.has(message.requestId)){
      const item=pendingConfirms.get(message.requestId);pendingConfirms.delete(message.requestId);
      item.resolve(message.code?null:message.confirmed===true);return;
    }
    if(message.kind==="reading-source-result"&&readingSources.has(message.requestId)){
      const resolve=readingSources.get(message.requestId);readingSources.delete(message.requestId);
      resolve(message.saved===null?null:message.saved===true);return;
    }
    if(message.kind!=="response"||!pending.has(message.requestId))return;
    const item=pending.get(message.requestId);pending.delete(message.requestId);clearTimeout(item.timer);
    if(message.ok)item.resolve(message.data);else item.reject(Object.assign(new Error(message.error),
      {code:message.code,reason:message.reason,sourceLabel:message.sourceLabel,
        confirmed:message.confirmed===true}));
  });
  function request(method,path,body,options){return new Promise((resolve,reject)=>{
    const requestId="workspace-"+(++count);
    const requested=options?.timeoutMs;
    const timeoutMs=Number.isInteger(requested)&&requested>=1000
      ?Math.min(requested,MAX_REQUEST_TIMEOUT_MS):DEFAULT_REQUEST_TIMEOUT_MS;
    const timer=setTimeout(()=>{pending.delete(requestId);reject(Object.assign(
      new Error("未收到执行结果，请核对后重试本次操作。"),{code:"bridge_timeout",confirmed:false}));},timeoutMs+1000);
    pending.set(requestId,{resolve,reject,timer});send({kind:"request",requestId,method,path,body,timeoutMs});
  });}
  /* 宿主代开的确认：context 没声明 confirm 就回 null，调用方退回自己的内联框。
     人的确认不设超时：等多久由点按钮的人决定，不能半途放弃再叠一个框。 */
  function hostConfirm(request){return new Promise(resolve=>{
    if(!context||context.confirm!==true){resolve(null);return;}
    const requestId="confirm-"+(++count);
    pendingConfirms.set(requestId,{resolve});
    send({kind:"confirm",requestId,request});
  });}
  function addReadingSource(viewToken,titles){return new Promise(resolve=>{
    if(context?.readingSource!==true){resolve(null);return;}
    const requestId="reading-source-"+(++count);
    readingSources.set(requestId,resolve);
    send({kind:"reading-source",requestId,viewToken,titles});
  });}
  window.AstrBotPluginPage={ready:()=>ready,getContext:()=>context,
    getHostViewport:()=>hostViewport,
    requestHostViewport:()=>{send({kind:"viewport-request"});return hostViewport;},
    scrollHostToOffset:(top,height=0,reduced=false)=>send({kind:"focus-scroll",top:Number(top)||0,height:Number(height)||0,reduced:Boolean(reduced)}),
    addReadingSource,
    confirm:request=>hostConfirm(request),
    registerDraftHandler:handler=>{draftHandler=handler;},
    reportDraft:metadata=>send({kind:"draft-state",draft:metadata}),
    apiGet:(path,body,options)=>request("GET",path,body,options),
    apiPost:(path,body,options)=>request("POST",path,body,options)};
  const measureContentHeight=()=>{
    const body=document.body;
    if(!body)return 0;
    const readStyle=el=>typeof getComputedStyle==="function"?getComputedStyle(el):null;
    const bodyStyle=readStyle(body);
    const padBottom=bodyStyle?parseFloat(bodyStyle.paddingBottom)||0:0;
    const root=document.querySelector?.("main");
    if(root){
      const rootStyle=readStyle(root);
      const marginBottom=rootStyle?parseFloat(rootStyle.marginBottom)||0:0;
      if(typeof root.getBoundingClientRect==="function"){
        const rect=root.getBoundingClientRect();
        const scrollY=Number.isFinite(window.scrollY)?window.scrollY:0;
        const top=rect.top+scrollY;
        const bottom=Math.max(rect.bottom+scrollY,top+(root.scrollHeight||0));
        const measured=Math.ceil(bottom+marginBottom+padBottom);
        if(Number.isFinite(measured)&&measured>0)return measured;
      }
      const fallback=Math.ceil((root.offsetHeight||root.scrollHeight||0)+marginBottom+padBottom);
      if(Number.isFinite(fallback)&&fallback>0)return fallback;
    }
    return Math.ceil(body.offsetHeight||body.scrollHeight||0);
  };
  const isEditableTarget=target=>{
    if(!target||typeof target!=="object")return false;
    const tag=String(target.tagName||"").toUpperCase();
    if(tag==="INPUT"||tag==="TEXTAREA"||tag==="SELECT")return true;
    if(target.isContentEditable)return true;
    return Boolean(target.closest?.('input,textarea,select,[contenteditable=""],[contenteditable="true"]'));
  };
  document.addEventListener("keydown",event=>{
    if(!event||event.isComposing||event.keyCode===229)return;
    const key=String(event.key||"");
    if((event.metaKey||event.ctrlKey)&&key.toLowerCase()==="k"){
      event.preventDefault();
      send({kind:"open-search",toggle:true});
      return;
    }
    if(key==="/"&&!event.ctrlKey&&!event.metaKey&&!event.altKey&&!isEditableTarget(event.target)){
      event.preventDefault();
      send({kind:"open-search",toggle:false});
    }
  });
  document.addEventListener("DOMContentLoaded",async()=>{
    document.querySelectorAll("#start-host,#stop-host").forEach(el=>el.hidden=true);
    await ready;
    if(context.tab)document.querySelector('[data-tab="'+CSS.escape(context.tab)+'"]')?.click();
    let last=0;
    const reportHeight=()=>{
      const height=measureContentHeight();
      if(height>0&&height!==last){last=height;send({kind:"resize",height});}
    };
    reportHeight();
    if(typeof ResizeObserver==="function"){
      const observer=new ResizeObserver(reportHeight);
      const root=document.querySelector?.("main");
      if(root)observer.observe(root);
      if(document.body&&document.body!==root)observer.observe(document.body);
    }
  });
  send({kind:"ready"});
})();
