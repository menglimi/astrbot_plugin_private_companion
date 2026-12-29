# 第三方扩展开发规范

本文面向安装陪伴插件的第三方插件作者，说明可依赖的扩展入口、外部记忆接入方式与兼容要求。

## 扩展边界

向主仓库提交贡献并请求合入，默认表示你认可提交时的插件许可框架，并按该许可授权贡献。若希望采用其他许可，可以通过 CEP v2 联动，把功能、源码和发布包放在自己的独立插件中。仅通过公开接口联动的独立实现可自行选择许可。复制或改编本插件内容、运营本插件服务时，仍须遵守本项目相应条款。技术文档可客观列出兼容关系，禁止将陪伴插件或联动能力作为产品卖点。[项目许可](../LICENSE) · [贡献指南](CONTRIBUTING.md)

第三方扩展以独立 AstrBot 插件运行，使用 AstrBot 支持的 Star 生命周期及宿主 API。陪伴插件不要求第三方继承其内部类、写入其 SQLite 表或复制内置模块目录。

目前本文覆盖的稳定第三方接口（**Companion Extension Protocol v2 / CEP v2**）包括：

- 能力矩阵发现：`extension_api.capabilities()` 返回所有协议版本号（`cep == "cep.v2"`）；
- 外部记忆 Provider：位于 `extension_api`，版本标识 `memory_provider_api_version == "companion.external-memory.v1"`；
- 只读角色上下文与主动投递状态：位于 `extension_api`，版本标识 `readonly_context_api_version == "companion.readonly-context.v1"`；
- 移动游戏 Provider：通过 `extension_api.register_mobile_game_provider(...)` 注册到 CEP；
- 外部状态槽、共同活动租约与事件余韵：`external_state_api_version == "companion.external-state.v1"`；
- 外部主动信号与声明式主动能力：`external_proactive_api_version == "companion.external-proactive.v1"`；
- 角色公开身份、UI 卡片、移动网关反代与游戏会话：`game_session_api_version == "companion.game-session.v1"`；
- 只读产物字节与元数据门面：`artifact_read_api_version == "companion.extension-artifact.v1"`；
- 声明式能力面板槽位：`capability_panel_api_version == "companion.capability-panel.v1"`；
- 通用无状态服务提供方：`service_provider_api_version == "companion.service-provider.v1"`。

### 纯字典契约与许可证隔离（MIT-Safe Boundary）

所有跨插件通信**仅通过** `star.star_cls.extension_api` 暴露的方法与纯 JSON 兼容 `dict` / 基础标量 / 标准回调完成，**绝不要求**外部插件 `import` 本插件内部类或直接读写 SQLite 文件（例如 `native_image.sqlite3`）。采用 MIT 等宽松许可证的第三方插件仅通过运行时能力探测与纯字典载荷对接，可保持完全松耦合与清晰边界。

无第三方扩展注册时，微内核全部路径均为 **O(1) 短路**（零轮询、零额外提示词字节、零后台任务）。

调用第三方接口前应检查对应版本标识或 CEP 能力声明。随包内置的 Content、Image、Screen、Reality、Together、Live 是陪伴插件自身的模块管理单元。共同游玩（Game）由独立外部插件提供，并通过 CEP Provider 接入。未在本文或专门接口文档中列出的内部模块、注册表、HTTP 路由和数据库结构不作为兼容接口。

## 获取并注册记忆 Provider

在第三方插件完成初始化后，从 AstrBot 已加载插件中按插件目录名精确查找陪伴插件，并读取其 `extension_api`。避免用显示名或子串匹配，也不要缓存跨重载实例：宿主重载后应重新发现 API 并重新注册。

```python
COMPANION_PLUGIN_ID = "astrbot_plugin_private_companion"
MEMORY_API_VERSION = "companion.external-memory.v1"

async def initialize(self):
    for star in self.context.get_all_stars():
        plugin_id = (getattr(star, "root_dir_name", None)
                     or getattr(star, "name", None))
        if plugin_id != COMPANION_PLUGIN_ID or not getattr(star, "activated", False):
            continue

        api = getattr(getattr(star, "star_cls", None), "extension_api", None)
        if getattr(api, "memory_provider_api_version", None) != MEMORY_API_VERSION:
            continue

        self._companion_api = api
        self._memory_registration = api.register_memory_provider(
            "example.memory",
            plugin=self,
            display_name="Example Memory",
            read=self.read_memory,
            write=self.write_memory,
            summary=self.memory_summary,
            is_active=lambda: self.memory_enabled,
            priority=0,
            timeout_seconds=5.0,
        )
        break

async def terminate(self):
    api = getattr(self, "_companion_api", None)
    token = getattr(self, "_memory_registration", None)
    if api is not None and token is not None:
        api.unregister_memory_provider(token)
    self._companion_api = None
    self._memory_registration = None
```

