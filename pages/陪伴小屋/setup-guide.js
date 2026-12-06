/* One-time 当前版本 setup. Progress is owned by the host and survives page and plugin reloads. */
"use strict";
window.CompanionSetup = (() => {
  const PREFIX = "setup";
  const SETUP_CONFIG_ENDPOINT = "/astrbot_plugin_private_companion/setup/config";
  /* 八步对齐旧版引导：基础连通 → 模型 → 人格与世界知识 → 关系教学 →
     主动功能（含私聊强度） → 日程与观察 → 群聊配置 → 主动消息测试。 */
  const ORDER = ["binding", "model", "knowledge", "relationships", "proactive", "life", "group",
                 "proactive_test"];
  /* 四步角色驱动迁移：设置角色 → 只读核对 → 显式迁移 → 完成。
     逐项能力移出向导，放在独立的「逐项迁移」页面。 */
  const LABELS = {
    binding: "核心管理员窗口",
    model: "插件模型", knowledge: "世界知识", relationships: "关系教学",
    proactive: "主动功能与强度", life: "日程与观察", group: "群聊配置",
    proactive_test: "主动消息测试",
  };
  /* 旧版配置引导的四段说明与「要点清单」：每一步先告诉用户这步在解决什么、
     大约花多久、要确认哪几件事，再给表单。 */
  const STEP_GROUPS = [
    {title: "目标用户与平台", steps: ["binding"]},
    {title: "核心模型配置", steps: ["model"]},
    {title: "主动功能与其他配置", steps: ["knowledge", "relationships", "proactive", "life", "group"]},
    {title: "主动消息测试", steps: ["proactive_test"]},
  ];
  const STEP_META = {
    binding: {
      tag: "第 1 步 · 约 2 分钟",
      body: "先在需要接收主动消息的私聊窗口发送绑定指令，本页会读取真实用户 ID 和平台会话；确认后，这个窗口同时作为管理员控制入口。",
      checks: ["在目标私聊发送绑定指令", "刷新并核对平台、Bot 账号与私聊对象", "确认这个窗口用于管理员指令与主动投递"],
    },
    model: {
      tag: "第 2 步 · 约 3 分钟",
      body: "插件自身的主动联系、日程、状态和每日反思都需要模型。日常对话仍跟随 AstrBot 当前人格与主链，这里只选插件内部任务用哪个 Provider。",
      checks: ["选择插件通用模型", "按需给主动联系、日程等任务分配路由", "日常回复模型在 AstrBot 主链里配置，不在这里改动"],
    },
    knowledge: {
      tag: "第 3 步 · 可选",
      body: "把伴侣「是谁、怎么说话、有什么习惯」写成角色档案，聊起天来会更有灵魂。可以一键从当前人格生成草稿，也可以只填几项就保存；想先聊天可点「暂时跳过」。",
      checks: ["先从当前人格生成草稿或补充你想写的设定", "勾选后点保存，确认至少保存 1 项设定再标记完成", "不想现在写可直接点「暂时跳过」，随时能回来补"],
    },
    relationships: {
      tag: "第 4 步 · 可选",
      body: "告诉伴侣「平时怎么称呼你、你们是什么关系、相处氛围怎样」，比如叫你小名、像老朋友一样互损。只对当前私聊生效，不会带给别人或群聊。",
      checks: ["确认伴侣平时怎么称呼你", "按需写一两句你们的相处方式", "确认保存后再点完成，或直接点「暂时跳过」"],
    },
    proactive: {
      tag: "第 5 步 · 约 2 分钟",
      body: "决定伴侣要不要主动找你聊天、大概多久发一次、晚上几点之后安静不打扰。更细的新闻和空间提醒可以以后再慢慢调。",
      checks: ["选择是否开启私聊主动问候", "选择聊天频率和每天最多主动几次", "确认睡眠免打扰时段符合你的作息"],
    },
    life: {
      tag: "第 6 步 · 可选",
      body: "给伴侣安排一点日常作息（比如几点起床、午休或看书），主动找你聊天时就有自然的生活话题，不会生硬尬聊；想先跑通可跳过。",
      checks: ["按需填写日常作息与固定安排", "不用写得很细，几行生活节奏就够用", "跳过也不影响正常聊天和主动问候"],
    },
    group: {
      tag: "第 7 步 · 可选",
      body: "如果伴侣也会进群，这里决定被 @ 怎么答、平时要不要看群里聊什么、能不能偶尔接话。只玩一对一私聊可以直接跳过这一步。",
      checks: ["选择群聊里的回应和旁听方式", "按需设置唤醒与插话频率", "只玩私聊可直接跳过，完全不影响私聊体验"],
    },
    proactive_test: {
      tag: "第 8 步 · 约 1 分钟",
      body: "最后向你绑定的私聊发一条测试问候，确认伴侣真的能把消息送到你的聊天窗口里；只有你亲自勾选同意后才会发出。",
      checks: ["勾选同意后，向管理员私聊发送 1 条测试问候", "在聊天软件里确认能正常收到消息", "点「确认收到」就能正式进入陪伴小屋"],
    },
  };
  const stepMeta = step => STEP_META[step] || STEP_META.binding;
  /* 这些步骤直接复用对应配置组的工作台：旧版引导也是「在向导里改完就保存」，
     改完点「已完成这部分」，不必先跳到别的页面。 */
  const STEP_EDITORS = {
    proactive: {kinds: ["proactive.contact"], views: {"proactive.contact": {
      sectionIds: ["master", "rhythm", "quiet", "greeting"],
      title: "主动联系", note: "决定是否主动开口、多久一次、哪些时段安静。"}}},
    life: {kinds: ["life"], views: {life: {
      sectionIds: ["routine", "sleep"], title: "日程与作息",
      note: "角色的日常作息与固定安排；只会变成自然的生活由头，不写成任务清单。"}}},
    group: {kinds: ["group_participation"], views: {group_participation: {
      sectionIds: ["atmosphere", "denoise", "interjection"], title: "群聊参与",
      note: "被叫到时怎么接、平时是否观察、要不要主动插话。"}}},
  };
  let stepEditor = null;
  let stepEditorHost = null;
  let stepEditorKey = "";
  function stopStepEditor() {
    if (stepEditor?.unmount) stepEditor.unmount();
    else stepEditor?.stop?.();
    stepEditor = null;
    stepEditorHost = null;
    stepEditorKey = "";
  }
  function mountStepEditor(step) {
    const block = STEP_EDITORS[step];
    const host = root?.querySelector("#setupStepEditor");
    if (!block || !host) return;
    const binding = state?.binding || {};
    const scopeKey = JSON.stringify([binding.platform_id, binding.account_id, binding.participant_id, binding.role_id]);
    const key = step + scopeKey;
    if (stepEditor && stepEditorKey === key) {
      if (host !== stepEditorHost) host.replaceWith(stepEditorHost);
      return;
    }
    stopStepEditor();
    const views = Object.fromEntries(block.kinds.map(kind => [kind, {...block.views[kind], scopeKey}]));
    stepEditor = window.CompanionConfigEditors?.create?.(block.kinds, () => host, views, SETUP_CONFIG_ENDPOINT);
    if (stepEditor) {
      stepEditorHost = host;
      stepEditorKey = key;
      stepEditor.restore?.();
      stepEditor.paint?.();
    } else {
      host.innerHTML = `<p class="setup-inline-unavailable" role="status">暂时无法加载设置工作台。</p>${button("retry-step-editor", "重新读取")}`;
    }
  }
  function nextStepPreview(step) {
    const index = ORDER.indexOf(step);
    const next = index >= 0 ? ORDER[index + 1] : "";
    if (!next) return "";
    return `<aside class="setup-next-step" aria-label="下一步"><span>接下来</span><b>${String(index + 2).padStart(2, "0")} · ${escape(LABELS[next] || next)}</b><small>${escape(stepMeta(next).tag)}，可以稍后回来调整。</small></aside>`;
  }

  function renderSettingsStep(step) {
    const complete = (state?.completed || []).includes(step);
    const skipped = (state?.skipped || []).includes(step);
    return `<section class="setup-stage">
      <p class="setup-kicker">${escape(stepMeta(step).tag)}</p><h3>${escape(LABELS[step] || step)}</h3>
      ${stageBanner(step)}
      <div id="setupStepEditor" class="setup-inline-editor"></div>
      ${!state?.prepared ? `<p class="setup-inline-loading" role="status">完成模型配置后，这里才能保存设置。</p>` : ""}
      ${complete || skipped ? `<p class="setup-recorded">${skipped ? "已选择暂时跳过" : "已标记完成"}</p>` : ""}
      ${noticeMarkup()}
      <div class="setup-actions">
        ${button("complete-step", complete ? "重新确认完成" : skipped ? "改为已完成" : "已完成这部分", {primary: true})}
        ${button("skip-step", "暂时跳过")}
        ${stepNavActions(step)}
      </div>
    </section>`;
  }
  function stageBanner(step) {
    const meta = stepMeta(step);
    return `<div class="setup-stage-banner" aria-label="本步说明">
      <p class="setup-stage-body">${escape(meta.body)}</p>
      <ul class="setup-checklist">${meta.checks.map(item => `<li>${escape(item)}</li>`).join("")}</ul>
    </div>`;
  }
  const ADVANCED_BLOCKS = [
    {id: "understanding", label: "回复与分段", note: "在同一处调整分段规则，并即时查看消息效果。", mount: "reply"},
    {id: "relationships", label: "人物与资料", note: "角色资料、关系资料、世界知识与新用户默认权限。",
      editors: ["role_profile", "relationship_profile", "knowledge", "private_access"],
      views: {role_profile: {presentation: "journal"}, relationship_profile: {presentation: "journal"},
        knowledge: {sectionIds: ["import", "inject"], presentation: "journal", navigationLimit: 0}}},
    {id: "strangers", label: "陌生号处理", note: "没有绑定的私聊账号使用插件安装全局设置。",
      editors: ["private_access_installation"]},
    {id: "life", label: "日程与作息", note: "角色日程直接在这里维护；日记例程与睡眠作息按人格资料保存。",
      mount: "state", editors: ["life"],
      views: {life: {sectionIds: ["routine", "sleep"], title: "日记例程与睡眠作息", note: "作息跟随当前人格；日程配置也对该角色的所有私聊生效。"}}},
    {id: "action", label: "主动联系", note: "设置开口许可、频率、免打扰时段和常用契机。",
      editors: ["proactive.contact"],
      views: {"proactive.contact": {sectionIds: ["master", "rhythm", "quiet", "greeting"],
        title: "主动联系常用设置", note: "按当前角色与关系生效；更细的契机仍沿用同一配置合同。"}}},
    {id: "group", label: "群聊参与", note: "群聊回应判断、氛围参考与主动插话设置。",
      mount: "decision", editors: ["group_participation"],
      views: {group_participation: {sectionIds: ["atmosphere", "denoise", "interjection"],
        title: "群聊参与方式", note: "群聊回答由本页上方的回应规则决定；这里调整群内氛围和插话。"}}},
    {id: "runtime", label: "模型路由", note: "为主动联系、日程和后台任务分配模型；日常对话仍走 AstrBot 主链。", mount: "model"},
  ];
  const $ = (selector, root = document) => root.querySelector(selector);
  const escape = value => String(value ?? "").replace(/[&<>"']/g, c =>
    ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]));
  const progressErrors = {
    setup_progress_invalid_encoding: "setup/progress.json 的编码无效。可用 UTF-8 重新保存，或备份原文件后重置引导。",
    setup_progress_invalid_json: "setup/progress.json 的 JSON 格式有误。可修正文件后重新读取，也可备份原文件后重置引导。",
    setup_progress_invalid_shape: "setup/progress.json 的版本或步骤字段有误。可核对文件内容，或备份原文件后重置引导。",
    setup_progress_invalid_receipt: "setup/progress.json 里的主动联系测试记录有误。可核对 proactive_test 字段，或备份原文件后重置引导。",
  };
  const errorText = (error, fallback) => {
    const code = typeof error?.code === "string" ? error.code : typeof error?.message === "string" ? error.message : "";
    const messages = {
      dashboard_identity_required: "请从已登录的 AstrBot 管理页面打开。",
      core_access_required: "当前账号没有管理权限。",
      staging_not_initialized: "角色数据尚未就绪，请先在账号与会话中初始化。",
      host_context_unavailable: "角色私聊尚未就绪。请确认 Bot 在线，用已绑定的管理员账号发一条私聊消息，再重新读取。",
      host_native_session_unavailable: "AstrBot 尚未发现这个私聊窗口。请用已绑定的管理员账号给 Bot 发一条消息，再重新读取。",
      staging_host_terminated: "插件已停止，请重新打开插件页面。",
      supervisor_fenced: "宿主刚刚重启或重载，刚才的保存没有生效；已重新读取档案，请再保存一次。",
      supervisor_generation_conflict: "宿主状态已更新，刚才的保存没有生效；已重新读取档案，请再保存一次。",
      bridge_timeout: "连接超时，请重新读取；原操作结果需要核对。",
      invalid_response: "服务返回的数据不完整，请重新读取。",
      setup_progress_unavailable: "读取设置进度失败（已保留上次结果）；点「重新读取」再试一次，仍失败请查看 AstrBot 日志。",
      ...progressErrors,
      setup_progress_reset_test_running: "主动联系测试正在运行，结束后再重置进度。",
      setup_progress_reset_failed: "重置未完成。请检查插件数据目录的写入权限，再重新读取进度。",
      setup_model_invalid: "请选择当前已加载的文本模型后再试。",
      setup_model_apply_failed: "模型已通过校验，但保存或初始化没有完成。请查看 AstrBot 日志并重新读取状态。",
      setup_model_required: "请先选择一个可用的插件通用模型。",
      setup_binding_confirmation_required: "请先确认核心管理员私聊窗口。",
      setup_steps_incomplete: "请完成或跳过前面的配置步骤，再运行主动联系测试。",
      setup_profile_empty: "角色档案还没有保存任何有效内容，请先保存至少一项设定，或点「暂时跳过」。",
      setup_relationship_empty: "熟人卡还没有保存任何有效内容，请先保存称呼或关系，或点「暂时跳过」。",
      role_profile_configuration_invalid: "角色档案里有部分内容格式或长度超出限制，请按标红提示修改后再保存。",
      relationship_profile_configuration_invalid: "熟人卡里有部分内容格式或长度超出限制，请按标红提示修改后再保存。",
      setup_finish_failed: "完成引导检查未通过，请核对上方缺项后重试。",
      model_route_unavailable: "当前小屋角色没有可编辑的模型路由，请切换到已关联私聊的人格。",
      model_route_scope_changed: "小屋角色已经切换，请重新读取当前角色的模型路由后再保存。",
      legacy_plan_stale: "配置在执行前已更新；重新执行会先重新试算再写入。",
      upgrade_mapping_unavailable: "旧版账号、人格或模型尚未就绪，请核对账号与会话。",
      account_role_persona_in_use: "这个 AstrBot 人格已归入角色，请选择另一个。",
      account_role_name_in_use: "这个 Bot 已有同名角色，请换个名字。",
      account_config_save_failed: "角色没有保存成功，请核对后重试。",
      native_catalog_registration_failed: "原生能力初始化失败，请查看 AstrBot 日志中的具体异常。",
    };
    const message = typeof error?.message === "string" ? error.message : "";
    return messages[code] || (message && message !== code && message !== "暂不可读取，请刷新核对。" ? message : "")
      || (code && !/^[a-z][a-z0-9_]{2,60}$/.test(code) ? code : code ? `${fallback}（${code}）` : fallback);
  };
  const product = () => window.CompanionProduct;
  const api = (method, path, body) => product().request(method, PREFIX + path, body);
  const legacyModule = () => window.CompanionLegacyMigration || null;
  const legacyAccountLabel = item => legacyModule()?.legacyAccountLabel?.(item) || product()?.accountLabel?.(item) || item.account_name || "当前账号";
  const legacyTargetLabel = item => legacyModule()?.legacyTargetLabel?.(item) || product()?.targetLabel?.(item) || item.display_name || (item?.scope_kind === "group" ? "未命名群目标" : "未命名私聊范围");
  let root = null;
  let state = null;
  let busy = false;
  let notice = "";
  let progressError = "";
  let legacyFinding = null;
  let modelDraft = "";
  let modelTouched = false;
  let fallbackModelDraft = "";
  let fallbackModelTouched = false;
  let visionModelDraft = "";
  let visionModelTouched = false;
  let modelProbeState = null;
  let modelProbeBusy = false;
  let activeStep = "";
  let wizardReopened = false;
  let quickstartOpen = false;
  let setupHealth = null;
  let setupHealthBusy = false;
  let setupTargets = null;
  let setupTargetsLoaded = false;
  let setupTargetsBusy = false;
  let setupRoleEditorOpen = false;
  let setupRoleBotKey = "";
  let setupRoleName = "";
  let setupRolePersonas = new Set();
  let setupRoleBusy = false;
  let setupRoleMessage = "";
  let pendingQuickBlock = "";
  let modelTasks = null;
  let modelTasksStatus = "idle";
  let modelTasksError = "";
  let modelTasksPromise = null;
  let modelTasksScopeKey = null;
  let modelTaskDrafts = {};
  const PROFILE_CONTROL_FIELDS = new Set([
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
  function countPersistedProfileFields(target, settings) {
    if (!settings || typeof settings !== "object") return 0;
    return Object.entries(settings).filter(([key, value]) => {
      if (target === "role_profile" && PROFILE_CONTROL_FIELDS.has(key)) return false;
      return String(value ?? "").trim().length > 0;
    }).length;
  }
  let profileState = null;
  let profileDraft = null;
  let profileDraftTarget = "role_profile";
  let profileFieldDrafts = {};
  let profileFieldErrors = {};
  let missingStepGuidance = null;
  let profileSelected = new Set();
  let profileSupplement = {role_profile: "", relationship_profile: ""};
  let profileOverwrite = false;
  let profileNotes = [];
  let proactiveOptIn = false;
  let proactiveWatcher = null;
  async function refreshDirectoryQuietly() {
    try { await product().refreshDirectory(); }
    catch { /* The setup catalog remains available before staging starts. */ }
  }
  async function promptUpgradeAtStartup(onContinue) {
    return legacyModule()?.promptUpgradeAtStartup ? legacyModule().promptUpgradeAtStartup(onContinue) : false;
  }
  async function continueUpgrade(upgrade) {
    return legacyModule()?.continueUpgrade ? legacyModule().continueUpgrade(upgrade) : false;
  }
  let advancedOpen = false;
  let advancedBlock = "understanding";
  let quickEditor = null;
  let quickReplyOwned = false;
  let quickStateOwned = false;
  let migrationOnly = false;
  let onState = null;
  let generation = 0;
  let mountGeneration = 0;
  function renderAdvanced() {
    const current = ADVANCED_BLOCKS.find(item => item.id === advancedBlock) || ADVANCED_BLOCKS[0];
    const tabs = ADVANCED_BLOCKS.map(item => `<button type="button" class="setup-advanced-tab ${item.id === current.id ? "active" : ""}" data-setup-advanced-block="${item.id}" aria-pressed="${item.id === current.id}">${item.label}</button>`).join("");
    return `<div class="setup-shell setup-complete-shell setup-advanced-shell">
      <header class="setup-header"><div><span class="setup-kicker">开始使用</span><h2>快速配置</h2></div><button type="button" class="button" data-setup-action="advanced-close">返回开始使用</button></header>
      <nav class="setup-advanced-tabs" aria-label="快速配置分区">${tabs}</nav>
      <div class="setup-advanced-content"><p class="setup-advanced-note">${current.note}</p>
        <section class="setup-advanced-section"><h3>${current.label}</h3>
          ${current.mount === "model" ? renderQuickModels() : ""}
          <div id="setupQuickReplyHost" class="setup-inline-component" ${current.mount === "reply" ? "" : "hidden"}></div>
          <div id="setupQuickDecisionHost" class="setup-inline-component" ${current.mount === "decision" ? "" : "hidden"}></div>
          <div id="setupQuickStateHost" class="setup-inline-component" ${current.mount === "state" ? "" : "hidden"}></div>
          <div id="setupAdvancedEditorHost" class="setup-inline-editor" ${current.editors?.length ? "" : "hidden"}></div>
        </section>
      </div>
    </div>`;
  }

  function configuredModelIdOf(model) {
    const info = model && typeof model === "object" ? model : {};
    if (Object.hasOwn(info, "configured_provider_id")) return String(info.configured_provider_id ?? "");
    return info.provider_source === "auto" ? "" : String(info.provider_id || "");
  }

  function currentModelProviderChoice() {
    return modelTouched ? modelDraft : configuredModelIdOf(state?.model);
  }

  function canFollowAutoModel(model = state?.model) {
    const info = model && typeof model === "object" ? model : {};
    const providers = Array.isArray(info.providers) ? info.providers : [];
    return Boolean(providers.length && (info.provider_id || info.provider_source === "auto" || configuredModelIdOf(info)));
  }

  function taskFieldInherited(task, field) {
    const meta = task?.fields?.[field];
    return Boolean(meta && !meta.explicit && !meta.cleared && !meta.replaced);
  }

  function taskFieldChoice(task, draft, field) {
    if (draft && Object.hasOwn(draft, field)) return draft[field];
    if (field === "provider" && taskFieldInherited(task, field)) return "__inherit__";
    return String(task?.fields?.[field]?.value ?? "");
  }

  function providerSupportsTask(task, item) {
    if (!item) return false;
    const caps = Array.isArray(item.capabilities) ? item.capabilities : [];
    const required = Array.isArray(task?.capabilities) ? task.capabilities : [];
    if (required.every(capability => caps.includes(capability))) return true;
    return task?.kind === "conversation.video_narration"
      && item.supports_video_relay === true
      && caps.includes("text");
  }

  function renderQuickModels() {
    syncModelTasksScope();
    const model = state?.model || {};
    const providers = Array.isArray(model.providers) ? model.providers : [];
    const providerId = currentModelProviderChoice();
    const effectivePrimary = providerId || String(model.provider_id || "");
    const canFollow = canFollowAutoModel(model);
    const savedFallback = model.fallback_provider_id || "";
    const rawFallback = fallbackModelTouched ? fallbackModelDraft : savedFallback;
    const fallbackId = rawFallback && rawFallback !== effectivePrimary ? rawFallback : "";
    const fallbackChoices = providers.filter(item => item.id !== effectivePrimary);
    const isInitialStep = state?.step === "model" && !state?.ready;
    const tasks = (modelTasks?.tasks || []).filter(task =>
      ["proactive.compose", "calendar.plan", "role.state.maintain", "role.self_review"].includes(task.kind));
    const taskProviders = Array.isArray(modelTasks?.providers) ? modelTasks.providers : [];
    const taskMarkup = tasks.map(task => {
      const draft = modelTaskDrafts[task.kind] || {};
      const providerChoice = taskFieldChoice(task, draft, "provider");
      const fallbackChoice = taskFieldChoice(task, draft, "fallback");
      const effectiveTaskPrimary = providerChoice === "__inherit__"
        ? String(task.fields.provider.inherited_value || task.fields.provider.value || "")
        : providerChoice;
      const inheritedPrimaryLabel = task.fields.provider.inherited_value
        ? `跟随陪伴通用模型（${escape(task.fields.provider.inherited_value)}）`
        : "跟随陪伴通用模型";
      const choices = taskProviders.filter(item => providerSupportsTask(task, item));
      return `<details class="setup-task-route"><summary><strong>${escape(taskLabel(task.kind))}</strong><small>${escape(task.kind)}</small></summary><div class="setup-task-route-fields"><label><span>主模型</span><select data-setup-model-task="${escape(task.kind)}" data-setup-model-field="provider" ${busy || !choices.length ? "disabled" : ""}><option value="__inherit__" ${providerChoice === "__inherit__" ? "selected" : ""}>${inheritedPrimaryLabel}</option>${choices.map(item => `<option value="${escape(item.id)}" ${providerChoice === item.id ? "selected" : ""}>${escape(item.name || item.id)}</option>`).join("")}</select></label><label><span>备用模型</span><select data-setup-model-task="${escape(task.kind)}" data-setup-model-field="fallback" ${busy || !choices.length ? "disabled" : ""}><option value="">不设置</option><option value="__inherit__" ${fallbackChoice === "__inherit__" ? "selected" : ""}>跟随陪伴通用模型</option>${choices.filter(item => item.id !== effectiveTaskPrimary).map(item => `<option value="${escape(item.id)}" ${fallbackChoice === item.id ? "selected" : ""}>${escape(item.name || item.id)}</option>`).join("")}</select></label>${button(`save-task:${task.kind}`, "保存", {disabled: !choices.length})}</div></details>`;
    }).join("");
    const emptyPrimaryLabel = canFollow
      ? (model.provider_id ? `始终跟随上级（AstrBot 当前模型：${escape(model.provider_id)}）` : "始终跟随上级（AstrBot 当前模型）")
      : "选择模型";
    const providerMarkup = providers.length
      ? `<div class="setup-model-default-editor"><label class="setup-model-field"><span>陪伴通用模型（全局默认）</span><select name="setup-provider" ${busy ? "disabled" : ""}><option value="" ${providerId === "" ? "selected" : ""}>${emptyPrimaryLabel}</option>${providers.map(item => `<option value="${escape(item.id)}" ${providerId === item.id ? "selected" : ""}>${escape(item.name)} · ${escape(item.id)}</option>`).join("")}</select></label><label class="setup-model-field"><span>全局备用模型（可选）</span><select name="setup-fallback-provider" ${busy ? "disabled" : ""}><option value="">不使用备用模型</option>${fallbackChoices.map(item => `<option value="${escape(item.id)}" ${fallbackId === item.id ? "selected" : ""}>${escape(item.name)} · ${escape(item.id)}</option>`).join("")}</select></label><div class="setup-model-default-actions">${button("save-model", isInitialStep && !state?.prepared ? "初始化并载入模型" : "保存陪伴通用模型", {primary: true, disabled: !providerId && !canFollow})}</div></div>`
      : `<div class="setup-model-default"><span>陪伴通用模型（全局默认）</span><strong>${escape(effectivePrimary || "未设置")}</strong><p class="setup-inline-error">没有可用的文本模型，请先在 AstrBot 中加载 Provider 后刷新本页。</p></div>`;
    const routesMarkup = modelTasksStatus === "loading"
      ? `<p class="setup-inline-loading" role="status">正在读取后台模型路由…</p>`
      : modelTasksStatus === "error"
        ? `<div class="setup-inline-error" role="alert"><span>${escape(modelTasksError || "后台模型路由暂时无法读取。")}</span>${button("retry-model-routes", "重新读取")}</div>`
        : modelTasks ? taskMarkup || `<p class="setup-inline-empty">当前没有这些后台任务的模型路由。</p>`
          : `<p class="setup-inline-loading" role="status">正在读取后台模型路由…</p>`;
    return `<div class="setup-quick-models"><p class="setup-quick-models-note">陪伴通用模型（全局默认，原称「共享启动模型」）用于插件内部后台任务；日常对话回复仍跟随 AstrBot 当前人格与主链。</p>
      ${noticeMarkup()}
      ${providerMarkup}
      <section class="setup-model-routes"><header><div><h4>常用后台任务</h4><p>主动联系、日程、状态与每日反思</p></div><span>${tasks.length} 项</span></header>${routesMarkup}</section>
    </div>`;
  }

  function stopQuickWorkspace() {
    quickEditor?.stop?.();
    quickEditor = null;
    if (quickReplyOwned) {
      quickReplyOwned = false;
      window.CompanionReplyPage?.unmount?.();
    }
    if (quickStateOwned) {
      quickStateOwned = false;
      window.CompanionStatePage?.unmount?.();
    }
  }

  function mountQuickWorkspace() {
    const block = ADVANCED_BLOCKS.find(item => item.id === advancedBlock);
    if (!block || !root) return;
    const host = selector => root.querySelector(selector);
    if (block.mount === "reply") {
      const replyHost = host("#setupQuickReplyHost");
      if (replyHost && window.CompanionReplyPage?.mount) {
        window.CompanionReplyPage.mount(replyHost,
          {view: "expression", expressionModule: "expression-text", section: "segment"});
        quickReplyOwned = true;
      }
    }
    if (block.mount === "decision") {
      const decisionHost = host("#setupQuickDecisionHost");
      if (decisionHost && window.CompanionReplyPage?.mount) {
        window.CompanionReplyPage.mount(decisionHost, {view: "decision"});
        quickReplyOwned = true;
      }
    }
    if (block.mount === "state") {
      const stateHost = host("#setupQuickStateHost");
      if (stateHost && window.CompanionStatePage?.mount) {
        window.CompanionStatePage.mount(stateHost, {section: "state", feature: "planning"});
        quickStateOwned = true;
      }
    }
    if (block.editors?.length) {
      quickEditor = window.CompanionConfigEditors?.create?.(block.editors, () => host("#setupAdvancedEditorHost"), block.views || {});
      if (quickEditor) {
        quickEditor.restore?.();
        quickEditor.paint?.();
        void quickEditor.read?.();
      } else {
        const editorHost = host("#setupAdvancedEditorHost");
        if (editorHost) editorHost.innerHTML = `<p class="setup-inline-unavailable">当前角色的设置工作台暂不可用，请重新读取后再试。</p>`;
      }
    }
    if (block.mount === "model" && state?.prepared && modelTasksStatus === "idle") void loadQuickModels();
  }

  function currentModelScopeKey() {
    const productApi = product();
    return productApi?.scopeKey?.() || productApi?.role?.()?.model_api || "";
  }

  function syncModelTasksScope(scope = currentModelScopeKey()) {
    if (scope === modelTasksScopeKey) return scope;
    modelTasksScopeKey = scope;
    modelTasks = null;
    modelTasksStatus = "idle";
    modelTasksError = "";
    modelTasksPromise = null;
    modelTaskDrafts = {};
    return scope;
  }

  function currentRoleModelRoute() {
    const productApi = product();
    const endpoint = productApi?.role?.()?.model_api;
    if (typeof endpoint === "string" && endpoint) {
      const path = productApi.relative(endpoint);
      if (typeof path === "string" && path) {
        return {path, configurePath: path + "/configure", scope: productApi.scopeKey?.() || endpoint};
      }
    }
    if (state?.prepared) {
      return {
        path: PREFIX + "/model-tasks",
        configurePath: PREFIX + "/model-tasks/configure",
        scope: "setup:" + (state?.binding?.participant_id || "current"),
      };
    }
    throw Object.assign(new Error("model_route_unavailable"), {code: "model_route_unavailable"});
  }

  function modelTaskPayload(response) {
    let value = response;
    for (let depth = 0; depth < 3; depth += 1) {
      if (Array.isArray(value?.tasks) && Array.isArray(value?.providers)) return value;
      if (!value?.data || typeof value.data !== "object" || Array.isArray(value.data)) return null;
      value = value.data;
    }
    return null;
  }

  async function readModelTasks({force = false} = {}) {
    let route;
    try {
      route = currentRoleModelRoute();
      syncModelTasksScope(route.scope);
    } catch (error) {
      syncModelTasksScope();
      modelTasksStatus = "error";
      modelTasksError = errorText(error, "后台模型路由暂时无法读取。");
      return null;
    }
    if (modelTasksStatus === "loading" && modelTasksPromise) return modelTasksPromise;
    if (!force && modelTasksStatus === "loaded") return modelTasks;
    modelTasksStatus = "loading";
    modelTasksError = "";
    const request = (async () => {
      try {
        const result = await product().request("GET", route.path);
        if (route.scope !== currentModelScopeKey()) {
          syncModelTasksScope();
          return null;
        }
        const payload = modelTaskPayload(result);
        if (!payload) {
          throw Object.assign(new Error("invalid_response"), {code: "invalid_response"});
        }
        const names = new Map((state?.model?.providers || []).map(item => [item.id, item.name || item.id]));
        modelTasks = {...payload, providers: payload.providers.map(item => ({
          ...item, name: item.name || names.get(item.id) || item.id,
        }))};
        modelTasksStatus = "loaded";
      } catch (error) {
        if (route.scope !== currentModelScopeKey()) {
          syncModelTasksScope();
          return null;
        }
        modelTasks = null;
        modelTasksStatus = "error";
        modelTasksError = errorText(error, "后台模型路由暂时无法读取。");
      }
      return modelTasks;
    })();
    modelTasksPromise = request;
    try { return await request; }
    finally { if (modelTasksPromise === request) modelTasksPromise = null; }
  }

  async function loadQuickModels() {
    syncModelTasksScope();
    if (modelTasksStatus === "loading") return modelTasksPromise;
    await readModelTasks();
    if (root && advancedOpen && advancedBlock === "runtime") render();
  }

  async function retryQuickModels() {
    syncModelTasksScope();
    modelTasksStatus = "idle";
    modelTasksError = "";
    await loadQuickModels();
  }

  async function refreshModelTasks() {
    try {
      await readModelTasks({force: true});
      if (modelTasksStatus === "error") return modelTasksError;
    } catch (error) {
      modelTasks = null;
      modelTasksStatus = "error";
      modelTasksError = errorText(error, "后台模型路由暂时无法读取。");
      return modelTasksError;
    }
    return "";
  }

  function progress() {
    const done = new Set(state?.completed || []);
    const skipped = new Set(state?.skipped || []);
    const bindingDone = Boolean(state?.binding_confirmed);
    const prepared = Boolean(state?.prepared);
    return ORDER.map(id => {
      const complete = id === "binding" ? bindingDone
        : id === "proactive_test" ? Boolean(state?.ready)
        : done.has(id) || skipped.has(id);
      return {id, label: LABELS[id], complete};
    });
  }

  function stepIndex(step) {
    const index = ORDER.indexOf(step);
    return index < 0 ? 0 : index;
  }

  function currentStep() {
    if (activeStep && ORDER.includes(activeStep)) return activeStep;
    const serverStep = state?.step;
    if (serverStep && ORDER.includes(serverStep)) return serverStep;
    return state?.binding_confirmed ? "model" : "binding";
  }

  function canJumpToStep(id) {
    if (id === "binding") return true;
    return Boolean(state?.binding_confirmed || state?.ready);
  }

  function stepNavActions(step) {
    const index = stepIndex(step);
    const prev = index > 0 ? ORDER[index - 1] : "";
    const next = index >= 0 && index < ORDER.length - 1 ? ORDER[index + 1] : "";
    const items = [];
    if (prev) items.push(button("prev-step", `← 上一步：${LABELS[prev] || prev}`));
    if (next && canJumpToStep(next) && step !== "binding" && step !== "model") {
      items.push(button("next-step", `下一步：${LABELS[next] || next} →`));
    }
    return items.join("");
  }

  function renderRail(step) {
    /* 分组进度导航：支持随时点击切换任意已解锁步骤，避免单向卡死。 */
    const items = progress();
    const byId = new Map(items.map(item => [item.id, item]));
    const groups = STEP_GROUPS.map(group => {
      const rows = group.steps.map(id => {
        const item = byId.get(id);
        if (!item) return "";
        const index = items.findIndex(entry => entry.id === id);
        const clickable = canJumpToStep(id);
        return `<li class="setup-progress-step ${item.complete ? "complete" : ""} ${item.id === step ? "current" : ""}">
          <button type="button" class="setup-progress-btn" data-setup-goto-step="${escape(id)}" ${!clickable || busy ? "disabled" : ""} ${item.id === step ? 'aria-current="step"' : ""}>
            <span class="setup-progress-marker">${item.complete ? "✓" : String(index + 1).padStart(2, "0")}</span>
            <span>${escape(item.label)}</span>
          </button>
        </li>`;
      }).join("");
      const complete = group.steps.every(id => byId.get(id)?.complete);
      const currentGroup = group.steps.includes(step);
      return `<li class="setup-progress-group ${complete ? "complete" : ""} ${currentGroup ? "current" : ""}">
        <strong>${escape(group.title)}</strong>
        <ol class="setup-progress-steps">${rows}</ol>
      </li>`;
    }).join("");
    return `<ol class="setup-progress" aria-label="首次连接进度">${groups}</ol>`;
  }

  function noticeMarkup() {
    if (!notice) return "";
    return `<p class="setup-notice" role="status">${escape(notice)}</p>`;
  }

  function connectionDiagnostic() {
    const failure = state?.host?.last_failure;
    const message = {staging_profile_conflict: "固定运行档的绑定条件发生变化，请检查 Bot 账号、私聊对象和人格。模型参数变化不会阻止连接。",
      host_binding_changed: "Bot 账号、私聊对象或人格绑定发生变化，请重新核对当前窗口。"}[failure?.code];
    return message ? `<p class="setup-inline-error" role="alert">${escape(message)}</p>` : "";
  }

  function button(action, label, {primary = false, disabled = false} = {}) {
    return `<button type="button" class="button${primary ? " primary" : ""}" data-setup-action="${escape(action)}" ${disabled || busy ? "disabled" : ""}>${escape(label)}</button>`;
  }

  function homeButton(label, primary = false) {
    return `<button type="button" class="button${primary ? " primary" : ""}" data-go="life">${escape(label)}</button>`;
  }

  const PROFILE_LABELS = {
    name:"姓名", species:"种族", birthday:"生日", age:"年龄感", gender:"性别", occupation:"职业 / 身份",
    identity:"身份经历", appearance_points:"外貌识别点", hair:"发型与发色", eyes:"眼部特征", clothing:"服饰风格",
    image_identity_hint:"图像识别线索", appearance:"外貌补充", personality:"性格", first_person:"自称与代词",
    speech_style:"说话方式", emotional_style:"情绪表达", social_distance:"社交距离", reaction_patterns:"典型反应",
    voice_examples:"口吻示例", signature_phrases:"标志性表达", persona_inner_voice_prompt:"内心独白声线", daily_habits:"日常习惯", key_lore:"关键设定",
    character_extra:"其他角色补充", motivations:"价值与目标", core_values:"重视的事", desire:"长期目标", hobbies:"爱好",
    boundaries:"互动边界", taboos:"禁忌", worldview_adaptation:"世界观时代适配", worldview_custom_note:"自定义世界观说明",
    world_name:"所处世界", era:"时代背景", tone:"世界基调", rules:"世界规则",
    scenes:"主要场景", network:"世界观关系网", world_extra:"其他世界设定", world:"世界设定补充",
    default_nickname:"对用户的称呼", user_gender:"用户性别", user_birthday:"生日或纪念日", user_occupation:"用户职业",
    role_relation:"用户与角色的关系", interaction:"相处方式", extra:"其他关系补充",
  };
  const TASK_LABELS = {
    "conversation.reply":"对话回复", "proactive.plan":"主动联系规划", "proactive.compose":"主动联系写作", "proactive.judge":"主动内容审核",
    "memory.reflect":"事实整理", "role.state.maintain":"角色状态", "calendar.plan":"日程规划",
    "role.growth.progress":"成长进展", "role.self_review":"自我复盘", "role.expression.learn":"表达学习",
    "role.expression.review":"回复表达复核", "role.expression.contact_review":"主动表达复核",
    "role.reading.consume":"阅读理解", "image.review":"图片审核", "context.caption":"图片描述",
    "screen.interpret":"识屏理解", "content.authoring":"内容创作", "image.prompt_authoring":"文生图文案与提示词润色", "role.journal":"日记与梦境",
  };

  function operationKey(prefix) {
    return window.crypto?.randomUUID?.() || `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2)}`;
  }

  function taskLabel(kind) {
    if (TASK_LABELS[kind]) return TASK_LABELS[kind];
    return kind.split(".").map(part => part.replace(/_/g, " ")).join(" · ");
  }

  function bindingFacts(binding) {
    if (!binding || !binding.participant_id) return "";
    return `<dl class="setup-facts">
      <div><dt>平台</dt><dd>${escape(product()?.platformLabel?.(binding) || "当前平台")}</dd></div>
      <div><dt>Bot 账号</dt><dd>${escape(legacyAccountLabel(binding))}</dd></div>
      <div><dt>私聊对象</dt><dd>${escape(legacyTargetLabel(binding))}</dd></div>
      <div><dt>AstrBot 人格</dt><dd>${escape(binding.persona_id === "[%None]" ? "默认人格" : binding.persona_id || "跟随当前会话")}</dd></div>
    </dl>`;
  }

  function isModelDirty() {
    const model = state?.model || {};
    const savedPrimary = configuredModelIdOf(model);
    const savedFallback = model.fallback_provider_id || "";
    const primaryChanged = Boolean(modelTouched && modelDraft !== savedPrimary);
    const fallbackChanged = Boolean(fallbackModelTouched && fallbackModelDraft !== savedFallback);
    const visionChanged = Boolean(visionModelTouched && visionModelDraft);
    return primaryChanged || fallbackChanged || visionChanged;
  }

  function capabilityTags(item) {
    const caps = Array.isArray(item?.capabilities) ? item.capabilities : [];
    const labels = [];
    if (caps.includes("text")) labels.push("文本");
    if (caps.includes("image")) labels.push("识图");
    if (caps.includes("video")) labels.push("视频");
    return labels.length ? ` [${labels.join("/")}]` : "";
  }

  function providerOptionLabel(item) {
    const base = item.name && item.name !== item.id ? `${item.name} · ${item.id}` : item.id;
    const modelPart = item.model && !base.includes(item.model) ? ` (${item.model})` : "";
    return `${base}${modelPart}${capabilityTags(item)}`;
  }

  function memoryCompanionStatus() {
    return state?.memory_companion || window.CompanionMemoryCompanionHint?.current?.() || null;
  }

  function memoryCompanionCardMarkup(context = "setup") {
    const info = memoryCompanionStatus();
    if (!info) return "";
    if (typeof window.CompanionMemoryCompanionHint?.renderCard === "function") {
      return window.CompanionMemoryCompanionHint.renderCard(info, {
        compact: false,
        allowDismiss: false,
        showWhenConnected: true,
        context,
      });
    }
    const connected = info.state === "connected" || info.state === "external_other";
    const summary = connected
      ? `长期记忆搭档「${info.display_name || "我会牢牢记住你"}」已连接。`
      : "当前仅启用本插件轻量内置记忆，长期记忆与深度回忆不完整，强烈建议安装配合插件「我会牢牢记住你」（astrbot_plugin_memory_companion）。";
    return `<section class="mc-hint-card ${connected ? "is-ok" : "is-warn"}" data-mc-hint-card data-mc-hint-state="${escape(info.state || "missing")}"><div class="mc-hint-head"><strong class="mc-hint-title">${connected ? "长期记忆搭档已就绪" : "当前仅启用轻量内置记忆"}</strong></div><p class="mc-hint-body">${escape(summary)}</p></section>`;
  }

  function discoveredPrivateWindows() {
    const rows = Array.isArray(setupTargets?.targets) ? setupTargets.targets : [];
    return rows.filter(item => item && item.scope_kind === "private"
      && item.participant_id && item.participant_id !== "*");
  }

  function renderInlineRoleCreator() {
    const accounts = Array.isArray(setupTargets?.accounts) ? setupTargets.accounts : [];
    const personas = Array.isArray(setupTargets?.personas) ? setupTargets.personas : [];
    if (!accounts.length) return "";
    const mappedCount = personas.filter(item => item.mapped).length;
    const activeAccount = accounts.find(item => `${item.platform_id}|${item.account_id}|${item.bot_id}` === setupRoleBotKey) || accounts[0];
    const activeKey = activeAccount ? `${activeAccount.platform_id}|${activeAccount.account_id}|${activeAccount.bot_id}` : "";
    const accountPersonas = personas.filter(item => item.bot_id === activeAccount?.bot_id);
    return `<section class="setup-inline-box" aria-label="机器人与角色人格">
      <div class="setup-inline-box-head">
        <div>
          <strong>机器人与角色人格</strong>
          <small>已发现 ${accounts.length} 个在线机器人账号 · 已映射 ${mappedCount} 个人格${mappedCount ? "（可直接复用）" : "（绑定管理员窗口时会自动建好默认映射，也可先新建自定义角色）"}</small>
        </div>
        <button type="button" class="button small" data-setup-action="toggle-role-creator" ${busy || setupRoleBusy ? "disabled" : ""}>${setupRoleEditorOpen ? "收起" : "+ 新增角色"}</button>
      </div>
      ${setupRoleEditorOpen ? `<div class="setup-role-creator">
        <label class="setup-model-field"><span>选择机器人账号</span>
          <select data-setup-role="bot" ${setupRoleBusy ? "disabled" : ""}>
            ${accounts.map(acc => {
              const key = `${acc.platform_id}|${acc.account_id}|${acc.bot_id}`;
              return `<option value="${escape(key)}" ${key === activeKey ? "selected" : ""}>${escape(legacyAccountLabel(acc))} · ${escape(product()?.platformLabel?.(acc) || acc.platform_id)}</option>`;
            }).join("")}
          </select>
        </label>
        <label class="setup-model-field"><span>角色名称（例如：晚星、小初）</span>
          <input type="text" data-setup-role="name" value="${escape(setupRoleName)}" maxlength="64" placeholder="给这个陪伴角色起个名字" ${setupRoleBusy ? "disabled" : ""}>
        </label>
        <fieldset class="setup-role-personas"><legend>绑定 AstrBot 人格（至少选 1 个）</legend>
          <div class="setup-role-persona-list">
            ${accountPersonas.map(item => `<label class="setup-role-persona-chip">
              <input type="checkbox" data-setup-role="persona" value="${escape(item.persona_id)}" ${setupRolePersonas.has(item.persona_id) ? "checked" : ""} ${item.mapped || setupRoleBusy ? "disabled" : ""}>
              <span>${escape(item.persona_id === "[%None]" ? "默认人格" : item.label || item.persona_id)}${item.mapped ? "（已归入角色）" : ""}</span>
            </label>`).join("") || `<p class="setup-question-note">当前账号暂无可新建的未分配人格。</p>`}
          </div>
        </fieldset>
        ${setupRoleMessage ? `<p class="setup-notice" role="status">${escape(setupRoleMessage)}</p>` : ""}
        <div class="setup-actions">
          <button type="button" class="button primary small" data-setup-action="save-inline-role" ${setupRoleBusy || !setupRoleName.trim() || !setupRolePersonas.size ? "disabled" : ""}>${setupRoleBusy ? "保存中…" : "创建角色并生效"}</button>
        </div>
      </div>` : ""}
    </section>`;
  }

  function renderDiscoveredWindowsPicker() {
    const windows = discoveredPrivateWindows();
    if (!windows.length) return "";
    const current = state?.binding || {};
    return `<section class="setup-inline-box" aria-label="快捷选择已发现私聊窗口">
      <div class="setup-inline-box-head">
        <div>
          <strong>方式一：直接从已发现的私聊窗口选择（免发指令）</strong>
          <small>已识别到 ${windows.length} 个私聊会话，直接点右侧按钮即可设为核心管理员窗口。</small>
        </div>
        <button type="button" class="button small" data-setup-action="refresh-targets" ${busy || setupTargetsBusy ? "disabled" : ""}>${setupTargetsBusy ? "读取中…" : "刷新列表"}</button>
      </div>
      <ul class="setup-window-list">
        ${windows.slice(0, 12).map(win => {
          const isCurrent = Boolean(state?.binding_confirmed
            && current.platform_id === win.platform_id
            && current.account_id === win.account_id
            && current.participant_id === win.participant_id);
          const payload = JSON.stringify({
            platform_id: win.platform_id || "",
            account_id: win.account_id || "",
            participant_id: win.participant_id || "",
            persona_id: (win.roles?.[0]?.persona_ids?.[0]) || "",
          });
          return `<li class="setup-window-row${isCurrent ? " is-active" : ""}">
            <div class="setup-window-meta">
              <strong>${escape(legacyTargetLabel(win))}</strong>
              <small>${escape(product()?.platformLabel?.(win) || win.platform_id || "QQ")} · ${escape(legacyAccountLabel(win))}</small>
            </div>
            ${isCurrent
              ? `<span class="setup-status-pill is-ok">当前管理员窗口</span>`
              : `<button type="button" class="button small primary" data-setup-select-window="${escape(payload)}" ${busy ? "disabled" : ""}>选为管理员窗口</button>`}
          </li>`;
        }).join("")}
      </ul>
    </section>`;
  }

  function renderBinding() {
    const binding = state?.binding || {};
    const command = "我会永远陪着你";
    if (binding.pending) {
      return `<section class="setup-stage">
        <p class="setup-kicker">第 1 步 · 核对窗口</p><h3>核对核心管理员窗口</h3>
        ${stageBanner("binding")}
        <p>已收到这条私聊里的绑定指令。核对它是你希望当前版本接收管理员指令、也作为主动消息主要投递窗口的私聊。</p>
        <p class="setup-command"><code>${escape(command)}</code></p>
        ${connectionDiagnostic()}
        ${bindingFacts(binding)}
        <p class="setup-confirm-copy">候选绑定只保存在本插件目录，不会触发聊天回复。平台、Bot 账号、私聊对象和人格都正确后，点「确认此窗口」。</p>
        <p class="setup-confirm-copy">如果这不是你希望的窗口，先在该私聊发送 <code>companion_unbind</code> 清除候选，再重新发送绑定指令。</p>
        ${noticeMarkup()}
        <div class="setup-actions">${button("confirm-binding", "确认此窗口", {primary: true})}${button("refresh", "重新读取")}</div>
      </section>`;
    }
    if (state?.binding_confirmed) {
      return `<section class="setup-stage">
        <p class="setup-kicker">第 1 步 · 已完成</p><h3>核心管理员窗口已绑定</h3>
        ${stageBanner("binding")}
        ${bindingFacts(binding)}
        <p>这个私聊窗口用于管理员控制，也是主动消息测试的目标。下一步配置模型后，当前版本才会建立运行实例。</p>
        <p class="setup-confirm-copy">要换到另一个私聊窗口、或这个人格在上游改过名字时，先在这里解除确认再重新绑定。已保存的角色映射、模型和记忆都不会被删除。</p>
        ${renderInlineRoleCreator()}
        ${renderDiscoveredWindowsPicker()}
        ${noticeMarkup()}
        <div class="setup-actions">${button("next-step", "继续配置模型", {primary: true})}${button("reset-binding", "解除确认并重新绑定")}</div>
      </section>`;
    }
    return `<section class="setup-stage">
      <p class="setup-kicker">第 1 步 · 约 2 分钟</p><h3>绑定核心管理员窗口</h3>
      ${stageBanner("binding")}
      ${renderInlineRoleCreator()}
      ${renderDiscoveredWindowsPicker()}
      <p>在希望当前版本接收管理员指令、也作为主动消息主要投递窗口的私聊中，发送固定指令：</p>
      <div class="setup-command-row"><p class="setup-command"><code>${escape(command)}</code></p><button type="button" class="button small" data-setup-action="copy-bind-command">复制指令</button></div>
      <p>回到这里核对平台、Bot 账号、私聊对象和人格，再由管理面板确认。若该账号使用多个人格，可发送 <code>我会永远陪着你 人格名</code> 指定。</p>
      <p class="setup-confirm-copy">绑定指令不会触发聊天回复，结果以本页核对为准。如果之前试过、页面却一直停在这里，先在该私聊发送 <code>companion_unbind</code>，再重新发送绑定指令。</p>
      ${connectionDiagnostic()}
      ${state?.settings_error ? `<p class="setup-inline-error">${escape(product()?.errorLabel?.(state.settings_error) || "运行设置尚未就绪，请核对账号、人格与模型。")}</p>` : ""}
      ${noticeMarkup()}
      <div class="setup-actions">${button("refresh", "我已发送，检查绑定", {primary: true})}</div>
    </section>`;
  }

  function renderSection(step) {
    const definitions = {
      knowledge: {number: "第 3 步 · 可选", title: "从人格整理角色设定", target: "role_profile", canSkip: true},
      relationships: {number: "第 4 步 · 可选", title: "整理熟人卡", target: "relationship_profile", canSkip: true},
    }[step];
    const complete = state?.completed?.includes(step);
    const skipped = state?.skipped?.includes(step);
    const target = definitions.target;
    const current = profileState?.[target];
    const draft = profileDraftTarget === target ? profileDraft : null;
    const fields = draft?.fields || {};
    const currentValues = current?.settings || {};
    const savedCount = countPersistedProfileFields(target, currentValues);
    const draftFields = Object.keys(fields).filter(name => profileSelected.has(name)
      || String(profileFieldDrafts[name] ?? fields[name] ?? "").trim());
    const fieldMarkup = draftFields.map(name => {
      const value = profileFieldDrafts[name] ?? fields[name] ?? "";
      const limit = Number(draft?.limits?.[name] || 0);
      const exists = Boolean(String(currentValues[name] || "").trim());
      const fieldErr = profileFieldErrors?.[name] || "";
      return `<label class="setup-profile-field${fieldErr ? " is-invalid" : ""}"><span><input type="checkbox" data-profile-select="${escape(name)}" ${profileSelected.has(name) ? "checked" : ""} ${busy ? "disabled" : ""}><strong>${escape(PROFILE_LABELS[name] || name)}</strong>${exists ? `<small>已有内容</small>` : ""}</span><textarea data-profile-field="${escape(name)}" rows="${value.length > 180 ? 5 : 3}" maxlength="${limit || 6000}"${fieldErr ? ' aria-invalid="true"' : ""} ${busy ? "disabled" : ""}>${escape(value)}</textarea><small class="setup-profile-count">${value.length}${limit ? ` / ${limit}` : ""}</small>${fieldErr ? `<small class="setup-profile-field-error" role="alert">${escape(fieldErr)}</small>` : ""}</label>`;
    }).join("");
    const missingBox = missingStepGuidance && missingStepGuidance.step === step
      ? `<div class="setup-missing-guidance" role="alert">
          <strong>还没保存真实内容，暂时不能标为「已完成」</strong>
          <ul>${(missingStepGuidance.missing || []).map(item => `<li>${escape(item)}</li>`).join("")}</ul>
          <div class="setup-actions">${button("generate-profile", draft ? "重新生成草稿" : "先从人格生成草稿", {primary: true, disabled: !current})}${button("skip-step", "改为暂时跳过")}</div>
        </div>`
      : "";
    return `<section class="setup-stage">
      <p class="setup-kicker">${definitions.number}</p><h3>${definitions.title}</h3>
      ${stageBanner(step)}
      ${step === "knowledge" ? memoryCompanionCardMarkup("setup-step-3") : ""}
      <p>${target === "role_profile" ? "系统可以先读取你当前人格和世界资料生成一份草稿，你改好满意的几项就能直接保存；不想填满全部，只填姓名和性格也可以。" : "整理伴侣平时怎么称呼你、你们的关系和相处习惯，只保存在你们这段私聊里；只填称呼和关系就能直接保存。"}</p>
      <label class="setup-profile-supplement"><span>${target === "role_profile" ? "补充已确认的角色事实" : "补充已确认的关系资料"}</span><textarea data-profile-supplement rows="3" maxlength="4000" ${busy ? "disabled" : ""} placeholder="${target === "role_profile" ? "例如：她是人造人，生日是第一次醒来的那天；表达担心时会比较含蓄。" : "例如：希望称呼我为小舟；我是角色的搭档，我们会直接提醒彼此休息。"}">${escape(profileSupplement[target] || "")}</textarea></label>
      ${current ? `<p class="setup-profile-source">当前角色：${escape(state?.binding?.persona_id === "[%None]" ? "默认人格" : state?.binding?.persona_id || "已绑定人格")} · 已保存 <b>${savedCount}</b> 项${savedCount === 0 ? "（保存至少 1 项后再点完成，或直接选择「暂时跳过」）" : ""}</p>` : ""}
      ${missingBox}
      ${profileNotes.length ? `<ul class="setup-profile-notes">${profileNotes.map(note => `<li>${escape(note)}</li>`).join("")}</ul>` : ""}
      ${draft ? `<section class="setup-profile-preview" aria-label="生成的资料草稿"><header><strong>${target === "role_profile" ? "角色档案草稿" : "熟人卡草稿"}</strong><span>${escape(draft.source?.name || "当前人格")}</span></header>${draft.source?.source_preview ? `<p>${escape(draft.source.source_preview)}</p>` : ""}${target === "role_profile" && draft.knowledge?.length ? `<details><summary>本次参考的世界资料 · ${draft.knowledge.length}</summary><ul>${draft.knowledge.map(item => `<li><strong>${escape(item.title)}</strong><span>${escape(item.source)}</span></li>`).join("")}</ul></details>` : ""}<div class="setup-profile-fields">${fieldMarkup || `<p>没有生成可审阅内容，请补充事实后重新生成。</p>`}</div><label class="setup-overwrite"><input type="checkbox" data-profile-overwrite ${profileOverwrite ? "checked" : ""} ${busy ? "disabled" : ""}><span>覆盖已有字段</span></label><div class="setup-actions">${button("save-profile", target === "role_profile" ? "保存所选角色设定" : "保存所选熟人卡", {primary: true, disabled: !draftFields.length || !current})}${button("generate-profile", "重新生成草稿")}</div></section>` : ""}
      ${!current && !notice ? `<p class="setup-loading">正在读取当前角色设定…</p>` : ""}
      ${complete || skipped ? `<p class="setup-recorded">${skipped ? "已选择暂时跳过" : "已标记完成"}</p>` : ""}
      ${noticeMarkup()}
      <div class="setup-actions">
        ${button("generate-profile", draft ? "重新生成人格草稿" : target === "role_profile" ? "从人格生成角色设定" : "从人格生成熟人卡", {primary: !draft, disabled: !current})}
        ${button("complete-step", complete ? "重新确认完成" : skipped ? "改为已完成" : "已完成这部分", {primary: true})}
        ${definitions.canSkip ? button("skip-step", "暂时跳过") : ""}
        ${stepNavActions(step)}
      </div>
    </section>`;
  }

  function renderProbeResultMarkup(probe) {
    if (!probe) return "";
    return `<p class="setup-probe-result ${probe.ok ? "is-ok" : "is-error"}" role="status">${probe.ok
      ? `✓ 连通正常 · 耗时 ${probe.latency_ms}ms${probe.model ? ` · 模型 ${escape(probe.model)}` : ""}`
      : `✗ 连通检测未通过（${escape(probe.status === "timeout" ? "超时" : probe.error || "失败")}）：${escape(probe.hint || "请核对 AstrBot 中的 Provider 配置。")}`}</p>`;
  }

  function renderModel() {
    const model = state?.model || {};
    const providers = Array.isArray(model.providers) ? model.providers : [];
    const providerId = currentModelProviderChoice();
    const effectivePrimary = providerId || String(model.provider_id || "");
    const canFollow = canFollowAutoModel(model);
    const savedFallback = model.fallback_provider_id || "";
    const rawFallback = fallbackModelTouched ? fallbackModelDraft : savedFallback;
    const fallbackId = rawFallback && rawFallback !== effectivePrimary ? rawFallback : "";
    const fallbackChoices = providers.filter(item => item.id !== effectivePrimary);
    const taskProviders = Array.isArray(modelTasks?.providers) ? modelTasks.providers : [];
    const tasks = Array.isArray(modelTasks?.tasks) ? modelTasks.tasks : [];
    const selectedProvider = providers.find(item => item.id === effectivePrimary);
    const effectiveChat = model.effective_chat_model || null;
    const selectedCaps = Array.isArray(selectedProvider?.capabilities) ? selectedProvider.capabilities : null;
    const primaryLacksVision = Boolean(selectedProvider && selectedCaps && !selectedCaps.includes("image"));
    const visionChoices = providers.filter(item => Array.isArray(item.capabilities) && item.capabilities.includes("image"));
    const dirty = isModelDirty();
    const probeForCurrent = modelProbeState && modelProbeState.provider_id === effectivePrimary ? modelProbeState : null;
    const emptyPrimaryLabel = canFollow
      ? (model.provider_id ? `始终跟随上级（AstrBot 当前模型：${escape(model.provider_id)}）` : "始终跟随上级（AstrBot 当前模型）")
      : "选择 Provider";
    const taskMarkup = tasks.map(task => {
      const draft = modelTaskDrafts[task.kind] || {};
      const providerChoice = taskFieldChoice(task, draft, "provider");
      const fallbackChoice = taskFieldChoice(task, draft, "fallback");
      const effectiveTaskPrimary = providerChoice === "__inherit__"
        ? String(task.fields.provider.inherited_value || task.fields.provider.value || "")
        : providerChoice;
      const inheritedPrimaryLabel = task.fields.provider.inherited_value
        ? `跟随陪伴通用模型（${escape(task.fields.provider.inherited_value)}）`
        : "跟随陪伴通用模型";
      const choices = taskProviders.filter(item => providerSupportsTask(task, item));
      const optionalVideoNote = task.kind === "conversation.video_narration" && !choices.length
        ? `<p class="setup-question-note">可选任务：无视频模型时留空自动跳过，不影响日常聊天与测试。</p>`
        : "";
      return `<details class="setup-task-route"><summary><strong>${escape(taskLabel(task.kind))}</strong><small>${escape(task.kind)} · ${escape(task.lane)}</small></summary><div class="setup-task-route-fields">${optionalVideoNote}<label><span>主 Provider</span><select data-setup-model-task="${escape(task.kind)}" data-setup-model-field="provider" ${busy || !choices.length ? "disabled" : ""}><option value="__inherit__" ${providerChoice === "__inherit__" ? "selected" : ""}>${inheritedPrimaryLabel}</option>${choices.map(item => `<option value="${escape(item.id)}" ${providerChoice === item.id ? "selected" : ""}>${escape(item.name || item.id)}</option>`).join("")}</select></label><label><span>备用 Provider</span><select data-setup-model-task="${escape(task.kind)}" data-setup-model-field="fallback" ${busy || !choices.length ? "disabled" : ""}><option value="">不设置</option><option value="__inherit__" ${fallbackChoice === "__inherit__" ? "selected" : ""}>跟随陪伴通用模型</option>${choices.filter(item => item.id !== effectiveTaskPrimary).map(item => `<option value="${escape(item.id)}" ${fallbackChoice === item.id ? "selected" : ""}>${escape(item.name || item.id)}</option>`).join("")}</select></label>${button(`save-task:${task.kind}`, "保存路由", {disabled: !choices.length})}</div></details>`;
    }).join("");
    return `<section class="setup-stage setup-question-stage">
      ${stageBanner("model")}
      ${connectionDiagnostic()}
      <div class="setup-question-card">
        <p class="setup-kicker">${escape(stepMeta("model").tag)} · 本步只问一件事</p>
        <h3>先选一个陪伴通用模型（全局默认）</h3>
        <p>日常聊天仍然使用 AstrBot 当前人格和主模型；这里只决定主动联系、日程、状态和事实整理这些后台任务默认使用哪个模型（原称「共享启动模型」）。</p>
        ${effectiveChat ? `<p class="setup-chat-model-pill"><strong>日常对话主模型（只读）：</strong>${escape(effectiveChat.name || effectiveChat.id)}${effectiveChat.model ? ` · ${escape(effectiveChat.model)}` : ""}（由 AstrBot 主链管理，无需在此修改）</p>` : ""}
        <ul class="setup-question-points">
          <li>选择陪伴通用模型（全局默认）：默认始终跟随上级（AstrBot 当前模型），也可单独固定一个稳定的文本模型</li>
          <li>保存后会沿用为后台任务的默认模型，仍可随时修改或逐项覆盖</li>
          <li>任务路由可以稍后在「模型与连接」中按任务自由勾选哪些跟随上级，不影响角色设定</li>
        </ul>
        ${providers.length ? `<label class="setup-model-field"><span>陪伴通用模型（全局默认 · 初始主 Provider） <span class="setup-recommendation">推荐只选这里</span></span>
          <div class="setup-model-select-row">
            <select name="setup-provider" ${busy ? "disabled" : ""}>
              <option value="" ${providerId === "" ? "selected" : ""}>${emptyPrimaryLabel}</option>
              ${providers.map(item => `<option value="${escape(item.id)}" ${providerId === item.id ? "selected" : ""}>${escape(providerOptionLabel(item))}</option>`).join("")}
            </select>
            <button type="button" class="button small" data-setup-action="probe-model" ${busy || modelProbeBusy || !effectivePrimary ? "disabled" : ""}>${modelProbeBusy ? "测试中…" : "测一下"}</button>
          </div></label>
          <div class="setup-probe-slot" data-setup-probe-slot>${renderProbeResultMarkup(probeForCurrent)}</div>
          <label class="setup-model-field"><span>全局备用模型（可选，主模型波动时自动回退）</span>
          <select name="setup-fallback-provider" ${busy ? "disabled" : ""}>
            <option value="">不使用备用模型</option>
            ${fallbackChoices.map(item => `<option value="${escape(item.id)}" ${fallbackId === item.id ? "selected" : ""}>${escape(providerOptionLabel(item))}</option>`).join("")}
          </select></label>
          ${primaryLacksVision ? `<div class="setup-vision-warning" role="status">
            <strong>提醒：当前所选通用模型不支持图片理解</strong>
            <p>主动联系、日程与事实整理仍可正常运行，但看图转述、图片摘要与识屏理解需要支持视觉的模型。</p>
            ${visionChoices.length ? `<label class="setup-model-field"><span>单独指定识图模型（可选，一键配置全部视觉任务）</span>
              <select name="setup-vision-provider" ${busy ? "disabled" : ""}>
                <option value="">暂不指定（稍后在模型与连接配置）</option>
                ${visionChoices.map(item => `<option value="${escape(item.id)}" ${visionModelDraft === item.id ? "selected" : ""}>${escape(providerOptionLabel(item))}</option>`).join("")}
              </select></label>`
              : `<p class="setup-question-note">当前 AstrBot 里暂未检测到带「识图」能力的 Provider；如果暂不使用看图或识屏可直接继续。</p>`}
          </div>` : ""}
          ${selectedProvider ? `<p class="setup-question-note">当前选择：${providerId ? escape(selectedProvider.name || selectedProvider.id) : `始终跟随上级（当前：${escape(selectedProvider.name || selectedProvider.id)}）`}${dirty ? "（有未保存的改动，点下方按钮立即保存生效）" : "。保存后先作为插件后台任务的默认入口。"}</p>` : ""}`
          : `<p class="setup-inline-error">AstrBot 当前没有已加载的文本 Provider。请先在 AstrBot 的提供商管理中添加模型，再回来刷新。</p>`}
        ${state?.settings_error ? `<p class="setup-inline-error">${escape(state.settings_error)}</p>` : ""}
        ${noticeMarkup()}
        <div class="setup-actions">${state?.prepared && !dirty
          ? `${button("complete-step", "继续到角色设定", {primary: true})}${button("save-model", "重新应用模型", {disabled: !providers.length || (!providerId && !canFollow)})}`
          : button("save-model", state?.prepared ? "保存并应用模型" : "保存并继续", {primary: true, disabled: !providers.length || (!providerId && !canFollow)})}
          ${providers.length ? button("refresh", "刷新 Provider") : ""}
          ${stepNavActions("model")}
        </div>
      </div>
      ${state?.prepared ? `<details class="setup-model-advanced">
        <summary>任务模型路由 · 高级设置（${tasks.length} 项，可稍后再改）</summary>
        <p class="setup-question-note">不打开也可以正常使用。只有当你希望主动联系、日程或记忆使用不同模型时，才需要在这里逐项覆盖。</p>
        ${taskMarkup || `<p class="setup-inline-error">${modelTasks ? "当前没有已注册的任务路由。" : "任务路由尚未读取，请刷新后重试。"}</p>`}
      </details>` : ""}
    </section>`;
  }

  const PROACTIVE_TEST_STAGE_LABELS = {
    authorization: "管理授权", binding: "核心窗口绑定", runtime: "运行实例",
    settings: "主动联系设置", purpose: "联系目的", trusted_candidate: "测试机会",
    model_route: "模型路由", model_generation: "模型生成", persona_review: "人格复核",
    delivery: "平台投递", receipt: "投递回执",
  };
  const PROACTIVE_TEST_FAILURE_SUGGESTIONS = {
    dashboard_identity_required: "请从已登录的 AstrBot Dashboard 打开陪伴小屋；QQ 核心管理员绑定不能代替 Dashboard 登录。",
    unbound_identity: "当前 Dashboard 账号尚未完成本体身份绑定，请重新登录管理界面并刷新状态。",
    core_access_required: "当前 Dashboard 账号缺少核心管理权限，请由仍有权限的管理员核对授权。",
    scope_not_granted: "当前 Dashboard 账号没有此配置范围的授权，请核对角色与私聊窗口。",
    authorization_denied: "当前 Dashboard 账号没有管理此配置的权限；请核对 Dashboard 授权与已绑定的核心私聊窗口。",
    "core.authorization.denied": "核心授权未通过。先核对 AstrBot 版本是否至少为 4.27.2，再分别检查 Dashboard 管理权限和核心私聊窗口绑定。",
    setup_contact_generation_failed: "生成任务已结束，请检查模型路由与该任务的失败原因。",
    model_task_unregistered: "当前角色尚未配置主动联系模型任务。",
    model_provider_unavailable: "主动联系模型不可用，请检查模型路由。",
    model_budget_exhausted: "主动消息模型的每日额度已用完。",
    contact_diagnostic_source_required: "当前没有可核验的测试契机。",
    setup_test_interrupted: "上次测试已中断，投递结果仍需核对。",
    setup_contact_timeout: "本次等待已结束，投递结果仍需核对。",
    delivery_result_unknown: "平台尚未返回确定的投递回执。",
  };

  function proactiveTestProgressMarkup() {
    const test = state?.proactive_test;
    const stages = Array.isArray(test?.stages) ? test.stages : [];
    const labels = {passed: "已完成", running: "进行中", pending: "待处理",
      failed: "失败", skipped: "已跳过", not_required: "无需执行"};
    const progress = stages.map(item => `<li>${escape(PROACTIVE_TEST_STAGE_LABELS[item.stage] || item.stage)}：${escape(labels[item.state] || item.state)}${item.detail ? ` · ${escape(item.detail)}` : ""}</li>`).join("");
    const code = typeof test?.error_code === "string" ? test.error_code : "";
    return `${progress ? `<ol class="setup-checklist" aria-label="主动测试进度">${progress}</ol>` : ""}${code ? `<p class="setup-inline-error" role="alert">${escape(PROACTIVE_TEST_FAILURE_SUGGESTIONS[code] || "本次测试未完成，请核对模型与投递状态。")}（${escape(code)}）</p>` : ""}`;
  }

  function healthChecklistMarkup({showRefresh = true} = {}) {
    const checks = Array.isArray(setupHealth?.checks) ? setupHealth.checks : [];
    if (!checks.length) return "";
    const statusLabels = {ok: "就绪", warn: "建议关注", error: "待修复"};
    const okCount = checks.filter(item => item.status === "ok").length;
    return `<section class="setup-health-box" aria-label="就绪体检清单">
      <div class="setup-inline-box-head">
        <div>
          <div class="setup-health-title-row">
            <strong>陪伴就绪一键体检</strong>
            <span class="setup-health-score">${okCount} / ${checks.length} 项就绪</span>
          </div>
          <small>${setupHealth.can_finish ? "全部必选项已就绪，随时可以安心陪伴。" : "还有必选项待完善，点击卡片右侧箭头即可直达修复。"}</small>
        </div>
        ${showRefresh ? `<button type="button" class="button small" data-setup-action="check-health" ${busy || setupHealthBusy ? "disabled" : ""}>${setupHealthBusy ? "体检中…" : "重新体检"}</button>` : ""}
      </div>
      <ul class="setup-health-list">
        ${checks.map(item => {
          const st = item.status || "warn";
          const actionBtn = item.id === "memory" && st === "warn" && typeof window.CompanionMemoryCompanionHint?.openGuideDialog === "function"
            ? `<button type="button" class="button small setup-health-link" data-mc-hint-action="open-guide">安装指南 →</button>`
            : st !== "ok" && item.fix_step && ORDER.includes(item.fix_step)
              ? `<button type="button" class="button small setup-health-link" data-setup-goto-step="${escape(item.fix_step)}" ${busy ? "disabled" : ""}>去修复 →</button>`
              : "";
          return `<li class="setup-health-item is-${escape(st)}">
            <div class="setup-health-card-top">
              <span class="setup-health-dot is-${escape(st)}" aria-hidden="true"></span>
              <strong>${escape(item.label || item.id)}</strong>
              <span class="setup-status-pill is-${escape(st)}">${escape(statusLabels[st] || "待核对")}</span>
            </div>
            <small class="setup-health-summary">${escape(item.summary || "")}</small>
            ${actionBtn ? `<div class="setup-health-card-foot">${actionBtn}</div>` : ""}
          </li>`;
        }).join("")}
      </ul>
    </section>`;
  }

  function renderProactiveTest() {
    const test = state?.proactive_test;
    if (state?.ready) {
      const accepting = Boolean(state?.host?.accepting);
      const receiptText = test?.state === "received"
        ? `你已确认收到测试消息 · ${escape(test?.confirmed_at || test?.finished_at || "")}`
        : test?.state === "delivered"
        ? `平台已确认发送测试消息 · ${escape(test?.finished_at || "")}`
        : state?.finished_at
        ? `已通过体检确认就绪 · ${escape(state.finished_at)}`
        : "首次设置进度已保留";
      return `<section class="setup-stage setup-finished">
        <p class="setup-kicker">首次连接</p><h3>首次设置已完成</h3>
        <p>核心管理员窗口、模型与初始资料已记录。之后直接使用陪伴小屋和聊天窗口，不需要重新走向导。</p>
        <p class="setup-test-receipt setup-connection-state ${accepting ? "" : "is-stopped"}">${accepting ? "当前版本正在接收消息" : "首次设置已保留，当前运行实例尚未接收消息"}</p>
        <p class="setup-test-receipt">${receiptText}</p>
        <div class="setup-actions">${accepting ? button("open-proactive-diagnostic", "测试主动消息") : button("reconnect-host", "重新连接", {primary: true})}${homeButton("进入陪伴小屋", !accepting)}</div>
      </section>`;
    }
    const canFinishDirectly = Boolean(setupHealth ? setupHealth.can_finish : (state?.binding_confirmed && state?.model?.provider_id));
    if (test?.state === "started") {
      return `<section class="setup-stage">
        <p class="setup-kicker">第 8 步 · 验证使用</p><h3>主动测试进行中</h3>
        ${healthChecklistMarkup()}
        ${proactiveTestProgressMarkup()}${noticeMarkup()}
        <div class="setup-actions">${button("confirm-test-received", "已收到测试消息", {primary: true})}${button("refresh", "刷新状态")}${homeButton("进入陪伴小屋")}${stepNavActions("proactive_test")}</div>
      </section>`;
    }
    if (test?.state === "unknown") {
      return `<section class="setup-stage">
        <p class="setup-kicker">第 8 步 · 验证使用</p><h3>主动测试结果未知</h3>
        <p>本次测试尚无确定结果。</p>
        ${healthChecklistMarkup()}
        ${proactiveTestProgressMarkup()}${noticeMarkup()}
        <div class="setup-actions">${button("confirm-test-received", "已收到测试消息", {primary: true})}${button("refresh", "刷新状态")}${homeButton("进入陪伴小屋")}${stepNavActions("proactive_test")}</div>
      </section>`;
    }
    if (test?.state === "failed") {
      return `<section class="setup-stage"><p class="setup-kicker">第 8 步 · 验证使用</p><h3>主动联系没有送达</h3>${healthChecklistMarkup()}${proactiveTestProgressMarkup()}${noticeMarkup()}<label class="setup-opt-in"><input type="checkbox" data-setup-proactive-opt-in ${proactiveOptIn ? "checked" : ""} ${busy ? "disabled" : ""}><span>我同意当前版本向已绑定的管理员私聊发送一次主动联系测试</span></label><div class="setup-actions">${button("proactive-test", "重新运行主动联系", {primary: true, disabled: !proactiveOptIn})}${canFinishDirectly ? button("finish-setup", "跳过主动测试，直接完成并启动") : ""}${button("refresh", "刷新状态")}${homeButton("进入陪伴小屋")}${stepNavActions("proactive_test")}</div></section>`;
    }
    return `<section class="setup-stage">
      <p class="setup-kicker">第 8 步 · 约 1 分钟</p><h3>测试主动消息</h3>
      ${stageBanner("proactive_test")}
      ${healthChecklistMarkup()}
      <p>测试经过当前角色的模型、策略检查和真实投递。首次还没有私聊历史时，会使用一条测试情境。你可以直接完成并启动，也可以勾选同意后发送测试。</p>
      <label class="setup-opt-in"><input type="checkbox" data-setup-proactive-opt-in ${proactiveOptIn ? "checked" : ""} ${busy ? "disabled" : ""}><span>我同意当前版本向已绑定的管理员私聊发送一次主动联系测试</span></label>
      ${noticeMarkup()}
      <div class="setup-actions">${button("proactive-test", "运行主动联系测试", {primary: true, disabled: !proactiveOptIn})}${canFinishDirectly ? button("finish-setup", "跳过测试，直接完成并启动") : ""}${stepNavActions("proactive_test")}</div>
    </section>`;
  }

  function renderUnavailable() {
    return `<section class="setup-stage">
      <h3>${progressError ? "设置进度文件需要修复" : "暂时读不到设置进度"}</h3>
      <p>${escape(notice || progressErrors[progressError] || "Dashboard 与当前版本管理接口暂时没有连通。")}</p>
      <div class="setup-actions">${button("refresh", "重新读取", {primary: true})}
        ${progressError ? button("reset-progress", "备份并重置引导进度") : ""}</div>
    </section>`;
  }

  /* 升级引导卡：自动接续无法确认的绑定时，显示缺项并保留手动核对入口。 */
  function upgradeCard() {
    const upgrade = state?.upgrade;
    if (upgrade?.present && !upgrade.configured) {
      const people = (upgrade.targets || []).map(item => item.participant_id).join("、");
      const voices = (upgrade.personas || []).map(item => item.persona_id).join("、");
      return `<section class="setup-upgrade-review" aria-labelledby="setup-upgrade-title">
        <header class="setup-upgrade-review-header"><h3 id="setup-upgrade-title">已识别旧版配置</h3></header>
        <dl class="setup-upgrade-facts">
          <div><dt>角色人格</dt><dd>${escape(voices || "待确认")}</dd></div>
          <div><dt>私聊对象</dt><dd>${escape(people || "待确认")}</dd></div>
          <div><dt>模型</dt><dd>${escape(upgrade.provider_id || "待确认")}</dd></div>
          <div><dt>群聊</dt><dd>${(upgrade.groups || []).length} 个</dd></div>
        </dl>
        <footer class="setup-upgrade-review-actions">
          <p>${upgrade.can_prepare ? "确认后继续迁移角色资料与历史数据。" : "请先在「账号与会话」核对在线账号、人格与模型。"}</p>
          ${button("prepare-upgrade", "确认并接续旧版配置", {primary: true, disabled: !upgrade.can_prepare})}
        </footer>
      </section>`;
    }
    const install = legacyFinding?.install;
    if (upgrade?.present && upgrade.configured && !install) {
      return `<section class="setup-upgrade-card" aria-labelledby="setup-upgrade-title">
        <div><span class="setup-kicker">旧版升级</span><h3 id="setup-upgrade-title">旧版连接已接续</h3>
        <p class="setup-upgrade-path">账号、人格与模型连接已沿用。需要导入旧版配置或历史资料可随时点右侧「继续迁移」；若已迁完或暂不导入，直接继续下方设置与主动消息测试即可。</p></div>
        ${button("open-migration", "继续迁移")}
      </section>`;
    }
    if (!install?.v1_present || install.phase === "new_user") return "";
    if (install.phase === "upgrade_restart_check") {
      return `<section class="setup-upgrade-card" aria-labelledby="setup-upgrade-title">
        <div><span class="setup-kicker">从旧版升级</span><h3 id="setup-upgrade-title">${install.configuration_scope_unknown ? "发现旧迁移记录" : "配置已迁移"}，${install.restart_observed ? "请完成重启核对" : "等待重启核对"}</h3>
        <p class="setup-upgrade-path">${install.configuration_scope_unknown ? "旧记录未保存配置范围，请核对后在下方补迁遗漏设置。" : "资料迁移状态单独处理；旧版文件仍保留。"}</p></div>
        <button type="button" class="button primary" data-setup-action="open-migration">去迁移页核对</button>
      </section>`;
    }
    if (install.phase === "upgrade_cleanup") {
      const completionTitle = install.restart_required && install.restart_observed
        ? "重启核对已完成" : "配置已核对，无需重启";
      return `<section class="setup-upgrade-card" aria-labelledby="setup-upgrade-title">
        <div><span class="setup-kicker">从旧版升级</span><h3 id="setup-upgrade-title">${completionTitle}</h3>
        <p class="setup-upgrade-path">资料迁移需单独查看；确认无遗漏后可手动归档旧版文件。</p></div>
        <button type="button" class="button" data-setup-action="open-migration">查看迁移记录</button>
      </section>`;
    }
    if (!install.pending) return "";
    return `<section class="setup-upgrade-card" aria-labelledby="setup-upgrade-title">
      <div><span class="setup-kicker">从旧版升级</span><h3 id="setup-upgrade-title">旧版的数据还在，按顺序走一遍就能接上</h3>
      <ol><li>先确认自动识别出的当前版本账号与角色；多个候选时再选择对应关系。</li>
      <li>点「去迁移页」继承旧版可转换配置，这一步不需要重新填写模型参数。</li>
      <li>重启后核对回复；角色资料可在同一页按需映射导入。</li></ol>
      <p class="setup-upgrade-path">无法唯一确认目标时，页面会要求补充对应关系，不会自动猜测。</p>
      <p class="setup-upgrade-path">旧版位置：${escape(install.v1_root || "")}</p></div>
      <button type="button" class="button primary" data-setup-action="open-migration">去迁移页</button>
    </section>`;
  }

  /* 开始使用 = 植物系清雅欢迎卡 + 双列 Bento 就绪体检 + 常用设置导览。 */
  function renderStartGuide() {
    const items = ADVANCED_BLOCKS.map((item, index) => `<li class="setup-guide-item">
      <span class="setup-guide-number">${String(index + 1).padStart(2, "0")}</span>
      <div class="setup-guide-copy"><h3>${escape(item.label)}</h3><p>${escape(item.note)}</p></div>
      <button type="button" class="button small" data-setup-open-block="${escape(item.id)}">展开设置</button>
    </li>`).join("");
    const mcInfo = memoryCompanionStatus();
    const mcCard = mcInfo && ["missing", "disabled", "bridge_disabled"].includes(mcInfo.state)
      ? memoryCompanionCardMarkup("setup-ready")
      : "";
    const accepting = Boolean(state?.host?.accepting);
    return `<div class="setup-shell setup-complete-shell setup-guide-shell">
      <header class="setup-header setup-hero-card">
        <div class="setup-hero-top">
          <div class="setup-header-copy">
            <div class="setup-hero-badges">
              <span class="setup-kicker">我会永远陪着你</span>
              <span class="setup-hero-status${accepting ? " is-live" : ""}">
                <i class="setup-hero-dot" aria-hidden="true"></i>
                ${accepting ? "首次设置已完成 · 正在陪伴" : "首次设置已完成 · 配置已就绪"}
              </span>
            </div>
            <h2>开始使用 · 常用设置导览</h2>
            <p class="setup-header-sub">按使用频率整理了 ${ADVANCED_BLOCKS.length} 组常用设置，点开即可就地调整；也可以随时复检环境或重新走一遍开箱向导。</p>
          </div>
          <div class="setup-header-actions setup-hero-primary">
            <button type="button" class="button primary" data-setup-action="open-quickstart">🌿 极速开箱向导</button>
            <button type="button" class="button" data-setup-action="check-health" ${setupHealthBusy ? "disabled" : ""}>${setupHealthBusy ? "体检中…" : "一键体检"}</button>
            ${homeButton("进入陪伴小屋")}
          </div>
        </div>
        <div class="setup-hero-tools" aria-label="更多向导与工具">
          <span class="setup-hero-tools-label">更多工具</span>
          <button type="button" class="setup-hero-tool" data-setup-action="start-tour">界面导览</button>
          <button type="button" class="setup-hero-tool" data-setup-action="reopen-wizard">重新打开分步向导</button>
          <button type="button" class="setup-hero-tool" data-setup-action="advanced-open">快速配置</button>
        </div>
      </header>
      ${upgradeCard()}
      ${mcCard}
      ${healthChecklistMarkup()}
      ${noticeMarkup()}
      <ol class="setup-guide-list" aria-label="配置引导">${items}</ol>
      ${renderProactiveTest()}
    </div>`;
  }

  function render() {
    if (!root) return;
    if (progressError || !state?.prepared || advancedOpen || (state.ready && !wizardReopened)
        || (state.upgrade?.present && !state.upgrade?.configured) || !STEP_EDITORS[currentStep()]) stopStepEditor();
    stopQuickWorkspace();
    onState?.({upgrading: Boolean(state?.upgrade?.present && !state?.upgrade?.configured)});
    if (progressError || !state) {
      root.innerHTML = `<div class="setup-shell setup-complete-shell">${notice || progressError ? renderUnavailable()
        : `<p class="setup-loading" role="status">正在读取设置进度…</p>`}</div>`;
      return;
    }
    if (advancedOpen && (state.ready || state.prepared)) {
      root.innerHTML = renderAdvanced();
      mountQuickWorkspace();
      return;
    }
    if (state.upgrade?.present && !state.upgrade?.configured) {
      root.innerHTML = `<div class="setup-shell setup-upgrade-shell">
        <ol class="setup-upgrade-steps" aria-label="升级进度">
          <li ${state.upgrade.configured ? 'class="complete"' : 'aria-current="step"'}><span>${state.upgrade.configured ? "✓" : "1"}</span><strong>接续配置</strong></li>
          <li ${state.upgrade.configured ? 'aria-current="step"' : ""}><span>2</span><strong>迁移资料</strong></li>
          <li><span>3</span><strong>验证使用</strong></li>
        </ol>
        ${upgradeCard()}
        ${notice ? `<p class="setup-notice setup-inline-error" role="status">${escape(notice)}</p><div class="setup-actions">${button("refresh", "重新读取状态")}</div>` : ""}
      </div>`;
      return;
    }
    if (quickstartOpen && window.CompanionQuickstartWizard) {
      root.innerHTML = '<div id="setupQuickstartHost"></div>';
      const qHost = root.querySelector("#setupQuickstartHost");
      if (qHost) {
        window.CompanionQuickstartWizard.mount(qHost, {
          onDone: () => { quickstartOpen = false; },
          onSwitchFull: () => { quickstartOpen = false; wizardReopened = true; render(); },
        });
      }
      return;
    }
    if (state.ready && !wizardReopened) {
      root.innerHTML = renderStartGuide();
      return;
    }
    const step = currentStep();
    const content = step === "binding" ? renderBinding()
      : step === "model" ? renderModel()
      : step === "proactive_test" ? renderProactiveTest()
      : STEP_EDITORS[step] ? renderSettingsStep(step)
      : renderSection(step);
    const current = stepIndex(step);
    root.innerHTML = `<div class="setup-shell">
      <header class="setup-header">
        <div class="setup-header-copy"><span class="setup-kicker">我会永远陪着你</span><h2>开始使用${wizardReopened ? " · 配置向导" : ""}</h2>
          <p class="setup-header-sub">第 ${current + 1} 步 / 共 ${ORDER.length} 步 · ${escape((STEP_GROUPS.find(group => group.steps.includes(step)) || {}).title || "")} · 点击步骤可随时来回切换</p></div>
        <div class="setup-header-actions">${wizardReopened ? `<button type="button" class="button" data-setup-action="close-wizard">返回导览总览</button>` : ""}${state.prepared ? `<button type="button" class="button" data-setup-action="advanced-open">快速配置</button>` : ""}<span class="setup-step-count">${String(current + 1).padStart(2, "0")} / ${String(ORDER.length).padStart(2, "0")}</span></div>
        <div class="setup-header-progress" aria-hidden="true"><i style="width:${((current + 1) / ORDER.length * 100).toFixed(1)}%"></i></div>
      </header>
      ${renderRail(step)}<div class="setup-content${step === "model" ? " setup-question-mode" : ""}">${upgradeCard()}${content}${nextStepPreview(step)}</div>
    </div>`;
    scrollActiveStepIntoView();
    if (STEP_EDITORS[step] && state.prepared) mountStepEditor(step);
  }

  function scrollActiveStepIntoView() {
    const rail = root?.querySelector?.(".setup-progress");
    const active = rail?.querySelector?.('.setup-progress-btn[aria-current="step"]');
    if (!rail || !active || !(rail.scrollWidth > rail.clientWidth + 2)) return;
    let targetLeft = 0;
    if (typeof rail.getBoundingClientRect === "function" && typeof active.getBoundingClientRect === "function") {
      const railRect = rail.getBoundingClientRect();
      const activeRect = active.getBoundingClientRect();
      targetLeft = Math.max(0, rail.scrollLeft + (activeRect.left - railRect.left) - (railRect.width - activeRect.width) / 2);
    } else if (typeof active.offsetLeft === "number") {
      targetLeft = Math.max(0, active.offsetLeft - (rail.clientWidth - (active.offsetWidth || 0)) / 2);
    }
    const motion = typeof document !== "undefined" ? document.documentElement?.dataset?.motion : "";
    const reduce = motion === "off"
      || (typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches === true);
    if (typeof rail.scrollTo === "function") {
      rail.scrollTo({left: targetLeft, behavior: reduce ? "auto" : "smooth"});
    } else {
      rail.scrollLeft = targetLeft;
    }
  }

  async function loadSetupTargets({force = false} = {}) {
    if (setupTargetsBusy) return;
    if (setupTargetsLoaded && !force) return;
    setupTargetsBusy = true;
    const ticket = generation;
    try {
      const result = await api("GET", "/targets");
      if (ticket !== generation) return;
      if (result && typeof result === "object" && (Array.isArray(result.accounts) || Array.isArray(result.targets))) {
        setupTargets = result;
        setupTargetsLoaded = true;
        if (!setupRoleBotKey && result.accounts?.[0]) {
          const acc = result.accounts[0];
          setupRoleBotKey = `${acc.platform_id}|${acc.account_id}|${acc.bot_id}`;
        }
      }
    } catch (_) {
      /* 发现列表读取失败不阻断原有指令绑定流程 */
    } finally {
      setupTargetsBusy = false;
    }
  }

  async function loadSetupHealth({force = false} = {}) {
    if (setupHealthBusy) return;
    if (setupHealth && !force) return;
    setupHealthBusy = true;
    const ticket = generation;
    try {
      const result = await api("GET", "/health");
      if (ticket !== generation) return;
      if (result && Array.isArray(result.checks) && result.checks.length) {
        setupHealth = result;
      }
    } catch (_) {
      /* 体检端点不可用时保持现有状态 */
    } finally {
      setupHealthBusy = false;
    }
  }

  async function loadStepData(result) {
    let loadError = "";
    const step = currentStep();
    const quickModelsNeeded = advancedOpen && advancedBlock === "runtime" && result?.prepared;
    if (result?.prepared && ((step === "model" && (modelDraft || result?.model?.provider_id)) || quickModelsNeeded)) {
      loadError = await refreshModelTasks();
    } else if (!quickModelsNeeded) {
      modelTasks = null;
      modelTasksStatus = "idle";
      modelTasksError = "";
    }
    if (["knowledge", "relationships"].includes(step) && result?.prepared) {
      try { profileState = await api("GET", "/profile"); }
      catch (error) { profileState = null; loadError = errorText(error, "角色档案暂时无法读取。"); }
    } else if (!["knowledge", "relationships"].includes(step)) profileState = null;
    if (step === "binding" && (!result?.ready || wizardReopened)) {
      await loadSetupTargets();
    }
    if (step === "proactive_test" && (!result?.ready || wizardReopened)) {
      await loadSetupHealth();
    }
    if (loadError) notice = loadError;
  }

  async function refresh() {
    const ticket = ++generation;
    try {
      const result = await api("GET", "/status");
      if (ticket !== generation) return;
      state = result;
      progressError = "";
      if (result?.memory_companion) {
        window.CompanionMemoryCompanionHint?.seed?.(result.memory_companion);
      }
      /* 成功读到新状态后，上一轮网络失败提示必须消失；子步骤若读失败，
         loadStepData() 会再写入更具体的提示。 */
      notice = "";
      modelDraft = configuredModelIdOf(result?.model);
      modelTouched = false;
      fallbackModelDraft = result?.model?.fallback_provider_id || "";
      fallbackModelTouched = false;
      visionModelDraft = "";
      visionModelTouched = false;
      if (pendingQuickBlock && (result?.ready || result?.prepared)) {
        advancedBlock = ADVANCED_BLOCKS.some(item => item.id === pendingQuickBlock) ? pendingQuickBlock : ADVANCED_BLOCKS[0].id;
        advancedOpen = true;
        pendingQuickBlock = "";
      }
      await loadStepData(result);
      render();
      if (!legacyFinding && legacyModule()?.discoverInstall) {
        void legacyModule().discoverInstall().then(found => {
          if (ticket !== generation || !root || !found) return;
          legacyFinding = found;
          render();
        }).catch(() => {});
      }
      if (result?.proactive_test?.state === "started") void watchProactive();
    } catch (error) {
      if (ticket !== generation) return;
      const code = error?.code || error?.message;
      progressError = Object.hasOwn(progressErrors, code) ? code : "";
      notice = errorText(error, "当前版本管理接口暂时没有连通。");
      render();
    }
  }

  async function generateProfileDraft() {
    const target = currentStep() === "relationships" ? "relationship_profile" : "role_profile";
    const productApi = product();
    const bridge = productApi?.bridgeNow?.() || (productApi?.bridgeFor ? await productApi.bridgeFor() : window.AstrBotPluginPage);
    if (!bridge?.apiPost) throw new Error("Dashboard 页面接口尚未连接。");
    const route = productApi.relative("/astrbot_plugin_private_companion/setup/profile-draft");
    const supplement = profileSupplement[target] || "";
    let timer;
    try {
      const response = await Promise.race([
        bridge.apiPost(route, {target, supplement}),
        new Promise((_, reject) => {
          timer = setTimeout(() => reject(Object.assign(new Error("人格草稿生成超时，请保留补充内容后重试。"), {code: "role_profile_draft_timeout"})), 120000);
        }),
      ]);
      const payload = productApi.unwrap(response);
      if (payload.target !== target || !payload.draft?.fields) throw new Error("草稿目标或内容无效，请重新读取后生成。");
      profileDraftTarget = target;
      profileDraft = payload.draft;
      profileFieldDrafts = {};
      profileSelected = new Set(Object.entries(payload.draft.fields)
        .filter(([, value]) => typeof value === "string" && value.trim()).map(([name]) => name));
      profileNotes = [...(payload.draft.notes || [])];
      profileDraft = {...payload.draft, source: payload.source, knowledge: payload.knowledge,
        limits: payload.limits, total_limit: payload.total_limit};
      notice = target === "role_profile" ? "角色档案草稿已生成，请检查推断和世界资料后再保存。" : "熟人卡草稿已生成，请核对称呼、关系与相处方式后再保存。";
    } finally { clearTimeout(timer); }
  }

  async function saveProfileDraft() {
    const target = currentStep() === "relationships" ? "relationship_profile" : "role_profile";
    const current = profileState?.[target];
    if (!current?.edit_token || profileDraftTarget !== target || !profileDraft?.fields) throw new Error("当前草稿或配置版本已变化，请重新读取后生成。");
    const changes = {};
    for (const name of profileSelected) {
      const value = profileFieldDrafts[name] ?? profileDraft.fields[name] ?? "";
      if (!String(value).trim()) continue;
      if (!profileOverwrite && String(current.settings?.[name] || "").trim()) continue;
      changes[name] = value;
    }
    if (!Object.keys(changes).length) throw new Error(profileOverwrite ? "先选择至少一个有内容的字段。" : "所选字段已有内容；打开“覆盖已有字段”后再保存。");
    const post = token => api("POST", "/profile/save", {target, operation_key: operationKey("setup-profile"),
      edit_token: token, changes});
    profileFieldErrors = {};
    try {
      await post(current.edit_token);
    } catch (error) {
      if (error?.details?.field_errors && typeof error.details.field_errors === "object") {
        profileFieldErrors = Object.fromEntries(
          Object.entries(error.details.field_errors).map(([k, v]) => [k.includes(".") ? k.split(".").pop() : k, String(v)])
        );
        const list = Object.values(profileFieldErrors);
        throw new Error(`有 ${list.length} 项内容需要调整：${list.slice(0, 2).join("；")}。其余内容已保留。`);
      }
      /* 向导前面几步会重启宿主，页面上的 edit_token 属于上一代 supervisor；
         直接保存会被 check_generation 判为 supervisor_fenced。重新读取一次
         档案拿到新 token 后重试一次，避免用户对着“操作未完成”反复点。 */
      if (!["supervisor_fenced", "supervisor_generation_conflict"].includes(error?.code)) throw error;
      const refreshed = await api("GET", "/profile").then(value => value?.[target]).catch(() => null);
      if (!refreshed?.edit_token) throw error;
      await post(refreshed.edit_token);
    }
    profileState = await api("GET", "/profile");
    profileSelected = new Set();
    profileFieldErrors = {};
    missingStepGuidance = null;
    notice = `已保存 ${Object.keys(changes).length} 项${target === "role_profile" ? "角色设定" : "熟人卡资料"}，现在可以点「已完成这部分」继续。`;
  }

  async function saveModelTask(kind) {
    const route = currentRoleModelRoute();
    syncModelTasksScope(route.scope);
    if (modelTasksStatus !== "loaded") throw Object.assign(new Error("model_route_scope_changed"), {code: "model_route_scope_changed"});
    const task = modelTasks?.tasks?.find(item => item.kind === kind);
    if (!task) throw new Error("没有读到这项模型任务，请刷新后重试。");
    const draft = modelTaskDrafts[kind] || {};
    const providerChoice = taskFieldChoice(task, draft, "provider");
    const fallbackChoice = taskFieldChoice(task, draft, "fallback");
    const changes = {};
    const reset = [];
    if (providerChoice === "__inherit__") {
      if (!taskFieldInherited(task, "provider") || draft.provider === "__inherit__") reset.push("provider");
    } else {
      changes.provider = providerChoice;
    }
    if (fallbackChoice === "__inherit__") {
      if (!taskFieldInherited(task, "fallback") || draft.fallback === "__inherit__") reset.push("fallback");
    } else if (providerChoice !== "__inherit__" || Object.hasOwn(draft, "fallback")) {
      const effectivePrimary = providerChoice === "__inherit__"
        ? String(task.fields.provider.inherited_value || task.fields.provider.value || "")
        : providerChoice;
      changes.fallback = fallbackChoice === effectivePrimary ? "" : fallbackChoice;
    }
    if (!Object.keys(changes).length && !reset.length) {
      reset.push("provider");
    }
    const saved = await product().request("POST", route.configurePath || (route.path + "/configure"), {
      kind, operation_key: operationKey("setup-model-route"), edit_token: task.edit_token,
      changes, reset,
    });
    if (saved?.task?.kind !== kind || typeof saved.replayed !== "boolean") {
      throw Object.assign(new Error("invalid_response"), {code: "invalid_response"});
    }
    if (route.scope !== currentModelScopeKey()) {
      syncModelTasksScope();
      notice = "原角色模型路由已保存；当前小屋已切换到另一个角色。";
      return;
    }
    modelTasks = {...modelTasks, tasks: modelTasks.tasks.map(item => item.kind === kind ? saved.task : item)};
    modelTaskDrafts[kind] = {};
    notice = saved.replayed ? `${taskLabel(kind)}模型路由原保存已确认。` : `${taskLabel(kind)}模型路由已保存。`;
  }

  async function watchProactive() {
    if (proactiveWatcher) return;
    const watcher = {generation: mountGeneration, attemptId: state?.proactive_test?.attempt_id};
    proactiveWatcher = watcher;
    const currentWatch = () => root && proactiveWatcher === watcher && mountGeneration === watcher.generation
      && !state?.ready && state?.proactive_test?.attempt_id === watcher.attemptId;
    try {
      let lastSnapshot = JSON.stringify({
        ready: Boolean(state?.ready),
        proactive_test: state?.proactive_test || null,
      });
      for (let attempt = 0; attempt < 205 && currentWatch(); attempt += 1) {
        const result = await product().request("GET", PREFIX + "/proactive-test/status", undefined, {timeoutMs: 10000});
        if (!currentWatch() || result?.proactive_test?.attempt_id !== watcher.attemptId) return;
        const nextSnapshot = JSON.stringify({
          ready: Boolean(result?.ready),
          proactive_test: result?.proactive_test || null,
        });
        const changed = nextSnapshot !== lastSnapshot;
        state = {...state, ...result, ...(result.ready ? {step: "complete"} : {})};
        const current = result?.proactive_test?.state;
        if (result?.ready || current !== "started") {
          if (current === "failed") proactiveOptIn = false;
          notice = current === "delivered" || current === "received" ? "当前版本主动联系已完成，收到真实投递回执。"
            : current === "failed" ? "主动联系链路明确失败，可以检查配置后重试。"
            : "投递结果未知；请核对目标私聊，不要再次发送。";
          render();
          return;
        }
        if (changed) {
          lastSnapshot = nextSnapshot;
          render();
        }
        await new Promise(resolve => setTimeout(resolve, 750));
      }
      if (currentWatch()) {
        notice = "自动查询已暂停，本次测试仍待确认。";
        render();
      }
    } catch (error) {
      if (!currentWatch()) return;
      notice = errorText(error, "主动联系状态暂时无法读取，请稍后刷新。");
      render();
    } finally { if (proactiveWatcher === watcher) proactiveWatcher = null; }
  }

  async function copyBindCommand() {
    const text = "我会永远陪着你";
    let copied = false;
    try {
      if (navigator?.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
        copied = true;
      }
    } catch (_) {}
    notice = copied ? "已复制绑定指令「我会永远陪着你」，直接粘贴发给 Bot 私聊即可。"
      : "请复制绑定指令：我会永远陪着你";
    render();
  }

  async function jumpToStep(stepId) {
    if (!ORDER.includes(stepId) || !canJumpToStep(stepId)) return;
    activeStep = stepId;
    notice = "";
    render();
    if (state) {
      await loadStepData(state);
      render();
    }
  }

  async function saveInlineRole() {
    if (setupRoleBusy) return;
    const accounts = Array.isArray(setupTargets?.accounts) ? setupTargets.accounts : [];
    const activeAccount = accounts.find(item => `${item.platform_id}|${item.account_id}|${item.bot_id}` === setupRoleBotKey) || accounts[0];
    if (!activeAccount || !setupRoleName.trim() || !setupRolePersonas.size) {
      setupRoleMessage = "请选择机器人账号、填写角色名并勾选至少一个人格。";
      render();
      return;
    }
    setupRoleBusy = true;
    setupRoleMessage = "";
    render();
    try {
      await product().request("POST", "accounts/role", {
        platform_id: activeAccount.platform_id,
        account_id: activeAccount.account_id,
        bot_id: activeAccount.bot_id,
        persona_ids: [...setupRolePersonas],
        role_id: setupRoleName.trim(),
      });
      await refreshDirectoryQuietly();
      await loadSetupTargets({force: true});
      setupRoleName = "";
      setupRolePersonas = new Set();
      setupRoleEditorOpen = false;
      notice = "新角色已创建并同步到当前运行配置。";
    } catch (error) {
      setupRoleMessage = errorText(error, "角色创建未完成，请核对后重试。");
    } finally {
      setupRoleBusy = false;
      render();
    }
  }

  function syncProbeSlotInPlace() {
    const providerId = currentModelProviderChoice() || state?.model?.provider_id || "";
    const probeForCurrent = modelProbeState && modelProbeState.provider_id === providerId ? modelProbeState : null;
    const btn = root?.querySelector?.('[data-setup-action="probe-model"]');
    const slot = root?.querySelector?.("[data-setup-probe-slot]");
    if (!btn && !slot) return false;
    if (btn) {
      const disabled = Boolean(busy || modelProbeBusy || !providerId);
      btn.disabled = disabled;
      if (disabled) btn.setAttribute?.("disabled", "");
      else btn.removeAttribute?.("disabled");
      btn.textContent = modelProbeBusy ? "测试中…" : "测一下";
    }
    if (slot) {
      slot.innerHTML = renderProbeResultMarkup(probeForCurrent);
    }
    return true;
  }

  async function probeSelectedModel() {
    if (busy || modelProbeBusy) return;
    const providerId = currentModelProviderChoice() || state?.model?.provider_id || "";
    if (!providerId) {
      notice = "请先选择一个 Provider 再测试连通性。";
      render();
      return;
    }
    const activeGeneration = mountGeneration;
    modelProbeBusy = true;
    if (!syncProbeSlotInPlace()) render();
    try {
      const result = await api("POST", "/model/probe", {provider_id: providerId});
      if (mountGeneration !== activeGeneration) return;
      modelProbeState = result;
    } catch (error) {
      if (mountGeneration !== activeGeneration) return;
      modelProbeState = {
        provider_id: providerId,
        ok: false,
        status: "failed",
        error: error?.code || "Error",
        hint: errorText(error, "连通检测失败，请核对 AstrBot 中的 Provider 配置。"),
      };
    } finally {
      if (mountGeneration === activeGeneration) {
        modelProbeBusy = false;
        if (!syncProbeSlotInPlace()) render();
      }
    }
  }

  async function saveSelectedModel({silentNotice = false} = {}) {
    const providerId = currentModelProviderChoice();
    const effectivePrimary = providerId || String(state?.model?.provider_id || "");
    const payload = {provider_id: providerId};
    if (fallbackModelTouched) {
      payload.fallback_provider_id = fallbackModelDraft === effectivePrimary ? "" : fallbackModelDraft;
    }
    if (visionModelTouched && visionModelDraft) {
      payload.vision_provider_id = visionModelDraft;
    }
    const useSetupRoute = Boolean(state?.binding_confirmed || state?.step === "model" || wizardReopened);
    const saved = useSetupRoute
      ? await api("POST", "/model", payload)
      : await product().request("POST", "accounts/model-provider", payload);
    modelTaskDrafts = {};
    modelTouched = false;
    fallbackModelTouched = false;
    visionModelTouched = false;
    await refreshDirectoryQuietly();
    if (!silentNotice) {
      const deferred = saved?.init_deferred === true || saved?.data?.init_deferred === true;
      const visionApplied = Array.isArray(saved?.vision_applied) ? saved.vision_applied : [];
      notice = deferred
        ? `陪伴通用模型已保存。${(saved?.init_reason || saved?.data?.init_reason) || "Bot 上线后，请重新应用模型以完成初始化。"}`
        : saved?.restart_required || saved?.data?.restart_required
        ? "陪伴通用模型（全局默认）已保存；当前宿主仍在运行，重载插件后生效。"
        : visionApplied.length
        ? `陪伴通用模型已保存生效，同时已为 ${visionApplied.length} 项视觉任务配置识图模型。`
        : useSetupRoute
        ? "陪伴通用模型（全局默认）已初始化；任务路由可直接选择 AstrBot 当前已加载的 Provider。"
        : "陪伴通用模型（全局默认）已保存。";
    }
    return saved;
  }

  async function act(action) {
    if (busy) return;
    const activeGeneration = mountGeneration;
    busy = true;
    notice = "";
    render();
    try {
      if (action === "confirm-binding") {
        await api("POST", "/binding/confirm", {});
        await refreshDirectoryQuietly();
        if (!wizardReopened) activeStep = "";
      } else if (action.startsWith("select-window:")) {
        const payload = JSON.parse(action.slice("select-window:".length));
        await api("POST", "/binding/select", payload);
        await refreshDirectoryQuietly();
        setupHealth = null;
        if (!wizardReopened) activeStep = "";
        else activeStep = "model";
        notice = "已直接绑定所选私聊为核心管理员窗口。";
      } else if (action === "reset-binding") {
        const accepted = typeof window.CompanionConfirm === "function"
          && await window.CompanionConfirm({
            title: "解除核心管理员窗口的确认？",
            message: "解除后需要重新确认这个私聊窗口，才能继续接收管理员指令和主动消息。"
              + "已保存的角色映射、模型、人格和记忆都不会被删除。",
            confirmText: "解除确认", cancelText: "保持现状", danger: true});
        if (!accepted) return;
        await api("POST", "/binding/reset", {confirm: true});
        setupHealth = null;
        notice = "已解除确认。核对下面的窗口信息后，点「确认此窗口」重新绑定。";
      } else if (action === "reset-progress") {
        const accepted = typeof window.CompanionConfirm === "function"
          && await window.CompanionConfirm({
            title: "备份并重置引导进度？",
            message: "原进度文件会备份到插件的 setup 目录。确认后，引导从初始进度重新开始。",
            confirmText: "备份并重置", cancelText: "取消", danger: true});
        if (!accepted || mountGeneration !== activeGeneration) return;
        const result = await api("POST", "/progress/reset", {confirm: true});
        if (mountGeneration !== activeGeneration) return;
        activeStep = "";
        wizardReopened = false;
        advancedOpen = false;
        setupHealth = null;
        await refresh();
        if (result?.backup && !progressError) notice = `进度已重置，原文件已备份到 setup/${result.backup}。`;
        return;
      } else if (action === "prepare-upgrade") {
        const result = await api("POST", "/upgrade", {confirmed: true, plan_token: state?.upgrade?.plan_token});
        if (!result.started) throw new Error(result.startup_error || "旧版连接已保存，请核对运行状态。");
        await refreshDirectoryQuietly();
        window.navigate?.("manage", "data", "migration");
        return;
      } else if (action === "prepare") {
        await api("POST", "/prepare", {});
      } else if (action === "save-model") {
        await saveSelectedModel();
        setupHealth = null;
      } else if (action.startsWith("save-task:")) {
        await saveModelTask(action.slice("save-task:".length));
      } else if (action === "generate-profile") {
        await generateProfileDraft();
      } else if (action === "save-profile") {
        await saveProfileDraft();
      } else if (action === "complete-step" || action === "skip-step") {
        const step = currentStep();
        let skipped = action === "skip-step";
        missingStepGuidance = null;
        if (!skipped && (step === "knowledge" || step === "relationships")) {
          const target = step === "relationships" ? "relationship_profile" : "role_profile";
          const savedCount = countPersistedProfileFields(target, profileState?.[target]?.settings);
          if (savedCount === 0 && typeof window.CompanionConfirm === "function") {
            const label = target === "role_profile" ? "角色设定" : "熟人卡";
            const useSkip = await window.CompanionConfirm({
              title: `还没有保存${label}`,
              message: `当前${label}仍是空的，直接标记「已完成」会让伴侣缺少这些资料。你可以先留在本步填写保存，或者明确选择「暂时跳过」稍后再补。`,
              confirmText: "改为暂时跳过",
              cancelText: "留在本步填写",
            });
            if (!useSkip) {
              notice = `请先保存至少 1 项${label}，再标记已完成；或者直接点「暂时跳过」。`;
              root?.querySelector?.("[data-profile-supplement]")?.focus?.();
              return;
            }
            skipped = true;
          }
        }
        if (step === "model" && !skipped && isModelDirty()) {
          const saved = await saveSelectedModel({silentNotice: true});
          if (saved?.init_deferred) {
            notice = `陪伴通用模型已保存。${saved.init_reason || "Bot 上线后，请重新应用模型。"}`;
            return;
          }
        }
        if (!skipped && STEP_EDITORS[step]) {
          if (!stepEditor?.state?.instances?.length) throw new Error("请先读取这一步的设置，或选择暂时跳过。");
          for (const instance of stepEditor.state.instances) {
            if (instance.dirty() || instance.state.pending) {
              const saved = await instance.saveBeforeLeave();
              if (saved !== true) throw new Error(saved?.error || "这一步的设置尚未保存。");
            } else if (instance.state.loading || !instance.state.status) {
              throw new Error("请先读取这一步的设置，或选择暂时跳过。");
            }
          }
        }
        const completed = await api("POST", "/complete", {step, skipped});
        if (completed?.init_deferred) {
          notice = `陪伴通用模型已保存。${completed.init_reason || "Bot 上线后，请重新应用模型。"}`;
          return;
        }
        setupHealth = null;
        if (wizardReopened) {
          const nextIdx = stepIndex(step) + 1;
          if (nextIdx < ORDER.length) activeStep = ORDER[nextIdx];
        } else {
          activeStep = "";
        }
      } else if (action === "finish-setup") {
        const result = await api("POST", "/finish", {start_host: true});
        if (result?.health && Array.isArray(result.health.checks)) setupHealth = result.health;
        if (result?.init_deferred) {
          notice = `核心配置已保存。${result.init_reason || "Bot 上线后，请重试启动。"}`;
        } else {
          wizardReopened = false;
          activeStep = "";
          await refreshDirectoryQuietly();
          notice = result?.started
            ? "首次配置已通过体检并启动接收消息，欢迎进入陪伴小屋！"
            : "首次配置已完成；如运行实例尚未启动，可点下方「重新连接」。";
        }
      } else if (action === "proactive-test") {
        const result = await api("POST", "/proactive-test", {enable_proactive: true});
        if (mountGeneration !== activeGeneration) return;
        state = {...state, ready: result.ready, proactive_test: {...state?.proactive_test,
          state: result.state, ...(result.attempt_id ? {attempt_id: result.attempt_id} : {})}};
        proactiveOptIn = false;
        notice = "测试问候已发出，正在生成并发送到你的私聊窗口，稍候即可查收。";
        render();
        if (!result.ready && result.state === "started") void watchProactive();
        return;
      } else if (action === "confirm-test-received") {
        const result = await api("POST", "/proactive-test/confirm", {attempt_id: state.proactive_test.attempt_id});
        if (mountGeneration !== activeGeneration) return;
        proactiveWatcher = null;
        wizardReopened = false;
        activeStep = "";
        state = {...state, ready: result.ready, ...(result.ready ? {step: "complete"} : {}),
          proactive_test: result.proactive_test || {...state.proactive_test, state: result.state}};
        notice = "已记录你收到测试消息，首次设置已完成。";
        render();
        return;
      } else if (action === "reconnect-host") {
        await api("POST", "/host/start", {});
        await refreshDirectoryQuietly();
        setupHealth = null;
        notice = "当前版本已重新连接并开始接收消息。";
      } else if (action === "open-migration") {
        /* 升级引导：去拓展页的「资料与维护 → 旧版数据迁移」走完整流程。 */
        window.navigate?.("manage", "data", "migration");
        return;
      }
      if (action === "refresh") {
        await refresh();
      } else {
        const result = await api("GET", "/status");
        state = result;
        progressError = "";
        if (result?.memory_companion) {
          window.CompanionMemoryCompanionHint?.seed?.(result.memory_companion);
        }
        modelDraft = configuredModelIdOf(result?.model);
        modelTouched = false;
        fallbackModelDraft = result?.model?.fallback_provider_id || "";
        fallbackModelTouched = false;
        visionModelDraft = "";
        visionModelTouched = false;
        await loadStepData(result);
        if (result.ready && !["save-model", "finish-setup", "reconnect-host"].includes(action)) notice = "";
        render();
        if (result?.proactive_test?.state === "started") void watchProactive();
      }
    } catch (error) {
      if (mountGeneration !== activeGeneration) return;
      if ((error?.code === "setup_profile_empty" || error?.code === "setup_relationship_empty")
          && Array.isArray(error?.details?.missing)) {
        missingStepGuidance = {
          step: error.details.step || currentStep(),
          target: error.details.target || "",
          missing: error.details.missing,
          code: error.code,
        };
      }
      notice = errorText(error, "操作未完成，请重新读取状态。");
      try {
        state = await api("GET", "/status");
        progressError = "";
      } catch (statusError) {
        const code = statusError?.code || statusError?.message;
        if (Object.hasOwn(progressErrors, code)) {
          progressError = code;
          if (action !== "reset-progress") notice = progressErrors[code];
        }
      }
      render();
    } finally {
      if (mountGeneration === activeGeneration) {
        busy = false;
        if (root) render();
      }
    }
  }
  function onClick(event) {
    const mcHintButton = event.target.closest?.("[data-mc-hint-action]");
    if (mcHintButton && window.CompanionMemoryCompanionHint?.handleAction) {
      void window.CompanionMemoryCompanionHint.handleAction(mcHintButton.dataset.mcHintAction, {
        onUpdate: next => {
          if (next && state) state = {...state, memory_companion: next};
          setupHealth = null;
          if (root) render();
        },
        notify: message => { if (message) { notice = message; render(); } },
      });
      return;
    }
    if (busy) return;
    const gotoStepButton = event.target.closest?.("[data-setup-goto-step]");
    if (gotoStepButton) {
      const targetStep = gotoStepButton.dataset.setupGotoStep;
      if (state?.ready && !wizardReopened) wizardReopened = true;
      void jumpToStep(targetStep);
      return;
    }
    const selectWindowButton = event.target.closest?.("[data-setup-select-window]");
    if (selectWindowButton) {
      void act("select-window:" + selectWindowButton.dataset.setupSelectWindow);
      return;
    }
    const openBlock = event.target.closest?.("[data-setup-open-block]");
    if (openBlock && (state?.ready || state?.prepared)) {
      const wanted = openBlock.dataset.setupOpenBlock;
      advancedBlock = ADVANCED_BLOCKS.some(item => item.id === wanted) ? wanted : ADVANCED_BLOCKS[0].id;
      advancedOpen = true;
      render();
      return;
    }
    const advancedBlockButton = event.target.closest?.("[data-setup-advanced-block]");
    if (advancedBlockButton) {
      advancedBlock = ADVANCED_BLOCKS.some(item => item.id === advancedBlockButton.dataset.setupAdvancedBlock)
        ? advancedBlockButton.dataset.setupAdvancedBlock : "understanding";
      render();
      return;
    }
    const action = event.target.closest?.("[data-setup-action]")?.dataset.setupAction;
    if (action === "retry-step-editor") { mountStepEditor(currentStep()); return; }
    if (action === "open-proactive-diagnostic") {
      window.navigate?.("manage", "maintenance", "diagnostics");
      return;
    }
    if (action === "retry-model-routes") { void retryQuickModels(); return; }
    if (action === "open-quickstart") {
      quickstartOpen = true;
      render();
      return;
    }
    if (action === "start-tour") {
      window.CompanionTour?.start?.(0);
      return;
    }
    if (action === "reopen-wizard") {
      wizardReopened = true;
      activeStep = "binding";
      notice = "";
      render();
      if (state) void loadStepData(state).then(() => render());
      return;
    }
    if (action === "close-wizard") {
      wizardReopened = false;
      activeStep = "";
      notice = "";
      render();
      return;
    }
    if (action === "prev-step") {
      const idx = stepIndex(currentStep());
      if (idx > 0) void jumpToStep(ORDER[idx - 1]);
      return;
    }
    if (action === "next-step") {
      const idx = stepIndex(currentStep());
      if (idx >= 0 && idx < ORDER.length - 1) void jumpToStep(ORDER[idx + 1]);
      return;
    }
    if (action === "check-health") {
      void loadSetupHealth({force: true}).then(() => render());
      return;
    }
    if (action === "refresh-targets") {
      void loadSetupTargets({force: true}).then(() => render());
      return;
    }
    if (action === "copy-bind-command") {
      void copyBindCommand();
      return;
    }
    if (action === "toggle-role-creator") {
      setupRoleEditorOpen = !setupRoleEditorOpen;
      setupRoleMessage = "";
      render();
      return;
    }
    if (action === "save-inline-role") {
      void saveInlineRole();
      return;
    }
    if (action === "probe-model") {
      void probeSelectedModel();
      return;
    }
    if (action === "advanced-open" && (state?.ready || state?.prepared)) {
      advancedOpen = true;
      render();
      return;
    }
    if (action === "advanced-close") {
      advancedOpen = false;
      render();
      return;
    }
    if (action) act(action);
  }
  function onInput(event) {
    if (event.target.dataset?.setupRole === "name") {
      setupRoleName = event.target.value;
      setupRoleMessage = "";
      const saveBtn = root?.querySelector?.('[data-setup-action="save-inline-role"]');
      if (saveBtn) {
        const disabled = Boolean(setupRoleBusy || !setupRoleName.trim() || !setupRolePersonas.size);
        saveBtn.disabled = disabled;
        if (disabled) saveBtn.setAttribute?.("disabled", "");
        else saveBtn.removeAttribute?.("disabled");
      }
      return;
    }
  }
  function onChange(event) {
    const input = event.target;
    if (busy) { render(); return; }
    if (input?.dataset?.setupRole === "bot") {
      setupRoleBotKey = input.value;
      setupRolePersonas = new Set();
      setupRoleMessage = "";
      render();
      return;
    }
    if (input?.dataset?.setupRole === "persona") {
      if (input.checked) setupRolePersonas.add(input.value);
      else setupRolePersonas.delete(input.value);
      setupRoleMessage = "";
      render();
      return;
    }
    if (input?.name === "setup-provider") {
      modelDraft = input.value;
      modelTouched = true;
      modelProbeState = null;
      const effectivePrimary = modelDraft || String(state?.model?.provider_id || "");
      if (fallbackModelTouched && fallbackModelDraft && fallbackModelDraft === effectivePrimary) fallbackModelDraft = "";
      render();
    }
    if (input?.name === "setup-fallback-provider") {
      fallbackModelDraft = input.value;
      fallbackModelTouched = true;
      render();
    }
    if (input?.name === "setup-vision-provider") {
      visionModelDraft = input.value;
      visionModelTouched = true;
      render();
    }
    if (input?.dataset?.setupModelTask && input?.dataset?.setupModelField) {
      const {setupModelTask: kind, setupModelField: field} = input.dataset;
      modelTaskDrafts[kind] = {...(modelTaskDrafts[kind] || {}), [field]: input.value};
      if (field === "provider" && input.value !== "__inherit__" && modelTaskDrafts[kind].fallback === input.value) {
        modelTaskDrafts[kind].fallback = "";
      }
      render();
    }
    if (input?.dataset?.profileSupplement !== undefined) {
      const target = currentStep() === "relationships" ? "relationship_profile" : "role_profile";
      profileSupplement[target] = input.value;
    }
    if (input?.dataset?.profileField) {
      profileFieldDrafts[input.dataset.profileField] = input.value;
      if (profileFieldErrors[input.dataset.profileField]) {
        delete profileFieldErrors[input.dataset.profileField];
        const fieldBox = input.closest?.(".setup-profile-field");
        fieldBox?.classList?.remove("is-invalid");
        fieldBox?.querySelector?.(".setup-profile-field-error")?.remove?.();
        input.removeAttribute?.("aria-invalid");
      }
    }
    if (input?.dataset?.profileSelect) {
      if (input.checked) profileSelected.add(input.dataset.profileSelect);
      else profileSelected.delete(input.dataset.profileSelect);
      render();
    }
    if (input?.dataset?.profileOverwrite !== undefined) {
      profileOverwrite = Boolean(input.checked);
      render();
    }
    if (input?.dataset?.setupProactiveOptIn !== undefined) {
      proactiveOptIn = Boolean(input.checked);
      render();
    }
  }
  function mount(node, {migration = false, onState: stateListener = null} = {}) {
    if (migration) {
      unmount();
      migrationOnly = true;
      legacyModule()?.mount?.(node);
      return;
    }
    if (root && root === node && !migrationOnly) {
      onState = typeof stateListener === "function" ? stateListener : onState;
      return;
    }
    unmount();
    root = node;
    busy = false;
    migrationOnly = false;
    onState = typeof stateListener === "function" ? stateListener : null;
    root.addEventListener("click", onClick);
    root.addEventListener("change", onChange);
    root.addEventListener("input", onInput);
    state = null;
    notice = "";
    progressError = "";
    legacyFinding = null;
    modelDraft = "";
    modelTouched = false;
    fallbackModelDraft = "";
    fallbackModelTouched = false;
    visionModelDraft = "";
    visionModelTouched = false;
    modelProbeState = null;
    modelProbeBusy = false;
    activeStep = "";
    wizardReopened = false;
    setupHealth = null;
    setupHealthBusy = false;
    setupTargets = null;
    setupTargetsLoaded = false;
    setupTargetsBusy = false;
    setupRoleEditorOpen = false;
    setupRoleBotKey = "";
    setupRoleName = "";
    setupRolePersonas = new Set();
    setupRoleBusy = false;
    setupRoleMessage = "";
    modelTasks = null;
    modelTasksStatus = "idle";
    modelTasksError = "";
    modelTasksPromise = null;
    modelTasksScopeKey = null;
    modelTaskDrafts = {};
    profileState = null;
    profileDraft = null;
    profileDraftTarget = "role_profile";
    profileFieldDrafts = {};
    profileFieldErrors = {};
    missingStepGuidance = null;
    profileSelected = new Set();
    profileSupplement = {role_profile: "", relationship_profile: ""};
    profileOverwrite = false;
    profileNotes = [];
    proactiveOptIn = false;
    advancedOpen = false;
    advancedBlock = "understanding";
    render();
    refresh();
  }
  function mountMigration(node) { mount(node, {migration: true}); }
  function unmount() {
    generation++;
    mountGeneration++;
    proactiveWatcher = null;
    quickstartOpen = false;
    window.CompanionQuickstartWizard?.unmount?.();
    legacyModule()?.unmount?.();
    stopQuickWorkspace();
    stopStepEditor();
    if (root) {
      root.removeEventListener("click", onClick);
      root.removeEventListener("change", onChange);
      root.removeEventListener("input", onInput);
    }
    root = null;
    migrationOnly = false;
    onState = null;
  }
  // A retained task map (including an empty map after saving) is not a change.
  // The migration source path is a workflow input, not a setting to save.
  function openQuickBlock(blockId) {
    const valid = ADVANCED_BLOCKS.some(item => item.id === blockId) ? blockId : ADVANCED_BLOCKS[0].id;
    if (root && state && (state.ready || state.prepared)) {
      advancedBlock = valid;
      advancedOpen = true;
      pendingQuickBlock = "";
      render();
      return true;
    }
    pendingQuickBlock = valid;
    return false;
  }

  function changedFields() {
    if(!root)return [];
    const changed=[];
    if(modelTouched && modelDraft !== configuredModelIdOf(state?.model))changed.push('陪伴通用模型（全局默认）');
    if(fallbackModelTouched && fallbackModelDraft !== (state?.model?.fallback_provider_id || ''))changed.push('全局备用模型');
    if(visionModelTouched && visionModelDraft)changed.push('识图专用模型');
    for(const [kind,values] of Object.entries(modelTaskDrafts || {})){
      const task=modelTasks?.tasks?.find(item=>item.kind===kind);
      for(const [name,value] of Object.entries(values)){
        const baseline = task ? taskFieldChoice(task, null, name) : '';
        if(value !== baseline)
          changed.push(`${taskLabel(kind)} · ${name==='provider'?'主模型':'备用模型'}`);
      }
    }
    const target=currentStep()==='relationships'?'relationship_profile':'role_profile';
    const labels=window.CompanionConfigEditors?.spec?.[target]?.labels || {};
    for(const [name,value] of Object.entries(profileFieldDrafts || {}))
      if(String(value ?? '') !== String(profileState?.[target]?.settings?.[name] ?? profileDraft?.fields?.[name] ?? ''))
        changed.push(labels[name] || name);
    return changed;
  }
  function isDirty() {
    return changedFields().length > 0;
  }
  async function saveBeforeLeave() {
    if(busy)return {error:'设置正在处理，请稍后保存。'};
    try{
      for(const [kind,values] of Object.entries(modelTaskDrafts || {})){
        const task=modelTasks?.tasks?.find(item=>item.kind===kind);
        if(Object.entries(values).some(([name,value])=>value !== (task ? taskFieldChoice(task, null, name) : '')))await saveModelTask(kind);
      }
      const primaryChanged = modelTouched && modelDraft !== configuredModelIdOf(state?.model);
      const fallbackChanged = fallbackModelTouched && fallbackModelDraft !== (state?.model?.fallback_provider_id || '');
      const visionChanged = visionModelTouched && visionModelDraft;
      if(primaryChanged || fallbackChanged || visionChanged){
        await saveSelectedModel({silentNotice: true});
        state=await api('GET','/status');
        modelDraft = configuredModelIdOf(state?.model);
        modelTouched = false;
        fallbackModelDraft = state?.model?.fallback_provider_id || '';
        fallbackModelTouched = false;
        visionModelDraft = '';
        visionModelTouched = false;
      }
      if(Object.keys(profileFieldDrafts || {}).length)await saveProfileDraft();
      return !isDirty()?true:{error:'还有所选资料未写入，请回到向导核对写入字段。'};
    }catch(error){return {error:error?.message || '设置未保存，改动仍保留。'};}
  }
  function discardChanges() {
    if(busy)return {error:'设置正在处理，请稍后切换。'};
    modelDraft=configuredModelIdOf(state?.model);
    modelTouched=false;
    fallbackModelDraft=state?.model?.fallback_provider_id || '';
    fallbackModelTouched=false;
    visionModelDraft='';
    visionModelTouched=false;
    modelTaskDrafts={}; profileFieldDrafts={}; legacyRootDraft='';
    return true;
  }
  return {mount, mountMigration, unmount, refresh, openQuickBlock, isDirty, changedFields, saveBeforeLeave, discardChanges, promptUpgradeAtStartup, continueUpgrade};
})();
