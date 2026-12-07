# Changelog

## 0.3.1 - 2026-12-07

- 观察步骤的当前完成态与下一步 pending 改为单事务提交；schema 4 增加 `next_pending_id`、`previous_pending_id`、`run_id` 持久链接。
- completed 确认可沿链接幂等恢复；故障注入、重启、全新进程、重复/并发恢复、配置/记录变化均有确定性测试。
- 补两条按实际工具结果分支的合成模型路径：有失败读取详情与策略，无失败直接结束；断言工具结果进入下一次请求。
- 浏览器证据 manifest 版本改为读取包版本，避免版本漂移。

## 0.3.0 - 2026-12-07

- 完成检索评测领域：查询集/结果解析、recall、MRR、precision、逐查询失败样例与状态检查。
- 新增 SQLite v1→v3 迁移、记录版本、设置代际、AI 运行、待确认、观察工具历史。
- 新增判断、解释、生成、观察四项能力；本地规则与 BYOK 两种模式。
- 新增 BYOK AES-GCM 加密、Key 指纹、预览/确认、claim token、过期与每日预算。
- 新增检索评测专属多页 UI 与 1280/768/390/360 响应式布局。
- 新增端口/适配器/用例分层、CLI 完整入口、JUnit/lint/wheel/浏览器证据 CI。

## 0.1.0 - 2026-12-06

- 最小可运行切片：support-faq-v1、recall/MRR、SQLite、CLI demo、极简 HTTP 页面。
