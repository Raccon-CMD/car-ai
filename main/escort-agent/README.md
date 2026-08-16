# AI Escort Assistant Agent

独立 FastAPI 服务，保留押运 Agent 对外接口，并先落地：

- `/v1/chat/completions`：OpenAI Chat Completions 兼容入口。
- `/vehicle-events`：接收车辆业务系统事件。
- `/admin/speech`：后台文字下发；配置 xiaozhi 后先查设备在线/TTS 就绪，再转调小智 `/agent/speak`。
- `/admin/broadcasts`、`/admin/broadcasts/retry` 与 `/admin/broadcasts/scheduler`：查询、手动重试和查看播报 outbox 自动调度状态。
- `/knowledge/query`：应急知识库问答/查询调试入口。
- `/tools/task-status/prepare` 与 `/tools/confirm`：关键节点二次确认接口。
- `/admin/workflow`：本地 Agent 编排配置、流程图和 LangGraph 评估。
- `/admin/workflow/preview`：编排试运行，默认 dry run。
- `/admin/workflow/traces`：查询本地 Agent 执行轨迹。
- `/admin/workflow/traces/{trace_id}`：查看单条执行轨迹详情。
- `/admin/config/validation`：配置校验，支持 `profile=dev/prod`。
- `/vehicle-events/location`：特殊地点/区域提醒接口预留。
- `/vehicle-events/fatigue`：疲劳驾驶提醒接口预留。
- `/vehicle-events/task-time`：任务剩余时间/超时提醒接口预留。
- `/vehicle-events/emergency-triage` 与 `/emergency/triage`：紧急情况事实抽取和升级接口预留。
- `/logs`：业务日志写入接口；配置车辆业务系统后 POST 到业务日志接口，未配置时返回 reserved。
- `/health`：健康检查。

## Run

```bash
cd main/escort-agent
python3 -m pip install -r requirements.txt
uvicorn escort_agent.main:app --host 0.0.0.0 --port 8010
```

## Config

服务会自动读取 `main/escort-agent/.env`，也可以通过环境变量覆盖：

```bash
export ESCORT_BUSINESS_BASE_URL="http://business-api"
export ESCORT_BUSINESS_API_TOKEN="..."
export ESCORT_BUSINESS_LOG_PATH="/api/escort/logs"
export ESCORT_BUSINESS_QUEUE_ENABLED="false" # 显式 true 后才提交业务库队列契约消息
export ESCORT_BUSINESS_QUEUE_PATH="/api/escort/queue/messages" # 业务库队列契约入口；不代表业务库共享状态已完成
export ESCORT_BUSINESS_QUEUE_TIMEOUT="1" # 队列提交独立超时秒数，超时不阻断主流程
export ESCORT_AGENT_DEPLOYMENT_MODE="single" # 多实例部署必须设为 multi
export ESCORT_SHARED_STATE_BACKEND="sqlite" # multi 模式当前必须改为 redis；business 后端预留
export ESCORT_REDIS_URL="" # 选择 redis 后端时必填；用于 Redis Streams 和共享状态连接
export ESCORT_REDIS_STREAM_EVENTS="escort.events"
export ESCORT_REDIS_STREAM_BROADCAST="escort.broadcast"
export ESCORT_REDIS_STREAM_LOGS="escort.logs"
export ESCORT_ALERT_WEBHOOK_URL="" # 可选；配置后 Redis 死信告警会 POST 外部告警/调度通知 Webhook
export ESCORT_ALERT_WEBHOOK_TOKEN="" # 可选；告警 Webhook Authorization
export ESCORT_ALERT_WEBHOOK_AUTH_SCHEME="bearer" # bearer 或 raw
export ESCORT_ALERT_RECEIPT_STORE="data/alert-receipts.sqlite3" # 告警送达/人工响应回执本地记录
export ESCORT_AGENT_API_TOKEN="..." # 可选；配置后除 /health 和 OPTIONS 外均要求 Authorization Bearer Token 或 X-Agent-Token
export ESCORT_VEHICLE_EVENT_SECRET="..." # 可选；配置后 /vehicle-events* 要求 HMAC-SHA256 签名
export ESCORT_VEHICLE_EVENT_REPLAY_WINDOW="300"
export ESCORT_VEHICLE_EVENT_IDEMPOTENCY_TTL="86400"
export ESCORT_VEHICLE_EVENT_IDEMPOTENCY_STORE="main/escort-agent/data/event-idempotency.sqlite3"
export ESCORT_CONFIRMATION_TTL="120"
export ESCORT_CONFIRMATION_COMPLETED_RETENTION="86400"
export ESCORT_CONFIRMATION_STORE="main/escort-agent/data/confirmations.sqlite3"
export ESCORT_BROADCAST_OUTBOX_STORE="main/escort-agent/data/broadcast-outbox.sqlite3"
export ESCORT_BROADCAST_MAX_ATTEMPTS="3"
export ESCORT_BROADCAST_RETRY_DELAY="60"
export ESCORT_BROADCAST_DISPATCH_LEASE="120"
export ESCORT_BROADCAST_AUTO_RETRY_ENABLED="false"
export ESCORT_BROADCAST_AUTO_RETRY_INTERVAL="30"
export ESCORT_BROADCAST_AUTO_RETRY_LIMIT="20"
export ESCORT_BROADCAST_AUTO_RETRY_STOP_TIMEOUT="5"
export ESCORT_KB_BASE_URL="https://shoffice.wmtechzone.club:55501/servers/harbour-emergency-card-server-test"
export ESCORT_KB_QUERY_PATH="" # 如果有自然语言问答POST接口，填这里
export ESCORT_KB_PERSON_CODE="escort-agent"
export ESCORT_KB_API_TOKEN="..."
export ESCORT_KB_AUTH_SCHEME="raw" # 该知识库要求 Authorization 直接传 JWT 原文，不加 Bearer
export ESCORT_KB_LOCAL_INDEX="main/escort-agent/data/disposal_cards.json"
export XIAOZHI_SERVER_BASE_URL="http://xiaozhi-server:8003"
export XIAOZHI_SERVER_SPEAK_PATH="/agent/speak"
export XIAOZHI_SERVER_DEVICE_STATUS_PATH="/agent/devices/{device_id}/status"
export ESCORT_AGENT_LLM_API_URL="https://token-plan-cn.xiaomimimo.com/v1/chat/completions"
export ESCORT_AGENT_LLM_API_KEY="你的小米MiMo API Key"
export ESCORT_AGENT_LLM_MODEL="mimo-v2.5-pro"
export ESCORT_AGENT_LLM_MAX_TOKENS="220"
export ESCORT_AGENT_LLM_TIMEOUT="30"
export ESCORT_AGENT_LLM_THINKING="disabled"
```

