# 上游同步记录

本 fork 只在 Telegram 上运行，因此不整体合并上游，而是按单元挑选（cherry-pick 或手工移植）。本文件记录每次同步对应的上游提交、取了什么、没取什么，供下次同步时只审查新增部分。

## 当前同步点

| 项 | 值 |
| --- | --- |
| 上游仓库 | `menglimi/astrbot_plugin_private_companion` |
| 已审查到的上游提交 | `7b005d0ade1e6c6076a383adba6cc201e2979dc4`（v7.6.3） |
| 上一次合并基点 | `6d8227113d852a606dc76f72cda8584a2f00f443`（7.5.3） |
| 上游标签 | `upstream-reviewed/v7.6.3`（指向上游 `7b005d0a`） |
| 本仓库标签 | `upstream-sync/v7.6.3`（指向合入本次同步的提交） |

下次同步只需审查：

```bash
git fetch upstream
git log --first-parent --oneline upstream-reviewed/v7.6.3..upstream/main
git diff --stat upstream-reviewed/v7.6.3 upstream/main
```

注意：本 fork 没有用 `git merge -s ours` 记录上游，所以 GitHub 上的“落后上游 N 个提交”计数仍会显示旧差距；以本文件和上面的标签为准。

## 规则

- 不取任何会导入以下模块的上游文件：`extension_bus`、`telegram_private_media`（本 fork 已删除）、`history_archive`、`asmr_adapters`、`windows_job_object`、`subprocess_kit`、`turn_semantics_bus`、`timezone_policy`、语音漂移桥（`synthesize_fishaudio_stream`）。
- 不改现有配置默认值；`segmentation.streaming_mode` 保持 `buffered`。
- 不同步 `pages/`（WebUI）。
- 每个单元一个提交；能干净 cherry-pick 的用 `-x`，其余在提交说明中注明 `ported from upstream <sha>`。

## v7.6.3 已取单元

| 范围 | 上游提交 | 内容 |
| --- | --- | --- |
| AstrBot 4.30.4 兼容 | 33f5f468（兼容部分）、bdee788a、8d09f82d（host_context）、f0b753e3、98698324（turn gate 部分） | 会话覆盖、活跃 runner 查找、`agent` 配置键、ChatRequestStat、RunnerEventPayload、done hook 防重入、跟进消息延后 |
| 回复链路 | ddb45b90、87e94cad（隐私部分）、fcf1f426（`is_definite_platform_rejection`）、cf27bc5d（投递守卫）、b7c91ec3、4bd271f1、1f027589、4a5e69a6（`_contains_token`）、839fb20e（delivery 移出事件循环） | 中断中的私聊跟进不丢；群聊不带私密周期/健康状态；Telegram 单次调用拒绝记为失败、多段仍为未知；工具中途发送不按最终回复分段 |
| 记忆 | 8d09f82d、b52e3d62、ac0b9c92、3eb3f713、fec6882b（仅 semantic.py）、33a82bd7、989352b6 | 反思修复不再卡死、过期提议不中断批次、陈旧开放回合按时老化、向量回填游标、日记热路径移出事件循环；未取召回投影 v4 |
| 主动与角色 | ea80c0a2（仅 worker_reaping.py）、5f4408d5、9202f841（driver_health）、b74951eb、33cb0f2e、ccd4e583（仅 outfit_events.py）、77906c28（仅 life/runtime.py） | 后台驱动故障隔离与自恢复、主动输出 JSON 容错、DST 问候窗口、日记 64 条链接上限、>5 MiB 穿搭图压缩、睡眠 tick 防重 |
| 功能 | 602ae981 + 811052fb、4784d33c（后端与聊天工具）、7faea485、3b155f68（仅后台超时回退条件） | 无说明文字的媒体进入历史；按约定暂停主动联系；状态停滞看门狗；后台任务超时切换备用模型 |
| 语音 | 0cca8c11（非 WebUI）、feaf5141、06c52d19、ea80c0a2（语音部分） | Breeze TTS Provider 与 `<pc_instr>` 整轮表演说明、FishAudio S1/S2/S3 提示、Markdown 结构保护、S3 Pro 连接池与回退 |

