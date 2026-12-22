---
name: companion-deployment
description: 在 AstrBot 私聊中为「我会永远陪着你 / Companion V2」答疑、查询配置、调整群聊回复频率或其他设置，生成待确认的修改建议。也用于部署升级、绑定 Bot/账号/角色窗口、选择对话或语音 Provider、首次引导、排查存储与启动异常、role_bindings=0、provider unavailable、路由歧义、TTS/STT 与模型输出上限报错。
---

# Companion V2 部署与配置指南

当你需要作为 Agent 协助用户安装、升级、配置或排查 `astrbot_plugin_private_companion` 插件时，请遵循本技能流程。

## 在私聊里答疑和调整现有配置

用户直接说“群聊回复太多了，帮我调低一点”或输入 `/陪伴 答疑 <问题>` 时，按下面的流程处理。仅在安装和部署时使用后面的引导问卷。

1. 用 `companion_v2_diagnostics_inspect` 查询配置。参数 `group_id` 是配置分组。默认目标 `role` 表示当前角色，`current_window` 在私聊中指这个私聊窗口。若用户只想改某个群，提醒单群覆盖的范围，别把单群请求扩大到整个角色。
2. 读本次报告的 `report_id` 和 `results[].details_json`。其中 `fields` 给出完整字段名、来源、类型及可见的 `value`。文字、名单和提示词可能单独标记为 `value_redacted`。即使 `application_state` 暂无运行采用记录，也可依据读到的配置值提议。只查询时直接回答。
3. 用户要求更改时，调用 `companion_v2_diagnostics_propose`。传入本次 `report_id`、仅含需要改动的完整字段和目标值的 `changes`、简短理由 `rationale`。只给了方向时，依据原值提议一小步。触发场景不明、数值已在边界或范围不符时，先问清相关的一点。
4. 收到 `pending` 后，告诉用户范围、调整前后的值和理由，原样给出 `confirm_command` 与 `cancel_command`。用户可发 `/陪伴 答疑确认` 看待审列表，再发 `/陪伴 答疑确认 <短码>` 或 `/陪伴 答疑取消 <短码>`。只有原私聊中的明确指令才能应用或取消。以保存回执为准，另查运行采用情况。过期或配置变化后重新检查。

### 示例：群聊少搭话

检查参数可用

```json
{"check":"configuration","group_id":"conversation.presentation","configuration_target":"role","field_ids":["group_talk_value","group_wakeup_enabled","group_wakeup_interest_probability","group_wakeup_cooldown_seconds"]}
```

- 自然搭话看 `group_talk_value`，范围 0 到 1。报告给出 `host_fallback` 时，按这个继承的宿主值计算。基础观察概率为活跃度的平方，后续还有触发判断和冷却。如果查到 0.35，可提议将 `changes` 设为 `{"conversation.presentation.group_talk_value":0.3}`，说明基础观察概率约从 12.25% 降到 9%。示例值只供说明，实际以报告为准。单群设置可以覆盖角色默认值。
- 命中兴趣词后的接话看 `group_wakeup_interest_probability`，例如 10% 传 0.1。未点名接话太密还可查看冷却秒数 `group_wakeup_cooldown_seconds`。保留点名回复与群唤醒，除非用户明确要求调整它们。

工具按需加载时，可用 `companion_tool_search` 查找并调用诊断工具。若只提供 `companion_v2_capability_dispatch`，以 `diagnostics.inspect` 或 `diagnostics.propose` 作 `action`，参数放入 `arguments`。工具缺失时检查私聊工具组「自检与诊断」。读取或写入被拒时，说明该目标所需的配置权限，避免绕过授权去改文件或数据库。

## 0. 部署前先向用户确认

本技能是交互式部署助手，而非无人值守自动安装器。在用户明确确认方案之前，**禁止**创建运行库、写入配置、迁移数据、安装依赖包、重载插件或重启 AstrBot。

你可以先执行**只读排查**：

- 读取当前 AstrBot 与插件版本号。
- 读取当前插件配置（自动脱敏所有密钥、口令与令牌）。
- 检查 `plugin_data/`、V2 运行时数据库以及现有目标绑定是否已存在。
- 阅读后端日志定位当前报错原因。
- 仅按 ID 与模型名列出已加载的对话 / TTS / STT Provider。

随后用精炼分组向用户提问（切勿一次性抛出 30 项冗长表单）：

1. **部署形态**
   - 单一私聊陪伴？
   - 多 Bot / 多账号，或多个私聊对象？
   - 是否需要启用群聊陪伴行为？
2. **身份映射**
   - 使用哪个平台、Bot 账号、用户账号与人格（Persona）？
   - 属于全新安装，还是带历史数据的升级？
3. **模型配置**
   - 对话回复使用哪一个已加载模型？
   - 记忆反思、主动联系、视觉理解、文生图与提示词润色分别使用哪个模型？
   - 是否需要配置备用（Fallback）Provider？
4. **语音能力**
   - 是否开启语音回复？
   - 优先 AstrBot TTS Provider、MiMo 音色克隆桥接回退，还是仅保留纯文字？
   - 是否需要语音转文字（STT）？
