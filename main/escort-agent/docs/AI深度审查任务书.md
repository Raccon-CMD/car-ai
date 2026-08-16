# AI 深度审查任务书：Escort Agent 总控规格说明

版本：v0.9  
日期：2026-06-19  
审查对象：`docs/总控规格说明.md`

## 1. 审查目标

请作为独立架构审查 AI，对《AI 押运员小助手 Agent 总控规格说明》进行深度审查。审查重点不是重写文档，而是发现规格中的风险、缺口、冲突、不可实施点、字段遗漏、函数遗漏、状态误标和第一阶段计划不清晰之处。

审查必须覆盖以下角度：

1. 数据中台/数据平台架构。
2. 数据安全和隐私边界。
3. 工程可实施性。
4. 缺失文档和接口材料。
5. 第一阶段计划和验收可行性。
6. 接口字段完整性。
7. 模块函数完整性。
8. 功能场景到函数字段的同步一致性。
9. 总控第 26 节功能模块函数字段执行卡是否可直接指导开发和验收。
10. 总控第 27 节全功能模块函数字段执行清单是否覆盖所有功能场景、模块函数族、字段读写责任和未完成缺口。

## 2. 已知项目背景

项目是一个 AI 押运员小助手 Agent：

- Agent 独立做成 Python FastAPI 服务。
- xiaozhi-server 负责设备连接、ASR、TTS、音频下发。
- Agent 负责押运业务逻辑、应急 RAG、任务状态二次确认、事件接口和后台播报。
- Agent 通过 OpenAI 兼容 `/v1/chat/completions` 接入 xiaozhi-server。
- 大模型使用 MiMo `mimo-v2.5-pro`。
- 应急知识库采用 RAG：先查询本地应急小卡或远程知识库，再交给 LLM 生成短语音话术。
- 车辆业务系统、GPS、驾驶时长、任务超时、工单和日志暂未完整接入，第一阶段只保留接口。

当前明确禁止：

- 不做偏航判断。
- 不做路线纠偏。
- 不做轨迹风险判断。
- 不让 LLM 编造应急处置方案。
- 不在没有二次确认时提交关键业务状态。

## 3. 审查输入材料

请审查以下材料：

```text
main/escort-agent/docs/总控规格说明.md
main/escort-agent/docs/开发审查协作TODO.md
main/escort-agent/docs/日志留存和审计策略.md
main/escort-agent/docs/RAG评测集说明.md
main/escort-agent/docs/故障降级方案.md
main/escort-agent/docs/第一阶段外部验收证据清单.md
main/escort-agent/README.md
main/escort-agent/escort_agent/main.py
main/escort-agent/escort_agent/schemas.py
main/escort-agent/escort_agent/settings.py
main/escort-agent/escort_agent/scenario_interfaces.py
main/escort-agent/escort_agent/workflow.py
main/escort-agent/escort_agent/knowledge.py
main/escort-agent/escort_agent/business.py
main/escort-agent/escort_agent/business_queue.py
main/escort-agent/escort_agent/broadcast.py
main/escort-agent/escort_agent/broadcast_scheduler.py
main/escort-agent/escort_agent/redis_streams.py
main/escort-agent/escort_agent/redis_stream_worker.py
main/escort-agent/escort_agent/redis_stream_auto_worker.py
main/escort-agent/escort_agent/redis_dead_letter_alert_worker.py
main/escort-agent/escort_agent/alerts.py
main/escort-agent/escort_agent/alert_receipts.py
main/escort-agent/escort_agent/confirmation.py
main/escort-agent/escort_agent/llm.py
main/escort-agent/escort_agent/http_client.py
main/escort-agent/escort_agent/data_safety.py
main/escort-agent/tests/test_core.py
main/escort-agent/scripts/build_disposal_cards_index.py
main/escort-agent/scripts/business_api_smoke.py
main/escort-agent/scripts/remote_kb_smoke.py
main/escort-agent/scripts/create_acceptance_evidence_template.py
main/escort-agent/scripts/collect_local_acceptance_baseline.py
main/escort-agent/scripts/verify_acceptance_evidence.py
main/escort-agent/escort_agent/config_validation.py
main/escort-agent/escort_agent/event_security.py
main/xiaozhi-server/core/api/agent_speak_handler.py
main/xiaozhi-server/plugins_func/functions/escort_agent.py
```

如果只能审查一份材料，请优先审查：

```text
main/escort-agent/docs/总控规格说明.md
```

如果具备多文件审查能力，请同时审查：

```text
main/escort-agent/docs/开发审查协作TODO.md
```

其中必须优先审查以下章节：

```text
第 11 节：API 接口详细规格
第 13 节：模块与函数清单
第 14 节：功能场景到模块/函数/字段映射
第 20 节：第一阶段任务拆解到函数字段
第 21 节：Pydantic 请求模型字段全集
第 22 节：函数级字段总索引
第 23 节：AI 审查同步要求
第 24 节：开发执行级函数字段清单
第 25 节：代码级全量函数字段索引
第 26 节：功能模块函数字段执行卡
第 27 节：全功能模块函数字段执行清单
```

## 4. 审查规则

审查时请遵守：

- 不要假设车辆业务系统已经接入。
- 不要把预留接口当成已完成业务能力。
- 不要建议加入偏航、路线纠偏、轨迹风险判断。
- 不要要求 LLM 直接生成应急处置事实。
- 不要输出或要求收集 API Key、JWT、Token 等敏感信息。
- 所有问题都要尽量定位到文档章节或接口范围。
- 结论必须区分“必须修改”“建议修改”“后续阶段考虑”。

## 5. 审查维度

### 5.1 数据中台/数据平台架构审查

请重点检查：

- 是否明确了数据源：小智语音、车辆业务系统、GPS、任务系统、知识库、日志系统。
- 是否定义了核心主键：`device_id`、`vehicle_id`、`task_id`、`biz_serial_no`、UN 号。
- 是否需要统一事件模型，例如任务事件、位置事件、疲劳事件、异常事件、日志事件。
- 是否需要数据字典和字段口径。
- 是否需要幂等策略，尤其是 Webhook 重复投递、状态重复确认、工单重复创建。
- 是否需要事件时间、接收时间、处理时间的区分。
- 是否需要数据血缘：RAG 回答引用了哪张小卡、哪个字段、哪个版本。
- 是否需要知识库版本管理和小卡索引刷新机制。
- 是否需要 Redis Streams、消息队列或事件存储的阶段性方案。

请指出规格中哪些数据平台能力已经描述，哪些缺失，哪些可以后续阶段补。

### 5.2 数据安全和隐私审查

请重点检查：

- 数据分类是否足够：设备、车辆、任务、司机个人信息、定位、知识库、密钥、日志。
- LLM 输入边界是否足够清楚。
- RAG 上下文是否可能混入敏感数据。
- trace 和日志脱敏策略是否足够。
- API 鉴权、后台接口权限、服务间调用权限是否缺失。
- Token/JWT 是否有泄漏风险。
- 是否需要日志留存周期、删除策略和审计策略。
- `docs/日志留存和审计策略.md` 是否准确区分本地 trace/outbox 与生产审计闭环。
- 是否需要最小权限、IP 白名单、内网访问、TLS 要求。
- 是否需要对 `/admin/*`、`/logs`、`/vehicle-events/*` 做权限分级。

请特别判断：第一阶段是否存在“为了调试方便而过度记录敏感数据”的风险。

### 5.3 工程可实施性审查

请重点检查：

- 分层是否清晰：设备层、xiaozhi-server、Agent、业务系统、数据层。
- API 是否足够稳定，预留接口返回结构是否适合后续扩展。
- 状态确认是否需要持久化，而不是仅内存存储。
- 流式输出和确定性业务回复是否需要不同超时策略。
- 后台语音下发是否需要队列、优先级、去重和重试。
- 车辆事件 Webhook 是否需要签名验证、幂等键和重放保护。
- 任务状态机是否需要明确合法流转顺序。
- 异常上报多轮追问字段清单是否已经覆盖异常类型、位置、人员伤亡、车辆可移动、起火、冒烟、泄漏、描述和业务流水。
- 任务超时和疲劳驾驶是否需要调度器。
- 单元测试、集成测试和端到端测试是否覆盖验收标准。

请指出哪些实现风险会阻塞第一阶段验收，哪些可以排到第二阶段。

### 5.4 缺失文档审查

请检查是否缺少以下文档：

- 车辆业务系统 API 文档。
- 任务状态机文档。
- 事件字典和 Webhook 协议。
- 数据字典和字段映射。
- RAG 知识库字段映射说明。
- 小卡索引构建和刷新说明。
- 安全设计说明。
- 部署运维说明。
- 环境变量说明。
- 日志和审计说明。
- 测试用例和验收用例。
- 故障降级方案。
- 权限和鉴权方案。

请给出缺失文档优先级：P0、P1、P2。

### 5.5 第一阶段计划审查

请检查第一阶段交付物是否：

- 范围足够小。
- 验收标准可测试。
- 没有把预留接口包装成已完成能力。
- 没有依赖尚未提供的业务系统接口。
- 能在没有 GPS、没有 Redis、没有工单系统的情况下独立验收。
- 对应急 RAG 有明确质量标准。
- 对二次确认有明确误触发防护。
- 对 xiaozhi 接入有明确验收方式。

请判断第一阶段是否应该调整范围、拆分里程碑，或增加验收用例。

## 6. 基础输出内容要求

本节是基础审查内容域，不是最终章节编号。最终审查报告必须按第 27 节“最终审查报告统一输出结构”排序；本节与第 19、23、25.6、26.5 节中的模板若出现章节编号冲突，以第 27 节为唯一输出编号。审查 AI 不得同时输出两套章节编号，也不得因为本节模板较早而省略第 27 节要求的接口字段、模块函数、功能场景、字段治理、任务同步矩阵和外部验收证据审查。

基础审查报告必须覆盖以下内容域：

```markdown
# 审查报告：Escort Agent 总控规格说明

## 1. 总体结论

- 结论：通过 / 有条件通过 / 不通过
- 最大风险：
- 最应优先补充的材料：

## 2. 关键问题列表

| 优先级 | 问题 | 影响 | 建议 | 对应章节 |
|---|---|---|---|---|
| P0 |  |  |  |  |
| P1 |  |  |  |  |
| P2 |  |  |  |  |

## 3. 数据中台/数据平台架构审查

## 4. 数据安全审查

## 5. 工程可实施性审查

## 6. 缺失文档清单

## 7. 第一阶段计划审查

## 8. 禁止事项一致性检查

## 9. 建议修改后的第一阶段边界

## 10. 需要项目方回答的问题

## 11. 外部验收证据审查

| 证据包 | 必填文件 | 字段完整性 | 结论 | 误报风险 | 缺口 |
|---|---|---|---|---|---|
| 车辆业务系统 |  | 完整/缺失/不适用 | pass/partial/failed/not_applicable |  |  |
| xiaozhi 真实设备 |  | 完整/缺失/不适用 | pass/partial/failed/not_applicable |  |  |
| 外部告警平台 |  | 完整/缺失/不适用 | pass/partial/failed/not_applicable |  |  |
| 业务库队列 ACK |  | 完整/缺失/不适用 | pass/partial/failed/not_applicable |  |  |
| 远程知识库 |  | 完整/缺失/不适用 | pass/partial/failed/not_applicable |  |  |
```

## 7. 优先级定义

| 优先级 | 定义 |
|---|---|
| P0 | 不解决会导致第一阶段不能安全验收或方向错误 |
| P1 | 不解决会导致后续接入风险高、返工大 |
| P2 | 建议补充，但不阻塞第一阶段 |
| P3 | 表述优化或后续阶段建议 |

## 8. 审查评分建议

请从 1 到 5 分给出评分：

| 维度 | 分数 | 说明 |
|---|---:|---|
| 业务边界清晰度 |  |  |
| 数据安全完整性 |  |  |
| 数据平台架构完整性 |  |  |
| 工程可实施性 |  |  |
| 第一阶段可验收性 |  |  |
| 禁止事项一致性 |  |  |

