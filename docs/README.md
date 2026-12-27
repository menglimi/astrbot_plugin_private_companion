# 开发文档

> [!IMPORTANT]
> **使用前请先阅读 [陪伴插件 Wiki](https://vue.syuan.org)**　[首次配置](https://vue.syuan.org/guide/quick-start/) · [查找设置](https://vue.syuan.org/guide/config-location/) · [故障排查](https://vue.syuan.org/guide/troubleshooting/)

向主仓库提交贡献并请求合入，默认表示认可提交时的插件许可框架，并按该许可授权贡献。若希望独立选择许可，可以将功能做成单独的 AstrBot 插件，通过 CEP v2 与陪伴插件联动。[项目许可](../LICENSE) · [贡献指南](CONTRIBUTING.md) · [联动接口](extension-development.md)

## 插件贡献者

以下记录保留贡献者、贡献内容和后续集成依据，并区分原 PR 与后续实现的归属。

| 贡献者 | 贡献内容 | 后续记录 |
| --- | --- | --- |
| [QingFeng-CN](https://github.com/QingFeng-CN) | 表达规则可选自动采纳与负反馈冷却期 | [PR #1433](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1433) 未经 GitHub 合并；维护者据此在提交 `50b6b3c9` 调整并纳入 v7.6.4 |
| [mofei-114](https://github.com/mofei-114) | 活动时间、熟睡期间主动状态与约定回访延迟修复 | [PR #1435](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1435) 未经 GitHub 合并；相关改进在 v7.6.5 发布，并由后续 [PR #1456](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1456) 跟进 |
| [JosephTian876](https://github.com/JosephTian876) | 活动真实时序、熟睡状态与结构化约定回访的后续实现 | [PR #1456](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1456)，主分支合并提交 `130199de`，关联 #1435 |
| [QingFeng-CN](https://github.com/QingFeng-CN) | 中文口语节奏、情绪声学微调、语音标签兼容与通用语音扩展接口 | [PR #1575](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1575) 的原始提交 [`e90d9fe2`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/e90d9fe27845992c336565035d3570f29538d177)。本地集成时另行修正扩展授权、倍率保存、页面入口与音频回退。 |

- [贡献指南](CONTRIBUTING.md)介绍开发环境、目录边界、测试和提交要求。
- [仓库布局与依赖](REPOSITORY_LAYOUT.md)：模块职责、依赖方向、源文件和生成文件边界。
- [陪伴小屋前端说明](../pages/陪伴小屋/README.md)：Dashboard 页面源文件与界面开发约定。
- [开发者日志规范](DEVELOPER_LOGGING.md)：日志字段和调试信息边界。

## 第三方开发者

- [扩展开发规范](extension-development.md)：稳定接口范围、扩展生命周期、身份边界和兼容建议。
- [外部记忆 Provider 接口](external-memory-provider.md)：注册代码、读写/统计负载、归属和超时语义。

## 用户教程

- [服务余额配置](service-balance.md)：NewAPI、高级脚本、专用代理与原余额联系链路。
- [共享记忆配置教程](shared-memory-tutorial.md)：跨窗口记忆、用户窗口合并、外部记忆插件和跨窗口在场的区别与排障。

## 架构与排障

- [Agent 首次配置与数据迁移手册](AGENT_MIGRATION_AND_SETUP.md)：向导、只读预览、目标核对、导入回执与重载验证。
- [核心回复路径设计](V2_CORE_REPLY_PATH_DESIGN.md)：宿主回复链路与领域核心协作方式。
- [注册统一说明](REGISTRATION_UNIFICATION_20260925.md)：页面与插件注册边界。
- 其他 `docs/` 下的带日期文件多为阶段设计、审计或迁移记录；引用时请同时核对当前源码与 README 的当前流程。
