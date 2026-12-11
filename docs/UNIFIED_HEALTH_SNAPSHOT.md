# 跨平台通用健康快照协议（`POST /health/snapshot`）

本文档定义「我会永远陪着你」面向 **Apple 健康（由 iOS 端经 HealthKit 统一汇聚上报）、Android Health Connect、小米运动健康（Mi Fitness）、华为运动健康移动端、Samsung Health、Garmin 及自定义健康源** 的统一按天健康快照接入协议。

## 1. 设计原则

- **复用现有移动端网关（`6322` 端口）**：不新增监听端口，直接复用现有会话鉴权（`Authorization: Bearer` / `X-Companion-Mobile-Token`）、256KB 请求体上限与统一信封（`{ok, data}` / `{ok, message}`）。
- **物理隔离、不改华为云端链路**：数据落独立表 `<runtime.data_root>/extensions/reality/unified_health.db`（表 `health_daily`），不写华为 `health.db`，华为现有绑定与主动联系链路零改动。
- **身份唯一由令牌绑定决定**：请求体禁止携带 `user_id` / `uid` / `account_id` 等身份字段（出现直接返回 `403`）。
- **按天幂等 + 单调守卫**：唯一键 `(user_id, source, date)`；`captured_at` 小于已存值拒绝（`stale_captured_at`），相等幂等（`deduplicated: true`），更大覆盖；90 天滚动清理。
- **多源不叠加**：私聊上下文投影（`project_daily_health_context`）自动按最新 `captured_at` 选取单一最新来源，不将多个平台步数/睡眠叠加，且严格仅限已授权私聊窗口（永不进群聊）。

## 2. 端点与请求结构（`schema_version = 1`）

- 路径：`POST /health/snapshot`（自动兼容 `/astrbot_plugin_private_companion/mobile/health/snapshot`）
- 能力发现：`GET /health` 的 `data.features.health_snapshot == true`；`GET /status` 的 `data.capabilities.health_snapshot == true`。
- `source` 白名单：`healthkit` | `health_connect` | `mi_fitness` | `huawei_health` | `samsung_health` | `garmin` | `custom`。
- 必填顶层字段：`schema_version`（`1`）、`source`、`timezone`（IANA 时区）、`captured_at`（epoch 秒）、`days`（1–30 天数组）。
- 每日可选指标：`sleep`（`in_bed_min/asleep_min/deep_min/rem_min/awake_count/bedtime/waketime`）、`resting_hr`（20–250）、`hrv_sdnn_ms`（0–500）、`steps`（0–200000）、`active_energy_kcal`（0–20000）、`workouts[]`（`type/start/duration_sec/energy_kcal/distance_m`，最多 20 条/天）。

## 3. 响应与状态码

- `200`：`{"ok": true, "data": {"accepted": true|false, "days_written": N, "days_rejected": [...], "deduplicated": bool, "received_at": epoch}}`
- `401`：未授权 / 令牌失效
- `403`：请求体违规声明身份字段
- `422`：顶层结构错误或指标数值越界（如非法 `schema_version` / 未知 `source` / 非法时区 / `steps > 200000`）
- 逐日语义拒绝（`invalid_date` / `date_out_of_range` / `no_metrics` / `stale_captured_at` / `invalid_workout`）记录在 `days_rejected[]`，不影响同批次其他有效天。