## 9. 特别关注点

请重点审查以下问题：

1. 预留接口是否会让业务方误以为功能已完成。
2. 应急 RAG 是否足够强调“只基于知识库事实”。
3. 任务状态二次确认是否足够防止 ASR 误识别。
4. 日志和 trace 是否会记录敏感数据。
5. 第一阶段是否缺少车辆业务系统 API 文档仍能验收。
6. 是否需要在总控规格中加入更严格的接口鉴权要求。
7. 是否需要定义统一事件模型和幂等键规范。
8. 是否需要明确知识库版本和小卡来源。

## 10. 审查交付标准

审查报告必须做到：

- 能直接指导项目方修改规格说明。
- 能明确区分第一阶段必须补、后续阶段再补。
- 能指出文档中模糊、冲突、风险较高的描述。
- 不引入已明确禁止的功能范围。
- 不暴露任何密钥、JWT、Token。

## 11. 逐接口字段审查任务

请对《总控规格说明》第 11 节和第 21 节逐接口审查，检查每个接口和请求模型是否至少说明了：

- 入口路径。
- HTTP 方法。
- 处理函数名。
- 请求模型名。
- 每个请求字段的类型、必填性、默认值和业务含义。
- 每个请求字段的敏感级别、LLM 边界、幂等/日志责任。
- 响应字段和错误场景。
- 当前实现状态和第一阶段验收方式。
- 当前实现状态：已实现、部分实现、接口已预留、未实现、不做。
- 安全注意事项。
- 第一阶段验收方式。

必须审查的接口：

```text
GET  /health
POST /v1/chat/completions
POST /vehicle-events
POST /vehicle-events/location
POST /vehicle-events/fatigue
POST /vehicle-events/task-time
POST /vehicle-events/emergency-triage
POST /emergency/triage
POST /logs
POST /admin/speech
GET  /admin/broadcasts
POST /admin/broadcasts/retry
GET  /admin/broadcasts/scheduler
GET  /admin/redis-streams/scheduler
GET  /admin/redis-streams/dead-letter-alerts/scheduler
POST /admin/redis-streams/dead-letter-alerts/process
POST /admin/redis-streams/dead-letters/decision
POST /admin/alerts/receipts
GET  /admin/alerts/receipts
POST /admin/redis-streams/broadcast/process
POST /admin/redis-streams/events/process
POST /admin/redis-streams/logs/process
POST /knowledge/query
POST /tools/task-status/prepare
POST /tools/confirm
GET  /admin/workflow
PUT  /admin/workflow
POST /admin/workflow/reset
POST /admin/workflow/preview
GET  /admin/workflow/traces
GET  /admin/workflow/traces/{trace_id}
GET  /admin/config/validation
```

审查重点：

- `reserved` 接口是否明确 HTTP 200 与业务体 `code=202` 的区别，并明确 `dispatch=false`，避免业务误解为已执行。
- `/v1/chat/completions` 的 `metadata` 字段是否有安全边界。
- `/admin/*` 和 `/logs` 是否缺少鉴权要求。
- `/admin/config/validation?profile=prod` 是否能把生产关键缺项标记为 error。
- `/admin/config/validation?profile=prod` 是否在 `ESCORT_AGENT_DEPLOYMENT_MODE=multi` 且未配置 Redis 共享状态时返回 `shared_state_backend` error；`business` 共享状态后端是否仍被标为预留且不能通过生产门禁；Redis 后端缺 URL、Stream 名称、消费者组或消费者名时是否返回 `redis_streams` error。
- `/vehicle-events*` 的 HMAC 签名、重放窗口、SQLite/Redis 持久幂等是否足够；无 `event_id/biz_serial_no` 时是否仍明确无重复保护，业务库幂等仍待后续。
- `/admin/speech` 和 `/vehicle-events` 是否已经进入 SQLite/Redis 播报 outbox，是否按 `biz_serial_no/event_id` 去重，是否有手动重试入口。
- `RedisBroadcastOutbox` 是否覆盖 record、serial、lock key；enqueue 是否用 Lua 原子写 serial+record 并处理孤儿 serial；派发领取锁是否用 `SET NX EX`；是否仍准确标注它只是共享 outbox，不等同 Redis Streams worker 或业务库队列闭环。
- `/admin/speech`、`/vehicle-events`、`/logs` 是否在 Redis 后端启用时发布到对应 Stream；`RedisStreamsPublisher` 的消费、ACK、死信、stale pending 重领、按 ID 读取死信和人工审批重放/拒绝是否仍是底层原语；`RedisStreamWorker` 是否对播报/事件/日志流提供手动 worker 和内部 ACK 处理链路；`RedisStreamAutoWorker` 是否默认关闭、启用时要求 Redis 共享状态、只代表当前进程后台 task；`RedisDeadLetterAlertWorker` 是否只处理基础死信告警日志和可选 Webhook 通知；`/admin/alerts/receipts` 是否只记录外部送达/人工响应回调；人工死信审批接口和回执接口是否明确不等于自动重放、外部平台真实联调、业务补偿闭环或业务库队列闭环。
- `AlertNotifier` 是否只在 `ESCORT_ALERT_WEBHOOK_URL` 配置后发送脱敏死信告警；未配置时是否返回 `alert_result.status=disabled` 且不阻塞 ACK；通知 HTTP 失败或异常时是否让死信保持 pending 等待重试；Webhook token 是否不会进入日志、trace 或业务 payload；`AlertReceiptStore` 是否对回执文本和 payload 脱敏后落 SQLite/内存，并由 `/admin/alerts/receipts` 写 `alert_receipt_recorded` 业务日志。
- `/admin/speech` 是否在入队和设备预检前拒绝明显敏感播报文本，例如凭证、手机号、身份证号；拒绝日志是否脱敏且不触发设备播报。
- `/admin/speech` 是否在配置 xiaozhi 后调用设备状态接口做在线/TTS 就绪预检；离线、TTS 未就绪、状态查询失败时是否不写 outbox，并写清这只是预检，不是播报完成回执。
- `/admin/broadcasts/retry` 是否代表 outbox 手动重试，`/admin/broadcasts/scheduler` 是否只代表当前进程内播报 outbox 自动调度 task；`/admin/redis-streams/broadcast/process`、`/admin/redis-streams/events/process`、`/admin/redis-streams/logs/process` 是否只代表手动 Stream worker；`/admin/redis-streams/scheduler` 是否只代表当前进程内 Redis Stream 自动 worker 状态；`/admin/redis-streams/dead-letter-alerts/scheduler` 和 `/admin/redis-streams/dead-letter-alerts/process` 是否只代表基础死信告警日志和可选 Webhook 通知；`/admin/redis-streams/dead-letters/decision` 是否只代表人工批准重放或拒绝指定死信，不得被误写成自动重放、外部平台送达/人工响应或业务库队列闭环。
- `/tools/task-status/prepare` 是否明确状态枚举。
- `/tools/confirm` 是否明确 SQLite pending TTL、已完成流水保留时间和多实例限制。

## 12. 模块函数清单审查任务

请对《总控规格说明》第 13 节和第 22 节逐模块审查，判断文档是否覆盖当前代码中的主要类、函数、输入字段、输出字段、外部副作用和职责。

必须审查的模块：

```text
escort_agent/main.py
escort_agent/schemas.py
escort_agent/settings.py
escort_agent/business.py
escort_agent/business_queue.py
escort_agent/broadcast.py
escort_agent/broadcast_scheduler.py
escort_agent/redis_streams.py
escort_agent/redis_stream_worker.py
escort_agent/redis_stream_auto_worker.py
escort_agent/redis_dead_letter_alert_worker.py
escort_agent/alerts.py
escort_agent/alert_receipts.py
escort_agent/knowledge.py
escort_agent/workflow.py
escort_agent/confirmation.py
escort_agent/llm.py
escort_agent/http_client.py
escort_agent/data_safety.py
escort_agent/scenario_interfaces.py
escort_agent/chat_service.py
escort_agent/config_validation.py
escort_agent/event_security.py
scripts/build_disposal_cards_index.py
scripts/business_api_smoke.py
scripts/remote_kb_smoke.py
scripts/create_acceptance_evidence_template.py
scripts/collect_local_acceptance_baseline.py
scripts/verify_acceptance_evidence.py
xiaozhi-server/core/api/agent_speak_handler.py
xiaozhi-server/plugins_func/functions/escort_agent.py
```

审查每个模块时，请检查：

- 模块职责是否准确。
- 函数输入、输出、状态是否准确。
- 函数输入字段、输出字段是否能追到 Pydantic 模型、Settings、pending action、workflow result 或外部接口。
- 公共函数和关键内部 helper 是否遗漏。
- 是否把“函数已存在”误写成“业务已完成”。
- 是否有外部副作用没有标注。
- 是否有安全敏感逻辑没有标注。

特别注意：

