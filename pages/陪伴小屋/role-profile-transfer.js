/* Role-profile export / import with a per-field diff.
 *
 * The export is a plain JSON document.  Import never writes until the operator
 * has seen the current and imported value side by side and ticked the fields to
 * replace.  The backend validates lengths and the original revision; this file
 * only owns the file picker and the review dialog.
 */
(function () {
  "use strict";
  if (window.CompanionRoleProfileTransfer) return;

  const LABELS = {
    name: "姓名", species: "种族", birthday: "生日", age: "年龄", gender: "性别",
    occupation: "职业", identity: "身份", appearance_points: "外貌要点", hair: "头发",
    eyes: "眼睛", clothing: "服装", image_identity_hint: "图像识别线索", appearance: "外貌",
    personality: "性格", first_person: "第一人称", speech_style: "说话风格",
    emotional_style: "情绪表达", social_distance: "社交距离", reaction_patterns: "反应模式",
    voice_examples: "口吻示例", signature_phrases: "口头禅", daily_habits: "日常习惯",
    key_lore: "关键设定", character_extra: "角色补充", motivations: "动机", core_values: "核心价值",
    desire: "欲望", hobbies: "爱好", boundaries: "边界", taboos: "禁忌",
    world_name: "世界名称", era: "时代", tone: "基调", rules: "世界法则",
    scenes: "活动场景", network: "关系网", world_extra: "世界补充", world: "世界蓝图",
    main_companion_subject: "主要陪伴对象", expression_private_source_mode: "私聊表达来源模式",
    expression_private_source_subject_ids: "私聊表达来源对象",
    expression_private_application_mode: "私聊表达应用模式",
    expression_private_application_subject_ids: "私聊表达应用对象", avatar_data_url: "头像",
  };

  const MAX_PERSONA_DRAFT_CHARS = 65536;
  const CONTROL_FIELDS = new Set([
    "main_companion_subject",
    "expression_private_source_mode",
    "expression_private_source_subject_ids",
    "expression_private_application_mode",
    "expression_private_application_subject_ids",
    "worldview_adaptation",
    "worldview_custom_note",
    "persona_inner_voice_prompt",
    "avatar_data_url",
  ]);
  const PERSONA_EXPORT_SECTIONS = [
    ["identity", "基本信息", [
      ["name", "姓名"], ["species", "种族"], ["gender", "性别"],
      ["birthday", "生日"], ["age", "年龄感"], ["occupation", "职业"], ["identity", "身份经历"],
    ]],
    ["appearance", "外貌特征", [
      ["appearance_points", "外貌识别点"], ["hair", "发型与发色"], ["eyes", "瞳色"],
      ["clothing", "服饰风格"], ["appearance", "外貌补充"], ["image_identity_hint", "图像识别线索"],
    ]],
    ["personality", "性格特质", [
      ["personality", "性格描述"], ["emotional_style", "情绪表达"], ["reaction_patterns", "反应倾向"],
    ]],
    ["habits", "兴趣习惯与表达", [
      ["first_person", "自称与代词"], ["speech_style", "说话风格"], ["voice_examples", "口吻示例"],
      ["signature_phrases", "标志性表达"], ["daily_habits", "日常习惯"], ["hobbies", "兴趣爱好"],
    ]],
    ["motivations", "价值、目标与关系", [
      ["core_values", "重视的事"], ["desire", "核心目标与欲望"], ["motivations", "行动动机"],
    ]],
    ["boundaries", "社交距离与边界", [
      ["social_distance", "社交距离"], ["boundaries", "互动边界"], ["taboos", "禁忌"],
    ]],
    ["world", "世界设定", [
      ["world_name", "所处世界"], ["era", "时代背景"], ["tone", "基调与法则"], ["rules", "特殊规则"],
      ["scenes", "主要活动场景"], ["network", "关系网"], ["world_extra", "世界补充"], ["world", "世界蓝图"],
    ]],
    ["supplement", "长期补充条件", [
      ["key_lore", "关键设定"], ["character_extra", "其他补充"],
    ]],
  ];

  function cleanProfileText(value) {
    if (typeof value !== "string") return "";
    const lines = value.replace(/\r\n/g, "\n").replace(/\r/g, "\n").split("\n").map(line => line.replace(/[ \t]+$/, ""));
    while (lines.length && !lines[0].trim()) lines.shift();
    while (lines.length && !lines[lines.length - 1].trim()) lines.pop();
    return lines.join("\n").trim();
  }

  function compilePersonaText(values, { style = "full", includeImageHint = false } = {}) {
    const mode = style === "concise" ? "concise" : "full";
    const source = values && typeof values === "object" ? values : {};
    const sections = [];
    const blocks = [];
    let fieldCount = 0;

    for (const [sectionKey, sectionTitle, specs] of PERSONA_EXPORT_SECTIONS) {
      const rendered = [];
      const included = [];
      for (const [fieldKey, fieldLabel] of specs) {
        if (CONTROL_FIELDS.has(fieldKey)) continue;
        if (fieldKey === "image_identity_hint" && !includeImageHint) continue;
        const cleaned = cleanProfileText(source[fieldKey]);
        if (!cleaned) continue;
        included.push(fieldKey);
        if (mode === "concise") {
          const compact = cleaned.split("\n").map(line => line.trim()).filter(Boolean).join(" / ");
          rendered.push(fieldLabel + "：" + compact);
        } else if (cleaned.includes("\n")) {
          const indented = cleaned.split("\n").map(line => (line.trim() ? "  " + line : "")).join("\n");
          rendered.push("- " + fieldLabel + "：\n" + indented);
        } else {
          rendered.push("- " + fieldLabel + "：" + cleaned);
        }
      }
      if (!rendered.length) continue;
      fieldCount += included.length;
      sections.push({ key: sectionKey, title: sectionTitle, fields: included });
      if (mode === "concise") {
        blocks.push("【" + sectionTitle + "】" + rendered.join("；") + "。");
      } else {
        blocks.push("## " + sectionTitle + "\n" + rendered.join("\n"));
      }
    }

    const text = blocks.join("\n\n");
    return {
      style: mode,
      include_image_hint: Boolean(includeImageHint),
      text,
      char_count: text.length,
      max_draft_chars: MAX_PERSONA_DRAFT_CHARS,
      section_count: sections.length,
      field_count: fieldCount,
      sections,
    };
  }

  const product = window.CompanionProduct;
  const style = document.createElement("style");
  style.textContent = `
    .role-profile-transfer-body{min-height:0;overflow:auto;padding:var(--sp-4) var(--sp-5)}
    .role-profile-transfer-note{margin:0 0 var(--sp-3);color:var(--t-text-faint);font-size:var(--fs-tiny);line-height:1.6}
    .role-profile-transfer-list{display:grid;gap:1px;border:1px solid var(--t-line);border-radius:var(--r-sm);overflow:hidden}
    .role-profile-transfer-row{display:grid;grid-template-columns:28px minmax(110px,180px) minmax(0,1fr) minmax(0,1fr);gap:var(--sp-2);align-items:start;padding:var(--sp-2) var(--sp-3);background:var(--t-surface);border-bottom:1px solid var(--t-line)}
    .role-profile-transfer-row:last-child{border-bottom:0}
    .role-profile-transfer-row.is-head{position:sticky;top:0;z-index:1;background:var(--t-surface-soft);color:var(--t-text-soft);font-size:var(--fs-micro)}
    .role-profile-transfer-row input{margin-top:3px}
    .role-profile-transfer-row strong{color:var(--t-text-strong);font-size:var(--fs-tiny);font-weight:650}
    .role-profile-transfer-value{min-width:0;white-space:pre-wrap;overflow-wrap:anywhere;color:var(--t-text-soft);font-size:var(--fs-micro);line-height:1.55;max-height:6.5em;overflow:auto}
    .role-profile-transfer-value.is-imported{color:var(--t-accent-ink)}
    .role-profile-transfer-actions{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2);padding:var(--sp-3) var(--sp-5);border-top:1px solid var(--t-line);background:var(--t-surface)}
    .role-profile-transfer-count{color:var(--t-text-faint);font-size:var(--fs-micro)}
    .role-profile-transfer-spacer{flex:1}
    .role-profile-persona-dialog.role-profile-draft-dialog{max-height:min(92dvh,860px);overflow:hidden}
    .role-profile-persona-dialog .role-profile-draft-shell{display:grid;grid-template-rows:auto minmax(0,1fr) auto;max-height:min(92dvh,860px);min-height:0;overflow:hidden}
    .role-profile-persona-dialog .icon-button{min-width:44px;min-height:44px;transition:background var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1),color var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1)}
    .role-profile-persona-body{display:grid;align-content:start;gap:var(--sp-3);min-height:0;overflow:auto;padding:var(--sp-4) var(--sp-5)}
    .role-profile-persona-callout{margin:0;padding:var(--sp-3) var(--sp-4);border:1px solid var(--t-line);border-left:3px solid var(--t-accent);border-radius:var(--r-sm);background:color-mix(in srgb,var(--t-accent-quiet) 36%,var(--t-surface-soft));color:var(--t-text);font-size:var(--fs-tiny);line-height:1.68}
    .role-profile-persona-callout strong{color:var(--t-text-strong);font-weight:650}
    .role-profile-persona-toolbar{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-3);justify-content:space-between}
    .role-profile-persona-controls{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-3)}
    .role-profile-persona-segment{display:inline-flex;padding:3px;border:1px solid var(--t-line-firm);border-radius:var(--r-sm);background:var(--t-surface-soft);gap:2px}
    .role-profile-persona-seg-btn{min-height:44px;padding:0 var(--sp-3);border:1px solid transparent;border-radius:calc(var(--r-sm) - 2px);background:transparent;color:var(--t-text-soft);font-size:var(--fs-tiny);font-weight:600;cursor:pointer;transition:background var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1),color var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1),border-color var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1),box-shadow var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1)}
    .role-profile-persona-seg-btn:hover{color:var(--t-text-strong)}
    .role-profile-persona-seg-btn.is-active{border-color:var(--t-line);background:var(--t-surface);color:var(--t-text-strong);box-shadow:0 1px 3px color-mix(in srgb,var(--t-text-strong) 12%,transparent)}
    .role-profile-persona-toggle{display:inline-flex;align-items:center;gap:var(--sp-2);min-height:44px;padding:0 var(--sp-2);border-radius:var(--r-sm);color:var(--t-text);font-size:var(--fs-tiny);cursor:pointer;user-select:none}
    .role-profile-persona-toggle input{width:18px;height:18px;accent-color:var(--t-accent)}
    .role-profile-persona-meta{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2);font-size:var(--fs-micro);color:var(--t-text-soft);font-variant-numeric:tabular-nums}
    .role-profile-persona-badge{display:inline-flex;align-items:center;min-height:28px;padding:0 var(--sp-2);border-radius:var(--r-pill,999px);border:1px solid var(--t-line);background:var(--t-surface-soft);color:var(--t-text-strong);font-size:var(--fs-micro);font-weight:600}
    .role-profile-persona-badge.is-dirty{border-color:color-mix(in srgb,var(--t-accent) 45%,var(--t-line));background:var(--t-accent-quiet);color:var(--t-accent-ink)}
    .role-profile-persona-textarea{width:100%;min-height:300px;max-height:48dvh;padding:var(--sp-3) var(--sp-4);border:1px solid var(--t-line-firm);border-radius:var(--r-sm);background:var(--t-surface-soft);color:var(--t-text-strong);font-family:inherit;font-size:var(--fs-body,14px);line-height:1.7;resize:vertical;box-sizing:border-box;transition:border-color var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1),box-shadow var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1)}
    .role-profile-persona-textarea:focus{outline:none;background:var(--t-surface);border-color:var(--t-accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--t-accent) 22%,transparent)}
    .role-profile-persona-feedback{min-height:1.4em;margin:0;font-size:var(--fs-tiny);line-height:1.55;color:var(--t-accent-ink)}
    .role-profile-persona-feedback.is-error{color:var(--t-risk-ink)}
    .role-profile-persona-actions{display:flex;flex-wrap:wrap;align-items:center;gap:var(--sp-2);padding:var(--sp-3) var(--sp-5);border-top:1px solid var(--t-line);background:var(--t-surface)}
    .role-profile-persona-actions .button{min-height:44px;transition:background var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1),border-color var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1),transform var(--dur-fast,140ms) cubic-bezier(.22,1,.36,1)}
    @media(max-width:650px){.role-profile-transfer-row{grid-template-columns:26px minmax(0,1fr)}.role-profile-transfer-row.is-head{display:none}.role-profile-transfer-value{grid-column:2;max-height:none}.role-profile-persona-dialog.role-profile-draft-dialog,.role-profile-persona-dialog .role-profile-draft-shell{max-height:min(92dvh,860px);overflow:hidden}.role-profile-persona-body,.role-profile-persona-actions{padding-inline:var(--sp-3)}.role-profile-persona-segment{width:100%}.role-profile-persona-seg-btn{flex:1 1 0}.role-profile-persona-textarea{min-height:176px;max-height:34dvh}.role-profile-persona-actions .role-profile-transfer-spacer{display:none}.role-profile-persona-actions .button{flex:1 1 auto}}
  `;
  document.head.appendChild(style);
  let dialog = null;
  let personaDialog = null;
  let fileInput = null;
  let importPreview = null;
  let previewRequest = 0;
  let draftReader = null;
  let personaState = {
    fields: {},
    dirty: false,
    style: "full",
    includeImageHint: false,
    role: {},
  };
  let copyResetTimer = 0;

  function showError(message, inDialog = false) {
    const status = inDialog
      ? dialog?.querySelector("[data-transfer-alert]")
      : document.querySelector("[data-role-profile-transfer-alert]");
    if (status) status.textContent = message;
  }

  function button(label, attribute, icon) {
    const element = document.createElement("button");
    element.type = "button";
    element.className = "button small";
    element.setAttribute(attribute, "");
    if (icon) {
      const iconElement = document.createElement("i");
      iconElement.dataset.lucide = icon;
      iconElement.setAttribute("aria-hidden", "true");
      element.appendChild(iconElement);
    }
    const span = document.createElement("span");
    span.textContent = label;
    element.appendChild(span);
    return element;
  }

  function ensureControls(reader) {
    if (typeof reader === "function") draftReader = reader;
    const actions = document.querySelector(".self-organizer-actions");
    if (!actions || actions.querySelector("[data-role-profile-transfer]")) return;
    const personaButton = button("整理为 AstrBot 人格文本", "data-role-profile-persona-export", "file-text");
    const exportButton = button("导出档案", "data-role-profile-export", "download");
    const importButton = button("导入档案", "data-role-profile-import", "upload");
    personaButton.dataset.roleProfileTransfer = "persona";
    exportButton.dataset.roleProfileTransfer = "export";
    importButton.dataset.roleProfileTransfer = "import";
    actions.insertBefore(personaButton, actions.firstChild);
    actions.insertBefore(exportButton, personaButton.nextSibling);
    actions.insertBefore(importButton, exportButton.nextSibling);
    const status = document.createElement("span");
    status.className = "role-profile-transfer-alert";
    status.setAttribute("data-role-profile-transfer-alert", "");
    status.setAttribute("role", "alert");
    actions.appendChild(status);
    if (window.lucide?.createIcons) {
      const pending = [...(actions?.querySelectorAll?.("[data-lucide]:not(svg)") || [])];
      if (pending.length) window.lucide.createIcons({ nodes: pending, root: { querySelectorAll: s => (s === "[data-lucide]" ? pending : []) }, attrs: { "aria-hidden": "true" } });
    }
  }

  function ensureInput() {
    if (fileInput) return fileInput;
    fileInput = document.createElement("input");
    fileInput.type = "file";
    fileInput.accept = "application/json,.json";
    fileInput.hidden = true;
    fileInput.addEventListener("change", onFile);
    document.body.appendChild(fileInput);
    return fileInput;
  }

  function endpoint() {
    const role = product?.role?.();
    return role?.persona_api ? String(product.relative(role.persona_api)).replace(/\/$/, "") : "";
  }

  function download(documentValue, role) {
    const blob = new Blob([JSON.stringify(documentValue, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "companion-role-profile-" + String(role.role_name || role.role_id || "role").replace(/[^\w\u4e00-\u9fa5-]+/g, "-") + ".json";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function onExport() {
    showError("");
    try {
      const role = product?.role?.() || {};
      const base = endpoint();
      if (!base) throw new Error("当前角色还没有可用的档案接口。");
      const documentValue = await product.request("GET", base + "/profile-export");
      download(documentValue, role);
    } catch (error) {
      showError(error?.message || "导出失败，请刷新页面后重试。");
    }
  }

  function ensureDialog() {
    if (dialog) return dialog;
    dialog = document.createElement("dialog");
    dialog.className = "role-profile-draft-dialog role-profile-transfer-dialog";
    dialog.innerHTML = `
      <div class="role-profile-draft-shell">
        <div class="role-profile-draft-head">
          <div><span>ROLE PROFILE · IMPORT</span><h2>导入角色档案</h2></div>
          <button type="button" class="icon-button" data-transfer-close aria-label="关闭">×</button>
        </div>
        <div class="role-profile-transfer-body">
          <p class="role-profile-transfer-note">只应用勾选的字段；未勾选的字段保留当前档案。导入文件不会直接覆盖任何内容。</p>
          <p class="role-profile-transfer-alert" data-transfer-alert role="alert"></p>
          <div class="role-profile-transfer-list" data-transfer-list></div>
        </div>
        <div class="role-profile-draft-actions role-profile-transfer-actions">
          <button type="button" class="button small" data-transfer-all>全选变更</button>
          <button type="button" class="button small" data-transfer-none>全不选</button>
          <span class="role-profile-transfer-count" data-transfer-count></span>
          <span class="role-profile-transfer-spacer"></span>
          <button type="button" class="button" data-transfer-close>取消</button>
          <button type="button" class="button primary" data-transfer-apply>应用选中字段</button>
        </div>
      </div>`;
    dialog.addEventListener("click", onDialogClick);
    dialog.addEventListener("close", () => { if (!dialog.open) importPreview = null; });
    document.body.appendChild(dialog);
    return dialog;
  }

  function closeDialog() {
    if (dialog?.open) dialog.close();
    importPreview = null;
  }

  function row(field) {
    const label = LABELS[field.field] || field.field;
    const wrapper = document.createElement("label");
    wrapper.className = "role-profile-transfer-row";
    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = Boolean(field.default_selected);
    check.dataset.transferField = field.field;
    const name = document.createElement("strong");
    name.textContent = label;
    const before = document.createElement("span");
    before.className = "role-profile-transfer-value";
    before.textContent = field.current || "（空）";
    const after = document.createElement("span");
    after.className = "role-profile-transfer-value is-imported";
    after.textContent = field.imported || "（空）";
    wrapper.append(check, name, before, after);
    return wrapper;
  }

  function renderPreview(preview, documentValue, base) {
    importPreview = {document: documentValue, base};
    showError("", true);
    const list = dialog.querySelector("[data-transfer-list]");
    list.textContent = "";
    if (!preview.fields?.length) {
      const empty = document.createElement("p");
      empty.className = "role-profile-transfer-note";
      empty.textContent = "导入文件与当前档案没有差异。";
      list.appendChild(empty);
    } else {
      const header = document.createElement("div");
      header.className = "role-profile-transfer-row is-head";
      header.innerHTML = "<span></span><strong>字段</strong><span>当前档案</span><span>导入文件</span>";
      list.appendChild(header);
      for (const field of preview.fields) list.appendChild(row(field));
    }
    updateCount();
    if (!dialog.open) dialog.showModal();
  }

  function updateCount() {
    const checks = [...dialog.querySelectorAll("[data-transfer-field]")];
    const selected = checks.filter(item => item.checked).length;
    const count = dialog.querySelector("[data-transfer-count]");
    if (count) count.textContent = "已选 " + selected + " / " + checks.length + " 项";
  }

  async function onFile(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const ticket = ++previewRequest;
    showError("");
    try {
      const base = endpoint();
      if (!base) throw new Error("请先选择要导入的角色。");
      const parsed = JSON.parse(await file.text());
      if (ticket !== previewRequest) return;
      if (endpoint() !== base) throw new Error("角色已切换，请重新选择导入文件。");
      const preview = await product.request("POST", base + "/profile-import/preview", { document: parsed });
      if (ticket !== previewRequest) return;
      if (endpoint() !== base) throw new Error("角色已切换，请重新选择导入文件。");
      ensureDialog();
      renderPreview(preview, parsed, base);
    } catch (error) {
      if (ticket === previewRequest) showError(error instanceof SyntaxError
        ? "文件不是有效的 JSON。" : error?.message || "无法读取这份角色档案。");
    }
  }

  async function applyImport() {
    if (!importPreview) return;
    const preview = importPreview;
    if (endpoint() !== preview.base) {
      showError("角色已切换，请重新导入并预览当前角色的档案。", true);
      return;
    }
    const fields = [...dialog.querySelectorAll("[data-transfer-field]")]
      .filter(item => item.checked).map(item => item.dataset.transferField);
    if (!fields.length) {
      showError("请选择要应用的字段。", true);
      return;
    }
    const apply = dialog.querySelector("[data-transfer-apply]");
    if (apply.disabled) return;
    showError("", true);
    apply.disabled = true;
    try {
      await product.request("POST", preview.base + "/profile-import/apply", { document: preview.document, fields });
      if (importPreview === preview) {
        closeDialog();
        if (endpoint() === preview.base) window.location.reload();
      }
    } catch (error) {
      if (importPreview === preview) showError(error?.message || "导入失败，请重试。", true);
    } finally {
      apply.disabled = false;
    }
  }

  function onDialogClick(event) {
    const target = event.target;
    if (target.closest("[data-transfer-close]")) { closeDialog(); return; }
    if (target.closest("[data-transfer-all]")) {
      dialog.querySelectorAll("[data-transfer-field]").forEach(item => { item.checked = true; });
      updateCount(); return;
    }
    if (target.closest("[data-transfer-none]")) {
      dialog.querySelectorAll("[data-transfer-field]").forEach(item => { item.checked = false; });
      updateCount(); return;
    }
    if (target.closest("[data-transfer-apply]")) { applyImport(); return; }
    if (target.matches("[data-transfer-field]")) updateCount();
  }

  function ensurePersonaDialog() {
    if (personaDialog) return personaDialog;
    personaDialog = document.createElement("dialog");
    personaDialog.className = "role-profile-draft-dialog role-profile-persona-dialog";
    personaDialog.setAttribute("aria-labelledby", "roleProfilePersonaExportTitle");
    personaDialog.innerHTML = `
      <div class="role-profile-draft-shell">
        <div class="role-profile-draft-head">
          <div>
            <span>ROLE PROFILE · ASTRBOT PERSONA</span>
            <h2 id="roleProfilePersonaExportTitle">整理为 AstrBot 人格文本</h2>
          </div>
          <button type="button" class="icon-button" data-persona-export-close aria-label="关闭">×</button>
        </div>
        <div class="role-profile-persona-body">
          <p class="role-profile-persona-callout">
            日常聊天读取 AstrBot「人格设定」，本页「角色档案」仅供后台日程、日记、主动规划与出图参考（主对话仅读取生日用于日期感知），<strong>两者不会重复注入主对话</strong>。以下按「人物设定工坊」标准八分区本地确定性整理，自动剔除头像与内部控制项，<strong>绝不自动覆盖线上人格</strong>。
          </p>
          <div class="role-profile-persona-toolbar">
            <div class="role-profile-persona-controls">
              <div class="role-profile-persona-segment" role="group" aria-label="文本整理样式">
                <button type="button" class="role-profile-persona-seg-btn is-active" data-persona-export-style="full" aria-pressed="true">完整结构版（推荐）</button>
                <button type="button" class="role-profile-persona-seg-btn" data-persona-export-style="concise" aria-pressed="false">精简自然段</button>
              </div>
              <label class="role-profile-persona-toggle">
                <input type="checkbox" data-persona-export-image-hint>
                <span>包含图像识别线索</span>
              </label>
            </div>
            <div class="role-profile-persona-meta">
              <span class="role-profile-persona-badge is-dirty" data-persona-export-dirty hidden>已包含未保存修改</span>
              <span class="role-profile-persona-badge" data-persona-export-stats>0 字</span>
            </div>
          </div>
          <textarea class="role-profile-persona-textarea" data-persona-export-text aria-label="整理后的 AstrBot 人格文本" spellcheck="false"></textarea>
          <p class="role-profile-persona-feedback" data-persona-export-feedback role="status" aria-live="polite"></p>
        </div>
        <div class="role-profile-persona-actions">
          <button type="button" class="button primary" data-persona-export-copy>一键复制全文</button>
          <button type="button" class="button" data-persona-export-handoff>送入人格工坊继续精修</button>
          <button type="button" class="button" data-persona-export-download>下载 .md</button>
          <span class="role-profile-transfer-spacer"></span>
          <button type="button" class="button" data-persona-export-close>关闭</button>
        </div>
      </div>`;
    personaDialog.addEventListener("click", onPersonaDialogClick);
    personaDialog.addEventListener("change", event => {
      if (event.target.matches("[data-persona-export-image-hint]")) {
        personaState.includeImageHint = Boolean(event.target.checked);
        renderPersonaText();
      }
    });
    personaDialog.addEventListener("input", event => {
      if (event.target.matches("[data-persona-export-text]")) {
        updatePersonaCharCount(event.target.value);
      }
    });
    personaDialog.addEventListener("close", () => {
      if (copyResetTimer) {
        clearTimeout(copyResetTimer);
        copyResetTimer = 0;
      }
    });
    document.body.appendChild(personaDialog);
    return personaDialog;
  }

  function closePersonaDialog() {
    if (personaDialog?.open) personaDialog.close();
  }

  function setPersonaFeedback(message, isError = false) {
    const el = personaDialog?.querySelector("[data-persona-export-feedback]");
    if (!el) return;
    el.textContent = message;
    el.classList.toggle("is-error", Boolean(isError));
  }

  function updatePersonaCharCount(text, compiledMeta) {
    const stats = personaDialog?.querySelector("[data-persona-export-stats]");
    if (!stats) return;
    const used = typeof text === "string" ? text.length : 0;
    const summary = compiledMeta
      ? `${used.toLocaleString("zh-CN")} / ${MAX_PERSONA_DRAFT_CHARS.toLocaleString("zh-CN")} 字 · ${compiledMeta.section_count} 章节 · ${compiledMeta.field_count} 项`
      : `${used.toLocaleString("zh-CN")} / ${MAX_PERSONA_DRAFT_CHARS.toLocaleString("zh-CN")} 字`;
    stats.textContent = summary;
  }

  function renderPersonaText() {
    if (!personaDialog) return;
    const compiled = compilePersonaText(personaState.fields, {
      style: personaState.style,
      includeImageHint: personaState.includeImageHint,
    });
    const textarea = personaDialog.querySelector("[data-persona-export-text]");
    if (textarea) textarea.value = compiled.text;
    personaDialog.querySelectorAll("[data-persona-export-style]").forEach(btn => {
      const active = btn.dataset.personaExportStyle === personaState.style;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", String(active));
    });
    const hintBox = personaDialog.querySelector("[data-persona-export-image-hint]");
    if (hintBox) hintBox.checked = Boolean(personaState.includeImageHint);
    const dirtyBadge = personaDialog.querySelector("[data-persona-export-dirty]");
    if (dirtyBadge) dirtyBadge.hidden = !personaState.dirty;
    updatePersonaCharCount(compiled.text, compiled);
    return compiled;
  }

  async function resolveCurrentProfileFields() {
    if (typeof draftReader === "function") {
      try {
        const live = draftReader();
        if (live && live.fields && typeof live.fields === "object") {
          return { fields: live.fields, dirty: Boolean(live.dirty) };
        }
      } catch (_) { /* fall back to API read */ }
    }
    const base = endpoint();
    if (!base) throw new Error("当前角色还没有可用的档案接口。");
    const doc = await product.request("GET", base + "/profile-export");
    return { fields: (doc && typeof doc.fields === "object" && doc.fields) || {}, dirty: false };
  }

  async function onOpenPersonaExport() {
    showError("");
    try {
      const role = product?.role?.() || {};
      const resolved = await resolveCurrentProfileFields();
      const previewCheck = compilePersonaText(resolved.fields, {
        style: "full",
        includeImageHint: true,
      });
      if (!previewCheck.text) {
        showError("当前角色档案还没有可整理的内容，请先填写任意设定或点击「从当前人格整理角色档案」。");
        return;
      }
      personaState = {
        fields: resolved.fields,
        dirty: resolved.dirty,
        style: "full",
        includeImageHint: false,
        role,
      };
      ensurePersonaDialog();
      setPersonaFeedback("");
      const compiled = renderPersonaText();
      if (!compiled.text && previewCheck.text) {
        personaState.includeImageHint = true;
        renderPersonaText();
      }
      if (!personaDialog.open) personaDialog.showModal();
    } catch (error) {
      showError(error?.message || "无法读取当前角色档案，请刷新后重试。");
    }
  }

  async function copyPersonaText() {
    const textarea = personaDialog?.querySelector("[data-persona-export-text]");
    const text = textarea ? textarea.value.trim() : "";
    if (!text) {
      setPersonaFeedback("当前没有可复制的文本。", true);
      return;
    }
    let copied = false;
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch (_) { /* fall back to execCommand */ }
    if (!copied && textarea) {
      try {
        textarea.focus();
        textarea.select();
        copied = Boolean(document.execCommand && document.execCommand("copy"));
      } catch (_) { copied = false; }
    }
    if (!copied) {
      if (textarea) { textarea.focus(); textarea.select(); }
      setPersonaFeedback("浏览器限制了自动写入剪贴板，已为你全选下方文本，请按 Ctrl+C 复制后粘贴到 AstrBot「人格设定」。", true);
      return;
    }
    const copyBtn = personaDialog?.querySelector("[data-persona-export-copy]");
    if (copyBtn) {
      copyBtn.textContent = "已复制 ✓";
      if (copyResetTimer) clearTimeout(copyResetTimer);
      copyResetTimer = setTimeout(() => {
        copyBtn.textContent = "一键复制全文";
        copyResetTimer = 0;
      }, 2200);
    }
    setPersonaFeedback("已复制全文！下一步：前往 AstrBot 管理台 → 人格设定 → 打开对应人格粘贴保存。");
  }

  function downloadPersonaMarkdown() {
    const textarea = personaDialog?.querySelector("[data-persona-export-text]");
    const text = textarea ? textarea.value.trim() : "";
    if (!text) {
      setPersonaFeedback("当前没有可下载的文本。", true);
      return;
    }
    const role = personaState.role || product?.role?.() || {};
    const slug = String(role.role_name || role.role_id || "role").replace(/[^\w\u4e00-\u9fa5-]+/g, "-");
    const blob = new Blob([text + "\n"], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "companion-persona-" + slug + ".md";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    setPersonaFeedback("已下载 Markdown 文本文件，可随时备份或粘贴到 AstrBot「人格设定」。");
  }

  function sendPersonaToWorkshop() {
    const textarea = personaDialog?.querySelector("[data-persona-export-text]");
    const text = textarea ? textarea.value.trim() : "";
    if (!text) {
      setPersonaFeedback("当前没有可送入人格工坊的文本。", true);
      return;
    }
    const role = personaState.role || product?.role?.() || {};
    const personaId = String(role.persona_id || role.role_id || "");
    if (typeof product?.handoffToPersonaWorkshop === "function") {
      product.handoffToPersonaWorkshop({ text, personaId, sourceLabel: "角色档案" });
    } else {
      document.dispatchEvent(new CustomEvent("companion:persona-handoff", {
        detail: { text, personaId, sourceLabel: "角色档案" },
      }));
    }
    closePersonaDialog();
  }

  function onPersonaDialogClick(event) {
    const target = event.target;
    if (target.closest("[data-persona-export-close]")) { closePersonaDialog(); return; }
    const styleBtn = target.closest("[data-persona-export-style]");
    if (styleBtn) {
      const nextStyle = styleBtn.dataset.personaExportStyle === "concise" ? "concise" : "full";
      if (nextStyle !== personaState.style) {
        personaState.style = nextStyle;
        renderPersonaText();
        setPersonaFeedback("");
      }
      return;
    }
    if (target.closest("[data-persona-export-copy]")) { void copyPersonaText(); return; }
    if (target.closest("[data-persona-export-handoff]")) { sendPersonaToWorkshop(); return; }
    if (target.closest("[data-persona-export-download]")) { downloadPersonaMarkdown(); }
  }

  document.addEventListener("click", event => {
    if (event.target.closest("[data-role-profile-persona-export]")) { void onOpenPersonaExport(); return; }
    if (event.target.closest("[data-role-profile-export]")) { onExport(); return; }
    if (event.target.closest("[data-role-profile-import]")) { ensureInput().click(); }
  });

  ensureControls();

  window.CompanionSearchRegistry?.register?.("module.roleProfileTransfer", () => [
    {
      group: "role_profile.transfer",
      groupTitle: "自我 · 角色档案",
      section: "transfer",
      sectionTitle: "角色档案导入导出",
      field: "role_profile_import_export",
      label: "角色档案导入 / 导出与整理为 AstrBot 人格文本",
      help: "将角色完整设定档案导出为 JSON 备份、导入迁移，或一键确定性整理为可直接粘贴至 AstrBot「人格设定」的八分区文本并送入人格工坊精修。",
      aliases: [
        "角色导出", "导入角色", "角色档案迁移", "角色档案导入导出", "导出角色档案", "导入角色档案",
        "整理为AstrBot人格文本", "导出为人格", "角色档案转人格", "人格文本导出",
      ],
      location: {
        next: "manage", tab: "governance", subtab: "profile",
        root: "#roleProfileConfigWorkspace",
        selector: "[data-role-profile-transfer], #selfProfileOrganizer",
      },
    },
  ]);

  window.CompanionRoleProfileTransfer = {
    refresh: ensureControls,
    compilePersonaText,
    openPersonaExport: onOpenPersonaExport,
    PERSONA_EXPORT_SECTIONS,
    CONTROL_FIELDS: Array.from(CONTROL_FIELDS),
  };
})();