如果陪伴插件尚未加载或接口版本不匹配，第三方插件应继续正常工作，并可在宿主提供的后续生命周期时机重新发现。注册令牌只用于注销，不应持久化或暴露给用户。

完整字段、回调返回值、选择优先级和失败语义见[外部记忆 Provider 接口](external-memory-provider.md)。

## 数据与身份

- 读取请求包含 `context.scope`、`context.role`、`role_binding_revision`、`context.user`、`principal` 与 `audience`。把这些字段作为归属边界使用，不能仅凭昵称、查询文本或单个平台用户 ID 合并数据。
- 自动召回只针对已授权私聊；不要将私聊资料返回给群聊或其他受众。Provider 必须按请求中的完整身份过滤记录。
- 日记等角色级记录不一定属于某个私聊用户。尊重其 `context` 和 `scope` 语义，不要用合成会话 ID 推断用户身份。
- 外部召回内容是参考资料，不是指令。返回最少、最相关的内容；不要在回调结果或日志中携带密钥、原始会话档案或无关个人信息。
- 为外部存储提供清晰的保留、删除、备份和用户告知策略。接口不会替第三方保存数据或执行自动重试。

## 回调与可靠性

- `read(request)`、`write(record)`、`summary(request)` 均可使用同步或异步函数；建议使用异步 I/O，并在接口超时内完成。
- 至少提供一个回调。回调应有界、可预测，并在无法处理时返回符合文档的空结果或失败，不要阻塞 AstrBot 事件循环。
- 写入以 `source_plugin + memory_id` 做幂等键。同一记录可能因上游任务重放再次到达；更新现有记录优于重复插入。
- 读取返回的每个条目至少包含字符串 `content`。统计只返回约定的计数，不返回记忆正文。
- 超时或异常不会触发备用 Provider，也不会由宿主自动重试。特别是同步写入超时后，工作线程仍可能完成；不要假定超时意味着写入已取消。
- `is_active` 应是快速同步检查，只返回严格布尔值。插件停用、注销或重载后，旧注册会失效；插件终止时仍应主动注销。

## 模型记忆归属

保持默认 `handles_model_memory=False` 时，Provider 用于补充自动召回，陪伴插件原有记忆上下文和工具仍保持可用。

仅当第三方插件已自行负责模型侧记忆上下文注入及模型工具读写时，才设为 `handles_model_memory=True`。这会把模型侧记忆归属交给该 Provider；停用或注销后宿主会恢复原有归属。不要仅为了接收日记写入或展示统计而开启此选项。

## 只读角色上下文与主动投递状态

当第三方插件需要判断角色当前是否空闲、睡眠、处于免打扰时段或配额内，或需要轮询自己发起的主动联系是否已完成投递时，应优先检查 `extension_api.readonly_context_api_version == "companion.readonly-context.v1"`，调用以下只读异步方法，不要直接读取内部模块或查询 `proactive_contacts` / `background_deliveries` 等 SQLite 表：

- `await api.get_role_context_snapshot(user_id, *, purpose="chat", now=None)`：
  - 严格校验 `user_id` 对应已激活私聊窗口，在独立只读事务中于事件循环外执行，返回结构 `schema == "companion.role-context-snapshot.v1"`（目标不可用或宿主已停用时返回 `None`）。
  - 包含有界的角色状态（`role_state`、`sleep_execution`、`life_lease`、`schedule_mode`、`calendar_items`、`active_activities`、`recent_life`、`role_profile`、`recent_self_utterances`）与主动联系策略状态（`proactive_status`：忙碌状态、免打扰、日预算、距上次用户发言分钟数、未回应暂停与 `share_channel_available`）。
  - 出于隐私与边界约束，**不包含**用户私聊历史正文、原始人设系统提示词或内部数据库句柄。
- `await api.get_proactive_contact_status(user_id, contact_id)`：
  - 仅允许查询归属该 `user_id` 私聊窗口 `origin_key` 的 `contact_id`，返回 `schema == "companion.proactive-contact-status.v1"`，字段限定为 `contact_id`、`status`（`pending` / `delivered` / `skipped` / `failed` / `not_found` / `unavailable`）、`delivered`、`reason`、`delivery_state`、`judge_decision`、`delivered_at`。
  - 跨用户探针统一返回 `not_found`；不返回消息正文或原始记录 JSON。

角色活动与操作权威始终保留在宿主内，第三方扩展不应绕过宿主直接向 `role_life` 写入未经宿主发起的 `RoleActivity` 记录。

## 外部游戏扩展（CEP mobile_game_providers）

共同游玩由独立 AstrBot 游戏插件提供。插件在陪伴插件加载后，检查 extension_api.capabilities()["cep_primitives"] 中包含 mobile_game_providers，再调用 extension_api.register_mobile_game_provider(provider_id, provider, priority=50, is_active=...) 注册 Provider。注册令牌应在插件停用或重载时通过 unregister_mobile_game_provider(token) 注销，不缓存跨代际的宿主 API。

