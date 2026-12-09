# Changelog

## 0.3.3 - 2026-12-09

- 修复 `RB-MC1`：删除导出中写死的 `boundary.real_model_sent=false`，模型请求事实改由持久化的 run/pending 记录派生。
- schema 5 为 `ai_runs` 与 `ai_pending` 增加 `transport`、`request_sent`、`response_received`、`http_status`、`endpoint_origin`、`response_at`；旧行保持 `unknown`，不按当前设置重写历史。
- 导出新增 `boundary.model_request`：区分 `no_request`、`response_received`、`request_unconfirmed`、`unknown`，并列出 HTTP 状态与非敏感端点 origin；提供方身份明确为 `unknown`。
- HTTP 200 后输出校验失败、HTTP 错误仍记为已收到响应；连接超时或无法确认是否发出时保持 `unknown`。
- 端点只保存 `scheme://host[:port]`，不导出 Key、认证头、userinfo、path、query 或 fragment；AI 运行输入中的请求端点也同步脱敏。
- 新增合成 HTTP 直证：无 run、有效响应、响应后解析失败、运行后修改设置、含秘密 URL 脱敏。

## 0.3.2 - 2026-12-09

- `local` 模式只保留指标计算，不再用确定性规则生成判断、解释、方案和观察；四项 AI 入口明确提示“模型未配置”。
- 新增正式“模型复核包”：BYOK 输出经 `parse_output` 校验后，由用户在 AI 运行详情页显式采纳，`Store.adopt_model_output` 在单事务内重核记录版本与 run 归属后写入记录并随 JSON 导出。
- 生成输出拒绝空标题、空正文、空建议或无 qid 回指的建议；判断要求下一步或实质发现；解释要求标题和正文；观察要求工具步骤和摘要。
- `snapshot` 纳入 `model_review`，采纳会改变请求摘要，未采纳输出不能冒充正式结果。
- 合成 UI 证据新增 local 入口 400、judge/explain/generate 确认与采纳、观察工具链与导出复核包校验。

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
