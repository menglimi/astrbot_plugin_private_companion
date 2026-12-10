# 第三方扩展开发规范

本文面向安装陪伴插件的第三方插件作者，说明可依赖的扩展入口、外部记忆接入方式与兼容要求。

## 扩展边界

第三方扩展以独立 AstrBot 插件运行，使用 AstrBot 支持的 Star 生命周期及宿主 API。陪伴插件不要求第三方继承其内部类、写入其 SQLite 表或复制内置模块目录。

目前本文覆盖的稳定第三方接口包括：

- 外部记忆 Provider：位于 `extension_api`，版本标识 `memory_provider_api_version == "companion.external-memory.v1"`；
- 只读角色上下文与主动投递状态：位于 `extension_api`，版本标识 `readonly_context_api_version == "companion.readonly-context.v1"`；
- 外部游戏扩展（如 `astrbot_plugin_game_companion`）：复用 CEP v1 `register_mobile_game_provider()` 注册表（未显式注册时按鸭子类型扫描已激活插件的 `star_cls` / `service` / `api` / `extension_api`）。

应先检查对应版本标识，再调用对应方法；未在本文或专门接口文档中列出的内部模块、注册表、HTTP 路由和数据库结构均不构成兼容承诺。随包内置的 Content、Image、Screen、Reality、Together、Live 是陪伴插件自身的模块管理单元，不是第三方注册扩展的通用入口；共同游玩（Game）已拆分为独立外部插件 `astrbot_plugin_game_companion`。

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

## 外部游戏扩展（CEP v1 `mobile_game_providers`）

共同游玩不再随陪伴插件本体内置。用户需单独安装并启用外部游戏插件（如 `astrbot_plugin_game_companion`）；宿主与移动网关统一复用 `astrbot_host.mobile_game.discover_external_game_provider()`：优先读取 CEP v1 `extension_bus.mobile_game_providers`，未显式注册时回退扫描已激活插件的 `star_cls`、`service`、`api`、`extension_api`（需同时提供 `mobile_status`、`mobile_create_room`，以及 `room_server` 或 `local_base_url()`），不导入其模块代码。

- **外部目录探测**：实现同步、零副作用的 `extension_api.companion_v2_status()`（`schema == "companion.provider-status.v1"`、`plugin_id`、`enabled: bool`、`runtime_ready: bool | None`），用于陪伴小屋展示安装与运行状态，不得触发启动 HTTP 房间服务或返回敏感信息。
- **移动端委派**：
  - `mobile_status([user_id], *, via_mobile_gateway=False) -> dict`：返回有界游戏目录（可选附带 `title` / `category` / `tags` / `icon` / `min_players` / `max_players` / `supports_lite_ui` 元数据）。
  - `async mobile_create_room(user_id, game_type, *, via_mobile_gateway=False, request_id=None) -> dict`：创建或复用该配对用户的 `/room/...` 房间并返回 `url`、`room_id`、`game_type`（网关会自动剥离旧客户端残留的 `native_v2:` 前缀并派发 CEP v1 `activity.interaction` 事件）。
  - `async mobile_rematch_room(user_id, room_id, *, force=False, via_mobile_gateway=False) -> dict`（可选）：仅在 `user_id` 所属房间作用域内重开对局，越权或不存在时抛出 `LookupError`。
  - `room_server.local_base_url` / `local_base_url() -> str`：房间服务运行中时提供本机回环监听地址（`127.0.0.1` / `localhost` / `::1`），供移动网关 `ext_game` 通道反代 `/room/`、`/api/room/`、`/assets/`。
- **群聊精简工具模式**：`astrbot_host/core_reply_tools.py` 保留 `game_companion_` 前缀的宿主工具，使群聊处于 `lean` 模式时仍可调用外部游戏伴侣的建房、联机与复盘检索工具。
- **单向角色只读接入**：外部游戏插件应通过 `companion.readonly-context.v1` 的 `get_role_context_snapshot()` 获取有界生活状态与 `role_profile.name`，不要注册 `register_memory_provider` 以免与外部记忆插件竞争唯一槽位。

## 版本兼容与发布

- 将 API 版本检查作为启动时能力探测。遇到未知版本时不要猜测字段或回退到内部实现。
- 每个 `provider_id` 在一个宿主中应稳定且具备插件唯一性；不同插件不得争用相同 ID。提升 `priority` 会提高同一能力被选中的顺序，同优先级按 ID 确定顺序；每种能力只选择一个活动 Provider，不广播。
- 升级时保持现有记录可读，新增字段应可选或提供明确迁移；不要因 Provider 更新覆盖来源不同的记录。
- 发布说明应记录支持的 API 版本、权限范围、存储行为、数据迁移和删除方式。

提交扩展前，至少验证版本不匹配时可正常降级、注册/注销随插件生命周期工作、读取遵守身份范围、写入可幂等重放，以及 Provider 超时不会阻塞宿主。
