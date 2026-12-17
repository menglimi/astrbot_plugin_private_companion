# 开发文档

> [!IMPORTANT]
> **使用前请先阅读 [陪伴插件 Wiki](https://vue.syuan.org)**　[首次配置](https://vue.syuan.org/guide/quick-start/) · [查找设置](https://vue.syuan.org/guide/config-location/) · [故障排查](https://vue.syuan.org/guide/troubleshooting/)

向主仓库提交贡献并请求合入，默认表示认可提交时的插件许可框架，并按该许可授权贡献。若希望独立选择许可，可以将功能做成单独的 AstrBot 插件，通过 CEP v2 与陪伴插件联动。[项目许可](../LICENSE) · [贡献指南](CONTRIBUTING.md) · [联动接口](extension-development.md)

## 插件贡献者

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
