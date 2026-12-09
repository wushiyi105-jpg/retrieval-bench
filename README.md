# Retrieval Bench

用可重跑的查询集衡量检索召回与排序，把失败样例转成下一轮调整方案。

Retrieval Bench 是一个本地优先的检索评测工作台：录入 `qid | 查询 | 相关文档` 与实际的 `qid | 检索结果`，程序计算 recall、MRR、precision、命中率和失败样例；判断、解释、生成、观察四项 AI 能力围绕同一组指标工作。模型不能改写指标，只能解释指标、提出建议或读取已登记的工具结果；模型输出必须经用户查看并显式采纳，才进入正式“模型复核包”并随 JSON 导出。

## 现在能做什么

- 新建评测：数据集、检索方案说明、查询集、检索结果，保存到 SQLite。
- 逐查询明细：每条查询的 recall、RR、检索结果、缺失文档和排序位置。
- 检查项与状态：`healthy` / `needs_attention` / `critical`，以及覆盖率、recall 阈值、失败样例检查。
- 四项能力：
  - 判断：当前检索是否可用、风险、主要失败 qid、下一步。
  - 解释：recall/MRR 由哪些查询拉动，引用失败 qid，并列出不确定性。
  - 生成：可编辑的调优方案，保存到运行备注并随 JSON 导出。
  - 观察：按工具结果逐步选择 `list_failures`、`query_detail`、`policy` 或 `finish`。
- 模型复核包：四项能力的校验输出在运行详情页显式采纳后写入记录，包含 run ID、模型和输出；未采纳不进入正式记录。
- BYOK：OpenAI 兼容端点；预览页确认后才发送。Key 服务端加密，页面只显示指纹。
- 可回访：每条运行可导出完整 JSON，包含记录、AI 运行、已采纳模型复核包和从持久记录派生的模型请求事实。

## 快速开始

```bash
uv sync --extra dev
uv run python -m app.cli demo
uv run python -m app.cli serve --port 8080
```

打开 `http://127.0.0.1:8080`。数据默认在 `data/app.db`，可用 `--db` 或 `APP_DB` 指定。

```bash
uv run python -m app.cli list
uv run python -m app.cli show <record_id>
uv run python -m app.cli export <record_id> --out run.json
uv run python -m app.cli settings
```

## 指标口径

对每条查询：

- `recall = |相关文档 ∩ 检索结果| / |相关文档|`
- `RR = 1 / 首个相关文档的排名`，没有命中为 `0`
- `precision = |相关文档 ∩ 检索结果| / |检索结果|`

汇总取查询级平均。`failures` 是 `recall < 1` 的查询数。状态规则：

- 无失败 → `healthy`
- 有失败且平均 recall ≥ 0.5 → `needs_attention`
- 有失败且平均 recall < 0.5 → `critical`

这些值全部由 `app/domain.py` 的纯函数计算，模型输出不会回写它们。

## 页面

| 路径 | 用途 |
| --- | --- |
| `/` | 落地页 |
| `/app` | 工作台：状态统计、最近评测、AI 使用 |
| `/app/runs` | 评测记录列表与筛选 |
| `/app/runs/new` | 新建评测 |
| `/app/runs/{id}` | 逐查询明细、检查项、AI 助手、备注 |
| `/app/runs/{id}/export` | 完整 JSON 导出 |
| `/app/ai` | AI 运行记录 |
| `/app/ai/runs/{id}` | 单次 AI 输入输出 |
| `/app/ai/pending/{id}` | BYOK 发送前确认 |
| `/app/settings/ai` | 模型设置与 Key 指纹 |
| `/help` | 使用说明与边界 |
| `/api/health` | 健康检查 |

## BYOK 与安全边界

- 默认 `local` 模式只计算指标，不生成判断、解释、方案或观察结论；四项模型能力明确提示“模型未配置”。
- 切到 `byok` 后，判断/解释/生成先生成待确认请求；观察每一步都单独确认。
- 生成结果需在 AI 运行详情页点“采纳到正式记录”，才会写入记录的 `model_review` 并随 JSON 导出；空标题、空正文、空建议或无 qid 回指的输出会被拒绝。
- 观察步骤的完成态与下一步 pending 在同一 `BEGIN IMMEDIATE` 中提交；进程中断、重复或并发确认会沿持久链接恢复，不重复发送模型。
- 待确认请求绑定记录版本、评测快照、配置代际、Key 指纹和发送消息摘要；确认前任一变化都会作废。
- Key 使用 AES-GCM 加密保存，密钥文件默认在数据库同目录 `.retrieval-bench.key`，可用 `RETRIEVAL_BENCH_SECRET_KEY` 覆盖（32 字节 base64 或 hex）。
- 模型端点禁止重定向，响应上限 1 MiB，超时、HTTP 错误、空响应、非 JSON、缺 `choices` 都会显式失败。
- 导出中的 `boundary.model_request` 只从持久 run/pending 事实派生：没有请求、已收到 HTTP 响应、请求已发但响应未确认、无法确定分别表示；HTTP 200 后输出校验失败仍算已收到响应。提供方身份固定为 `unknown`，不能用 localhost 或当前设置倒推。
- 端点快照只保存 `scheme://host[:port]`，不导出 Key、认证头、userinfo、path、query 或 fragment；旧记录的未知事实不会被当前设置重写。
- 每日 BYOK 请求次数可配置上限，按 UTC 日期计数。

## 架构

```
app/domain.py       纯领域：校验、指标、状态、检查项、工具注册表
app/store.py        SQLite 记录、设置、待确认、AI 运行、原子 claim
app/migrations.py   v1→v5 版本化迁移
app/security.py     BYOK AES-GCM 存储
app/model.py        OpenAI 兼容最小客户端与收发事实
app/provenance.py   模型请求事实归一化、端点脱敏与导出摘要
app/ports.py        RetrievalStorePort / ModelGatewayPort
app/adapters.py     SQLite 与 HTTP 适配器
app/use_cases.py    创建、调优、保存备注用例
app/ai.py           四项能力、预览/确认、观察工具循环
app/ui.py           检索评测专属页面与响应式样式
app/server.py       HTTP 路由
app/cli.py          演示、列表、查看、导出、设置、启动
```

## 测试与 CI

```bash
uv run ruff check app tests scripts
uv run python -m unittest discover -s tests -v
```

CI 覆盖 lint、Python 3.10/3.12 JUnit、wheel 安装和 Playwright 浏览器证据。浏览器证据使用合成 OpenAI 兼容端点，不发送真实 Key、客户数据或真实模型请求。

## 明确边界

- 没有登录、身份认证、角色权限和多租户隔离。
- 没有完整 WCAG 审计、读屏实测和键盘全流程认证。
- 没有回执防篡改或第三方签名。
- 合成模型测试只证明协议与业务集成，不证明真实模型效果。
- 页面为单进程 SQLite 工作台，不是高并发生产服务。

当前版本 `0.3.3`，作者：shiyi · GitHub [@wushiyi105-jpg](https://github.com/wushiyi105-jpg) · 18384198104。