- `BusinessService.create_exception()` 已被异常上报工作流调用，但车辆业务系统真实工单 API、后台通知、附件、升级策略和业务日志仍未闭环；不得误判为异常工单业务已完成。
- `BusinessService.current_task()`、`current_task_status()` 和 `update_status()` 有接口封装，但车辆业务系统未接，不得误判为已完成。
- `BusinessApiContractTest` 只能证明当前任务、状态更新、异常工单、业务日志的 HTTP 封装契约，不能被误判为真实业务系统联调完成。
- `scripts/business_api_smoke.py` 只能作为契约级/准真实联调辅助；必须审查默认只读、变更类显式开关、队列显式开关、repeat 显式开关、状态回读显式开关、业务 ID 显式开关、报告脱敏、默认隐藏响应 data、`--include-response-data` 扩展脱敏、`--output` 受控保存和输出口径；状态回读必须记录初始状态，初始已是目标状态不得误判为本次更新成功；`--require-business-ids` 必须只在 `--include-mutating` 下有效且无 mutating 时失败但不 POST，只校验异常工单、业务日志和已显式启用队列的响应 ID，不要求状态更新返回 ID；缺 ID 必须失败，`driver.id`、`vehicle.id`、`route.id`、`trajectory.id`、`gps.id`、`location.id` 等嵌套对象 ID 不得算业务 ID；报告里的 `business_id_value` 只能作为受控联调证据，不得公开流转；不得把 smoke 通过误写成生产业务闭环、落库审计闭环、业务幂等闭环或队列消费 ACK。
- `scripts/remote_kb_smoke.py` 只能作为受控联调证据采集辅助；必须分别审查 direct `remote_kb_only` 和 Agent `agent_rag` 两种模式。direct 模式必须强制绕过本地小卡索引，记录 `mode=remote_kb_only`、`knowledge_request_method/path`、`request_method/request_path/remote_response_code/local_index_bypassed/agent_endpoint=not_called/rag_chain_status=remote_kb_only/llm_model=not_called/smoke_status=ok`，只能证明远程 KB 连通和来源，允许作为 `single_integration` 单项证据，但不得支撑 `first_phase result=pass`。Agent 模式必须调用 Agent `/knowledge/query`，记录 `mode=agent_rag`、`agent_request_method/path`、`agent_http_status`、`agent_response_code`、`remote_response_code`、`knowledge_source`、`local_index_bypassed`、`knowledge_request_method/path`、`rag_context_chars`、`require_llm_rag`、`llm_model`、`rag_chain_status`、`smoke_status`；只有 `/knowledge/query` 返回 `rag=true`、HTTP/业务码成功、Agent 响应显式 `knowledge_source=remote`、Agent 响应显式 `local_index_bypassed=true`、`knowledge_request_method/path` 非空、`sources` 非空、`rag_context_chars>0`、`require_llm_rag=true` 且 `llm_model` 是真实模型名时，才能写为 `full_agent_rag`。审查 AI 必须确认 smoke 脚本没有从 raw 记录、sources 文本或本地小卡字段推断远程来源；缺少显式来源字段时应为 `agent_trace_incomplete`。`agent_kb_without_llm`、`agent_empty_context`、`agent_trace_incomplete`、`llm_model=not_called/unknown/空值`、本地小卡、sources 为空、远程失败、HTTP 200 但无来源、或报告含 token/personCode/手机号/精确位置时必须标问题。必须同时审查 `--auth-scheme/--auth-header` 与 `ESCORT_KB_AUTH_SCHEME/ESCORT_KB_AUTH_HEADER` 只控制鉴权格式和头名，不能把 token/JWT 写进头名、报告、日志或文档。该脚本不写 manifest，不改 `checks/signoff/result/open_risks`，不得把 smoke 通过误写成第一阶段 pass。
- `scripts/create_acceptance_evidence_template.py` 只能创建 `pending` 证据包模板；必须审查 `first_phase` 默认包含业务、设备、告警、远程 KB 模板但不包含队列 ACK，单项联调必须显式 `--include-*`，生成的 manifest/result/signoff/checks 不得是 pass，模板文件不得包含真实 token/JWT/手机号/身份证/精确定位或真实业务数据；模板通过校验器最多只能是 `partial`，不得被写成验收完成。
- `scripts/collect_local_acceptance_baseline.py` 只能采集本地基线；必须审查它只运行本地单测、compileall、禁止项扫描、Markdown 结构检查和证据包校验，只写 `security-scan.md` 与 `manifest.security_scan_result`，不调用车辆业务系统、小智设备或远程知识库，不调用 `business_api_smoke.py`，不改 `checks/signoff/result/open_risks`，不把校验器 `partial` 或命令 exit 0 误写成外部验收 pass，stdout 必须脱敏。若使用 `--skip-xiaozhi` 或 `--skip-verifier`，`local_baseline_status/security_scan_result.status/report.status` 必须是 `partial`；禁止项扫描只允许纯否定/约束上下文，含“但/已实现/启用/支持”等矛盾语义必须失败。
- `scripts/verify_acceptance_evidence.py` 只能作为证据包结构、条件文件、三方签收、pass 声明、最低字段、字段值语义、remote KB/Agent RAG 链路矩阵和脱敏扫描校验工具；必须审查 `manifest.json` 必填字段、`acceptance_scope=first_phase/single_integration`、`security-scan.md` 常驻必填、业务回读/设备实播/告警回执/队列 ACK/远程 KB 的条件必填文件、任一外部 check 标 `pass` 时即使 `manifest.result=pending/partial` 也要校验证据内容、`result=pass` 门禁、三方签收 `signed_by_role/signed_at`、第一阶段 pass 与单项联调 pass 的区分、`readback_status == target_status`、证据字段必须是可解析真实值且不能把字段说明表、`是/pass 必填/状态回读必填` 等说明性单元格当证据、设备 `agent_response_code/device_status_before/outbox_record_id/xiaozhi_speak_result/heard_on_device/playback_receipt/retry_evidence`、Agent 成功码、设备显式 `online=true` 且 `tts_ready=true`，缺 ready 字段不得通过、`heard_on_device` 肯定值、`playback_receipt` 自动回执或人工听到/现场验收说明、告警 `dead_letter_stream/dead_letter_message_id/alert_id/alert_webhook_result/external_delivery_ref/receipt_payload/human_response/dead_letter_decision/replay_or_ack_result` 非空非否定、webhook 成功码或成功状态、receipt payload 成功码或正向状态、Agent 响应显式来源字段落到 `remote-kb.md` 后的 `knowledge_source=remote` 与 `local_index_bypassed=true`、`mode`、`knowledge_request_method/path`、`auth_scheme/auth_header` 非空且不含 token 值、`remote_response_code/agent_http_status/agent_response_code` 成功码、`smoke_status=ok`、`remote_kb_only` 与 `agent_rag` 的合法 `agent_endpoint/rag_chain_status/llm_model` 组合、`first_phase result=pass` 必须拒绝 `remote_kb_only` 并要求 `full_agent_rag`、`full_agent_rag` 必须有 `rag_context_chars>0`、Agent 请求字段、`require_llm_rag=true` 和真实模型名、占位文件拒绝、超大未扫描文本拒绝、路径逃逸拒绝、敏感明文检测和退出码；不得把校验器 `pass` 误写成外部事实自动成立，也不得允许缺外部证据、缺最低字段、字段值否定、字段说明表复制、占位证据、非法 RAG 状态矩阵或含敏感明文的证据包通过。
- `scenario_interfaces.py` 只能是占位，不得被审查为真实功能完成。
- `ConfirmationStore` 默认 SQLite 持久化 pending 和已完成流水；`RedisConfirmationStore` 在 Redis 后端下共享 pending 和 completed serial，但业务库确认表和真实集群压测仍未完成。
- `EventIdempotencyStore` 默认 SQLite 持久化幂等 key；`RedisEventIdempotencyStore` 在 Redis 后端下用 `SET NX EX` 共享带键事件幂等，但无 `event_id/biz_serial_no` 的事件仍无重复保护，业务库幂等仍未完成。
- `config_validation.py` 会检查路径可写性，存在创建和删除探针文件的副作用。
- `data_safety.py` 是 trace 脱敏和 RAG prompt allowlist 的核心边界，必须核对实际 workflow 是否全部调用。
- xiaozhi-server 插件工具与 FastAPI Agent 是两套入口，必须审查是否存在重复提交状态、重复建单或配置不一致风险。

## 13. 字段字典审查任务

请重点审查字段级规格是否足够支持后续开发。

### 13.1 API 请求字段

检查以下请求模型字段是否完整、类型是否合理、是否缺少说明：

```text
ChatMessage
ChatCompletionRequest
VehicleEvent
LocationReminderRequest
FatigueReminderRequest
TaskTimeReminderRequest
EmergencyTriageRequest
EscortLogRequest
AdminSpeechRequest
KnowledgeQueryRequest
TaskStatusPrepareRequest
ConfirmationRequest
BroadcastRetryRequest
RedisStreamProcessRequest
RedisDeadLetterDecisionRequest
AlertReceiptRequest
WorkflowUpdateRequest
WorkflowPreviewRequest
```

### 13.2 内部结构字段

检查以下内部结构是否定义清楚：

- reserved response。
- Pending Action。
- Exception Event。
- Workflow Result。
- Workflow Trace Record。
- Trace Step。
- Broadcast Record。
- Scheduler Status。
- Event Idempotency。
- Redis Stream Message。
- Redis Dead Letter Record。
- Redis Dead Letter Decision Marker。
- Business Queue Body。
- Alert Receipt Row。
- Config Validation Check。
- escalation_hint。
- LLM payload。
- 知识库抽取结果。

必须逐项核对《总控规格说明》第 21.1 节“内部结构字段全集”，判断字段来源、用途、安全/治理、当前状态是否与代码一致。若代码中已有内部结构但第 21.1 节未覆盖，标 P1；若字段状态把单实例 SQLite 能力误写为生产多实例能力，标 P0。

### 13.3 枚举和字典

检查以下枚举是否足够：

- `STATUS_LABELS` 状态枚举。
- `event_type` 建议枚举。
- RAG `event_type`。
- `query_type`。
- `escalation_hint.level`。
- 确认词和取消词。

请指出哪些字段需要增加：

- 字段来源。
- 数据敏感级别。
- 是否允许进入 LLM。
- 是否必须落业务日志。
- 是否作为幂等键。
- 是否需要脱敏。

### 13.4 字段治理审查任务

请逐项审查《总控规格说明》第 14.2 节“关键字段治理表”，判断每个字段是否已经明确：

- 所属接口或模块。
- 敏感级别。
- 是否允许进入 LLM。
- 是否作为幂等键。
- 是否必须落业务日志。
- 脱敏、禁止透传或 allowlist 规则。

请同步审查《总控规格说明》第 21.2 节“配置字段全集”：

- 是否覆盖 `settings.py` 中所有 `Settings` 字段。
- 是否明确每个配置对应的环境变量、默认值或默认策略。
- 是否把 token、API key、JWT、secret 标成敏感并禁止进入日志、trace、LLM。
- 是否把车辆业务 API、xiaozhi、Redis/业务库、生产多实例能力的实现状态写准确。
- 是否明确生产部署中 `ESCORT_AGENT_API_TOKEN`、外部 token 和 Webhook secret 的配置边界。
- 是否覆盖 `ESCORT_AGENT_DEPLOYMENT_MODE`、`ESCORT_SHARED_STATE_BACKEND`、`ESCORT_REDIS_URL`、`ESCORT_REDIS_STREAM_EVENTS`、`ESCORT_REDIS_STREAM_BROADCAST`、`ESCORT_REDIS_STREAM_LOGS`、`ESCORT_REDIS_CONSUMER_GROUP`、`ESCORT_REDIS_CONSUMER_NAME`、`ESCORT_REDIS_CONSUMER_GROUP_START_ID`、`ESCORT_REDIS_DEAD_LETTER_SUFFIX`、`ESCORT_REDIS_STREAM_AUTO_WORKER_*`、`ESCORT_REDIS_DEAD_LETTER_ALERT_*`、`ESCORT_ALERT_WEBHOOK_URL`、`ESCORT_ALERT_WEBHOOK_TOKEN`、`ESCORT_ALERT_WEBHOOK_AUTH_SCHEME`、`ESCORT_ALERT_WEBHOOK_TIMEOUT`、`ESCORT_ALERT_RECEIPT_STORE`、`ESCORT_BUSINESS_QUEUE_ENABLED`、`ESCORT_BUSINESS_QUEUE_PATH`、`ESCORT_BUSINESS_QUEUE_TIMEOUT`。
- 是否明确多实例已完成配置门禁、Redis confirmation/event idempotency/broadcast outbox 共享状态、Redis 发布端、底层消费原语、播报/事件/日志流手动 worker 和内部 ACK 处理链路、可配置自动后台 worker、基础死信告警 worker和可选 Webhook 通知，但不能把 Redis Streams、Webhook 调用或业务库队列误报为完整生产闭环。
- 是否明确 `RedisStreamsPublisher` 已覆盖事件/播报/日志发布端、消费者组创建、消费、ACK、死信、stale pending 重领、按 ID 读取死信和人工审批重放/拒绝基础能力；`RedisStreamWorker` 覆盖播报/事件/日志流手动处理；`RedisStreamAutoWorker` 覆盖当前进程自动轮询；`RedisDeadLetterAlertWorker` 覆盖基础死信告警日志处理；`AlertNotifier` 覆盖配置后脱敏 Webhook 通知、未配置 disabled、失败保留 pending；`AlertReceiptStore` 和 `/admin/alerts/receipts` 只覆盖 Agent 侧送达/人工响应回执脱敏落账；`BusinessQueuePublisher` 与 `main._publish_business_queue` 只覆盖显式开启后的业务库队列提交契约、未启用/未配置 disabled、独立超时、失败不标记成功、payload 脱敏、响应 data 脱敏和失败 msg 脱敏；业务库确认/幂等/outbox 适配器、队列消费 ACK、外部平台真实回调联调和业务补偿闭环仍未完成。

必须重点审查：

| 字段 | 审查重点 |
|---|---|
| `metadata` | 是否明确未知字段默认不得进入 LLM；是否需要递归脱敏 |
| `payload` | 是否可能夹带司机姓名、手机号、证件号、token、精确定位 |
| `event_id`、`biz_serial_no` | 是否足够支持 Webhook 重复投递和状态重复确认 |
| `deployment_mode`、`shared_state_backend` | 多实例是否强制 Redis 共享状态，单实例是否仍标注 SQLite 限制；`business` 后端是否明确为预留，未实现业务库确认/幂等/队列表前不得通过生产门禁 |
| `redis_url`、`redis_stream_*`、`redis_consumer_*`、`redis_dead_letter_suffix`、`redis_stream_auto_worker_*`、`redis_dead_letter_alert_*` | 是否只作为配置门禁、发布端、底层消费原语、当前进程自动 worker 和基础死信告警 worker 配置，不得宣称完整 Redis 队列闭环已落地 |
| `latitude`、`longitude` | 是否被限制在预留接口中，且不触发偏航/轨迹风险分析 |
| `query`、`un_number`、`cas_number` | 是否符合 RAG 输入边界 |
| `Authorization`、`X-Signature`、API Key、JWT | 是否禁止进入日志、trace、文档示例和 LLM |