5. **主动联系**
   - 是否开启主动联系？
   - 期望的频率节奏、免打扰安静时段与每日上限？
6. **数据与备份**
   - 全新建立 V2 运行库，还是从 V1 / 6.x 迁入？
   - 插件数据目录应放在何处？
   - 迁移前是否需要先做备份？

如果用户没有明确偏好，请直接给出安全默认值并请用户做一次最终确认。**绝不要**静默代选付费模型、TTS 音色或破坏性迁移操作。

动手写入前，先展示简明变更计划：

```text
将修改：
- storage.path: ...
- multi_host.targets: 新增 ...
- persona/role: ...
- model.chat: ...
- voice: ...
保持不变：
- 现有运行库数据
- 既有人格配置
- 其他已装插件
需要重启后端：是 / 否
```

等待用户明确回复“确认 / 可以 / 执行”后再继续；如用户调整了某项选择，请先更新计划并再次确认。

提问模板与推荐默认档位请参阅 [references/intake.md](references/intake.md)。

## 核心原则

- 将插件代码目录视为**只读**：绝不要在 `plugins/` 目录下创建 V2 数据库、日志或运行时文件。
- 在执行任何结构性变更前，先备份插件配置文件与 V2 运行时数据库。
- AstrBot 运行期间不要直接手工修改在线 SQLite 数据库（除非用户明确要求修复并接受风险）。
- 绝不打印 API Key、管理密码、房间票据或私聊原文内容。
- 优先使用陪伴小屋 Dashboard API / 界面完成配置；直接查 SQL 仅限只读诊断。
- 修改代码或配置后，重载插件或重启后端，并核验运行状态后再向用户汇报成功。

## 1. 识别当前安装布局

先采集基础环境信息：

```text
AstrBot version
Plugin version
Plugin directory
AstrBot data directory
Plugin data directory
Runtime database path
```

典型 Docker / Linux 目录布局：

```text
/AstrBot/data/plugins/astrbot_plugin_private_companion
/AstrBot/data/plugin_data/astrbot_plugin_private_companion
/AstrBot/data/config/astrbot_plugin_private_companion_config.json
```

典型宿主机目录布局：

```text
<data>/plugins/astrbot_plugin_private_companion
<data>/plugin_data/astrbot_plugin_private_companion
<data>/config/astrbot_plugin_private_companion_config.json
```

V2 运行时数据库通常位于：

```text
<plugin_data>/companion-7/installations/<profile>/runtime/companion-v2.sqlite3
```

受支持的 AstrBot 版本起点为 `4.27.2`；请以实际安装的发行元数据为准，切勿凭经验假设。

## 2. 安全安装与升级步骤

1. 如发行说明要求，先暂停入站接管或停止 AstrBot。
2. 通过 AstrBot 插件安装器导入插件压缩包，或用发行包内容替换插件代码目录。
3. 保留现有的 `data/` 与 `plugin_data/` 目录。
4. 切勿将 V1 数据库直接复制到 V2 运行时目录，应走插件内置的显式旧版迁移流程。
5. 启动或重载后端并验证接口返回：

```text
GET /api/plug/astrbot_plugin_private_companion/host/status
```

预期返回：

```json
{"state": "running", "accepting": true}
```

若状态接口不可访问，请先检查 AstrBot 后端日志中的导入报错再重试。注意：插件热重载不会重新加载已经导入内存的 `companion_v2` 模块，涉及这些模块的代码更新需要重启后端。

## 3. 优先修复 `StoragePathError`

V2 明确拒绝将数据根目录建在插件代码目录内部。

请将 `storage.path` 指向独立数据目录的**父目录**，例如：

```json
"storage": {
  "path": "/AstrBot/data/plugin_data"
}
```

切勿指向插件代码目录：

```text
/AstrBot/data/plugins/astrbot_plugin_private_companion
```

不要重复拼接两遍插件名；确认 AstrBot 运行用户对该目录具备写权限后重启后端。

## 4. 绑定目标窗口与角色

最常见的启动失败并不是模型故障，而是缺少目标窗口 / 人格 / 角色映射。

检查插件配置中的 `multi_host` 字段：

- `targets`：每个私聊对象一条记录，包含 `platform_id`、`account_id`、`bot_id`、`participant_id`。
- `personas`：将 `bot_id` + `persona_id` 映射到对应的 `role_id`。
- `group_targets`：仅在需要启用群聊陪伴行为时配置。

绑定规则：

- 私聊目标必须填写实际对话对象的账号，不能误填成 Bot 自身账号。
- 同一个角色可以服务多个窗口，但每个窗口都必须具备确定的 `bot_id` 与 `role_id`。
- 清理已失效的测试目标或不再在线的旧账号目标。
- 若 `role_bindings` 仍为 `0`，请先核对 Bot、账号、人格与对象映射，不要盲目调整模型配置。
- 若同一用户存在多条 `conversation_routes` 记录，V2 会按平台 / Bot / 账号 / 对象 / 角色自动归并，并优先选取最新的非 `unopened-*` 记录。遇到 `acquaintance_route_required` 时切勿随手用 SQL 删行，先确认是否存在真实不同的多条路由。