`ESCORT_KB_QUERY_PATH` 不配置时，服务会按 UN/CAS/事件类型调用处置卡查询接口。

主对话链路中的应急知识库节点采用 RAG 方式：先从司机问题和业务 metadata 中抽取 `UN编号`、`CAS号`、`事件类型`、`查询类型` 等参数，再用结构化参数查询知识库处置卡/应急字段，整理为受控上下文，最后交给 `ESCORT_AGENT_LLM_MODEL` 生成 2-4 句车载语音播报；模型不可用时会回退到知识库字段直出答案。

`/knowledge/query` 也会执行同一套参数抽取和 RAG 上下文整理，响应中返回 `query_params`、`rag`、`rag_context` 和 `reason`，便于联调时核对裸数字转 UN、知识库来源和 LLM 生成状态。

`/v1/chat/completions` 和 `/admin/workflow/preview` 在进入工作流前会对 `metadata` 做递归脱敏；`token`、`Authorization`、手机号、身份证号、JWT 等敏感值不会传入工作流明文。RAG prompt 仍只允许 `event_type`、`query_type`、`un_number`、`cas_number`、`cargo_type`、`location` 等 allowlist 字段进入模型上下文。

`/v1/chat/completions` 支持 OpenAI SSE 流式输出：请求传 `stream: true` 时，RAG 生成和大模型兜底会直接转发模型流式增量；二次确认、状态更新等确定性业务回复会以短文本块快速流出。

ASR 只识别出裸数字时会做问题 transform：如果 `1203`、`2587` 这类 4 位数字存在于本地小卡索引，会自动按 `UN1203`、`UN2587` 查询；不在小卡索引里的数字不会被误当作 UN 号。

司机上报车辆故障、无法启动、事故、货物异常时，会进入异常上报多轮追问：先收集异常类型、位置、是否有人受伤、车辆是否可移动等核心事实，字段足够后写入二次确认 pending，司机明确“确认”后才调用异常工单接口。未配置车辆业务系统时会返回降级提示，不会宣称真实工单已创建。

异常 pending 存在时，司机仍可以询问 `UN1203 泄漏怎么处理`、火灾、SDS、ERG、急救等应急知识库问题；这类高置信应急查询会优先进入 RAG，异常 pending 不会被清掉。

