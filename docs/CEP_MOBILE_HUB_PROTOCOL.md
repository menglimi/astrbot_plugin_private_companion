# CEP v1 陪伴中心化跨插件与移动端通信规范

本文档定义以「我会永远陪着你」（`astrbot_plugin_private_companion`）为核心枢纽，连接第三方联动插件（如陪伴地图 `map_companion`、刷视频插件 `video_watch`、游戏插件 `game_companion`）与跨端移动端（Android / iOS）的轻量级扩展通信接口。

## 1. 架构定位（Hub-and-Spoke，零硬编码依赖）

```text
Android / iOS 客户端
        │ (唯一入口: 6322 端口 + Bearer/Refresh/QR + /events/ws)
        ▼
astrbot_plugin_private_companion (MobileGateway + CEP v1 ExtensionBus)
   ├── register_gateway_extension()    -> /map/*, /video/* 等 HTTP/WS 统一鉴权反代
   ├── register_mobile_game_provider() -> 外部棋牌/桌游目录与建房接入（如 game_companion）
   ├── register_media_resolver()       -> 外部视频源解析接入（如 video_watch 解析 B 站/抖音）
   ├── push_mobile_event()             -> 向移动端 /events/ws 推送命名空间隔离的 ext.<ns>.<event>
   └── subscribe_event() / context_providers / ui_cards -> 事件总线、上下文与小屋卡片
```

- 宿主**不硬编码**任何第三方插件名、数据库或内部类。
- 未安装任何第三方插件时，所有注册表 O(1) 短路，零后台任务、零额外内存/提示词开销。
- 第三方插件通过 `extension_api.capabilities()["cep_primitives"]` 在运行时探测能力，热重载与停用时自动通过注册令牌注销。

## 2. 外部媒体解析器接口（`register_media_resolver`）

适用于 `astrbot_plugin_video_watch` 等视频理解/解析插件，使手机端「一起看」发送 `resolve_media` 时能复用其已登录 Cookie 与多平台解析能力，而无需把 Cookie 或解析逻辑复制到陪伴插件：

```python
token = api.register_media_resolver(
    "video_watch.bilibili",
    can_handle=lambda url: "bilibili.com" in url or "b23.tv" in url,
    resolve=my_async_resolve_fn,  # async (url, *, room_id="") -> dict | None
    priority=80,
    is_active=lambda: self.enabled,
    timeout_seconds=20.0,
)
```

返回字典至少包含 `source_url`；可选 `audio_source_url`、`playback_mode`（`progressive`/`dash`）、`title`、`duration`、`quality`、`quality_label`、`request_headers`、`subtitle_cues`。若返回 `None` 或抛出异常，宿主自动优雅回退到内置 `BilibiliMediaResolver`。

## 3. 外部游戏接入（`register_mobile_game_provider`）

游戏插件先检查 `extension_api.capabilities()["cep_primitives"]` 是否包含 `mobile_game_providers`，再将实现 `mobile_status` 和 `mobile_create_room` 的 Provider 注册到 `extension_api.register_mobile_game_provider(provider_id, provider, priority=50, is_active=...)`。可选实现 `mobile_rematch_room` 与 `local_base_url`。手机端 `/status` 聚合已注册 Provider 的游戏目录，建房和房间 HTTP/WS 由主网关代理。停用或重载时须通过 `unregister_mobile_game_provider(token)` 注销，宿主不扫描第三方插件模块或 Star 对象。

## 4. 命名空间隔离的移动端实时推送（`push_mobile_event`）

已注册活跃网关扩展（`namespace`）的第三方插件可调用：

```python
sent = api.push_mobile_event(user_id, "video", "media_suggested", {"title": "...", "url": "..."})
```

- 宿主自动校验 `namespace` 已注册且活跃，强制前缀 `ext.<namespace>.<event_type>` 防止伪造核心事件（如 `presence_update` / `auth_revoked`），并复用现有 `/events/ws` 长连接投递给已认证的移动端会话。
