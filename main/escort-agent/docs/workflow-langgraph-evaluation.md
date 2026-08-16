# 本地 Agent 可视化编排与 LangGraph 评估

日期：2026-06-16

## 当前结论

第一版不引入 LangGraph，先使用本地 workflow registry + JSON 配置实现可视化和可编排。

原因是当前押运 Agent 的主链路仍是短路径、强确定性的请求响应：

- 二次确认
- 当前任务查询
- 押运状态意图
- 应急知识库
- 大模型兜底

这些节点现在只需要顺序、开关、关键词规则和预览 trace。引入 LangGraph 会带来额外运行时、状态模型和迁移成本，但短期收益有限。

## 已落地能力

- FastAPI 管理接口：`/admin/workflow`
- JSON 持久化配置：默认 `main/escort-agent/data/workflow.json`
- 节点编排：顺序调整、节点开关
- 规则编排：任务查询关键词、状态关键词、应急关键词
- 预览调试：默认 dry run，不提交业务状态、不调用外部知识库或 LLM
- 轨迹追踪：真实调用和预览调用都会写入 JSONL，可按设备、节点、关键词和调用类型查询
- 前端页面：`/agent-workflow`

## 继续本地实现的边界

继续使用本地 workflow 的前提：

- 节点数量保持在十几个以内
- 执行模型仍是单轮 first-match
- 不需要跨进程 checkpoint 恢复
- 不需要复杂循环、并行分支、多 Agent 协同
- 只需要管理端查看 trace 和修改规则

## 需要 LangGraph 的信号

出现以下任一情况，应重新评估并迁移到 LangGraph：

- 押运流程变成长时间运行，并要求服务重启后从中断点恢复
- 需要多 Agent 或多角色协同，例如调度 Agent、应急 Agent、任务 Agent 互相交接
- 需要循环计划、条件回跳、并行分支或复杂图状态
- 人工审核不只是简单二次确认，而是多处中断/恢复
- 需要统一状态快照、checkpoint、生产观测、图级调试或评估
- 要接入 LangSmith/Studio 这类图调试和观测能力

## 后续迁移路径

如果后续决定引入 LangGraph，建议不要推翻当前实现：

1. 保留当前节点 ID 和输入输出协议。
2. 将每个 handler 映射为 LangGraph node。
3. 将当前 `WorkflowConfigStore` 的节点顺序、开关和规则映射到 graph 构建配置。
4. 使用 LangGraph checkpointer 替代本地二次确认状态。
5. 前端继续消费现有 `/admin/workflow` 的 graph/trace 结构。

## 参考

- LangGraph overview: https://docs.langchain.com/oss/python/langgraph/overview
- LangGraph documentation: https://langchain-ai.github.io/langgraph/