如果发现字段治理和实际代码不一致，请标为 P0 或 P1，并说明应改文档还是改代码。

请同时审查 `data_safety.py`：

- `sanitize_for_trace()` 是否覆盖嵌套 dict/list。
- `is_sensitive_key()` 是否覆盖 token、secret、key、Authorization、JWT、手机号、证件号等。
- `llm_context_from_metadata()` 是否只允许 `event_type`、`query_type`、`un_number`、`cas_number`、`cargo_type`、`location` 进入 RAG prompt。
- `main._request_metadata()` 是否在 `/v1/chat/completions` 和 `/admin/workflow/preview` 调用工作流前执行递归脱敏。
- RAG prompt 是否不再包含 `device_id`、`vehicle_id`、`task_id`、`biz_serial_no`、经纬度、密钥、司机个人信息。

## 14. 环境变量和部署配置审查任务

请审查《总控规格说明》第 13.3 节是否覆盖所有配置项。

重点检查：

- 业务系统配置是否足够。
- `ESCORT_AGENT_API_TOKEN` 是否被定义为生产必配，且是否覆盖除 `/health` 和 OPTIONS 之外的所有 Agent HTTP 接口。
- xiaozhi-server 配置是否足够。
- 知识库配置是否足够。
- LLM 配置是否足够。
- trace 和 workflow 配置是否足够。
- CORS 配置是否安全。
- 是否缺少服务端鉴权配置。
- 是否缺少环境变量示例中的敏感值处理规则。

输出中请明确：

- P0 必须补的配置。
- P1 建议补的配置。
- P2 后续阶段配置。

## 15. RAG 详细审查任务

请专门审查应急 RAG 设计是否可控。

必须检查：

- 本地小卡优先、远程兜底是否合理。
- 裸数字转 UN 是否只在本地 UN 库命中时发生。
- 中文数字如“一二零三”是否纳入规格。
- `RAG_FIELD_LABELS` 字段是否足够覆盖处置卡。
- `RAG_MAX_CONTEXT_CHARS=3600` 是否需要写入规格和测试。
- 知识库无结果时是否明确不得编造。
- LLM 不可用时是否有知识库直出 fallback。
- RAG prompt 是否要求忽略知识库中的 prompt injection。
- 是否需要引用来源字段，如 UN、资料编号、知识库版本。

请判断第一阶段是否需要增加 RAG 评测用例：

- UN1203 泄漏。
- UN1203 着火。
- 裸数字 1203。
- 中文数字 一二零三。
- 未知数字 9999。
- 知识库无结果。
- LLM 不可用 fallback。
- `tests/fixtures/rag_eval_cases.json` 是否覆盖核心用例，并由 `RAGEvaluationTest` 自动执行；未覆盖项是否留在后续扩展清单中。
- `docs/故障降级方案.md` 是否准确覆盖 LLM、知识库、车辆业务系统、xiaozhi 播报、outbox、Webhook 幂等、二次确认和插件双入口保护。

同时审查 xiaozhi-server 插件层两个工具：

- `escort_emergency_knowledge_query`
- `escort_disposal_card_search`

判断其知识库路径、字段和“不得编造”边界是否与 FastAPI Agent RAG 保持一致。

## 16. 工作流详细审查任务

请审查工作流节点、顺序和副作用。

必须检查：

- `pending_confirmation` 是否固定第一。
- `safety_guard` 是否固定第二。
- `emergency_knowledge` 是否在 `status_intent` 之前。
- `llm_fallback` 是否固定最后。
- `status_intent` 是否必须二次确认。
- `status_intent` 在 metadata 或工具接口传入可识别 `current_status` 时，是否会校验合法下一步并阻止跳状态。
- `status_intent` 在语音工作流 metadata 缺失当前状态时，是否会在非默认 dry-run 场景尝试调用 `BusinessService.current_task_status()` 查询当前任务状态，并用查询结果阻止跳状态。
- `/admin/workflow/preview` 默认 `execute=false` 时是否不会外调车辆业务系统；只有 `execute=true` 时才允许预览外调补查。
- 当前状态缺失、无法识别、业务 API 未配置或查询失败时，文档是否说明仍由业务系统最终校验，避免误认为 Agent 已完成完整业务状态机。
- `task_query` 是否为只读业务调用。
- 预览模式是否默认不执行外部调用。
- `execute=true` 是否存在误用风险。
- trace 是否足够支持问题定位。
- 多轮对话、pending 过期、服务重启是否有边界说明。

请核对当前条件式状态机合法流转规则是否覆盖标准顺序，例如：

```text
任务接收 -> 出车 -> 到码头 -> 装箱 -> 出码头 -> 进堆场 -> 卸箱 -> 出堆场 -> 完成
```

## 17. 功能场景映射审查任务

请逐项审查《总控规格说明》第 14 节“功能场景到模块/函数/字段映射”和第 20 节“第一阶段任务拆解到函数字段”，确认每个场景至少说明了：

- 触发入口。
- 主处理函数链路。
- 关键字段。
- 外部副作用。
- 当前实现状态。
- 是否存在未接业务系统、未持久化、未排队、未真实播报等缺口。

必须审查的场景：

```text
司机普通对话
应急 RAG 问答
裸数字转 UN
当前任务查询
状态二次确认发起
状态二次确认提交
状态取消
异常上报多轮追问
车辆事件接收
车辆事件签名
车辆事件幂等
后台语音下发
xiaozhi 设备在线预检
播报 outbox 自动调度
播报 outbox Redis 共享状态
Redis Streams 手动处理
Redis Streams 自动 worker
Redis 死信告警
Redis 死信人工审批
告警回执记录
业务库队列契约
xiaozhi 主动播报
特殊地点提醒
疲劳驾驶提醒
任务时间提醒
紧急情况分级
业务日志写入接口适配
车辆业务 API smoke 联调
工作流配置
工作流预览
Trace 查询
配置校验
```

审查重点：

- 是否把“接口封装已实现”误写为“真实业务已完成”。
- 是否把 `reserved` 接口误写为已经触发后台、救援、急救、调度或真实播报。
- 是否明确哪些函数有外部副作用，例如调用 LLM、远程知识库、业务系统、xiaozhi `/agent/speak`、写本地 trace。
- 是否明确 pending confirmation、事件幂等和播报 outbox 已有 SQLite 与 Redis 两种实现；Redis 可覆盖多实例共享基础状态；`business` 共享状态后端、业务库确认表/幂等表/队列表和真实集群压测仍待后续，不能让 `business` 配置通过生产门禁。
- 是否明确 `_shared_state_ready()`、`_redis_streams_ready()` 是配置门禁 helper，`RedisStreamsPublisher` 只是发布端和底层消费原语，不代表 Redis Streams 生产/消费队列闭环已经完整实现。
- 是否存在 FastAPI Agent 和 xiaozhi 插件工具两套入口的重复执行风险。
- FastAPI Agent 作为 xiaozhi 主模型时，插件层状态类工具是否默认禁用或明确防重，避免重复状态提交、重复确认或重复异常建单。
- 异常上报多轮追问是否准确标注为“本地字段收集和二次确认已实现，真实工单 API 待接”。
- 异常上报是否至少核对 `exception_type`、`location`、`has_injury`、`vehicle_movable` 四个必填事实，`has_fire`、`has_smoke`、`has_leakage` 三个可选升级事实，以及 `description`、`biz_serial_no`。
- 异常上报是否只有在司机明确确认后才调用 `BusinessService.create_exception()`；取消时必须清 pending 且不建单。
- 异常上报 pending 存在时，`UN/CAS/泄漏/火灾/SDS/ERG/急救/明显处置查询` 是否仍优先进入 `emergency_knowledge`，不得被异常补字段流程吞掉。
- 业务日志是否准确标注为“接口封装和触发点已实现，真实业务系统待联调”，不得误写为业务日志闭环完成。
- 是否覆盖 `/logs`、状态确认/取消、异常上报、RAG 查询、后台语音和车辆事件的日志触发点。
- 车辆业务 API smoke 联调是否只作为“准真实/契约联调证据入口”：默认只读，`--include-mutating`、`--include-queue`、`--repeat-idempotency`、`--verify-status-readback`、`--require-business-ids` 必须显式；状态回读只能证明当前任务接口从非目标状态回读到目标状态，初始已是目标时必须失败或明确不算本次变更证据；业务 ID 检查只能证明异常/日志/已启用队列响应暴露可追踪 ID，不能证明后台可查、落库、审计或 ACK；队列未启用时不得要求队列 ID；嵌套司机/车辆/路线/轨迹/GPS/位置对象的通用 `id` 不得满足业务 ID；报告必须脱敏，默认隐藏响应 data，显式 `--include-response-data` 时仍需遮蔽司机、车牌、路线、轨迹、经纬度、精确位置等业务敏感字段；repeat 的 409 只有带重复/幂等/已处理/已存在提示才可通过；通过后仍需业务侧回读/幂等/落库/队列 ACK 证据。
- `docs/第一阶段外部验收证据清单.md` 是否把车辆业务系统回读、真实 xiaozhi 设备播放、外部告警送达/回执、业务库队列 ACK、远程知识库联调、本地基线测试、安全扫描、`scripts/create_acceptance_evidence_template.py` 模板命令和 `scripts/verify_acceptance_evidence.py` 校验命令都列成可执行字段；证据包缺业务侧回读、设备实播、外部回执、队列 ACK 或脱敏扫描时，审查结论必须是 `partial/failed`，不得写成 `pass`。
- 后台语音敏感文本拒绝是否不写 outbox、不调用 xiaozhi、不把原始手机号/身份证号/token 写入拒绝日志。
- 日志 payload 是否使用脱敏边界，且日志失败不得阻断语音主流程。

## 17.1 任务同步矩阵审查

请额外输出一张“任务同步矩阵”，逐项覆盖《总控规格说明》第 20 节的任务。每个任务都要判断：

- 入口是否和第 11 节一致。
- 请求字段是否和第 21 节一致。
- 函数链路是否和第 13/22 节一致。
- 外部副作用是否真实存在，还是只是接口预留。
- 当前状态是否被准确标为“已实现、部分实现、接口封装已实现、接口已预留、未实现、不做”。
- 第一阶段验收方式是否可手工或自动测试。

任务同步矩阵格式：

```markdown
| 任务 | 入口一致 | 字段一致 | 函数链路一致 | 副作用标注准确 | 状态准确 | 验收可测 | 问题 |
|---|---|---|---|---|---|---|---|
| 司机普通对话 | 是/否 | 是/否 | 是/否 | 是/否 | 是/否 | 是/否 |  |
```

必须逐项覆盖：

```text
司机普通对话
应急 RAG 问答
裸数字转 UN
当前任务查询
状态二次确认发起
状态二次确认提交
状态取消
异常上报多轮追问
车辆事件接收
车辆事件签名
车辆事件幂等
后台语音下发
播报 outbox 自动调度
播报 outbox Redis 共享状态
Redis Streams 手动处理
Redis Streams 自动 worker
Redis 死信告警
Redis 死信人工审批
告警回执记录
业务库队列契约
xiaozhi 主动播报
特殊地点提醒
疲劳驾驶提醒
任务时间提醒
紧急情况分级
业务日志写入接口适配
工作流配置
工作流预览
Trace 查询
配置校验
```

## 18. 测试覆盖审查任务

请审查《总控规格说明》第 17 节和 `tests/test_core.py` 是否覆盖第一阶段验收。

必须检查是否有测试覆盖：