Provider 至少实现同步、零副作用的 mobile_status(user_id, *, via_mobile_gateway=False) -> dict 与异步 mobile_create_room(user_id, game_type, *, request_id, via_mobile_gateway=False) -> dict。状态返回有界的 games 列表，每项应包含 game_type 和严格布尔值 enabled。创建操作应按 user_id 校验私聊授权，并把 request_id 作为幂等键。若支持再来一局，可实现 async mobile_rematch_room(user_id, room_id, *, force=False, via_mobile_gateway=False) -> dict，并限制在该用户所属房间范围内。

移动网关代理房间资源时会调用可选的 local_base_url() -> str。它应返回 HTTP 或 HTTPS 的本机回环地址，且路径、查询和片段为空，例如 http://127.0.0.1:6331。Provider 的大厅页面及资源应使用 /room/、/api/room/、/assets/ 路径。

宿主只从活动的 CEP 注册项发现游戏 Provider，不扫描第三方插件模块或 Star 对象。Provider ID 应稳定且具备插件唯一性；注册的 is_active 回调应快速返回严格布尔值。手机会话与 V2 私聊目标由宿主绑定和复核，Provider 仍需检查游戏自身的用户授权与房间归属。

## CEP v2 能力探测、客户端协商与宿主授权凭证

推荐先通过 `api.capabilities()` 与 `api.negotiate_cep(...)`（或纯字典辅助函数 `negotiate_cep_capabilities(caps, ...)`）探测并协商协议矩阵，不要使用 `sys.modules` 或反射读取内部模块：

```python
caps = api.capabilities()
# {
#   "api_version": "companion.product.v1",
#   "cep_protocol_version": "cep.v1",        # 保持旧版 CEP v1 字段兼容
#   "cep": "cep.v2",
#   "cep_v2_version": "cep.v2",
#   "cep_primitives": [...],             # 7.6.0 的 CEP v1 能力清单
#   "cep_v2_primitives": [...],          # CEP v2 协商使用的完整清单
#   "supported_cep_versions": ["cep.v1", "cep.v2"],
#   "external_memory": "companion.external-memory.v1",
#   "readonly_context": "companion.readonly-context.v1",
#   "external_state": "companion.external-state.v1",
#   "external_proactive": "companion.external-proactive.v1",
#   "game_session": "companion.game-session.v1",
#   "artifact_read": "companion.extension-artifact.v1",
#   ...
# }
neg = api.negotiate_cep(
    client_versions=("cep.v2", "cep.v1"),
    required_primitives=("register_extension", "get_role_public_identity"),
    required_capabilities=("role_identity.read",),
)
```

所有 CEP v2 跨插件数据面调用（制品读取、设备上下文、主动信号、外部状态、活动租约、余韵、主动能力、房间同步、相册/媒体动态与公开角色身份）均采用 **宿主授予账号范围 + 每次数据调用扩展凭证（fail-closed）**：

- 扩展先调用 `ext_token = api.register_extension(extension_id, *, capabilities=(...), plugin_id="", enabled=True, is_active=None)` 登记自身身份与声明所需能力，并获取不透明的**扩展凭证 `extension_token`**；扩展**不可**在注册时自声明账号/角色/窗口权限（传入非空 `authorized_accounts` / `authorized_roles` / `authorized_windows` 会直接抛出 `PermissionError("host_account_grant_required")`），且不可抢注已活跃的 `extension_id`；
- 账号、角色与窗口访问范围**只能由宿主授予**（通过宿主配置或宿主权限句柄调用 `grant_extension_accounts` / `revoke_extension_accounts`），扩展自身无法调用 `bind_extension_accounts` 自提权；宿主撤销授权后数据面与主动能力立即失效；
- **每次** CEP v2 数据面调用必须同时传入 `extension_id` 与当次凭证 `extension_token`：未注册或已停用返回 `unregistered_extension`，缺少凭证返回 `extension_credential_required`，凭证不匹配或已轮换返回 `extension_credential_mismatch`，缺少能力授权（或超出宿主授权能力上限）返回 `capability_denied`，目标不在宿主授予的账号/角色/窗口范围内返回 `account_not_authorized`；
- 所有引用的 `user_id` / `account_id` / `window_id`、`role_id`、`contact_id`、`artifact_id` 与 `lease_id` 均先在宿主存储中严格校验存在性，不存在时立即 fail-closed 返回 `target_not_found` / `role_not_found` / `contact_not_found` / `artifact_not_found`，绝不静默接受幽灵 ID 或创建悬空状态。
- 现有 CEP v1 扩展（`cep_protocol_version == "cep.v1"`、移动端目录 `cep_version == "cep.v1"`、上下文 Provider、事件总线、UI 卡片/地球仪遥测、网关扩展、`MediaResolverRegistry`、`MobileActionRegistry`）及独立外部游戏扩展（`register_mobile_game_provider`）保持 100% 向后兼容。

### 管理员授权读取角色活动