业务日志通过 `BusinessService.write_log()` 统一写入：`/logs`、状态确认/取消、异常上报、RAG 查询、后台语音下发和车辆事件都会尝试写日志。未配置 `ESCORT_BUSINESS_BASE_URL` 时保持 reserved 降级，不阻断主流程；日志 payload 会做敏感字段脱敏。

业务库队列已有 `BusinessQueuePublisher` 契约封装，默认路径为 `ESCORT_BUSINESS_QUEUE_PATH=/api/escort/queue/messages`；只有显式配置 `ESCORT_BUSINESS_QUEUE_ENABLED=true` 后，车辆事件、后台语音和业务日志链路才会可选提交 `queue/event_type/payload/biz_serial_no/created_at`，并做 payload、响应 data 和失败 msg 脱敏。该能力仅用于固定后续业务系统联调契约，队列提交失败或超时不阻断主流程；当前没有接管确认表、幂等表或 outbox，也不会让 `ESCORT_SHARED_STATE_BACKEND=business` 通过生产门禁。

车辆业务系统联调辅助脚本：

```bash
python scripts/business_api_smoke.py \
  --base-url "$ESCORT_BUSINESS_BASE_URL" \
  --token "$ESCORT_BUSINESS_API_TOKEN" \
  --device-id "$DEVICE_ID" \
  --task-id "$TASK_ID" \
  --output "reports/business-api-smoke-readonly.json"
```

默认只读，只验证当前任务查询。状态更新、异常工单、业务日志和业务库队列必须在测试/预发/业务方明确授权环境里显式加 `--include-mutating`，队列还要加 `--include-queue`；需要观察业务侧幂等时再加 `--repeat-idempotency`，需要状态更新后回读当前任务时再加 `--verify-status-readback`，需要要求异常/日志/已启用队列响应暴露可追踪 ID 时再加 `--require-business-ids`。回读只在初始状态不是目标且回读状态等于目标时通过；业务 ID 检查只证明响应包含 `business_id_field/business_id_value/business_id_path`，通用 `id` 仅接受响应根或 `data/result/record/item` 记录层，司机、车辆、路线、GPS、位置等嵌套对象 ID 不算。`--output` 写入的是脱敏 JSON 报告，默认隐藏响应 `data`；只有排查需要时才加 `--include-response-data`，报告仍必须保存在受控联调目录。smoke 通过只代表接口契约可达，不代表生产业务闭环、落库审计闭环、业务幂等闭环或队列消费 ACK 已完成。

日志留存和审计边界见 `docs/日志留存和审计策略.md`。本地 workflow trace 会按 `ESCORT_AGENT_WORKFLOW_TRACE_MAX_RECORDS` 压缩，确认流水和事件幂等键按 TTL 清理；正式审计仍以车辆业务系统或生产日志平台为准。

真实车辆业务系统、真实 xiaozhi 设备、外部告警平台、业务队列 ACK 和远程知识库联调必须按 `docs/第一阶段外部验收证据清单.md` 建证据包；缺业务侧回读、设备实播、外部回执或队列 ACK 时，只能标为部分完成。

故障降级规则见 `docs/故障降级方案.md`，覆盖 MiMo、知识库、车辆业务系统、xiaozhi 播报、outbox 重试、幂等和 xiaozhi 插件双入口保护。第一阶段降级文案必须明确“暂未提交/未查到/已排队”，不得误报真实业务闭环。

后台语音下发会先拒绝明显敏感文本，例如凭证、手机号、身份证号，返回业务 `code=400` 且不写入播报 outbox。配置 `XIAOZHI_SERVER_BASE_URL` 后还会调用 `XIAOZHI_SERVER_DEVICE_STATUS_PATH` 做在线/TTS 就绪预检；设备离线返回业务 `code=404`，TTS 未就绪返回 `code=409`，状态查询失败返回 `code=503`，这些情况都不会写入播报 outbox。未配置 xiaozhi 时保持本地开发降级行为，播报留在 queued 等待后续重试。

知识库检索优先级：

```text
本地小卡索引 data/disposal_cards.json
  -> 未命中再调用线上知识库接口
```

从 Excel 重新生成本地小卡索引：

```bash
python scripts/build_disposal_cards_index.py /path/to/系统小卡20250701.xlsx
```

生成后的 `data/disposal_cards.json` 会包含 `metadata.source_file`、`metadata.source_sheet`、`metadata.generated_at`、`metadata.record_count` 和 `metadata.source_sha256`，用于 RAG 数据血缘和版本排查。

RAG 评测集见 `docs/RAG评测集说明.md` 和 `tests/fixtures/rag_eval_cases.json`，覆盖 UN1203 泄漏/火灾、裸数字 1203、中文数字一二零三、未知数字、知识库空结果和 LLM 未配置 fallback。

