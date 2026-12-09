# AI 能力与核心模型参与

## 核心业务

用户粘贴查询集与实际检索结果，程序计算 recall、MRR、precision、命中率和失败样例；模型围绕同一组 qid 判断是否可用、解释指标来源、生成下一轮调优方案、按工具结果逐步观察。核心产物是记录中的“正式模型复核包”和随 JSON 导出的完整审计。

## 主路径

1. 新建评测：`/app/runs/new` → `POST /app/runs/create`，指标由 `app/domain.py` 纯函数计算。
2. 配置 BYOK：`/app/settings/ai`，保存 OpenAI 兼容 Base URL、模型名和 Key；Key 只显示指纹。
3. 发起能力：`POST /app/runs/{id}/ai/{judge|explain|generate|observe}`，生成待确认请求，不立即发送。
4. 用户确认：`POST /app/ai/pending/{id}/confirm`，校验记录快照、版本、配置代际、Key 指纹和发送摘要后才调用模型。
5. 输出校验：`app/ai.py:parse_output` 拒绝空判断、空解释、空标题/正文、空建议或无 qid 建议；观察只接受已登记工具。
6. 显式采纳：`POST /app/ai/runs/{id}/adopt` 调 `Store.adopt_model_output`，在同一事务内重核记录版本和 run 归属，写入 `record.result.model_review`。
7. 导出：`/app/runs/{id}/export` 包含记录、全部 AI run、模型复核包、边界声明，以及从持久 run/pending 派生的模型请求收发事实。

## 模型输入与输出

- 输入：数据集、方案说明、汇总指标、检查项、失败 qid 的查询/recall/RR/缺失项；观察额外带已登记工具列表和历史工具结果。
- 输出：judge 的 verdict/risk/confidence/findings/next_action；explain 的 title/body/citations/uncertainties；generate 的 title/body/suggestions；observe 的单步 action/args/reason。
- 进入正式产物：只有经 `parse_output` 校验并由用户采纳的输出才写入 `model_review`；AI run 本身始终保留完整输入输出，供审计回访。

## 规则边界

- recall、MRR、precision、命中率、状态和失败样例由程序计算，模型不能改写。
- 默认 `local` 只显示指标；判断、解释、生成、观察明确返回“模型未配置”，不生成规则冒充模型结果。
- `domain.act` 的确定性建议仅作为“规则草稿（非正式方案）”，不进入 `model_review`，也不随正式模型方案采纳。
- 数值、qid、工具名、每日请求上限和记录版本由程序硬校验；外发和破坏性动作不在本产品范围内。

## 配置与故障恢复

- 未配置模型：四项能力返回 400/明确错误，记录和导出仍可用，但 `model_review` 为空。
- 模型超时、HTTP 错误、空响应、非 JSON、缺 choices：pending 置 `failed`，不写 run；用户可重新预览。
- 空/无效模型输出：`parse_output` 抛错，pending 置 `failed`；不能采纳。
- 记录、配置或 Key 在确认前变化：pending 置 `stale`，不发送模型。
- 观察步骤：当前完成态与下一步 pending 同事务提交；重复确认、重启、全新进程和并发恢复沿持久链接返回同一目标，不重复发送。
- 采纳时记录版本变化：`adopt_model_output` 拒绝并提示刷新，不覆盖新记录。

## 证据边界

远端 CI 使用合成 OpenAI 兼容端点，从真实 Web 入口完成 judge/explain/generate 确认与采纳、观察工具链和 JSON 导出；不发送真实 Key 或真实模型请求。合成证据只证明协议、校验、采纳和导出集成，不证明真实模型效果。真实模型质量需用户用自己的 Key 验证。
