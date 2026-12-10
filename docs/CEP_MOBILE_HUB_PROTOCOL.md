# CEP v1 陪伴中心化跨插件与移动端通信规范

本文档定义以「我会永远陪着你」（`astrbot_plugin_private_companion`）为核心枢纽，连接任意生态插件（如陪伴地图 `map_companion`、刷视频插件 `video_watch`、游戏插件 `game_companion`、电脑陪伴 `pc_companion` 等）与跨端移动端（Android / iOS）的通用扩展通信接口。

## 1. 架构定位（Hub-and-Spoke，生态插件免重复造轮子）

```text
Android / iOS 客户端（仅配对一次，仅连一个 6322 网关入口）
        │  Bearer / Refresh / QR · GET /extensions · POST /ext/{ns}/{action} · /events/ws
        ▼
astrbot_plugin_private_companion (MobileGateway + CEP v1 ExtensionBus)
   ├── register_mobile_action()        -> 零端口轻量 RPC：POST /ext/{ns}/{action} + WS ext_action
   ├── register_gateway_extension()    -> 有独立 HTTP/WS 服务插件的统一鉴权反代（如 /map/*）+ mobile_manifest
   ├── register_media_resolver()       -> 外部视频源解析透传（如 video_watch 解析 B 站/抖音短链与高画质流）
   ├── register_mobile_game_provider() -> 外部棋牌/桌游目录与建房接入（如 game_companion）
   ├── push_mobile_event()             -> 向 /events/ws 推送命名空间隔离的实时事件 ext.<ns>.<event>
   ├── GET /extensions + /status       -> 客户端动态发现已安装生态扩展及其动作/入口元数据
   └── subscribe_event() / context_providers / ui_cards -> 事件总线、上下文与小屋卡片
```

- **零硬编码依赖**：宿主不硬编码任何第三方插件名、数据库或内部类；所有联动插件按需注册。
- **零额外端口与鉴权轮子**：没有独立 Web 服务器的生态插件，只需调用 `register_mobile_action()` + `push_mobile_event()`，即可自动获得移动端配对、Token 鉴权、frp/反向代理单通道穿透与实时双向推送能力。
- **O(1) 零开销空载**：未安装第三方扩展时，所有注册表 O(1) 短路，无后台轮询、无额外提示词或内存开销。
- **动态发现与热插拔**：生态插件通过 `extension_api.capabilities()["cep_primitives"]` 探测能力，卸载/热重载时凭注册令牌自动注销。

## 2. 轻量级移动端动作 RPC（`register_mobile_action`）

适用于无需自建 HTTP 服务器的生态插件（如 `video_watch`、`pc_companion`、自定义遥控/工具插件）：

```python
token = api.register_mobile_action(
    "video",
    "resolve_preview",
    handler=my_async_handler,   # async (payload: dict, *, auth_ctx: dict) -> dict
    description="解析视频摘要与播放链接",
    timeout_seconds=15.0,
    is_active=lambda: self.enabled,
)
```

- **HTTP 调用**：移动端向已鉴权的 `POST /ext/<namespace>/<action>` 发送 JSON 对象，网关统一完成鉴权、载荷校验（<= 256 KB）、超时保护，并将 `auth_ctx`（含 `user_id`、`device_id`、`platform`）传给扩展，返回标准信封 `{"ok": true, "data": {"namespace": ..., "action": ..., "result": ...}}`。
- **WebSocket 双向调用**：移动端亦可在已建立的 `/events/ws` 长连接上发送：
  ```json
  {"type": "ext_action", "request_id": "req-1", "namespace": "video", "action": "resolve_preview", "data": {"url": "..."}}
  ```
  网关异步分发后回推 `{"type": "ext_action_result", "request_id": "req-1", "namespace": "video", "action": "resolve_preview", "ok": true, "data": {...}}`。

## 3. 外部媒体解析器透传（`register_media_resolver`）

适用于 `astrbot_plugin_video_watch` 等视频理解/解析插件。手机端「一起看」发送 `resolve_media` 时，宿主先按优先级调用已注册的外部解析器，使「一起看」直接复用联动插件的短链展开、多平台（B 站/抖音等）解析、Cookie 与字幕能力，无需在陪伴插件重复实现：

```python
token = api.register_media_resolver(
    "video_watch.media",
    namespace="video_watch",
    description="B 站/抖音短链展开与播放流解析",
    can_handle=lambda url: any(h in url for h in ("bilibili.com", "b23.tv", "bili2233.cn", "douyin.com")),
    resolve=my_async_resolve_fn,  # async (url, *, context=None) -> dict | None
    priority=80,
    is_active=lambda: self.enabled,
    timeout_seconds=20.0,
)
```

- `context` 传入 `{"session_id": room_id, "user_id": user_id}`。
- 返回字典至少包含 `source_url`；可选 `source`（如 `bilibili`/`douyin`）、`audio_source_url`、`playback_mode`（`progressive`/`dash`）、`title`、`uploader`、`category`、`description`、`tags`、`duration`、`quality`、`quality_label`、`request_headers`、`subtitle_cues`、`subtitle_language`。
- 若返回 `None` 或抛出异常，宿主自动静默回退到内置 `BilibiliMediaResolver`。

## 4. 网关前缀反代与移动端声明（`register_gateway_extension`）

适用于自带独立 HTTP/WS 服务的生态插件（如 `astrbot_plugin_map_companion`）。在原有参数基础上新增可选 `mobile_manifest`（`display_name`、`subtitle`、`icon`、`version`、`entry_path`、`ws_path`、`capabilities`），通过 `GET /extensions` 与 `GET /status` 的 `extensions` 字段暴露给 Android / iOS 客户端动态发现。

## 5. 外部游戏接入（`register_mobile_game_provider`）

适用于 `astrbot_plugin_game_companion` 等游戏插件，实现 `mobile_status` 与 `mobile_create_room`（可选 `mobile_rematch_room`）并注册后，手机端大厅 `/status` 自动聚合其游戏目录并经主网关代理房间 HTTP/WS。

## 6. 命名空间隔离的实时推送（`push_mobile_event`）

任一已注册且处于活跃状态的生态扩展（通过网关反代、移动端动作 RPC、媒体解析器或游戏提供方之一注册其 `namespace`）均可调用：

```python
sent = api.push_mobile_event(user_id, "video", "media_suggested", {"title": "...", "url": "..."})
```

- 宿主强制校验该 `namespace` 已在活跃注册表中登记，并自动加上 `ext.<namespace>.<event_type>` 前缀，防止伪造核心事件（如 `presence_update` / `auth_revoked`），直接复用现有 `/events/ws` 长连接投递给已认证的移动端会话。

## 7. 移动端动态扩展目录（`GET /extensions`）

已鉴权移动端可请求 `GET /extensions`（或直接读取 `GET /status` 里的 `data.extensions`）获取当前活跃生态插件清单：

```json
{
  "ok": true,
  "data": {
    "cep_version": "cep.v1",
    "gateway_extensions": [{"namespace": "map", "prefix": "/map", "has_ws": true, "manifest": {...}}],
    "actions": {"video": [{"action": "resolve_preview", "description": "..."}]},
    "media_resolvers": [{"provider_id": "video_watch.media", "namespace": "video_watch", "priority": 80}],
    "game_providers": [{"provider_id": "ext.games", "namespace": "ext"}]
  }
}
```