Docker 里的 `xiaozhi-server` 已配置 `EscortAgentLLM` 指向 `http://host.docker.internal:8010/v1`，并通过本地强制配置把它作为主模型使用。
当 `force_as_main_model: true` 或 `fastapi_agent_primary: true` 时，xiaozhi 插件层状态类工具默认不提交状态、不创建异常工单，只提示由 FastAPI Agent 主链路接管，避免两套入口重复提交。

## Workflow

本地 Agent 编排配置默认保存到：

```bash
main/escort-agent/data/workflow.json
```

执行轨迹默认保存到：

```bash
main/escort-agent/data/workflow-traces.jsonl
```

管理端页面：

```text
/agent-workflow
```

LangGraph 取舍评估见：

```text
main/escort-agent/docs/workflow-langgraph-evaluation.md
```

轨迹查询支持 `device_id`、`matched_node`、`keyword`、`dry_run`、`limit`、`offset` 参数。默认最多保留 2000 条，可用 `ESCORT_AGENT_WORKFLOW_TRACE_MAX_RECORDS` 调整。

配置校验：

```bash
curl "http://127.0.0.1:8010/admin/config/validation?profile=prod"
```

生产环境必须配置 `ESCORT_AGENT_API_TOKEN`，启用后除 `/health` 和 `OPTIONS` 外的 Agent HTTP 接口都需要 `Authorization: Bearer <token>` 或 `X-Agent-Token`。

单实例部署可继续使用本地 SQLite outbox、幂等表和确认表；多实例部署必须设置 `ESCORT_AGENT_DEPLOYMENT_MODE=multi`，当前已实现的共享状态后端是 `ESCORT_SHARED_STATE_BACKEND=redis`。`business` 后端仍是预留值，当前不能作为多实例共享状态门禁通过条件。当前代码已提供配置门禁，并在 Redis 后端启用时把车辆事件、后台播报、业务日志分别发布到 `escort.events`、`escort.broadcast`、`escort.logs`，提供消费者组创建、消费、ACK、死信和 stale pending 重领基础原语，同时用 Redis key 共享二次确认 pending/completed serial、带键车辆事件幂等和播报 outbox record/serial/lock；`/admin/redis-streams/broadcast/process`、`/admin/redis-streams/events/process`、`/admin/redis-streams/logs/process` 可手动消费对应 Stream 并 ACK，`ESCORT_REDIS_STREAM_AUTO_WORKER_ENABLED=true` 可启用当前进程自动后台 worker；`/admin/redis-streams/dead-letter-alerts/process` 和 `ESCORT_REDIS_DEAD_LETTER_ALERT_ENABLED=true` 可处理基础死信告警日志；配置 `ESCORT_ALERT_WEBHOOK_URL` 后会向外部告警/调度 Webhook 发送脱敏死信告警，通知失败时保留死信 pending 等待重试；`/admin/redis-streams/dead-letters/decision` 可由人工审批后批准重放或拒绝死信，并用 Redis decision marker 防止重复审批；`/admin/alerts/receipts` 可记录外部平台送达或人工响应回调并写业务日志；配置业务库队列入口后，车辆事件、后台播报和业务日志会可选提交业务库队列契约消息。业务库确认表/幂等表/outbox 适配仍是后续 P2；Webhook 成功只代表 Agent 调用了外部入口，回执接口只代表 Agent 具备接收和落账协议，业务队列结果只代表 HTTP 契约提交尝试，不代表外部平台已联调、人工已响应、业务库消费 ACK 或业务补偿已闭环，不得把 SQLite、Redis 基础能力、Webhook 通知、回执记录或业务库队列提交解释成生产多实例闭环能力。

## Reserved Scenario Interfaces

下面这些场景接口只保留协议和固定返回结构，暂不直接调用 GPS、车辆业务库、调度系统或真实播报。接口返回 HTTP 200，业务体中的 `code` 为 `202`，`data.status` 为 `reserved`，`data.dispatch` 为 `false`，`data.pending_integrations` 标明后续要接的外部能力。`POST /logs` 已是业务日志入口，不属于本列表。

```text
POST /vehicle-events/location
POST /vehicle-events/fatigue
POST /vehicle-events/task-time
POST /vehicle-events/emergency-triage
POST /emergency/triage
```

示例：

```json
{
  "device_id": "device-1",
  "vehicle_id": "沪A12345",
  "task_id": "task-1",
  "area_type": "port",
  "area_name": "上海港",
  "biz_serial_no": "biz-001"
}
```
