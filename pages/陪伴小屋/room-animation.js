"use strict";

window.CompanionRoomAnimation = (() => {
  const endpoint = "page/room-animation";
  const options = {bypassCache:true, timeoutMs:90000};
  let session, editor, mounted, applied;
  let desk = false;

  function current(room) {
    return room === session && room.scope === (product.roomLayoutScope() || null);
  }
  function render(room) {
    if (!current(room)) return;
    const actor = room.actor?.value;
    const visible = actor?.enabled && actor.ysm?.format === "cottage.ysm.v1" &&
      actor.ysm.atlas?.startsWith("data:image/png;base64,");
    document.querySelectorAll(".stage-overlay [data-room-animation]").forEach(button => {
      button.setAttribute("aria-pressed", String(Boolean(visible)));
    });
    if (!voxelController?.setResident) return;
    const atDesk = Boolean(document.querySelector("#detailDialog[open][data-resident-desk]")) ||
      window.CompanionShell?.furniture === "desk" ||
      (route === "life" && lifeTab === "diary" && ["archive","reading"].includes(lifeWorkspaceTab));
    if (mounted === voxelController && applied === actor && desk === atDesk) return;
    mounted = voxelController;
    applied = actor;
    desk = atDesk;
    voxelController.setResident(visible ? {
      appearance:{height:1},
      presentation:{mode:"ysm", id:actor.id, module:actor.ysm},
      work:desk ? {title:"日记", ref:{id:"desk"}} : null
    } : null);
  }
  function close() {
    if (!editor) return;
    const {dialog, dispose} = editor;
    editor = null;
    dispose?.();
    dialog.close();
    dialog.remove();
    voxelController?.setActive?.(!document.hidden && !window.CompanionShell?.section);
  }
  function residentKey(room) {
    return {scope:room.scope, key:"resident", view:"ysm"};
  }
  async function readResident(room) {
    room.error = "";
    if (!room.scope) {
      room.error = "请登录 AstrBot 管理面板并选择小屋角色。";
      return;
    }
    try {
      room.actor = await product.request("GET", endpoint, residentKey(room), options);
    } catch (error) {
      room.error = error.message || "暂时无法读取小屋角色。";
    }
    render(room);
  }
  function sync() {
    const scope = product.roomLayoutScope() || null;
    if (session?.scope !== scope) {
      close();
      mounted = applied = null;
      session = {scope, actor:null, draft:{}};
      session.ready = readResident(session);
    }
    render(session);
    return session.ready;
  }
  async function download(room, ticket, filename) {
    if (current(room)) await window.AstrBotPluginPage.download(endpoint + "/export", {ticket}, filename);
  }
  async function process(room, msg) {
    if (!current(room)) throw Error("小屋角色已切换");
    const role = product.role();
    const path = role?.image_material_api;
    const modelApi = role?.model_api;
    switch (msg.action) {
      case "download": {
        const {ticket} = await product.request("POST", endpoint + "/export", {data:msg.data}, options);
        return download(room, ticket, msg.filename);
      }
      case "references": {
        if (!path) return [];
        const inventory = await product.request("GET", product.relative(path), {}, options);
        const refs = Array.isArray(inventory?.references) ? inventory.references : [];
        return refs.filter(item => item?.state === "active" && item.asset_id)
          .map(item => ({asset_id:item.asset_id, label:item.label || "参考图"}));
      }
      case "reference": {
        const image = await product.request("GET", product.relative(path) + "/references/image", {asset_id:msg.asset_id}, options);
        return image.data_url;
      }
      case "image-models":
        if (!modelApi) return {models:[]};
        return product.request("GET", product.relative(modelApi) + "/image/animation-studio/models", {}, options);
      case "image-generate":
        if (!modelApi) throw Error("请先为当前角色配置改图模型。");
        return product.request("POST", product.relative(modelApi) + "/image/animation-studio/generate", msg.request,
          {...options, timeoutMs:360000});
      default:
        throw Error("工作台请求无效");
    }
  }
  async function saveResident(room, body) {
    try {
      const saved = await product.request("POST", endpoint, body, options);
      room.actor = {value:body.value, version:saved.version};
      render(room);
    } catch (error) {
      if (error.code !== "room_animation_conflict") throw error;
      await readResident(room);
      throw Error("另一窗口已更新角色，请重新打开工作台核对后再保存。");
    }
  }
  async function open() {
    const ready = sync();
    const room = session;
    await ready;
    if (editor || !current(room)) return;
    if (!window.CompanionYsmStudio) throw Error("请刷新小屋以加载 YSM 工作台。");
    const dialog = document.createElement("dialog");
    dialog.className = "cottage-ysm";
    dialog.setAttribute("aria-label", "YSM 角色工作台");
    dialog.addEventListener("cancel", event => { event.preventDefault(); close(); });
    document.body.append(dialog);
    const snapshot = room.actor;
    const panel = {dialog};
    editor = panel;
    const active = () => editor === panel && current(room);
    voxelController?.setActive?.(false);
    try {
      dialog.showModal();
      panel.dispose = window.CompanionYsmStudio.open(dialog, {
        room, close, current:active, lite:litePerformanceMode,
        role:product.roleLabel?.() || "当前小屋",
        process:msg => {
          if (!active()) throw Error("工作台已关闭。");
          return process(room, msg);
        },
        async retry() {
          room.ready = readResident(room);
          await room.ready;
          if (active()) { close(); await open(); }
        },
        async build(body) {
          if (!active() || !room.actor) throw Error("请重新选择小屋角色。");
          const result = await product.request("POST", endpoint + "/ysm", {...body, scope:room.scope}, options);
          if (active() && body.action === "handoff") {
            await download(room, result.ticket, "YSM-agent-task.zip");
          }
          return result;
        },
        async save(value) {
          if (!active() || !room.actor) throw Error("请重新选择小屋角色。");
          if (room.actor !== snapshot) throw Error("角色已更新，请重新打开工作台。");
          const body = {...residentKey(room), value, version:snapshot.version};
          const saving = saveResident(room, body);
          // Reopening must wait for the write and any conflict refresh.
          room.ready = saving.catch(() => {});
          await saving;
          if (active()) {
            close();
            if (snapshot.value && value.id === snapshot.value.id && value.enabled === snapshot.value.enabled) {
              toast("显示名已更新为「" + value.name + "」");
            } else {
              toast(value.enabled ? value.name + " 已入屋" : "已隐藏角色，可在「角色」里重新入屋。");
            }
          }
        }
      });
    } catch (error) {
      close();
      throw error;
    }
  }
  document.addEventListener("click", event => {
    if (event.target.closest("[data-room-animation]")) open().catch(error => toast(error.message));
  });
  document.getElementById("detailDialog")?.addEventListener("close", sync);
  return {open, sync, get opened() { return Boolean(editor); }};
})();
