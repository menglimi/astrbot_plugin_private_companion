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
  const pending=new Map(),pendingConfirms=new Map();let count=0,context=null,readyResolve,draftHandler=null,sessionNonce="";
  const DEFAULT_REQUEST_TIMEOUT_MS=18000,MAX_REQUEST_TIMEOUT_MS=300000;
  const ready=new Promise(resolve=>{readyResolve=resolve;});
  const send=payload=>parent.postMessage({channel:"companion-workspace",...(sessionNonce?{sessionNonce}:{}),...payload},"*");
  /* 外观维度：主题沿用原有通道，另外四项按 name/value 应用。
     工作区各自的样式表只用得上其中一部分，未声明的维度不会产生副作用。
     主题列表取自 theme.js 注册表，不在这里再抄一份——抄一份就会飘，
     主页面加主题而工作区不认，值会被这个白名单挡掉、主题静默不生效。 */
  const themeIds = globalThis.CompanionTheme?.IDS || ["courtyard","dawn","dusk","night","walnut","contrast"];
  const LEGACY_THEMES = {mist:"dawn",grove:"courtyard",coral:"dusk",light:"dawn",dark:"night"};
  const DARK_THEMES = {night:true,walnut:true,dark:true};
  const SAFE_TOKEN_NAME = /^--(?:t|skin|bg|text|border|accent|scrim|focus|dur|sp|r|fs)(?:-[a-z0-9-]+)?$/;
  const UNSAFE_TOKEN_VALUE = /[;{}]|url\s*\(|expression\s*\(/i;
  const appearanceDimensions={
    theme:{dataset:"theme",values:themeIds},
    density:{dataset:"density",values:["compact","standard","roomy"]},
    radius:{dataset:"radius",values:["sharp","standard","round"]},
    typeScale:{dataset:"typeScale",values:["s","m","l","xl"]},
    motion:{dataset:"motion",values:["full","low","off"]},
  };
  const normalizeTheme=value=>{
    const raw=String(value||"");
    if(globalThis.CompanionTheme?.migrate)return globalThis.CompanionTheme.migrate(raw);
    return LEGACY_THEMES[raw]||raw;
  };
  const syncColorScheme=theme=>{
    const root=document.documentElement;
    if(!root)return;
    const scheme=DARK_THEMES[theme]?"dark":"light";
    if(root.style&&typeof root.style==="object"){
      try{root.style.colorScheme=scheme;}catch(_){}
    }
    const meta=document.querySelector?.('meta[name="color-scheme"]');
    if(meta&&typeof meta.setAttribute==="function")meta.setAttribute("content",scheme);
  };
  const appliedTokenKeys=new Set();
  const applyThemeTokens=tokens=>{
    const style=document.documentElement?.style;
    if(!tokens||typeof tokens!=="object"||!style||typeof style.setProperty!=="function")return 0;
    const nextKeys=new Set();
    let applied=0;
    for(const [name,raw] of Object.entries(tokens)){
      if(!SAFE_TOKEN_NAME.test(name))continue;
      const value=String(raw??"").trim();
      if(!value||UNSAFE_TOKEN_VALUE.test(value))continue;
      try{
        style.setProperty(name,value);
        nextKeys.add(name);
        appliedKeysRecord(name);
        applied+=1;
      }catch(_){}
    }
    if(typeof style.removeProperty==="function"){
      for(const oldKey of [...appliedTokenKeys]){
        if(!nextKeys.has(oldKey)){
          try{style.removeProperty(oldKey);}catch(_){}
          appliedTokenKeys.delete(oldKey);
        }
      }
    }
    return applied;
  };
  const appliedKeysRecord=name=>appliedTokenKeys.add(name);
  const applyDimension=(name,value)=>{
    const spec=appearanceDimensions[name];
    // 主题额外走一次旧名迁移：工作区若被单独打开，localStorage 里可能还是 mist/grove/coral。
    if(name==="theme")value=normalizeTheme(value);
    if(!spec||!spec.values.includes(value))return false;
    if(document.documentElement?.dataset)document.documentElement.dataset[spec.dataset]=value;
    if(name==="theme")syncColorScheme(value);
    document.dispatchEvent(new CustomEvent("companion-appearance-change",{detail:{name,value}}));
    return true;
  };
  if(document.documentElement?.dataset?.theme){
    syncColorScheme(normalizeTheme(document.documentElement.dataset.theme));
  }
  window.addEventListener("message",event=>{
    if(event.source!==parent||event.data?.channel!=="companion-workspace")return;
    const message=event.data;
    if(typeof message.sessionNonce==="string"&&message.sessionNonce){
      if(!sessionNonce)sessionNonce=message.sessionNonce;
      else if(message.sessionNonce!==sessionNonce)return;
    }
    if(message.kind==="context"){
      context=message.context;readyResolve(context);
      document.dispatchEvent(new CustomEvent("companion-context-change",{detail:context}));return;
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
    if(message.kind==="theme-tokens"){
      applyThemeTokens(message.tokens);
      if(message.theme)applyDimension("theme",message.theme);
      document.dispatchEvent(new CustomEvent("companion-theme-change",{detail:{theme:document.documentElement?.dataset?.theme||message.theme||"",tokens:message.tokens||null}}));
      return;
    }
    if(message.kind==="theme"){
      const normalized=normalizeTheme(message.theme);
      if(!appearanceDimensions.theme.values.includes(normalized))return;
      if(message.tokens)applyThemeTokens(message.tokens);
      applyDimension("theme",normalized);
      document.dispatchEvent(new CustomEvent("companion-theme-change",{detail:{theme:normalized,tokens:message.tokens||null}}));
      return;
    }
    if(message.kind==="appearance"){
      if(message.tokens)applyThemeTokens(message.tokens);
      if(message.appearance)for(const [name,value] of Object.entries(message.appearance))applyDimension(name,value);
      else applyDimension(message.name,message.value);
      if(message.appearance?.theme||message.name==="theme"){
        document.dispatchEvent(new CustomEvent("companion-theme-change",{detail:{theme:document.documentElement?.dataset?.theme||"",tokens:message.tokens||null}}));
      }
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
  window.AstrBotPluginPage={ready:()=>ready,getContext:()=>context,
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
