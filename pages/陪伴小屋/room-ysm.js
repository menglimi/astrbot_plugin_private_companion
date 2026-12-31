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
    <header class="ysm-top">
      <div class="ysm-brand"><i data-lucide="box"></i><h1>YSM 角色</h1><span data-ysm-role></span></div>
      <button type="button" data-ysm-close class="ysm-icon" aria-label="关闭工作台" title="关闭工作台"><i data-lucide="x"></i></button>
    </header>
    <div class="ysm-alert" data-ysm-alert hidden><p data-ysm-problem></p><button type="button" data-ysm-retry>重新读取</button></div>
    <fieldset class="ysm-form" data-ysm-form>
      <nav aria-label="角色制作流程">
        <button data-ysm-route="home"><i data-lucide="user-round"></i>当前角色</button>
        <button data-ysm-route="sheet"><i data-lucide="images"></i>准备三视图</button>
        <button data-ysm-route="agent"><i data-lucide="package-open"></i>交给 Agent</button>
        <button data-ysm-route="import"><i data-lucide="box"></i>导入试住</button>
      </nav>
      <div class="ysm-body" data-ysm-body>
        <section class="ysm-grid" data-ysm-sheet-panel hidden>
          <div class="ysm-art">
            <label class="ysm-drop" data-ysm-drop-sheet>
              <i data-lucide="image-up"></i>
              <strong>上传三视图</strong>
              <span>选择图片或拖到这里</span>
              <small>PNG、JPEG 或 WebP · 12 MiB 以内</small>
              <input type="file" data-ysm-sheet accept="image/png,image/jpeg,image/webp" aria-label="上传三视图">
            </label>
            <figure data-ysm-sheet-figure hidden>
              <img data-ysm-sheet-image alt="所选三视图">
              <figcaption class="ysm-row">
                <label class="ysm-btn">更换图片<input type="file" data-ysm-replace-sheet accept="image/png,image/jpeg,image/webp"></label>
                <button data-ysm-download-sheet><i data-lucide="download"></i>下载三视图</button>
              </figcaption>
            </figure>
          </div>
          <div class="ysm-stack">
            <div data-ysm-sheet-intro>
              <h2>准备一张角色三视图</h2>
              <p>正面、侧面、背面从左到右横排在一张图上。用纯色背景，角色等高、头脚完整，视图之间留出空隙。</p>
            </div>
            <div class="ysm-stack" data-ysm-sheet-check hidden>
              <h2>核对三视图</h2>
              <p>从左到右应为正面、侧面、背面。检查发型、服装和配饰在三个视角下是否一致。</p>
              <label>中间的角色面向
                <select data-ysm-direction><option value="left">画面左侧</option><option value="right">画面右侧</option></select>
              </label>
              <button class="primary" data-ysm-go="agent">下一步，交给 Agent<i data-lucide="arrow-right"></i></button>
              <details class="ysm-note">
                <summary>先用本地粗模试动作</summary>
                <p>按轮廓估算比例和配色。发束、饰品和裙摆细节需要 Agent 精修。</p>
                <label>头部占总高（%）<input type="number" min="15" max="50" step="1" data-ysm-head placeholder="自动估计，可填 15 至 50"></label>
                <button data-ysm-rough>生成本地粗模</button>
              </details>
            </div>
            <div class="ysm-note">
              <h3 data-ysm-generator-title>只有一张角色图？</h3>
              <p>用陪伴插件的改图模型，把小屋参考图或本地图片生成三视图。</p>
              <button data-ysm-go="generate"><i data-lucide="sparkles"></i><span data-ysm-generator-link>从角色图生成</span></button>
            </div>
            <button class="link" data-ysm-go="import">已有模型包，直接导入<i data-lucide="arrow-right"></i></button>
          </div>
        </section>
        <section class="ysm-grid" data-ysm-generator hidden>
          <div class="ysm-art">
            <label class="ysm-drop" data-ysm-drop-source>
              <i data-lucide="image-plus"></i><strong>上传角色图</strong>
              <span>或在参考图库中选择图片</span>
              <small>PNG、JPEG 或 WebP · 10 MiB 以内</small>
              <input type="file" data-ysm-input accept="image/png,image/jpeg,image/webp" aria-label="上传角色图">
            </label>
            <figure data-ysm-source-figure hidden>
              <img data-ysm-source alt="用于生成三视图的参考图">
              <figcaption><label class="ysm-btn">更换角色图<input type="file" data-ysm-replace-source accept="image/png,image/jpeg,image/webp"></label></figcaption>
            </figure>
          </div>
          <div class="ysm-stack">
            <h2>从角色图生成</h2>
            <label>小屋参考图库<select data-ysm-gallery><option value="">选择参考图</option></select></label>
            <label>改图模型<select data-ysm-model></select></label>
            <label>补充外观描述（可选）<textarea data-ysm-appearance rows="2" placeholder="例如，右侧金色星簪，发尾亮蓝，背后两条飘带"></textarea></label>
            <details><summary>查看三视图提示词</summary><textarea readonly data-ysm-prompt rows="5" aria-label="三视图提示词"></textarea></details>
            <p data-ysm-image-info></p>
            <div class="ysm-row">
              <button class="primary" data-ysm-generate>生成三视图</button>
              <button data-ysm-reset hidden>结束查询</button>
              <button data-ysm-copy-image><i data-lucide="copy"></i>复制提示词</button>
            </div>
            <button class="link" data-ysm-go="sheet">返回三视图</button>
          </div>
        </section>
        <section class="ysm-grid" data-ysm-agent hidden>
          <div class="ysm-art">
            <figure data-ysm-agent-figure hidden>
              <img data-ysm-agent-image alt="交给 Agent 的三视图">
              <figcaption><button data-ysm-go="sheet">核对图片和朝向</button></figcaption>
            </figure>
            <div class="ysm-empty" data-ysm-need-sheet>
              <i data-lucide="images"></i>
              <strong>先准备三视图</strong>
              <p>小屋会将图片、分视图、标尺、色板和建模要求打包。</p>
              <button class="primary" data-ysm-go="sheet">上传或生成三视图</button>
            </div>
          </div>
          <div class="ysm-stack">
            <h2>用 Codex 或其他 Agent 建模</h2>
            <ol class="ysm-steps">
              <li><h3>下载并解压任务包</h3>
                <p>在 Codex 中打开解压后的文件夹，确认能看到 TASK.md。也可使用支持看图、运行 Python 的 Claude Code。</p>
                <button class="primary" data-ysm-handoff><i data-lucide="download"></i><span data-ysm-export-label>下载任务包</span></button>
              </li>
              <li><h3>粘贴建模提示词</h3>
                <p>把提示词发到该目录的新对话里。依次看白模、上色和动作效果图，每一步满意后回复「继续」。</p>
                <details><summary>查看建模提示词</summary><textarea readonly data-ysm-instructions rows="5" aria-label="建模提示词"></textarea></details>
                <button data-ysm-copy-task><i data-lucide="copy"></i>复制建模提示词</button>
              </li>
              <li><h3>取回模型包</h3>
                <p>取回 <code>delivery/resident.zip</code>，保留原 ZIP 便于以后换回。</p>
                <button data-ysm-go="import">去导入试住<i data-lucide="arrow-right"></i></button>
              </li>
            </ol>
          </div>
        </section>
        <section class="ysm-grid" data-ysm-import-panel hidden>
          <div class="ysm-art">
            <label class="ysm-drop" data-ysm-drop-pack>
              <i data-lucide="file-archive"></i><strong>导入 YSM 模型包</strong>
              <span>选择 ZIP 或拖到这里</span>
              <small>普通 ZIP · 32 MiB 以内</small>
              <input type="file" data-ysm-pack accept=".zip,.ysm,.bbmodel,application/zip" aria-label="选择模型包">
            </label>
          </div>
          <div class="ysm-stack">
            <h2>先试住，再入屋</h2>
            <p>选择 <code>delivery/resident.zip</code>，可直接拖入。校验后可旋转预览、试动作、改名。确认入屋时才会保存。</p>
            <div class="ysm-note">
              <h3>应该选哪个文件？</h3>
              <p>模型 ZIP 里应有一份 <code>ysm.json</code>、模型、贴图和动作。任务包里的 <code>TASK.md</code> 用于交给 Agent 建模。</p>
              <p>拿到 YSGP 发布版 <code>.ysm</code> 时，请向作者索取源 ZIP。<code>.bbmodel</code> 可在 Blockbench 中编辑。</p>
            </div>
            <button class="link" data-ysm-go="sheet">还没有模型，从三视图开始<i data-lucide="arrow-right"></i></button>
          </div>
        </section>
        <section class="ysm-grid" data-ysm-preview hidden>
          <div class="ysm-view">
            <div class="ysm-art ysm-stage" data-ysm-stage>
              <div data-ysm-canvas></div>
              <div class="ysm-empty" data-ysm-loading><p data-ysm-preview-info></p>
                <button data-ysm-enable hidden>开启 3D 小屋</button>
                <button data-ysm-reload hidden>重试加载</button>
              </div>
              <div class="ysm-camera" data-ysm-camera hidden aria-label="切换视角">
                <button data-ysm-view="front">正面</button><button data-ysm-view="side">侧面</button>
                <button data-ysm-view="back">背面</button>
                <button data-ysm-view="reset" title="重置视角和缩放" aria-label="重置视角和缩放"><i data-lucide="rotate-ccw"></i></button>
              </div>
            </div>
            <div data-ysm-actions class="ysm-actions" role="group" aria-label="试动作">
              <button data-ysm-pose="idle" aria-pressed="true">站立</button>
              <button data-ysm-pose="walk" aria-pressed="false">走路</button>
              <button data-ysm-pose="sit" aria-pressed="false">坐下</button>
              <button data-ysm-pose="wave" aria-pressed="false">挥手</button>
            </div>
          </div>
          <div class="ysm-stack">
            <div>
              <span class="ysm-state" data-ysm-state></span>
              <h2 data-ysm-name></h2><p data-ysm-stats></p>
            </div>
            <div data-ysm-current class="ysm-stack">
              <p>拖动旋转，滚轮或双指缩放。回到小屋后，长按角色可以抱起，拖到空地松手放下。</p>
              <div class="ysm-row">
                <button data-ysm-toggle></button><button data-ysm-rename>修改名称</button>
              </div>
              <div class="ysm-note">
                <h3>更换模型</h3>
                <p>可以直接导入新模型，也可以从角色图片制作三视图，交给 Agent 建模。</p>
                <div class="ysm-row">
                  <button data-ysm-go="import" class="primary">导入试住</button>
                  <button data-ysm-go="sheet">准备三视图</button>
                </div>
              </div>
            </div>
            <div data-ysm-editor class="ysm-stack" hidden>
              <label>小屋显示名<input data-ysm-title maxlength="60" type="text" autocomplete="off"></label>
              <p data-ysm-replace-tip></p>
              <p data-ysm-trial-tip>拖动旋转，滚轮或双指缩放。试试坐下和挥手，看看裙摆、头发和手臂会不会穿模。</p>
              <div class="ysm-row">
                <button class="primary" data-ysm-save disabled>确认入屋</button>
                <button data-ysm-cancel>取消</button>
              </div>
              <div class="ysm-note" data-ysm-exports hidden>
                <h3>本地粗模</h3>
                <p>按轮廓估算比例和配色。需要发丝、饰品等细节，可继续交给 Agent 精修。</p>
                <div class="ysm-row">
                  <button data-ysm-zip>下载 ZIP</button><button data-ysm-bb>下载 .bbmodel</button>
                  <button data-ysm-go="agent" class="link">交给 Agent</button>
                </div>
              </div>
              <label class="ysm-btn" data-ysm-replace-pack>更换模型包<input type="file" data-ysm-other-pack accept=".zip,.ysm,.bbmodel,application/zip"></label>
            </div>
          </div>
        </section>
      </div>
    </fieldset>
    <div class="ysm-feedback" role="status" aria-live="polite" data-ysm-status hidden></div>`;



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

  async function imageUrl(url, limit) {
    if (typeof url !== "string" || !/^data:image\/(png|jpeg|webp);base64,/.test(url)) {
      throw Error("请使用 PNG、JPEG 或 WebP 图片。");
    }
    const length = url.length - url.indexOf(",") - 1;
    if (length > Math.ceil(limit * 1024 * 1024 / 3) * 4) throw Error("图片大小需在 " + limit + " MiB 以内。");
    const image = new Image();
    image.src = url;
    try {
      await image.decode();
    } catch {
      throw Error("无法显示这张图片，请重新导出为 PNG、JPEG 或 WebP。");
    }
    return url;
  }

  function open(dialog, api) {
    dialog.innerHTML = layout;
    const get = key => dialog.querySelector("[data-ysm-" + key + "]");
    const all = key => dialog.querySelectorAll("[data-ysm-" + key + "]");
    const {room, current} = api;
    const draft = room.draft;
    const actor = room.actor?.value?.ysm ? room.actor.value : null;
    const panels = {home:"preview", sheet:"sheet-panel", generate:"generator", agent:"agent", import:"import-panel"};
    let page, preview, candidate, previewReady = false, previewEpoch = 0;
    let catalogLoaded = false, busy = false, awaitingGenerate = false, statusToken = 0;
    const KEEP_STATUS = Symbol("keep-status");
    const status = get("status");
    const form = get("form");

    function say(text = "", error = false) {
      statusToken++;
      status.textContent = text;
      status.hidden = !text;
      status.classList.toggle("is-error", error);
    }
    async function run(progress, task) {
      if (!current() || busy) return;
      busy = true;
      form.disabled = true;
      form.setAttribute("aria-busy", "true");
      say(progress);
      try {
        const result = await task();
        if (current() && result !== KEEP_STATUS) say(result);
      } catch (error) {
        if (current()) say(error.details?.hint || error.message || "操作失败，请重试。", true);
      } finally {
        busy = false;
        form.disabled = Boolean(room.error);
        form.removeAttribute("aria-busy");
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
        if (file) run("正在读取文件…", () => task(file));
      });
    }
    function copy(key, message) {
      const field = get(key);
      return async () => {
        if (await copyTextSafe(field.value, dialog)) return message;
        field.closest("details").open = true;
        requestAnimationFrame(() => {
          if (!current()) return;
          field.focus();
          field.select();
        });
        return "已选中提示词，请手动复制。";
      };
    }
    function requireDownload() {
      if (!window.AstrBotPluginPage?.download) throw Error("请在 AstrBot 管理面板打开小屋后下载。");
    }
    async function download(data, filename) {
      requireDownload();
      await api.process({action:"download", data, filename});
      return "已请求下载 " + filename;
    }
    function disposePreview() {
      previewEpoch++;
      preview?.dispose();
      preview = null;
      previewReady = false;
      get("canvas").replaceChildren();
      get("camera").hidden = true;
      get("save").disabled = page === "import";
      get("actions").hidden = true;
    }
    function enter(route) {
      disposePreview();
      page = route;
      say();
      const panel = route === "import" && candidate ? "preview" : panels[route];
      for (const name of Object.values(panels)) get(name).hidden = name !== panel;
      for (const item of all("route")) {
        if (item.dataset.ysmRoute === (route === "generate" ? "sheet" : route)) item.setAttribute("aria-current", "page");
        else item.removeAttribute("aria-current");
      }
      get("body").scrollTop = 0;
      dialog.scrollTop = 0;
      if (route === "generate") {
        syncPending();
        if (!catalogLoaded) return loadCatalog();
      }
      if (panel === "preview") return inspect(route === "home" ? null : candidate);
      if (route === "sheet" || route === "agent") updateSheet();
    }

    function updateSheet() {
      const hasSheet = Boolean(draft.sheet);
      get("drop-sheet").hidden = get("sheet-intro").hidden = hasSheet;
      get("sheet-figure").hidden = get("sheet-check").hidden = !hasSheet;
      get("agent-figure").hidden = !hasSheet;
      get("need-sheet").hidden = hasSheet;
      get("handoff").disabled = !hasSheet;
      get("direction").value = draft.direction || "left";
      get("head").value = draft.head || "";
      get("export-label").textContent = draft.exported ? "重新下载任务包" : "下载任务包";
      get("generator-title").textContent = hasSheet ? "想调整造型？" : "只有一张角色图？";
      get("generator-link").textContent = draft.request ? "查看生成任务" : "从角色图生成";
      if (hasSheet) {
        get("sheet-image").src = draft.sheet;
        get("agent-image").src = draft.sheet;
      }
    }
    async function useSheet(url) {
      const sheet = await imageUrl(url, 12);
      if (!current()) return;
      draft.sheet = sheet;
      draft.direction = "left";
      draft.head = "";
      draft.exported = false;
      if (candidate?.zip) candidate = null;
      enter("sheet");
    }
    async function readSheet(file) {
      return useSheet(await readFile(file, 12));
    }
    function reference() {
      return {data_url:draft.sheet, face_right:draft.direction === "right"};
    }
    for (const key of ["sheet", "replace-sheet"]) upload(key, readSheet);
    get("direction").addEventListener("change", () => {
      draft.direction = get("direction").value;
      draft.exported = false;
      if (candidate?.zip) candidate = null;
    });
    get("head").addEventListener("input", () => {
      draft.head = get("head").value;
      if (candidate?.zip) candidate = null;
    });
    button("download-sheet", "正在准备三视图…", () => {
      const ext = draft.sheet.slice(11, draft.sheet.indexOf(";"));
      return download(draft.sheet.split(",")[1], "three-view." + ext);
    });
    button("handoff", "正在测量三视图并整理任务包…", async () => {
      requireDownload();
      await api.build({action:"handoff", ...reference()});
      if (!current()) return;
      draft.exported = true;
      updateSheet();
      return "请解压 YSM-agent-task.zip，用 Codex 打开解压目录，再粘贴建模提示词。";
    });
    button("rough", "正在生成本地粗模…", async () => {
      const percent = draft.head ? Number(draft.head) : null;
      if (percent !== null && (!Number.isInteger(percent) || percent < 15 || percent > 50)) {
        throw Error("头部占比请填 15 到 50 的整数，留空自动估计。");
      }
      const result = await api.build({action:"preview", head_percent:percent, ...reference()});
      if (!current()) return;
      candidate = {...result, name:api.role + " · 粗模"};
      return enter("import");
    });
    get("instructions").value = agentPrompt;
    button("copy-task", "", copy("instructions", "已复制，请将提示词粘贴到打开任务目录的 Agent 中。"));
    button("copy-image", "", copy("prompt", "已复制，可与角色图一起交给绘图工具。"));

    function updatePrompt() {
      draft.appearance = get("appearance").value;
      get("prompt").value = draft.request?.prompt || imagePrompt(draft.appearance);
    }
    function showSource(url) {
      draft.source = url;
      get("source-figure").hidden = !url;
      get("drop-source").hidden = Boolean(url);
      if (url) get("source").src = url;
      else get("source").removeAttribute("src");
      syncPending();
    }
    async function readSource(file) {
      if (draft.request) throw Error("请先查询当前任务，或结束查询后再换图。");
      const url = await imageUrl(await readFile(file, 10), 10);
      if (!current()) return;
      draft.assetId = "";
      get("gallery").value = "";
      showSource(url);
    }
    for (const key of ["input", "replace-source"]) upload(key, readSource);
    get("appearance").value = draft.appearance || "";
    updatePrompt();
    get("appearance").addEventListener("input", updatePrompt);
    get("gallery").addEventListener("change", () => run("正在加载角色参考图…", async () => {
      const asset_id = get("gallery").value;
      showSource("");
      draft.assetId = "";
      if (!asset_id) return;
      const url = await imageUrl(await api.process({action:"reference", asset_id}), 10);
      if (!current()) return;
      showSource(url);
      draft.assetId = asset_id;
    }));
    get("model").addEventListener("change", () => {
      draft.modelId = get("model").value;
      syncPending();
    });
    function syncPending() {
      const pending = Boolean(draft.request);
      const available = Boolean(get("model").value);
      for (const key of ["input","replace-source","gallery","appearance","model"]) get(key).disabled = pending;
      get("generate").textContent = pending ? "查询生成结果" : "生成三视图";
      get("generate").disabled = !pending && (!available || !draft.source);
      get("reset").hidden = !pending;
      if (pending) get("image-info").textContent = "查询会沿用同一任务。关闭工作台后可在本页面继续查询。";
      else if (!available) get("image-info").textContent = "暂无可用改图模型。可复制提示词到绘图工具，生成后返回上传三视图。";
      else get("image-info").textContent = "生成时会把角色图和提示词发送给所选模型。使用在线模型可能产生费用。";
    }
    function option(select, value, label) {
      const item = document.createElement("option");
      item.value = value;
      item.textContent = label;
      select.append(item);
    }
    async function loadCatalog() {
      say("正在读取参考图库和改图模型…");
      const catalogToken = statusToken;
      const [refs, catalog] = await Promise.allSettled([
        api.process({action:"references"}), api.process({action:"image-models"})
      ]);
      if (!current()) return;
      if (page !== "generate") return KEEP_STATUS;
      const gallery = get("gallery");
      const items = refs.value || [];
      gallery.replaceChildren();
      option(gallery, "", items.length ? "选择小屋参考图" : "暂无小屋参考图");
      for (const ref of items) option(gallery, ref.asset_id, ref.label);
      if (draft.assetId) gallery.value = draft.assetId;
      const select = get("model");
      select.replaceChildren();
      const models = Array.isArray(catalog.value?.models) ? catalog.value.models.filter(item => item?.id) : [];
      for (const model of models) option(select, model.id, model.name || model.id);
      if (!models.length) option(select, "", "暂无改图模型");
      if (draft.request && !models.some(m => m.id === draft.modelId)) {
        option(select, draft.modelId, "上次使用的改图模型");
      }
      if (draft.request || models.some(m => m.id === draft.modelId)) select.value = draft.modelId;
      catalogLoaded = models.length > 0 && refs.status === "fulfilled";
      showSource(draft.source || "");
      if (statusToken !== catalogToken) return KEEP_STATUS;
      if (catalog.status === "rejected") return "改图模型读取失败，仍可复制提示词到绘图工具使用。";
      if (refs.status === "rejected") return "图库暂时无法读取，可上传本地角色图。";
    }
    function syncDraft(outcome) {
      if (!current()) return;
      if (outcome?.succeeded && candidate?.zip) candidate = null;
      if (outcome?.succeeded && page === "generate") {
        syncPending();
        enter("sheet");
        say("三视图已生成，请核对方向和细节。");
        return;
      }
      syncPending();
      updateSheet();
      if (!awaitingGenerate && page === "generate" && outcome?.error) {
        say(outcome.error, true);
      }
    }
    draft.sync = syncDraft;
    button("reset", "", async () => {
      draft.request = null;
      draft.inFlight = null;
      catalogLoaded = false;
      updatePrompt();
      await loadCatalog();
      return "原任务可能仍在生成，重新提交前请核对生图记录。";
    });
    button("generate", "正在生成三视图，可关闭工作台后回来查询…", async () => {
      if (!draft.request) {
        if (!draft.source || !get("model").value) throw Error("请先选择角色图和改图模型。");
        draft.modelId = get("model").value;
        draft.request = {
          request_id:"ysm-" + modelId(), model_id:draft.modelId, prompt:get("prompt").value,
          images:[{role:"edit_source", data_url:draft.source}]
        };
      }
      const request = draft.request;
      syncPending();
      if (!draft.inFlight) {
        let activeRequest = true;
        let clearedSelf = false;
        const pending = (async () => {
          try {
            const result = await api.process({action:"image-generate", request});
            if (request !== draft.request) {
              activeRequest = false;
              return {stale:true};
            }
            const status = result && typeof result === "object" ? result.status : "";
            if (status === "pending" || status === "unknown") {
              return {pending:true, message:result.error || "请稍后查询同一任务。"};
            }
            if (status === "succeeded") {
              try {
                const sheet = await imageUrl(result.data_url, 12);
                if (request !== draft.request) {
                  activeRequest = false;
                  return {stale:true};
                }
                draft.sheet = sheet;
                draft.direction = "left";
                draft.head = "";
                draft.exported = false;
                draft.request = null;
                clearedSelf = true;
                return {succeeded:true};
              } catch (error) {
                activeRequest = request === draft.request;
                if (activeRequest) {
                  draft.request = null;
                  clearedSelf = true;
                }
                throw error;
              }
            }
            activeRequest = request === draft.request;
            if (activeRequest) {
              draft.request = null;
              clearedSelf = true;
            }
            throw Error((result && typeof result === "object" && result.error) || "生成失败，请检查改图模型。");
          } catch (error) {
            if (!clearedSelf && request !== draft.request) activeRequest = false;
            if (request === draft.request && error?.confirmed) {
              draft.request = null;
              clearedSelf = true;
            }
            throw error;
          } finally {
            if (draft.inFlight === pending) draft.inFlight = null;
          }
        })();
        draft.inFlight = pending;
        pending.then(
          outcome => {
            if (!outcome?.stale) draft.sync?.(outcome);
          },
          error => {
            if (activeRequest) {
              draft.sync?.({error:error?.details?.hint || error?.message || "生成失败，请检查改图模型。"});
            }
          }
        );
      }
      const operation = draft.inFlight;
      awaitingGenerate = true;
      let outcome;
      try {
        outcome = await operation;
      } finally {
        awaitingGenerate = false;
      }
      if (!current() || outcome?.stale) return;
      if (outcome?.pending) {
        syncPending();
        return outcome.message;
      }
      if (outcome?.succeeded) {
        if (candidate?.zip) candidate = null;
        if (page !== "sheet") enter("sheet");
        else { syncPending(); updateSheet(); }
        return "三视图已生成，请核对方向和细节。";
      }
    });

    function setEditing(editing) {
      const importing = page === "import";
      get("current").hidden = editing;
      get("editor").hidden = !editing;
      get("trial-tip").hidden = !importing;
      get("replace-pack").hidden = !importing;
      get("exports").hidden = !importing || !candidate?.zip;
      get("save").textContent = importing ? "确认入屋" : "保存名称";
      get("save").disabled = importing && !previewReady;
      let tip = "修改小屋里的显示名，模型文件会保留原名。";
      if (importing) {
        tip = actor ? "确认后将替换「" + actor.name + "」。请保留旧模型 ZIP，方便以后换回。"
          : "确认后，角色就会出现在当前小屋。";
      }
      get("replace-tip").textContent = tip;
    }

    function setPose(action) {
      preview?.setAction(action);
      for (const button of all("pose")) {
        button.setAttribute("aria-pressed", String(button.dataset.ysmPose === action));
      }
    }
    for (const item of all("pose")) item.addEventListener("click", () => setPose(item.dataset.ysmPose));
    for (const item of all("view")) item.addEventListener("click", () => preview?.setView(item.dataset.ysmView));

    async function loadPreview() {
      disposePreview();
      const epoch = previewEpoch;
      const valid = () => current() && epoch === previewEpoch;
      const model = page === "import" ? candidate.module : actor.ysm;
      const info = get("preview-info");
      get("loading").hidden = false;
      get("reload").hidden = true;
      get("enable").hidden = !api.lite;
      get("toggle").disabled = !actor?.enabled;
      if (api.lite) {
        info.textContent = "当前为低配模式。开启 3D 小屋后可预览角色和试动作。";
        return;
      }
      info.textContent = "正在加载模型…";
      function failed(message) {
        if (!valid()) return;
        disposePreview();
        get("loading").hidden = false;
        info.textContent = message;
        get("reload").hidden = false;
        get("toggle").disabled = !actor?.enabled;
      }
      try {
        await loadRoomEngine();
        if (!valid()) return;
        const canvas = document.createElement("canvas");
        canvas.setAttribute("aria-label", "YSM 模型预览，可拖动旋转或缩放");
        get("canvas").append(canvas);
        canvas.addEventListener("webglcontextlost", () => failed("3D 预览已中断，请重试。"));
        preview = window.PrivateCompanionHomeRoom3D.previewYsm(canvas, model, ok => {
          if (!valid()) return;
          if (!ok) return failed("模型贴图加载失败，请检查 PNG 贴图或更换模型包。");
          previewReady = true;
          get("loading").hidden = true;
          get("camera").hidden = get("actions").hidden = false;
          get("save").disabled = get("toggle").disabled = false;
        });
        setPose("idle");
      } catch {
        failed("无法加载 3D 预览，请检查浏览器的硬件加速和 WebGL 支持，再重试。");
      }
    }
    function inspect(model) {
      const module = model ? model.module : actor.ysm;
      const name = model ? model.name : actor.name;
      const bones = module.geometry.bones;
      const count = bones.reduce((sum, bone) => sum + (bone.cubes?.length || 0), 0);
      get("name").textContent = name.trim() || module.name || "试住角色";
      get("title").value = name;
      get("state").textContent = model ? "试住中 · 尚未保存" : actor.enabled ? "已入屋" : "已隐藏";
      get("stats").textContent = bones.length + " 根骨骼 · " + count + " 个体块";
      get("toggle").textContent = actor?.enabled ? "隐藏角色" : "重新入屋";
      get("toggle").classList.toggle("primary", !actor?.enabled);
      setEditing(Boolean(model));
      return loadPreview();
    }
    button("reload", "", loadPreview);
    button("enable", "正在开启 3D 小屋…", () => {
      api.lite = window.CompanionDisplayPreferences.setLiteRoom3D(false);
      return loadPreview();
    });
    get("rename").addEventListener("click", () => {
      say();
      setEditing(true);
      get("title").focus();
      get("title").select();
    });
    get("title").addEventListener("input", () => {
      if (page !== "import") return;
      candidate.name = get("title").value;
      get("name").textContent = candidate.name.trim() || candidate.module.name || "试住角色";
    });
    button("toggle", "正在更新小屋…", () => api.save({...actor, enabled:!actor.enabled}));
    button("save", "正在保存角色…", () => {
      const name = get("title").value.trim();
      if (!name) throw Error("请填写小屋显示名。");
      if (page === "home") return api.save({...actor, name});
      if (!previewReady) throw Error("请先加载模型预览。");
      return api.save({id:modelId(), name, enabled:true, ysm:candidate.module});
    });
    button("cancel", "", () => {
      if (page === "home") {
        get("title").value = actor.name;
        setEditing(false);
        return;
      }
      const route = candidate.zip ? "sheet" : "import";
      candidate = null;
      return enter(route);
    });
    button("zip", "正在准备下载…", () => download(candidate.zip, "cottage.zip"));
    button("bb", "正在准备下载…", () => download(candidate.bbmodel, "cottage.bbmodel"));

    async function readPack(file) {
      if (/\.bbmodel$/i.test(file.name)) throw Error("这是 Blockbench 工程。请让 Agent 导出含 ysm.json 的 delivery/resident.zip。");
      const header = await file.slice(0, 7).text();
      if (header.startsWith("YSGP")) throw Error("这是 YSGP 发布版 .ysm。请向作者索取源 ZIP，或用角色图重新建模。");
      const data = await readFile(file, 32);
      if (!current()) return;
      say("正在校验模型、骨骼、贴图和动作…");
      const {module} = await api.build({action:"import", zip:data.split(",")[1]});
      if (!current()) return;
      const name = module.name || file.name.replace(/\.(zip|ysm)$/i, "") || api.role;
      candidate = {module, name:name.slice(0, 60)};
      return enter("import");
    }
    for (const key of ["pack", "other-pack"]) upload(key, readPack);
    dialog.addEventListener("dragover", event => {
      event.preventDefault();
      if (!busy) dialog.classList.add("is-dragging");
    });
    dialog.addEventListener("dragleave", event => {
      if (!dialog.contains(event.relatedTarget)) dialog.classList.remove("is-dragging");
    });
    dialog.addEventListener("drop", event => {
      event.preventDefault();
      dialog.classList.remove("is-dragging");
      const files = event.dataTransfer.files;
      if (!files.length || room.error) return;
      run("正在读取文件…", () => {
        if (files.length !== 1) throw Error("请一次拖入一个文件。");
        const file = files[0];
        if (/\.(zip|ysm|bbmodel)$/i.test(file.name)) return readPack(file);
        if (page === "generate") return readSource(file);
        if (page === "sheet") return readSheet(file);
        throw Error("请拖入模型 ZIP。如需上传图片，请先选择「准备三视图」。");
      });
    });
    for (const item of dialog.querySelectorAll("[data-ysm-go], [data-ysm-route]")) {
      const target = item.dataset.ysmGo || item.dataset.ysmRoute;
      item.addEventListener("click", () => run("", () => enter(target)));
    }
    get("role").textContent = api.role;
    get("close").addEventListener("click", api.close);
    dialog.querySelector('[data-ysm-route="home"]').hidden = !actor;
    if (typeof icons === "function") icons(dialog);
    if (room.error) {
      get("alert").hidden = false;
      get("problem").textContent = room.error;
      button("retry", "正在读取小屋角色…", api.retry);
    }
    try { get("close")?.focus?.({preventScroll: true}); } catch {}
    void run("", () => enter(draft.request ? "generate" : actor ? "home" : "sheet"));
    return () => {
      if (draft.sync === syncDraft) draft.sync = null;
      disposePreview();
    };
  }
  return {open};
})();