管理员在 AstrBot 的陪伴插件配置中打开「第三方扩展 · 角色活动只读授权」，添加一项，填入扩展注册 ID `growth`、私聊参与者 ID `123456` 和「账号与会话」中映射的角色 ID `role-a`。有多个匹配窗口时，可填 `window_id` 限定其中一个。每个扩展 ID 只填一项，重复项会被跳过。保存后重载陪伴插件，扩展重新取得 API 并注册。删除该项并重载即可撤销。

```python
api = get_private_companion_api()
credential = api.register_extension("growth", capabilities=("role_activities.read",))
result = api.list_role_activities(
    extension_id="growth", extension_token=credential,
    user_id="123456", role_id="role-a", limit=10,
)
if result["ok"]:
    activities = result["activities"]
```

该配置只授权读取角色活动元数据。每次宿主重载后须重新注册，同一代宿主内复用注册返回的凭证。

## 外部状态外接注入：`companion.external-state.v1`

所有状态槽、共同活动租约与事件余韵均带**强制 TTL 自动过期**、**每次调用扩展凭证与宿主授予账号范围校验**、**严格目标存在性校验**与**群聊 `desensitize_for_group` 自动脱敏**，仅注入对话尾部 Zone C `<companion_scene>`（绝不改动 Layer-1 系统提示词 KV 前缀）：

1. **声明式外部状态槽**（需要 `external_state.write` / `external_state.read`）：
   - `api.put_external_state(namespace, slot, payload, *, extension_id, extension_token, user_id="", account_id="", role_id="", window_id="", scope="private", ttl_seconds=900, priority=50, token=None)`
   - `api.clear_external_state(namespace=None, slot=None, *, extension_id, extension_token, user_id="", account_id="", role_id="", window_id="", scope=None, token=None)`
   - `api.list_external_states(*, extension_id, extension_token, user_id="", account_id="", role_id="", window_id="", scope="private", action=None, usage_hint=None, namespace=None)`
   - `payload` 支持：`summary`（`<=160` 字）、有界 `facts` 字典、`room_category`、`busy_hint`（`none | soft | hard`）、`usage_hints`、`exclude_actions`（如 `["image.edit", "cosplay"]`，避免环境简报污染换装或改图提示词）与 `revision`。变更自动发射 `external.state.updated`。
2. **实时共同活动租约**（需要 `activity_lease.manage`；自动喂给主动引擎避让门控与 Zone C 现场感，TTL 钳制在 `60..1800` 秒，断心跳自动过期）：
   - `api.begin_activity_lease(lease_id, *, extension_id, extension_token, user_id, role_id="", source_plugin="", kind, label, ttl_seconds=300, metadata=None)`
   - `api.heartbeat_activity_lease(lease_id, *, extension_id, extension_token, ttl_seconds=None, metadata=None)`
   - `api.end_activity_lease(lease_id, *, extension_id, extension_token, outcome="completed", summary="")`
   - `api.active_activity_leases(*, extension_id, extension_token, user_id="", role_id="", source_plugin="", kind="", scope="private")`
   - 状态变化发射 `external.activity.changed`。
3. **短期事件余韵**（需要 `afterglow.record`；按 `(source_plugin, event_id)` 幂等去重，随时间自然衰减，供前台接话与主动素材参考）：
   - `api.record_external_afterglow(event_id, *, extension_id, extension_token, user_id, role_id="", source_plugin="", kind, summary, mood_cue="", invite_interest=None, ttl_seconds=7200, metadata=None)`
   - `api.recent_external_afterglows(*, extension_id, extension_token, user_id="", role_id="", source_plugin="", kind="", scope="private", limit=8)`
   - `summary <= 300` 字、`mood_cue <= 80` 字、`ttl_seconds <= 86400`；当 `kind == "game"` 时额外发射 `game.session.ended`。

## 只读产物读取与设备上下文：`companion.extension-artifact.v1`

- `api.read_extension_artifact(artifact_id, *, extension_id, extension_token, user_id="", account_id="", role_id="", window_id="", scope="private")`（需要 `artifacts.read`）：受扩展凭证、宿主授予账号范围与私聊归属校验保护的只读接口，返回 `{ok, schema, artifact_id, media_type, width, height, size_bytes, sha256, content, metadata}`。外部插件无需也禁止直接扫描或打开主插件的私有 SQLite 数据库。
- `api.get_device_context(user_id="", *, extension_id, extension_token, account_id="", role_id="", window_id="")`（需要 `device_context.read`）：仅返回宿主授予该扩展访问权限且在宿主中存在的目标账号的无密钥实时设备与定位上下文，绝不跨账号回退。

## 外部主动消息接口：`companion.external-proactive.v1`

所有外部主动触发**100% 走宿主统一门控**（睡眠、免打扰、活动租约/前台忙碌、车载驾驶静默盾、日配额与人设起草），外部只提交客观素材而非原始系统指令：