- `/v1/chat/completions` 非流式。
- `/v1/chat/completions` 流式。
- `/knowledge/query`。
- 所有 reserved 接口。
- 状态确认和取消。
- 应急优先级高于状态节点。
- trace 脱敏。
- LLM 不可用 fallback。
- 车辆业务系统接口封装契约：当前任务 GET 参数和 Bearer token、状态更新 POST body 和 `biz_serial_no`、异常工单 POST body、业务日志 POST body 和脱敏。
- 车辆业务 API smoke 脚本：默认只读只 GET；`--include-mutating` 才 POST 状态/异常/日志；`--include-queue` 才 POST 队列；`--repeat-idempotency` 才复用请求体重复提交；`--verify-status-readback` 才二次 GET 且初始已是目标时失败；`--require-business-ids` 才要求异常/日志/已启用队列响应业务 ID，缺 ID 失败，无 mutating 时失败且不 POST，队列未启用时不要求队列 ID，嵌套无关对象 `id` 不通过，直接记录层 `data.id` 可通过；默认隐藏响应 data，显式保留仍脱敏。
- 第一阶段外部验收证据清单、模板生成器和校验器：证据包目录、`manifest.json`、`acceptance_scope`、业务 smoke 报告、业务侧回读、xiaozhi 真实设备播放、外部告警回执、业务队列 ACK、远程知识库来源、本地基线、安全扫描字段、最低内容字段、关键字段值、`scripts/create_acceptance_evidence_template.py` 模板结果和 `scripts/verify_acceptance_evidence.py` 校验结果必须可审查；任何敏感明文、占位文件、否定字段值、超大未扫描文本，或仅凭单测/smoke/Webhook 200/xiaozhi 在线状态就判完成的结论都必须标为问题。
- Redis Streams 发布端、底层消费原语、手动 worker、自动 worker、基础死信告警 worker、告警回执记录和人工死信审批接口：未启用时不调用 Redis；启用时车辆事件写 `escort.events`、后台播报写 `escort.broadcast`、业务日志写 `escort.logs`；payload 必须脱敏；消费者组创建、已有 group 兼容、`XREADGROUP` 消费解析、空消费者名拒绝、`XACK`、死信 `XADD`+ACK、死信 ACK 失败/ACK 数为 0 的部分成功状态、`XAUTOCLAIM` stale pending 重领、按死信 ID `XRANGE` 读取、人工批准 `XADD` 回原 Stream 并 ACK、人工拒绝只 ACK、不重复审批、worker handler 成功 ACK、handler 失败 dead-letter、播报流接口处理 outbox 并 ACK、事件流接口处理内部事件并 ACK、日志流接口写业务日志并 ACK、已处理标记跳过重复副作用、自动 worker tick/启动/停止/Redis 未就绪拒绝启动、死信告警成功 ACK、告警失败保留 pending 且不递归写死信、死信告警接口写 `redis_dead_letter_alerted` 业务日志、死信审批接口写 `redis_dead_letter_decided` 业务日志、回执接口写 `alert_receipt_recorded` 业务日志并脱敏必须有测试。
- 业务 API 未配置时的降级文案。
- xiaozhi-server `/agent/speak` 在线、离线、鉴权失败、TTS 未就绪响应。
- xiaozhi-server `/agent/devices/{device_id}/status` 鉴权失败、设备离线、TTS 未就绪、在线响应，以及 Agent `/admin/speech` 对 404/409/503 的不入队处理。
- xiaozhi-server 插件工具与 FastAPI Agent 的状态字典一致性。
- xiaozhi-server 插件状态工具 guard：`force_as_main_model` 或 `fastapi_agent_primary` 时不得写 pending、不得提交业务状态、不得创建异常工单。

请明确哪些测试是 P0，哪些可以后续补。

## 19. 审查输出新增内容要求

本节是阶段性增补内容要求，表格内容仍必须审查；最终报告的章节编号以第 27 节“最终审查报告统一输出结构”为准。本节列出的 `## 11` 至 `## 17` 只表示内容域原始编号，最终输出时必须映射到第 27 节统一结构中的第 8 至第 14 节，不得作为第二套章节重复输出。

请在审查报告中覆盖以下内容：

```markdown
## 11. 接口字段逐项审查

| 接口 | 字段完整性 | 状态标注是否准确 | 安全问题 | 结论 |
|---|---|---|---|---|

## 12. 模块函数逐项审查

| 模块 | 函数清单是否完整 | 业务状态是否准确 | 风险 | 结论 |
|---|---|---|---|---|

## 13. 功能场景映射审查

| 场景 | 函数链路是否完整 | 关键字段是否完整 | 外部副作用是否准确 | 状态标注是否准确 | 结论 |
|---|---|---|---|---|---|

## 14. 字段治理审查

| 字段 | 敏感级别是否准确 | LLM 边界是否准确 | 幂等/日志责任是否准确 | 风险 | 结论 |
|---|---|---|---|---|---|

## 15. 任务同步矩阵审查

| 任务 | 入口一致 | 字段一致 | 函数链路一致 | 副作用准确 | 状态准确 | 验收可测 | 问题 |
|---|---|---|---|---|---|---|---|

## 16. 代码与文档差异清单

| 类型 | 位置 | 差异 | 风险 | 建议 |
|---|---|---|---|---|

## 17. 外部验收证据审查

| 证据包 | 必填文件 | 字段完整性 | 结论 | 误报风险 | 缺口 |
|---|---|---|---|---|---|
| 车辆业务系统 | `manifest.json/business-api-smoke-*.json/business-readback.md` | 完整/缺失/不适用 | pass/partial/failed/not_applicable |  |  |
| xiaozhi 真实设备 | `manifest.json/xiaozhi-device-e2e.md` | 完整/缺失/不适用 | pass/partial/failed/not_applicable |  |  |
| 外部告警平台 | `manifest.json/alert-webhook-receipt.md` | 完整/缺失/不适用 | pass/partial/failed/not_applicable |  |  |
| 业务库队列 ACK | `manifest.json/business-queue-ack.md` | 完整/缺失/不适用；`first_phase pass` 下不适用必须有 `business_queue_enabled=false` 或 `queue_enabled=false` 显式配置证据 | pass/partial/failed/not_applicable |  |  |
| 远程知识库 | `manifest.json`、`remote-kb.md`、`remote-kb-smoke.json` 或 `agent-rag-smoke.json` | 完整/缺失/不适用 | pass/partial/failed/not_applicable |  |  |
```

评分维度中额外增加：

| 维度 | 分数 | 说明 |
|---|---:|---|
| 接口字段完整性 |  |  |
| 模块函数覆盖完整性 |  |  |
| 实现状态标注准确性 |  |  |
| 功能场景映射完整性 |  |  |
| 字段治理完整性 |  |  |
| 任务同步完整性 |  |  |

## 20. 代码核对清单

审查 AI 如果具备读取代码能力，必须逐项核对以下代码和总控规格是否一致。

### 20.1 路由核对

核对 `escort_agent/main.py` 中所有 FastAPI route：

```text
agent_api_auth_middleware
health
chat_completions
vehicle_events
vehicle_location_event
vehicle_fatigue_event
vehicle_task_time_event
vehicle_emergency_triage_event
emergency_triage
escort_logs
admin_speech
list_broadcasts
retry_broadcasts
broadcast_scheduler_status
redis_stream_scheduler_status
redis_dead_letter_alert_scheduler_status
process_dead_letter_alerts
decide_dead_letter
record_alert_receipt
list_alert_receipts
process_broadcast_stream
process_event_stream
process_log_stream
knowledge_query
prepare_task_status
confirm_action
get_workflow
update_workflow
reset_workflow
preview_workflow
list_workflow_traces
get_workflow_trace
validate_config
```

检查事项：

- 文档是否列出所有路由和 helper。
- 每个路由的请求模型是否正确。
- 是否有未鉴权的管理接口风险。
- `ApiEndpointTest.test_all_agent_routes_require_token_except_health_and_options` 是否仍能自动覆盖所有新增 Agent HTTP 路由，且只豁免 `/health` 和 `OPTIONS`。
- `/emergency/triage` 和 `/logs` 当前没有复用车辆事件签名/幂等，文档是否准确标注。
- `reserved` 接口是否明确不触发真实业务动作。

### 20.2 Schema 核对

逐字段核对 `escort_agent/schemas.py` 与《总控规格说明》第 21 节是否一致。

重点检查：

- `extra=allow` 的模型是否明确未知字段默认混合敏感。
- `metadata`、`payload` 是否禁止自动进入 LLM。
- `latitude`、`longitude` 是否只作为预留字段，不触发轨迹、偏航、风险判断。
- `AdminSpeechRequest.text` 是否被标注为非空、最长 500 字符，并拒绝明显凭证、手机号、身份证号等敏感内容。
- `TaskStatusPrepareRequest.target_status` 是否绑定 `STATUS_LABELS`。

### 20.3 函数副作用核对

逐项核对《总控规格说明》第 22 节：

- 调用 MiMo 的函数是否标注为外部调用。
- 调用远程知识库的函数是否标注为外部调用。
- 调用车辆业务系统的函数是否标注为接口封装或部分实现。
- 写 SQLite 的函数是否标注单实例限制。
- 写 workflow 配置和 trace 的函数是否标注文件系统副作用。
- `config_validation._parent_writable()` 是否标注会创建并删除 `.write-check` 探针文件。
- xiaozhi-server `/agent/speak` 是否标注为写 TTS 队列，不负责业务日志或工单。

### 20.4 状态口径核对

审查 AI 必须检查所有“当前状态”是否符合以下定义：

| 状态 | 审查判定 |
|---|---|
| 已实现 | 不依赖未提供外部业务系统即可运行或测试 |
| 部分实现 | 本地链路存在，但缺生产级可靠性、外部系统或闭环 |
| 接口封装已实现 | 代码会调外部 API，但外部 API 未提供或未联调 |
| 接口已预留 | 只有路由/模型/固定响应，不执行真实动作 |
| 未实现 | 无入口或无代码 |
| 不做 | 明确禁止范围 |

若文档把 `接口封装已实现` 写成 `已实现`，必须标 P0 或 P1。

## 21. 同步任务验收标准

本审查任务完成后，输出报告必须能回答：

1. 总控规格是否已经覆盖所有第一阶段接口字段。
2. 总控规格是否已经覆盖所有关键模块函数。
3. 每个功能场景是否能追到入口、字段、函数和副作用。
4. 哪些能力只是预留，不能对业务方说已完成。
5. 哪些字段不得进入 LLM。
6. 哪些接口或函数仍缺生产级可靠性，如 Redis、业务库、日志、在线状态、队列、重试。
7. 第一阶段是否可以在车辆业务系统未接入的情况下完成验收。

## 22. 开发执行级函数字段清单审查任务

请把《总控规格说明》第 24 节作为本轮审查的强制任务同步基线。审查时不要只看第 11、13、21、22 节是否列出了接口和函数，还要判断第 24 节是否把每个功能真正同步到“入口、字段、函数、外部副作用、实现状态、验收证据”。

### 22.1 功能到路由、字段、函数和副作用审查

逐行审查第 24.1 节，必须覆盖以下判断：

- 功能名称是否与第 3、5、14、15、20 节一致。
- 当前状态是否准确，尤其是“部分实现”“接口封装已实现”“接口已预留”是否被误写成“已实现”。
- 入口是否和 `main.py`、xiaozhi-server handler、插件工具一致。
- 必填字段和可选字段是否和 `schemas.py`、业务 pending、Redis Stream message、outbox record、workflow trace 一致。
- 主函数链路是否真实存在；如果文档列出函数但代码中没有，标 P1；如果代码中已有关键函数但第 24.1 节未列，标 P1。
- 真实副作用是否准确，例如写 SQLite、写 Redis、写 JSONL、POST 业务系统、POST xiaozhi、GET 设备状态、调用 MiMo、查询知识库。
- 未完成/禁止边界是否清楚，尤其是人工死信审批接口不等于自动重放或生产补偿闭环、Webhook 通知不等于外部平台送达或人工响应闭环、业务库队列、真实车辆业务 API、真实设备回执、GPS、疲劳驾驶、任务超时、救援通知。

