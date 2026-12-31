/* Native image materials: explicit album registration, references and wardrobe. */
"use strict";

window.CompanionImageMaterialsPage = (() => {
  const ROLES = [
    ["identity", "身份"], ["co_character", "关联人物"], ["outfit", "穿搭"], ["pose", "姿态"],
    ["scene", "场景"], ["style", "风格"], ["background", "背景"],
    ["continuity", "连续性"], ["edit_source", "编辑源"], ["edit_mask", "编辑遮罩"],
  ];
  const ROLE_LABEL = Object.fromEntries(ROLES);
  const OUTFITS = {"": "不指定", home: "居家服", daily: "日常服", uniform: "制服", formal: "正式礼服", swim: "泳装", custom: "其他"};
  const OUTFIT_LOCKS = {request: "跟随本次要求", reference: "锁定参考图服装"};
  const USAGE_TAGS = [["scenes", "适用场景"], ["times", "适用时间"], ["excluded_scenes", "排除场景"], ["excluded_times", "排除时间"]];
  const SUBJECT_TEXT_USAGE = new Set(["subject_name", "subject_relation"]);
  const QUICK_ROLES = {
    identity: ["identity", "continuity"],
    co_character: ["co_character"],
    outfit: ["outfit", "edit_source"],
    scene: ["scene", "continuity"],
  };
  const defaultUsage = () => ({base_identity: false, outfit_category: "", outfit_lock: "request",
    preferred_scene: "", scenes: [], times: [], excluded_scenes: [], excluded_times: [],
    subject_name: "", subject_aliases: [], subject_relation: ""});
  const MAX_UPLOAD_BYTES = 12 * 1024 * 1024;
  const ERRORS = {
    dashboard_identity_required: "请从已登录的 AstrBot 管理界面打开陪伴小屋。",
    core_access_required: "当前账号没有管理参考素材的权限。",
    bridge_unavailable: "页面还没有接上 AstrBot，请刷新后重试。",
    bridge_timeout: "连接超时，请刷新后重试。",
    staging_not_initialized: "V2 运行实例尚未加载，请先完成账号与会话设置。",
    staging_host_terminated: "插件已经停止，请重新打开管理页面。",
    image_material_request_invalid: "请求信息不完整，请刷新后重新选择素材。",
    generated_album_cursor_invalid: "相册分页已经失效，请刷新相册。",
    generated_image_missing: "请先从当前角色的产出相册选择一张图片。",
    generated_album_thumbnail_invalid: "这张产出图暂时无法预览，请刷新相册。",
    photo_reference_disabled: "参考图功能当前关闭，请先在上方配置中开启。",
    daily_outfit_disabled: "每日穿搭当前关闭，请先在参考素材配置中开启。",
    daily_outfit_image_unavailable: "当前角色没有可用的 Image 生图路线。",
    host_image_limit: "生图后端已出图，但图片超出本地接收上限。请调低工作流输出尺寸或压缩图片后再生成。",
    image_quota_closed: "主动生图额度已关闭。",
    image_quota_exhausted: "今日主动生图额度已用完。",
    wardrobe_disabled: "衣柜当前关闭，请先在上方配置中开启。",
    reference_operation_invalid: "这次登记没有生成有效的操作编号，请重新提交。",
    reference_operation_conflict: "这张图的登记编号已经对应了另一组资料，请重新选择后提交。",
    reference_roles_invalid: "请至少选择一个参考用途。",
    reference_label_invalid: "参考图名称不能超过 120 个字符。",
    reference_upload_too_large: "参考图请控制在 12 MiB 以内。",
    reference_image_type_invalid: "只支持 PNG、JPEG 或 WebP 图片。",
    reference_image_type_mismatch: "图片内容与文件类型不一致，请重新选择。",
    reference_image_invalid: "图片损坏或无法读取，请换一张完整图片。",
    reference_image_animated: "动态图片暂不能登记，请选择静态图片。",
    reference_thumbnail_invalid: "参考图缩略图暂不可读，请刷新后重试。",
    reference_revision_invalid: "参考图已更新，请重新载入后编辑。",
    reference_revision_conflict: "参考图已在其他页面更新，请刷新图库后重试。",
    reference_order_invalid: "图库顺序没有保存，请重新整理后再试。",
    reference_order_conflict: "参考图库已在其他页面更新，请重新读取后再保存顺序。",
    reference_usage_invalid: "使用方式未保存，请核对服装、场景、时间或关联人物信息。",
    reference_asset_missing: "请先选择一条已登记的参考图。",
    reference_scope_invalid: "参考素材只支持已绑定的私聊角色。",
    reference_context_invalid: "当前角色上下文已变化，请刷新后重试。",
    binding_rebound: "绑定对象已经变化，请重新打开当前角色。",
    reference_target_changed: "当前角色或私聊对象已经变化，请刷新后重试。",
    wardrobe_operation_conflict: "这个衣柜编号已经对应另一件衣物，请重新提交。",
    wardrobe_tags_invalid: "标签请用逗号分隔，并保持为文字。",
    wardrobe_reference_invalid: "衣柜图片必须是已登记的穿搭参考图。",
    wardrobe_item_missing: "请先选择一件有效的衣物。",
    invalid_response: "返回的数据不完整，请重新核对。",
    generated_album_purge_preview_stale: "图片或引用已经变化，请重新预览。",
    album_retention_preview_stale: "副本或保留策略已经变化，请重新核对。",
    album_orphan_preview_stale: "文件清单已经变化，请重新扫描。",
  };
  const state = {
    root: null, scope: "", ticket: 0, abort: null,
    inventory: null, inventoryLoading: false, inventoryError: "",
    outfitPhoto: null, outfitError: "", outfitTimer: null, outfitOperation: "",
    album: [], albumCursor: null, albumLoaded: false, albumLoading: false, albumError: "",
    selectedImages: new Set(), albumNotice: "",
    get selectedImage() { return this.selectedImages.size === 1 ? [...this.selectedImages][0] : ""; },
    selectedRoles: new Set(["identity"]), referenceLabel: "", referenceKey: "",
    uploadFile: null, uploadDataUrl: "", uploadLabel: "", uploadRoles: new Set(["identity"]), uploadKey: "",
    searchQuery: "", filterRole: "", editAssetId: "", editRevision: 0, editLabel: "", editRoles: new Set(), editUsage: defaultUsage(),
    galleryBaseOrder: [], galleryDraftOrder: [],
    wardrobeName: "", wardrobeDescription: "", wardrobeTags: "", wardrobeAssetId: "", wardrobeKey: "",
    retention: null, retentionDraft: null, retentionLoaded: false, retentionError: "",
    storageAudit: null, orphanPreview: null, purgePreview: null, retentionEvaluation: null, retentionLoading: false, retentionOpen: false,
    retentionNotice: "", retentionNoticeError: false,
    action: "", notice: "", noticeError: false,
    uploadOpen: false, wardrobeOpen: false, showWithdrawnWardrobe: false,
  };

  const esc = value => String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[char]));
  function formatBytes(value) {
    const bytes = Number(value);
    if (!Number.isFinite(bytes) || bytes <= 0) return "";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10 * 1024 ? 1 : 0)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(bytes < 10 * 1024 * 1024 ? 2 : 1)} MB`;
  }
  function formatMimeLabel(mime) {
    const value = String(mime || "").toLowerCase();
    return ({"image/png": "PNG", "image/jpeg": "JPEG", "image/webp": "WEBP", "image/gif": "GIF"})[value]
      || (value ? value.replace(/^image\//, "").toUpperCase() : "图片");
  }
  function formatAlbumTime(value) {
    if (!value) return "时间未记录";
    const raw = String(value).trim();
    if (!raw) return "时间未记录";
    const time = new Date(raw);
    if (Number.isNaN(time.getTime())) return raw;
    const pad = n => String(n).padStart(2, "0");
    return `${pad(time.getMonth() + 1)}/${pad(time.getDate())} ${pad(time.getHours())}:${pad(time.getMinutes())}`;
  }
  const makeError = code => Object.assign(new Error(ERRORS[code] || "请求没有完成，请刷新后重试。"), {code});
  const product = () => window.CompanionProduct;
  const live = ticket => state.root?.isConnected && ticket === state.ticket
    && state.scope === (product()?.scopeKey?.() || "");
  const role = () => product()?.role?.() || null;
  let albumAutoLoader = null;
  let albumAppendError = false;
  function destroyAlbumAutoLoader() {
    try { albumAutoLoader?.destroy?.(); } catch (_) {}
    albumAutoLoader = null;
  }
  function syncAlbumAutoLoader() {
    const host = state.root?.querySelector?.("[data-im-album-autoscroll]");
    if (!host || !window.CompanionAutoScroll) { destroyAlbumAutoLoader(); return; }
    if (!albumAutoLoader) {
      albumAutoLoader = window.CompanionAutoScroll.mount({
        host,
        hasMore: () => Boolean(state.albumCursor),
        isLoading: () => Boolean(state.albumLoading),
        hasError: () => albumAppendError,
        errorMessage: () => albumAppendError ? (state.albumError || "读取更早的产出失败，已保留已加载图片。") : "",
        loadedCount: () => state.album.length,
        cursor: () => state.albumCursor || "",
        itemLabel: "张",
        manualButtonAttrs: () => ({"data-im-load-more": "", ...(state.albumLoading ? {disabled: ""} : {})}),
        manualButtonLabel: () => state.albumLoading ? "正在读取…" : "读取更早的产出",
        scrollTopTarget: () => state.root?.querySelector?.(".image-materials-album-section"),
        onLoadMore: () => loadAlbum(state.ticket, true),
        onRetry: () => { albumAppendError = false; state.albumError = ""; return loadAlbum(state.ticket, true); },
      });
    } else {
      albumAutoLoader.refresh(host);
    }
  }

  function operationKey(prefix) {
    let value = "";
    try { value = window.crypto?.randomUUID?.() || ""; } catch (_) {}
    if (!value) value = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    return `${prefix}-${value}`;
  }

  function apiPath(suffix = "") {
    const current = product();
    const endpoint = role()?.image_material_api;
    if (!current || !state.scope) throw makeError("reference_scope_invalid");
    if (typeof endpoint !== "string" || !endpoint) throw makeError("image_material_unavailable");
    try { return current.relative(endpoint) + suffix; }
    catch (_) { throw makeError("invalid_response"); }
  }

  function unwrap(response) {
    const current = product();
    if (current?.unwrap) return current.unwrap(response);
    const wrapped = ["ok", "error"].includes(response?.status) && response?.data !== undefined ? response
      : ["ok", "error"].includes(response?.data?.status) && response?.data?.data !== undefined ? response.data : null;
    if (wrapped?.status === "error") throw makeError(wrapped.message);
    const value = wrapped ? wrapped.data : response;
    if (!value || typeof value !== "object" || Array.isArray(value)) throw makeError("invalid_response");
    return value;
  }

  async function request(method, path, body) {
    const current = product();
    const ticket = state.ticket;
    const bridge = current?.bridgeNow?.() || await current?.bridgeFor?.();
    if (!live(ticket)) throw makeError("reference_target_changed");
    if (!bridge) throw makeError("bridge_unavailable");
    try {
      const response = method === "GET" ? await bridge.apiGet(path, body) : await bridge.apiPost(path, body);
      return unwrap(response);
    } catch (error) {
      if (error?.code && ERRORS[error.code]) throw makeError(error.code);
      throw error;
    }
  }

  function errorText(error, fallback) {
    return ERRORS[error?.code] || ERRORS[error?.message] || fallback;
  }

  function settings() {
    return state.inventory?.settings || {};
  }
  function referenceSettings() { return settings().references || null; }
  function wardrobeSettings() { return settings().wardrobe || null; }
  function referencesEnabled() { return referenceSettings()?.enabled === true; }
  function wardrobeEnabled() { return wardrobeSettings()?.enabled === true; }
  function dailyEnabled() {
    return referencesEnabled() && referenceSettings()?.daily_outfit_enabled === true && wardrobeEnabled();
  }
  function activeReferences() {
    return (state.inventory?.references || []).filter(item => item?.state === "active");
  }
  function orderedReferences() {
    const records = activeReferences();
    const byId = new Map(records.map(item => [item.asset_id, item]));
    const ordered = state.galleryDraftOrder.map(id => byId.get(id)).filter(Boolean);
    const included = new Set(ordered.map(item => item.asset_id));
    return ordered.concat(records.filter(item => !included.has(item.asset_id)));
  }
  function galleryIds(value) {
    if (!Array.isArray(value?.references)) throw makeError("invalid_response");
    const ids = value.references.filter(item => item?.state === "active").map(item => item.asset_id);
    if (ids.some(id => typeof id !== "string" || !id) || new Set(ids).size !== ids.length) {
      throw makeError("invalid_response");
    }
    return ids;
  }
  function inventoryDocument(value) {
    if (!Array.isArray(value?.references) || !Array.isArray(value?.wardrobe)
        || !value.settings || typeof value.settings !== "object") throw makeError("invalid_response");
    galleryIds(value);
    return value;
  }
  function orderedInventory(value, ids) {
    const byId = new Map(value.references.map(item => [item.asset_id, item]));
    const active = ids.map(id => byId.get(id)).filter(Boolean);
    return {...value, references: active.concat(value.references.filter(item => item?.state !== "active"))};
  }
  function acceptInventory(value, draftOrder = null) {
    const baseOrder = galleryIds(value);
    const active = new Set(baseOrder);
    const next = draftOrder ? draftOrder.filter(id => active.has(id)) : [...baseOrder];
    const included = new Set(next);
    baseOrder.forEach(id => { if (!included.has(id)) next.push(id); });
    state.inventory = orderedInventory(value, next);
    state.galleryBaseOrder = baseOrder;
    state.galleryDraftOrder = next;
  }
  function matchesReference(item) {
    const query = state.searchQuery.trim().toLocaleLowerCase();
    const label = String(item.label || "").toLocaleLowerCase();
    const roles = item.roles || [];
    const itemUsage = usage(item);
    const subjectTerms = [
      itemUsage.subject_name,
      itemUsage.subject_relation,
      ...(itemUsage.subject_aliases || []),
    ].filter(Boolean).map(value => String(value).toLocaleLowerCase());
    return (!state.filterRole || roles.includes(state.filterRole))
      && (!query || label.includes(query)
        || roles.some(value => (ROLE_LABEL[value] || value).toLocaleLowerCase().includes(query))
        || subjectTerms.some(term => term.includes(query)));
  }
  function galleryOrderDirty() {
    return JSON.stringify(state.galleryDraftOrder) !== JSON.stringify(state.galleryBaseOrder);
  }
  function writesLocked() { return !!state.action || state.inventoryLoading; }
  const icon = name => `<i data-lucide="${name}" aria-hidden="true"></i>`;
  const usage = item => {
    const raw = item?.usage || {};
    return {
      ...defaultUsage(),
      ...raw,
      scenes: Array.isArray(raw.scenes) ? [...raw.scenes] : [],
      times: Array.isArray(raw.times) ? [...raw.times] : [],
      excluded_scenes: Array.isArray(raw.excluded_scenes) ? [...raw.excluded_scenes] : [],
      excluded_times: Array.isArray(raw.excluded_times) ? [...raw.excluded_times] : [],
      subject_name: typeof raw.subject_name === "string" ? raw.subject_name : "",
      subject_aliases: Array.isArray(raw.subject_aliases) ? [...raw.subject_aliases] : [],
      subject_relation: typeof raw.subject_relation === "string" ? raw.subject_relation : "",
    };
  };
  const options = (values, selected) => Object.entries(values).map(([value, label]) => `<option value="${esc(value)}" ${selected === value ? "selected" : ""}>${esc(label)}</option>`).join("");
  function activeWardrobe() {
    return (state.inventory?.wardrobe || []).filter(item => item?.state === "active");
  }
  function withdrawnWardrobe() {
    return (state.inventory?.wardrobe || []).filter(item => item?.state !== "active");
  }
  function withdrawnWardrobeCount() {
    const reported = state.inventory?.wardrobe_counts?.withdrawn;
    const listed = withdrawnWardrobe().length;
    return Number.isInteger(reported) && reported > listed ? reported : listed;
  }

  function setNotice(message, isError = false) {
    state.notice = message || "";
    state.noticeError = !!isError;
  }

  function statusCard(title, body, kind = "empty") {
    return `<div class="image-materials-status image-materials-status--${kind}" role="status"><strong>${esc(title)}</strong>${kind === "error" && body ? `<p>${esc(body)}</p>` : ""}</div>`;
  }

  function renderSettings() {
    if (state.inventoryLoading && !state.inventory) return statusCard("正在读取当前角色", "正在核对参考图、衣柜和每日穿搭的配置。", "loading");
    if (!state.inventory) return "";
    const refs = referenceSettings();
    const wardrobe = wardrobeSettings();
    const refLabel = refs ? (refs.enabled ? "已开启" : "已关闭") : "未读取";
    const wardrobeLabel = wardrobe ? (wardrobe.enabled ? "已开启" : "已关闭") : "未读取";
    const dailyLabel = refs?.daily_outfit_enabled ? "已开启" : "已关闭";
    return `<div class="image-materials-switches" aria-label="素材功能状态">
      <span class="image-materials-switch ${refs?.enabled ? "is-on" : ""}"><b>参考图</b><em>${esc(refLabel)}</em></span>
      <span class="image-materials-switch ${wardrobe?.enabled ? "is-on" : ""}"><b>衣柜</b><em>${esc(wardrobeLabel)}</em></span>
      <span class="image-materials-switch ${refs?.daily_outfit_enabled ? "is-on" : ""}"><b>每日穿搭</b><em>${esc(dailyLabel)}</em></span>
    </div>`;
  }

  const albumSelectionLimit = 24;
  function updateAlbumSelection(ids) {
    state.selectedImages = new Set(ids);
    state.purgePreview = null;
    state.albumNotice = "";
    state.referenceLabel = "";
    state.referenceKey = operationKey("reference");
    state.selectedRoles = new Set(["identity"]);
  }

  function openAlbumLightbox(id) {
    const endpoint = apiPath("/album");
    const items = state.album.filter(item => item.thumbnail).map(item => ({...item, _albumEndpoint: endpoint}));
    const index = items.findIndex(item => item.image_id === id);
    const viewer = window.CompanionOutputPage;
    if (index >= 0 && viewer?.openLightboxList) {
      if (viewer.openLightboxList(items, index) !== false) return;
    } else if (index >= 0 && viewer?.openLightbox) {
      if (viewer.openLightbox(items[index]) !== false) return;
    }
    state.albumNotice = "暂时无法放大预览，请刷新页面后重试。";
    render();
  }

  function renderAlbum() {
    const items = state.album;
    let body = "";
    if (state.albumLoading && !items.length) body = statusCard("正在读取产出相册", "只展示已经治理过的生成图；登记前不会自动成为参考素材。", "loading");
    else if (state.albumError && !items.length) body = statusCard("产出相册暂不可读", state.albumError, "error");
    else if (!state.albumLoaded && !items.length) body = statusCard("等待读取相册", "点击刷新后读取当前角色的已生成图片。", "empty");
    else if (!items.length) body = statusCard("相册里还没有生成图", "先完成一次图像生成，生成图才会出现在这里。", "empty");
    else {
      body = `<div class="image-materials-album-grid">${items.map(item => {
        const selected = state.selectedImages.has(item.image_id);
        const action = item.action ? ` · ${item.action}` : "";
        const timeLabel = formatAlbumTime(item.created_at);
        const titleAttr = item.created_at ? ` title="${esc(item.created_at)}"` : "";
        const disabled = !selected && state.selectedImages.size >= albumSelectionLimit;
        return `<div class="image-materials-album-item${selected ? " is-selected" : ""}">
          <button type="button" class="im-album-select" data-im-select="${esc(item.image_id)}" aria-pressed="${selected}"
              aria-label="选择 ${esc(timeLabel)}" ${disabled || state.action ? "disabled" : ""}>
            <img src="${esc(item.thumbnail)}" alt="" loading="lazy">
            <span class="image-materials-album-meta">
              <b>${selected ? "✓ 已选" : "选择"} · ${esc(item.width || "—")} × ${esc(item.height || "—")}</b>
              <small${titleAttr}>${esc(timeLabel + action)}</small>
            </span>
          </button>
          <button type="button" class="im-album-zoom" data-im-open-album="${esc(item.image_id)}" aria-label="放大查看 ${esc(timeLabel)}">放大</button>
        </div>`;
      }).join("")}`;
      if (window.CompanionAutoScroll) {
        body += `<div class="image-materials-album-loader" data-im-album-autoscroll></div>`;
      } else if (state.albumCursor) {
        body += `<button type="button" class="button small image-materials-load-more" data-im-load-more ${state.albumLoading ? "disabled" : ""}>${state.albumLoading ? "正在读取…" : "读取更早的产出"}</button>`;
      }
      body += "</div>";
    }
    const count = state.selectedImages.size;
    const selection = supportsAlbumCapability("purge") && items.length
      ? `<div class="image-materials-retention-actions">
          <span>已选 ${count} / ${albumSelectionLimit} 张</span>
          ${count ? '<button type="button" class="button small" data-im-clear-selection>取消选择</button>' : ""}
          <span>单选登记参考图，多选批量管理</span>
        </div>` : "";
    return `<section class="image-materials-section image-materials-album-section">
      <header class="image-materials-section-head"><h4>从产出相册登记</h4><button type="button" class="button small" data-im-refresh ${state.albumLoading || state.inventoryLoading || state.action ? "disabled" : ""}>刷新</button></header>
      ${selection}${body}
      ${state.albumNotice ? `<p role="status" class="image-materials-notice">${esc(state.albumNotice)}</p>` : ""}
      ${count <= 1 ? renderReferenceEditor() : ""}
      ${count ? renderPurge() : ""}
    </section>`;
  }

  function renderRoleOptions(prefix, selectedRoles) {
    return ROLES.map(([value, label]) => `<label class="image-materials-role"><input type="checkbox" data-im-${prefix}-role="${value}" ${selectedRoles.has(value) ? "checked" : ""}><span>${label}</span></label>`).join("");
  }

  function renderRoles() {
    return renderRoleOptions("role", state.selectedRoles);
  }

  function renderReferenceEditor() {
    const selected = state.album.find(item => item.image_id === state.selectedImage);
    if (!selected) return statusCard("先选择一张产出图", "选中后可以为它登记参考用途；未登记的相册图片不会参与后续生图。", "empty");
    const disabled = !referencesEnabled() || writesLocked();
    const selectedTime = formatAlbumTime(selected.created_at);
    const selectedTitle = selected.created_at ? ` title="${esc(selected.created_at)}"` : "";
    return `<div class="image-materials-editor image-materials-reference-editor">
      <div class="image-materials-selected"><img src="${esc(selected.thumbnail)}" alt="已选择的产出图"><div><strong>已选择一张产出图</strong><span${selectedTitle}>${esc(selectedTime)}</span></div></div>
      <label class="image-materials-field"><span>名称（可选）</span><input type="text" maxlength="120" data-im-reference-label value="${esc(state.referenceLabel)}" placeholder="例如：春日头像"></label>
      <fieldset class="image-materials-roles"><legend>允许的参考用途</legend><div class="image-materials-role-grid">${renderRoles()}</div></fieldset>
       <button type="button" class="button primary" data-im-register ${disabled || !state.selectedRoles.size ? "disabled" : ""}>${state.action === "register-reference" ? "正在登记…" : "登记为参考素材"}</button>
    </div>`;
  }

  function renderUploadForm() {
    const disabled = !referencesEnabled() || writesLocked();
    const preview = state.uploadDataUrl
      ? `<div class="image-materials-upload-preview"><img src="${esc(state.uploadDataUrl)}" alt="待登记参考图"><span>${esc(state.uploadFile?.name || "已选择图片")}</span></div>`
      : `<div class="image-materials-upload-preview is-empty"><span>选择图片后预览</span></div>`;
    return `<div class="image-materials-upload" id="image-materials-upload"${state.uploadOpen ? "" : " hidden"}>
      ${preview}
      <div class="image-materials-upload-fields">
        <label class="image-materials-field"><span>上传图片</span><input type="file" accept="image/png,image/jpeg,image/webp" data-im-upload-file ${disabled ? "disabled" : ""}></label>
        <label class="image-materials-field"><span>名称（可选）</span><input type="text" maxlength="120" data-im-upload-label value="${esc(state.uploadLabel)}" placeholder="例如：日常形象" ${disabled ? "disabled" : ""}></label>
        <fieldset class="image-materials-roles"><legend>参考用途</legend><div class="image-materials-role-grid">${renderRoleOptions("upload", state.uploadRoles)}</div></fieldset>
        <button type="button" class="button primary" data-im-upload ${disabled || !state.uploadDataUrl || !state.uploadRoles.size ? "disabled" : ""}>${state.action === "upload-reference" ? "正在上传…" : "加入图库"}</button>
      </div>
    </div>`;
  }

  function renderReferenceEdit(item) {
    if (state.editAssetId !== item.asset_id) return "";
    const disabled = !referencesEnabled() || writesLocked();
    const chosen = state.editUsage;
    const hasCoCharacter = state.editRoles.has("co_character");
    const coCharacterLockedBase = hasCoCharacter;
    const baseIdentityDisabled = disabled || coCharacterLockedBase;
    const scenes = Object.fromEntries((state.inventory?.scene_presets || []).map(preset => [preset.id, preset.name]));
    if (chosen.preferred_scene && !scenes[chosen.preferred_scene]) scenes[chosen.preferred_scene] = "已保存场景";
    const coCharacterFields = hasCoCharacter ? `<div class="image-materials-cochar-panel" data-im-cochar-fields>
        <div class="image-materials-cochar-head">
          <strong>${icon("users-round")}<span>关联人物信息</span></strong>
          <small>双人同框按人物名绑定，与主角色严格隔离；默认「跟随本次要求」锁脸不锁衣（可为同一人物上传多张不同场合图）</small>
        </div>
        <div class="image-materials-cochar-grid">
          <label class="image-materials-field"><span>人物姓名</span><input type="text" maxlength="40" data-im-edit-usage="subject_name" value="${esc(chosen.subject_name || "")}" placeholder="例如：林清晏" ${disabled ? "disabled" : ""}></label>
          <label class="image-materials-field"><span>常用称呼 / 别名</span><input type="text" maxlength="340" data-im-edit-usage="subject_aliases" value="${esc((chosen.subject_aliases || []).join("，"))}" placeholder="清晏，阿晏（逗号分隔，最多 8 个）" ${disabled ? "disabled" : ""}></label>
          <label class="image-materials-field"><span>关系备注</span><input type="text" maxlength="40" data-im-edit-usage="subject_relation" value="${esc(chosen.subject_relation || "")}" placeholder="例如：伴侣、挚友、同学" ${disabled ? "disabled" : ""}></label>
        </div>
      </div>` : "";
    return `<div class="image-materials-reference-edit">
      <header class="image-materials-section-head"><h4>${esc(item.label || "参考图")} · 使用方式</h4></header>
      <label class="image-materials-field"><span>名称</span><input type="text" maxlength="120" data-im-edit-label value="${esc(state.editLabel)}" ${disabled ? "disabled" : ""}></label>
      <label class="image-materials-base-toggle${coCharacterLockedBase ? " is-locked" : ""}"${coCharacterLockedBase ? ' title="关联人物素材不可设为主角色的基础身份参考"' : ""}><input type="checkbox" data-im-edit-usage="base_identity" ${chosen.base_identity && !coCharacterLockedBase ? "checked" : ""} ${baseIdentityDisabled ? "disabled" : ""}><span>基础身份参考</span>${coCharacterLockedBase ? '<em class="image-materials-base-hint">关联人物不作为主角色身份锚点</em>' : ""}</label>
      <fieldset class="image-materials-roles"><legend>参考用途</legend><div class="image-materials-role-grid">${renderRoleOptions("edit", state.editRoles)}</div></fieldset>
      <div class="image-materials-quick-roles"><button type="button" class="button small" data-im-quick-roles="identity" ${disabled ? "disabled" : ""}>${icon("user-round")}身份锚点</button><button type="button" class="button small" data-im-quick-roles="co_character" ${disabled ? "disabled" : ""}>${icon("users-round")}关联人物</button><button type="button" class="button small" data-im-quick-roles="outfit" ${disabled ? "disabled" : ""}>${icon("shirt")}换衣底图</button><button type="button" class="button small" data-im-quick-roles="scene" ${disabled ? "disabled" : ""}>${icon("image")}场景延续</button></div>
      ${coCharacterFields}
      <div class="image-materials-usage-choices">
        <label class="image-materials-field"><span>服装类别</span><select data-im-edit-usage="outfit_category" ${disabled ? "disabled" : ""}>${options(OUTFITS, chosen.outfit_category)}</select></label>
        <label class="image-materials-field"><span>默认服装锁</span><select data-im-edit-usage="outfit_lock" ${disabled ? "disabled" : ""}>${options(OUTFIT_LOCKS, chosen.outfit_lock)}</select></label>
        <label class="image-materials-field"><span>首选场景预设</span><select data-im-edit-usage="preferred_scene" ${disabled ? "disabled" : ""}>${options({"": "不指定", ...scenes}, chosen.preferred_scene)}</select></label>
      </div>
      <div class="image-materials-form-grid">${USAGE_TAGS.map(([key, label]) => `<label class="image-materials-field"><span>${label}</span><input type="text" maxlength="1295" data-im-edit-usage="${key}" value="${esc(chosen[key].join("，"))}" ${disabled ? "disabled" : ""}></label>`).join("")}</div>
      <div class="image-materials-gallery-actions"><button type="button" class="button small primary" data-im-save-ref="${esc(item.asset_id)}" ${disabled || !state.editRoles.size ? "disabled" : ""}>${state.action === "edit-reference" ? "正在保存…" : "保存"}</button><button type="button" class="button small" data-im-cancel-edit>取消</button></div>
    </div>`;
  }

  function renderReferenceList() {
    const records = orderedReferences();
    const filtered = records.filter(matchesReference);
    const cards = filtered.map((item, visibleIndex) => {
      const roles = (item.roles || []).map(value => ROLE_LABEL[value] || value).join("、") || "未声明用途";
      const label = item.label || "未命名参考图";
      const itemUsage = usage(item);
      const isCoChar = (item.roles || []).includes("co_character");
      const coCharName = itemUsage.subject_name || "";
      const coCharRelation = itemUsage.subject_relation || "";
      const coCharBadge = isCoChar
        ? `<span class="image-materials-cochar-badge" data-im-cochar-badge>${icon("users-round")}<span class="image-materials-cochar-badge-text">${esc(coCharName ? `关联人物 · ${coCharName}` : "关联人物")}</span>${coCharRelation ? `<em class="image-materials-cochar-badge-rel">${esc(coCharRelation)}</em>` : ""}</span>`
        : "";
      const image = item.thumbnail
        ? `<img src="${esc(item.thumbnail)}" alt="${esc(label)}" loading="lazy"><span class="image-materials-outfit-zoom" aria-hidden="true">${icon("zoom-in")}<span>查看原图</span></span>`
        : `<div class="image-materials-gallery-placeholder" role="img" aria-label="没有可用预览">预览不可用</div>`;
      const metaSpecs = [
        formatMimeLabel(item.mime_type),
        item.width && item.height ? `${item.width} × ${item.height}` : "",
        formatBytes(item.size_bytes),
      ].filter(Boolean).join(" · ") || "图片";
      return `<article class="image-materials-gallery-card${state.editAssetId === item.asset_id ? " is-selected" : ""}" data-im-reference-card="${esc(item.asset_id)}">
        <button type="button" class="image-materials-gallery-image" data-im-open-ref="${esc(item.asset_id)}" aria-label="放大查看 ${esc(label)}" title="${item.thumbnail ? "点击放大查看高清原图" : "预览不可用"}"${item.thumbnail ? "" : " disabled"}>${image}</button>
        <div class="image-materials-gallery-copy"><strong>${esc(label)}</strong>${coCharBadge}<span>${esc(roles)}</span><small>${esc(metaSpecs)}</small></div>
        <div class="image-materials-gallery-actions"><div class="image-materials-gallery-order"><button type="button" class="output-icon-button" data-im-move-ref="up" data-im-asset="${esc(item.asset_id)}" aria-label="上移${esc(item.label || "参考图")}" title="上移" ${state.action || visibleIndex <= 0 ? "disabled" : ""}>${icon("arrow-up")}</button><button type="button" class="output-icon-button" data-im-move-ref="down" data-im-asset="${esc(item.asset_id)}" aria-label="下移${esc(item.label || "参考图")}" title="下移" ${state.action || visibleIndex >= filtered.length - 1 ? "disabled" : ""}>${icon("arrow-down")}</button></div><button type="button" class="button small" data-im-edit-ref="${esc(item.asset_id)}" ${writesLocked() ? "disabled" : ""}>使用方式</button><button type="button" class="button small danger" data-im-withdraw-ref="${esc(item.asset_id)}" data-im-revision="${esc(item.revision || 1)}" ${writesLocked() ? "disabled" : ""}>撤回</button></div>
      </article>`;
    }).join("");
    const empty = !records.length
      ? statusCard("图库还是空的", "上传一张图片，或从产出相册登记现有图片。", "empty")
      : statusCard("没有匹配的参考图", "调整搜索内容或用途筛选。", "empty");
    const isMainIdentity = item => (item.roles || []).includes("identity") && !(item.roles || []).includes("co_character");
    const base = records.find(item => isMainIdentity(item) && usage(item).base_identity);
    const identity = base || records.find(isMainIdentity);
    const basePreview = base?.thumbnail ? `<img src="${esc(base.thumbnail)}" alt="基础身份参考">` : icon("user-round");
    const baseRow = `<div class="image-materials-base-reference"><div class="image-materials-base-preview">${basePreview}</div><strong>${base ? `基础身份参考 · ${esc(base.label || "未命名参考图")}` : "基础身份参考未设置"}</strong><button type="button" class="button small" data-im-edit-ref="${esc(identity?.asset_id || "")}" ${!identity || writesLocked() ? "disabled" : ""}>配置使用方式</button></div>`;
    return `<div class="image-materials-gallery-tools">
      <label class="image-materials-field"><span class="image-materials-sr-only">搜索名称或用途</span><input type="search" data-im-search value="${esc(state.searchQuery)}" placeholder="搜索名称或用途" autocomplete="off"></label>
      <label class="image-materials-field"><span>用途</span><select data-im-filter-role><option value="">全部用途</option>${ROLES.map(([value, label]) => `<option value="${value}" ${state.filterRole === value ? "selected" : ""}>${label}</option>`).join("")}</select></label>
      <span class="image-materials-count">${filtered.length} / ${records.length}${galleryOrderDirty() ? " · 顺序未保存" : ""}</span>
    </div>${baseRow}${filtered.length ? `<div class="image-materials-gallery-grid">${cards}</div>` : empty}${renderReferenceEdit(records.find(item => item.asset_id === state.editAssetId) || {})}`;
  }

  function renderWardrobeForm() {
    const refs = activeReferences().filter(item => (item.roles || []).includes("outfit"));
    const disabled = !wardrobeEnabled() || writesLocked();
    return `<div class="image-materials-editor image-materials-wardrobe-editor" id="image-materials-wardrobe-add"${state.wardrobeOpen ? "" : " hidden"}>
      <div class="image-materials-form-heading"><div><h5>新增衣柜条目</h5></div></div>
      <div class="image-materials-form-grid">
        <label class="image-materials-field"><span>名称</span><input type="text" maxlength="120" data-im-wardrobe-name value="${esc(state.wardrobeName)}" placeholder="例如：米白针织衫"></label>
        <label class="image-materials-field"><span>标签</span><input type="text" maxlength="640" data-im-wardrobe-tags value="${esc(state.wardrobeTags)}" placeholder="针织，浅色，日常"></label>
      </div>
      <label class="image-materials-field"><span>描述（可选）</span><textarea maxlength="2000" rows="3" data-im-wardrobe-description placeholder="记录材质、版型或适合的场合">${esc(state.wardrobeDescription)}</textarea></label>
      <label class="image-materials-field"><span>关联穿搭参考图（可选）</span><select data-im-wardrobe-asset><option value="">不关联图片</option>${refs.map((item, index) => `<option value="${esc(item.asset_id)}" ${state.wardrobeAssetId === item.asset_id ? "selected" : ""}>${esc(item.label || `穿搭参考图 ${index + 1}`)}</option>`).join("")}</select></label>
      <button type="button" class="button primary" data-im-wardrobe-submit ${disabled || !state.wardrobeName.trim() ? "disabled" : ""}>${state.action === "register-wardrobe" ? "正在保存…" : "加入衣柜"}</button>
    </div>`;
  }

  function renderWardrobeItem(item, daily) {
    const active = item.state === "active";
    const selected = daily?.item_id === item.item_id;
    return `<li class="image-materials-record ${active ? "" : "is-withdrawn"}${selected ? " is-daily" : ""}"><div><strong>${esc(item.name || "未命名衣物")}</strong><span>${esc((item.tags || []).join("、") || item.description || "未填写描述")}${item.asset_id ? " · 已关联图片" : ""}</span></div><div class="image-materials-record-action">${active && dailyEnabled() ? `<button type="button" class="button small" data-im-daily="${esc(item.item_id)}" ${writesLocked() || selected ? "disabled" : ""}>${state.action === "daily-" + item.item_id ? "正在选择…" : selected ? "今日参考" : "设为今日参考"}</button>` : ""}${active ? `<button type="button" class="button small danger" data-im-withdraw-wardrobe="${esc(item.item_id)}" ${writesLocked() ? "disabled" : ""}>撤回</button>` : ""}${!active ? "<em>已撤回</em>" : ""}</div></li>`;
  }

  function renderWardrobeList() {
    const active = activeWardrobe();
    const withdrawn = withdrawnWardrobe();
    const daily = state.inventory?.daily_outfit;
    if (!active.length && !withdrawn.length) return statusCard("衣柜还是空的", "", "empty");
    const activeBlock = active.length
      ? `<ul class="image-materials-record-list image-materials-wardrobe-list">${active.map(item => renderWardrobeItem(item, daily)).join("")}</ul>`
      : statusCard("衣柜里还没有生效衣物", "已撤回的衣物默认折叠收纳，点击上方按钮即可展开查看。", "empty");
    const withdrawnBlock = state.showWithdrawnWardrobe && withdrawn.length
      ? `<div class="image-materials-withdrawn-group"><h5 class="image-materials-withdrawn-title">已撤回衣物（${withdrawn.length}）</h5><ul class="image-materials-record-list image-materials-wardrobe-list is-withdrawn-list">${withdrawn.map(item => renderWardrobeItem(item, daily)).join("")}</ul></div>`
      : "";
    return activeBlock + withdrawnBlock;
  }

  const outfitInProgress = value => ["created", "admitted", "running", "retry_scheduled", "cancelling"].includes(value?.state);

  function renderOutfitPhoto() {
    const value = state.outfitPhoto, photo = value?.photo;
    const enabled = referenceSettings()?.daily_outfit_enabled === true;
    const working = state.action === "generate-outfit" || outfitInProgress(value);
    const thumbnail = typeof photo?.thumbnail === "string" && photo.thumbnail.startsWith("data:image/jpeg;base64,")
      ? photo.thumbnail : "";
    const status = state.outfitError || (working ? "正在生成穿搭图…" : !state.inventory ? "正在读取设置…"
      : !enabled ? "每日穿搭图已关闭" : !value ? "正在读取今日穿搭…"
        : value.state === "uncertain" ? "上次生图结果待确认" : ["failed", "expired", "cancelled", "dead_letter"].includes(value.state)
          ? ERRORS[value.code] || "这次穿搭图没有生成" : thumbnail ? "" : photo ? "今日穿搭图暂不可预览" : "今天还没有穿搭图");
    const weather = photo?.weather;
    const weatherText = weather ? [weather.role_location, weather.condition, `${weather.temperature_c}°C`].join(" · ") : "";
    const outfitTip = photo?.filename ? `点击查看高清原图（${photo.filename}）` : "点击放大查看高清原图";
    return `<header class="image-materials-section-head"><h4>每日穿搭图</h4>
      <button type="button" class="button small primary" data-im-generate-outfit ${!enabled || !value || working || state.action ? "disabled" : ""}>
        <i data-lucide="${thumbnail ? "refresh-cw" : "image-plus"}" aria-hidden="true"></i>${thumbnail ? "重新生成" : "生成今日穿搭"}</button></header>
      ${thumbnail ? `<div class="image-materials-outfit-body"><button type="button" class="image-materials-outfit-trigger" data-im-open-outfit aria-label="放大查看今日穿搭原图" title="${esc(outfitTip)}"><img src="${esc(thumbnail)}" alt="今日角色穿搭图"><span class="image-materials-outfit-zoom" aria-hidden="true">${icon("zoom-in")}<span>查看原图</span></span></button><dl>
        <div><dt>日期</dt><dd>${esc(value.local_date)}</dd></div>
        ${weatherText ? `<div><dt>天气</dt><dd>${esc(weatherText)}</dd></div>` : ""}
        ${photo.activities?.length ? `<div><dt>当日安排</dt><dd>${esc(photo.activities.join("、"))}</dd></div>` : ""}
      </dl></div>` : ""}
      <p role="status" class="image-materials-outfit-status" ${status ? "" : "hidden"}>${esc(status)}</p>`;
  }

  function openReferenceLightbox(assetId) {
    const visible = orderedReferences().filter(matchesReference).filter(item => Boolean(item.thumbnail));
    if (!visible.length) return;
    let endpoint = "";
    try { endpoint = apiPath("/references/image"); } catch {}
    const items = visible.map(item => ({
      _kind: "reference",
      image_id: `ref:${item.asset_id}`,
      asset_id: item.asset_id,
      _queryId: item.asset_id,
      _imageEndpoint: endpoint,
      _imageQueryParam: "asset_id",
      label: item.label || "未命名参考图",
      filename: item.label ? `${item.label}.${(formatMimeLabel(item.mime_type) || "png").toLowerCase().replace("jpeg", "jpg")}` : "",
      mime_type: item.mime_type || "",
      width: item.width ?? null,
      height: item.height ?? null,
      size_bytes: item.size_bytes ?? null,
      roles: Array.isArray(item.roles) ? item.roles : [],
      usage: usage(item),
      created_at: item.created_at || "",
      thumbnail: item.thumbnail,
      _onEdit: writesLocked() ? null : id => {
        beginReferenceEdit(id);
        const editor = state.root?.querySelector?.(".image-materials-reference-edit");
        editor?.scrollIntoView?.({behavior: "smooth", block: "nearest"});
      },
    }));
    const startIndex = Math.max(0, items.findIndex(item => item.asset_id === assetId));
    if (window.CompanionOutputPage?.openLightboxList) {
      window.CompanionOutputPage.openLightboxList(items, startIndex);
    } else {
      window.CompanionOutputPage?.openLightbox?.(items[startIndex]);
    }
  }

  function openOutfitLightbox() {
    const value = state.outfitPhoto, photo = value?.photo;
    const thumbnail = typeof photo?.thumbnail === "string" && photo.thumbnail.startsWith("data:image/jpeg;base64,")
      ? photo.thumbnail : "";
    if (!thumbnail) return;
    let albumBase = "";
    try {
      if (photo.image_id) albumBase = apiPath("/album");
    } catch {}
    const localDate = photo.local_date || value.local_date || "";
    const fallbackName = `daily-outfit-${localDate || "today"}.png`;
    window.CompanionOutputPage?.openLightbox?.({
      image_id: photo.image_id || `wardrobe-outfit-preview:${localDate || "today"}`,
      filename: photo.filename || fallbackName,
      mime_type: photo.mime_type || "",
      width: photo.width ?? null,
      height: photo.height ?? null,
      size_bytes: photo.size_bytes ?? null,
      created_at: photo.created_at || "",
      action: "wardrobe.outfit",
      local_date: localDate,
      weather: photo.weather || null,
      activities: Array.isArray(photo.activities) ? photo.activities : [],
      generation_prompt: photo.generation_prompt,
      thumbnail,
      _albumEndpoint: albumBase,
    });
  }

  function paintOutfitPhoto() {
    const root = state.root?.querySelector("[data-im-outfit-photo]");
    if (root) {
      root.innerHTML = renderOutfitPhoto();
      { const _n = [...(root.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; window.lucide?.createIcons?.({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
    }
  }

  async function loadOutfitPhoto(ticket) {
    if (!live(ticket)) return;
    clearTimeout(state.outfitTimer);
    const wasWorking = outfitInProgress(state.outfitPhoto) || state.action === "generate-outfit";
    try {
      const value = await request("GET", apiPath("/daily-outfit/photo"));
      if (!live(ticket)) return;
      if (typeof value.state !== "string" || typeof value.local_date !== "string") throw makeError("invalid_response");
      state.outfitPhoto = value; state.outfitError = "";
      if (outfitInProgress(value)) state.outfitTimer = setTimeout(() => loadOutfitPhoto(ticket), 2200);
      else if (wasWorking && value.state === "succeeded") window.CompanionOutputPage?.refreshAlbum?.();
    } catch (error) {
      if (live(ticket)) {
        state.outfitError = errorText(error, "今日穿搭图暂不可读。");
        if (outfitInProgress(state.outfitPhoto)) state.outfitTimer = setTimeout(() => loadOutfitPhoto(ticket), 4000);
      }
    }
    if (live(ticket)) paintOutfitPhoto();
  }

  async function generateOutfitPhoto() {
    if (!referenceSettings()?.daily_outfit_enabled || state.action || outfitInProgress(state.outfitPhoto)) return;
    const ticket = state.ticket;
    state.outfitOperation ||= operationKey("outfit-photo");
    state.action = "generate-outfit"; state.outfitError = ""; render();
    try {
      await request("POST", apiPath("/daily-outfit/generate"), {operation_key: state.outfitOperation});
      if (live(ticket)) {
        state.outfitOperation = "";
        await loadOutfitPhoto(ticket);
      }
    } catch (error) {
      if (live(ticket)) state.outfitError = errorText(error, "穿搭图未能开始生成，请重试。");
    } finally {
      if (live(ticket)) { state.action = ""; render(); }
    }
  }

  function supportsAlbumCapability(name) {
    return live(state.ticket) && state.inventory ? state.inventory.album_capabilities?.[name] === true : null;
  }

  const storeLabels = {conversation_images:"会话图片", generated_album:"浏览副本", native_v2:"原生图库"};
  const isCount = n => Number.isSafeInteger(n) && n >= 0;
  const validToken = token => typeof token === "string" && /^[0-9a-f]{64}$/.test(token);
  const bytesLabel = n => isCount(n) ? formatBytes(n) || "0 B" : "暂无法核对";
  const fields = ["enabled", "scheduled", "max_age_days", "max_images"];
  const validPolicy = p => typeof p?.enabled === "boolean" && typeof p?.scheduled === "boolean"
    && isCount(p.max_age_days) && p.max_age_days <= 3650 && isCount(p.max_images) && p.max_images <= 50000;
  const retentionDirty = () => Boolean(state.retentionDraft && fields.some(k => state.retentionDraft[k] !== state.retention?.[k]));
  function defaultRetention() {
    return {enabled:false, scheduled:false, max_age_days:0, max_images:0};
  }

  function checkedStores(data, countKey, bytesKey, total, bytes) {
    if (!isCount(total) || !isCount(bytes)) return false;
    const rows = Object.keys(storeLabels).map(key => data?.stores?.[key]);
    return rows.every(row => isCount(row?.[countKey]) && isCount(row?.[bytesKey]))
      && rows.reduce((n, row) => n + row[countKey], 0) === total
      && rows.reduce((n, row) => n + row[bytesKey], 0) === bytes;
  }

  function renderStores(data, preview = false) {
    return `<div class="image-materials-storage-grid">${Object.entries(storeLabels).map(([key, label]) => {
      const row = data.stores[key];
      return `<div><small>${label}</small><strong>${preview ? row.files : row.total_files} 个</strong>
        <span>${bytesLabel(preview ? row.bytes : row.total_bytes)}</span></div>`;
    }).join("")}</div>`;
  }

  const protectionReasons = {
    referenced_by_qzone: "QQ 空间动态正在使用，请到 QQ 空间核对关联动态。",
    referenced_by_role_asset: "已登记为参考素材，请先在上方参考图库撤回对应素材。",
    referenced_by_daily_outfit: "今日穿搭正在使用，可在穿搭更新后再试。",
  };

  function renderPurge() {
    if (!supportsAlbumCapability("purge")) return "";
    const preview = state.purgePreview;
    const removable = preview?.purgeable_ids.length || 0;
    const reasons = new Map((preview?.protected || []).map(item => [item.image_id, protectionReasons[item.reason]]));
    const rows = preview ? state.album.filter(item => state.selectedImages.has(item.image_id)).map(item => {
      const message = preview.purgeable_ids.includes(item.image_id)
        ? "可永久删除" : reasons.get(item.image_id) || "记录已变化或无法核对，保留原图。";
      return `<li><img src="${esc(item.thumbnail)}" alt=""><span>${esc(formatAlbumTime(item.created_at))} · ${esc(message)}</span></li>`;
    }).join("") : "";
    const disabled = state.action || state.albumLoading ? "disabled" : "";
    return `<div class="image-materials-purge">
      <p>隐藏会保留原图。永久删除前可逐张核对引用，共享文件会保留。</p>
      <div class="image-materials-retention-actions">
        <button type="button" class="button small" data-im-hide-selected ${disabled}>只隐藏</button>
        <button type="button" class="button small" data-im-purge-preview ${disabled}>预览永久删除</button>
      </div>
      ${preview ? `<div class="image-materials-retention-preview" role="status">
        <strong>${removable ? `将永久删除 ${removable} 张图片，无法撤销` : "所选图片均已保留"}</strong>
        <ul class="im-purge-list">${rows}</ul>
        ${removable ? renderStores(preview, true) : ""}
        ${removable ? `<span>预计释放 ${bytesLabel(preview.reclaimable_bytes)}。共享文件将保留 ${esc(preview.stores.conversation_images.shared_retained || 0)} 个。</span>` : ""}
        <div class="image-materials-retention-actions">
          <button type="button" class="button small" data-im-purge-cancel ${disabled}>取消</button>
          ${removable ? `<button type="button" class="button small danger" data-im-purge-confirm ${disabled}>确认永久删除</button>` : ""}
        </div></div>` : ""}
      </div>`;
  }

  async function manageImage(action, resume = null) {
    const ticket = state.ticket;
    if (state.action || !live(ticket) || !supportsAlbumCapability("purge")) return;
    const ids = resume?.image_ids || [...state.selectedImages];
    if (!resume && ids.some(id => !state.album.some(item => item.image_id === id))) return;
    const token = resume?.confirmation_token || state.purgePreview?.confirmation_token;
    if (action === "purge" && (!validToken(token) || (!resume && !state.purgePreview?.purgeable_ids.length))) return;
    if (!Array.isArray(ids) || !ids.length || ids.length > albumSelectionLimit || ids.some(id => typeof id !== "string" || !id)) return;
    state.albumNotice = "";
    state.action = action; state.purgePreview = null; state.orphanPreview = null; render();
    try {
      const result = await request("POST", apiPath("/album/" + action), {
        image_ids:ids, ...(action === "purge" ? {confirmation_token:token} : {}),
      });
      if (!live(ticket)) return;
      if (action === "purge/preview") {
        const count = Object.keys(storeLabels).reduce((n, key) => n + result.stores?.[key]?.files, 0);
        if (result.mode === "pending") {
          state.albumNotice = "这批图片有未完成的清理，请在相册存储中继续。";
          await loadRetention(ticket);
          return;
        }
        const classified = [...result.purgeable_ids, ...result.protected.map(item => item.image_id), ...result.missing_ids];
        if (result.mode !== "preview" || classified.length !== ids.length || !ids.every(id => classified.includes(id))
            || (result.purgeable_ids.length && !validToken(result.confirmation_token))
            || !checkedStores(result,"files","bytes",count,result.reclaimable_bytes)) throw makeError("invalid_response");
        state.purgePreview = result;
        return;
      }
      const removed = action === "hide" ? ids : result.purged_ids;
      if (!Array.isArray(removed) || removed.some(id => !ids.includes(id))) throw makeError("invalid_response");
      state.album = state.album.filter(item => !removed.includes(item.image_id));
      updateAlbumSelection([...state.selectedImages].filter(id => !removed.includes(id)));
      if (action === "hide") state.albumNotice = `已隐藏 ${removed.length} 张，原图仍保留。`;
      else if (result.mode === "purged" && isCount(result.reclaimed_bytes))
        state.albumNotice = `已删除 ${removed.length} 张，实际释放 ${bytesLabel(result.reclaimed_bytes)}。保留 ${ids.length - removed.length} 张。`;
      else state.albumNotice = "记录已处理，请在相册存储中继续核对剩余文件。";
      state.retentionEvaluation = null;
      window.CompanionOutputPage?.forgetAlbumItems?.(apiPath("/album"), removed);
      if (!state.album.length && state.albumCursor) await loadAlbum(ticket, true);
      if (live(ticket)) await loadRetention(ticket);
    } catch (error) {
      if (live(ticket)) state.albumNotice = errorText(error, "未能核对当前图片，请刷新后重新预览。");
    } finally {
      if (live(ticket)) {state.action = ""; render();}
    }
  }

  function renderRetentionSection() {
    if (!supportsAlbumCapability("retention")) return "";
    const draft = state.retentionDraft || defaultRetention();
    const busy = Boolean(state.action) || state.retentionLoading;
    const disabled = busy || !state.retentionLoaded ? "disabled" : "";
    const dirty = retentionDirty();
    const audit = state.storageAudit;
    const preview = state.orphanPreview;
    const evaluation = state.retentionEvaluation;
    const canApply = !dirty && draft.enabled && evaluation?.eligible_files > 0
      && isCount(evaluation.eligible_files) && isCount(evaluation.reclaimable_bytes) && validToken(evaluation.confirmation_token);
    const previous = state.root?.querySelector?.(".image-materials-retention");
    const openAttr = previous ? (previous.open ? " open" : "") : state.retentionOpen ? " open"
      : window.CompanionCollapsibleState?.openAttr?.("image-materials.album-retention", false) || "";
    const status = !state.retentionLoaded ? "展开核对" : dirty ? "待保存" : !draft.enabled ? "保留全部副本"
      : draft.scheduled ? "已启用定期回收" : "仅手动回收";
    const summary = audit?.complete && checkedStores(audit, "total_files", "total_bytes", audit.totals?.files, audit.totals?.bytes)
      && checkedStores(audit, "orphan_files", "orphan_bytes", audit.totals?.orphan_files, audit.totals?.orphan_bytes);
    return `<details class="image-materials-retention" data-im-section="retention" data-collapsible-id="image-materials.album-retention"${openAttr}>
      <summary class="image-materials-section-head" data-im-retention-summary><span>相册保留与存储清理</span><span class="image-materials-count">${status}</span></summary>
      <div class="image-materials-retention-body">
        ${state.retentionError ? `<p class="image-materials-notice is-error" role="alert">暂时无法核对保留策略，请重试。</p>` : ""}
        ${state.retentionNotice ? `<div class="image-materials-notice ${state.retentionNoticeError ? "is-error" : ""}" role="status">${esc(state.retentionNotice)}</div>` : ""}
        ${summary ? `<p>共 ${audit.totals.files} 个文件，使用 ${bytesLabel(audit.totals.bytes)}。未引用文件 ${audit.totals.orphan_files} 个。</p>${renderStores(audit)}`
          : `<p role="status">${state.retentionLoading ? "正在核对三个存储区…" : "部分存储区暂时无法核对，已保留文件。"}</p>`}
        ${(Array.isArray(audit?.pending_purges) ? audit.pending_purges : []).map((job, i) =>
          validToken(job.confirmation_token) && Array.isArray(job.image_ids)
            ? `<button type="button" class="button small" data-im-resume="${i}" ${busy ? "disabled" : ""}>继续上次已确认的清理（${job.image_ids.length} 条）</button>` : "").join("")}
        <h4>浏览副本保留策略</h4>
        <p>只处理当前角色由插件同步且未编辑的浏览副本。会话原图、原生图库、启用中的参考图和当日穿搭不会被这项策略删除。已回收的副本不会重复同步。</p>
        <div class="image-materials-retention-grid">
          <label class="image-materials-retention-switch"><input type="checkbox" data-im-retention-field="enabled" data-wb-field="enabled" data-search-key="album.retention.enabled" ${draft.enabled ? "checked" : ""} ${disabled}>启用保留策略</label>
          ${supportsAlbumCapability("scheduled_retention") ? `<label class="image-materials-retention-switch"><input type="checkbox" data-im-retention-field="scheduled" data-wb-field="scheduled" data-search-key="album.retention.scheduled" ${draft.scheduled ? "checked" : ""} ${disabled || (!draft.enabled ? "disabled" : "")}>定期回收副本（首次至少等 24 小时）</label>` : ""}
          ${[["max_age_days","最多保留天数",3650],["max_images","最多保留张数",50000]].map(([key,label,max]) =>
            `<label class="image-materials-retention-field"><span>${label}（0 表示不限）</span><input type="number" min="0" max="${max}" step="1" data-im-retention-field="${key}" data-wb-field="${key}" data-search-key="album.retention.${key}" value="${esc(draft[key])}" ${disabled}></label>`).join("")}
        </div>
        <div class="image-materials-retention-actions">
          <button type="button" class="button small primary" data-im-retention-save ${disabled || (!dirty ? "disabled" : "")}>保存并预览</button>
          <button type="button" class="button small" data-im-retention-reload ${busy ? "disabled" : ""}>重新核对</button>
        </div>
        ${canApply ? `<div class="image-materials-retention-preview"><span>将回收 ${evaluation.eligible_files} 个浏览副本，预计释放 ${bytesLabel(evaluation.reclaimable_bytes)}。</span>
          <button type="button" class="button small danger" data-im-retention-apply ${disabled}>确认回收副本</button></div>` : ""}
        ${supportsAlbumCapability("orphans") ? `<h4>未引用文件</h4><p>扫描当前角色的浏览副本和整套安装的共享图库。只隐藏的图片会保留。</p>
          <div class="image-materials-retention-actions"><button type="button" class="button small" data-im-orphans-preview data-search-key="album.retention.orphans" ${busy || !summary ? "disabled" : ""}>扫描孤儿图片</button></div>` : ""}
        ${preview && summary ? `<div class="image-materials-retention-preview" role="status"><span>找到 ${preview.orphan_files} 个未引用文件，预计释放 ${bytesLabel(preview.reclaimable_bytes)}。</span>
          ${renderStores(preview, true)}<button type="button" class="button small danger" data-im-orphans-cleanup ${busy ? "disabled" : ""}>确认清理孤儿图片</button></div>` : ""}
      </div>
    </details>`;
  }

  async function loadRetention(ticket) {
    if (!live(ticket) || !supportsAlbumCapability("retention") || state.retentionLoading) return;
    state.retentionLoading = true;
    state.orphanPreview = null; state.retentionEvaluation = null;
    const dirty = retentionDirty();
    try {
      const [settings, audit] = await Promise.allSettled([
        request("GET", apiPath("/album/retention")),
        request("GET", apiPath("/album/storage-audit")),
      ]);
      if (!live(ticket)) return;
      state.storageAudit = audit.value || null;
      if (!validPolicy(settings.value?.policy)) throw makeError("invalid_response");
      const preserve = dirty || retentionDirty();
      state.retention = settings.value.policy;
      if (!preserve) state.retentionDraft = {...state.retention};
      state.retentionLoaded = true; state.retentionError = "";
      state.retentionEvaluation = settings.value.evaluation;
    } catch (error) {
      if (live(ticket)) {state.retentionLoaded = false;state.retentionError = error?.code || "unavailable";}
    } finally {
      if (live(ticket)) {state.retentionLoading = false;render();}
    }
  }

  async function saveRetention({applyNow = false} = {}) {
    const ticket = state.ticket;
    if (!live(ticket) || state.action || !state.retentionLoaded || state.retentionLoading) return;
    const draft = state.retentionDraft;
    const evaluation = state.retentionEvaluation;
    if (applyNow && (retentionDirty() || !isCount(evaluation?.eligible_files) || !evaluation.eligible_files
        || !isCount(evaluation.reclaimable_bytes) || !validToken(evaluation.confirmation_token))) return;
    if (!validPolicy(draft)) {
      state.retentionNotice = "天数请输入 0 至 3650 的整数，张数请输入 0 至 50000 的整数。";
      state.retentionNoticeError = true;render();return;
    }
    state.action = applyNow ? "apply-retention" : "save-retention";
    state.retentionNotice = "";state.retentionNoticeError = false;
    state.orphanPreview = null;state.retentionEvaluation = null;render();
    try {
      const result = await request("POST", apiPath("/album/retention"), applyNow
        ? {apply_now:true, confirmation_token:evaluation.confirmation_token}
        : {...draft, apply_now:false});
      if (!live(ticket)) return;
      if (!validPolicy(result.policy)) throw makeError("invalid_response");
      state.retention = result.policy;
      state.retentionDraft = {...result.policy};
      if (!applyNow) {
        state.retentionEvaluation = result.evaluation;
        state.retentionNotice = result.evaluation?.eligible_files === 0
          ? "策略已保存，本次没有可回收的副本。" : "策略已保存，请核对预览。";
      } else {
        const done = result.evaluation;
        if (!isCount(done?.removed_files) || !isCount(done?.reclaimed_bytes)) throw makeError("invalid_response");
        state.retentionNotice = `已回收 ${done.removed_files} 个副本，释放 ${bytesLabel(done.reclaimed_bytes)}。`
          + (done.mode === "partial" ? "另有文件因状态变化而保留。" : "");
        await loadRetention(ticket);
      }
    } catch (error) {
      if (live(ticket)) {
        state.retentionNotice = errorText(error, "无法确认执行结果，请重新核对。");
        state.retentionNoticeError = true;
      }
    } finally {
      if (live(ticket)) {state.action = "";render();}
    }
  }

  async function orphans(confirm = false) {
    const ticket = state.ticket;
    const token = state.orphanPreview?.confirmation_token;
    if (!live(ticket) || state.action || state.retentionLoading || !supportsAlbumCapability("orphans")
        || !state.storageAudit?.complete || (confirm && !validToken(token))) return;
    state.action = confirm ? "cleanup-orphans" : "preview-orphans";
    state.retentionNotice = "";state.retentionNoticeError = false;state.orphanPreview = null;render();
    try {
      const value = await request("POST", apiPath("/album/orphans/" + (confirm ? "cleanup" : "preview")),
        confirm ? {confirmation_token:token} : {});
      if (!live(ticket)) return;
      if (confirm) {
        if (!checkedStores(value, "files", "bytes", value.removed_files, value.reclaimed_bytes))
          throw makeError("invalid_response");
        const labels = {still_referenced:"仍被引用", changed:"文件已变化", changed_or_busy:"文件已变化或被占用",
          check_unavailable:"核对中断，可重新扫描"};
        const reasons = Object.entries(value.retained_reasons || {}).filter(([, count]) => isCount(count) && count)
          .map(([reason, count]) => `${count} 个${labels[reason] || "待核对"}`);
        state.retentionNotice = `已清理 ${value.removed_files} 个文件，释放 ${bytesLabel(value.reclaimed_bytes)}。`
          + (value.mode === "partial" ? `已保留 ${value.retained_files} 个。 ${reasons.join("，")}` : "");
        await loadRetention(ticket);
      } else if (value.complete !== true || value.mode !== "preview"
          || !checkedStores(value,"files","bytes",value.orphan_files,value.reclaimable_bytes)
          || (value.orphan_files > 0 && !validToken(value.confirmation_token))) {
        throw makeError("invalid_response");
      } else if (value.orphan_files > 0) state.orphanPreview = value;
      else state.retentionNotice = "没有发现可清理的未引用文件。";
    } catch (error) {
      if (live(ticket)) {
        state.retentionNotice = errorText(error, "暂时无法核对文件，请重新扫描。");
        state.retentionNoticeError = true;
      }
    } finally {
      if (live(ticket)) {state.action = "";render();}
    }
  }

  function resetAlbumMaintenance() {
    state.purgePreview = state.orphanPreview = state.retentionEvaluation = state.storageAudit = null;
    state.retentionLoading = false;state.retentionLoaded = false;state.retentionOpen = false;
    state.retention = state.retentionDraft = null;state.retentionError = "";
    state.retentionNotice = "";state.retentionNoticeError = false;
  }

  function render() {
    const root = state.root;
    if (!root?.isConnected) return;
    if (!state.scope || !role()?.image_material_api) {
      destroyAlbumAutoLoader();
      root.innerHTML = `<section class="image-materials-card"><div class="image-materials-empty-head"><h3>参考素材与衣柜</h3></div>${statusCard("等待私聊角色绑定", "参考图和衣柜需要一个已绑定的私聊角色。先到「账号与会话」完成绑定，再返回这里。", "empty")}</section>`;
      return;
    }
    const error = state.inventoryError || (!state.album.length && state.albumError);
    const albumScroll = root.querySelector?.(".image-materials-album-grid")?.scrollTop || 0;
    root.innerHTML = `<section class="image-materials-card">
      ${state.notice ? `<div class="image-materials-notice ${state.noticeError ? "is-error" : ""}" role="status">${esc(state.notice)}</div>` : ""}
      ${error ? statusCard("素材状态暂不可读", error, "error") : ""}
      <section class="image-materials-outfit" data-im-section="outfit" data-im-outfit-photo aria-label="每日穿搭图">${renderOutfitPhoto()}</section>
      <section class="image-materials-library" data-im-section="references"><header class="image-materials-section-head"><h4>参考图库</h4><span class="image-materials-count">${activeReferences().length} / ${Number(state.inventory?.reference_asset_limit) || 24} 张生效</span><div class="image-materials-section-tools"><button type="button" class="button small primary" data-im-toggle-upload aria-expanded="${state.uploadOpen}" aria-controls="image-materials-upload">${state.uploadOpen ? "收起上传" : "添加参考图"}</button><button type="button" class="button small" data-im-refresh ${state.inventoryLoading || state.albumLoading || state.action ? "disabled" : ""}>刷新状态</button><button type="button" class="button small" data-im-save-gallery ${!galleryOrderDirty() || state.action || state.inventoryLoading ? "disabled" : ""}>${state.action === "save-gallery" ? "正在保存…" : "保存图库"}</button></div></header>${renderUploadForm()}${renderReferenceList()}</section>
      <div class="image-materials-columns">${renderAlbum()}<section class="image-materials-section image-materials-wardrobe-section" data-im-section="wardrobe"><header class="image-materials-section-head"><h4>衣柜</h4><span class="image-materials-count">${activeWardrobe().length} / ${Number(state.inventory?.reference_asset_limit) || 24} 件生效</span></header><div class="image-materials-wardrobe-tools"><button type="button" class="button small image-materials-add-wardrobe" data-im-toggle-wardrobe aria-expanded="${state.wardrobeOpen}" aria-controls="image-materials-wardrobe-add">${state.wardrobeOpen ? "收起新增" : "新增衣物"}</button>${withdrawnWardrobeCount() > 0 ? `<button type="button" class="button small" data-im-toggle-withdrawn-wardrobe aria-pressed="${state.showWithdrawnWardrobe}">${state.showWithdrawnWardrobe ? "隐藏已撤回" : `显示已撤回 (${withdrawnWardrobeCount()})`}</button>` : ""}</div>${renderWardrobeForm()}${renderWardrobeList()}</section></div>
      ${renderRetentionSection()}
    </section>`;
    const grid = root.querySelector?.(".image-materials-album-grid");
    if (grid && albumScroll) grid.scrollTop = albumScroll;
    syncAlbumAutoLoader();
    { const _n = [...(root?.querySelectorAll?.("[data-lucide]:not(svg)") || [])]; window.lucide?.createIcons?.({nodes: _n, root: {querySelectorAll: s => (s === "[data-lucide]" ? _n : [])}, attrs: {"aria-hidden": "true"}}); }
  }

  async function loadInventory(ticket, syncEdit = false) {
    if (!live(ticket)) return;
    state.inventoryLoading = true; state.inventoryError = ""; render();
    try {
      const value = inventoryDocument(await request("GET", apiPath()));
      if (!live(ticket)) return;
      acceptInventory(value, galleryOrderDirty() ? [...state.galleryDraftOrder] : null);
      const edited = activeReferences().find(item => item.asset_id === state.editAssetId);
      if (syncEdit || !edited) {
        const item = edited || activeReferences()[0];
        state.editAssetId = item?.asset_id || "";
        state.editRevision = item?.revision || 0;
        state.editLabel = item?.label || "";
        state.editRoles = new Set(item?.roles || []);
        state.editUsage = usage(item);
      }
    } catch (error) {
      if (live(ticket)) { state.inventory = null; state.inventoryError = errorText(error, "参考素材暂不可读，请刷新后重试。"); }
    } finally {
      if (live(ticket)) { state.inventoryLoading = false; render(); }
    }
  }

  async function loadAlbum(ticket, append = false) {
    if (!live(ticket) || state.albumLoading || (append && !state.albumCursor)) return;
    state.albumLoading = true;
    albumAppendError = false;
    if (!append) { state.albumError = ""; albumAutoLoader?.reset?.(); }
    render();
    try {
      const value = await request("GET", apiPath("/album"), append ? {cursor: state.albumCursor} : undefined);
      if (!live(ticket)) return;
      if (!Array.isArray(value.items)) throw makeError("invalid_response");
      const incoming = value.items.filter(item => item && typeof item.image_id === "string");
      if (append) {
        const known = new Set(state.album.map(item => item.image_id));
        state.album.push(...incoming.filter(item => !known.has(item.image_id)));
      } else state.album = incoming;
      if (!append) updateAlbumSelection([...state.selectedImages].filter(id => state.album.some(item => item.image_id === id)));
      state.albumCursor = typeof value.next_cursor === "string" && value.next_cursor ? value.next_cursor : null;
      state.albumLoaded = true;
      state.albumError = "";
      albumAppendError = false;
    } catch (error) {
      if (live(ticket)) {
        state.albumError = errorText(error, "产出相册暂不可读，请刷新后重试。");
        if (append) albumAppendError = true;
      }
    } finally {
      if (live(ticket)) { state.albumLoading = false; render(); }
    }
  }

  async function refresh() {
    const current = product();
    const nextScope = current?.scopeKey?.() || "";
    const previousScope = state.scope;
    if (state.action && previousScope === nextScope) return;
    state.action = "";
    state.scope = nextScope;
    const ticket = ++state.ticket;
    state.purgePreview = state.orphanPreview = state.retentionEvaluation = null;
    state.retentionLoading = false;
    if (previousScope !== nextScope) resetAlbumMaintenance();
    clearTimeout(state.outfitTimer);
    state.outfitPhoto = null; state.outfitError = "";
    /* A refresh supersedes an in-flight request.  Reset the local busy flags as
       well: the old promise deliberately cannot clear them after its ticket is
       stale, and otherwise the album's append guard would leave the new read
       permanently blocked. */
    state.inventoryLoading = false; state.albumLoading = false;
    state.inventory = null; state.inventoryError = ""; state.album = []; state.albumCursor = null;
    state.albumLoaded = false; state.albumError = ""; setNotice("");
    state.editAssetId = ""; state.editRevision = 0; state.editLabel = ""; state.editRoles = new Set(); state.editUsage = defaultUsage();
    if (previousScope !== nextScope) {
      state.outfitOperation = "";
      state.galleryBaseOrder = []; state.galleryDraftOrder = [];
      state.uploadFile = null; state.uploadDataUrl = ""; state.uploadLabel = "";
      state.uploadRoles = new Set(["identity"]); state.uploadKey = operationKey("upload");
      updateAlbumSelection([]);
      state.wardrobeName = ""; state.wardrobeDescription = ""; state.wardrobeTags = ""; state.wardrobeAssetId = ""; state.wardrobeKey = operationKey("wardrobe");
      state.searchQuery = ""; state.filterRole = "";
      state.uploadOpen = false; state.wardrobeOpen = false; state.showWithdrawnWardrobe = false;
    }
    render();
    if (!nextScope || !role()?.image_material_api) return;
    await Promise.allSettled([loadInventory(ticket), loadAlbum(ticket), loadOutfitPhoto(ticket)]);
  }

  async function registerReference() {
    if (!state.selectedImage || !state.selectedRoles.size || !referencesEnabled() || state.action) return;
    const ticket = state.ticket; state.action = "register-reference"; render();
    try {
      await request("POST", apiPath("/references"), {
        image_id: state.selectedImage, label: state.referenceLabel.trim(), roles: [...state.selectedRoles],
        operation_key: state.referenceKey || (state.referenceKey = operationKey("reference")),
      });
      if (!live(ticket)) return;
      state.purgePreview = null;
      setNotice("已登记为参考素材。相册图片仍保留在原位置，登记用途可以单独撤回。");
      await loadInventory(ticket);
    } catch (error) { if (live(ticket)) setNotice(errorText(error, "参考图登记没有完成，请重试。"), true); }
    finally { if (live(ticket)) { state.action = ""; render(); } }
  }

  async function chooseUploadFile(file) {
    state.uploadOpen = true;
    state.uploadFile = null;
    state.uploadDataUrl = "";
    state.uploadLabel = "";
    state.uploadKey = operationKey("upload");
    setNotice("");
    if (!file) { render(); return; }
    const allowed = ["image/png", "image/jpeg", "image/webp"];
    if (!allowed.includes(String(file.type || "").toLowerCase())) {
      setNotice("只支持 PNG、JPEG 或 WebP 图片。", true);
      render();
      return;
    }
    if (!Number.isFinite(Number(file.size)) || Number(file.size) <= 0 || Number(file.size) > MAX_UPLOAD_BYTES) {
      setNotice("参考图请控制在 12 MiB 以内。", true);
      render();
      return;
    }
    const ticket = state.ticket;
    const uploadKey = state.uploadKey;
    state.uploadFile = file;
    state.uploadLabel = String(file.name || "").replace(/\.[^.]+$/, "").trim().slice(0, 120);
    render();
    try {
      const dataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result || ""));
        reader.onerror = () => reject(makeError("reference_image_invalid"));
        reader.readAsDataURL(file);
      });
      if (!live(ticket) || uploadKey !== state.uploadKey) return;
      if (!/^data:image\/(png|jpeg|webp);base64,/.test(dataUrl)) throw makeError("reference_image_invalid");
      state.uploadDataUrl = dataUrl;
      render();
    } catch (error) {
      if (live(ticket) && uploadKey === state.uploadKey) {
        state.uploadFile = null;
        setNotice(errorText(error, "图片读取失败，请重新选择。"), true);
        render();
      }
    }
  }

  async function uploadReference() {
    if (!state.uploadDataUrl || !state.uploadRoles.size || !referencesEnabled() || state.action) return;
    const ticket = state.ticket; state.action = "upload-reference"; render();
    try {
      await request("POST", apiPath("/references/upload"), {
        data_url: state.uploadDataUrl, label: state.uploadLabel.trim(), roles: [...state.uploadRoles],
        operation_key: state.uploadKey || (state.uploadKey = operationKey("upload")),
      });
      if (!live(ticket)) return;
      state.uploadFile = null; state.uploadDataUrl = ""; state.uploadLabel = "";
      state.uploadKey = operationKey("upload");
      setNotice("已添加到当前角色的参考图库。");
      await loadInventory(ticket);
    } catch (error) { if (live(ticket)) setNotice(errorText(error, "图片没有加入图库，请重试。"), true); }
    finally { if (live(ticket)) { state.action = ""; render(); } }
  }

  function beginReferenceEdit(assetId) {
    const item = activeReferences().find(record => record.asset_id === assetId);
    if (!item) return;
    state.editAssetId = item.asset_id;
    state.editRevision = item.revision;
    state.editLabel = item.label || "";
    state.editRoles = new Set(item.roles || []);
    state.editUsage = usage(item);
    render();
  }

  async function saveReferenceEdit(assetId) {
    const item = activeReferences().find(record => record.asset_id === assetId);
    if (!item || !state.editRoles.size || !referencesEnabled() || state.action) return;
    const ticket = state.ticket; state.action = "edit-reference"; render();
    const canBeBaseIdentity = state.editRoles.has("identity") && !state.editRoles.has("co_character");
    const payloadUsage = {
      ...defaultUsage(),
      ...state.editUsage,
      base_identity: canBeBaseIdentity ? Boolean(state.editUsage.base_identity) : false,
      subject_name: String(state.editUsage.subject_name || "").trim(),
      subject_aliases: Array.isArray(state.editUsage.subject_aliases)
        ? [...new Set(state.editUsage.subject_aliases.map(v => String(v || "").trim()).filter(Boolean))]
        : parseAliases(state.editUsage.subject_aliases),
      subject_relation: String(state.editUsage.subject_relation || "").trim(),
    };
    try {
      await request("POST", apiPath("/references/update"), {
        asset_id: item.asset_id, label: state.editLabel.trim(), roles: [...state.editRoles],
        expected_revision: state.editRevision, usage: payloadUsage,
      });
      if (!live(ticket)) return;
      setNotice("参考图信息已更新。");
      await loadInventory(ticket, true);
    } catch (error) { if (live(ticket)) setNotice(errorText(error, "参考图没有更新，请刷新后重试。"), true); }
    finally { if (live(ticket)) { state.action = ""; render(); } }
  }

  async function withdrawReference(assetId, revision) {
    if (!assetId || state.action) return;
    const ticket = state.ticket; state.action = `withdraw-reference-${assetId}`; render();
    try {
      await request("POST", apiPath("/references/withdraw"), {asset_id: assetId, expected_revision: Number(revision)});
      if (!live(ticket)) return;
      if (state.editAssetId === assetId) state.editAssetId = "";
      setNotice("参考素材已撤回。"); await loadInventory(ticket);
    } catch (error) { if (live(ticket)) setNotice(errorText(error, "参考素材撤回没有完成，请重试。"), true); }
    finally { if (live(ticket)) { state.action = ""; render(); } }
  }

  function parseTags(value) {
    return [...new Set(String(value || "").split(/[，,]/).map(item => item.trim()).filter(Boolean))];
  }
  function parseAliases(value) {
    return [...new Set(String(value || "").split(/[，,、]/).map(item => item.trim()).filter(Boolean))];
  }

  async function registerWardrobe() {
    if (!wardrobeEnabled() || state.action || !state.wardrobeName.trim()) return;
    const ticket = state.ticket; state.action = "register-wardrobe"; render();
    try {
      await request("POST", apiPath("/wardrobe"), {
        operation_key: state.wardrobeKey || (state.wardrobeKey = operationKey("wardrobe")),
        name: state.wardrobeName.trim(), description: state.wardrobeDescription.trim(), tags: parseTags(state.wardrobeTags),
        asset_id: state.wardrobeAssetId || null,
      });
      if (!live(ticket)) return;
      state.wardrobeName = ""; state.wardrobeDescription = ""; state.wardrobeTags = ""; state.wardrobeAssetId = ""; state.wardrobeKey = operationKey("wardrobe");
      setNotice("衣物已加入当前角色的衣柜。");
      await loadInventory(ticket);
    } catch (error) { if (live(ticket)) setNotice(errorText(error, "衣柜条目没有保存，请重试。"), true); }
    finally { if (live(ticket)) { state.action = ""; render(); } }
  }

  async function withdrawWardrobe(itemId) {
    if (!itemId || state.action) return;
    const ticket = state.ticket; state.action = `withdraw-wardrobe-${itemId}`; render();
    try {
      await request("POST", apiPath("/wardrobe/withdraw"), {item_id: itemId});
      if (live(ticket)) { setNotice("已撤回这件衣物。已有的历史记录不会被改写。"); await loadInventory(ticket); }
    } catch (error) { if (live(ticket)) setNotice(errorText(error, "衣柜条目撤回没有完成，请重试。"), true); }
    finally { if (live(ticket)) { state.action = ""; render(); } }
  }

  async function selectDailyOutfit(itemId) {
    if (!itemId || !dailyEnabled() || state.action) return;
    const ticket = state.ticket; state.action = `daily-${itemId}`; render();
    try {
      await request("POST", apiPath("/daily-outfit"), {item_id: itemId});
      if (live(ticket)) { setNotice("已设为今天的穿搭参考。"); await loadInventory(ticket); }
    } catch (error) { if (live(ticket)) setNotice(errorText(error, "每日穿搭没有更新，请重试。"), true); }
    finally { if (live(ticket)) { state.action = ""; render(); } }
  }

  function moveReference(assetId, direction) {
    if (state.action) return;
    const visible = orderedReferences().filter(matchesReference);
    const index = visible.findIndex(item => item.asset_id === assetId);
    const next = index + (direction === "up" ? -1 : 1);
    if (index < 0 || next < 0 || next >= visible.length) return;
    const order = [...state.galleryDraftOrder];
    const from = order.indexOf(assetId);
    const to = order.indexOf(visible[next].asset_id);
    if (from < 0 || to < 0) return;
    [order[from], order[to]] = [order[to], order[from]];
    state.galleryDraftOrder = order;
    render();
  }

  async function rebaseGallery(ticket, requestedOrder) {
    const latest = inventoryDocument(await request("GET", apiPath()));
    if (!live(ticket)) return;
    acceptInventory(latest, requestedOrder);
    if (!state.galleryBaseOrder.includes(state.editAssetId)) {
      state.editAssetId = "";
      state.editLabel = "";
      state.editRoles = new Set();
    }
    setNotice("图库内容已更新；当前顺序草稿已保留，核对后再次保存。", false);
  }

  async function saveGalleryOrder() {
    if (!galleryOrderDirty() || state.action) return;
    const ticket = state.ticket;
    const expected = [...state.galleryBaseOrder];
    const order = [...state.galleryDraftOrder];
    state.action = "save-gallery";
    render();
    try {
      const value = await request("POST", apiPath("/references/order"), {
        expected_asset_ids: expected, asset_ids: order,
      });
      if (!live(ticket)) return;
      if (!Array.isArray(value.asset_ids) || value.asset_ids.length !== order.length
          || value.asset_ids.some((id, index) => id !== order[index])) throw makeError("reference_order_invalid");
      state.galleryBaseOrder = [...value.asset_ids];
      state.galleryDraftOrder = [...value.asset_ids];
      if (state.inventory) state.inventory = orderedInventory(state.inventory, value.asset_ids);
      setNotice("图库顺序已保存。");
    } catch (error) {
      if (!live(ticket)) return;
      if (error?.code === "reference_order_conflict") {
        try { await rebaseGallery(ticket, order); }
        catch (reloadError) {
          if (live(ticket)) setNotice(errorText(reloadError, "图库已变化，当前顺序草稿仍保留；重新读取后再试。"), true);
        }
      } else setNotice(errorText(error, "图库顺序没有保存，请重试。"), true);
    } finally {
      if (live(ticket)) { state.action = ""; render(); }
    }
  }

  function input(event) {
    const target = event.target;
    if (target.matches("[data-im-reference-label]")) state.referenceLabel = target.value;
    if (target.matches("[data-im-upload-label]")) state.uploadLabel = target.value;
    if (target.matches("[data-im-edit-label]")) state.editLabel = target.value;
    if (target.matches("input[type=text][data-im-edit-usage]")) {
      const key = target.dataset.imEditUsage;
      state.editUsage[key] = SUBJECT_TEXT_USAGE.has(key) ? target.value
        : key === "subject_aliases" ? parseAliases(target.value)
        : parseTags(target.value);
    }
    if (target.matches("[data-im-search]")) {
      if (event.isComposing) return;
      state.searchQuery = target.value;
      const selStart = Number.isInteger(target.selectionStart) ? target.selectionStart : target.value.length;
      const selEnd = Number.isInteger(target.selectionEnd) ? target.selectionEnd : selStart;
      render();
      const replacement = state.root?.querySelector?.("[data-im-search]");
      replacement?.focus?.({ preventScroll: true });
      try { replacement?.setSelectionRange?.(selStart, selEnd); } catch {}
    }
    if (target.matches("[data-im-wardrobe-name]")) {
      state.wardrobeName = target.value;
      const submit = state.root?.querySelector?.("[data-im-wardrobe-submit]");
      if (submit) submit.disabled = !wardrobeEnabled() || writesLocked() || !state.wardrobeName.trim();
    }
    if (target.matches("[data-im-wardrobe-description]")) state.wardrobeDescription = target.value;
    if (target.matches("[data-im-wardrobe-tags]")) state.wardrobeTags = target.value;
    if (target.matches("[data-im-retention-field]")) {
      const key = target.dataset.imRetentionField;
      state.retentionDraft ||= {...(state.retention || defaultRetention())};
      if (key === "max_age_days" || key === "max_images") {
        state.retentionDraft[key] = target.value.trim() === "" ? "" : Number(target.value);
        state.retentionEvaluation = null;
        const applyBtn = state.root?.querySelector?.("[data-im-retention-apply]");
        if (applyBtn) applyBtn.disabled = true;
        const saveBtn = state.root?.querySelector?.("[data-im-retention-save]");
        if (saveBtn) saveBtn.disabled = Boolean(state.action) || !retentionDirty();
      }
    }
  }
  function change(event) {
    const target = event.target;
    if (target.matches("[data-im-retention-field]")) {
      const key = target.dataset.imRetentionField;
      state.retentionDraft ||= {...(state.retention || defaultRetention())};
      if (!fields.includes(key) || state.action || state.retentionLoading) return;
      state.retentionDraft[key] = ["enabled","scheduled"].includes(key) ? target.checked
        : target.value.trim() === "" ? "" : Number(target.value);
      if (!state.retentionDraft.enabled) state.retentionDraft.scheduled = false;
      state.retentionEvaluation = null;
      state.retentionNotice = "";
      render();
      state.root.querySelector?.(`[data-im-retention-field="${key}"]`)?.focus?.({preventScroll:true});
      return;
    }
    if (target.matches("[data-im-upload-file]")) { chooseUploadFile(target.files?.[0]); return; }
    if (target.matches("[data-im-role]")) {
      if (target.checked) state.selectedRoles.add(target.dataset.imRole);
      else state.selectedRoles.delete(target.dataset.imRole);
      render();
    }
    if (target.matches("[data-im-upload-role]")) {
      if (target.checked) state.uploadRoles.add(target.dataset.imUploadRole);
      else state.uploadRoles.delete(target.dataset.imUploadRole);
      render();
    }
    if (target.matches("[data-im-edit-role]")) {
      const roleKey = target.dataset.imEditRole;
      if (target.checked) {
        state.editRoles.add(roleKey);
        if (roleKey === "co_character") state.editUsage.base_identity = false;
      } else {
        state.editRoles.delete(roleKey);
        if (roleKey === "identity") state.editUsage.base_identity = false;
      }
      render();
    }
    if (target.matches("[data-im-edit-usage]")) {
      const key = target.dataset.imEditUsage;
      if (key === "base_identity") {
        if (state.editRoles.has("co_character")) {
          state.editUsage.base_identity = false;
          render();
          return;
        }
        state.editUsage.base_identity = target.checked;
        if (target.checked) state.editRoles.add("identity");
        render();
        return;
      }
      state.editUsage[key] = target.type === "checkbox" ? target.checked
        : target.tagName === "SELECT" ? target.value
        : SUBJECT_TEXT_USAGE.has(key) ? target.value.trim()
        : key === "subject_aliases" ? parseAliases(target.value)
        : parseTags(target.value);
      if (target.matches("input[type=text]")) return;
      render();
    }
    if (target.matches("[data-im-filter-role]")) { state.filterRole = target.value; render(); }
    if (target.matches("[data-im-wardrobe-asset]")) { state.wardrobeAssetId = target.value; render(); }
  }
  function click(event) {
    const target = event.target.closest("[data-im-open-album],[data-im-clear-selection],[data-im-open-ref],[data-im-open-outfit],[data-im-refresh],[data-im-load-more],[data-im-select],[data-im-register],[data-im-upload],[data-im-save-gallery],[data-im-move-ref],[data-im-edit-ref],[data-im-quick-roles],[data-im-save-ref],[data-im-cancel-edit],[data-im-withdraw-ref],[data-im-wardrobe-submit],[data-im-withdraw-wardrobe],[data-im-daily],[data-im-toggle-upload],[data-im-toggle-wardrobe],[data-im-toggle-withdrawn-wardrobe],[data-im-generate-outfit],[data-im-retention-save],[data-im-retention-apply],[data-im-orphans-preview],[data-im-orphans-cleanup],[data-im-retention-summary],[data-im-retention-reload],[data-im-hide-selected],[data-im-purge-preview],[data-im-purge-confirm],[data-im-purge-cancel],[data-im-resume]");
    if (!target || !state.root?.contains(target) || target.disabled) return;
    if (target.matches("[data-im-retention-summary]")) {
      state.retentionOpen = !target.closest?.("details")?.open;
      if (state.retentionOpen && !state.retentionLoaded && state.scope && role()?.image_material_api)
        void loadRetention(state.ticket);
      return;
    }
    if (target.matches("[data-im-open-ref]")) { openReferenceLightbox(target.dataset.imOpenRef); return; }
    if (target.matches("[data-im-open-album]")) { openAlbumLightbox(target.dataset.imOpenAlbum); return; }
    if (target.matches("[data-im-open-outfit]")) { openOutfitLightbox(); return; }
    if (state.action) return;
    if (target.matches("[data-im-hide-selected]")) { void manageImage("hide"); return; }
    if (target.matches("[data-im-purge-preview]")) { void manageImage("purge/preview"); return; }
    if (target.matches("[data-im-purge-confirm]")) { void manageImage("purge"); return; }
    if (target.matches("[data-im-purge-cancel]")) {state.purgePreview = null;setNotice("");render();return;}
    if (target.matches("[data-im-resume]")) {
      const job = state.storageAudit?.pending_purges?.[Number(target.dataset.imResume)];
      if (job) void manageImage("purge", job);
      return;
    }
    if (target.matches("[data-im-retention-reload]")) {void loadRetention(state.ticket); return;}
    if (target.matches("[data-im-retention-save]")) { void saveRetention({applyNow: false}); return; }
    if (target.matches("[data-im-retention-apply]")) { void saveRetention({applyNow: true}); return; }
    if (target.matches("[data-im-orphans-preview]")) { void orphans(); return; }
    if (target.matches("[data-im-orphans-cleanup]")) { void orphans(true); return; }
    if (target.matches("[data-im-toggle-upload]")) { state.uploadOpen = !state.uploadOpen; render(); return; }
    if (target.matches("[data-im-toggle-wardrobe]")) { state.wardrobeOpen = !state.wardrobeOpen; render(); return; }
    if (target.matches("[data-im-toggle-withdrawn-wardrobe]")) { state.showWithdrawnWardrobe = !state.showWithdrawnWardrobe; render(); return; }
    if (target.matches("[data-im-refresh]")) { refresh(); return; }
    if (target.matches("[data-im-generate-outfit]")) { generateOutfitPhoto(); return; }
    if (target.matches("[data-im-load-more]")) { loadAlbum(state.ticket, true); return; }
    if (target.matches("[data-im-save-gallery]")) { saveGalleryOrder(); return; }
    if (target.matches("[data-im-move-ref]")) { moveReference(target.dataset.imAsset, target.dataset.imMoveRef); return; }
    if (target.matches("[data-im-quick-roles]")) {
      const preset = target.dataset.imQuickRoles;
      if (preset === "co_character") {
        state.editRoles = new Set(QUICK_ROLES.co_character);
        state.editUsage.base_identity = false;
      } else {
        if (preset === "identity") state.editRoles.delete("co_character");
        (QUICK_ROLES[preset] || []).forEach(value => state.editRoles.add(value));
      }
      render(); return;
    }
    if (target.matches("[data-im-clear-selection]")) { updateAlbumSelection([]); render(); return; }
    if (target.matches("[data-im-select]")) {
      const id = target.dataset.imSelect;
      const ids = supportsAlbumCapability("purge") ? new Set(state.selectedImages) : new Set();
      if (!ids.delete(id) && ids.size < albumSelectionLimit) ids.add(id);
      updateAlbumSelection(ids);
      render(); return;
    }
    if (target.matches("[data-im-register]")) { registerReference(); return; }
    if (target.matches("[data-im-upload]")) { uploadReference(); return; }
    if (target.matches("[data-im-edit-ref]")) { beginReferenceEdit(target.dataset.imEditRef); return; }
    if (target.matches("[data-im-save-ref]")) { saveReferenceEdit(target.dataset.imSaveRef); return; }
    if (target.matches("[data-im-cancel-edit]")) { state.editAssetId = ""; render(); return; }
    if (target.matches("[data-im-withdraw-ref]")) { withdrawReference(target.dataset.imWithdrawRef, target.dataset.imRevision); return; }
    if (target.matches("[data-im-wardrobe-submit]")) { registerWardrobe(); return; }
    if (target.matches("[data-im-withdraw-wardrobe]")) { withdrawWardrobe(target.dataset.imWithdrawWardrobe); return; }
    if (target.matches("[data-im-daily]")) { selectDailyOutfit(target.dataset.imDaily); }
  }

  function mount(node) {
    unmount();
    state.root = node || null; state.scope = product()?.scopeKey?.() || ""; state.ticket++;
    state.inventory = null; state.inventoryError = ""; state.album = []; state.albumCursor = null; state.albumLoaded = false; state.albumError = "";
    state.galleryBaseOrder = []; state.galleryDraftOrder = [];
    updateAlbumSelection([]);
    state.uploadFile = null; state.uploadDataUrl = ""; state.uploadLabel = ""; state.uploadRoles = new Set(["identity"]); state.uploadKey = operationKey("upload");
    state.searchQuery = ""; state.filterRole = ""; state.editAssetId = ""; state.editLabel = ""; state.editRoles = new Set();
    state.editRevision = 0; state.editUsage = defaultUsage();
    state.wardrobeName = ""; state.wardrobeDescription = ""; state.wardrobeTags = ""; state.wardrobeAssetId = ""; state.wardrobeKey = operationKey("wardrobe");
    resetAlbumMaintenance();
    state.action = ""; setNotice("");
    state.uploadOpen = false; state.wardrobeOpen = false; state.showWithdrawnWardrobe = false;
    if (!state.root) return;
    state.abort = new AbortController();
    state.root.addEventListener("click", click, {signal: state.abort.signal});
    state.root.addEventListener("input", input, {signal: state.abort.signal});
    state.root.addEventListener("compositionend", input, {signal: state.abort.signal});
    state.root.addEventListener("change", change, {signal: state.abort.signal});
    state.root.addEventListener("toggle", event => {
      if (!event.target?.matches?.('[data-im-section="retention"]') || !event.target.isConnected) return;
      state.retentionOpen = event.target.open;
      if (event.target.open && !state.retentionLoaded && !state.retentionError
          && state.scope && role()?.image_material_api) {
        void loadRetention(state.ticket);
      }
    }, {capture: true, signal: state.abort.signal});
    render();
    if (state.scope && role()?.image_material_api) { const ticket = state.ticket; Promise.allSettled([loadInventory(ticket), loadAlbum(ticket), loadOutfitPhoto(ticket)]); }
  }

  function unmount() {
    destroyAlbumAutoLoader();
    albumAppendError = false;
    clearTimeout(state.outfitTimer);
    state.outfitPhoto = null; state.outfitError = ""; state.outfitOperation = "";
    state.ticket++; state.abort?.abort(); state.abort = null; state.root = null; state.scope = "";
    state.inventory = null; state.album = []; state.albumCursor = null; state.albumLoaded = false; state.albumError = ""; state.inventoryError = ""; state.action = "";
    state.galleryBaseOrder = []; state.galleryDraftOrder = [];
    state.uploadFile = null; state.uploadDataUrl = ""; state.uploadLabel = ""; state.editAssetId = "";
    resetAlbumMaintenance();
  }

  window.CompanionSearchRegistry?.register?.("module.imageMaterials", () => [
    {
      group: "materials.surface",
      groupTitle: "产出 · 参考素材与衣柜",
      section: "materials",
      sectionTitle: "每日穿搭与参考图库",
      field: "materials_daily_outfit",
      label: "每日穿搭图（生成今日穿搭与查看记录）",
      help: "为角色生成或查看今日穿搭参考图，并同步到衣柜与形象陈设。",
      aliases: ["每日穿搭", "生成今日穿搭", "今日穿搭", "穿搭图"],
      location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: '[data-im-section="outfit"], #imageMaterialsWorkspace' },
    },
    {
      group: "materials.surface",
      groupTitle: "产出 · 参考素材与衣柜",
      section: "materials",
      sectionTitle: "每日穿搭与参考图库",
      field: "materials_reference_gallery",
      label: "参考图库与全屏灯箱预览（4:5 完整构图）",
      help: "管理角色形象参考图、调整顺序并点击任意参考图全屏缩放查看原图。",
      aliases: ["参考图库", "形象参考图", "参考图灯箱", "参考图预览"],
      location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: '[data-im-section="references"], #imageMaterialsWorkspace' },
    },
    {
      group: "materials.surface",
      groupTitle: "产出 · 参考素材与衣柜",
      section: "materials",
      sectionTitle: "每日穿搭与参考图库",
      field: "materials_co_character_ref",
      label: "关联人物参考图与同框人物信息（co_character）",
      help: "为双人同框与合照登记关联人物参考图，维护人物姓名、常用称呼与关系备注，与主角色基础身份严格隔离。",
      aliases: ["关联人物", "关联人物参考图", "关联人物信息", "配角参考图", "双人合照参考", "同框参考图", "co_character"],
      location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: '[data-im-section="references"], #imageMaterialsWorkspace' },
    },
    {
      group: "materials.surface",
      groupTitle: "产出 · 参考素材与衣柜",
      section: "materials",
      sectionTitle: "每日穿搭与参考图库",
      field: "materials_base_identity_ref",
      label: "基础身份参考图与衣柜条目管理",
      help: "指定角色画图时的基础身份立绘参考，并维护日常衣柜装扮条目。",
      aliases: ["基础身份参考", "基础参考图", "衣柜条目", "衣柜条目管理"],
      location: { next: "manage", tab: "output", outputTab: "materials", root: "#imageMaterialsWorkspace", selector: '[data-im-section="wardrobe"], #imageMaterialsWorkspace' },
    },
  ]);

  return {mount, unmount, refresh, supportsAlbumCapability, reload: () => loadInventory(state.ticket)};
})();