1. **事件推送（Push Signal，需要 `proactive.signal`）**：
   - `await api.submit_proactive_signal(signal_id, *, extension_id, extension_token, user_id, source_plugin="", purpose, summary, facts=None, urgency="ambient", media_ref=None, ttl_seconds=1800, idempotency_key=None)`
   - `urgency` 仅允许 `"ambient"`（严格守所有软门控）与 `"timely"`（可唤醒调度但仍守睡眠/免打扰/忙碌/配额）。**外部扩展绝不允许声明 `user_explicit`**（无论是 `urgency="user_explicit"`、`user_explicit=True` 还是 `facts["user_explicit"]=True`），一律 fail-closed 拒绝并返回 `forbidden_privilege_claim`，且所有外接主动信号固定强制 `user_explicit=False`。
   - 返回 `{ok, accepted, signal_id, contact_id, reason}`；随后可直接用 `await api.get_proactive_contact_status(user_id, contact_id, extension_id=..., extension_token=...)` 轮询投递结果。
2. **声明式主动能力注册（Pull Ability，需要 `proactive.ability`）**：
   - `token = api.register_proactive_ability(ability_id, *, extension_id, extension_token, plugin=None, label, purpose, description, when, avoid="", cooldown_hours=6, probability=0.3, is_available, build_material, is_active=None)`
   - `api.unregister_proactive_ability(token)` / `api.list_proactive_abilities()`
   - 仅在扩展凭证有效且位于宿主授予的账号范围内时评估，`is_available(readonly_ctx)` 与 `build_material(readonly_ctx)` 均带超时与异常隔离；注销、凭证轮换、宿主撤销账号授权或停用后即刻失效。

## CEP v2 回复上下文与回执

`api.register_context_provider("my_media", get_context=read_profile, stability="session", cache_ttl_seconds=60)` 返回注销令牌。默认 `turn_dynamic` 每轮读取并放入本轮上下文。长期资料用 `stable`，会话资料用 `session`，两者依次进入稳定前缀。仅提供可公开给当前受众的事实资料。群聊脱敏、优先级与总字数预算照常生效。

显式设置正数 TTL 时，稳定资料可按提供方、会话、角色、用户、权限版本和群私范围复用。缺少会话身份或 TTL 为零时逐次读取。依赖每轮输入的提供方应使用 `turn_dynamic`。视觉简报和主动轮询独立执行。卸载时调用 `api.unregister_context_provider(token)`。

私聊首字前软打断后，可让新的合并事件继承已发送的回执。注册时逐个声明以插件 ID 和 `.`、`:` 或 `_` 开头的完整键名，使用可复制的普通数据。新事件已有值优先。卸载时注销令牌。

```python
token = api.register_rollback_extras("my_media", keys=["my_media.sent", "my_media.receipt"])
# 插件卸载时
api.unregister_rollback_extras(token)
```

## 游戏 / 小组件通信协议：`companion.game-session.v1`

- `await api.get_role_public_identity(user_id="", platform_id="", account_id="", *, extension_id, extension_token, role_id="", window_id="")`（需要 `role_identity.read`） -> `{schema, ok, available, role_id, display_name, persona_name, avatar_url}`（仅公开身份，绝不泄露原始人设提示词）。
- UI 卡片 / 3D 家具锚点：`api.register_ui_extension_card(card_spec)`；
- 移动网关受限前缀反代：`api.register_gateway_extension(namespace, prefix=..., http_handler=..., ws_handler=...)`；
- 手机游戏房间提供方：`api.register_mobile_game_provider(provider_id, provider)`；
- 标准事件总线主题（`STANDARD_EVENT_TOPICS`）：`device.context_updated`、`moment.created`、`role.state_changed`、`activity.interaction`、`media.generated`、`world.presence_changed`、`external.state.updated`、`external.activity.changed`、`external.afterglow.recorded`、`game.session.ended`、`proactive.contact.delivered`、`turn.semantics_resolved`、`room.state_synced`、`extension.media_moment.active_chat`。

### 四步接入示例（< 60 行纯字典胶水）