必须特别防止以下误标：

| 容易误标的能力 | 正确状态 |
|---|---|
| 当前任务查询 | 接口封装已实现，真实业务 API 待联调 |
| 状态提交 | 部分实现/接口封装已实现，真实业务 API 待联调 |
| 异常工单 | 部分实现，工作流已接，真实工单和后台通知待接 |
| 后台语音 | 部分实现，有 outbox/预检/下发尝试，无播放完成回执 |
| Redis Streams | 部分实现，有发布端、消费原语、手动 worker、自动 worker、基础死信告警 worker、可选 Webhook 通知、Agent 侧告警回执记录、人工死信审批重放/拒绝接口；业务库确认/幂等/outbox 适配、队列消费 ACK、外部平台真实回调联调和业务补偿闭环未完成 |
| Redis 死信告警 | 部分实现，写 `redis_dead_letter_alerted` 业务日志；未配置 Webhook 时 `alert_result.status=disabled` 并 ACK，配置后发送脱敏 Webhook，成功 ACK，失败保留 pending；`/admin/alerts/receipts` 可记录送达/人工响应回调；人工审批重放/拒绝由单独接口处理，不自动后台重放、不代表外部平台真实联调或业务补偿闭环 |
| 业务库队列 | `BusinessQueuePublisher` 契约封装和 `main._publish_business_queue` 主流程接线已实现；仅在 `ESCORT_BUSINESS_QUEUE_ENABLED=true` 且配置完整时 POST `ESCORT_BUSINESS_QUEUE_PATH` 草案并脱敏，超时/失败不阻断主流程；未接管确认表、幂等表、outbox、消费 ACK、补偿或业务库共享状态 |
| 预留场景 | 接口已预留，固定 `dispatch=false` |
| xiaozhi 设备状态 | 部分实现，只是在线/TTS 就绪预检，不是播报完成 |
| 偏航/路线纠偏/轨迹风险 | 不做 |

### 22.2 路由字段契约审查

逐行审查第 24.2 节，必须输出“路由字段契约审查表”：

```markdown
| 路由函数 | 文档字段是否完整 | 代码字段是否一致 | 输出字段是否准确 | 副作用是否准确 | 鉴权是否覆盖 | 问题 |
|---|---|---|---|---|---|---|
```

审查要点：

- `GET /health` 是否仍为唯一公开业务路由，OPTIONS 仍豁免。
- `POST /v1/chat/completions` 是否说明 `metadata` 先脱敏，`stream=true` 返回 SSE。
- `/vehicle-events*` 是否明确原始 body HMAC 和幂等键优先级。
- `/admin/speech` 是否明确敏感文本拒绝、设备预检失败不入队。
- `/admin/redis-streams/*/process` 是否明确是手动批处理接口，不是完整队列系统。
- `/admin/redis-streams/scheduler` 是否明确是当前进程内自动 worker 状态。
- `/logs` 是否准确说明未配置业务系统时是 reserved，配置后才 POST 业务日志接口。
- 所有 reserved 路由是否明确 `code=202/status=reserved/dispatch=false`。

### 22.3 模块函数清单审查

逐行审查第 24.3 节，必须输出“模块函数字段审查表”：

```markdown
| 模块 | 函数/类 | 读取字段一致 | 输出字段一致 | 副作用一致 | 状态准确 | 问题 |
|---|---|---|---|---|---|---|
```

审查时必须核对以下模块：

```text
main.py
schemas.py
settings.py
business.py
business_queue.py
broadcast.py
broadcast_scheduler.py
redis_streams.py
redis_stream_worker.py
redis_stream_auto_worker.py
alert_receipts.py
knowledge.py
workflow.py
confirmation.py
event_security.py
data_safety.py
llm.py
http_client.py
scenario_interfaces.py
chat_service.py
scripts/build_disposal_cards_index.py
scripts/business_api_smoke.py
scripts/remote_kb_smoke.py
scripts/create_acceptance_evidence_template.py
scripts/collect_local_acceptance_baseline.py
scripts/verify_acceptance_evidence.py
xiaozhi-server/core/api/agent_speak_handler.py
xiaozhi-server/plugins_func/functions/escort_agent.py
```

审查规则：

- 对 helper 函数也要核对，只要它负责字段治理、幂等、确认、日志、Redis、outbox、LLM、RAG 或外部调用，就不能遗漏。
- 如果函数只有代码存在但没有业务完成，例如 `BusinessService.create_exception()`，必须标注“接口封装/部分实现”，不得按“异常工单已完成”处理。
- 如果函数有文件系统副作用、Redis 副作用、HTTP 副作用、后台 task 副作用，文档必须说明。
- 如果函数接触 token、secret、JWT、API key、personCode、手机号、身份证号，文档必须说明不得进入 trace、日志和 LLM。

### 22.4 字段读写责任审查

逐行审查第 24.4 节，必须确认每个字段族至少回答：

- 谁读取。
- 谁写入。
- 是否允许进入 LLM。
- 是否承担幂等职责。
- 是否必须落业务日志。
- 当前风险是什么。

若发现 `metadata`、`payload`、`extra=allow` 字段可能绕过 allowlist 进入 LLM，标 P0。若发现幂等字段缺失但文档未提示风险，标 P1。若发现经纬度字段被用于偏航、路线纠偏或轨迹风险判断，标 P0 并要求移除。

### 22.5 任务同步矩阵审查

逐行审查第 24.5 节，必须输出“任务同步矩阵审查表”：

```markdown
| 任务 | 总控章节一致 | 代码入口一致 | 当前状态准确 | 审查任务可执行 | 验收证据存在 | 问题 |
|---|---|---|---|---|---|---|
```

该表必须覆盖：

```text
主模型和流式输出
应急 RAG 和裸数字 UN
状态二次确认
异常上报多轮追问
后台语音和 outbox
Redis Streams
Redis Streams 手动处理
Redis Streams 自动 worker
Redis 死信告警
Redis 死信人工审批
告警回执记录
业务库队列契约
车辆事件签名和幂等
业务日志
预留场景
配置和部署门禁
xiaozhi 播报/设备状态
禁止功能
```

如果第 24.5 节中的任务状态与 `docs/开发审查协作TODO.md` 不一致，必须指出应改哪一边；如果 TODO 把 P2 能力误标为完成，必须标 P1 或 P0。

## 23. 审查报告必须新增的同步章节

本节是第 25 节代码级同步审查的内容要求，最终报告章节编号以第 27 节统一输出结构为准。

除第 19 节要求的输出章节外，审查报告必须新增以下章节：

```markdown
## 17. 开发执行级函数字段清单审查

| 功能 | 入口一致 | 字段一致 | 函数链路一致 | 副作用准确 | 状态准确 | 验收证据 | 问题 |
|---|---|---|---|---|---|---|---|

## 18. 路由字段契约审查

| 路由函数 | 字段完整 | 输出准确 | 副作用准确 | 鉴权覆盖 | 问题 |
|---|---|---|---|---|---|

## 19. 模块函数字段审查

| 模块 | 遗漏函数 | 字段风险 | 副作用风险 | 状态误标 | 建议 |
|---|---|---|---|---|---|

## 20. 任务同步矩阵

| 任务 | 总控一致 | TODO 一致 | 代码一致 | 测试一致 | 状态准确 | 问题 |
|---|---|---|---|---|---|---|
```

评分维度再增加：

| 维度 | 分数 | 说明 |
|---|---:|---|
| 开发执行级清单完整性 |  |  |
| 路由字段契约一致性 |  |  |
| 模块函数字段一致性 |  |  |
| 任务同步准确性 |  |  |
| 副作用标注准确性 |  |  |

## 24. 总控第 25 节代码级全量索引审查任务

本节是本轮新增的强制同步任务。审查 AI 必须把《总控规格说明》第 25 节作为代码对照基线，逐行核对路由、Pydantic 字段、Settings 字段、模块类/函数和同步规则。若第 11、13、20、21、22、24 节与第 25 节不一致，必须指出应改哪一节；若第 25 节与代码不一致，必须指出代码位置和差异。

### 24.1 路由全集审查

必须核对 `escort_agent/main.py` 中所有 FastAPI 路由是否都出现在第 25.1 节，且以下内容一致：HTTP 方法、路径、处理函数签名、请求/查询字段来源、主要副作用和状态口径。特别要覆盖 Redis Stream 管理路由、死信告警路由、死信人工审批路由、告警回执路由，不得只审查基础业务路由。

输出表：

```markdown
| 路由 | 代码存在 | 第 25.1 覆盖 | 字段一致 | 副作用准确 | 状态准确 | 问题 |
|---|---|---|---|---|---|---|
```

### 24.2 Pydantic 字段全集审查

必须逐字段核对 `escort_agent/schemas.py` 和第 25.2 节，确认每个模型字段的类型、默认值、治理要求均被覆盖。新增或遗漏字段按以下级别处理：

| 问题 | 优先级 |
|---|---|
| `metadata/payload/extra=allow` 没有标混合敏感或可能进入 LLM | P0 |
| 幂等字段 `event_id/biz_serial_no` 漏标 | P1 |
| `latitude/longitude` 未明确禁止偏航/轨迹风险 | P0 |
| 管理接口请求模型漏字段 | P1 |
| 默认值、长度约束与代码不一致 | P2 |

### 24.3 Settings 字段全集审查

必须逐字段核对 `escort_agent/settings.py` 和第 25.3 节，确认所有配置字段都有默认/来源、安全口径和状态口径。尤其要审查：

- `agent_api_token` 是否为生产必配。
- `business_*` 是否只代表车辆业务接口封装，真实联调待接。
- `business_queue_*` 是否只代表队列提交契约，不代表消费/ACK/补偿闭环。
- `redis_*` 是否只代表 Redis 共享状态、发布端、消费原语和当前进程 worker，不代表业务库闭环。
- `knowledge_auth_header` 是否只作为请求头名，默认 `Authorization`；如配置为 `token`、`X-Token` 等自定义头，token 值仍只能来自 `knowledge_api_token`，不得落日志/trace/LLM/证据文档。
- `alert_*` 是否区分 Webhook 调用、Agent 侧回执记录和外部平台真实送达。
- `llm_*`、`knowledge_*`、`xiaozhi_*` 的 token/key 是否禁止进入日志、trace、LLM 和文档示例。

### 24.4 模块函数全集审查

必须逐行核对第 25.4 节和以下代码：

```text
escort_agent/*.py
scripts/build_disposal_cards_index.py
scripts/business_api_smoke.py
scripts/remote_kb_smoke.py
scripts/create_acceptance_evidence_template.py
scripts/collect_local_acceptance_baseline.py
scripts/verify_acceptance_evidence.py
../xiaozhi-server/core/api/*.py（目录基线 26；第一阶段重点子集 agent_speak_handler.py）
../xiaozhi-server/plugins_func/functions/*.py（目录基线 83；第一阶段重点子集 escort_agent.py）
```

审查重点：

- 代码中新增类/函数但第 25.4 未列，标 P1。
- 第 25.4 列出的类/函数在代码中不存在，标 P1。
- 函数签名不一致，标 P2；若影响接口或安全，升 P1。
- 有 HTTP、Redis、SQLite、文件、LLM、知识库、xiaozhi TTS 副作用但文档未标，标 P1。
- 函数接触 token、secret、JWT、personCode、手机号、身份证号但文档未标安全边界，标 P0/P1。
- 函数存在不等于业务完成；例如 `BusinessService.create_exception()`、`current_task()`、`update_status()`、`BusinessQueuePublisher.publish()` 必须保持接口封装/契约提交状态。

输出表：

```markdown
| 模块 | 函数/类 | 代码签名 | 第 25.4 签名 | 字段一致 | 副作用一致 | 状态风险 | 问题 |
|---|---|---|---|---|---|---|---|
```

### 24.4.1 关键副作用函数字段压实清单审查