### 与上游行为不同之处

- **主动输出 JSON 容错更严格**：上游 b74951eb 用通用 SAP 修复，审查中发现它会把模型的 drop/skip 修复成 send（读取 `<think>` 中的示例、补全截断、取第一个候选等）。本 fork 的 `repair_decision_json` 只容忍开头一个推理块、包住整个答案的一个代码围栏和字符串外的尾逗号；其余情况一律不发。上游“散文中多个对象取决策对象”的测试用例在本 fork 改为期望拒绝。
- **按约定暂停主动联系**：上游只排除触发暂停的那一条消息；Telegram 连发会为每一条写观测行，本 fork 排除同一回合的所有输入，避免暂停立即失败或被自身连发解除。未取成员页“恢复约定”按钮（WebUI）。
- **Steering 不算失败**：8d09f82d 引入的失败观测会把 AstrBot 的 steering 抢占当作回复失败；本 fork 跳过 steering。
- **Telegram 拒绝分类**：`is_definite_platform_rejection` 对 Telegram 先按单次 Bot API 调用判断（`_telegram_refusal`），多段或超长文本仍记为未知。
- **`<pc_instr>` 清理**：上游会删除 Markdown 代码中引用的 `<pc_instr>`，未闭合时还会截掉回复余下部分，多行说明会泄露到可见文本；本 fork 跳过代码片段并整段移除多行说明。
- **Telegram 剧透**：上游改用 markdown-it 分段后会把 `||剧透||` 拆到多条气泡；本 fork 把成对的 `||…||` 视为不可拆分。
- **Breeze 创建**：现有 WebUI 创建 Breeze 时不带 `variant`，本 fork 回退到 cloud 模板；S3 Pro 连接池按事件循环弱引用缓存，并在克隆淘汰时关闭。

## v7.6.3 未取内容

| 内容 | 原因 |
| --- | --- |
| `history_archive`（30 天冷归档） | 会把 30 天前的回合、发送和观测从主库删除，且没有读回路径 |
| `streaming_mode` 默认改为 `incremental` | 改变 Telegram 回复分段方式 |
| CEP / `extension_bus` / `integration_registry` / 移动端与 reality 网关 / Laya | 插件总线与移动端，Telegram 不使用 |
| QQ 表情回应、多目标群回复、群成员名册 | QQ 专用，或在 Telegram 上只能列管理员且不支持话题 id |
| 私聊/群聊防抖重写、wire projection、回合压缩 | 会拆开 Telegram 转发连发，或对单用户无收益 |
| 关联账号、时区策略、soul profile、周课表、多槽衣柜、上游视频观看 | 与本 fork 的兴趣、衣柜、视频实现冲突，或依赖未取的子系统 |
| SQLite 性能改动、诊断与遥测、ASMR、语音漂移桥、渐进语音流 | 单用户规模无必要，或依赖未取模块 |
| `pages/` 全部改动 | 不同步 WebUI |

## 已知后续事项

- AstrBot 4.30 下 `_invoke_event_runner_abort` 把 stop 回调集合当成单个可调用对象，排队中的回合撤回不会触发；上游 52315755 已修复，未在本次范围内。
- `main.py` 在 agent 完成路径上连续调用两次 `followup_guard.finish_turn(event)`（本次之前已存在）。
- 原型 TTS Provider 自身的 S3 Pro 连接只在对象被回收时释放（AstrBot 关闭 Provider 时不会调用插件的关闭逻辑，上游相同）。
- 部分测试文件在 `main` 上已失败或超时（例如 `test_telegram_platform`、`test_telegram_quotes`、`test_telegram_media`、`test_core_reply_voice_authoring`），本次同步未改变这些失败。
