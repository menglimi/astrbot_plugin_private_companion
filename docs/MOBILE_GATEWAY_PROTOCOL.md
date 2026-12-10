# 移动端统一网关协议与跨端（Android / iOS）接入规范

本文档定义「我会永远陪着你」（`astrbot_plugin_private_companion`）移动端网关（默认监听端口 `6322`）面向 **Android、iOS** 手机端的统一通信协议、扫码一键配对格式、公网 HTTPS / frp 反代接入要求与安全边界（注：watchOS 等穿戴附属端统一依托 iOS 端中继，不直接连接网关，服务端无需单独适配）。

## 1. 设计目标与边界

- **单一网关入口**：所有手机端与手表端能力统一经 `6322` 端口接入，客户端无需直连内部子服务端口（`together`、`game`、第三方 `CEP v1` 网关扩展均通过主网关统一鉴权与转发）。
- **向后兼容**：新增 `platform` 字段与 `supported_platforms` 声明均为**增量可选**，不破坏现有 Android 客户端与旧版状态文件。
- **跨平台合规（含 Apple ATS）**：
  - 局域网（RFC1918 / `.local`）与 Tailscale（`100.64.0.0/10`）允许 `http://`；
  - 公网接入（frp / Cloudflare Tunnel / Nginx 反代）推荐统一使用 **`https://`**（终止 TLS 于边缘/隧道侧，回源到本机 `127.0.0.1:6322` 明文 HTTP），避免 iOS 放开 `NSAllowsArbitraryLoads`。

## 2. 统一响应信封与鉴权

- 成功响应：`{"ok": true, "data": { ... }}`
- 失败响应：`{"ok": false, "message": "...", "code": "..."}`（HTTP 状态码承载大类：`400/401/403/404/409/413/422/429/503`）
- 会话令牌传递（二选一，推荐 Header）：
  - `Authorization: Bearer <session_token>`
  - `X-Companion-Mobile-Token: <session_token>`
- 长连接推送：`GET /events/ws`（支持 `ping/pong`、`request_presence` 与服务端事件推送）。

## 3. 跨端一键扫码配对协议（`companion://pair`）

宿主面板（陪伴小屋 → 移动端连接）通过 `POST /auth/qr-code` 签发 **120 秒短时效、单次消费** 的一次性码（**绝不暴露主 `pairing_token`**）：

```text
companion://pair?url=<primary_url>&code=<ephemeral_code>&urls=<u1>,<u2>,...&v=2&name=<role_name>
```

- `url`：主推荐地址（已配置 `mobile.public_base_url` 时优先为公网 HTTPS 地址，否则为 Tailscale / 局域网地址）。
- `urls`：最多 4 条有序候选地址（公网 HTTPS + Tailscale + 局域网），供客户端按 **局域网优先（150ms）+ 远程 HTTPS 兜底** 自动竞速切线。
- `code`：一次性交换码，客户端调用 `POST /auth/qr-redeem` 兑换 `session_token`（默认 7 天）与滑动轮换 `refresh_token`（30 天，含 RFC 6819 重放吊销保护）。

### 配对 / 刷新新增可选平台字段

`POST /pair`、`POST /auth/pair`、`POST /auth/qr-redeem`、`POST /auth/refresh` 均接受可选字段 `platform`（或别名 `client_platform`）：

| 值 | 规范化结果 | 默认设备显示名 |
|---|---|---|
| `android` / `android_native` | `android` | `陪伴终端 Android` |
| `ios` / `ios_native` / `iphone` / `ipad` | `ios` | `陪伴终端 iOS` |
| `desktop` / `web` | `desktop` / `web` | `陪伴桌面端` / `陪伴网页端` |

未传时默认回落 `android`，完全兼容旧客户端。`GET /auth/devices` 与面板「已连接设备」列表返回并展示每个设备的 `platform` 标识。

## 4. 反向代理与 frp（SakuraFrp / 自建 frpc / Nginx）接入规范

1. 在陪伴小屋移动端设置填写 `mobile.public_base_url` 为公网 **`https://`** 基址（不含尾部 `/`）。
2. frp / 反代回源至本机 `127.0.0.1:6322`（明文 HTTP）：
   - **必须**转发 `Host`、`X-Forwarded-Proto: https`、`X-Forwarded-Host` 及 WebSocket `Upgrade / Connection` 头；
   - SakuraFrp 场景应开启「自动 HTTPS」、**关闭**「反代至 HTTPS」（因本地 6322 为明文 HTTP）。
3. 网关的 `_mobile_external_origin()` 会优先使用 `mobile.public_base_url`，其次读取 `X-Forwarded-Proto` + `X-Forwarded-Host`，自动把 `/room/create`、`/game/room/create` 与扩展代理路径改写为客户端可达的公网 HTTPS Origin。

## 5. 与第三方联动插件的网关聚合

所有第三方联动插件（如陪伴地图、视频插件、游戏扩展）均通过 `extension_api.register_gateway_extension(...)` 把自己的路由前缀挂载到 `6322` 端口下，并自动出现在 `GET /health` 与 `GET /status` 的 `capabilities` / `features` 发现面中。详见 [第三方扩展开发规范](extension-development.md)。