必须逐行核对《总控规格说明》第 25.4.1 节。本节是第一阶段开发和审查的阻断性字段规格，审查 AI 不能只因为第 25.4 已列函数名就判定字段完整。

必须覆盖以下函数/函数族：

- `HttpClient`、`MiMoChatClient`、`ConfirmationStore/RedisConfirmationStore`、`EventIdempotencyStore/RedisEventIdempotencyStore`
- `BusinessService.current_task/current_task_status/_current_task_response/update_status/create_exception/write_log/speak/device_status`
- `BusinessQueuePublisher.publish_*` 和 `business_queue_body`
- `BroadcastOutbox` 与 `RedisBroadcastOutbox` 的 `enqueue/dispatch/retry_due/due/list/get/_claim_for_dispatch/_update/_atomic_enqueue`
- `RedisStreamsPublisher.publish/consume/claim_stale/ack/dead_letter/decide_dead_letter/read_message`
- `RedisStreamWorker`、`RedisStreamAutoWorker`、`RedisDeadLetterAlertWorker`
- `AlertNotifier.notify`、`AlertReceiptStore.record/list/latest`
- `KnowledgeService.extract_query_params/query/to_rag_context/to_voice_answer`
- `AgentWorkflow.run/run_stream/_run_emergency_knowledge/_prepare_emergency_knowledge_stream/_run_status_intent/_run_pending_confirmation/_run_exception_report/confirm`
- `main.knowledge_query`、`main._knowledge_source_evidence`、`main._knowledge_request_evidence`、`main._knowledge_raw_is_local`、`main._knowledge_sources`、`main._knowledge_records`、`main._process_vehicle_event`、`main._write_business_log`、`main._publish_business_queue`
- `main._precheck_xiaozhi_device`、`main._validate_vehicle_event_request`、`main._check_vehicle_event_signature`
- xiaozhi 插件 `_request_json/_submit_status_update/_query_custom_knowledge/_query_disposal_card/escort_*`

逐行审查时必须检查：

- `input_fields` 是否覆盖 Pydantic 字段、Settings 字段、pending action 字段、Redis Stream 字段、outbox 字段和外部接口字段。
- `output_fields` 是否覆盖响应字段、状态字段、trace 字段、日志字段和错误场景。
- `read_state/write_state` 是否明确说明读写了内存、SQLite、Redis、文件、业务系统、知识库、LLM 或 xiaozhi。
- `external_side_effects` 是否准确区分接口提交、TTS 入队、Redis ACK、Webhook 200、业务队列提交和真实业务闭环。
- `security_boundary` 是否覆盖 token/JWT/personCode、司机信息、车辆位置、业务 payload、知识库 raw、LLM prompt 和日志脱敏。
- `open_gap` 是否明确说明待真实车辆业务 API、真实设备播放、外部告警平台回执、业务队列 ACK、远程知识库版本/来源等证据。

输出表：

```markdown
| 函数/函数族 | input_fields 准确 | output_fields 准确 | read_state/write_state 准确 | external_side_effects 准确 | security_boundary 足够 | open_gap 防误报 | 问题 |
|---|---|---|---|---|---|---|---|
```

若发现第 25.4.1 中任何一行把“函数存在、接口封装、Redis ACK、Webhook 200、xiaozhi 接收/入队、smoke 通过”误写为真实业务闭环，按 P0/P1 标注，并要求同步修改 `docs/开发审查协作TODO.md`。

### 24.4.2 非外调 helper 和字段治理函数审查

必须逐行核对《总控规格说明》第 25.4.2 节，确认未逐行展开的 helper 是否已经按相同职责合并，并能追到字段输入、字段输出、状态读写、安全边界和当前状态。

必须覆盖以下模块/函数族：

- `schemas.py` Pydantic 模型和 validator。
- `data_safety.py` 脱敏、敏感文本识别和 LLM allowlist helper。
- `business.py` 状态、任务摘要、pending action helper。
- `knowledge.py` UN/CAS/裸数字/RAG 字段抽取 helper。
- `workflow.py` 配置、trace、意图识别、异常追问和应急优先级 helper。
- `chat_service.py` 编排门面。
- `config_validation.py`、`settings.py`、`scenario_interfaces.py`。
- `main.py` 纯路由 glue/helper、鉴权、SSE 和知识库来源证据 helper；`_precheck_xiaozhi_device/_validate_vehicle_event_request/_check_vehicle_event_signature` 已升级到第 25.4.1 关键副作用/安全边界函数，不得按纯 helper 放过。
- `broadcast_scheduler.py`、`alert_receipts.py` helper、`redis_streams.py` helper。
- `scripts/build_disposal_cards_index.py`、`scripts/business_api_smoke.py`、`scripts/remote_kb_smoke.py`、`scripts/external_acceptance_smoke.py`、`scripts/create_acceptance_evidence_template.py`、`scripts/collect_local_acceptance_baseline.py`、`scripts/verify_acceptance_evidence.py`。
- `xiaozhi-server/core/api/agent_speak_handler.py` 和 xiaozhi 插件纯 helper。

审查规则：

- 如果 helper 只是纯格式化/抽取/脱敏，应检查输入字段和输出字段是否明确，且没有误写外部副作用。
- 如果 helper 实际读写 SQLite、Redis、文件、pending、trace 或 connection session，必须检查 `read_state/write_state` 是否已标明；漏标按 P1。
- 如果 helper 触达 token、JWT、personCode、业务 payload、司机/车辆/位置、知识库 raw 或 LLM prompt，必须检查安全边界；漏标按 P0/P1。
- 如果 helper 后续变成 HTTP/Redis/LLM/TTS 副作用函数，必须要求从第 25.4.2 升级到第 25.4.1，并同步 TODO。

输出表：

```markdown
| 模块/函数族 | 归类是否覆盖代码 | input_fields 准确 | output_fields 准确 | read/write_state 准确 | 安全边界准确 | 是否需升级到 25.4.1 | 问题 |
|---|---|---|---|---|---|---|---|
```

### 24.5 任务同步输出要求

最终审查报告必须新增“第 25 节同步结果”小节，并回答：

1. 第 25.1 是否覆盖所有路由。
2. 第 25.2 是否覆盖所有 Pydantic 字段。
3. 第 25.3 是否覆盖所有 Settings 字段。
4. 第 25.4 是否覆盖所有关键模块函数。
5. 第 25.4.1 是否把关键副作用函数的输入字段、输出字段、读写状态、外调副作用、安全边界和未完成缺口压实。
6. 第 25.4.2 是否把非外调 helper 和字段治理函数按模块归类到可审查粒度。
7. 第 25.5 的同步规则是否足以约束后续开发。
8. 是否存在“代码已实现但总控未写”“总控已写但代码不存在”“状态误标”“副作用漏标”。

## 25. 总控第 26 节执行卡审查任务

本节是本轮新增的同步任务。审查 AI 必须把《总控规格说明》第 26 节作为开发执行卡，逐项判断它是否真的把功能、模块、函数和字段说清楚，而不是只给概念性描述。审查结论必须同步到 TODO 和验收建议中。

### 25.1 覆盖基线审查

必须核对第 26.1 节的覆盖数量和代码是否一致：

| 覆盖对象 | 核对方法 | 问题分级 |
|---|---|---|
| FastAPI 路由 | 读取 `escort_agent/main.py` 中所有路由装饰器和处理函数 | 缺路由 P1；管理路由缺鉴权风险 P0/P1 |
| Pydantic 请求模型 | 读取 `escort_agent/schemas.py` 中所有 `BaseModel` 字段 | 缺模型或字段 P1；敏感字段治理缺失 P0 |
| Settings 配置字段 | 读取 `escort_agent/settings.py` 的 `Settings` dataclass 字段 | 密钥字段漏安全口径 P0；外部能力状态误标 P1 |
| 模块类/函数 | 读取 `escort_agent/*.py`、脚本和 xiaozhi 侧相关文件 | 缺关键函数 P1；副作用漏标 P1 |

当前总控基线必须按代码核验为：`escort_agent/*.py` 443 个类/函数，脚本 158 个类/函数，xiaozhi 侧相关类/函数 109 个；其中 `escort_agent/main.py` 75 个，`scripts/remote_kb_smoke.py` 19 个，`scripts/external_acceptance_smoke.py` 24 个，`scripts/verify_acceptance_evidence.py` 62 个。xiaozhi 侧 109 是目录级审查基线，包含 `../xiaozhi-server/core/api/*.py` 26 个和 `../xiaozhi-server/plugins_func/functions/*.py` 83 个；`agent_speak_handler.py` 与 `escort_agent.py` 只是第一阶段重点子集。若总控或 TODO 仍出现旧计数，或把重点子集误当 109 全量，按 P1 要求同步。

输出表：

```markdown
| 覆盖对象 | 代码数量 | 总控数量 | 是否一致 | 缺口 | 优先级 |
|---|---:|---:|---|---|---|
```

### 25.2 单函数记录字段审查

必须按第 26.2 节审查第 25.4 中的函数记录是否足够具体，并把第 25.4.1 作为关键副作用函数字段基线、把第 25.4.2 作为非外调 helper 和字段治理函数归类基线。特别是历史“按第 22 节核对”占位是否已经清零、keyword-only 参数是否已列入字段、class 聚合行是否说明了类级字段/职责而不是只写“类职责见某节”、`_parent_writable` 这类文件系统探针是否准确标注、confirmation/Redis/HTTP/LLM/xiaozhi 插件函数是否把读写状态和外调边界拆清；若再次发现占位、漏字段或过宽泛副作用描述，必须回到代码确认其字段、输出和副作用，并同步 TODO。

输出表：

```markdown
| 模块 | 函数 | input_fields 是否清楚 | output_fields 是否清楚 | read/write_state 是否清楚 | external_side_effects 是否清楚 | security_boundary 是否清楚 | 状态是否准确 | 问题 |
|---|---|---|---|---|---|---|---|---|
```

### 25.3 功能执行卡审查

必须逐行审查第 26.3 节，确认每个功能都有入口、函数链路、核心字段、输出/写入字段、当前状态和未完成边界。不得把相同功能重复拆成多个结论；相同功能应合并，但保留不同入口和不同副作用。

必须重点检查：

- 主模型非流式和流式是否都绑定 `/v1/chat/completions` 和 `ChatCompletionRequest`。
- 应急 RAG 是否绑定 `KnowledgeService.query`、`to_rag_context`、MiMo 生成和“不编造”边界。
- 裸数字转 UN 是否只在本地 UN 库命中时触发。
- 当前任务、状态更新、异常建单是否都标为接口封装或部分实现，真实车辆业务系统待接。
- 后台语音是否区分 outbox 入队、xiaozhi 状态预检、TTS 入队、真实设备播放完成回执。
- Redis Stream 发布、手动 worker、自动 worker、死信告警、人工审批、告警回执是否都标为基础能力或部分实现，不能写成业务库队列闭环。
- 业务库队列契约是否只标为提交契约，不标消费 ACK。
- 特殊地点、疲劳、任务时间、紧急分级是否固定 `reserved/dispatch=false`。
- smoke 脚本是否只作为联调辅助，不作为生产闭环证据。
- 本地基线采集是否区分 `pass/partial/failed`：跳过 verifier 或 xiaozhi 必须 `partial`，只更新 `security_scan_result`，不得改 `checks/signoff/result/open_risks`，禁止项矛盾上下文必须失败。

输出表：

```markdown
| 功能 | 入口准确 | 函数链路准确 | 字段完整 | 输出/写入完整 | 状态准确 | 未完成边界准确 | 问题 |
|---|---|---|---|---|---|---|---|
```

### 25.4 请求模型字段锁审查

必须逐行审查第 26.4 节与 `schemas.py` 是否一致。若模型新增字段但第 26.4 未列，标 P1；若字段可能包含敏感数据但没有治理要求，标 P0/P1。

输出表：

```markdown
| 模型 | 代码字段 | 总控字段 | 是否一致 | 治理要求是否足够 | 问题 |
|---|---|---|---|---|---|
```