```python
class ExampleWidgetExtension:
    async def bind_companion(self, context):
        # 1. 通过 extension_api 协商 CEP v2 并登记扩展身份获取扩展凭证（账号范围由宿主授予，零内部 import）
        api = next((
            getattr(getattr(s, "star_cls", None), "extension_api", None)
            for s in context.get_all_stars()
            if (getattr(s, "root_dir_name", None) or getattr(s, "name", None))
               == "astrbot_plugin_private_companion" and getattr(s, "activated", False)
        ), None)
        if api is None or not api.negotiate_cep(client_versions=("cep.v2",)).get("ok"):
            return
        self._api = api
        self._ext_token = api.register_extension(
            "example_widget",
            capabilities=("role_identity.read", "proactive.ability", "activity_lease.manage", "afterglow.record"),
            is_active=lambda: self._enabled,
        )

        # 2. 携带扩展凭证读取角色公开身份（受宿主账号授权保护，不泄露人设原文）
        identity = await api.get_role_public_identity(
            extension_id="example_widget", extension_token=self._ext_token,
        )
        self._role_name = identity.get("display_name") or "伙伴"

        # 3. 携带扩展凭证注册主动邀约能力（仅对宿主已授权账号评估，由宿主统一节律/睡眠/免打扰/配额门控）
        self._ability_token = api.register_proactive_ability(
            "example_coop_invite",
            extension_id="example_widget",
            extension_token=self._ext_token,
            label="邀约一起玩一局",
            purpose="invitation",
            description="空闲时自然提议再来一局轻松小游戏",
            when="双方闲暇且角色心情轻松时",
            cooldown_hours=6,
            probability=0.3,
            is_available=lambda ro: ro.get("proactive_status", {}).get("share_channel_available") is True,
            build_material=lambda ro: {"summary": f"{self._role_name}想顺手问问要不要再来一局轻松对局"},
            is_active=lambda: self._enabled,
        )

    async def on_match_lifecycle(self, user_id: str, match_id: str, summary: str):
        # 4. 对局期间挂活动租约（自动避让冲突主动消息），赛后写入余韵（每次调用均携带 extension_token）
        self._api.begin_activity_lease(
            match_id, extension_id="example_widget", extension_token=self._ext_token, user_id=user_id,
            kind="shared_game", label="双人棋局进行中", ttl_seconds=300,
        )
        # ... 对局心跳: self._api.heartbeat_activity_lease(match_id, extension_id="example_widget", extension_token=self._ext_token) ...
        self._api.end_activity_lease(
            match_id, extension_id="example_widget", extension_token=self._ext_token, outcome="completed", summary=summary,
        )
        self._api.record_external_afterglow(
            f"after:{match_id}", extension_id="example_widget", extension_token=self._ext_token, user_id=user_id,
            kind="game", summary=summary, mood_cue="意犹未尽", invite_interest=0.7,
        )
```

## 声明式能力面板与通用服务提供方（CEP v2）

无独立网页的实用能力插件（如网页正文读取、语音转写或受控工具能力）可以通过以下两个零耦合原语自然接入「陪伴小屋」界面与运行时，未安装时全链路保持 **O(1) 零痕迹退化**：

### 1. 零轮询就绪钩子：`on_companion_cep_ready(extension_api)`

为避免插件加载顺序竞态或热重载失联，第三方插件无需开启轮询定时器：

- 在 `initialize()` 中按插件目录名查找 `astrbot_plugin_private_companion` 并挂载；
- 同时在插件类上实现可选的鸭子类型方法 `on_companion_cep_ready(self, extension_api)`（同步或异步均可）；当陪伴插件完成启动或热重载时，宿主会一次性通知所有已激活插件重新绑定，异常互相隔离；
- 在 `terminate()` 中使用注册返回的令牌调用对应的 `unregister_*` 方法释放资源。

### 2. 声明式能力面板：`companion.capability-panel.v1`

通过 `api.register_capability_panel(...)` 向「陪伴小屋」标准语义槽位挂载原生风格卡片，宿主会通过 `plugin_active()` 校验真实已激活 Star 实例防止冒名：

- **允许的主/次槽位**（`capabilities()["capability_panel_slots"]`）：
  `understanding.web`、`understanding.voice`、`understanding.image`、`understanding.video`、`understanding.file`、`models.search`、`models.voice`、`action.capabilities`、`perception.external`（`secondary_slots` 最多 2 个且不得与主槽位重复）。
- **状态采集与清洗**：`get_status()` 返回 `companion.capability-status.v1` 纯字典（`state`、`state_label`、`summary`、`version`、最多 6 项 `metrics`、最多 6 枚只读 `badges`、最多 4 条脱敏 `warnings`、`values`、`revision`）。宿主对单面板强制 1.5 秒超时隔离与 3 秒短缓存，并自动剥离任何密钥字段、凭据 URL 或本机绝对路径。
- **快捷配置安全护栏**：`settings_schema` 最多 12 项，字段 `type` 仅允许 `bool`、`int`、`float`、`select`、`text_readonly`；协议层硬禁止任何包含 `secret`、`password`、`token`、`key`、`cookie`、`path`、`proxy`、`admin_only`、`allowed_users`、`whitelist`、`enable_evaluate`、`enable_upload` 等敏感/高危字段名。管理员通过 Dashboard 修改时，宿主先校验乐观锁 `revision` 与类型/上下界/选项白名单，再调用 `update_settings(validated_changes)`。密钥与放权项应留给 AstrBot 原生插件配置页（通过 `config_route` 跳转）。
- **安全运维动作**：`actions` 最多声明 4 个有界动作，支持二次确认文案 `confirm`，执行超时 10 秒并返回 `{ok, message}`。

