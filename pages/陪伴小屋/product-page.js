/* Navigation and status for capabilities owned by the V2 plugin. */
"use strict";
/* Mobile dashboards are often served over plain HTTP, where crypto.randomUUID
   is not exposed.  Every editor uses it for idempotency keys; without this
   fallback a save can throw after marking the editor busy and leave it stuck. */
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
window.CompanionProduct = (() => {
  const HOST = "astrbot_plugin_private_companion", PREFIX = "/" + HOST + "/";
  const bundledExtensions = {content:"content", reality:"reality", together:"together", live:"live", image:"image", screen:"companion.screen.native"};
  const e = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
  const labels = {connected:"已连接", installed:"已安装 · 未上报状态", missing:"未安装", disabled:"已停用",
    waiting:"已安装 · 尚未就绪", degraded:"状态读取失败 · 可重新检查", conflict:"重复安装", stopped:"插件已停止", unknown:"状态未知",
    unassembled:"未装配", assembled:"已装配"};
  const states = {planned:"待开始", active:"进行中", paused:"已暂停", completed:"已完成", cancelled:"已取消",
    written:"已保存", proposed:"待确认", achieved:"已达成", retired:"已归档", running:"运行中", new:"尚未启动", stopped:"已停止"};
  const errors = {staging_not_initialized:"角色数据尚未就绪，请在「账号与会话」保存角色映射；首次设置已保留，已保存可重新读取状态。", staging_host_terminated:"角色已停止，重新打开插件页面即可恢复。",
    route_not_found:"AstrBot 尚未加载此接口，请在插件管理中重载陪伴插件。",
    dashboard_identity_required:"请从已登录的 AstrBot 管理界面打开陪伴小屋。", core_access_required:"当前账号没有管理权限。",
    perception_request_invalid:"感知设置内容无效，请核对当前设置后再保存。",
    perception_provider_unavailable:"感知服务尚未就绪，请核对模块运行状态。",
    perception_save_failed:"感知设置未能完成保存，请刷新核对。",
    integration_request_invalid:"家具清单读取请求无效，请重新读取状态。",
    bridge_timeout:"连接超时，请刷新核对。", invalid_response:"数据不完整，请刷新核对。", scope_changed:"对象已切换，请重新打开工作区。",
    /* 目录重读过一次仍然没有这个接口：这时能修的是角色映射，不是刷新页面。 */
    workspace_api_missing:"角色目录已重新读取，但当前角色仍然没有这个接口。请回到「账号与会话」重新保存角色映射，再打开这个工作区。",
    /* labels 是「这一项现在能不能用」，不是开发进度。
     写「已接入」的那种说法回答的是「这一块做到哪一步了」，用户不关心；
     「状态读取正常 / 适配器尚未加载」才是他打开页面想知道的。 */
  /* 桥没接上。这句原先**不在表里**，于是它落进 fail() 的兜底
       「暂不可读取，请刷新核对。」，再套一层显示成「连接失败，请刷新核对。」
       ——一句什么都没说的提示，用户既不知道是什么没接上，也不知道下一步做什么。
       现在说清三件事：缺的是页面桥、通常是宿主页面没加载到、可以重试。 */
    bridge_unavailable:"页面还没有接上 AstrBot。若这是从管理界面打开的插件页，刷新一次通常就好；若反复出现，请确认插件已启用。",
    /* 首次设置：每个码说明「卡在哪一步、怎么办」，而不是把后端原因抛给用户。 */
    setup_request_invalid:"这次操作缺少必要的信息，请重新走一遍当前步骤。",
    setup_targets_failed:"没能读出可用的会话对象，请确认 Bot 已登录并刷新。",
    setup_start_failed:"启动失败，请确认目标会话与模型设置已经填好。",
    setup_connect_failed:"连接没有完成，请检查上面的提示后重试。",
    setup_status_unavailable:"读取不到设置进度，请重新打开插件页面。",
    setup_conversation_unavailable:"还没有跟它说过话，先在这个对象的私聊里发一条消息。",
    setup_test_confirmation_invalid:"测试记录已变化，请刷新后确认收到的是本次测试消息。",
    setup_test_non_replayable:"这次测试已经发送过，请在收到后确认；本次不会重发。",
    /* 引导没走完和「测试已经跑过」是两件无关的事：前者要做的是去补步骤，
       后者要做的才是去确认已经发出去的那条。少了这一行，新码会落进
       fail() 的兜底「暂不可读取，请刷新核对。」——用户会以为页面读不到数据。 */
    setup_steps_incomplete:"还有引导步骤没有完成，请先完成（或跳过）剩下的步骤，再做这次测试。",
    staging_delivery_not_enabled:"这个运行实例没有可用的私聊投递通道。请核对绑定的平台、Bot 账号、私聊对象和人格。",
    staging_delivery_window_invalid:"当前私聊投递通道配置无效，请核对平台、账号与目标。",
    staging_delivery_profile_required:"这个窗口的角色配置尚未就绪，请重新读取账号与会话。",
    staging_delivery_session_active:"当前运行实例正在接收消息，请先停止再修改目标。",
    staging_delivery_expiry_invalid:"角色配置无效，请重新读取连接状态。",
    staging_delivery_unauthorized:"该目标没有可用的发送通道，请核对账号与目标配置。",
    staging_delivery_authorization_failed:"发送通道校验失败，请检查目标与会话。",
    authorization_denied:"当前关系设置不允许在这个会话中回复。",
    authorization_expired:"当前关系权限已失效，请检查关系与权限设置。",
    authorization_not_active:"当前关系权限尚未生效，请检查关系与权限设置。",
    authorization_revoked:"当前关系设置已收回相关权限。",
    scope_not_granted:"当前关系没有允许这项操作。",
    staging_delivery_grant_changed:"当前目标或关系权限发生变化，请重新读取状态。",
    staging_review_only:"当前运行实例未开放正式消息接收。",
    staging_session_mode_conflict:"当前运行实例正在接收消息，请先停止后再切换模式。",
    staging_session_still_stopping:"上一会话仍在收尾，请稍后重新完成连接。",
    capability_descriptor_conflict:"拓展的能力声明与保留版本冲突，请更新扩展的包版本后重新确认启用。",
    capability_revision_conflict:"拓展状态已被其他操作更新，已重新读取当前状态。",
    capability_not_installed:"这件拓展尚未装配，请刷新家具状态后重试。",
    capability_not_active:"这件拓展当前不能暂停，请刷新后核对状态。",
    capability_not_paused:"这件拓展当前不能恢复，请刷新后核对状态。",
    capability_not_discardable:"这件拓展当前不能卸载，请刷新后核对状态。",
    integration_extension_unavailable:"内置拓展暂不可用，请重新读取家具状态。",
    integration_lifecycle_request_invalid:"拓展操作无效，请刷新后重试。",
    host_not_running:"角色还没开始接收消息，请先点「开始连接」。",
    host_account_offline:"当前绑定的 Bot 账号离线。请在 AstrBot 中检查对应账号的登录和适配器连接，恢复后重试。",
    host_platform_unavailable:"当前绑定的平台实例不可用。请在 AstrBot 中启用对应适配器，并在「账号与会话」核对平台和账号。",
    host_platform_changed:"绑定的平台类型或实例标识与当前运行中的 AstrBot 平台不一致。请确认该平台已启用且未改名，并在「账号与会话」核对后重试。",
    host_account_changed:"当前绑定的 Bot 账号身份发生变化。请回到「账号与会话」核对平台与 Bot 账号后重试。",
    host_account_identity_unavailable:"暂时无法核验当前 Bot 账号身份。请确认该消息平台适配器已就绪后重新读取。",
    host_context_unavailable:"私聊会话尚未就绪。请确认 Bot 在线，用已绑定的管理员账号发送一条私聊消息后重试。",
    host_poke_settings_invalid:"戳一戳设置有误。请更新并重载陪伴插件，核对回复短句、概率和连戳间隔后重新确认窗口。",
    staging_preview_disabled:"当前运行实例只保留正式投递确认，没有可查看的草稿。",
    staging_draft_unavailable:"那一条回复已经失效，请再发一条消息。",
    staging_profile_conflict:"固定运行实例的绑定发生变化。请检查账号、私聊对象或人格；模型参数变化不会阻止连接。",
    staging_settings_invalid:"运行设置无效，请核对账号、私聊对象、人格与模型。",
    staging_settings_incomplete:"运行设置尚未填写完整，请补齐账号、私聊对象、人格与模型。",
    /* V1 迁移：每个码说清「卡在哪、下一步做什么」。迁移块自己会先把缺的生效范围
       列出来，所以这几句多半出现在「数据变过了」或「V1 目录不在了」这类真实意外上。 */
    legacy_root_missing:"没有找到旧版数据目录。它通常与当前版本的数据目录平级；也可以在插件配置的「兼容｜旧版资料迁入」里直接填绝对路径。",
    legacy_root_invalid:"这个路径不是目录，请改填旧版数据目录。",
    legacy_path_empty:"请填写旧版数据目录的绝对路径，或留空以自动查找。",
    legacy_path_windows_on_posix:"当前 AstrBot 运行在 Linux/容器或手机环境中，无法直接读取 Windows 盘符路径；请先将旧版数据目录传到当前设备，再填写本机或容器内的绝对路径。",
    legacy_path_not_absolute:"请填写完整的绝对路径（Linux/手机以 / 开头，Windows 如 D:\\...）。",
    legacy_path_not_found:"找不到该旧版数据目录，请核对目录是否位于当前 AstrBot 所在的服务器、容器或手机内。",
    legacy_path_is_file:"填写的是文件路径而不是目录，请改为填写包含旧版数据的目录路径。",
    legacy_path_permission_denied:"当前 AstrBot 进程没有权限读取该目录，请检查权限或将数据复制到插件数据目录同级位置。",
    legacy_plan_stale:"旧版数据在这次试算之后变过，请重新试算再执行，这样写入的才是你看到的那一份。",
    legacy_nothing_to_migrate:"这份旧版数据里没有可以自动迁移的来源。",
    legacy_scope_unavailable:"这份角色设置里没有要写入的配置分组，这一组会跳过，其余照常。",
    legacy_apply_failed:"迁移没有写入任何设置，请重新试算后再试一次。",
    legacy_request_invalid:"这次操作缺少必要的信息，请重新走一遍迁移的三步。",
    /* 配置保存的回绝也要有中文落点：这些码会经 product.request 出现在
       角色档案草稿、模型页等工作区里，不能只剩一句英文机器码。 */
    role_profile_configuration_invalid:"角色档案没有通过校验：头像需为 24 KB 以内的 JPEG，单个字段与整份档案都有字数上限。草稿已保留，请调整后再保存。",
    configuration_payload_too_large:"提交内容过大（角色头像上限 24 KB）。草稿已保留，请压缩图片或精简内容后再试。",
    configuration_request_invalid:"配置请求未通过校验，请重新读取后重试。",
    configuration_revision_conflict:"配置已经更新。草稿已保留，读取新版本后再核对。",
    configuration_storage_unavailable:"配置存储暂时不可用，这次没有写入；请稍后重新保存。",
    /* 投递状态审计账本错误码中文化。 */
    delivery_audit_request_invalid:"投递审计筛选参数无效，请重置条件后再试。",
    delivery_audit_unavailable:"投递审计账本暂不可用，请稍后刷新重试。",
    /* Token 与缓存诊断仪表盘错误码中文化。 */
    token_cache_request_invalid:"Token 与缓存查询参数无效，请切换时间范围后重试。",
    token_cache_unavailable:"Token 与缓存遥测服务暂不可用，请稍后刷新重试。",
    /* 灵性提示词对比沙盒错误码中文化。 */
    soul_sandbox_request_invalid:"提示词沙盒对比参数无效，请核对所选场景或候选文本后重试。",
    soul_sandbox_history_unavailable:"请从插件已管理的窗口里选择一条对话。",
    soul_sandbox_compare_failed:"提示词对比组装失败，请稍后重试。",
    /* 上下文编辑器错误码全中文化，避免裸露英文机器码。 */
    context_editor_umo_required:"请先选择要查看的对话会话。",
    context_editor_conflict:"该会话历史刚才已有新变化，已阻止覆盖；请刷新会话后再操作。",
    context_editor_index_out_of_range:"所选消息序号已变化，请刷新会话后重试。",
    context_editor_invalid_role:"消息角色无效，仅支持用户、角色、系统或工具。",
    context_editor_invalid_content:"消息内容格式无效或超过长度限制，请调整后再保存。",
    context_editor_request_invalid:"上下文编辑请求无效，请刷新页面后重试。",
    context_history_corrupt:"该会话原始历史记录格式损坏，无法安全解析。",
    context_history_too_large:"会话历史超过安全大小上限，无法继续写入。",
    context_snapshot_not_found:"所选回滚快照不存在或已被新快照轮替，请刷新快照列表。",
    context_snapshot_storage_unavailable:"快照存储目录暂不可用，请检查插件数据目录权限。",
    conversation_manager_unavailable:"当前宿主会话管理器暂不可用，请确认 AstrBot 正在运行。",
    conversation_not_found:"未找到所选会话，请刷新会话列表。",
    conversation_update_unavailable:"当前宿主不支持写回会话历史。",
    soul_context_unavailable:"请先选择已初始化的私聊角色后再配置灵魂画像与预设。",
    soul_scope_unsupported:"当前选中的是群聊专属角色，灵魂画像与主动联系预设仅对私聊角色生效。",
    soul_target_changed:"当前角色路由已切换，为避免误写其他角色已拦截本次操作，请刷新核对。",
    soul_profile_unavailable:"暂时读不到角色灵魂画像，请确认角色已就绪后刷新重试。",
    soul_profile_request_invalid:"灵魂画像读取请求无效，请刷新页面后重试。",
    soul_profile_update_invalid:"灵魂画像参数未通过校验，请核对滑块与称呼内容后再保存。",
    soul_profile_refresh_invalid:"灵魂画像重新识别请求无效，请刷新页面后重试。",
    soul_preset_not_found:"找不到所选的灵魂预设档位，请刷新页面后重试。",
    soul_preset_invalid:"所选灵魂预设参数无效，原有设置未被修改。",
    soul_preset_request_invalid:"灵魂预设读取请求无效，请刷新页面后重试。",
    soul_preset_preview_invalid:"灵魂预设差异预览请求无效，请刷新页面后重试。",
    soul_preset_apply_invalid:"灵魂预设应用请求无效，原有设置未被修改。",
    soul_preset_unknown_fields:"灵魂预设包含当前版本未注册的配置项，原有设置未被修改。",
    /* 补齐高频与域内后端错误码中文映射，避免写操作失败落入误导性读取兜底。 */
    browser_preferences_not_saved:"页面显示偏好未能确认保存，请稍后重试。",
    browser_preferences_invalid:"页面显示偏好参数无效，请刷新页面后重试。",
    display_preferences_invalid:"显示偏好设置无效，请核对选项后再试。",
    display_preferences_unavailable:"显示偏好存储暂不可用，请稍后重试。",
    hint_preferences_invalid:"引导提示偏好参数无效，请刷新页面后重试。",
    persona_designer_unavailable:"「新的她」对话模块尚未就绪，请刷新页面后重试。",
    account_link_command_invalid:"账号关联操作参数无效，请核对后重试。",
    account_link_cursor_invalid:"账号关联分页游标无效，请刷新列表后重试。",
    acquaintance_directory_read_failed:"无法读取成员与关系目录，请稍后刷新重试。",
    authorization_command_invalid:"权限修改请求无效，请核对后重试。",
    brand_icon_invalid:"自定义图标格式或裁剪内容无效，请重新选择图片。",
    brand_icon_not_found:"当前尚未配置自定义品牌图标。",
    brand_icon_request_invalid:"品牌图标上传请求无效，请刷新后重试。",
    brand_icon_too_large:"品牌图标体积超出上限，请缩小尺寸后重试。",
    brand_icon_type_invalid:"暂不支持该图片格式，请使用 PNG、JPEG、WebP 或 GIF。",
    brand_icon_unavailable:"品牌图标存储暂不可用，请检查数据目录权限后重试。",
    device_phone_connection_invalid:"手机设备连接参数无效，请核对地址与令牌后重试。",
    diagnostic_command_reply_not_sent:"诊断指令已执行，但未发出聊天回复。",
    expression_command_invalid:"表达规则操作参数无效，请刷新页面后重试。",
    group_llm_command_reply_not_sent:"群聊指令已处理，但未发出聊天回复。",
    group_memory_request_invalid:"群聊记忆请求参数无效，请刷新后重试。",
    group_model_request_invalid:"群聊模型请求参数无效，请核对配置后重试。",
    group_model_unavailable:"群聊模型配置暂不可用，请先确认已选定具体群聊窗口。",
    group_repeat_failed:"群聊复读处理未能完成，请稍后重试。",
    group_reply_request_invalid:"群聊回复配置请求无效，请刷新页面后重试。",
    host_busy:"当前正在执行另一项宿主操作，请稍后再试。",
    host_calendar_command_route:"日历指令需要通过已绑定的角色会话执行。",
    host_core_command_failed:"核心指令执行失败，请查看日志后重试。",
    host_core_reply_authorize_failed:"本轮回复授权校验未通过，未发送消息。",
    host_core_reply_capture_failed:"本轮消息上下文采集未完成，请稍后重试。",
    host_core_reply_prepare_failed:"回复上下文准备失败，请检查角色与模型配置。",
    host_group_preflight_failed:"群聊前置检查未通过，请核对群聊绑定与权限。",
    host_group_receive_failed:"群聊消息接收处理异常，请检查运行日志。",
    host_manually_stopped:"角色当前已被手动暂停接收消息，点「开始连接」即可恢复。",
    host_poke_invalid:"戳一戳参数无效，请核对次数与间隔后再试。",
    host_recall_invalid:"撤回记录请求参数无效，请刷新后重试。",
    host_scene_unsupported:"当前平台或会话暂不支持该场景能力。",
    host_target_unavailable:"当前会话目标不可用，请在「账号与会话」核对绑定。",
    identity_command_invalid:"成员身份资料操作参数无效，请核对后重试。",
    image_material_storage_unavailable:"图片素材存储暂不可用，请检查磁盘空间与权限。",
    image_prompt_capture_clear_failed:"清空生图提示词记录失败，请稍后重试。",
    image_prompt_capture_invalid:"生图提示词记录参数无效，请刷新后重试。",
    image_prompt_capture_missing:"找不到对应的生图提示词记录，可能已被清理。",
    image_prompt_capture_unavailable:"生图提示词记录服务暂不可用，请稍后重试。",
    invalid_permissions:"权限配置项无效，请核对后再保存。",
    journal_trigger_too_old:"该日期已超出最近 30 天补写范围，无法补写。",
    journal_trigger_in_future:"不能为未来的日期补写日记，请选择今天或更早的日期。",
    journal_date_invalid:"日期格式无效，请选择正确的年-月-日。",
    legacy_archive_query_invalid:"旧版归档查询参数无效，请刷新后重试。",
    legacy_configuration_not_imported:"所选旧版配置尚未导入，请先确认迁移计划。",
    legacy_configuration_unavailable:"旧版配置文件暂不可读，请核对目录路径。",
    legacy_contacts_private_target_required:"迁入旧版联系人前，请先选择具体的私聊目标窗口。",
    legacy_expression_mapping_confirmation_required:"请先确认旧版表达习惯的目标角色映射。",
    legacy_expression_mapping_required:"请为旧版表达习惯指定目标角色后再继续。",
    legacy_group_mapping_confirmation_required:"请先确认旧版群聊资料的目标群映射。",
    legacy_group_target_required:"迁入旧版群聊资料前，请先选择目标群聊。",
    legacy_group_worldbook_empty:"所选旧版群世界书没有可导入的内容。",
    legacy_journal_nothing_to_import:"所选旧版目录中没有可导入的日记或生活记录。",
    legacy_journal_private_target_required:"迁入旧版日记前，请先选择目标私聊窗口。",
    legacy_member_mapping_confirmation_required:"请先确认旧版成员档案的映射关系。",
    legacy_memory_mapping_confirmation_required:"请先确认旧版记忆资料的归属映射。",
    legacy_persona_mapping_confirmation_required:"请先确认旧版人设资料的目标角色映射。",
    legacy_private_memory_identity_unmatched:"旧版私聊记忆身份与当前窗口不匹配，请核对后重试。",
    legacy_private_memory_private_target_required:"迁入旧版私聊记忆前，请先选择目标私聊窗口。",
    legacy_reference_mapping_confirmation_required:"请先确认旧版参考图的目标角色映射。",
    legacy_reference_private_target_required:"迁入旧版参考图前，请先选择目标私聊窗口。",
    legacy_reference_service_unavailable:"参考图存储服务暂不可用，请稍后重试。",
    legacy_relationship_private_target_required:"迁入旧版关系资料前，请先选择目标私聊窗口。",
    legacy_restart_required:"旧版数据迁移已完成，请重载或重启 AstrBot 使变更生效。",
    legacy_upgrade_status_unavailable:"暂时无法读取旧版升级状态，请刷新后重试。",
    legacy_worldbook_target_conflict:"世界书目标存在冲突，请重新试算并确认归属。",
    life_command_invalid:"日记与生活操作参数无效，请刷新页面后重试。",
    life_query_invalid:"日记与生活查询条件无效，请刷新后重试。",
    life_storage_unavailable:"日记与生活数据暂不可用，请检查数据目录权限。",
    logs_unavailable:"当前无法读取运行日志，请稍后重试。",
    model_image_free_vram_failed:"释放显存请求未能完成，请检查本地生图服务状态。",
    model_image_local_probe_failed:"本地生图服务连通性探测失败，请核对地址与端口。",
    model_image_observability_unavailable:"生图运行观测数据暂不可用，请稍后刷新。",
    model_image_studio_failed:"生图工坊请求未能完成，请检查模型配置后重试。",
    model_image_studio_unavailable:"生图工坊暂未就绪，请先启用并配置生图后端。",
    model_image_templates_unavailable:"生图模板目录暂不可用，请刷新后重试。",
    model_image_workflow_import_failed:"工作流 JSON 导入失败，请检查文件格式是否完整。",
    model_memory_diagnostic_unavailable:"记忆与模型诊断暂不可用，请稍后重试。",
    model_stale_replace_failed:"批量替换失效模型未能完成，请刷新后重试。",
    model_stale_report_unavailable:"暂时无法读取失效模型扫描报告，请刷新后重试。",
    native_registry_unattached:"拓展注册中心尚未就绪，请重载插件后重试。",
    open_loop_request_invalid:"待跟进事项请求参数无效，请刷新后重试。",
    page_entry_unavailable:"页面入口授权暂不可用，请刷新控制台后重试。",
    page_storage_unavailable:"页面配置存储暂不可用，请检查插件数据目录权限。",
    person_nickname_command_invalid:"称呼设置内容无效，请检查长度与格式后再保存。",
    persona_standardization_invalid:"人设整理请求参数无效，请核对正文后重试。",
    persona_workshop_request_invalid:"人设工坊请求参数无效，请刷新后重试。",
    persona_workshop_storage_unavailable:"人设工坊存储暂不可用，请稍后重试。",
    phone_checkout_reply_not_sent:"手机查岗已执行，但未发出聊天回复。",
    phone_checkout_unavailable:"手机查岗功能暂不可用，请确认已开启相关权限。",
    phone_task_request_invalid:"手机任务请求参数无效，请核对后重试。",
    private_member_command_invalid:"私聊成员操作参数无效，请刷新后重试。",
    qzone_storage_unavailable:"空间动态数据暂不可用，请检查插件数据目录权限。",
    reality_request_invalid:"现实触及设置请求无效，请核对参数后重试。",
    relationship_command_invalid:"关系操作请求无效，请核对后重试。",
    relationship_query_invalid:"关系查询参数无效，请刷新页面后重试。",
    reply_storage_unavailable:"回复设置存储暂不可用，请稍后重试。",
    reset_command_reply_not_sent:"会话重置已完成，但未发出聊天回复。",
    role_profile_export_invalid:"角色档案导出请求无效，请刷新页面后重试。",
    role_profile_import_invalid:"角色档案导入文件内容无效，请核对 JSON 格式。",
    role_profile_migration_invalid:"角色档案迁移参数无效，请核对目标后重试。",
    role_profile_storage_unavailable:"角色档案存储暂不可用，请稍后重试。",
    room_ysm_invalid:"请选择 12 MiB 以内的三视图或 32 MiB 以内的模型包。",
    room_ysm_sheet_invalid:"请检查正、侧、背三个视图是否完整，使用纯色背景并留出空隙。",
    room_ysm_pack_invalid:"模型校验未通过，请用 ysm-validate 检查源包的骨骼、贴图与动作。",
    room_ysm_published:"检测到 YSGP 发布版 .ysm。请向作者获取包含 ysm.json、模型、贴图和动作的源 ZIP。",
    room_ysm_unavailable:"请检查小屋服务端的 NumPy、Pillow 依赖与临时目录。",
    room_animation_conflict:"其他窗口已更新角色，请重新打开 YSM 工作台。",
    room_animation_export_invalid:"导出失败，请检查文件大小后重试。",
    room_animation_unavailable:"暂时无法读写小屋角色，请稍后重试。",
    room_layout_invalid:"房间布置数据无效，请复位或重新调整后保存。",
    room_layout_unavailable:"房间布置存储暂不可用，请稍后重试。",
    screen_access_request_invalid:"屏幕感知权限设置无效，请核对后重试。",
    staging_not_claimed:"当前运行实例尚未完成会话认领，请在「账号与会话」核对绑定。",
    state_query_invalid:"状态查询参数无效，请刷新页面后重试。",
    storage_location_unavailable:"存储目录暂不可用，请检查磁盘挂载与读写权限。",
    stranger_remove_request_invalid:"移除陌生人记录参数无效，请刷新列表后重试。",
    stranger_target_request_invalid:"陌生人目标操作参数无效，请刷新列表后重试。",
    tts_provider_failed:"语音合成服务返回失败，请检查 TTS 提供方配置与余额。",
    work_cover_unavailable:"作品封面暂不可用，请稍后重试。"};
  /* 主题六套，按明暗分两组，每套对应小屋的一个时段或陈设风格。
     色值不在这里写——tokens.css 是唯一色源，这里只有名字与分组。
     色卡预览靠给元素套上 data-theme 真实渲染，而不是各写一份色值副本
     （旧写法把 bg/accent/quiet 硬编码在 app.js 里，加一套主题要改两个文件，
      漏改一处色卡就和实际不符）。 */
  const themes = ["courtyard","dawn","dusk","night","walnut","contrast"];
  const themeKey = "companion-v2-theme";
  const themeLightKey = "companion-v2-theme-follow-light";
  /* 每套主题在小屋里的对应光照。tokens.css 也各自声明了 --t-scene-light，
     两处必须一致；audit_theme_tokens.py 会校验 tokens.css 那一份的存在性。 */
  const themeLight = {courtyard:"day", dawn:"dawn", dusk:"dusk", night:"night", walnut:"dusk", contrast:"day"};
  /* 显示维度：主题之外还有密度、圆角、字号、动效。
     每个维度声明存储键、可选值与默认值；引导脚本 index.html 读同一组键。 */
  const dimensions = {
    theme:{key:themeKey,values:themes,fallback:"courtyard",dataset:"theme"},
    density:{key:"companion-v2-density",values:["compact","standard","roomy"],fallback:"standard",dataset:"density"},
    radius:{key:"companion-v2-radius",values:["sharp","standard","round"],fallback:"standard",dataset:"radius"},
    typeScale:{key:"companion-v2-type-scale",values:["s","m","l","xl"],fallback:"m",dataset:"typeScale"},
    motion:{key:"companion-v2-motion",values:["full","low","off"],fallback:"full",dataset:"motion"},
  };
  /* 桥接探测。
   *
   * 旧写法要求 window.AstrBotPluginPage 与 meta 标签同时存在，任一缺失就
   * 掉进「设计预览」模式，于是 38 处分支渲染「请从已登录的管理界面打开」——
   * 用户在真实宿主里看到的就是这句「连不上 AstrBot」。
   *
   * 现在改成：只要桥在就算接上，meta 标签只作为辅助信号（宿主可能还没有
   * 加这个标签，页面不该因此拒绝工作）。真的连不上时由请求失败确认来报错，
   * 而不是靠一个前置判断猜。
   *
   * 桥是宿主注入的，注入时机晚于脚本执行是正常的，所以这里还提供一个
   * 等待器：宿主在 ready 之前调 bridge() 会拿到 null，调用方可以重试。 */
  const bridgeOf = () => (window.AstrBotPluginPage && typeof window.AstrBotPluginPage.apiGet === "function")
    ? window.AstrBotPluginPage : null;
  /* 保留 hosted() 这个名字（很多调用点用它判断能力），但语义改为「桥可用」。 */
  const hosted = () => !!bridgeOf();

  /* 自己把页面桥 SDK 拉进来。
   *
   * 为什么需要这一步：`AstrBotPluginPage` 不是宿主无条件塞进页面的全局变量，
   * 它由 /api/plugin/page/bridge-sdk.js 定义。四个工作区的 workspace.html 都
   * 显式引了它，主页面此前没有——此时 bridgeOf() 永远为假，整页每个工作区
   * 都渲染「尚未读到宿主目录」，症状是「拓展页连不上 AstrBot」。
   *
   * 但也不能武断断言「宿主一定不注入」：有些宿主会在重写 HTML 时自动补上
   * 这条脚本（本地验收夹具 tools/check_product_page.cjs 就是这么做的）。
   * 所以这里做成**先等、等不到再拉**：宿主若已注入，什么都不发生；宿主若
   * 不注入，也能自愈。两种情况都成立，不必先弄清宿主版本。
   *
   * 只在 document 还是 loading 状态时追加，且全页面只试一次——脚本是在
   * 解析期被发现的，晚了就不再有机会执行，那时只能报失败给用户重试。 */
  /* 页面桥 SDK 的候选地址，按可能性排序，依次尝试。
   *
   * 为什么不写死一个：`AstrBotPluginPage` 由 AstrBot 的 plugin_page_bridge.js
   * 定义，而这条路由的对外路径在不同版本/不同托管方式下不完全一样。
   * 仓库里三处独立证据（tools/check_life_page.cjs、tools/check_relationship_page.cjs、
   * tests/demo_host_process.py）都指向 `/api/plugin/page/bridge-sdk.js`，
   * 所以它排第一；后面两个是相对形式，用于页面被挂在带前缀的路径下时。
   *
   * 写死一个的代价很不对称：猜对了只是省一个 404，猜错了整页连不上宿主，
   * 而症状只是一句「连接失败」。所以宁可多试。 */
  const SDK_CANDIDATES = [
    "/api/plugin/page/bridge-sdk.js",
    "api/plugin/page/bridge-sdk.js",
    "../api/plugin/page/bridge-sdk.js",
  ];
  let sdkAttempt = 0;

  /* 已经引过的脚本不重复引。用 includes 而不是完全匹配属性：
     宿主可能带上查询串或写成别的等价形式。

     但只在「它还有可能成功」时才算数：一个已经加载完、桥却仍没定义的标签是
     死标签——最常见的是宿主注入那条带 asset_token 的脚本因 token 失败。此时
     必须把它摘掉再试自己的候选地址，否则宿主一旦注入失败，页面就再没有第二次
     机会：那些候选是唯一不依赖宿主的路。 */
  const failedSdkTags = new WeakSet();

  function sdkAlreadyPresent(ready) {
    const tags = [...document.querySelectorAll("script[src]")]
      .filter(script => String(script.getAttribute?.("src") || script.src || "")
        .includes("bridge-sdk.js"));
    const dead = tags.filter(script => failedSdkTags.has(script)
      || (ready && script !== sdkLoading));
    if (dead.length) {
      for (const script of dead) script.remove?.();
      /* 摘掉之后当作「没有」处理，让调用方继续试候选。 */
      return tags.some(script => !dead.includes(script));
    }
    return tags.length > 0;
  }

  /* 正在加载的那个标签。等待器每一拍都会来问一次，没有这个护栏就会在
     同步路径上连着插两三个同样的 script（等待器入口一次、第一拍一次），
     并且把 sdkAttempt 推过头，把候选表白白用掉。 */
  let sdkLoading = null;

  function requestBridgeSdk() {
    if (bridgeOf()) return;
    if (sdkLoading) return;
    if (sdkAlreadyPresent(false)) return;
    if (sdkAttempt >= SDK_CANDIDATES.length) return;
    const path = SDK_CANDIDATES[sdkAttempt++];
    /* 不能按 readyState 设限。这个模块是 `defer` 的，执行时 readyState 已经是
       "interactive"——那之后动态插进去的脚本仍然会执行，但按
       `readyState === "loading"` 判断就会永远不插入，整页连不上桥。 */
    const script = document.createElement("script");
    script.src = path;
    const finishFailure = () => {
      failedSdkTags.add(script);
      if (sdkLoading === script) sdkLoading = null;
      script.remove?.();
      if (!bridgeOf()) requestBridgeSdk();
    };
    script.addEventListener("load", () => {
      /* 加载成功但桥没定义（路由返回了别的东西）：移除失败节点并继续试下一个候选。 */
      if (bridgeOf()) { if (sdkLoading === script) sdkLoading = null; return; }
      finishFailure();
    });
    script.addEventListener("error", () => {
      /* 这个地址没有：移除失败节点再试下一个。全都试完就停下，由等待器超时报错。 */
      finishFailure();
    });
    sdkLoading = script;
    document.head.appendChild(script);
  }

  /* 各页取桥的统一入口，写成 `bridgeNow() || await bridgeFor()`。
   *
   * 为什么是这个形状：
   *   - 桥通常早就就位（product.connect() 先跑），那时 bridgeNow() 命中，
   *     整条路径是同步的。单写 `await bridgeFor()` 会让每个 api() 至少多
   *     一拍微任务——那会改变调用方看到的时序，mount 之后立刻发请求的
   *     用例会读到空数组。
   *   - 桥真的还没出现时才走 bridgeFor() 等待。它的失败路径抛出的是可翻译
   *     的 bridge_unavailable，而不是 TypeError。
   *
   * 一个写错过的替代方案记在这里，免得下次再写：
   *   `await (CompanionProduct?.whenBridgeReady?.() ?? Promise.resolve(window.AstrBotPluginPage))`
   * `??` 的右半边会**立刻求值**——product 没提供等待器时（测试夹具、或某个
   * 页面先于 product-page.js 就绪），拿到的是 undefined，接着 bridge.apiGet
   * 抛 TypeError，用户看到的是一句无从翻译的类型错误。 */
  function bridgeNow() {
    return bridgeOf();
  }

  async function bridgeFor() {
    if (typeof whenBridgeReady === "function") return await whenBridgeReady();
    const found = bridgeOf();
    if (!found) throw Object.assign(new Error(errors.bridge_unavailable), {code: "bridge_unavailable"});
    return found;
  }

  /* 等桥就绪：先看有没有；没有就先尝试自己引 SDK，再等它出现。
     waitFor 毫秒内没等到才算真的没接上。 */
  function whenBridgeReady(timeout = 10000) {
    if (bridgeOf()) return Promise.resolve(bridgeOf());
    requestBridgeSdk();
    return new Promise((resolve, reject) => {
      const started = Date.now();
      const tick = () => {
        const found = bridgeOf();
        if (found) return resolve(found);
        /* 桥还没到，且还没试过自己引——补一次（首屏可能因为 readyState
           已经走完 loading 而没引上，这里给一个迟到的机会）。 */
        /* 还在等桥就继续把候选试下去（首次会从这里启动第一个）。
           全失败时 requestBridgeSdk 自己会停下，不再重复插。 */
        requestBridgeSdk();
        if (Date.now() - started >= timeout) {
          return reject(Object.assign(new Error(errors.bridge_unavailable), {code: "bridge_unavailable"}));
        }
        setTimeout(tick, 80);
      };
      tick();
    });
  }
  function resolveFallbackErrorMessage(code, write = false) {
    if (errors[code]) return errors[code];
    if (typeof code === "string" && code) {
      if (/_(?:revision_)?conflict$/.test(code)) return "数据已被其他操作更新，草稿已保留，请刷新核对最新状态后再试。";
      if (/_changed$/.test(code)) return "当前对象或配置已发生变化，请刷新页面后重新操作。";
      if (/_too_large$/.test(code)) return "提交的内容体积超过上限，请精简或压缩后再试。";
      if (/_not_found$|_missing$|_unknown$/.test(code)) return "找不到对应的记录或项目，可能已被移除，请刷新核对。";
      if (/_denied$|_unauthorized$/.test(code)) return "当前权限不允许执行此操作，请检查账号与关系权限。";
      if (/_timeout$/.test(code)) return "请求等待超时，请稍后刷新核对结果。";
      if (/_disabled$/.test(code)) return "对应功能当前未开启，请先启用相关开关后再试。";
      if (/_limit$|_limit_reached$/.test(code)) return "已达到数量或频率上限，请整理已有条目或稍后再试。";
      if (/_unavailable$/.test(code)) return write ? "对应服务暂不可用，本次修改未写入，请稍后重试。" : "对应服务暂不可用，请稍后刷新重试。";
      if (/_invalid$|_required$/.test(code)) return write ? "填写的内容或参数未通过校验，草稿已保留，请检查后重试。" : "请求参数无效，请刷新页面后重试。";
      if (/_failed$/.test(code)) return write ? "操作未能完成，请检查配置与运行日志后重试。" : "读取操作失败，请稍后重试。";
    }
    return write ? "操作未能完成，请刷新核对后重试。" : "暂不可读取，请刷新核对。";
  }
  const fail = (code, confirmed = false, write = false) => Object.assign(new Error(resolveFallbackErrorMessage(code, write)),
    {code, ...(confirmed ? {confirmed:true} : {})});
  /* 结果未知的码：请求可能已经送到服务端并落库，也可能根本没发出去。
     这些不能按「明确回绝」清掉待核对请求，只能继续沿用原操作核对。
     其余机器码是插件自己写的域内错误，代表一次确定的服务端答复。 */
  const UNCERTAIN_CODES = new Set(["bridge_timeout", "bridge_unavailable",
    "invalid_response", "plugin_web_internal_error", "dashboard_bridge_not_ready",
    "timeout", "request_timeout", "network_error", "canceled", "cancelled", "aborted"]);
  const isUncertainCode = code => typeof code !== "string" || !code
    || UNCERTAIN_CODES.has(code) || code.startsWith("bridge_")
    || code.startsWith("dashboard_bridge_");
  let bridge, catalog, manifest, data = {}, failures = {}, failureCodes = {}, selected = {target_id:null,role_id:null,bot_id:null};
  let selectionGuard = () => true, selectionIntent = 0, selectionNotice = "";
  let browserPreferenceIdentity = null, browserPreferenceNotice = "";
  let browserPreferenceValues = {selection:null, room_card_position:null, room_card_collapsed:null};
  const loadedBrowserPreferences = new Set();
  let browserPreferenceWrites = Promise.resolve();
  let browserPreferenceRevision = 0;
  const unsavedBrowserPreferences = new Map();
  let bridgeReady = false;
  let releaseAppearanceContext = null;
  let generation = 0, changed = () => {}, loading = false, summaryLoading = false, summaryLoadingToken = 0, notice = "";
  const workspaceFrames = new Map();
  const pendingWorkspaceFocus = new Map();
  const workspaceDraftRequests = new Map();
  let workspaceDraftSequence = 0;
  const WORKSPACE_DRAFT_TITLES = {host:"账号与会话", identity:"成员资料", life:"日记与生活", relationships:"人物与关系", persona:"人格问卷", designer:"新的她"};
  function workspaceDirtyDrafts() {
    return [...workspaceFrames].filter(([owner,context])=>owner.isConnected && context.draft?.dirty)
      .map(([owner,context])=>({id:"workspace-"+context.kind,title:context.draft.title||WORKSPACE_DRAFT_TITLES[context.kind]||"当前工作区",
        fields:context.draft.fields||[],save:()=>workspaceDraftAction(owner,context,"save"),
        discard:()=>workspaceDraftAction(owner,context,"discard")}));
  }
  function workspaceDraftAction(owner,context,action) {
    const label = context?.draft?.title || WORKSPACE_DRAFT_TITLES[context?.kind] || "当前工作区";
    return new Promise(resolve=>{
      const requestId="draft-"+(++workspaceDraftSequence);
      const timer=setTimeout(()=>{workspaceDraftRequests.delete(requestId);resolve({error:`操作回执未收到，请回到「${label}」核对。`});},65000);
      workspaceDraftRequests.set(requestId,{owner,context,resolve,timer});
      owner.contentWindow.postMessage({channel:"companion-workspace",kind:"draft-action",requestId,action},"*");
    });
  }
  const workspaceBundleLoads = new Map();
  let growthPage = null, growthCursor = null, growthBusy = false;
  let extensionCards = [];
  let worldGlobe = null;
  let worldGlobeTicket = 0;
  let proactiveVitality = null;
  let proactiveVitalityLoading = false;
  let vitalityTicket = 0;
  const pendingGrowth = new Map();
  function readWebStorage(kind, key) {
    try {
      const store = kind === "session"
        ? (typeof sessionStorage !== "undefined" ? sessionStorage : window.sessionStorage)
        : (typeof localStorage !== "undefined" ? localStorage : window.localStorage);
      return store && typeof store.getItem === "function" ? store.getItem(key) : null;
    } catch (_) {
      return null;
    }
  }
  function writeWebStorage(kind, key, value) {
    try {
      const store = kind === "session"
        ? (typeof sessionStorage !== "undefined" ? sessionStorage : window.sessionStorage)
        : (typeof localStorage !== "undefined" ? localStorage : window.localStorage);
      if (!store) return false;
      if (value === null || value === undefined) {
        if (typeof store.removeItem === "function") store.removeItem(key);
      } else if (typeof store.setItem === "function") {
        store.setItem(key, String(value));
      }
      return true;
    } catch (_) {
      return false;
    }
  }
  const appearance = {};
  let hasLocalThemePreference = false;
  for (const [name, spec] of Object.entries(dimensions)) {
    let value = spec.fallback;
    const saved = readWebStorage("local", spec.key);
    if (spec.values.includes(saved)) {
      value = saved;
      if (name === "theme") hasLocalThemePreference = true;
    }
    appearance[name] = value;
  }
  const currentTheme = () => appearance.theme;
  /* 「跟随时段」默认关。开了之后界面主题跟着小屋当前光照走，
     但只在时段真的变了才切——每次渲染都切会把用户手选的主题冲掉。 */
  let followLight = readWebStorage("local", themeLightKey) === "on";
  const viewModeKey = "companion-v2-view-mode";
  let viewMode = readWebStorage("local", viewModeKey) === "simple_private" ? "simple_private" : "full";
  let viewModeSelected = viewMode === "simple_private";
  const simplePrivateGroupKey = "companion-v2-simple-private-group";
  let simplePrivateShowGroup = readWebStorage("local", simplePrivateGroupKey) === "on";
  let simplePrivateGroupSelected = simplePrivateShowGroup;
  function applyViewMode(mode) {
    const next = mode === "simple_private" ? "simple_private" : "full";
    viewModeSelected = true;
    if (viewMode === next) return false;
    viewMode = next;
    writeWebStorage("local", viewModeKey, next);
    if (typeof window.CustomEvent === "function") {
      window.dispatchEvent?.(new window.CustomEvent("companion:view-mode-changed"));
    }
    return true;
  }
  function setViewMode(mode) {
    if (applyViewMode(mode)) displayPreferencesChanged();
    return viewMode;
  }
  function applySimplePrivateShowGroup(enabled) {
    const next = Boolean(enabled);
    simplePrivateGroupSelected = true;
    if (simplePrivateShowGroup === next) return false;
    simplePrivateShowGroup = next;
    writeWebStorage("local", simplePrivateGroupKey, next ? "on" : "off");
    if (typeof window.CustomEvent === "function") {
      window.dispatchEvent?.(new window.CustomEvent("companion:view-mode-changed"));
    }
    return true;
  }
  function setSimplePrivateShowGroup(enabled) {
    if (applySimplePrivateShowGroup(enabled)) displayPreferencesChanged();
    return simplePrivateShowGroup;
  }
  let lastSceneLight = "";
  /* AstrBot 把插件页放在 sandbox="allow-scripts" 的 iframe 里，没有
     allow-same-origin。这个 iframe 是 opaque origin，localStorage 会直接抛
     SecurityError。以前只写 localStorage，于是每次刷新网页外观都回到默认；
     桥接 API 走宿主同源请求，所以把同一组偏好按 Dashboard 账号存到插件数据。
     localStorage 仍然保留：页面直接打开、或未来宿主放开 same-origin 时它仍是
     零延迟的首屏缓存。 */
  let preferencesTouched = 0, preferencesApplying = false, preferenceSaveTimer = null;
  /* 左栏布局（隐藏项 + 组内顺序）由外壳的 CompanionDisplayPreferences 持有，
     这里只负责透传：读当前值快照、写回一次恢复。走可选链，页面直接打开
     或旧版外壳没有这个 API 时不抛错、也不写这两键。 */
  const railLayoutOf = () => {
    const shell = window.CompanionDisplayPreferences;
    return typeof shell?.railLayout === "function" ? (shell.railLayout() || null) : null;
  };
  const railLayoutIsDefault = () => {
    const layout = railLayoutOf();
    if (!layout) return true;
    const hidden = Array.isArray(layout.hidden) ? layout.hidden : [];
    const order = layout.order && typeof layout.order === "object" ? layout.order : {};
    return hidden.length === 0
      && Object.values(order).every(items => !Array.isArray(items) || items.length === 0);
  };
  const displayPreferencesSnapshot = () => {
    const snapshot = {
      appearance:{...appearance},
      followLight:Boolean(followLight),
      largeText:Boolean(window.CompanionDisplayPreferences?.largeText?.()),
    };
    if (typeof window.CompanionDisplayPreferences?.liteRoom3D === "function") {
      snapshot.liteRoom3D = Boolean(window.CompanionDisplayPreferences.liteRoom3D());
    }
    if (viewModeSelected) snapshot.simplePrivate = viewMode === "simple_private";
    if (simplePrivateGroupSelected) snapshot.simplePrivateShowGroup = Boolean(simplePrivateShowGroup);
    const layout = railLayoutOf();
    if (layout) {
      snapshot.railHidden = Array.isArray(layout.hidden) ? [...layout.hidden] : [];
      snapshot.railOrder = layout.order && typeof layout.order === "object" ? {...layout.order} : {};
    }
    return snapshot;
  };
  const preferencesAreDefault = () => Object.entries(dimensions).every(([name, spec]) => appearance[name] === spec.fallback)
    && !followLight && !window.CompanionDisplayPreferences?.largeText?.()
    && !window.CompanionDisplayPreferences?.liteRoom3D?.() && viewMode === "full"
    && !simplePrivateShowGroup
    && railLayoutIsDefault();
  function scheduleDisplayPreferencesSave() {
    if (preferencesApplying || !bridgeReady) return;
    if (preferenceSaveTimer) clearTimeout(preferenceSaveTimer);
    preferenceSaveTimer = setTimeout(() => {
      preferenceSaveTimer = null;
      if (preferencesApplying || !bridgeReady) return;
      api("POST", "page/display-preferences", displayPreferencesSnapshot()).catch(error => {
        const code = error?.code || "display_preferences_unavailable";
        /* 外观页承诺「同一账号换设备同步」。只写 console 的话用户以为已保存，
           换设备才发现回到默认；这里保留诊断，同时走现有 changed() 通道让外壳
           用 toast 给出可见失败提示。成功路径不变。 */
        console.warn("[CompanionV2] Display preferences were not saved", {code});
        if (typeof changed === "function") changed({kind:"display-preferences-error", code,
          message:"外观偏好没有保存成功；刷新或换设备后可能仍是旧设置。"});
      });
    }, 120);
  }
  function applyDisplayPreferences(saved) {
    if (!saved || typeof saved !== "object" || !saved.appearance || typeof saved.appearance !== "object") return false;
    preferencesApplying = true;
    try {
      for (const [name, spec] of Object.entries(dimensions)) {
        if (spec.values.includes(saved.appearance[name])) appearance[name] = saved.appearance[name];
      }
      followLight = saved.followLight === true;
      applyAppearance();
      sendWorkspace({kind:"appearance",appearance:{...appearance}});
      if (typeof saved.largeText === "boolean") {
        window.CompanionDisplayPreferences?.setLargeText?.(saved.largeText);
      }
      if (typeof saved.liteRoom3D === "boolean") {
        window.CompanionDisplayPreferences?.setLiteRoom3D?.(saved.liteRoom3D);
      }
      if (typeof saved.simplePrivate === "boolean") {
        applyViewMode(saved.simplePrivate ? "simple_private" : "full");
      }
      if (typeof saved.simplePrivateShowGroup === "boolean") {
        applySimplePrivateShowGroup(saved.simplePrivateShowGroup);
      }
      /* 服务端没有这两键时不去动用户当前布局——只有真的存过才恢复。 */
      if (saved.railHidden !== undefined || saved.railOrder !== undefined) {
        window.CompanionDisplayPreferences?.setRailLayout?.({
          hidden: Array.isArray(saved.railHidden) ? saved.railHidden : [],
          order: saved.railOrder && typeof saved.railOrder === "object" ? saved.railOrder : {},
        });
      }
    } finally { preferencesApplying = false; }
    return true;
  }
  function displayPreferencesChanged() {
    if (preferencesApplying) return;
    preferencesTouched += 1;
    scheduleDisplayPreferencesSave();
  }
  const THEME_CANVAS_COLORS = {
    dawn: "#f4f1ea",
    light: "#eef3ec",
    courtyard: "#eef3ec",
    dusk: "#faf1e8",
    night: "#15171f",
    dark: "#15171f",
    walnut: "#1d1a16",
    contrast: "#ffffff",
  };
  const DARK_THEME_IDS = new Set(["night", "dark", "walnut"]);
  function syncThemeColorMeta(themeId = appearance.theme) {
    const root = document.documentElement;
    const isDark = DARK_THEME_IDS.has(themeId);
    let color = THEME_CANVAS_COLORS[themeId] || THEME_CANVAS_COLORS.courtyard;
    try {
      if (typeof getComputedStyle === "function" && root) {
        const computed = getComputedStyle(root).getPropertyValue("--t-canvas").trim();
        if (computed) color = computed;
      }
    } catch (_) {}
    const updateMeta = (name, value) => {
      const meta = document.querySelector?.(`meta[name="${name}"]`);
      meta?.setAttribute?.("content", value);
    };
    updateMeta("theme-color", color);
    updateMeta("color-scheme", isDark ? "dark" : "light");
    if (root?.style) root.style.colorScheme = isDark ? "dark" : "light";
  }
  function applyAppearance() {
    const root = document.documentElement;
    for (const [name, spec] of Object.entries(dimensions)) root.dataset[spec.dataset] = appearance[name];
    root.dataset.themeReady = "";
    syncThemeColorMeta(appearance.theme);
  }
  /* 主题切换：用 :root.is-theme-switching 单帧冻结局部过渡（消除按钮/芯片滞后 167ms 棋盘撕裂），
     支持 View Transition 时执行 160ms 真实像素叠化（零纯色黑屏/白屏遮幕），
     否则或减少动效/入场期间执行原子单帧瞬切，并同步通知所有已挂载嵌入工作区。 */
  function crossfadeTheme(next) {
    const root = document.documentElement;
    if (!root) return;
    const previous = root.dataset?.theme;
    const reduced = appearance.motion !== "full"
      || matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    const entering = Boolean(document.body?.classList?.contains?.("is-entrance"));
    const commit = () => {
      root.classList?.add?.("is-theme-switching");
      root.dataset.theme = next;
      syncThemeColorMeta(next);
      sendWorkspace({kind:"theme", theme:next});
      try { void root.offsetHeight; } catch (_) {}
    };
    const releaseGuard = () => {
      root.classList?.remove?.("is-theme-switching");
    };
    if (!reduced && !entering && previous && previous !== next && typeof document.startViewTransition === "function") {
      try {
        const transition = document.startViewTransition(commit);
        let settled = false;
        const finish = () => {
          if (settled) return;
          settled = true;
          releaseGuard();
        };
        if (transition?.finished && typeof transition.finished.finally === "function") {
          transition.finished.finally(finish);
        }
        setTimeout(finish, 360)?.unref?.();
        return;
      } catch (_) { /* 后台页签等场景下回退原子瞬切 */ }
    }
    const guard = window.CompanionTheme?.freezeTransitions?.(root);
    commit();
    if (guard && typeof guard.scheduleRelease === "function") {
      guard.scheduleRelease();
    } else if (typeof requestAnimationFrame === "function") {
      requestAnimationFrame(() => requestAnimationFrame(releaseGuard));
    } else {
      setTimeout(releaseGuard, 32)?.unref?.();
    }
  }
  function broadcastThemeChanged(themeValue) {
    const scheme = (themeValue === "night" || themeValue === "walnut") ? "dark" : "light";
    const detail = {theme: themeValue, scheme};
    try {
      if (typeof CustomEvent === "function") {
        window.dispatchEvent?.(new CustomEvent("companion:theme-changed", {detail}));
      }
    } catch (_) {}
    const payload = {type: "companion:theme-changed", channel: "companion-extension", theme: themeValue, scheme};
    for (const owner of workspaceFrames.keys()) {
      try {
        if (owner.isConnected) owner.contentWindow?.postMessage(payload, "*");
      } catch (_) {}
    }
    try {
      if (window.parent && window.parent !== window) {
        window.parent.postMessage(payload, "*");
      }
    } catch (_) {}
  }
  function setAppearance(name, value) {
    const spec = dimensions[name];
    if (!spec || !spec.values.includes(value) || appearance[name] === value) return appearance[name];
    appearance[name] = value;
    if (name === "theme") crossfadeTheme(value);
    else applyAppearance();
    writeWebStorage("local", spec.key, value);
    displayPreferencesChanged();
    if (name === "theme") {
      broadcastThemeChanged(value);
    } else {
      sendWorkspace({kind:"appearance",name,value});
    }
    return appearance[name];
  }
  function setFollowLight(on) {
    const next = !!on, changed = followLight !== next;
    followLight = next;
    writeWebStorage("local", themeLightKey, followLight ? "on" : "off");
    if (changed) displayPreferencesChanged();
    return followLight;
  }
  /* 小屋光照变化时调用。跟随时段开着才会切主题，
     且必须与当前主题的对应光照不同才动，避免同一时段反复写。 */
  function syncLight(light) {
    if (!light || light === lastSceneLight) return null;
    lastSceneLight = light;
    if (!followLight) return null;
    const match = Object.entries(themeLight).find(([, value]) => value === light);
    // 一个光照对应多套主题（黄昏同时是暮色与深林），此时保留用户当前选择。
    if (!match || themeLight[appearance.theme] === light) return null;
    const candidates = Object.entries(themeLight).filter(([, value]) => value === light).map(([id]) => id);
    const next = candidates.length === 1 ? candidates[0] : appearance.theme;
    return next === appearance.theme ? null : setAppearance("theme", next);
  }
  function resetAppearance() {
    for (const [name, spec] of Object.entries(dimensions)) setAppearance(name, spec.fallback);
    return {...appearance};
  }
  const initialRootTheme = typeof document !== "undefined" ? (document.documentElement?.dataset?.theme || "") : "";
  if (hasLocalThemePreference) {
    applyAppearance();
  } else {
    const root = typeof document !== "undefined" ? document.documentElement : null;
    const preserveDark = initialRootTheme === "night" || initialRootTheme === "dark" || initialRootTheme === "walnut"
      || Boolean(typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(prefers-color-scheme: dark)")?.matches);
    if (root?.dataset) {
      for (const [name, spec] of Object.entries(dimensions)) {
        if (name === "theme" && preserveDark) continue;
        root.dataset[spec.dataset] = appearance[name];
      }
      if (preserveDark && !initialRootTheme) root.dataset.theme = "night";
      root.dataset.themeReady = "";
    }
    syncThemeColorMeta(preserveDark ? (initialRootTheme === "walnut" ? "walnut" : "night") : appearance.theme);
  }
  function setTheme(theme) { return setAppearance("theme", theme); }
  function sendWorkspace(payload) {
    for (const owner of workspaceFrames.keys()) {
      if (owner.isConnected) owner.contentWindow.postMessage({channel:"companion-workspace",...payload},"*");
    }
  }
  const target = () => catalog?.targets.find(item => item.target_id === selected.target_id
    && item.bot_id === selected.bot_id);
  const roleChoiceKey = choice => JSON.stringify([choice.target.bot_id, choice.role.role_id]);
  const browserIdentity = () => catalog?.installation_id && catalog?.operator_id
    ? JSON.stringify([catalog.installation_id, catalog.operator_id]) : null;
  const selectedChoice = () => roleChoices().find(item => item.target.bot_id === selected.bot_id
    && item.role.role_id === selected.role_id);
  const windowRole = () => target()?.roles.find(item => item.role_id === selected.role_id) || null;
  const targetPreference = item => [
    item.scope_kind === "private" ? 1 : 0,
    item.scope_kind === "private" && item.participant_id && item.participant_id !== "*" ? 1 : 0,
    item.display_name ? 1 : 0,
  ];
  const prefersTarget = (candidate, current) => {
    const left = targetPreference(candidate), right = targetPreference(current);
    const index = left.findIndex((value, position) => value !== right[position]);
    return index !== -1 && left[index] > right[index];
  };
  const roleChoices = () => {
    const choices = new Map();
    for (const item of catalog?.targets || []) for (const persona of item.roles || []) {
      const key = roleChoiceKey({target:item, role:persona});
      const previous = choices.get(key);
      if (!previous || prefersTarget(item, previous.target)) {
        choices.set(key, {target:item, role:persona});
      }
    }
    return [...choices.values()].sort((a,b) => roleLabel(a.role).localeCompare(roleLabel(b.role), "zh-CN")
      || accountLabel(a.target).localeCompare(accountLabel(b.target), "zh-CN"));
  };
  const roleTarget = () => {
    const current = target();
    if (current?.scope_kind === "private" && current.participant_id !== "*"
        && current.roles.some(item => item.role_id === selected.role_id)) return current;
    return selectedChoice()?.target || null;
  };
  const roleSelection = () => ({target_id:roleTarget()?.target_id ?? null,
    role_id:selected.role_id, bot_id:selected.bot_id});
  const role = () => {
    const current = windowRole(), ownerTarget = roleTarget();
    const owner = ownerTarget?.roles.find(item => item.role_id === selected.role_id);
    if (!owner) return current;
    // A group reply route edits only that window; group model routes also expose
    // role defaults, and group config routes expose role-owned system prompts.
    if (!target() && ownerTarget.scope_kind === "group")
      return {...owner, reply_api:null, group_memory_api:null};
    if (target()?.scope_kind !== "group" || target()?.group_id === "*" || owner === current) return owner;
    return {...owner, reply_api:current?.reply_api || null, model_api:current?.model_api || null,
      role_config_api:current?.role_config_api || null, group_memory_api:current?.group_memory_api || null};
  };
  const scopeKey = () => JSON.stringify([catalog?.installation_id, catalog?.operator_id,
    selected.bot_id, selected.target_id, selected.role_id]);
  const roomLayoutScope = () => bridgeReady && (!loading || catalog)
    ? JSON.stringify(catalog
      ? [catalog.installation_id, selected.bot_id, selected.target_id, selected.role_id]
      : [null, null, null, null])
    : null;
  function browserPreferencesFeedback(message) {
    if (browserPreferenceNotice === message) return;
    browserPreferenceNotice = message;
    if (typeof window.dispatchEvent === "function" && typeof window.CustomEvent === "function")
      window.dispatchEvent(new window.CustomEvent("companion:browser-preferences-changed"));
    changed({kind:"browser-preferences", message});
  }
  function restoreBrowserPreferences(preferences) {
    for (const name of ["selection", "room_card_position", "room_card_collapsed"]) {
      if (loadedBrowserPreferences.has(name)) continue;
      browserPreferenceValues[name] = preferences?.[name] ?? null;
      loadedBrowserPreferences.add(name);
    }
  }
  function browserPreferenceMatches(saved, name, value) {
    if (value === null) return (saved?.[name] ?? null) === null;
    if (typeof value === "boolean") return saved?.[name] === value;
    return Boolean(saved?.[name]) && Object.entries(value).every(([key, item]) => saved[name][key] === item);
  }
  function saveBrowserPreferences(patch) {
    const identity = browserPreferenceIdentity;
    if (!identity) return Promise.resolve(false);
    const update = JSON.parse(JSON.stringify(patch));
    Object.assign(browserPreferenceValues, update);
    for (const name of Object.keys(update)) loadedBrowserPreferences.add(name);
    const revision = ++browserPreferenceRevision;
    for (const name of Object.keys(update)) unsavedBrowserPreferences.set(name, revision);
    // Keep writes ordered: an older response must not replace a newer Cookie.
    browserPreferenceWrites = browserPreferenceWrites.then(async () => {
      if (identity !== browserPreferenceIdentity) return false;
      const revisions = new Map(unsavedBrowserPreferences);
      if (!revisions.size) return true;
      const snapshot = JSON.parse(JSON.stringify(Object.fromEntries(
        [...revisions.keys()].map(name => [name, browserPreferenceValues[name]]))));
      const commit = async payload => {
        // Save outstanding edits together, including edits from a failed request.
        await api("POST", "page/browser-preferences", payload);
        const result = await api("GET", "page/browser-preferences");
        const saved = result?.preferences;
        const matches = Object.entries(payload).every(([name, value]) => browserPreferenceMatches(saved, name, value));
        if (!matches) throw fail("browser_preferences_not_saved");
        return saved;
      };
      try {
        const saved = await commit(snapshot);
        if (identity === browserPreferenceIdentity) {
          restoreBrowserPreferences(saved);
          for (const [name, savedRevision] of revisions)
            if (unsavedBrowserPreferences.get(name) === savedRevision) unsavedBrowserPreferences.delete(name);
          if (!unsavedBrowserPreferences.size) browserPreferencesFeedback("");
        }
        return true;
      } catch (error) {
        // Graceful fallback when running against an older host that does not yet recognize room_card_collapsed.
        if (error?.code === "browser_preferences_invalid" && Object.hasOwn(snapshot, "room_card_collapsed")) {
          if (unsavedBrowserPreferences.get("room_card_collapsed") === revisions.get("room_card_collapsed")) {
            unsavedBrowserPreferences.delete("room_card_collapsed");
          }
          const requiredOnly = Object.fromEntries(
            Object.entries(snapshot).filter(([name]) => name !== "room_card_collapsed"));
          if (!Object.keys(requiredOnly).length) return false;
          try {
            const saved = await commit(requiredOnly);
            if (identity === browserPreferenceIdentity) {
              restoreBrowserPreferences(saved);
              for (const [name, savedRevision] of revisions)
                if (name !== "room_card_collapsed" && unsavedBrowserPreferences.get(name) === savedRevision)
                  unsavedBrowserPreferences.delete(name);
              if (!unsavedBrowserPreferences.size) browserPreferencesFeedback("");
            }
            return true;
          } catch (_) { /* fall through to standard cookie feedback */ }
        }
        if (identity === browserPreferenceIdentity) browserPreferencesFeedback(
          "浏览器 Cookie 未能保存，角色、窗口或卡片位置的更改可能在重新打开后丢失。请检查浏览器 Cookie 设置与连接。");
        return false;
      }
    });
    return browserPreferenceWrites;
  }
  function persistSelection() {
    return saveBrowserPreferences({selection:selected.bot_id && selected.role_id ? {...selected} : null});
  }
  function notifyScope() {
    if (typeof window.dispatchEvent === "function" && typeof window.CustomEvent === "function")
      window.dispatchEvent(new window.CustomEvent("companion:scope-changed", {detail:{...selected}}));
  }
  /* 后端 outcome_response() 把机器码同时放在 message 与 data.code 上，因为页面桥
     只转发 message、会丢掉信封其余字段。所以取码要看两处，不能只认 data.code；
     下面 api() 里的英文措辞兜底只是老桥接形态的退路。 */
  const CODE = /^[a-z][a-z0-9_]{2,60}$/;
  function responseCode(message) {
    if (typeof message !== "string") return "";
    if (/^(未找到该路由|route (?:was )?not found|no matching route)[。.]?$/i.test(message.trim())) {
      return "route_not_found";
    }
    return CODE.test(message) ? message : "";
  }
  const codeOf = wrapped => wrapped?.data?.code || responseCode(wrapped?.message);
  /* The current Dashboard bridge resolves the inner ``data`` object.  Older
     bridges can still return the whole envelope, while some legitimate inner
     payloads use ``status: "ok"`` for their own diagnostic state.  Envelope
     detection therefore also checks the key shape before unwrapping. */
  const ENVELOPE_KEYS = new Set(["status", "message", "reason", "data", "error", "code"]);
  const hasOwn = (value, name) => !!value && typeof value === "object"
    && Object.prototype.hasOwnProperty.call(value, name);
  const isEnvelope = value => !!value && typeof value === "object" && !Array.isArray(value)
    && ["ok", "error"].includes(value.status) && hasOwn(value, "data")
    && Object.keys(value).every(name => ENVELOPE_KEYS.has(name));
  function unwrap(response, isWrite = false) {
    const dataOnly = response && typeof response === "object" && !Array.isArray(response)
      && Object.keys(response).length === 1 && hasOwn(response, "data");
    const wrapped = isEnvelope(response) ? response : dataOnly && isEnvelope(response.data) ? response.data : null;
    if (wrapped?.status === "error") {
      const err = fail(codeOf(wrapped) || "invalid_response", true, isWrite);
      if (wrapped.data && typeof wrapped.data === "object" && !Array.isArray(wrapped.data)) err.details = wrapped.data;
      throw err;
    }
    let value = wrapped ? wrapped.data : response;
    /* A bridge shim may preserve one anonymous data layer without the
       envelope fields.  Only unwrap the exact {data: ...} shape. */
    if (!wrapped && dataOnly
        && response.data && typeof response.data === "object" && !Array.isArray(response.data)) value = response.data;
    if (!value || typeof value !== "object" || Array.isArray(value)) throw fail("invalid_response", false, isWrite);
    return value;
  }
  const DEFAULT_API_TIMEOUT_MS = 15000;
  const MAX_API_TIMEOUT_MS = 300000;
  const GET_CACHE_TTL_MS = 15000;
  const GET_CACHE_MAX_ENTRIES = 128;
  const inFlightGets = new Map();
  const getResponseCache = new Map();
  let getMutationEpoch = 0;
  const stableQueryKey = value => {
    if (value == null) return "";
    if (typeof value !== "object") return String(value);
    if (Array.isArray(value)) return "[" + value.map(stableQueryKey).join(",") + "]";
    const keys = Object.keys(value).filter(k => value[k] !== undefined).sort();
    return "{" + keys.map(k => JSON.stringify(k) + ":" + stableQueryKey(value[k])).join(",") + "}";
  };
  const cloneGetValue = value => {
    if (value == null || typeof value !== "object") return value;
    try {
      if (typeof structuredClone === "function") return structuredClone(value);
    } catch (_) {}
    try { return JSON.parse(JSON.stringify(value)); } catch (_) { return value; }
  };
  function invalidateGetCache(prefix = "") {
    getMutationEpoch += 1;
    if (!prefix) {
      getResponseCache.clear();
      inFlightGets.clear();
      return;
    }
    for (const key of [...getResponseCache.keys()]) {
      if (key.includes(prefix)) getResponseCache.delete(key);
    }
    for (const key of [...inFlightGets.keys()]) {
      if (key.includes(prefix)) inFlightGets.delete(key);
    }
  }
  function emitConfigChanged(detail = {}) {
    const payload = detail && typeof detail === "object" ? { ...detail } : {};
    invalidateGetCache();
    try { window.CompanionWorkbench?.invalidateCache?.(payload.group || ""); } catch (_) {}
    if (typeof window !== "undefined" && typeof window.dispatchEvent === "function") {
      const makeEvent = name => (typeof window.CustomEvent === "function"
        ? new window.CustomEvent(name, { detail: payload })
        : Object.assign(new Event(name), { detail: payload }));
      try { window.dispatchEvent(makeEvent("companion:config-changed")); } catch (_) {}
      const isVoice = payload.voice === true
        || payload.domain === "voice"
        || (Array.isArray(payload.changedFields) && payload.changedFields.some(f => String(f || "").startsWith("voice_")));
      if (isVoice) {
        try { window.dispatchEvent(makeEvent("companion:voice-config-changed")); } catch (_) {}
      }
    }
  }
  function dedupGet(cacheKey, fetcher, {ttlMs = GET_CACHE_TTL_MS, bypassCache = false, dedupOnly = false} = {}) {
    if (bypassCache) {
      return Promise.resolve().then ? (() => {
        try { return Promise.resolve(fetcher()); } catch (syncError) { return Promise.reject(syncError); }
      })() : Promise.resolve(fetcher());
    }
    if (!dedupOnly && ttlMs > 0) {
      const cached = getResponseCache.get(cacheKey);
      if (cached) {
        if (Date.now() - cached.at <= ttlMs) {
          return Promise.resolve(cloneGetValue(cached.value));
        }
        getResponseCache.delete(cacheKey);
      }
    }
    if (inFlightGets.has(cacheKey)) {
      return inFlightGets.get(cacheKey).then(cloneGetValue);
    }
    const epochAtStart = getMutationEpoch;
    let rawPromise;
    try {
      rawPromise = Promise.resolve(fetcher());
    } catch (syncError) {
      return Promise.reject(syncError);
    }
    const shared = rawPromise.then(value => {
      if (inFlightGets.get(cacheKey) === shared) inFlightGets.delete(cacheKey);
      if (ttlMs > 0 && epochAtStart === getMutationEpoch) {
        if (getResponseCache.size >= GET_CACHE_MAX_ENTRIES) {
          const oldestKey = getResponseCache.keys().next().value;
          if (oldestKey !== undefined) getResponseCache.delete(oldestKey);
        }
        getResponseCache.set(cacheKey, {at: Date.now(), value: cloneGetValue(value)});
      }
      return value;
    }, error => {
      if (inFlightGets.get(cacheKey) === shared) inFlightGets.delete(cacheKey);
      throw error;
    });
    inFlightGets.set(cacheKey, shared);
    return shared.then(cloneGetValue);
  }
  const requestTimeout = options => Number.isInteger(options?.timeoutMs)
    && options.timeoutMs >= 1000
    ? Math.min(options.timeoutMs, MAX_API_TIMEOUT_MS) : DEFAULT_API_TIMEOUT_MS;
  const diagnosticEndpoint = value => String(value || "").split("?", 1)[0]
    .replace(/(^|\/)targets\/[^/]+/g, "$1targets/:target")
    .replace(/(^|\/)roles\/[^/]+/g, "$1roles/:role");
  async function bounded(promise, timeoutMs = DEFAULT_API_TIMEOUT_MS) {
    let timer;
    try { return await Promise.race([promise, new Promise((_,reject) => {timer = setTimeout(() => reject(fail("bridge_timeout")),timeoutMs);})]); }
    finally { clearTimeout(timer); }
  }
  async function validateBridgeIdentity(activeBridge) {
    const context = await bounded(activeBridge.ready());
    if (context?.pluginName !== HOST) throw fail("dashboard_identity_required");
  }
  async function apiRaw(method, path, body, options) {
    const timeoutMs = requestTimeout(options), startedAt = Date.now();
    const isWrite = String(method || "GET").toUpperCase() !== "GET";
    try {
      const activeBridge = bridge || await bridgeFor();
      if (!bridgeReady) await validateBridgeIdentity(activeBridge);
      return unwrap(await bounded(method === "GET" ? activeBridge.apiGet(path,body) : activeBridge.apiPost(path,body), timeoutMs), isWrite);
    }
    catch(error) {
      if (error?.code === "bridge_timeout") {
        console.warn("[CompanionV2] Dashboard request timed out", {
          method, endpoint: diagnosticEndpoint(path), elapsed_ms: Date.now() - startedAt, timeout_ms: timeoutMs,
        });
      }
      /* 老版页面桥会把机器码放在 Error.message 或 Error.code 上，未必经过
         unwrap()。先把已知码送回同一张表，避免 setup-guide 直接显示英文串。
         机器码本身是一份服务端回执：除连接层/宿主内部错误外，都按 confirmed
         交给调用方；否则一次明确回绝会被当成「结果未知」反复核对。 */
      const code = (typeof error?.code === "string" && error.code)
        ? error.code : responseCode(error?.message);
      if (code) {
        const confirmed = error.confirmed === true || !isUncertainCode(code);
        const details = error?.details && typeof error.details === "object" ? error.details : undefined;
        if (errors[code]) {
          const err = fail(code, confirmed, isWrite);
          if (details) err.details = details;
          throw err;
        }
        if (confirmed) {
          const err = fail(code, true, isWrite);
          if (details) err.details = details;
          throw err;
        }
        const err = fail(code, false, isWrite);
        if (details) err.details = details;
        throw err;
      }
      if (/initialized|explicit V2 profile/i.test(error.message)) throw fail("staging_not_initialized", true, isWrite);
      if (/Dashboard|sign in/i.test(error.message)) throw fail("dashboard_identity_required", true, isWrite);
      throw fail("invalid_response", false, isWrite);
    }
  }
  function api(method, path, body, options) {
    const verb = String(method || "GET").toUpperCase();
    if (verb !== "GET") {
      invalidateGetCache();
      return apiRaw(verb, path, body, options).finally(() => { invalidateGetCache(); });
    }
    const bypassCache = options?.bypassCache === true || options?.cache === false
      || (body && typeof body === "object" && (body.refresh === "1" || body.refresh === "true" || body.refresh === 1 || body.refresh === true));
    const ttlMs = typeof options?.ttlMs === "number" ? options.ttlMs : (bypassCache ? 0 : GET_CACHE_TTL_MS);
    const cacheKey = `${scopeKey()}|GET|${path}|${stableQueryKey(body)}`;
    return dedupGet(cacheKey, () => apiRaw("GET", path, body, options), {ttlMs, bypassCache});
  }
  /* 桥的 endpoint 是**插件相对**路径：不带前导斜杠，也**不带插件目录名**。
   *
   * 目录给的是绝对地址 `/astrbot_plugin_private_companion/host/status`，
   * 交给桥之前要切掉 `PREFIX`，送出的才是 `host/status`。宿主拿插件名与
   * endpoint 拼成真实路由，所以带上目录名等于拼两次，直接 404：
   *   /astrbot_plugin_private_companion/astrbot_plugin_private_companion/host/status
   *
   * 这里曾经写成「只去掉前导斜杠、保留目录名」，注释还断言「两种宿主都成立」——
   * 那是没验证过的猜测。反证有三处：
   *   - tools/check_host_management_page.cjs:29 跑的是**真实 SDK**，
   *     它断言 endpoint 不以 "/" 开头（"bridge endpoints remain plugin-relative"），
   *     并按裸名分发（host/status、staging/probe…）；
   *   - tools/check_product_page.cjs 的合成 SDK 按 `'/'+HOST+'/'+relative`
   *     把相对名还原成绝对地址，RPC 同样只认裸名；
   *   - docs/CORE_HOST_MANAGEMENT_PAGE_20260924.md：「所有请求使用插件相对路径」。
   * 用户看到的「未找到该路由」+「Plugin bridge endpoint is invalid.」就是这两次拼接。
   *
   * 各工作区页（memory / state / perception-native / reply / models）用的都是
   * 切掉目录名的写法，这里跟上，全站只有一种口径。 */
  function relative(path) {
    if (typeof path !== "string" || !path.startsWith(PREFIX)) throw fail("invalid_response");
    const value = path.slice(PREFIX.length);
    if (!value || /[?#%\\:]/.test(value) || value.split("/").some(part => !part || part === "." || part === "..")) throw fail("invalid_response");
    return value;
  }

  /* 工作区空态要说得准：桥没到、目录没读、还没有窗口目标、有目标但没角色、
     有角色但没有模型路由——这五种情况的下一步完全不同，用一句「请选择已关联
     角色的私聊窗口」盖住，用户就会以为映射白做了（4.29 上就是这么报的）。 */
  function workspaceState() {
    if (!bridgeReady || !bridge) return {code:"bridge"};
    if (!catalog) return {code:"catalog"};
    const targets = catalog.targets || [];
    if (!targets.length) return {code:"targets"};
    const current = role();
    if (!current) return {code:"role", targets:targets.length};
    if (typeof current.model_api !== "string" || !current.model_api) {
      return {code:"model_api", targets:targets.length};
    }
    if (!catalog.operator_id) return {code:"operator", targets:targets.length};
    return {code:"ready", targets:targets.length};
  }
  const workspaceMessages = {
    bridge: "正在连接 AstrBot 管理界面…",
    catalog: "正在读取账号与会话…",
    targets: "还没有选定窗口目标：到「账号与会话」勾选要交给插件处理的窗口并保存目标。",
    role: "这个账号下还没有已映射的角色：到「账号与会话」保存角色映射。",
    model_api: "当前窗口没有模型路由：回到「账号与会话」重新保存角色映射后再读取。",
    operator: "Dashboard 身份还没就绪，请重新登录管理界面后再打开。",
  };
  function workspaceHint() {
    const state = workspaceState();
    return state.code === "ready" ? "" : (workspaceMessages[state.code] || "工作区暂时读不到，请重新读取。");
  }
  const workspaceDiagnosis = () => ({...workspaceState(), hint: workspaceHint(),
    targets: (catalog?.targets || []).length});
  function chooseDefault(preferencesResult) {
    const key = browserIdentity();
    selectionNotice = "";
    const identityChanged = key !== browserPreferenceIdentity;
    if (identityChanged) {
      unsavedBrowserPreferences.clear();
      loadedBrowserPreferences.clear();
      browserPreferenceIdentity = key;
      browserPreferenceValues = {selection:null, room_card_position:null, room_card_collapsed:null};
      browserPreferenceNotice = "";
    }
    if (preferencesResult?.status === "fulfilled") {
      restoreBrowserPreferences(preferencesResult.value?.preferences);
      if (!unsavedBrowserPreferences.size) browserPreferenceNotice = "";
    } else if (loadedBrowserPreferences.size < 2)
      browserPreferenceNotice = "暂时未能读取浏览器 Cookie 中的角色和卡片位置，请检查连接后重新读取。";
    const preferred = browserPreferenceValues.selection || {target_id:null, role_id:null, bot_id:null};
    const choices = roleChoices();
    const matched = choices.find(item => item.role.role_id === preferred.role_id
      && item.target.bot_id === preferred.bot_id);
    const choice = matched || choices[0];
    const context = matched && catalog.targets.find(item => item.target_id === preferred.target_id
      && item.bot_id === choice.target.bot_id && item.roles.some(roleItem => roleItem.role_id === choice.role.role_id));
    selected = {target_id:context?.target_id ?? null, role_id:choice?.role.role_id ?? null,
      bot_id:choice?.target.bot_id ?? null};
    if (preferred.role_id && !matched) selectionNotice = "上次选择的角色或账号已不可用，已选择当前可用角色；窗口未选择。";
    else if (preferred.target_id && !context) selectionNotice = "上次选择的窗口已不可用，当前角色保持不变；请重新选择窗口。";
    notifyScope();
    // A failed read must not overwrite the previous Cookie with a default role.
    if (!loadedBrowserPreferences.has("selection")) return Promise.resolve(false);
    const nextSelection = selected.bot_id && selected.role_id ? {...selected} : null;
    if (!unsavedBrowserPreferences.size
        && browserPreferenceMatches(browserPreferenceValues, "selection", nextSelection)) {
      return Promise.resolve(true);
    }
    return persistSelection();
  }
  let summaryRequest = 0;
  const SUMMARY_CACHE_MS = 45000;
  const SUMMARY_CACHE_KEY = "companion-product-summary.v2";
  const summaryCache = new Map();
  function summaryCacheKey() {
    return JSON.stringify([catalog?.installation_id, catalog?.operator_id,
      selected.bot_id, selected.target_id, selected.role_id]);
  }
  function readSummaryCache(key) {
    const memory = summaryCache.get(key);
    if (memory && Date.now() - memory.at <= SUMMARY_CACHE_MS) return memory;
    try {
      const all = JSON.parse(readWebStorage("session", SUMMARY_CACHE_KEY) || "{}");
      const value = all?.[key];
      if (value && Date.now() - Number(value.at || 0) <= SUMMARY_CACHE_MS) {
        summaryCache.set(key, value);
        return value;
      }
    } catch {}
    return null;
  }
  function writeSummaryCache(key, value) {
    summaryCache.set(key, value);
    try {
      const all = JSON.parse(readWebStorage("session", SUMMARY_CACHE_KEY) || "{}");
      all[key] = value;
      const entries = Object.entries(all).filter(([, item]) => item && Date.now() - Number(item.at || 0) <= SUMMARY_CACHE_MS).slice(-8);
      writeWebStorage("session", SUMMARY_CACHE_KEY, JSON.stringify(Object.fromEntries(entries)));
    } catch {}
  }
  function paintCachedSummary(cached) {
    data = {...(cached.data || {})};
    failures = {...(cached.failures || {})};
    failureCodes = {...(cached.failureCodes || {})};
    changed({kind:"state-refresh"});
  }
  async function loadSummary(ticket, {force=false} = {}) {
    const loadingToken = ++summaryLoadingToken;
    summaryLoading = true;
    try {
      const key = summaryCacheKey();
      const cached = force ? null : readSummaryCache(key);
      if (cached) {
        paintCachedSummary(cached);
        setTimeout(() => {
          if (ticket !== generation) return;
          loadSummary(ticket, {force:true}).then(ok => { if (ok && ticket === generation) changed({kind:"state-refresh"}); }).catch(() => {});
        }, 0);
        return true;
      }
      const request = ++summaryRequest;
      const current = role();
      const names = ["life","state","growth"].filter(name => current?.[name+"_api"]);
      if (target()?.scope_kind === "private") {
        names.push(...["memory","relationships"].filter(name => current?.[name+"_api"]));
      }
      const results = await Promise.allSettled(names.map(name => api("GET",relative(current[name+"_api"]),["memory","relationships","growth"].includes(name)?{limit:3}:undefined,{bypassCache:force})));
      if (ticket !== generation || request !== summaryRequest) return false;
      const fresh = {}, rejected = {}, rejectedCodes = {};
      results.forEach((result,index) => {
        if(result.status === "fulfilled") fresh[names[index]] = result.value;
        else {
          const code = result.reason?.code || "";
          rejected[names[index]] = errors[code] || "暂不可读取";
          rejectedCodes[names[index]] = code;
        }
      });
      data = fresh; failures = rejected; failureCodes = rejectedCodes;
      if (Object.keys(fresh).length) {
        writeSummaryCache(key, {at: Date.now(), data: fresh, failures: rejected, failureCodes: rejectedCodes});
      }
      return true;
    } finally {
      if (ticket === generation && loadingToken === summaryLoadingToken) {
        summaryLoading = false;
        changed({kind:"state-refresh"});
      }
    }
  }
  async function refreshSummary() {
    if(!bridgeReady||!catalog||!role())return false;
    const ticket=generation;
    const refreshed=await loadSummary(ticket,{force:true});
    if(!refreshed||ticket!==generation)return false;
    void refreshProactiveVitality({quiet:false});
    changed({kind:"state-refresh"});
    return true;
  }
  async function connect(callback) {
    if (callback) changed = callback;
    const ticket = ++generation;
    loading = true; summaryLoading = false; notice = "正在读取角色与会话…"; data = {}; failures = {}; failureCodes = {};
    catalog = manifest = null; growthPage = null; bridgeReady = false;
    changed();
    try {
      /* 先等桥出现，而不是直接判断 hosted() 然后放弃。
         宿主注入桥晚于脚本执行是正常时序，旧写法会因此判成「未连接」。 */
      bridge = await whenBridgeReady();
      if (ticket !== generation) return;
      await validateBridgeIdentity(bridge);
      if (ticket !== generation) return;
      bridgeReady = true;
      // The SDK writes its light/dark alias on every context update. Restore the
      // cottage's preference after that write, but when localStorage had no saved
      // theme (sandboxed iframe), wait briefly for display-preferences before
      // painting the fallback theme so dark users do not see a bright cold-boot flash.
      releaseAppearanceContext?.();
      let appearanceHydrated = hasLocalThemePreference || preferencesTouched > 0;
      const restoreAppearance = () => {
        applyAppearance();
        sendWorkspace({kind:"appearance",appearance:{...appearance}});
      };
      const handleAppearanceContext = ctx => {
        if (!appearanceHydrated && preferencesTouched === 0) {
          const root = typeof document !== "undefined" ? document.documentElement : null;
          const hostDark = ctx?.isDark === true || ctx?.theme === "dark" || root?.dataset?.theme === "dark";
          if (hostDark && root?.dataset) {
            root.dataset.theme = "night";
            syncThemeColorMeta("night");
          }
          return;
        }
        restoreAppearance();
      };
      releaseAppearanceContext = bridge.onContext?.(handleAppearanceContext) || null;
      const settle = promise => promise.then(value => ({status:"fulfilled",value}), reason => ({status:"rejected",reason}));
      const preferencesRevision = preferencesTouched, preferencesChangedBeforeLoad = preferencesRevision > 0;
      const preferencesTask = settle(api("GET","page/display-preferences",undefined,{bypassCache:true}));
      const browserPreferencesTask = settle(api("GET","page/browser-preferences",undefined,{bypassCache:true}));
      const manifestTask = settle(api("GET","integration/manifest",undefined,{bypassCache:true}));
      const extensionCardsTask = settle(api("GET","page/extension-cards",undefined,{bypassCache:true}));
      const directoryTask = settle(api("GET","page/targets",undefined,{bypassCache:true}));
      let appearanceFallbackTimer = null;
      if (appearanceHydrated) {
        restoreAppearance();
      } else {
        appearanceFallbackTimer = setTimeout(() => {
          appearanceFallbackTimer = null;
          if (appearanceHydrated || ticket !== generation || preferencesRevision !== preferencesTouched) return;
          appearanceHydrated = true;
          restoreAppearance();
        }, 250);
      }
      preferencesTask.then(result => {
        if (appearanceFallbackTimer) {
          clearTimeout(appearanceFallbackTimer);
          appearanceFallbackTimer = null;
        }
        if (ticket !== generation || preferencesRevision !== preferencesTouched) return;
        const wasHydrated = appearanceHydrated;
        appearanceHydrated = true;
        if (result.status !== "fulfilled") {
          if (!wasHydrated) restoreAppearance();
          return;
        }
        if (preferencesChangedBeforeLoad) { scheduleDisplayPreferencesSave(); return; }
        const saved = result.value?.preferences;
        if (saved) applyDisplayPreferences(saved);
        else {
          if (!wasHydrated) restoreAppearance();
          if (!preferencesAreDefault()) scheduleDisplayPreferencesSave();
        }
      });
      const [directoryResult, browserPreferencesResult] = await Promise.all([directoryTask, browserPreferencesTask]);
      if (ticket !== generation) return;
      let summaryTask = null;
      if (directoryResult.status === "fulfilled") {
        const directory = directoryResult.value;
        if (!Array.isArray(directory.targets) || !directory.installation_id || directory.targets.some(t => !Array.isArray(t.roles))) throw fail("invalid_response");
        catalog = directory; await chooseDefault(browserPreferencesResult); notice = "";
        if (ticket !== generation) return;
        summaryLoading = true;
        loading = false; changed();
        summaryTask = loadSummary(ticket);
      } else notice = errors[directoryResult.reason?.code] || "暂时无法读取授权对象。请在账号与会话中检查连接。";
      const manifestResult = await manifestTask;
      if (ticket !== generation) return;
      manifest = manifestResult.status === "fulfilled" ? manifestResult.value : null;
      if (manifest) changed({kind:"integration-refresh"});
      const cardsResult = await extensionCardsTask;
      if (ticket !== generation) return;
      extensionCards = cardsResult.status === "fulfilled" && Array.isArray(cardsResult.value?.cards)
        ? cardsResult.value.cards : [];
      if (extensionCards.length) changed({kind:"extension-cards-refresh"});
      if (primaryWorldProvider()) void refreshWorldGlobe();
      if (summaryTask) await summaryTask;
      if (ticket === generation) void refreshProactiveVitality({quiet:false});
      if (!manifest && !notice) notice = "核心工作区已连接，插件能力目录暂不可读取。";
    } catch(error) {if(ticket === generation) {notice = errors[error.code] || "连接失败，请刷新核对。";catalog = manifest = null;data = {};failures = {};failureCodes = {};}}
    finally {if(ticket === generation) {loading = false; changed();}}
  }
  async function refreshDirectoryAfterMapping() {
    if (!bridgeReady || !bridge) return;
    const ticket = ++generation;
    summaryLoading = false;
    invalidateGetCache();
    const results = await Promise.allSettled([api("GET", "page/targets", undefined, {bypassCache:true}), api("GET", "integration/manifest", undefined, {bypassCache:true}),
      api("GET", "page/browser-preferences", undefined, {bypassCache:true})]);
    if (ticket !== generation) return;
    if (results[0].status !== "fulfilled") throw results[0].reason;
    const directory = results[0].value;
    if (!Array.isArray(directory.targets) || !directory.installation_id
        || directory.targets.some(item => !Array.isArray(item.roles))) throw fail("invalid_response");
    catalog = directory;
    if (results[1].status === "fulfilled") manifest = results[1].value;
    await chooseDefault(results[2]);
    if (ticket !== generation) return;
    growthPage = null; growthCursor = null;
    rebindWorkspaceContexts();
    summaryLoading = true;
    loading = false; changed();
    await loadSummary(ticket);
    if (ticket !== generation) return;
    void refreshProactiveVitality({quiet:false});
    loading = false;
    notice = results[1].status === "fulfilled" ? "" : "角色映射已更新，能力目录暂未读到。";
    renderScope();
    sendWorkspace({kind:"host-mappings-refreshed", selection:{...selected}});
    changed({kind:"host-mappings", selection:{...selected}});
  }

  /* 工作区挂载时记下的角色接口，可能因为重载插件、保存映射或切换账号而过期：
   页面还拿着旧路径，目录里已经换成新的，或者这个角色根本没有这一项了。
   请求时按「当下的目录」重新解析一次，能从根上避免拿旧上下文去拼地址。 */
  function workspaceApi(kind) {
    const currentRole = role();
    if (kind === "designer") return "/" + HOST + "/persona-designer";
    if (kind === "identity") return typeof catalog?.acquaintance_api === "string" ? catalog.acquaintance_api : "";
    if (kind === "relationships") return target()?.scope_kind === "group"
      ? windowRole()?.group_memory_api || "" : windowRole()?.relationships_api || "";
    return currentRole?.[kind + "_api"] || "";
  }

  /* 只在「确实没有接口」时重读一次目录，并做单飞 + 冷却：
   一次挂载里可能同时有几个请求撞上同一个过期上下文，不能各拉一遍目录。 */
  let roleDirectoryHeal = null, roleDirectoryHealedAt = 0;
  function healRoleDirectory() {
    if (roleDirectoryHeal) return roleDirectoryHeal;
    if (Date.now() - roleDirectoryHealedAt < 5000) return Promise.resolve(false);
    roleDirectoryHeal = refreshDirectoryAfterMapping()
      .then(() => { roleDirectoryHealedAt = Date.now(); return true; })
      .catch(error => {
        console.warn("[CompanionV2] 工作区角色目录重读失败", {code:error?.code || "unknown"});
        return false;
      })
      .finally(() => { roleDirectoryHeal = null; });
    return roleDirectoryHeal;
  }
  async function manageExtension(capabilityId, action, expectedRevision, operationKey) {
    const item = manifest?.extensions?.find(extension => extension.capability_id === capabilityId);
    if (!item || item.extension_id !== bundledExtensions[capabilityId]
        || !["assemble","update","pause","resume","uninstall"].includes(action)
        || !Number.isInteger(expectedRevision) || expectedRevision < 0
        || typeof operationKey !== "string" || !operationKey) throw fail("integration_lifecycle_request_invalid");
    const result = await api("POST", "integration/lifecycle", {
      extension_id: item.extension_id, action, expected_revision: expectedRevision, operation_key: operationKey,
      // 装配后由服务端补一次角色启用；装配按钮开在当前角色的小屋里，所以把
      // 当前选中的角色和目标一起送过去，避免多角色安装时猜默认角色。
      ...(selected.role_id && roleTarget()
        ? {role_id:selected.role_id, target_id:roleTarget().target_id} : {}),
    });
    await refreshIntegrations();
    return result;
  }
  async function refreshExtensionCards() {
    try {
      const result = await api("GET", "page/extension-cards");
      extensionCards = Array.isArray(result?.cards) ? result.cards : [];
    } catch (_) {
      extensionCards = [];
    }
    changed({kind:"extension-cards-refresh"});
    if (primaryWorldProvider()) void refreshWorldGlobe();
    else if (worldGlobe?.connected) { worldGlobe = null; changed({kind:"world-globe-refresh"}); }
    return extensionCards.map(item => ({...item}));
  }
  async function refreshWorldGlobe({quiet = false} = {}) {
    if (!bridgeReady || !bridge) return worldGlobe;
    const gen = generation;
    const req = ++worldGlobeTicket;
    const roleId = selected?.role_id || role()?.role_id || "";
    const targetId = selected?.target_id || target()?.target_id || "";
    const botId = selected?.bot_id || target()?.bot_id || "";
    const scopeKind = target()?.scope_kind === "group" ? "group" : "private";
    const params = {scope: scopeKind};
    if (typeof roleId === "string" && roleId.trim()) params.role_id = roleId.trim().slice(0, 160);
    if (scopeKind === "private") {
      if (typeof targetId === "string" && targetId.trim()) params.target_id = targetId.trim().slice(0, 160);
      if (typeof botId === "string" && botId.trim()) params.bot_id = botId.trim().slice(0, 160);
    }
    try {
      const result = await api("GET", "page/world-globe", params);
      if (gen !== generation || req !== worldGlobeTicket) return worldGlobe;
      worldGlobe = result && typeof result === "object" ? result : null;
    } catch (_) {
      if (gen !== generation || req !== worldGlobeTicket) return worldGlobe;
      worldGlobe = null;
    }
    if (!quiet) changed({kind:"world-globe-refresh"});
    return worldGlobe;
  }
  async function refreshProactiveVitality({quiet = false, force = false} = {}) {
    if (!bridgeReady || !bridge) return proactiveVitality;
    if (data.state?.proactive_vitality && typeof data.state.proactive_vitality === "object" && !force) {
      proactiveVitality = data.state.proactive_vitality;
      if (!quiet) changed({kind:"vitality-refresh"});
      return proactiveVitality;
    }
    const gen = generation;
    const req = ++vitalityTicket;
    const roleId = selected?.role_id || role()?.role_id || "";
    const targetId = selected?.target_id || target()?.target_id || "";
    const botId = selected?.bot_id || target()?.bot_id || "";
    const scopeKind = target()?.scope_kind === "group" ? "group" : "private";
    const params = {scope: scopeKind};
    if (typeof roleId === "string" && roleId.trim()) params.role_id = roleId.trim().slice(0, 160);
    if (scopeKind === "private") {
      if (typeof targetId === "string" && targetId.trim()) params.target_id = targetId.trim().slice(0, 160);
      if (typeof botId === "string" && botId.trim()) params.bot_id = botId.trim().slice(0, 160);
    }
    proactiveVitalityLoading = true;
    if (!quiet) changed({kind:"vitality-refresh"});
    let settled = false;
    try {
      const result = await api("GET", "page/proactive-vitality", params, {bypassCache: Boolean(force)});
      if (gen !== generation || req !== vitalityTicket) return proactiveVitality;
      proactiveVitality = result && typeof result === "object" ? result : null;
      settled = true;
    } catch (_) {
      if (gen !== generation || req !== vitalityTicket) return proactiveVitality;
      proactiveVitality = {available: false, has_samples: false};
      settled = true;
    } finally {
      if (gen === generation && req === vitalityTicket) proactiveVitalityLoading = false;
    }
    if (settled && !quiet) changed({kind:"vitality-refresh"});
    return proactiveVitality;
  }
  async function refreshIntegrations() {
    manifest = await api("GET", "integration/manifest", undefined, {bypassCache:true});
    changed({kind:"integration-refresh"});
    if (primaryWorldProvider()) void refreshWorldGlobe();
    return manifest;
  }
  function acquaintanceDirectory() {
    if (typeof catalog?.acquaintance_api !== "string") return Promise.reject(fail("invalid_response"));
    return api("GET", relative(catalog.acquaintance_api));
  }
  async function applySelection(next, quiet=false) {
    const intent = ++selectionIntent, before = generation;
    if (selected.target_id === next.target_id && selected.role_id === next.role_id
        && selected.bot_id === next.bot_id) return true;
    if (await selectionGuard() !== true || intent !== selectionIntent || before !== generation) {
      renderScope();
      return false;
    }
    const ticket = ++generation;
    selected = next; selectionNotice = "";
    invalidateGetCache();
    const preferencesSave = persistSelection();
    data = {}; failures = {}; failureCodes = {}; growthPage = null; growthCursor = null;
    worldGlobeTicket += 1;
    vitalityTicket += 1;
    proactiveVitality = null;
    proactiveVitalityLoading = false;
    rebindWorkspaceContexts();
    summaryLoading = true;
    loading = false;
    notifyScope();
    if (!quiet) changed();
    await Promise.all([loadSummary(ticket), preferencesSave]);
    if (ticket === generation && primaryWorldProvider()) void refreshWorldGlobe();
    if (ticket === generation) void refreshProactiveVitality({quiet:false});
    if(ticket === generation) {if(!quiet) changed(); else renderScope();}
    return ticket === generation;
  }
  function choose(targetId, roleId, quiet=false) {
    const next = catalog?.targets.find(item => item.target_id === targetId);
    if (!next?.roles.some(item => item.role_id === roleId)) return Promise.resolve(false);
    return applySelection({target_id:targetId, role_id:roleId, bot_id:next.bot_id}, quiet);
  }
  function clearWindow(quiet=false) {
    return applySelection({...selected, target_id:null}, quiet);
  }
  function chooseRole(roleId, quiet=false, botId=selected.bot_id) {
    const candidates = roleChoices().filter(item => item.role.role_id === roleId);
    const choice = candidates.find(item => item.target.bot_id === botId)
      || (candidates.length === 1 ? candidates[0] : null);
    if (!choice || (arguments.length >= 3 && choice.target.bot_id !== botId)) return Promise.resolve(false);
    const current = target();
    const context = current?.bot_id === choice.target.bot_id && current.roles.some(item => item.role_id === roleId)
      ? current : null;
    return applySelection({target_id:context?.target_id ?? null, role_id:roleId,
      bot_id:choice.target.bot_id}, quiet);
  }
  function chooseRoleKey(key, quiet=false) {
    const choice = roleChoices().find(item => roleChoiceKey(item) === key);
    return choice ? chooseRole(choice.role.role_id, quiet, choice.target.bot_id) : Promise.resolve(false);
  }
  function setSelectionGuard(guard) { selectionGuard = typeof guard === "function" ? guard : () => true; }
  /* 连接状态。这里**不再有 preview 分支**——「设计预览」曾经是个永久状态，
     一旦进去就无限显示「连接 AstrBot 后显示真实角色」，而桥往往只是还没注入。
     现在只有四种真实状态，且都带可执行的下一步。 */
  function connection() {
    return {state:loading?"checking":catalog?"connected":manifest?"ready":"unavailable",
      label:loading?"小屋 · 正在读取":catalog?"小屋 · 管理接口可用":manifest?"小屋 · 待初始化":"小屋 · 连接待检查",
      detail:selectionNotice || browserPreferenceNotice || notice || `已读取 ${catalog?.targets.length||0} 个管理对象 · ${(manifest?.summary?.connected_count)||0} 项拓展状态已读取`};
  }
  function identity() { return {installation_id: catalog?.installation_id || null, operator_id: catalog?.operator_id || null}; }
  /* Show selectors only when the loaded directory has a real choice to make. */
  function scoped() {
    return hosted() && Boolean(catalog && roleChoices().length > 1);
  }
  function scopeVisible() {
    return scoped() || hosted() && !catalog && Boolean(loading || notice);
  }
  const USER_SUBJECT_PREFIX = /^[a-z0-9][a-z0-9._-]*-user:/i;
  const INTERNAL_ID_PREFIX = /^(?:role[-_:]|staging[-_:]|dashboard:|internal[-_:])/i;
  const nativeId = value => /^\d+$/.test(String(value || "")) ? String(value) : "";
  const PLATFORM_LABELS = {
    qq: "QQ · OneBot",
    default: "QQ · OneBot",
    aiocqhttp: "QQ · OneBot",
    onebot: "QQ · OneBot",
    qq_official: "QQ 官方机器人",
    qq_official_webhook: "QQ 官方机器人（Webhook）",
    lark: "飞书机器人",
    telegram: "Telegram",
    douyin: "抖音",
    discord: "Discord",
    vocechat: "VoceChat",
    slack: "Slack",
    kook: "KOOK",
    dingtalk: "钉钉",
    line: "LINE",
    satori: "Satori",
    mattermost: "Mattermost",
    misskey: "Misskey",
    webchat: "WebChat",
    wecom: "企业微信",
    wecom_ai_bot: "企业微信 AI 机器人",
    weixin_oc: "微信开放平台",
    weixin_official_account: "微信公众号",
    wechat_native: "微信（原生）",
    webridge: "微信 (webridge)",
    weixin_personal_bshd: "微信（个人号）",
  };
  const maskReadableId = value => {
    const text = String(value || "").trim();
    if (!text || USER_SUBJECT_PREFIX.test(text) || INTERNAL_ID_PREFIX.test(text)
        || /^[a-f0-9]{24,}$/i.test(text)) return "";
    if (/^\d+$/.test(text) || text.length <= 12) return text;
    const prefixMatch = text.match(/^([A-Za-z][A-Za-z0-9]{1,10}[_-])/);
    if (prefixMatch && text.length - prefixMatch[1].length > 5) {
      return `${prefixMatch[1]}…${text.slice(-4)}`;
    }
    return `${text.slice(0, 4)}…${text.slice(-4)}`;
  };
  const UNSUPPORTED_PLATFORM_PLACEHOLDER = /^(?:unknown|none|null|undefined|invalid|unsupported|n\/a)$/i;
  const platformLabel = item => {
    const rawName = String(item?.platform_name || "").trim();
    const rawId = String(item?.platform_id || "").trim();
    const direct = PLATFORM_LABELS[rawName] || PLATFORM_LABELS[rawName.toLowerCase()]
      || PLATFORM_LABELS[rawId] || PLATFORM_LABELS[rawId.toLowerCase()];
    if (direct) return direct;
    const lowerId = rawId.toLowerCase();
    if (lowerId.startsWith("webridge")) return "微信 (webridge)";
    if (lowerId.startsWith("wechat_native")) return "微信（原生）";
    if (lowerId.startsWith("weixin_oc")) return "微信开放平台";
    if (rawName && !UNSUPPORTED_PLATFORM_PLACEHOLDER.test(rawName)
        && !INTERNAL_ID_PREFIX.test(rawName) && !USER_SUBJECT_PREFIX.test(rawName)
        && !/^[a-f0-9]{24,}$/i.test(rawName)) {
      return rawName;
    }
    return "当前平台";
  };
  const readablePeerId = (item, value) => {
    const numeric = nativeId(value);
    if (numeric) return numeric;
    const text = String(value || "").trim();
    if (!text || USER_SUBJECT_PREFIX.test(text) || INTERNAL_ID_PREFIX.test(text)
        || /^[a-f0-9]{24,}$/i.test(text)) return "";
    if (platformLabel(item) === "WebChat") return text;
    return maskReadableId(text);
  };
  function targetLabel(item) {
    const isGroup = item.scope_kind === "group" || Boolean(item.group_id);
    const rawId = isGroup ? item.group_id : item.participant_id;
    if (rawId === "*") {
      return isGroup ? "全部群聊（通配路由）" : "全部私聊（通配路由）";
    }
    const kind = isGroup ? "群聊" : "私聊";
    const id = readablePeerId(item, rawId);
    const displayName = String(item.display_name || "").trim();
    const suffix = id && id !== displayName ? `（${id}）` : "";
    return `${kind} ${displayName ? displayName + suffix : id || "当前对象"}`;
  }
  const subjectLabel = item => item?.display_name || readablePeerId(item, item?.group_id || item?.participant_id) || "当前聊天对象";
  const accountLabel = item => {
    const platform = platformLabel(item);
    const rawId = String(item?.account_id || "").trim();
    const id = platform === "WebChat" || platform === "Telegram"
      ? rawId
      : platform.startsWith("QQ ·")
        ? nativeId(rawId)
        : platform !== "当前平台"
          ? (nativeId(rawId) || maskReadableId(rawId))
          : nativeId(rawId);
    if (item?.account_name) return item.account_name + (id && !(platform === "WebChat" && id.toLowerCase() === "webchat") ? `（${id}）` : "");
    if (!id) return "当前账号";
    if (platform === "WebChat") return id.toLowerCase() === "webchat" ? "WebChat（内置）" : `WebChat ${id}`;
    if (platform.startsWith("QQ")) return `QQ ${id}`;
    const prefix = platform === "当前平台" ? "账号" : platform;
    return `${prefix} ${id}`;
  };
  function readableLabel(value, fallback) {
    const text = typeof value === "string" ? value.trim() : "";
    return !text || INTERNAL_ID_PREFIX.test(text) || USER_SUBJECT_PREFIX.test(text)
      || /^[a-f0-9]{24,}$/i.test(text) ? fallback : text;
  }
  function roleLabel(item = role(), index = null) {
    if (!item) return "当前角色";
    const personas = Array.isArray(item.persona_ids) ? item.persona_ids.filter(Boolean).map(name => name === "[%None]" ? "默认人格" : name) : [];
    return item.role_name || personas.join("、") || readableLabel(item.role_id, Number.isInteger(index) ? `角色 ${index + 1}` : "当前角色");
  }
  function scopeLabel() {
    const owner = roleTarget();
    return owner ? roleLabel() : "尚未选择角色";
  }
  function actorLabel(id) {
    if (!id) return "";
    if (id === catalog?.operator_id) return catalog.operator_name || "当前管理员";
    const actorRole = target()?.roles.find(item => item.role_id === id);
    if (actorRole) return roleLabel(actorRole);
    const current = target();
    const participantId = current?.participant_id;
    if (participantId && USER_SUBJECT_PREFIX.test(id) && id.slice(id.indexOf(":") + 1) === String(participantId)) {
      return current.display_name || readablePeerId(current, participantId) || "当前聊天对象";
    }
    return id.startsWith("dashboard:") ? "其他管理员" : USER_SUBJECT_PREFIX.test(id) ? "授权用户" : "其他操作者";
  }
  function executorLabel(plan) {
    return plan.executor_is_current ? "当前私聊窗口" : "同一角色的其他私聊窗口";
  }
  function hydrateLucide(root = document) {
    if (!root || typeof window === "undefined" || typeof window.lucide?.createIcons !== "function") return;
    const pending = root.querySelectorAll?.("i[data-lucide], span[data-lucide]");
    if (pending && !pending.length) return;
    try {
      const hasRendered = Boolean(root.querySelectorAll?.("svg[data-lucide]")?.length);
      if (hasRendered && pending?.length) {
        window.lucide.createIcons({
          root: { querySelectorAll: sel => (sel === "[data-lucide]" ? pending : []) },
          attrs: { "aria-hidden": "true" },
        });
      } else {
        window.lucide.createIcons({ root, attrs: { "aria-hidden": "true" } });
      }
    } catch (_) {}
  }
  function renderScope(fallbackRole = "陪伴") {
    notifyScope();
    const root = document.getElementById("stageRole"); if(!root) return;
    const choices = roleChoices();
    const currentLabel = role() ? roleLabel() : fallbackRole;
    if (catalog && role() && choices.length > 1) {
      root.innerHTML = `<label class="stage-role-picker"><span class="stage-role-title"><i data-lucide="house" aria-hidden="true"></i><span>${e(currentLabel)}的小屋</span></span><i class="stage-role-caret" data-lucide="chevron-down" aria-hidden="true"></i><select id="product-role" aria-label="切换人格或角色" ${loading?"disabled":""}>${choices.map(item=>`<option value="${e(roleChoiceKey(item))}" ${item.role.role_id===selected.role_id&&item.target.bot_id===selected.bot_id?"selected":""}>${e(roleLabel(item.role)+" · "+accountLabel(item.target))}</option>`).join("")}</select></label>`;
      const roleSelect = root.querySelector("#product-role");
      if (roleSelect && typeof window.CompanionEntityPicker?.enhanceSelect === "function") {
        window.CompanionEntityPicker.enhanceSelect(roleSelect, {
          mode: "label-wrapper",
          title: "切换小屋角色",
          subtitle: "选择要在陪伴小屋中查看和配置的角色",
          searchPlaceholder: "搜索角色或账号名称…",
          parseOption(opt, base) {
            const parts = base.title.split(" · ");
            return {
              title: parts[0] || base.title,
              subtitle: parts.length > 1 ? parts.slice(1).join(" · ") : "",
              icon: "house",
            };
          },
        });
      }
      hydrateLucide(root);
      return;
    }
    root.innerHTML = `<h2 class="stage-role-title"><i data-lucide="house" aria-hidden="true"></i><span>${e(currentLabel)}的小屋</span></h2>`;
    hydrateLucide(root);
  }
  const empty = text => `<div class="product-empty">${e(text)}</div>`;
  function unavailable(name) {return loading?"正在读取…":failures[name] || (!catalog?notice:!role()?.[name+"_api"]?"当前角色尚未提供这个工作区":"尚无记录");}
  const when = value => value && Number.isFinite(Date.parse(value)) ? new Date(value).toLocaleString("zh-CN", {month:"numeric",day:"numeric",hour:"2-digit",minute:"2-digit"}) : "未安排";
  /* 首页概览行。
   *
   * 这里原先是 `card(title, action, content)`——一张带圆角、阴影与边框的
   * overview-card。首页右栏三张、生活观察三张，六张同款卡在屏上重量一样，
   * 层级只能靠嵌套表示；而同一时期管理页已经改成「分隔线 + 单行」的清单。
   * 同一个插件两种读法，用户在管理页学会的扫视方式到首页就不成立。
   *
   * 现在只产出**行**，不再产出卡。分区标题由 app.js 给，行本身只有
   * 一个标签、一句说明、一个右侧动作——与管理页的 .console-row 同形状。
   * 说明限宽交给 home.css 的 .home-row-main small（max-width:62ch），
   * 所以这里不重复限宽。 */
  const row = (label, note, action) =>
    `<div class="home-row"><span class="home-row-main"><strong>${label}</strong>${note?`<small>${note}</small>`:""}</span>${action||""}</div>`;
  const rows = items => `<div class="home-rows">${items.join("")}</div>`;
  /* 动作按钮沿用旧的 data-* 契约（data-life / data-go / data-home-section），
     事件委托在 app.js，不因为换了外壳而失效。 */
  const link = (text, attrs) => `<button class="button small" ${attrs}>${text}</button>`;
  function stateCard() {
    return window.CompanionHomeSidebar.renderState({state:data.state,life:data.life,loading,unavailable,
      unavailableCode:name=>failureCodes[name]||""});
  }
  function stateAge() {
    return window.CompanionHomeSidebar.stateAge?.({state:data.state,life:data.life,now:Date.now()}) || "";
  }
  let schedulePlanPending = false;
  let schedulePlanScope = "";
  let schedulePlanFeedback = "";
  let schedulePlanPollTimer = null;
  let schedulePlanFeedbackTimer = null;
  let schedulePlanPollAttempts = 0;
  function clearSchedulePlanTimers() {
    clearTimeout(schedulePlanPollTimer); schedulePlanPollTimer = null;
    clearTimeout(schedulePlanFeedbackTimer); schedulePlanFeedbackTimer = null;
    schedulePlanPollAttempts = 0;
  }
  function schedulePlanStatus() {
    const active = schedulePlanScope && schedulePlanScope === scopeKey();
    return {
      busy: Boolean(active && schedulePlanPending),
      feedback: active ? schedulePlanFeedback : "",
    };
  }
  function schedulePlanFollowupPoll(ticket, scope) {
    clearTimeout(schedulePlanPollTimer);
    if (schedulePlanPollAttempts >= 10) return;
    schedulePlanPollAttempts += 1;
    schedulePlanPollTimer = setTimeout(async () => {
      schedulePlanPollTimer = null;
      if (ticket !== generation || scopeKey() !== scope) return;
      if (typeof document !== "undefined" && document.hidden) {
        schedulePlanFollowupPoll(ticket, scope);
        return;
      }
      await loadSummary(ticket, {force:true});
      if (ticket !== generation || scopeKey() !== scope) return;
      if (data.state?.planning?.running) {
        schedulePlanFollowupPoll(ticket, scope);
      } else {
        schedulePlanFeedback = "";
        changed({kind:"state-refresh"});
      }
    }, 3000);
    schedulePlanPollTimer?.unref?.();
  }
  async function regenerateSchedule({mode = "daily", refresh = true} = {}) {
    const currentRole = role();
    if (!bridgeReady || !catalog || !currentRole?.state_api) {
      return {ok:false, message:"当前角色尚未绑定日程工作区，请先核对账号与人格映射。"};
    }
    const scope = scopeKey();
    if (schedulePlanPending && schedulePlanScope === scope) {
      return {ok:false, busy:true, message:"正在重新规划日程…"};
    }
    const ticket = generation;
    clearSchedulePlanTimers();
    schedulePlanPending = true;
    schedulePlanScope = scope;
    schedulePlanFeedback = "正在重新规划…";
    changed({kind:"state-refresh"});
    const opKey = typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID() : `plan-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
    try {
      const result = await api("POST", relative(currentRole.state_api) + "/command", {
        action: "calendar.plan",
        mode,
        refresh: Boolean(refresh),
        operation_key: opKey,
      });
      if (ticket !== generation || scopeKey() !== scope) return {ok:false, stale:true};
      await loadSummary(ticket, {force:true});
      if (ticket !== generation || scopeKey() !== scope) return {ok:false, stale:true};
      const stillRunning = Boolean(data.state?.planning?.running || result?.running || result?.queued || result?.state === "queued");
      schedulePlanFeedback = stillRunning ? "已提交重新规划，生成完成后将自动刷新…" : "日程已重新生成。";
      if (stillRunning) {
        schedulePlanFollowupPoll(ticket, scope);
      } else {
        schedulePlanFeedbackTimer = setTimeout(() => {
          schedulePlanFeedbackTimer = null;
          if (ticket === generation && schedulePlanScope === scope && !schedulePlanPending) {
            schedulePlanFeedback = "";
            changed({kind:"state-refresh"});
          }
        }, 4500);
        schedulePlanFeedbackTimer?.unref?.();
      }
      return {ok:true, result, message:schedulePlanFeedback};
    } catch (error) {
      if (ticket !== generation || scopeKey() !== scope) return {ok:false, stale:true};
      const code = error?.code || "";
      const message = (code === "state_command_invalid" || code === "not_found")
        ? "当前后端暂未开放一键重生成，可在私聊发送「重新生成日程」。"
        : (errors[code] || "未能发起重新规划，请稍后重试或发送「重新生成日程」。");
      schedulePlanFeedback = message;
      return {ok:false, code, message};
    } finally {
      if (schedulePlanScope === scope) schedulePlanPending = false;
      if (ticket === generation) changed({kind:"state-refresh"});
    }
  }
  function vitalityCard() {
    if (typeof window.CompanionHomeSidebar?.renderVitality !== "function") return "";
    return window.CompanionHomeSidebar.renderVitality({
      state: data.state,
      life: data.life,
      vitality: proactiveVitality,
      loading: loading || summaryLoading,
      refreshing: proactiveVitalityLoading,
    });
  }
  function scheduleCard() {
    const planState = schedulePlanStatus();
    return window.CompanionHomeSidebar.renderSchedule({state:data.state,life:data.life,loading,unavailable,
      unavailableCode:name=>failureCodes[name]||"",
      planningRegenerating:planState.busy,
      planningFeedback:planState.feedback});
  }
  function capabilityCard() {
    const summary = manifest?.summary;
    if(!summary) return rows([row("拓展能力", e(unavailable("capability")),
      link("能力目录", 'data-home-section="furniture"'))]);
    const ready = Number.isInteger(summary.extension_ready_count) ? summary.extension_ready_count : 0;
    const unassembled = Number.isInteger(summary.unassembled_extension_count) ? summary.unassembled_extension_count : 0;
    return rows([
      row("原生拓展运行中", "六项内置能力由 V2 本体装配和管理。",
        `<span class="home-row-value"><b>${ready}</b><small>项</small></span>`),
      row("待装配", "数据会保留，装配后即可继续使用。",
        `<span class="home-row-value"><b>${unassembled}</b><small>项</small></span>`),
      row("能力目录", "", link("打开", 'data-home-section="furniture"')),
    ]);
  }
  function growthCard() {
    const items = data.growth?.items||[];
    if(!items.length) return rows([row("目标与成长", e(unavailable("growth")),
      link("查看成长", 'data-go="manage" data-manage="learning"'))]);
    return rows([
      ...items.map(item => row(e(item.title||"来源暂不可用"),
        e(item.progress_note||item.description||""),
        `<span class="home-row-value"><small>${e(states[item.state]||"状态待核对")}</small></span>`)),
      row("全部记录", "", link("查看成长", 'data-go="manage" data-manage="learning"')),
    ]);
  }
  function memoryCard() {
    const items = data.memory?.items||[];
    return rows([
      ...(items.length
        ? items.slice(0,3).map(item => row(e(item.representation||item.predicate||"已保存事实"), ""))
        : [row("最近的事实", e(unavailable("memory")))]),
      row("本插件事实与经历", "", link("查看", 'data-go="memories"')),
      row("人物与关系", "", link("查看", 'data-go="people"')),
    ]);
  }
  /* 工作区容器。
   *
   * 这里的 iframe 是**空壳**：内容由 mountWorkspace() 用 srcdoc 填。
   * 所以只要 mountWorkspace() 不会执行（桥没接上），它就是一块有尺寸、
   * 没内容的方框——900px 高、带边框、里面一片空白。用户看到的正是这个。
   *
   * 过去的写法对 host 这一支没有任何前置判断（其余三个会看 role()[name+"_api"]），
   * 于是「没有宿主」直接呈现成「一块空框」。空框不表达任何东西：它不说明
   * 发生了什么，也不给下一步。所以这里改成——内容填不进去时，就不要 iframe，
   * 换成一个说得清的块。
   */
  /* 工作区容器。
   *
   * 这里的 iframe 是**空壳**：内容由 mountWorkspace() 用 srcdoc 填。
   * 所以只要 mountWorkspace() 不会执行（桥没接上），它就是一块有尺寸、
   * 没内容的方框——900px 高、带边框、里面一片空白。用户看到的正是这个。
   *
   * 过去的写法对 host 这一支没有任何前置判断（其余三个会看 role()[name+"_api"]），
   * 于是「没有宿主」直接呈现成「一块空框」。空框不表达任何东西：它不说明
   * 发生了什么，也不给下一步。
   *
   * 账号与会话负责初始化目录，因此只依赖已验证的宿主桥。
   * 其余工作区先检查目录，再检查当前对象对应的入口。
   */
  function workspace(name, tab="") {
    if(!["host","life","relationships","identity","persona","designer"].includes(name)) return "";
    const title = name === "identity"
      ? ({network:"关系网",people:"用户",groups:"群聊"}[tab] || "关系管理")
      : name === "designer"
        ? ({create:"创建人格",optimize:"拟人优化"}[tab] || "人格处理")
        : {host:"账号与会话",life:"日记与生活",relationships:"人物与关系",persona:"规范人格"}[name];
    const available = ["host","designer"].includes(name) ? bridgeReady : !loading && !!catalog;
    if(!available) {
      /* 不用 I()：那是 app.js 里的顶层 const，product-page.js 是独立 IIFE，
         访问不到。这一块也不需要图标——一句状态加两个出口就够了。 */
      return `<section class="product-workspace-blank">
        <div><strong>${title}</strong><p>${loading?"正在读取角色与会话…":"角色与会话目录暂未读到，这个功能页暂时无法加载。"}</p></div>
        <div class="product-workspace-blank-actions"><button class="button small" type="button" data-workspace-retry>重新读取</button><button class="button small" type="button" data-go="manage" data-manage="host">账号与会话</button></div>
      </section>`;
    }
    if(name==="identity" && !catalog.acquaintance_api) return empty("关系网入口尚未加载，请重新读取角色与会话。");
    if (name === "relationships" && !target()) return empty("窗口未选择，请先选择要查看关系资料的群聊或私聊窗口。");
    const endpoint = workspaceApi(name);
    if(!["host","identity","designer"].includes(name) && !endpoint) return empty(unavailable(name));
    return `<section class="product-workspace" data-workspace="${name}" data-workspace-tab="${e(tab)}" data-load-state="loading" aria-busy="true"><div class="product-workspace-loading" role="status" aria-live="polite"><span class="product-workspace-spinner" aria-hidden="true"></span><span data-workspace-status>正在打开${e(title)}…</span><button class="button small" type="button" data-workspace-load-retry hidden>重试</button></div><iframe title="${title}工作区" class="product-workspace-frame" sandbox="allow-scripts allow-forms"></iframe></section>`;
  }
  /* 工作区仍由唯一公开页面承载，页内路由保留原有宿主桥上下文。 */
  function workspaceAddress(name, tab="") {
    return {host:"#manage",life:"#life/diary"+(["reading","sleep","receipts"].includes(tab)?"/"+tab:""),
      relationships:"#manage/identity-feelings",identity:"#manage/identity",persona:"#manage/governance/questionnaire",designer:"#manage/governance/questionnaire"}[name]||"";
  }
  let activeReadingSource = null;
  function openReadingSource(owner, context, viewToken, titles) {
    const dialog = document.getElementById("readingSourceDialog");
    if (typeof dialog?.showModal !== "function") return Promise.resolve(null);
    if (activeReadingSource) return Promise.resolve(false);

    const form = dialog.querySelector("form");
    const title = form.elements.namedItem("title");
    const text = form.elements.namedItem("text");
    const cancel = form.querySelector("[data-reading-source-cancel]");
    const submit = form.querySelector("[type=submit]");
    const status = form.querySelector("[role=alert]");
    const listeners = new AbortController();
    const eventOptions = {signal: listeners.signal};
    const operations = context.lifetime.readingSourceOperations ??= new Map();
    const shelf = form.querySelector(".reading-source-shelf");
    const search = form.querySelector("[data-reading-search]");
    const list = form.querySelector("[data-reading-titles]");
    if (shelf && search && list && Array.isArray(titles) && titles.length) {
      shelf.hidden = false;
      const filter = () => {
        const query = search.value.trim().toLowerCase();
        const matches = titles.filter(name => typeof name === "string" && name.toLowerCase().includes(query));
        list.replaceChildren();
        for (const name of matches.length ? matches : ["没有匹配的书名"]) {
          const row = document.createElement("li");
          row.textContent = name;
          list.append(row);
        }
        list.scrollTop = 0;
      };
      search.addEventListener("input", filter, eventOptions);
      search.addEventListener("keydown", event => { if (event.key === "Enter") event.preventDefault(); }, eventOptions);
      filter();
    }
    let saving = false;

    return new Promise(resolve => {
      function setSaving(value) {
        saving = value;
        form.setAttribute("aria-busy", String(value));
        title.readOnly = text.readOnly = cancel.disabled = submit.disabled = value;
        submit.textContent = value ? "正在收存…" : "收存原文";
      }
      function finish(saved) {
        if (activeReadingSource?.finish !== finish) return;
        activeReadingSource = null;
        listeners.abort();
        if (dialog.open) dialog.close();
        form.reset();
        if (shelf) shelf.hidden = true;
        list?.replaceChildren();
        status.hidden = true;
        setSaving(false);
        resolve(saved);
      }
      function showError(message) {
        status.textContent = message;
        status.hidden = false;
      }
      activeReadingSource = {owner, key: context.key, finish};
      cancel.addEventListener("click", () => { if (!saving) finish(false); }, eventOptions);
      dialog.addEventListener("cancel", event => {
        event.preventDefault();
        if (!saving) finish(false);
      }, eventOptions);
      dialog.addEventListener("close", () => {
        if (!dialog.open) finish(false);
      }, eventOptions);
      form.addEventListener("submit", async event => {
        event.preventDefault();
        if (saving) return;
        const roleApi = workspaceApi("life");
        if (!roleApi || scopeKey() !== context.key || !owner.isConnected
            || workspaceFrames.get(owner)?.lifetime !== context.lifetime) {
          finish(false);
          return;
        }
        const body = {action: "add_text", view_token: viewToken, title: title.value, text: text.value};
        if (!body.title.trim() || !body.text.trim()) {
          showError("请填写标题和原文。");
          (!body.title.trim() ? title : text).focus();
          return;
        }
        const signature = JSON.stringify(body);
        if (!operations.has(signature)) operations.set(signature, crypto.randomUUID());
        body.operation_key = operations.get(signature);
        status.hidden = true;
        setSaving(true);
        try {
          await api("POST", relative(roleApi) + "/command", body);
          operations.delete(signature);
          finish(true);
        } catch (error) {
          if (activeReadingSource?.finish !== finish) return;
          setSaving(false);
          showError(error.code === "life_view_stale"
            ? "角色或权限已发生变化。请复制原文，刷新书架后重新打开。"
            : error.message || "收存未完成，请核对后重试。");
        }
      }, eventOptions);
      try { dialog.showModal(); } catch { finish(null); return; }
      try {
        if (window.top === window || document.hasFocus?.()) {
          title.focus({preventScroll: true});
        }
      } catch {}
    });
  }
  function unmountWorkspace() {
    activeReadingSource?.finish(false);
    for(const context of workspaceFrames.values())clearTimeout(context.loadTimer);
    for(const pending of workspaceDraftRequests.values()){
      const label = pending.context?.draft?.title || WORKSPACE_DRAFT_TITLES[pending.context?.kind] || "当前工作区";
      clearTimeout(pending.timer);pending.resolve({error:`「${label}」编辑页面已关闭，请重新读取后核对保存结果。`});
    }
    workspaceDraftRequests.clear();
    workspaceFrames.clear();
  }
  function setWorkspaceLoadState(owner, state, message) {
    const section=owner.parentElement;
    if(!section)return;
    section.dataset.loadState=state;
    section.setAttribute("aria-busy",String(state==="loading"));
    const status=section.querySelector("[data-workspace-status]");
    if(status&&message)status.textContent=message;
    const retry=section.querySelector("[data-workspace-load-retry]");
    if(retry)retry.hidden=state!=="error";
  }
  function requestWorkspaceBundle(name, source) {
    const script=document.createElement("script");
    script.src=source;
    script.async=true;
    return new Promise((resolve,reject)=>{
      const finish=(error, html)=>{
        clearTimeout(timer);
        script.onload=null;
        script.onerror=null;
        script.remove();
        if(error)reject(error);
        else resolve(html);
      };
      const fail=(code)=>{
        const error=new Error("workspace bundle request failed");
        error.workspaceCode=code;
        finish(error);
      };
      const timer=setTimeout(()=>fail("bundle_request_timeout"),8000);
      script.onload=()=>{
        const html=window.CompanionWorkspaceBundle?.[name];
        if(typeof html==="string")finish(null,html);
        else fail("bundle_missing");
      };
      script.onerror=()=>fail("bundle_request_failed");
      document.head.appendChild(script);
    });
  }
  function workspaceLoadMessage(error) {
    if(error?.workspaceCode==="entry_auth")
      return "工作区授权刷新需要有效的 AstrBot 登录状态。请重新登录控制台后重试；已有数据不受影响。";
    if(error?.workspaceCode==="entry_request")
      return "AstrBot 没能生成新的工作区资源授权。请刷新陪伴小屋后重试；若仍失败，请检查插件 API 日志。已有数据不受影响。";
    if(error?.workspaceCode==="entry_network")
      return "工作区授权刷新请求未完成。请检查 AstrBot 控制台连接并重试；已有数据不受影响。";
    if(error?.workspaceCode==="entry_invalid")
      return "AstrBot 未返回有效的工作区入口信息。请刷新插件页后重试；已有数据不受影响。";
    if(error?.workspaceCode==="bundle_missing_token")
      return "工作区资源地址缺少访问授权。请重新打开陪伴小屋后重试；已有数据不受影响。";
    if(error?.workspaceAfterRefresh)
      return "授权已刷新，但工作区资源仍无法读取。请刷新插件页后重试；若仍失败，请检查 AstrBot 插件资源加载日志。已有数据不受影响。";
    if(error?.workspaceCode==="bundle_request_timeout")
      return "工作区资源下载超时。请检查控制台连接后重试。";
    if(error?.workspaceCode==="bundle_missing")
      return "工作区资源已返回，但内容不完整。请刷新插件页；若仍失败，请重新构建并加载插件包。已有数据不受影响。";
    return "工作区资源无法读取，请刷新插件页后重试；已有数据不受影响。";
  }
  const cottageViewRoot = `/api/v1/plugins/${HOST}/views/${encodeURIComponent("陪伴小屋")}/_t/`;
  const cottagePageRoot = `/api/plugin/page/content/${HOST}/${encodeURIComponent("陪伴小屋")}/`;

  async function refreshPageAssetUrl(assetUrl) {
    const bridge=bridgeOf();
    if(!bridge?.apiGet) {
      const error=new Error("workspace page bridge unavailable");
      error.workspaceCode="entry_network";
      throw error;
    }
    let entry;
    try {
      entry=unwrap(await bounded(bridge.apiGet("page/workspace-entry",{}),8000));
    } catch(cause) {
      const code=cause?.code||cause?.message;
      const error=new Error("workspace entry request failed");
      error.workspaceCode=code==="dashboard_identity_required"?"entry_auth"
        :code==="Network Error"||code==="Failed to fetch"||code==="bridge_timeout"?"entry_network":"entry_request";
      throw error;
    }
    const contentPath=entry?.content_path;
    if(typeof contentPath!=="string") {
      const error=new Error("workspace entry configuration is invalid");
      error.workspaceCode="entry_invalid";
      throw error;
    }
    const entryUrl=new URL(contentPath,window.location.href);
    const token=entryUrl.searchParams.get("asset_token");
    const viewEntry=entryUrl.pathname===cottageViewRoot+encodeURIComponent(token)+"/";
    if(entryUrl.origin!==assetUrl.origin||!token||(!viewEntry&&entryUrl.pathname!==cottagePageRoot)) {
      const error=new Error("workspace entry configuration is invalid");
      error.workspaceCode="entry_invalid";
      throw error;
    }
    // 4.29+ resolves relative scripts and stylesheets under the view's path.
    // Refresh the base directory and keep the asset's own version query, including on upgrades.
    if(viewEntry) {
      let relativePath="";
      if(assetUrl.pathname.startsWith(cottageViewRoot)) {
        const afterRoot=assetUrl.pathname.slice(cottageViewRoot.length);
        const slash=afterRoot.indexOf("/");
        if(slash>0)relativePath=afterRoot.slice(slash+1);
      }
      if(!relativePath) {
        const relative=assetUrl.pathname.match(/\/(workspace-bundles|assets)\/[^/]+$/);
        if(relative)relativePath=relative[0].slice(1);
      }
      if(!relativePath||relativePath.startsWith("/")||relativePath.split("/").includes(".."))
        throw Object.assign(new Error("invalid page asset"),{workspaceCode:"entry_invalid"});
      assetUrl.pathname=entryUrl.pathname+relativePath;
      assetUrl.searchParams.delete("asset_token");
    } else {
      assetUrl.searchParams.set("asset_token",token);
    }
    return assetUrl.href;
  }
  async function loadPageAsset(source,load) {
    try { return await load(source); }
    catch(error) {
      const page=new URL(window.location.href);
      const asset=new URL(source,page);
      if(asset.origin!==page.origin||(!asset.pathname.startsWith(cottageViewRoot)&&!asset.searchParams.has("asset_token"))) {
        if(error.workspaceCode==="bundle_request_failed")error.workspaceCode="bundle_missing_token";
        throw error;
      }
      const refreshed=await refreshPageAssetUrl(asset);
      try { return await load(refreshed); }
      catch(retryError) {
        retryError.workspaceAfterRefresh=true;
        throw retryError;
      }
    }
  }
  function loadWorkspaceBundle(name) {
    const existing=window.CompanionWorkspaceBundle?.[name];
    if(typeof existing==="string")return Promise.resolve(existing);
    if(workspaceBundleLoads.has(name))return workspaceBundleLoads.get(name);
    const template=document.querySelector(`template[data-workspace-bundle="${name}"]`);
    const source=template?.content?.querySelector("script")?.src;
    if(!source)return Promise.reject(new Error("工作区资源地址未发布"));
    const pending=loadPageAsset(source,url=>requestWorkspaceBundle(name,url)).catch(error=>{
      workspaceBundleLoads.delete(name);
      throw error;
    });
    workspaceBundleLoads.set(name,pending);
    return pending;
  }
  function decorateWorkspaceSrcdoc(html) {
    if (typeof html !== "string" || !/<html\b/i.test(html)) return html;
    const attrs = [
      ["data-theme", appearance.theme],
      ["data-radius", appearance.radius],
      ["data-density", appearance.density],
      ["data-type-scale", appearance.typeScale],
      ["data-motion", appearance.motion],
    ].filter(([, value]) => typeof value === "string" && /^[a-z0-9_-]+$/i.test(value));
    if (!attrs.length) return html;
    return html.replace(/<html\b([^>]*)>/i, (_, existing) => {
      let next = existing || "";
      for (const [key, value] of attrs) {
        const pattern = new RegExp(`\\s${key}="[^"]*"`, "i");
        if (pattern.test(next)) next = next.replace(pattern, ` ${key}="${value}"`);
        else next += ` ${key}="${value}"`;
      }
      return `<html${next}>`;
    });
  }
  function measureWorkspaceViewport(owner) {
    if (!owner || !owner.isConnected || typeof owner.getBoundingClientRect !== "function") return null;
    const rect = owner.getBoundingClientRect();
    if (!rect || !Number.isFinite(rect.top)) return null;
    const viewportHeight = window.innerHeight || document.documentElement?.clientHeight || 0;
    if (!Number.isFinite(viewportHeight) || viewportHeight <= 0) return null;
    const scrollTop = Number.isFinite(window.scrollY) ? window.scrollY : (document.documentElement?.scrollTop || 0);
    const clampedVh = Math.round(viewportHeight);
    const iframeTop = Math.round(rect.top);
    const visibleTop = Math.max(0, -iframeTop);
    const visibleHeight = Math.max(180, Math.min(clampedVh, clampedVh - Math.max(0, iframeTop)));
    return {
      viewportHeight: clampedVh,
      iframeTop,
      scrollTop: Math.max(0, Math.round(scrollTop)),
      visibleTop,
      visibleHeight,
    };
  }
  function sendWorkspaceViewport(owner) {
    if (!owner || !owner.isConnected || !owner.contentWindow) return;
    const viewport = measureWorkspaceViewport(owner);
    if (!viewport) return;
    try {
      owner.contentWindow.postMessage({channel: "companion-workspace", kind: "viewport", ...viewport, viewport}, "*");
    } catch (_) {}
  }
  let workspaceViewportRaf = null;
  function scheduleWorkspaceViewportSync() {
    if (!workspaceFrames.size) return;
    if (workspaceViewportRaf !== null) return;
    const flush = () => {
      workspaceViewportRaf = null;
      for (const [owner, context] of workspaceFrames) {
        if (owner.isConnected && context?.ready) sendWorkspaceViewport(owner);
      }
    };
    if (typeof requestAnimationFrame === "function") {
      workspaceViewportRaf = requestAnimationFrame(flush);
    } else {
      flush();
    }
  }
  if (typeof window.addEventListener === "function") {
    window.addEventListener("scroll", scheduleWorkspaceViewportSync, {passive: true});
    window.addEventListener("resize", scheduleWorkspaceViewportSync, {passive: true});
  }
  function startWorkspace(owner, context) {
    const title={host:"账号与会话",life:"日记与生活",relationships:"人物与关系",identity:"关系管理",persona:"人格问卷",designer:"新的她"}[context.kind]||"工作区";
    setWorkspaceLoadState(owner,"loading",`正在打开${title}…`);
    clearTimeout(context.loadTimer);
    context.loadTimer=setTimeout(()=>{
      if(workspaceFrames.get(owner)===context&&owner.parentElement?.dataset.loadState==="loading")
        setWorkspaceLoadState(owner,"error","工作区打开时间较长，页面暂时没有响应，可以重试。");
    },20000);
    loadWorkspaceBundle(context.kind).then(html=>{
      if(workspaceFrames.get(owner)!==context||!owner.isConnected)return;
      owner.srcdoc=decorateWorkspaceSrcdoc(html);
    }).catch(error=>{
      if(workspaceFrames.get(owner)!==context||!owner.isConnected)return;
      clearTimeout(context.loadTimer);
      setWorkspaceLoadState(owner,"error",workspaceLoadMessage(error));
    });
  }
  function workspaceContext(owner) {
    const kind=owner.parentElement.dataset.workspace;
    const selectedTarget=target();
    return {key:scopeKey(),kind,tab:owner.parentElement.dataset.workspaceTab,
      scope_kind:selectedTarget?.scope_kind,
      accounts_api:catalog?.accounts_api,
      api:kind==="designer"?"/"+HOST+"/persona-designer":kind==="identity"?catalog?.acquaintance_api
        :workspaceApi(kind)};
  }
  let pendingWorkshopHandoff = null;
  function sendWorkspaceContext(owner, context) {
    let handoff = null;
    if (context.kind === "persona" && pendingWorkshopHandoff
        && Date.now() - pendingWorkshopHandoff.at < 30000) {
      handoff = {
        text: pendingWorkshopHandoff.text,
        personaId: pendingWorkshopHandoff.personaId,
        sourceLabel: pendingWorkshopHandoff.sourceLabel || "",
      };
      pendingWorkshopHandoff = null;
    }
    const viewport = measureWorkspaceViewport(owner);
    owner.contentWindow.postMessage({channel:"companion-workspace",kind:"context",
      context:{pluginName:HOST,pageName:context.kind,tab:context.tab,
        confirm:typeof window.CompanionConfirm==="function",
        readingSource:context.kind==="life"&&typeof document.getElementById("readingSourceDialog")?.showModal==="function",
        selection:{...selected},member_edit:context.member_edit||null,
        handoff,
        ...(viewport ? {viewport} : {}),
        display:{role_name:roleLabel(),account_name:accountLabel(roleTarget()||{}),subject_name:subjectLabel(target()),scope_kind:context.scope_kind,
          target_label:target()?targetLabel(target()):"窗口未选择"}}},"*");
  }
  function rebindWorkspaceContexts() {
    for (const [owner, previous] of workspaceFrames) {
      if (!owner.isConnected) {
        if (activeReadingSource?.owner === owner) activeReadingSource.finish(false);
        workspaceFrames.delete(owner);
        continue;
      }
      const context=workspaceContext(owner);
      if (activeReadingSource?.owner === owner && activeReadingSource.key !== context.key) {
        activeReadingSource.finish(false);
      }
      context.lifetime=previous.lifetime;
      const prevTab = previous.tab;
      // Account and person directories have installation scope. Keep their DOM
      // and in-flight reads while the selected role's routing context changes.
      if (["host","identity","designer"].includes(context.kind)) Object.assign(previous,context);
      else {
        clearTimeout(previous.loadTimer);
        workspaceFrames.set(owner,context);
      }
      const tabChanged = context.kind === "designer" && prevTab !== context.tab;
      if ((!["host","identity","designer"].includes(context.kind) && previous.key!==context.key) || tabChanged) {
        setWorkspaceLoadState(owner,"loading","正在切换当前对象…");
        if(window.CompanionWorkspaceBundle?.[context.kind])owner.srcdoc=decorateWorkspaceSrcdoc(window.CompanionWorkspaceBundle[context.kind]);
        else startWorkspace(owner,context);
      } else sendWorkspaceContext(owner,context);
    }
  }
  function mountWorkspace() {
    unmountWorkspace();
    if(!bridgeReady) return;
    for (const owner of document.querySelectorAll(".product-workspace-frame")) {
      const context=workspaceContext(owner);
      context.lifetime={};
      workspaceFrames.set(owner,context);
      if(window.CompanionWorkspaceBundle?.[context.kind])owner.srcdoc=decorateWorkspaceSrcdoc(window.CompanionWorkspaceBundle[context.kind]);
      else startWorkspace(owner,context);
    }
  }
  document.addEventListener("click",event=>{
    const button=event.target?.closest?.("[data-workspace-load-retry]");
    if(!button)return;
    const owner=button.closest("[data-workspace]")?.querySelector(".product-workspace-frame");
    const previous=owner&&workspaceFrames.get(owner);
    if(!owner||!previous)return;
    clearTimeout(previous.loadTimer);
    const context={...previous,lifetime:{}};
    workspaceFrames.set(owner,context);
    startWorkspace(owner,context);
  });
  function findWorkspaceScrollContainer(el) {
    for (let parent = el?.parentElement; parent; parent = parent.parentElement) {
      if (parent === document.body || parent === document.documentElement) break;
      const style = typeof getComputedStyle === "function" ? getComputedStyle(parent) : null;
      const overflowY = style?.overflowY || "";
      if ((overflowY === "auto" || overflowY === "scroll" || overflowY === "overlay")
          && (parent.scrollHeight || 0) > (parent.clientHeight || 0) + 2) {
        return parent;
      }
    }
    return null;
  }
  function scrollWorkspaceOffsetIntoView(owner, offsetTop, targetHeight, reduced) {
    if (!owner || !Number.isFinite(offsetTop)) return false;
    const frameRect = owner.getBoundingClientRect?.();
    if (!frameRect || !Number.isFinite(frameRect.top)) return false;
    const h = Number.isFinite(targetHeight) ? Math.max(0, targetHeight) : 0;
    const behavior = reduced ? "instant" : "smooth";
    const container = findWorkspaceScrollContainer(owner);
    if (container && typeof container.getBoundingClientRect === "function") {
      const containerRect = container.getBoundingClientRect();
      const desiredTop = Math.max(
        0,
        (container.scrollTop || 0) + (frameRect.top - containerRect.top) + offsetTop - Math.max(0, (containerRect.height - h) / 2),
      );
      if (typeof container.scrollTo === "function") container.scrollTo({top: desiredTop, behavior});
      else container.scrollTop = desiredTop;
      return true;
    }
    const viewportHeight = window.innerHeight || document.documentElement?.clientHeight || 800;
    const pageScrollY = Number.isFinite(window.scrollY) ? window.scrollY : (document.documentElement?.scrollTop || 0);
    const desiredY = Math.max(0, pageScrollY + frameRect.top + offsetTop - Math.max(0, (viewportHeight - h) / 2));
    if (typeof window.scrollTo === "function") {
      window.scrollTo({top: desiredY, behavior});
      return true;
    }
    return false;
  }
  window.addEventListener("message",async event=>{
    const message=event.data;
    if(message && typeof message==="object" && message.type==="companion:navigate-cottage"){
      const sameOrigin = !event.origin || event.origin==="null" || event.origin===window.location.origin;
      if(!sameOrigin) return;
      const cleanToken=(raw,maxLen)=>{
        const s=typeof raw==="string"?raw.trim().slice(0,maxLen):"";
        return /^[A-Za-z0-9._-]+$/.test(s)?s:"";
      };
      try{
        document.dispatchEvent(new CustomEvent("companion:cottage-return",{detail:{
          space_id:typeof message.space_id==="string"?message.space_id.slice(0,120):"",
          section:cleanToken(message.section,48),
          focus:cleanToken(message.focus,48),
          ext:cleanToken(message.ext||message.extension_id,128),
        }}));
      }catch(_){}
      try{
        const ackOrigin = event.origin && event.origin!=="null" ? event.origin : (window.location.origin!=="null" ? window.location.origin : "*");
        event.source?.postMessage?.({type:"companion:navigate-cottage-ack",channel:"companion-extension",ok:true},ackOrigin);
      }catch(_){}
      return;
    }
    if(message?.channel!=="companion-workspace")return;
    const owner=[...workspaceFrames.keys()].find(frame=>event.source===frame.contentWindow);
    if(!owner)return;
    const context=workspaceFrames.get(owner);
    const valid=()=>{if(!bridgeReady||workspaceFrames.get(owner)!==context||!owner.isConnected
      || (!["host","identity","designer"].includes(context.kind)&&scopeKey()!==context.key))throw fail("scope_changed");};
    const send=payload=>{if(workspaceFrames.get(owner)?.lifetime===context.lifetime&&owner.isConnected)
      owner.contentWindow.postMessage({channel:"companion-workspace",...payload},"*");};
    if(message.kind==="draft-state"){
      if(["identity","host"].includes(context.kind))context.draft=message.draft;
      return;
    }
    if(message.kind==="draft-action-result"){
      const pending=workspaceDraftRequests.get(message.requestId);
      if(pending?.owner!==owner || pending.context!==context)return;
      clearTimeout(pending.timer);workspaceDraftRequests.delete(message.requestId);pending.resolve(message.result);
      return;
    }
    if(message.kind==="ready"){
      clearTimeout(context.loadTimer);
      setWorkspaceLoadState(owner,"ready");
      context.ready=true;
      // Display labels never participate in identity checks or request routing.
      sendWorkspaceContext(owner,context);
      send({kind:"appearance",appearance:{...appearance}});
      sendWorkspaceViewport(owner);
      const queued=pendingWorkspaceFocus.get(context.kind);
      if(queued&&Date.now()-queued.at<15000){
        pendingWorkspaceFocus.delete(context.kind);
        setTimeout(()=>send({kind:"focus-selector",selector:queued.selector,highlight:queued.highlight!==false}),120);
      }
      return;
    }
    if(message.kind==="viewport-request"){sendWorkspaceViewport(owner);return;}
    if(message.kind==="resize"){
      if(Number.isFinite(message.height)&&message.height>0)owner.style.height=Math.max(420,Math.min(16000,Math.ceil(message.height)+16))+"px";
      sendWorkspaceViewport(owner);
      return;
    }
    if(message.kind==="focus-scroll"){
      const reduced=Boolean(
        message.reduced
        || document.body?.classList?.contains?.("reduce-motion")
        || ["low","off"].includes(document.documentElement?.dataset?.motion)
        || window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches
      );
      scrollWorkspaceOffsetIntoView(owner,Number(message.top),Number(message.height),reduced);
      return;
    }
    /* 工作区是 opaque origin 的 sandbox iframe，开不出能盖住插件视口的模态层；
       确认由宿主这一层代开，工作区只等结论。没有 CompanionConfirm 时回
       unavailable，工作区据此退回自己的内联确认框。 */
    if(message.kind==="confirm"){
      if(typeof window.CompanionConfirm!=="function"){
        send({kind:"confirm-result",requestId:message.requestId,confirmed:false,code:"host_confirm_unavailable"});
        return;
      }
      let confirmed=false,code=null;
      try{ confirmed=(await window.CompanionConfirm(message.request))===true; }
      catch(error){ code=error?.code||"host_confirm_failed"; }
      send({kind:"confirm-result",requestId:message.requestId,confirmed,code});
      return;
    }
    if (message.kind === "reading-source") {
      if (context.kind !== "life" || typeof message.requestId !== "string" || message.requestId.length > 80) return;
      let saved = false;
      try {
        valid();
        if (typeof message.viewToken === "string" && message.viewToken) {
          saved = await openReadingSource(owner, context, message.viewToken, message.titles);
        }
      } catch (error) {
        if (error?.code !== "scope_changed") console.warn("[CompanionV2] Reading source dialog could not open");
      }
      send({kind: "reading-source-result", requestId: message.requestId, saved});
      return;
    }
    if(message.kind==="designer-mode"){
      if(context.kind!=="designer"||!["create","optimize"].includes(message.mode))return;
      try{ valid(); }catch{ return; }
      context.tab=message.mode;
      owner.parentElement.dataset.workspaceTab=message.mode;
      owner.title=({create:"创建人格",optimize:"拟人优化"}[message.mode])+"工作区";
      document.dispatchEvent(new CustomEvent("companion:persona-mode-change",{detail:{mode:message.mode}}));
      return;
    }
    if(message.kind==="send-to-workshop"){
      if(context.kind!=="designer"||typeof message.text!=="string"||!message.text.trim())return;
      try{ valid(); }catch{ return; }
      pendingWorkshopHandoff={
        text:message.text,
        personaId:typeof message.personaId==="string"?message.personaId.slice(0,200):"",
        sourceLabel:typeof message.sourceLabel==="string"?message.sourceLabel.slice(0,40):"新的她",
        at:Date.now(),
      };
      document.dispatchEvent(new CustomEvent("companion:persona-handoff",{
        detail:{
          text:pendingWorkshopHandoff.text,
          personaId:pendingWorkshopHandoff.personaId,
          sourceLabel:pendingWorkshopHandoff.sourceLabel,
        },
      }));
      return;
    }
    if(message.kind==="host-mappings-updated"){
      if(context.kind!=="host")return;
      try { valid();await refreshDirectoryAfterMapping(); }
      catch(error) { send({kind:"host-mappings-refresh-failed",code:error?.code||"invalid_response"}); }
      return;
    }
    if(message.kind==="navigate"){
      try{ valid(); }catch{ return; }
      const target=message.target;
      if(target?.tab==="member-edit"){
        if(context.kind!=="identity")return;
        const choice=roleChoices().find(item=>item.target.bot_id===target.bot_id && item.role.role_id===target.role_id);
        if(!choice){send({kind:"navigate-failed",message:"该角色已不在角色目录中，请重新读取账号与会话。"});return;}
        if(await chooseRoleKey(roleChoiceKey(choice),true)===false)return;
        context.member_edit={subject_id:target.subject_id,platform:target.platform,bot_id:target.bot_id,
          account_id:target.account_id,role_id:target.role_id};
        sendWorkspaceContext(owner,context);
        context.member_edit=null;
        return;
      }
      if(["group-reply","group-memory"].includes(target?.tab)){
        const navigationFailure=text=>send({kind:"navigate-failed",tab:target.tab,message:text});
        const destination=catalog?.targets.find(item=>item.scope_kind==="group"
          &&item.platform_id===target.platform_id&&item.bot_id===target.bot_id
          &&item.account_id===target.account_id&&item.group_id===target.group_id);
        const role=destination?.roles.find(item=>item.role_id===target.role_id);
        const api=target.tab==="group-reply"?role?.reply_api:role?.group_memory_api;
        if(typeof api!=="string"){
          navigationFailure("这个群的人格或角色映射已经变化，请重新读取群聊目录后再试。");
          return;
        }
        try{
          if (await choose(destination.target_id,role.role_id,true) === false) return;
        }catch{
          navigationFailure("打开本群配置时未能切换角色，请重新读取群聊目录后重试。");
          return;
        }
        if(selected.target_id===destination.target_id&&selected.role_id===role.role_id
          &&typeof window.navigate==="function"){
          window.navigate("manage",target.tab==="group-reply"?"decision":"identity-feelings", "");
        }else{
          navigationFailure("未能进入该群的配置页，请重新读取群聊目录后重试。");
        }
        return;
      }
      const routes={
        host:{tab:"host"},
        setup:{tab:"setup"},
        models:{tab:"models"},
        perception:{tab:"perception",subtab:"screen",perceptionTab:"config-screen"},
        selfProfile:{tab:"governance",subtab:"profile"},
        "identity-access":{tab:"identity-access",anchor:"identity-nonwl-groups"},
      };
      const route=routes[target?.tab];
      if(!route) return;
      // Workspace actions are constrained to known cottage destinations. This
      // keeps an embedded member page from turning a display hint into an
      // arbitrary top-level navigation.
      if(typeof window.navigate==="function"){
        const nav=window.navigate("manage", route.tab, route.subtab || "");
        if(route.perceptionTab){
          Promise.resolve(nav).then(allowed=>{
            if(allowed!==false)requestAnimationFrame(()=>window.CompanionActivatePerceptionTab?.(route.perceptionTab,{focus:true,scroll:true}));
          });
        }else if(route.anchor || typeof target?.anchor==="string"){
          const anchorId=typeof target?.anchor==="string"&&target.anchor?target.anchor:route.anchor;
          Promise.resolve(nav).then(allowed=>{
            if(allowed!==false)requestAnimationFrame(()=>{
              const el=document.getElementById(anchorId);
              if(!el)return;
              const reduced=document.documentElement?.getAttribute("data-motion")==="off"
                || (typeof window.matchMedia==="function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
              el.scrollIntoView({behavior:reduced?"instant":"smooth",block:"start"});
              if(!el.hasAttribute("tabindex"))el.tabIndex=-1;
              el.focus({preventScroll:true});
            });
          });
        }
      }
      return;
    }
    if(message.kind==="open-search"){
      if(typeof window.CompanionOpenSearch==="function"){
        window.CompanionOpenSearch({toggle:Boolean(message.toggle),query:typeof message.query==="string"?message.query:""});
      }else{
        document.dispatchEvent(new CustomEvent("companion:open-search",{detail:{toggle:Boolean(message.toggle)}}));
      }
      return;
    }
    if(message.kind==="open-settings"){
      /* Only the identity directory may ask for its own settings dialog, and
         only for the fixed key this build renders. */
      if(context.kind!=="identity"||message.target!=="private-access")return;
      try{ valid(); }catch{ return; }
      window.CompanionIdentitySettings?.open?.(message.target);
      return;
    }
    if(message.kind!=="request"||typeof message.requestId!=="string"||message.requestId.length>80)return;
    const startedAt=Date.now();
    let method="",path="",timeoutMs=DEFAULT_API_TIMEOUT_MS;
    try {
      valid();
      method=message.method;path=message.path;
      if(!["GET","POST"].includes(method)||typeof path!=="string")throw fail("invalid_response");
      /* 角色接口按当下目录解析，而不是用挂载时那份快照：目录过期时这条路径
         能直接走通，不需要用户刷新。确实没有接口才重读一次目录；重读让选中
         角色变了就中止（工作区正在换角色重挂，旧请求不能再落到新角色上）。 */
      let roleApi="";
      if(!["host","designer"].includes(context.kind)){
        roleApi=workspaceApi(context.kind);
        /* 没有目录可读时（宿主还没连上）不去重读：那会把一次无效请求
           变成两次网络请求，页面自己会有连接失败的提示。 */
        if(!roleApi&&catalog){
          const selectionBefore=JSON.stringify(selected);
          await healRoleDirectory();
          if(JSON.stringify(selected)!==selectionBefore)throw fail("scope_changed");
          roleApi=workspaceApi(context.kind);
        }
        if(!roleApi)throw fail("workspace_api_missing");
      }
      let mapped;
      if(context.kind==="host") {
        const allowed=(method==="GET"&&path==="host/status")
          || (method==="POST"&&path==="host/start") || path==="accounts"
          || (method==="POST"&&path==="accounts/model-provider")
          || (method==="POST"&&["accounts/window-link","accounts/window-unlink"].includes(path))
          || (method==="GET"&&path==="acquaintance"&&typeof catalog?.acquaintance_api==="string")
          || (method==="GET"&&path==="config"&&message.body?.sections==="group_access");
        if(!allowed)throw fail("invalid_response");
        mapped=path==="acquaintance"?relative(catalog.acquaintance_api):path;
      } else if(context.kind==="designer") {
        const memory=window.CompanionPersonaDesignerMemory;
        if(!memory)throw fail("persona_designer_unavailable");
        const local=(method==="GET"&&["designer/client-state","designer/client-result","designer/local-draft"].includes(path))
          ||(method==="POST"&&["designer/client-state","designer/client-ack","designer/local-draft"].includes(path));
        if(local){
          const result=memory.handle(method,path,message.body);
          send({kind:"response",requestId:message.requestId,ok:true,data:result});return;
        }
        const allowed=(method==="GET"&&["designer/options","designer/persona","designer/drafts","designer/draft"].includes(path))
          ||(method==="POST"&&["designer/turn","designer/cancel","designer/drafts"].includes(path));
        if(!allowed)throw fail("invalid_response");
        mapped="persona-designer"+path.slice("designer".length);
      } else if(context.kind==="identity") {
        // Each embedded member feature must cross this outer bridge too.
        // Keep exact method/path pairs; never allow the entire route prefix.
        const allowed=(method==="GET"&&["acquaintance","acquaintance/authorization","acquaintance/settings","acquaintance/strangers",
          "acquaintance/account-links","acquaintance/account-links/history"].includes(path))
           ||(method==="POST"&&["acquaintance/authorization","acquaintance/settings","acquaintance/identity","acquaintance/admin-name","acquaintance/stranger-target",
             "acquaintance/stranger-remove","acquaintance/stranger-block","acquaintance/stranger-unblock",
             "acquaintance/account-links","acquaintance/account-links/unlink"].includes(path));
        if(!allowed)throw fail("invalid_response");
        mapped=relative(roleApi)+path.slice("acquaintance".length);
      } else if(context.kind==="relationships"&&context.scope_kind==="group") {
        const suffix=path.slice("group-memory".length);
        const allowed=(method==="GET"&&["", "/safety", "/operation"].includes(suffix))
          ||(method==="POST"&&["/detail", "/retract", "/safety/review"].includes(suffix));
        if(!path.startsWith("group-memory")||!allowed)throw fail("invalid_response");
        mapped=relative(roleApi)+suffix;
      } else {
        const name=context.kind;
        const personaModelCall=name==="persona"&&method==="POST"
          &&["persona/standardize","persona/tryouts","persona/style-rules","persona/cancel"].includes(path);
        if(!personaModelCall&&((path!==name&&path!==name+"/command")||(method==="GET")!==(path===name)))
          throw fail("invalid_response");
        mapped=relative(roleApi)+(personaModelCall?path.slice(name.length):path===name?"":"/command");
      }
      // Preserve original response envelopes and error reasons for each workspace.
      timeoutMs=requestTimeout({timeoutMs:message.timeoutMs});
      const execute=()=>bounded(method==="GET"?bridge.apiGet(mapped,message.body):bridge.apiPost(mapped,message.body),timeoutMs);
      const retained=context.kind==="designer"&&method==="POST"&&["designer/turn","designer/drafts"].includes(path);
      const id=path==="designer/turn"?message.body?.request_id:message.body?.id;
      if(retained&&(typeof id!=="string"||!/^[a-f0-9]{32}$/.test(id)))throw fail("invalid_response");
      const result=await (retained?window.CompanionPersonaDesignerMemory.run(
        (path==="designer/turn"?"turn:":"save:")+id,execute,
        path==="designer/turn"?()=>bridge.apiPost("persona-designer/cancel",{request_id:id}):undefined):execute());valid();
      send({kind:"response",requestId:message.requestId,ok:true,data:result});
    } catch(error){
      /* 宿主页面桥对 status=error 只抛出 `new Error(message)`，不带 `code`；
         后端偏偏把机器码放在 message 上。这里回填一次，否则工作区只能看到
         一串英文码，无法翻译成来源级原因。 */
      const messageCode=typeof error?.message==="string"&&CODE.test(error.message)?error.message.slice(0,80):"";
      const code=(typeof error?.code==="string"&&error.code?error.code.slice(0,80):"")||messageCode;
      const rawReason=[error?.reason,error?.message].find(value=>typeof value==="string"&&value.trim());
      const reason=rawReason?rawReason.replace(/[\u0000-\u001f\u007f]/g," ").slice(0,1200):"";
      const expectedCode=code&&(Object.hasOwn(errors,code)||/(?:_invalid|_required|_denied|_conflict|_changed|_not_found|_unavailable|_running|_forbidden|_expired|_not_initialized)$/.test(code));
      if(!error?.confirmed&&(code==="bridge_timeout"||!expectedCode))console.warn("[CompanionV2] Workspace request failed",{
        method,endpoint:diagnosticEndpoint(path),elapsed_ms:Date.now()-startedAt,
        timeout_ms:timeoutMs,code:code||"unknown",confirmed:false,
      });
      /* 一次失败只属于实际请求的那条来源路由，不能拿主页面当前选中的
         目标冒充；先从 endpoint 里的 target/role 反查标签，再退回当前选择。 */
      const routeTarget=/(?:^|\/)targets\/([^/]+)\/roles\/([^/]+)(?:\/|$)/.exec(path||"");
      const routeOwner=routeTarget?catalog?.targets?.find(item=>item.target_id===routeTarget[1]):null;
      const routeRole=routeOwner?.roles?.find(item=>item.role_id===routeTarget[2]);
      const sourceLabel=routeOwner?[targetLabel(routeOwner),routeRole?roleLabel(routeRole):""].filter(Boolean).join(" · ")
        :[target()?targetLabel(target()):"",role()?roleLabel(role()):""].filter(Boolean).join(" · ");
      send({kind:"response",requestId:message.requestId,ok:false,
        error:errors[code]||reason||"请求未完成，请刷新核对当前状态后重试。",
        code:code||undefined,reason:reason||undefined,sourceLabel:sourceLabel||undefined,
        confirmed:error?.confirmed===true});
    }
  });
  function extensionsMarkup(ids) {
    const extensions = manifest?.extensions?.filter(p=>!ids||ids.includes(p.capability_id))||[];
    if(!extensions.length) return empty(loading?"正在读取能力目录…":"尚未读取 V2 内置拓展目录。请刷新，或在账号与会话中检查连接。");
    return `<div class="capabilities-grid">${extensions.map(p=>`<article class="panel capability"><div class="capability-top"><div><h3>${e(p.label)}</h3><small>V2 本体内置 · ${e(p.version||"未读取")}</small></div><span class="pill ${p.integration_state==="connected"?"":"gray"}">${e(labels[p.integration_state]||"状态未知")}</span></div><p>${e(p.description)}</p><div class="capability-footer"><span>${e(p.reason)}</span><button class="button small" data-product-provider="${e(p.capability_id)}">查看入口</button></div></article>`).join("")}</div>`;
  }
  function providersMarkup(ids) {
    const providers = manifest?.providers?.filter(p=>!ids||ids.includes(p.capability_id))||[];
    if(!providers.length) return "";
    return `<div class="capabilities-grid">${providers.map(p=>`<article class="panel capability"><div class="capability-top"><div><h3>${e(p.label)}</h3><small>${e(p.version||"未安装")}</small></div><span class="pill ${p.integration_state==="connected"?"":"gray"}">${e(labels[p.integration_state]||"状态未知")}</span></div><p>${e(p.description)}</p><div class="capability-footer"><span>${e(p.reason)}</span><button class="button small" data-product-provider="${e(p.capability_id)}">查看入口</button></div></article>`).join("")}</div>`;
  }
  function capabilitiesMarkup() {
    const external = providersMarkup();
    return `<div class="settings-heading"><div><h2>能力目录</h2></div></div><div class="product-domain-grid">${(manifest?.core||[]).map(item=>`<article><strong>${e(item.label)}</strong><p>${e(item.description)}</p><span>已包含</span></article>`).join("")}</div><h3 class="product-section-title">V2 内置拓展</h3>${extensionsMarkup()}${external?`<h3 class="product-section-title">外部兼容状态</h3>${external}`:""}`;
  }
  function appendExtensionQueryParams(rawUrl, pairs) {
    if (!rawUrl || typeof rawUrl !== "string") return "";
    const entries = Object.entries(pairs || {}).filter(([, v]) => typeof v === "string" && v.trim());
    if (!entries.length) return rawUrl;
    try {
      const parsed = new URL(rawUrl, typeof window !== "undefined" ? window.location.href : "http://127.0.0.1/");
      if (parsed.hash && parsed.hash.startsWith("#/")) {
        const hashBody = parsed.hash.slice(1);
        const qIndex = hashBody.indexOf("?");
        const hashPath = qIndex >= 0 ? hashBody.slice(0, qIndex) : hashBody;
        const params = new URLSearchParams(qIndex >= 0 ? hashBody.slice(qIndex + 1) : "");
        for (const [key, value] of entries) params.set(key, value.trim());
        const qs = params.toString();
        const rebuiltHash = `#${hashPath}${qs ? `?${qs}` : ""}`;
        if (rawUrl.startsWith("/#/") || rawUrl.startsWith("#/")) {
          return `${rawUrl.startsWith("/#/") ? "/" : ""}${rebuiltHash}`;
        }
        parsed.hash = rebuiltHash;
        return parsed.href;
      }
      for (const [key, value] of entries) parsed.searchParams.set(key, value.trim());
      return parsed.href;
    } catch (_) {
      const params = new URLSearchParams();
      for (const [key, value] of entries) params.set(key, value.trim());
      const qs = params.toString();
      return qs ? `${rawUrl}${rawUrl.includes("?") ? "&" : "?"}${qs}` : rawUrl;
    }
  }
  function buildExtensionQuery(extraQuery = null, {supportsThemeSync = true} = {}) {
    const pairs = {};
    if (extraQuery && typeof extraQuery === "object") {
      for (const [key, value] of Object.entries(extraQuery)) {
        const cleanKey = String(key || "").trim();
        const cleanVal = String(value ?? "").replace(/[\u0000-\u001f\u007f]/g, "").trim();
        if (/^[A-Za-z][A-Za-z0-9_-]{0,31}$/.test(cleanKey) && /^[A-Za-z0-9_.-]{1,48}$/.test(cleanVal)) {
          pairs[cleanKey] = cleanVal;
        }
      }
    }
    if (supportsThemeSync) {
      const theme = typeof appearance?.theme === "string" && dimensions.theme.values.includes(appearance.theme)
        ? appearance.theme
        : dimensions.theme.fallback;
      const rawRole = selected?.role_id || (typeof role === "function" ? role()?.role_id : "") || "";
      const cleanRole = typeof rawRole === "string" ? rawRole.replace(/[\u0000-\u001f\u007f]/g, "").trim().slice(0, 120) : "";
      pairs.theme = theme;
      if (cleanRole) pairs.role_id = cleanRole;
    }
    return pairs;
  }
  function decorateExtensionRoute(rawRoute, {supportsThemeSync = true, extraQuery = null} = {}) {
    const clean = typeof rawRoute === "string" ? rawRoute.trim() : "";
    if (!clean) return "";
    const pairs = buildExtensionQuery(extraQuery, {supportsThemeSync});
    return Object.keys(pairs).length ? appendExtensionQueryParams(clean, pairs) : clean;
  }
  function worldProviders() {
    const byId = new Map();
    const manifestWorlds = Array.isArray(manifest?.world_providers) ? manifest.world_providers : [];
    for (const item of manifestWorlds) {
      if (!item || typeof item !== "object" || item.active === false) continue;
      const key = String(item.provider_id || item.id || item.plugin_id || "").trim();
      if (!key) continue;
      byId.set(key, {...item, id: key, provider_id: key});
    }
    for (const card of extensionCards) {
      if (!card || typeof card !== "object") continue;
      const furn = card.furniture && typeof card.furniture === "object" ? card.furniture : null;
      const isGlobe = Boolean(furn && (furn.kind === "world_globe" || furn.model === "globe"));
      if (!isGlobe) continue;
      const key = String(card.id || card.plugin_id || "").trim();
      if (!key) continue;
      const existing = byId.get(key) || {};
      byId.set(key, {
        ...existing,
        id: key,
        provider_id: key,
        plugin_id: card.plugin_id || existing.plugin_id || "",
        display_name: card.title || existing.display_name || "世界地球仪",
        title: card.title || existing.display_name || "世界地球仪",
        subtitle: card.subtitle || existing.subtitle || "",
        route: card.route || existing.route || "",
        icon: card.icon || existing.icon || "globe",
        supports_theme_sync: furn.supports_theme_sync ?? card.supports_theme_sync ?? existing.supports_theme_sync ?? true,
        action_label: furn.action_label || existing.action_label || "",
        furniture: {...(existing.furniture || {}), ...furn},
        active: true,
      });
    }
    return [...byId.values()];
  }
  function primaryWorldProvider() {
    const list = worldProviders();
    return list.length ? list[0] : null;
  }
  function providerAddress(id, preferredPage="") {
    if (bundledExtensions[id]) return "";
    const item=manifest?.providers?.find(p=>p.capability_id===id);
    if(!item?.installed||typeof item.plugin_id!=="string"||!item.plugin_id)return "";
    const pages=(Array.isArray(item.pages)?item.pages:[]).filter(page=>typeof page==="string"&&page.trim());
    const page=pages.includes(preferredPage)?preferredPage:pages[0];
    const route=page?`/#/plugin-page/${encodeURIComponent(item.plugin_id)}/${encodeURIComponent(page)}`:"/#/extension/plugins";
    try{return new URL(route,window.location.href).href;}catch(_){return "";}
  }
  function providerLinks(item) {
    if(item.capability_id === "content") return `<div class="dialog-actions"><button type="button" class="button small" data-go="manage" data-manage="output" data-output-target="creation">创作与作品</button></div>`;
    if(["reality","together","live"].includes(item.capability_id)) return "";
    const bundled = item.owner === "companion_v2" || Boolean(bundledExtensions[item.capability_id]);
    if(!bundled && !item.installed)return "";
    const pages=Array.isArray(item.pages)?item.pages.filter(page=>typeof page==="string"&&page.trim()):[];
    if(!pages.length&&item.capability_id==="image") {
      return '<div class="dialog-actions"><button type="button" class="button small" data-go="manage" data-manage="output" data-output-target="materials"><i data-lucide="shirt" aria-hidden="true"></i>参考素材与衣柜</button></div>';
    }
    const entries=pages.length?pages:[""];
    return entries.map((page,index)=>{
      const address=providerAddress(item.capability_id,page);
      const id=`provider-page-${item.capability_id}-${index}`;
      return address?`<div class="perception-address"><label for="${e(id)}">${page?e(page):"插件管理"}页面地址</label><div><input id="${e(id)}" readonly value="${e(address)}" aria-label="${page?e(page):"插件管理"}页面地址"><button type="button" class="button small" data-copy-address="${e(id)}" title="复制页面地址"><i data-lucide="copy" aria-hidden="true"></i><span>复制地址</span></button></div></div>`:"";
    }).join("");
  }
  function providerDetail(id, {embedded = false} = {}) {
    const extension = manifest?.extensions?.find(item => item.capability_id === id);
    const item = extension || manifest?.providers?.find(item => item.capability_id === id);
    const title = item?.label || "拓展能力";
    if (!item) return {title, body: empty("尚未读取此能力状态，请刷新能力目录。")};

    const settings = item.enabled === true ? "开启" : item.enabled === false ? "关闭" : "尚未读取";
    const runtime = item.runtime_ready === true ? "已就绪" : item.runtime_ready === false ? "尚未就绪" : "请重新读取";
    const facts = `<dl class="definition-list">
      <div><dt>${extension ? "V2 内置版本" : "插件版本"}</dt><dd>${e(item.version || "尚未读取")}</dd></div>
      ${extension ? `<div><dt>装配版本</dt><dd>${e(item.installed_package_version || "未装配")}</dd></div>` : ""}
      <div><dt>配置开关</dt><dd>${settings}</dd></div>
      <div><dt>运行状态</dt><dd>${runtime}</dd></div>
    </dl>`;
    if (embedded) {
      return {title, body: `<details class="extension-facts">
        <summary>版本与配置<i data-lucide="chevron-down" aria-hidden="true"></i></summary>
        ${facts}
      </details>`};
    }
    return {title, body: `<p>${e(item.description)}</p><p class="product-muted">${e(item.reason)}</p>${facts}${providerLinks(item)}`};
  }
  function growthMarkup() {
    const page=growthPage||data.growth;
    const items=Array.isArray(page?.items)?page.items:[];
    const goals=items.filter(item=>item.kind==="goal").length;
    const skills=items.length-goals;
    const active=items.filter(item=>item.state==="active").length;
    const pillTone=value=>value==="active"?"":value==="proposed"?"amber":["achieved","completed"].includes(value)?"lavender":"gray";
    const actionLabel=action=>({confirm:"确认",revise:"修订",pause:"暂停",resume:"继续",complete:"已完成",withdraw:"撤回",retire:"归档"})[action]||"其他操作";
    const summary=page&&items.length
      ? `<div class="product-growth-summary" aria-label="成长概览"><span class="product-growth-chip">共 ${items.length} 项</span><span class="product-growth-chip">目标 ${goals}</span><span class="product-growth-chip">技能 ${skills}</span>${active?`<span class="product-growth-chip is-active">进行中 ${active}</span>`:""}</div>`
      : `<div class="product-growth-summary"><span class="product-growth-chip">角色目标与技能</span></div>`;
    const listMarkup=items.length
      ? `<div class="product-growth-list">${items.map((item,index)=>{
          const kind=item.kind==="goal"?"goal":"skill";
          const actions=(item.actions||[]).map(action=>`<button type="button" class="button small" data-growth-index="${index}" data-growth-action="${action}" ${growthBusy?"disabled":""}>${actionLabel(action)}</button>`).join("");
          return `<article class="product-growth-card" data-kind="${kind}"><div class="product-growth-card-head"><div class="product-growth-title-group"><span class="product-growth-kind">${kind==="goal"?"目标":"技能"}</span><h3>${e(item.title||"来源暂不可用")}</h3></div><span class="pill ${pillTone(item.state)}">${e(states[item.state]||"状态待核对")}</span></div>${item.description?`<p class="product-growth-desc">${e(item.description)}</p>`:""}${item.progress_note?`<p class="product-growth-progress"><span>进展</span>${e(item.progress_note)}</p>`:""}<div class="product-growth-card-foot"><span class="product-growth-meta">${item.source_count} 个来源 · 版本 ${item.revision}</span>${actions?`<div class="product-growth-actions">${actions}</div>`:""}</div></article>`;
        }).join("")}</div>`
      : `<div class="product-growth-empty"><strong>暂无目标或技能记录</strong><p>随着日常相处与反思，角色会逐步沉淀个人目标与技能线索。</p></div>`;
    const pagination=page&&(growthCursor||page.next_cursor)
      ? `<div class="product-growth-pages"><button type="button" class="button small" data-growth-first ${!growthCursor||growthBusy?"disabled":""}>返回首批</button><button type="button" class="button small" data-growth-next ${!page.next_cursor||growthBusy?"disabled":""}>下一批</button></div>`
      : "";
    return `<div class="product-growth"><div class="product-growth-toolbar">${summary}<div class="product-growth-toolbar-actions"><button type="button" class="button small" data-go="manage" data-manage="learning">学习与反思</button><button type="button" class="button small" data-growth-load ${growthBusy?"disabled":""}>刷新</button></div></div><p id="growth-notice" class="product-growth-notice" role="status"></p>${page?listMarkup+pagination:empty(unavailable("growth"))}<dialog id="growth-confirm" class="detail-dialog"><form id="growth-form" class="product-growth-form"><header class="product-growth-dialog-head"><h2 id="growth-confirm-title"></h2><p id="growth-confirm-description"></p></header><div id="growth-edit-fields"><label>标题<input name="title" maxlength="200" required></label><label>描述<textarea name="description" rows="3"></textarea></label><label>进展<textarea name="progress_note" rows="3"></textarea></label></div><p id="growth-command-error" class="product-growth-error" role="status"></p><div class="dialog-actions"><button type="button" class="button" data-growth-close>取消</button><button type="submit" class="button primary">确认保存</button></div></form></dialog></div>`;
  }
  async function loadGrowth(cursor=null) {
    if(growthBusy||!role()?.growth_api)return;
    const ticket=generation;growthBusy=true;
    try {const result=await api("GET",relative(role().growth_api),{limit:20,...(cursor?{after_id:cursor}:{})});if(ticket===generation){growthPage=result;growthCursor=cursor;growthBusy=false;changed();}}
    catch(error){const el=document.getElementById("growth-notice");if(ticket===generation&&el)el.textContent=errors[error.code]||"读取失败，请刷新核对。";}
    finally{growthBusy=false;}
  }
  let growthCommand=null;
  function openGrowth(action,index) {
    const item=(growthPage||data.growth)?.items[index];if(!item?.actions.includes(action))return;
    const dialog=document.getElementById("growth-confirm"),form=document.getElementById("growth-form");
    growthCommand={item,action,key:scopeKey(),path:relative(role().growth_api)};
    document.getElementById("growth-confirm-title").textContent=({revise:"修订记录",confirm:"确认成长",complete:"标记为已完成",pause:"暂停目标",resume:"继续目标",withdraw:"撤回提议",retire:"归档记录"})[action];
    document.getElementById("growth-confirm-description").textContent=item.title||"当前记录";
    document.getElementById("growth-edit-fields").hidden=action!=="revise";
    for(const field of ["title","description","progress_note"]) {form.elements[field].value=item[field]||"";form.elements[field].disabled=action!=="revise";}
    document.getElementById("growth-command-error").textContent="";dialog.showModal();
  }
  document.addEventListener("submit",async event=>{
    if(event.target.id!=="growth-form")return;event.preventDefault();
    if(growthBusy||!growthCommand||scopeKey()!==growthCommand.key)return;
    const command=growthCommand, form=event.target,dialog=document.getElementById("growth-confirm"),ticket=generation;
    const payload={action:command.action,growth_id:command.item.growth_id,expected_revision:command.item.revision,view_token:command.item.view_token};
    if(command.action==="revise")for(const field of ["title","description","progress_note"])payload[field]=form.elements[field].value;
    const signature=command.path+JSON.stringify(payload);
    if(!pendingGrowth.has(signature))pendingGrowth.set(signature,{...payload,operation_key:crypto.randomUUID()});
    growthBusy=true;form.querySelectorAll("button").forEach(el=>el.disabled=true);
    try{await api("POST",command.path+"/command",pendingGrowth.get(signature));if(ticket!==generation)return;pendingGrowth.delete(signature);dialog.close();growthBusy=false;await loadGrowth(growthCursor);}
    catch(error){if(ticket===generation)document.getElementById("growth-command-error").textContent="保存未完成，请核对后重试；重试沿用本次请求。";}
    finally{growthBusy=false;form.querySelectorAll("button").forEach(el=>el.disabled=false);}
  });
  document.addEventListener("change",event=>{
    if(event.target.id==="product-role")chooseRoleKey(event.target.value);
  });
  document.addEventListener("click",event=>{
    const el=event.target.closest("button");if(!el)return;
    if(el.hasAttribute("data-growth-load"))loadGrowth(growthCursor);
    if(el.hasAttribute("data-growth-first"))loadGrowth();
    if(el.hasAttribute("data-growth-next"))loadGrowth((growthPage||data.growth)?.next_cursor);
    if(el.dataset.growthAction)openGrowth(el.dataset.growthAction,Number(el.dataset.growthIndex));
    if(el.hasAttribute("data-growth-close"))document.getElementById("growth-confirm").close();
  });
  /* 「生活观察」那几个页签要按真实字段取值，所以在这里露出三个读取器，
     页面层不再自己编一份示例。三者都返回 undefined/非数组表示「读不到」，
     由 unavailable() 给出原因；返回空数组表示「读到了，但还没有记录」——
     这两件事在界面上要说得不一样。 */
  const lifeActivities = () => Array.isArray(data.life?.activities) ? data.life.activities : null;
  const lifeJournals  = () => Array.isArray(data.life?.journals) ? data.life.journals : null;
  function focusWorkspace(kind, selector, {highlight = true} = {}) {
    if (!kind || !selector) return false;
    for (const [owner, context] of workspaceFrames) {
      if (owner.isConnected && context.kind === kind && context.ready) {
        try {
          owner.contentWindow?.postMessage({channel: "companion-workspace", kind: "focus-selector", selector, highlight}, "*");
          return true;
        } catch (_) { /* ignore cross-frame errors */ }
      }
    }
    pendingWorkspaceFocus.set(kind, {selector, highlight, at: Date.now()});
    return true;
  }
  function handoffToPersonaWorkshop({text, personaId = "", sourceLabel = "角色档案"} = {}) {
    if (typeof text !== "string" || !text.trim()) return false;
    pendingWorkshopHandoff = {
      text,
      personaId: typeof personaId === "string" ? personaId.slice(0, 200) : "",
      sourceLabel: typeof sourceLabel === "string" && sourceLabel.trim() ? sourceLabel.trim().slice(0, 40) : "角色档案",
      at: Date.now(),
    };
    document.dispatchEvent(new CustomEvent("companion:persona-handoff", {
      detail: {
        text: pendingWorkshopHandoff.text,
        personaId: pendingWorkshopHandoff.personaId,
        sourceLabel: pendingWorkshopHandoff.sourceLabel,
      },
    }));
    return true;
  }
  const stateValues   = () => data.state?.state?.values || null;
  const stateLabel = value => states[value] || "";
  const unavailableReason = name => unavailable(name);
  return {hosted,unwrap,connect,refreshSummary,refreshIntegrations,refreshExtensionCards,refreshWorldGlobe,refreshProactiveVitality,extensionCards:()=>extensionCards.map(item=>({...item})),worldProviders,primaryWorldProvider,worldGlobe:()=>worldGlobe,proactiveVitality:()=>proactiveVitality,appendExtensionQueryParams,buildExtensionQuery,decorateExtensionRoute,manageExtension,choose,clearWindow,chooseRole,chooseRoleKey,setSelectionGuard,selection:()=>({...selected}),
    roleSelection,windowRole,roleChoiceKey,selectionNotice:()=>selectionNotice,
    browserPreferences:()=>JSON.parse(JSON.stringify(browserPreferenceValues)),saveBrowserPreferences,
    browserPreferencesIdentity:()=>browserPreferenceIdentity,browserPreferencesNotice:()=>browserPreferenceNotice,
    scopeKey,roomLayoutScope,role,target,roleTarget,roleChoices,identity,connection,summaryPending:()=>summaryLoading,renderScope,scopeVisible,
    /* 首次使用引导走同一套桥接与错误翻译，别让它自己再实现一遍超时与判据。 */
    request:api,dedupGet,invalidateGetCache,emitConfigChanged,getMutationEpoch:()=>getMutationEpoch,acquaintanceDirectory,refreshDirectory:refreshDirectoryAfterMapping,
    errorLabel:code=>errors[code]||"当前设置未能确认，请刷新并核对账号、人格与模型。",
    theme:currentTheme,setTheme,appearance:()=>({...appearance}),setAppearance,resetAppearance,dimensions,
    displayPreferences:displayPreferencesSnapshot,displayPreferencesChanged,
    viewMode:()=>viewMode,setViewMode,simplePrivateShowGroup:()=>simplePrivateShowGroup,setSimplePrivateShowGroup,
    themeLight,lightOf:id=>themeLight[id]||"day",followLight:()=>followLight,setFollowLight,syncLight,
    targets:()=>catalog?.targets||[],
    directory:()=>catalog,
    /* 账号和宿主人格是角色准备目录，不是聊天窗口目录。迁移向导用它们
       展示多 Bot / 多角色拓扑，再用 targets 给可接收迁移的角色补上真实路由。 */
    accounts:()=>catalog?.accounts||[], personas:()=>catalog?.personas||[],
    targetLabel,subjectLabel,platformLabel,accountLabel,roleLabel,scopeLabel,actorLabel,executorLabel,
    get manifest(){return manifest;},get data(){return data;},stateCard,stateAge,scheduleCard,vitalityCard,regenerateSchedule,capabilityCard,growthCard,memoryCard,
    workspace,focusWorkspace,handoffToPersonaWorkshop,workspaceDirtyDrafts,unmountWorkspace,mountWorkspace,loadPageAsset,workspaceAddress,providerAddress,extensionsMarkup,providersMarkup,capabilitiesMarkup,providerDetail,growthMarkup,
    extension:id=>manifest?.extensions?.find(p=>p.capability_id===id),
    provider:id=>manifest?.providers?.find(p=>p.capability_id===id),
    capability:id=>manifest?.extensions?.find(p=>p.capability_id===id)||manifest?.providers?.find(p=>p.capability_id===id),
    statusLabel:id=>labels[id]||"状态未知",unavailable,
    workspaceDiagnosis,workspaceHint,
    when,lifeActivities,lifeJournals,stateValues,stateLabel,unavailableReason,
    unavailableCode:name=>failureCodes[name]||"",
    /* 各页共用一个「等桥注进来」的实现。桥的注入晚于脚本执行是正常时序，
       谁都不该自己再写一遍超时与判据——写岔一次就是一个假性未连接。 */
    whenBridgeReady,bridgeNow,bridgeFor,
    /* 暴露给测试：endpoint 口径只有这一处定义，它被改错过一次
       （带上插件目录名 → 宿主拼两次 → 整片「未找到该路由」）。 */
    relative};
})();
