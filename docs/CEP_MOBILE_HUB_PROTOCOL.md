# CEP v1 移动端扩展协议

「我会永远陪着你」为 Android、iOS 和第三方插件提供共用的配对、鉴权与移动端网关。扩展可以注册动作、独立网关入口、媒体解析器或游戏 Provider。通过 `extension_api.capabilities()["cep_primitives"]` 检查当前宿主支持的接口，停用或热重载时凭注册令牌注销。

## 移动端动作

扩展可以将同步或异步处理函数注册为移动端动作。

```python
token = api.register_mobile_action(
    "video",
    "resolve_preview",
    handler=resolve_preview,  # async (payload: dict, *, auth_ctx: dict) -> dict
    description="解析视频摘要",
    timeout_seconds=15.0,
    is_active=lambda: self.enabled,
)
```

- HTTP 使用配对会话鉴权后，向 `POST /ext/<namespace>/<action>` 发送最多 256 KiB 的 JSON 对象。成功返回 `{"ok": true, "data": {"namespace": "video", "action": "resolve_preview", "result": {}}}`。
- 在已配对的 `/events/ws` 连接上，可以发送以下 JSON 对象。单条消息上限为 64 KiB。通过 `request_id` 对应请求和 `ext_action_result`，结果在 `data` 字段。收到动作时，网关会重新验证当前连接的配对会话。

```json
{"type": "ext_action", "request_id": "req-1", "namespace": "video", "action": "resolve_preview", "data": {}}
```

处理函数可以通过 `auth_ctx` 读取配对会话的 `user_id`、`device_id` 和 `platform`。执行超时返回 HTTP 504 或 WebSocket 错误码 `extension_action_timeout`。同步函数超时后仍可能完成正在执行的工作，有副作用的动作应自行识别重试。

## 外部媒体解析器

「一起看」接收 `resolve_media` 后，按优先级查找已注册的解析器。扩展从 `context` 取得 `session_id` 和 `user_id`。

```python
token = api.register_media_resolver(
    "my_media.video",
    namespace="my_media",
    description="解析媒体链接",
    can_handle=supports_media_url,
    resolve=resolve_media,  # async (url, *, context=None) -> dict | None
    priority=80,
    is_active=lambda: self.enabled,
    timeout_seconds=20.0,
)
```

结果至少提供 `source_url`。还可以提供 `source`、`audio_source_url`、`playback_mode`（`progressive` 或 `dash`）、`title`、`uploader`、`category`、`description`、`tags`、`duration`、`quality`、`quality_label`、`request_headers`、`subtitle_cues` 和 `subtitle_language`。所有外部解析器都跳过或失败时，宿主尝试原有的 B 站链接解析。

## 网关扩展与移动端目录

有独立 HTTP 或 WebSocket 服务的扩展可调用 `register_gateway_extension()`，并通过可选的 `mobile_manifest` 提供 `display_name`、`subtitle`、`icon`、`version`、`entry_path`、`ws_path` 和 `capabilities`。端点路径使用网关内的绝对路径。

已配对的客户端可通过 `GET /extensions` 读取活跃扩展。接入扩展后，同一目录也出现在 `GET /status` 的 `data.extensions` 中。

```json
{
  "ok": true,
  "data": {
    "cep_version": "cep.v1",
    "gateway_extensions": [{"namespace": "map", "prefix": "/map", "has_ws": true, "manifest": {}}],
    "actions": {"video": [{"action": "resolve_preview", "description": "解析视频摘要"}]},
    "media_resolvers": [{"provider_id": "my_media.video", "namespace": "my_media", "priority": 80}],
    "game_providers": [{"provider_id": "ext.games", "namespace": "ext"}]
  }
}
```

## 外部游戏 Provider

游戏插件先检查 `cep_primitives` 中的 `mobile_game_providers`，再调用 `register_mobile_game_provider(provider_id, provider, priority=50, is_active=...)`。Provider 实现 `mobile_status` 和 `mobile_create_room`，也可以实现 `mobile_rematch_room` 与 `local_base_url`。手机端 `/status` 聚合游戏目录，主网关代理房间 HTTP 和 WebSocket。停用或重载时调用 `unregister_mobile_game_provider(token)`。

## 实时事件

有活跃的网关入口、移动端动作、媒体解析器或游戏 Provider 的扩展可按命名空间推送。事件会经 `/events/ws` 发送给该用户的配对设备，事件名形如 `ext.video.media_suggested`。

```python
sent = api.push_mobile_event(user_id, "video", "media_suggested", {"title": "片段标题"})
```
