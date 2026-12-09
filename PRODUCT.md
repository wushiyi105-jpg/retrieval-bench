# Retrieval Bench 产品说明

版本：0.3.3

## 一句话

Retrieval Bench 用同一组 support-faq 查询集计算 recall/MRR，把逐查询失败样例、检查项、模型判断/解释/方案/观察和人工备注放在一个本地工作台里，并支持完整 JSON 回访。模型输出必须显式采纳才进入正式模型复核包。

## 已实现

### 业务闭环

- 新建评测：数据集、方案说明、查询集、检索结果。
- 纯函数计算：逐查询 recall、RR、precision、rank、missing；聚合 recall、MRR、precision、命中率、失败数。
- 状态与检查：`healthy` / `needs_attention` / `critical`；数据集、覆盖、recall、失败样例检查。
- 调优与备注：规则只生成明确标注的草稿；正式方案来自 BYOK 模型并需显式采纳，保存人工备注，导出完整 JSON。

### 四项 AI 能力

- 判断：verdict、risk、confidence、findings、missing、next_action。
- 解释：标题、正文、qid 引用、不确定性。
- 生成：标题、方案正文、逐 qid 建议；空标题/正文/建议或无 qid 回指会被拒绝。
- 观察：`list_failures` / `query_detail(qid)` / `policy` / `finish` 四个登记工具；BYOK 下每一步单独预览确认，工具结果写回历史后再生成下一步。上一步完成与下一步 pending 在同一事务提交，中断后可沿持久链接恢复。
- 正式模型复核包：四项能力的校验输出在 AI 运行详情页显式采纳后写入记录，含 run ID、模型、时间和完整输出；默认 local 只算指标，不生成伪造模型结果。
- 模型请求事实：导出从持久 run/pending 派生 `no_request`、`response_received`、`request_unconfirmed`、`unknown`，记录 HTTP 状态与非敏感端点 origin；HTTP 200 后输出校验失败仍算已收到响应。提供方身份固定 `unknown`，不因 localhost 或当前设置改动历史。

### 工程边界

- SQLite 版本化迁移 v1→v5，旧 `records` 表可升级；旧 run/pending 的收发事实保持 `unknown`。
- BYOK AES-GCM 加密；页面只显示 Key 指纹。
- 待确认绑定记录版本、评测快照、配置代际、Key 指纹、发送消息摘要；记录或配置变化会作废。
- 原子 claim token、并发确认拒绝、迟到结果不写入、过期 pending、每日请求上限。
- 观察步骤单事务提交当前完成与下一步 pending；completed 行通过 `next_pending_id` / `run_id` 幂等恢复，故障注入、重启、重复/并发恢复与配置/记录变化均有确定性测试。
- OpenAI 兼容客户端禁止重定向、1 MiB 响应上限、明确错误。
- 端口/适配器/用例分层；HTTP 处理器不直接依赖领域细节。
- 多页响应式工作台，覆盖 1280/768/390/360；键盘焦点样式。

## 页面清单

`/`、`/app`、`/app/runs`、`/app/runs/new`、`/app/runs/{id}`、`/app/runs/{id}/export`、`/app/ai`、`/app/ai/runs/{id}`、`/app/ai/pending/{id}`、`/app/settings/ai`、`/help`、`/api/health`。

## 验收证据

由 CI 生成并随任务报告交付：

- 同 SHA 五 job：lint、test 3.10、test 3.12、wheel、ui-evidence。
- 两版 JUnit：0 failures / 0 errors / 0 skipped。
- wheel 安装到源码树外并运行 `retrieval-bench --help`。
- 浏览器证据：落地页、工作台、新建、详情（1280/768/390/360）、设置、AI 记录、生成运行/模型复核、观察运行、待确认两步、键盘填写/创建、导出；manifest 记录哈希、字节、PNG 尺寸、local 400、合成模型调用数及导出 `model_request` 状态/HTTP 状态/端点 origin。

## 明确未实现

- 真实身份认证、角色权限、多租户。
- 完整 WCAG 审计、读屏实测、全流程键盘认证。
- 回执防篡改、第三方签名。
- 真实模型效果验证；CI 只使用合成 OpenAI 兼容响应。
- 高并发生产部署；当前是单进程 SQLite 工作台。

本版本是完整产品切片与工程证据，不等于 Codex 整体复核通过。
