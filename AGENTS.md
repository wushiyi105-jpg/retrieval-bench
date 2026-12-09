# Agent notes

- 作者署名统一使用 `shiyi`，不要改成其他名字。
- 不提交真实 API Key、客户数据、真实模型响应或 `.env`。
- 领域指标只由 `app/domain.py` 计算；模型输出不得回写 recall/MRR。
- 改存储 schema 必须新增迁移版本，不修改已发布迁移；旧数据要能升级。
- BYOK 发送必须经过 pending 预览与确认；不要在 GET 或页面渲染时调用模型。
- 导出的模型请求事实只能来自持久 run/pending，不能把当前设置或 localhost 倒推成“未发送”；端点只存 `scheme://host[:port]`，不得导出 Key、认证头或含秘密完整 URL。
- `ruff check app tests scripts`、单元测试、`python -m app.cli demo` 必须通过。
- 不移动已发布 tag；内容变化发新版本号。
- UI 证据脚本只能使用临时数据库和合成端点，不发送真实模型请求。
