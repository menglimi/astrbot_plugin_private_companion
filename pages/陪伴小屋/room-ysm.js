"use strict";

window.CompanionYsmStudio = (() => {
  const imagePrompt = appearance => [
    "帮我生成一张角色的三视图，风格是《我的世界》YSM 模组模型风格。结构不要太复杂，尽量保留体素方块感。",
    "人物外观以所附角色图片为准，保留发型、发色、眼睛、服装轮廓、标志性配饰与配色。" + appearance.trim(),
    "16:9 横向画布，纯白背景。从左到右依次为全身正面、朝左的严格正侧面、背面。三栏各一人，等高、等比例，头顶和脚底对齐，上下留白，视图之间有明显空隙。",
    "用正交视角和均匀照明。自然直立，手臂略离身体，双腿微分。所有视角保持同一身份、造型、服饰和左右配饰的位置。画完整头顶、手和鞋底，背面补齐发尾、衣摆与鞋跟。",
    "只输出一张三视图。省略文字、分隔线、地面投影、场景、额外道具和其他角色。"
  ].join("\n");
  const agentPrompt = [
    "请先阅读当前目录的 TASK.md，用 https://github.com/chenx5452321/ysm-ai-engine 尽可能还原 reference/three-view.png 的三视图，制作成一个《我的世界》YSM 模型。",
    "按白模与比例、纹理与上色、动作与穿模三个阶段完成。每做完一个大阶段就停下来，实际渲染多角度效果图向我汇报，指出与原图的差异，等我确认再继续。",
    "最后运行 ysm-validate，修复全部错误后交付可直接导回小屋的普通模型包 delivery/resident.zip（含 ysm.json），另附可编辑的 .bbmodel、构建脚本和预览图。"
  ].join("\n");

  const layout = `
    <div class="role-hub-content">
      <header class="role-hub-header">
        <button class="role-action-button" data-back>‹ 角色工坊</button>
        <button class="role-hub-close" aria-label="关闭 YSM 工作台" data-close>×</button>
      </header>
      <h1>YSM 角色入屋</h1>
      <fieldset data-form>
        <div class="ysm-row ysm-start">
          <label class="role-action-button is-primary">上传三视图<input type="file" data-sheet accept="image/png,image/jpeg,image/webp"></label>
          <button class="role-action-button" data-generate-panel aria-expanded="false">从已有图片生成</button>
          <label class="role-action-button">导入模型包<input type="file" data-pack accept=".zip,.ysm,application/zip"></label>
        </div>
        <p>三视图按正面、侧面、背面横排，支持 PNG、JPEG、WebP，最大 12 MiB。已有模型可直接选含 ysm.json 的源 ZIP，最大 32 MiB。</p>
        <div class="ysm-row ysm-current" data-current hidden>
          <strong data-name></strong>
          <button class="role-action-button" data-review>查看已存模型</button>
          <button class="role-action-button" data-restore>切回原角色</button>
        </div>
        <section class="ysm-card" data-generator hidden>
          <h2>从角色图生成三视图</h2>
          <div class="ysm-reference">
            <img data-source alt="所选角色参考图" hidden>
            <div class="ysm-stack">
              <div class="ysm-row">
                <label class="role-action-button">上传角色图<input type="file" data-input accept="image/png,image/jpeg,image/webp"></label>
                <select data-gallery aria-label="小屋参考图库"><option value="">选择小屋参考图</option></select>
              </div>
              <label>补充外观描述（可选）<textarea data-appearance rows="2" placeholder="例如，左耳有银色耳坠，背面保留红色连帽"></textarea></label>
            </div>
          </div>
          <details>
            <summary>三视图提示词</summary>
            <textarea readonly data-prompt rows="6" aria-label="三视图提示词"></textarea>
          </details>
          <div class="ysm-row">
            <button class="role-action-button" data-copy-image>复制三视图提示词</button>
            <select data-model aria-label="改图模型"></select>
            <button class="role-action-button is-primary" data-generate>生成三视图</button>
            <button class="role-action-button" data-reset hidden>放弃查询</button>
          </div>
          <p data-image-info>生成时将角色图与提示词发送给所选改图模型，按该模型计费。角色图最大 10 MiB。</p>
        </section>
        <section class="ysm-card" data-reference hidden>
          <h2>核对三视图</h2>
          <img data-sheet-image alt="正面、侧面、背面三视图">
          <div class="ysm-row">
            <label>中间侧面朝向 <select data-direction><option value="left">向左</option><option value="right">向右</option></select></label>
            <button class="role-action-button" data-download-sheet>下载三视图</button>
          </div>
        </section>
        <section class="ysm-card" data-preview hidden>
          <h2 data-preview-title></h2>
          <div class="ysm-preview-layout">
            <div class="ysm-stage" data-stage></div>
            <div class="ysm-stack">
              <strong data-stats></strong>
              <p data-preview-info>拖动旋转，滚轮或双指缩放。小屋用标准骨骼驱动动作，显示首张贴图。</p>
              <div class="ysm-row" aria-label="试动作" data-actions>
                <button data-pose="idle" aria-pressed="true">站立</button>
                <button data-pose="walk" aria-pressed="false">走路</button>
                <button data-pose="sit" aria-pressed="false">坐下</button>
                <button data-pose="wave" aria-pressed="false">挥手</button>
              </div>
              <label>小屋显示名<input data-title maxlength="60" type="text"></label>
              <button class="role-action-button is-primary" data-save disabled>确认入屋</button>
              <div class="ysm-row" data-exports hidden>
                <button class="role-action-button" data-zip>下载粗模 ZIP</button>
                <button class="role-action-button" data-bb>下载 .bbmodel</button>
              </div>
            </div>
          </div>
        </section>
        <section class="ysm-card ysm-agent">
          <h2>交给建模 Agent 精修</h2>
          <ol>
            <li>准备三视图后，导出含分视图、头部特写、色板和标尺的任务包。</li>
            <li>解压后，用支持看图与运行 Python 的 Codex 或 Claude Code 打开目录，粘贴建模提示词。逐次确认白模、上色和动作效果图。</li>
            <li>在上方「导入模型包」选择 <code>delivery/resident.zip</code>，试动作后确认入屋。</li>
          </ol>
          <details>
            <summary>建模提示词</summary>
            <textarea readonly data-instructions rows="6" aria-label="建模提示词"></textarea>
          </details>
          <div class="ysm-row">
            <button class="role-action-button is-primary" data-handoff disabled>导出 Agent 任务包</button>
            <button class="role-action-button" data-copy-task>复制建模提示词</button>
          </div>
        </section>
        <details class="ysm-card" data-quick hidden>
          <summary>本地快速粗模</summary>
          <p>按三视图轮廓估算体块与配色，适合看比例和试动作。细发束、衣摆和配饰需要另外精修。</p>
          <div class="ysm-row">
            <label>头部占总高 <input type="number" min="15" max="50" step="1" data-head placeholder="自动"> %</label>
            <button class="role-action-button" data-rough>生成粗模预览</button>
          </div>
        </details>
      </fieldset>
      <p role="status" aria-live="polite" data-status></p>
    </div>`;

  function readFile(file, limit) {
    if (!file.size || file.size > limit * 1024 * 1024) throw Error("请选择 " + limit + " MiB 以内的文件。");
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(Error("文件读取失败，请重新选择。"));
      reader.onload = () => resolve(reader.result);
      reader.readAsDataURL(file);
    });
  }
  function modelId() {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
  }

  function open(dialog, api) {
    const root = document.createElement("main");
    root.className = "role-hub ysm-studio";
    root.innerHTML = layout;
    dialog.replaceChildren(root);
    const get = key => root.querySelector("[data-" + key + "]");
    const { room, current } = api;
    const actor = room.actor?.value;
    let source = "", sheet = "", preview, model, catalogLoaded = false;
    const say = (text, error = false) => {
      get("status").textContent = text;
      get("status").classList.toggle("is-error", error);
    };
    async function run(progress, task) {
      if (!current() || get("form").disabled) return;
      get("form").disabled = true;
      say(progress);
      try {
        const message = await task();
        if (current() && message !== undefined) say(message);
      } catch (error) {
        if (current()) say(error.details?.hint || error.message || "操作失败，请重试。", true);
      } finally {
        if (current()) get("form").disabled = false;
      }
    }
    function button(key, progress, task) {
      get(key).addEventListener("click", () => run(progress, task));
    }
    function upload(key, task) {
      const input = get(key);
      input.addEventListener("change", () => {
        const file = input.files[0];
        input.value = "";
        if (file) return run("正在读取文件…", () => task(file));
      });
    }
    function copy(key) {
      const field = get(key);
      return async () => {
        if (await copyTextSafe(field.value, dialog)) return "提示词已复制。";
        field.closest("details").open = true;
        field.focus();
        field.select();
        return "已选中提示词，请手动复制。";
      };
    }
    function download(data, filename) {
      if (!window.AstrBotPluginPage?.download) throw Error("请在 AstrBot 管理面板中下载。");
      return api.process({ action: "download", data, filename }).then(() => "已请求下载 " + filename);
    }
    get("back").addEventListener("click", api.back);
    get("close").addEventListener("click", api.close);
    get("instructions").value = agentPrompt;
    function updatePrompt() { get("prompt").value = imagePrompt(get("appearance").value); }
    updatePrompt();
    get("appearance").addEventListener("input", updatePrompt);
    button("copy-image", "", copy("prompt"));
    button("copy-task", "", copy("instructions"));
    function clearPreview() {
      preview?.dispose();
      preview = model = null;
      get("stage").replaceChildren();
      get("preview").hidden = true;
      get("save").disabled = true;
    }
    function useSheet(url) {
      if (!current()) return;
      if (!/^data:image\/(png|jpeg|webp);base64,/.test(url)) throw Error("请选择 PNG、JPEG 或 WebP 图片。");
      clearPreview();
      sheet = url;
      get("sheet-image").src = url;
      get("reference").hidden = get("quick").hidden = false;
      get("handoff").disabled = false;
      get("direction").value = "left";
      get("head").value = "";
      get("reference").scrollIntoView({ block: "nearest" });
      return "请核对正面、侧面、背面的顺序与朝向。";
    }
    upload("sheet", async file => useSheet(await readFile(file, 12)));
    button("download-sheet", "正在准备三视图…", () => {
      const ext = sheet.slice(11, sheet.indexOf(";"));
      return download(sheet.split(",")[1], "three-view." + ext);
    });
    function reference() {
      return { data_url: sheet, face_right: get("direction").value === "right" };
    }
    button("handoff", "正在测量三视图并打包…", async () => {
      if (!window.AstrBotPluginPage?.download) throw Error("请在 AstrBot 管理面板中导出任务包。");
      await api.build({ action: "handoff", ...reference() });
      return "解压 YSM-agent-task.zip，用编程 Agent 打开该目录并粘贴建模提示词。";
    });

    function showSource(url) {
      if (!current()) return;
      if (!/^data:image\/(png|jpeg|webp);base64,/.test(url)) throw Error("请使用 PNG、JPEG 或 WebP 角色图。");
      source = url;
      get("source").src = url;
      get("source").hidden = false;
      return "";
    }
    upload("input", async file => {
      get("gallery").value = "";
      return showSource(await readFile(file, 10));
    });
    get("gallery").addEventListener("change", () => {
      const asset_id = get("gallery").value;
      source = "";
      get("source").hidden = true;
      if (asset_id) return run("正在读取参考图…", async () =>
        showSource(await api.process({ action: "reference", asset_id })));
    });
    function option(select, value, label) {
      const item = document.createElement("option");
      item.value = value;
      item.textContent = label;
      select.append(item);
    }
    function syncPending() {
      const pending = Boolean(room.ysmRequest);
      for (const key of ["input", "gallery", "appearance", "model"]) get(key).disabled = pending;
      get("generate").textContent = pending ? "检查同一任务" : "生成三视图";
      get("reset").hidden = !pending;
    }
    async function toggleGenerator() {
      const panel = get("generator");
      panel.hidden = !panel.hidden;
      get("generate-panel").setAttribute("aria-expanded", String(!panel.hidden));
      if (panel.hidden || catalogLoaded) return "";
      const [refs, catalog] = await Promise.allSettled([
        api.process({ action: "references" }), api.process({ action: "image-models" })
      ]);
      if (!current()) return;
      const gallery = get("gallery");
      gallery.replaceChildren();
      const items = refs.value || [];
      option(gallery, "", items.length ? "选择小屋参考图" : "暂无小屋参考图");
      for (const ref of items) option(gallery, ref.asset_id, ref.label);
      const select = get("model");
      select.replaceChildren();
      const models = catalog.value?.models || [];
      for (const model of models) option(select, model.id, model.name || model.id);
      if (!models.length) option(select, "", "暂无改图模型");
      catalogLoaded = models.length > 0 && refs.status === "fulfilled";
      const pending = room.ysmRequest;
      if (pending) {
        showSource(pending.images[0].data_url);
        select.value = pending.model_id;
        get("prompt").value = pending.prompt;
      }
      syncPending();
      if (pending) return "可以继续查询上次生成的三视图。";
      if (!models.length) return "可复制提示词到绘图工具，生成后直接上传三视图。";
      return "";
    }
    button("generate-panel", "正在读取参考图库和改图模型…", toggleGenerator);
    button("reset", "", () => {
      room.ysmRequest = null;
      syncPending();
      updatePrompt();
      return "已结束查询。原任务可能仍在生成，请先核对生图记录。";
    });
    button("generate", "正在等待三视图…", async () => {
      if (!room.ysmRequest) {
        if (!source) throw Error("请先上传或选择角色参考图。");
        if (!get("model").value) throw Error("请先配置改图模型，或复制提示词到绘图工具。");
        room.ysmRequest = {
          request_id: "ysm-" + modelId(), model_id: get("model").value, prompt: get("prompt").value,
          images: [{ role: "edit_source", data_url: source }]
        };
      }
      const request = room.ysmRequest;
      syncPending();
      let result;
      try {
        result = await api.process({ action: "image-generate", request });
      } catch (error) {
        if (current() && error.confirmed) { room.ysmRequest = null; syncPending(); }
        throw error;
      }
      if (!current() || request !== room.ysmRequest) return;
      if (result.status === "pending" || result.status === "unknown") return result.error || "请稍后检查同一任务。";
      room.ysmRequest = null;
      syncPending();
      if (result.status !== "succeeded") throw Error(result.error || "三视图生成失败。");
      return useSheet(result.data_url);
    });

    function pose(name) {
      preview?.setAction(name);
      for (const btn of root.querySelectorAll("[data-pose]")) btn.setAttribute("aria-pressed", String(btn.dataset.pose === name));
    }
    for (const btn of root.querySelectorAll("[data-pose]")) btn.addEventListener("click", () => pose(btn.dataset.pose));
    async function inspect(result, title) {
      if (!current()) return;
      clearPreview();
      model = result;
      const { bones } = result.module.geometry;
      const cubes = bones.reduce((n, bone) => n + (bone.cubes?.length || 0), 0);
      get("preview-title").textContent = title;
      get("stats").textContent = bones.length + " 根骨骼 · " + cubes + " 个体块" +
        (result.head_percent ? " · 头部 " + result.head_percent + "%" : "");
      get("title").value = result.name;
      get("exports").hidden = !result.zip;
      get("preview").hidden = false;
      get("preview").scrollIntoView({ block: "start" });
      if (api.lite) {
        get("preview-info").textContent = "请切换到完整小屋后再预览和入屋。";
        get("stage").hidden = get("actions").hidden = true;
        return "轻量模式已完成模型校验。";
      }
      await loadRoomEngine();
      if (!current() || model !== result) return;
      const canvas = document.createElement("canvas");
      canvas.setAttribute("aria-label", "YSM 角色旋转预览");
      get("stage").append(canvas);
      say("正在加载贴图…");
      preview = window.PrivateCompanionHomeRoom3D.previewYsm(canvas, result.module, ok => {
        if (!current() || model !== result) return;
        get("save").disabled = !ok || room.temporary;
        say(ok ? "" : "贴图加载失败，请重新导出静态 PNG 贴图。", !ok);
      });
      pose("idle");
    }
    upload("pack", async file => {
      clearPreview();
      const header = await file.slice(0, 4096).text();
      if (/^\uFEFF?YSGP/.test(header)) {
        const name = header.match(/^<name>\s*([^\r\n]{1,80})/m)?.[1] || file.name;
        throw Error("「" + name + "」是 YSGP 发布版 .ysm。请向作者获取含 ysm.json、模型、贴图和动作的源 ZIP，或用三视图重新建模。");
      }
      const data = await readFile(file, 32);
      if (!current()) return;
      say("正在校验模型、骨骼、贴图和动作…");
      const result = await api.build({ action: "import", zip: data.split(",")[1] });
      if (current()) return inspect({ ...result, name: file.name.replace(/\.(zip|ysm)$/i, "").slice(0, 60) }, "模型试住预览");
    });
    function invalidateRough() {
      if (model?.zip) clearPreview();
    }
    get("head").addEventListener("input", invalidateRough);
    get("direction").addEventListener("change", invalidateRough);
    button("rough", "正在生成本地粗模…", async () => {
      if (!get("head").checkValidity()) throw Error("头部占比请用 15 到 50 之间的整数，留空可自动估算。");
      const head_percent = Number(get("head").value) || null;
      const result = await api.build({ action: "preview", head_percent, ...reference() });
      if (current()) return inspect({ ...result, name: "小屋粗模" }, "本地粗模预览");
    });
    button("zip", "正在准备下载…", () => download(model.zip, "cottage.zip"));
    button("bb", "正在准备下载…", () => download(model.bbmodel, "cottage.bbmodel"));
    button("save", "正在保存角色…", () => api.save({
      id: modelId(), name: get("title").value.trim() || model.name, module: model.module
    }));
    if (actor?.ysm) {
      get("current").hidden = false;
      get("name").textContent = (actor.enabled ? "正在使用 · " : "已保存 · ") + actor.name;
      get("restore").hidden = !actor.enabled;
      button("review", "正在加载已存模型…", () => inspect({ module: actor.ysm, name: actor.name }, "已存模型"));
      button("restore", "正在切回原角色…", () => api.save(null));
    }
    if (room.temporary) say("请先登录管理面板并选择小屋角色，才能导出或导入模型。", true);
    else if (room.ysmRequest) void run("正在恢复上次任务…", toggleGenerator);
    return clearPreview;
  }
  return { open };
})();