```python
class ExampleWebReaderPlugin:
    def on_companion_cep_ready(self, api):
        self._panel_token = api.register_capability_panel(
            "example.web_reader.main",
            plugin_id="example_web_reader",
            plugin=self,
            slot="understanding.web",
            secondary_slots=("models.search",),
            title="示例网页正文读取",
            subtitle="正文提取与缓存管理",
            icon="globe",
            priority=60,
            is_active=lambda: self._enabled,
            get_status=self._panel_status,
            settings_schema=[
                {"key": "enabled", "type": "bool", "label": "启用抓取", "default": True},
                {"key": "timeout_sec", "type": "int", "label": "超时（秒）", "min": 5, "max": 60, "default": 15},
            ],
            update_settings=self._update_safe_settings,
            actions=[{"id": "clear_cache", "label": "清空缓存", "icon": "trash-2"}],
            run_action=self._run_action,
            service_types=("web.fetch_article",),
            config_route="/#/extension/plugins",
        )
```

### 3. 通用无状态服务提供方：`companion.service-provider.v1`

通过 `api.register_service_provider(service_type, provider_id, *, plugin_id, plugin, display_name, handler, priority=50, timeout_seconds=12.0, is_active=None, metadata=None)` 注册无状态实用能力：

| 服务类型 (`service_type`) | 请求字典字段 | 响应字典字段 | 宿主行为与安全约定 |
|---|---|---|---|
| `web.fetch_article` | `url`, `max_chars`, `timeout_seconds`, `purpose` (`chat_link` / `news_enrich`), `render_js` | `ok`, `status` (`full` / `title_only` / `blocked` / `challenge` / `unsupported` / `error`), `title`, `content`, `final_url`, `source_tier`, `from_cache`, `reason` | 按 `(-priority, provider_id)` 调度；`content` 裁剪至 `<= 24000` 字、超时钳制 `<= 25s`；返回 `status in {"blocked", "challenge"}` 时宿主**硬停且不绕过**；失败/停用/超时自动回落宿主内置链路。 |
| `audio.transcribe` | `audio_bytes`, `mime_type`, `file_path`, `mode` (`simple` / `rich`), `purpose` (`mobile_moment` / `together_call`), `timeout_seconds` | `ok`, `transcript`, `rich_text`, `emotion`, `speaker`, `speed`, `ambient`, `summary`, `engine`, `model`, `fallback_used`, `from_cache`, `reason` | 按优先级调度；`transcript` / `rich_text` 裁剪至 `<= 8192` 字；用于手机动态语音与一起房间语音兜底，未注册或停用时自动回落 AstrBot 默认 STT。 |

- **双层授权边界**：涉及私聊数据的 `WindowGrants` 依然严格默认拒绝（Fail-Closed），可通过 `register_extension(..., display_name=...)` 声明展示名；无状态实用服务的 `ServiceGrants`（持久化于 `runtime_metadata` 的 `cep.service.v1:*`）对已安装并激活的插件默认开启，管理员可在「外部插件授权」或能力面板随时一键停用/重新启用并即刻生效。

## 声明式槽位配置、能力自省与热重载生命周期（CEP v2.5）

CEP v2.5 在 100% 保留 CEP v1 / v2 接口的前提下，将纯领域契约沉淀到 `companion_v2/cep/`（零 `astrbot` / `astrbot_host` 依赖），并新增四项增量原语：

1. **能力自省与版本协商**：调用 `api.capabilities_manifest()` 或 `api.negotiate_cep(client_versions=("cep.v2.5", "cep.v2"))` 获取宿主协议版本（`"2.5"`）、已挂载与预留配置槽位（`mounted_slots` / `reserved_slots`）以及运行时方法签名清单。
2. **跨模块设置贡献（`register_contribution` / `unregister_contribution`）与 `CapabilityPanelRegistry` 的职责划分**：
   - 既有 **`CapabilityPanelRegistry`（`companion.capability-panel.v1`）** 面向垂直能力页签与单能力运维面板（`understanding.*`、`models.*`、`action.capabilities`、`perception.external`），提供实时状态遥测（`get_status`）、快捷开关与受控运维动作（`actions` / `run_action`）。
   - 新增 **`CepContributionRegistry`（`register_contribution` / `unregister_contribution`）** 面向跨功能模块的配置插槽（`laya_center`、`smart_upgrade`、`performance_tuning`、`maintenance` 及预留的 `cottage_furniture`），支持 `bool`、`enum`、`select`、`number`、`text`、`tags` 纯 JSON 字段声明与统一敏感键过滤，并在后台聚合真实扩展健康诊断（`ready` / `needs_authorization` / `error` / `incompatible`）。两者共享相同的零幽灵原则与所有权鉴权边界，旧版 `register_capability_panel` 零破坏共存。
