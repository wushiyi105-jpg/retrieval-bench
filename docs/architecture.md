# 架构与失败边界

## 分层

- `domain.py`：无 I/O 的检索评测规则。输入校验、指标、状态、检查项、工具注册表、快照与 digest。
- `store.py`：SQLite 持久化。记录、设置、AI 运行、待确认、原子 claim、版本条件更新。
- `ports.py` / `adapters.py`：存储与模型网关端口，SQLite/HTTP 适配器。
- `use_cases.py`：创建、调优、保存备注，供 HTTP 与后续入口复用。
- `ai.py`：能力编排。local 立即产出；BYOK 先生成 pending，确认后才调用模型。
- `ui.py` / `server.py`：页面与路由。
- `cli.py`：演示、查看、导出、启动。

## 一次 BYOK 确认

1. `ai.preview` 读取当前设置，生成 messages 与 request，写 `ai_pending`，不发送。
2. 用户在确认页核对端点、模型、消息。
3. `claim_pending` 在 `BEGIN IMMEDIATE` 中校验：pending 状态/过期、记录快照、记录版本、配置代际、Key 指纹、request/config/send digest、端点/模型/输出上限/超时、每日预算。
4. 状态从 `pending` 条件更新为 `running`，生成不可预测的 claim token。
5. 模型返回后，`_assert_claim_current` 再校验 claim token、配置摘要、记录版本。
6. 成功写 `ai_runs`，pending 置 `completed`；失败只对仍属于本次 claim 的 running 行写 `failed`；被替代写 `superseded`。

## 观察循环

每次只允许一个已登记工具。工具结果写入 `tool_history`，下一步 pending 绑定新的历史；最多 4 步。`finish` 产生最终 run。未登记工具在解析阶段拒绝；`query_detail` 的未知 qid 在执行阶段拒绝。

中间步骤不再分两次提交：`finish_pending_and_create_next` 在单个 `BEGIN IMMEDIATE` 中校验 claim、插入下一步 pending、把当前 pending 置 `completed` 并写入 `next_pending_id`。任一步失败整笔回滚，随后只把当前 claim 标 `failed`，不会留下“当前已完成但下一步不存在”的状态。最终步骤的 pending 写 `run_id`。已完成行可沿 `next_pending_id` / `run_id` 链恢复；重复确认、旧链接、新 Store、全新进程和并发恢复都返回同一目标，不再次发送模型。配置或记录版本在模型返回后变化时，原子提交拒绝，且不创建下一步。

合成模型测试覆盖两条路径：有失败时 `list_failures` → `query_detail` → `policy` → `finish`；无失败时 `list_failures` → `finish`。断言下一次请求的 `history` 确实带有上一次工具结果，未登记工具仍被拒绝。

## 已知边界

- 单进程 SQLite；没有跨进程队列或分布式锁。
- 没有登录/权限；页面上的操作者不是可信身份。
- 没有回执签名或防篡改。
- 观察循环的“按结果分支”由两条合成模型测试证明；真实模型是否遵守工具 schema 仍需实际验证。
- UI 只做了键盘焦点与响应式检查，没有完整 WCAG/读屏审计。