## 5. 按任务分派模型路由，而非全站共用单一模型

请在陪伴小屋「模型与连接 → 功能模型」中按任务分别绑定：

- 对话回复（`conversation.reply`）
- 记忆事实整理（`memory.reflect`）
- 主动联系规划 / 写作 / 复核（`proactive.plan` / `proactive.compose` / `proactive.judge`）
- 文生图文案与提示词润色（`image.prompt_authoring`）
- 图片审核与视觉理解（`conversation.image_review` / `screen.interpretation`）
- Laya 决策模型（支持本地、SystemOne、OpenAI 兼容网关、Cloudflare Workers AI 与 `gemini-decision-1`）
- 其他后台维护任务

配置建议：

- 优先选择已加载且具备对应能力的 Provider；纯文本模型无法执行视觉识图任务。
- `model.max_output_tokens` 是默认任务输出预算，并非 Provider 的最大能力上限，不要用它去绕过 Provider 限制。
- 若某任务报 `model_output_limit`，请在产品上限内调高该任务输出预算，或改选声明上限更高的 Provider。
- 对于结构化后台任务，仅暴露 `text_chat` 的 Provider 可通过兼容通道运行，但不会启用 V2 工具循环。
- Anthropic 风格 Provider 不接收 OpenAI 的 `response_format`，V2 会走其专属结构化路径，切勿强行注入该字段。
- GPT-6 / GPT-5 / o 系列请求使用 `max_completion_tokens`；Responses API 使用 `max_output_tokens`。

切勿仅因某个 Provider 出现在 AstrBot 列表中就断言其可用，必须确认它已加载且出现在 V2 任务模型选择器中。

## 6. 按顺序完成首次引导

依次完成 8 个引导步骤：

1. 管理权限接入
2. 目标窗口绑定
3. 运行时配置初始化
4. 人格 / 角色档案确认
5. 模型路由配置
6. 语音（TTS）与语音识别（STT）
7. 主动联系策略
8. 端到端功能验收

注意：不要跳过主动联系测试所要求的真实私聊回合。测试流程拒绝伪造来源消息，请先在已绑定的私聊窗口发一条正常消息并等待 V2 回复，再刷新并执行主动消息测试。

## 7. 语音配置：优先 AstrBot TTS，次选 MiMo 桥接回退

首选路径是当前会话启用并选中的 AstrBot TTS Provider。

若无可用的 AstrBot TTS Provider，V2 可自动回退到已注册的 MiMo 音色克隆工具：

```text
mimo_tts_speak
```

启用该回退路径需同时满足：

- MiMo 插件已加载。
- 工具 `mimo_tts_speak` 已注册。
- 工具处理器可解析到暴露 `synthesize_text` 或 `text_to_speech` 的插件实例。

两条路径均不可用时，系统将安全回退为纯文字回复，避免把语音请求误发给任意未授权 Provider。

STT（语音识别）注意事项：

- 除了全局开关外，还必须检查 AstrBot 的**会话级** STT 开关。
- 缺少可用 Provider 时关闭语音输入，不会静默改派其他 Provider。
- 保留用户显式填写但暂不可用的 Provider ID，不要自动清空，以便前端明确提示真实原因。

## 8. 核验后再汇报

最低验收清单：

```text
host/status -> running / accepting=true
model task status -> 命中预期 Provider，无 model_provider_unavailable
setup guide -> 全部必填步骤已完成
one private chat -> 已记录真实 V2 回复
voice test -> 产出音频记录，或明确说明纯文字回退原因
```

汇报时务必包含以下五项：

- 修改了什么
- 在哪些文件 / 配置中修改
- 实际验证了哪些项目及结果
- 仍有哪些能力不可用及原因
- 是否仍需要重启后端

若问题根源在插件代码，请在源码树中修复并跑通对应单元测试，切勿只给运行目录打临时补丁作为永久方案。

## 常见故障速查表

| 现象 / 报错 | 首要排查项 |
|---|---|
| `StoragePathError` / `data_root` | `storage.path` 误指向了 `plugins/` 目录 |
| `setup_binding_missing` | `multi_host.targets` 或 `personas` 为空 |
| `host_provider_unavailable` | 所选模型在 AstrBot 中未加载 |
| `host_provider_changed` | 启动后 Provider 实例或配置被替换 |
| `role_bindings=0` | Bot / 账号 / 人格 / 对话对象映射有误，或探测未发现有效窗口 |
| `acquaintance_route_required` | 同一用户存在真实不同的多条 Bot / 账号 / 角色路由 |
| `model_output_limit` | 任务输出预算超过所选 Provider 声明上限 |
| `model_fallback_duplicate` | 备用模型与主模型相同；清空备用或换选其他 Provider |
| `tool_calls must be followed by tool messages` | 发往 Provider 前未执行工具调用历史修复 |
| `provider_request_failed` | 先排查上游 Provider / 协议报错，切勿误判为角色数据损坏 |
| TTS 不可用 | 依次排查会话级 AstrBot TTS 开关与 MiMo 工具桥接 |
| STT 不可用 | 排查会话级 STT 开关或显式指定的 STT Provider |