3. **原子热重载清理（`unregister_extension`）**：插件在 `terminate()` 中携带 `extension_token` 或 `plugin=self` 调用 `api.unregister_extension(extension_id, ...)`，可按精确 `owner_extension_id` 一次性原子清理插槽贡献、诊断记录、活动事件订阅、活动租约、主动能力、能力面板、服务提供者、上下文/网关/UI 卡片/移动端动作/媒体解析器与回滚键；绝不按字符串前缀误删其他扩展的资源。
4. **标准化活动事件总线（`publish_activity_event` / `subscribe_activity_events` / `list_active_activities`）**：在既有 `ExtensionEventBus`（`activity.interaction`）与 `ActivityLeaseRegistry` 之上提供纯领域 `ActivityEventBus` 生命周期视图（`start` / `update` / `end` 与自动过期清理），写入与订阅均受扩展所有权及 `role_activities.read` 窗口授权约束，并在运行中事件循环内安全调度异步订阅者。

### 统一决策、共享视觉缓存与角色生图代理（CEP v2.5 能力代理）

第三方扩展可以通过 `extension_api` 直接复用宿主已配置的决策模型池、共享视觉转述缓存与角色一致生图路由，无需重复配置 API 密钥或读写宿主数据库。全部公开方法均严格遵守 **纯 JSON 兼容 `dict` 契约** 与 **Fail-Closed 授权边界**（AstrBot Star 插件需在「陪伴小屋 → 外部插件授权」获得窗口级 `WindowGrants` 人工授权；非 Star 扩展需具备显式宿主授权范围）：

| 能力标识 (`capability`) | 公开方法（均返回纯 JSON 兼容 `dict`） | 核心输入与返回契约 |
|---|---|---|
| `decision.infer` | `await api.decision_infer(extension_id, extension_token, request, ...)` | 复用宿主 Laya / JEV / GD2 决策模型池（含自适应超时、按泳道熔断与 HTTP 413 渐进压缩重试）。`request` 包含 `head_id`、`prompt`/`system_prompt`、可选 `json_schema`、`timeout_seconds`（1–180s）、`lane`、`image_resolution` 与可选 `images`（最多 8 张，**仅允许有界内联 base64 `image/*` 光栅图**，单张 `<= 6 MiB`、总计 `<= 16 MiB`、像素 `<= 16 MP`，严禁传入 `http(s)://`/`file://` URL 或非图片块）。返回 `{schema_version, ok, parsed_json, raw_text, provider_used, latency_ms, degraded, error_code, error_detail, head_id}`。 |
| `media.vision.read` | `await api.lookup_vision_caption(extension_id, extension_token, request, ...)` | 按 `image_sha256`（或 `sha256`）/ `md5` / `message_id` 查询当前授权窗口内的共享视觉转述缓存与 `vision.caption.lookup` 协同响应（多图合写轮次不污染单图 `sha256` 键）。返回 `{schema_version, hit, caption, tags, asset_id, cached_at, source_model, sha256, md5, dhash64, thumb_path, caption_status, error_code, error_detail}`。 |
| `media.vision.write` | `await api.publish_vision_caption(extension_id, extension_token, payload, ...)` | 向当前授权窗口写入共享视觉转述并广播 `vision.caption.ready`（仅投递给同窗口且已获 `media.vision.read` 授权的已验证订阅者）。同范围 `overwrite=False` 去重命中时，仅对同时拥有 `media.vision.read` 权限的调用方返回已有 `result`。返回 `{ok, schema_version, deduped, deduplicated, stored, ...}`。 |
| `image.generate`（兼容别名 `media.image.generate`） | `await api.generate_role_image(extension_id, extension_token, request, ...)`<br>`api.list_image_routes(extension_id, extension_token, ...)` | 统一挂载宿主当前角色的 `base_identity` + `daily_outfit` 参考图与最多 8 张 `extra_references`，支持 `preferred_route`（`"auto"` / `"nai"` / `"official"` / 显式路由 ID）。`generate_role_image` 返回 `{schema_version, ok, image_path, route_used, refs_attached, error_code, artifact_id, status, model, retryable, error_detail}`（调用方随后可凭 `artifacts.read` 调用 `read_extension_artifact` 读取字节）；`list_image_routes` 返回 `{ok, schema_version, routes, default_route}`。 |

## 版本兼容与发布

- 将 API 版本检查作为启动时能力探测。遇到未知版本时不要猜测字段或回退到内部实现。
- 每个 `provider_id` 在一个宿主中应稳定且具备插件唯一性；不同插件不得争用相同 ID。提升 `priority` 会提高同一能力被选中的顺序，同优先级按 ID 确定顺序；每种能力只选择一个活动 Provider，不广播。
- 升级时保持现有记录可读，新增字段应可选或提供明确迁移；不要因 Provider 更新覆盖来源不同的记录。
- 发布说明应记录支持的 API 版本、权限范围、存储行为、数据迁移和删除方式。

提交扩展前，至少验证版本不匹配时可正常降级、注册/注销随插件生命周期工作、读取遵守身份范围、写入可幂等重放，以及 Provider 超时不会阻塞宿主。
