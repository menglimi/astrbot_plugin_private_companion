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
| [QingFeng-CN](https://github.com/QingFeng-CN) | 中文口语节奏、情绪声学微调、语音标签兼容与通用语音扩展接口 | [PR #1575](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1575) 的原始提交 [`e90d9fe2`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/e90d9fe27845992c336565035d3570f29538d177)。v7.6.11 集成时另行修正扩展授权、倍率保存、页面入口与音频回退。[`298a9f79b`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/298a9f79b8b7e345146186920c472ada3c447f0e) |
| [JosephTian876](https://github.com/JosephTian876) | 流式分片与非托管回复的内部协议清理 | [PR #1578](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1578) 纳入 v7.6.11，保留原提交 [`3cfb8cf88`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/3cfb8cf88083797c49a3be268adda3f46b761613) |
| [JosephTian876](https://github.com/JosephTian876) | 跨平台记忆推送的机器人归属、跨窗上下文与分群设置 | [PR #1579](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1579) 纳入 v7.6.11，保留原提交 [`ae99a5956`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/ae99a59566fcb706e3d781577511d39ac3382270)、[`747355143`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/747355143220656220a74e172ce5fa5cc0b1bf8b) |
| [JosephTian876](https://github.com/JosephTian876) | 私聊窗口选择、外部扩展授权跳转与余韵权限说明 | [PR #1580](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1580) 纳入 v7.6.11，保留原提交 [`82cc0e7e7`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/82cc0e7e70ad141af9840db2cdb1b967f8e4b08f) |
| [JosephTian876](https://github.com/JosephTian876) | 配置密钥与代理草稿、脱敏提示和显式清除 | [PR #1581](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1581) 纳入 v7.6.11，保留原提交 [`66beecef0`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/66beecef05b2bd27859365880648d56fc873fb13)、[`8f7cb7484`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/8f7cb7484f6f78103671e254e923ca4543fa5a48) |
| [XINGCHINA2789](https://github.com/XINGCHINA2789) | 和风天气告警与地理编码的错误响应识别 | [PR #1582](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1582) 纳入 v7.6.11，保留原提交 [`b98d11ed9`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/b98d11ed9086eac5d25e3e995e6c3eed45d61f4c) |
| [XINGCHINA2789](https://github.com/XINGCHINA2789) | 移除小屋全局开关检索中无效的多账号配置项 | [PR #1583](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1583) 纳入 v7.6.11，保留原提交 [`f7ed8ff49`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/f7ed8ff4996ed57982657788ea7d48afeca70021) |
| [XINGCHINA2789](https://github.com/XINGCHINA2789) | 修正和风天气凭据的搜索别名 | [PR #1584](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1584) 纳入 v7.6.11，保留原提交 [`93d41e013`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/93d41e013b23d3ee160236a520c0d3a3c6a1c5f5) 和补齐页面指纹的更新提交 [`520d7ab34`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/520d7ab34953099e53a86efab46316dae06a01b8) |
| [RiderCat](https://github.com/RiderCat) | 定位陪伴地图依赖的 CEP v2 能力声明缺失 | [Issue #1576](https://github.com/menglimi/astrbot_plugin_private_companion/issues/1576) 问题反馈与复现，v7.6.11 修复提交 [`2fc65c5d1`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/2fc65c5d1569f31622abb0e970350444baf447f3) |
| [yazhou1zhongguo2-pixel](https://github.com/yazhou1zhongguo2-pixel) | 定位便签翻页游标与工具声明的类型不一致 | [Issue #1577](https://github.com/menglimi/astrbot_plugin_private_companion/issues/1577) 问题反馈与复现，v7.6.11 修复提交 [`2fc65c5d1`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/2fc65c5d1569f31622abb0e970350444baf447f3) |
| [QingFeng-CN](https://github.com/QingFeng-CN) | 可选的 QQ 语音条音频规格对齐 | [PR #1586](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1586) 纳入 v7.6.12，保留原提交 [`363075ff2`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/363075ff2561f12a4a7f69ff4373bed1bd912148) |
| [LoreHan64](https://github.com/LoreHan64) | Anthropic 后台任务结构化输出、缓存签名与无效结果校验 | [PR #1587](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1587) 纳入 v7.6.12，保留原提交 [`25dc90dcf`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/25dc90dcf119639769d5355e518b2cea931a0f89)、[`d1ba2b706`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/d1ba2b706d4693fe9f3989b3238853612ff3b36a)、[`c57412547`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/c5741254737f9361539638d713f52d65fbc9d158)、[`c93cfd176`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/c93cfd176c716a473d6bdee5d6df2edc6f1c8332)、[`53a57e0e4`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/53a57e0e46f12bbd9db67d19b4b524298a2318d2) |
| [RiderCat](https://github.com/RiderCat) | 定位首次打开生活挂历时缺少状态页面资源的问题 | [Issue #1588](https://github.com/menglimi/astrbot_plugin_private_companion/issues/1588) 问题反馈与复现，v7.6.12 修复提交 [`9d1999a8d`](https://github.com/menglimi/astrbot_plugin_private_companion/commit/9d1999a8ddf794e44d0665003f012c443529326c) |
| [XINGCHINA2789](https://github.com/XINGCHINA2789) | 天气与家居、直播状态、配置与语音、记忆、工具兼容、图片回执、日志脱敏和维护修复 | v7.6.13 根据 [PR #1597](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1597) 至 [#1631](https://github.com/menglimi/astrbot_plugin_private_companion/pull/1631) 逐项整合，调整家居调度、图片校验、向导和版本记录 |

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