### 25.5 模块函数覆盖责任审查

必须逐行审查第 26.5 节，判断每个模块是否写清了字段覆盖责任和不得误标的业务边界。模块数量可作为快速入口，但审查结论不能只看数量，必须看关键副作用。

输出表：

```markdown
| 模块 | 数量一致 | 字段覆盖责任清楚 | 不得误标边界清楚 | 仍缺函数/字段 | 优先级 |
|---|---|---|---|---|---|
```

### 25.6 审查报告同步要求

最终审查报告必须新增“第 26 节执行卡同步结果”小节，并回答：

1. 第 26.1 的覆盖基线是否与代码一致。
2. 第 26.2 的单函数记录字段是否足以约束开发。
3. 第 26.3 是否覆盖全部功能场景，是否存在状态误标。
4. 第 26.4 是否覆盖全部请求模型字段，是否存在敏感字段治理缺口。
5. 第 26.5 是否覆盖全部模块和关键副作用，是否存在“函数存在但业务未完成”的误报风险。
6. 第 26.6 的审查同步硬要求是否已落实到审查报告、TODO 和验收建议。

评分维度中必须新增：

| 维度 | 分数 | 说明 |
|---|---:|---|
| 第 26 节执行卡完整性 |  |  |
| 函数字段可实施性 |  |  |
| 模块副作用标注准确性 |  |  |
| 实现状态防误报能力 |  |  |

## 26. 总控第 27 节全功能模块函数字段执行清单审查任务

本节是本轮同步新增的强制审查任务。审查 AI 必须把《总控规格说明》第 27 节作为开发施工图来审，不允许只给“整体较完整”这类结论。必须逐行核对功能场景、模块函数族、字段读写责任和开发同步规则是否与代码、TODO、证据清单一致。

### 26.1 第 27.1 功能场景函数字段卡审查

逐行审查第 27.1 节，检查每个功能场景是否同时写清楚：

- `入口/触发` 是否与 FastAPI route、xiaozhi handler、脚本 CLI 或工作流触发一致。
- `函数族` 是否能在第 25.4.1 或第 25.4.2 中找到具体函数；如果第 27.1 写了函数但代码不存在，标 P1。
- `input_fields` 是否覆盖 Pydantic 字段、metadata、pending action、Redis message、outbox record、Settings 和外部接口字段。
- `derived_fields` 是否准确，例如 `query_params`、`un_number_source`、`knowledge_source`、`local_index_bypassed`、`rag_context`、`idempotency_key`、`broadcast_text`。
- `output_fields` 是否覆盖 HTTP 响应、OpenAI 响应、SSE、日志字段、trace 字段、Redis/outbox/queue 结果和错误分支。
- `read_state/write_state` 是否准确区分内存、SQLite、Redis、JSONL、配置文件、本地小卡索引、车辆业务系统、xiaozhi session 和外部平台。
- `external_side_effects` 是否准确区分 HTTP 提交、TTS 入队、Redis ACK、Webhook 200、业务队列提交和真实业务闭环。
- `security_boundary` 是否覆盖 token/JWT/personCode、司机信息、车辆信息、定位、业务 payload、RAG raw、LLM prompt 和日志脱敏。
- `当前状态` 和 `open_gap` 是否防止误报，尤其不能把接口封装、smoke、校验器、TTS 入队、Redis ACK、Webhook 200、Agent 本地回执写成生产闭环。

必须输出表：

```markdown
| 功能场景 | 入口准确 | 函数族可追溯 | input_fields 完整 | derived_fields 准确 | output_fields 完整 | read/write_state 准确 | external_side_effects 准确 | security_boundary 足够 | 状态/open_gap 防误报 | 问题 |
|---|---|---|---|---|---|---|---|---|---|---|
```

必须重点审查以下场景，不得遗漏：

```text
主模型普通问答
流式输出
应急 RAG 问答
知识库调试/RAG 接口
裸数字转 UN
当前任务查询
状态二次确认发起
状态二次确认提交/取消
异常上报多轮追问
异常确认建单
车辆事件接收播报
车辆事件签名与幂等
后台语音下发
播报 outbox 查询/重试/调度
业务日志写入
Redis Stream 发布
Redis Stream 手动/自动消费
Redis 死信告警与人工审批
告警回执记录
预留场景：特殊地点/疲劳/任务时间/紧急分级
工作流配置/预览/trace
配置校验
验收证据包生成/校验
xiaozhi 主动播报和插件兼容
```

### 26.2 第 27.2 模块函数族字段卡审查

逐行审查第 27.2 节，确认每个模块函数族的字段、状态和副作用与代码一致。相同 helper 可以合并审查，但合并后必须能说明具体函数落在哪个函数族中。

必须输出表：

```markdown
| 模块 | 函数族覆盖代码 | input_fields 准确 | output_fields 准确 | read_state 准确 | write_state 准确 | external_side_effects 准确 | security_boundary 准确 | current_status 准确 | 问题 |
|---|---|---|---|---|---|---|---|---|---|
```

审查时必须特别检查：

- `main.py` 是否覆盖所有 route、middleware、stream helper、知识库来源证据 helper、Redis handler、车辆事件安全 helper和业务日志 helper。
- `knowledge.py` 是否把本地小卡、远程 KB、RAG context、裸数字 UN、CAS/SDS/ERG、`knowledge_auth_header` 和不编造边界都写清楚。
- `workflow.py` 是否把普通 LLM、应急 RAG、状态确认、异常追问、pending 优先级、trace 和 dry-run 副作用都区分清楚。
- `business.py` 是否持续标为接口封装/部分实现，不得写成车辆业务系统已完成。
- `broadcast.py`、Redis 相关模块、alerts/receipts 是否明确“Agent 内部状态/ACK/回执”不等于外部业务闭环。
- `scripts/*.py` 是否明确只生成辅助报告或校验结果，不生成外部验收事实；尤其 `external_acceptance_smoke.py device/alert/queue` 只能采集或整理脱敏草稿，不能把 TTS 入队、Webhook 200、本地回执、Agent 队列发布、Redis ACK、业务队列字段缺失的 partial 写成第一阶段 pass。
- xiaozhi handler/plugin 是否区分 TTS 入队、设备在线、真实播放完成和状态工具双入口风险。

### 26.3 第 27.3 字段族读写和验收责任审查

逐行审查第 27.3 节，确认每个字段族至少回答：谁读、谁写、是否可进 LLM、是否承担幂等/审计、需要什么验收证据。

必须输出表：

```markdown
| 字段族 | 字段完整 | 读取方准确 | 写入方准确 | LLM 边界准确 | 幂等/审计职责准确 | 验收证据准确 | 问题 |
|---|---|---|---|---|---|---|---|
```

若发现以下问题，按优先级处理：

| 问题 | 优先级 |
|---|---|
| `metadata/payload/extra=allow` 可绕过 allowlist 进入 LLM | P0 |
| 经纬度被用于偏航、路线纠偏或轨迹风险 | P0 |
| token/JWT/personCode 明文可能进入日志、trace、LLM 或证据文件 | P0 |
| `event_id/biz_serial_no` 幂等职责遗漏 | P1 |
| `sources/rag_context/knowledge_source/local_index_bypassed` 未作为 RAG 验收字段 | P1 |
| TTS 入队、Redis ACK、Webhook 200、本地回执被写成外部闭环 | P1 |

### 26.4 第 27.4 开发同步规则审查

检查第 27.4 节的同步规则是否足以约束后续开发。审查 AI 必须回答：

1. 新增入口时是否要求同步第 11、20、25.1、26.3、27.1 和 AI 审查书。
2. 新增请求字段时是否要求同步 `schemas.py`、第 21、25.2、26.4、27.3 和 LLM 边界。
3. 新增配置字段时是否要求同步 `settings.py`、第 21.2、25.3、部署配置清单和第 27.2。
4. 新增业务副作用函数时是否要求同步第 25.4.1、26.5、27.1、27.2 和测试/证据。
5. helper 升级为 HTTP/Redis/SQLite/LLM/TTS 副作用函数时是否要求从第 25.4.2 升级到第 25.4.1。
6. 新增验收声明时是否要求同步外部验收证据清单和校验器，防止模板、smoke、本地基线被误报为生产闭环。

必须输出表：

```markdown
| 同步规则 | 覆盖充分 | 可执行 | 仍缺文档 | 仍缺测试/校验器 | 问题 |
|---|---|---|---|---|---|
```

### 26.5 审查报告新增内容要求

本节是第 27 节施工表审查的内容要求，最终报告章节编号以第 27 节统一输出结构为准。

最终审查报告必须包含以下内容；下方 `## 21`、`### 21.1` 至 `### 21.4` 是历史内容编号示例，不作为最终报告章节编号。最终输出时统一归并到第 27 节规定的 `## 19. 第 27 节全功能模块函数字段执行清单审查` 及其 `19.1` 至 `19.4` 子章节。

```markdown
## 21. 第 27 节全功能模块函数字段执行清单审查

### 21.1 功能场景函数字段卡审查

| 功能场景 | 入口准确 | 函数族可追溯 | input_fields 完整 | derived_fields 准确 | output_fields 完整 | read/write_state 准确 | external_side_effects 准确 | security_boundary 足够 | 状态/open_gap 防误报 | 问题 |
|---|---|---|---|---|---|---|---|---|---|---|

### 21.2 模块函数族字段卡审查

| 模块 | 函数族覆盖代码 | input_fields 准确 | output_fields 准确 | read_state 准确 | write_state 准确 | external_side_effects 准确 | security_boundary 准确 | current_status 准确 | 问题 |
|---|---|---|---|---|---|---|---|---|---|

### 21.3 字段族读写和验收责任审查

| 字段族 | 字段完整 | 读取方准确 | 写入方准确 | LLM 边界准确 | 幂等/审计职责准确 | 验收证据准确 | 问题 |
|---|---|---|---|---|---|---|---|

### 21.4 开发同步规则审查

| 同步规则 | 覆盖充分 | 可执行 | 仍缺文档 | 仍缺测试/校验器 | 问题 |
|---|---|---|---|---|---|
```

评分维度中必须新增：

| 维度 | 分数 | 说明 |
|---|---:|---|
| 第 27 节功能场景卡完整性 |  |  |
| 第 27 节模块函数族可追溯性 |  |  |
| 字段读写责任闭环 |  |  |
| LLM 和敏感字段边界 |  |  |
| 开发同步规则可执行性 |  |  |

## 27. 最终审查报告统一输出结构

审查 AI 最终输出必须按本节排序。第 19、23、25.6、26.5 节中的表格和评分维度都是内容要求，不再单独抢占章节编号。

```markdown
## 1. 总体结论
## 2. P0/P1/P2 问题清单
## 3. 数据中台和系统分层审查
## 4. 数据安全边界审查
## 5. 工程可实施性审查
## 6. 缺失文档和缺失接口审查
## 7. 第一阶段计划和验收证据审查
## 8. 接口字段逐项审查
## 9. 模块函数逐项审查
## 10. 功能场景映射审查
## 11. 字段治理审查
## 12. 任务同步矩阵审查
## 13. 代码与文档差异清单
## 14. 外部验收证据审查
## 15. 开发执行级函数字段清单审查
## 16. 路由字段契约审查
## 17. 模块函数字段审查
## 18. 第 26 节执行卡同步结果
## 19. 第 27 节全功能模块函数字段执行清单审查
## 20. 修复建议和开发 Agent 任务清单
## 21. 残余风险和不得宣称完成项
```

第 19 节必须包含 26.5 规定的 21.1-21.4 四张表，但在最终报告中统一命名为：

| 子章节 | 必填内容 |
|---|---|
| 19.1 功能场景函数字段卡审查 | 第 27.1 逐行审查表 |
| 19.2 模块函数族字段卡审查 | 第 27.2 逐行审查表 |
| 19.3 字段族读写和验收责任审查 | 第 27.3 逐行审查表 |
| 19.4 开发同步规则审查 | 第 27.4 同步规则审查表 |
