# Escort Agent 开发审查协作 TODO

日期：2026-06-19  
用途：约束开发 Agent、审查 Agent、监督 Agent 围绕总控规格和审查任务书协作，避免偏离任务。

## 1. 角色分工

| 角色 | 责任 | 禁止事项 |
|---|---|---|
| 开发 Agent | 严格按 `docs/总控规格说明.md` 实现 Agent 程序、测试和运行时验证 | 不得越过总控范围新增偏航、路线纠偏、轨迹风险判断 |
| 审查 Agent | 严格按 `docs/AI深度审查任务书.md` 审查总控与实现一致性并反馈问题 | 不直接改代码，不把预留接口当已完成 |
| 监督 Agent | 监督开发和审查是否围绕本文 TODO、总控规格、审查任务书执行 | 不替代开发或审查，不引入新业务范围 |

## 1.1 三 Agent 协作门禁

本节是每轮执行顺序。开发 Agent、审查 Agent、监督 Agent 都必须以 `docs/总控规格说明.md` v0.9、`docs/AI深度审查任务书.md` v0.9 和本文 TODO 为准。

| 阶段 | 开发 Agent | 审查 Agent | 监督 Agent | 不通过时处理 |
|---|---|---|---|---|
| 任务开始 | 先读总控第 20-27 节、TODO 第 2.1、P0/P1/P2 表，确认本轮只做总控范围内任务 | 先读 AI 审查书第 24-27 节，对应总控第 25-27 节审查任务和最终输出结构，确认本轮审查输出必须覆盖总控第 25、26、27 节 | 先读 TODO 第 1.1、2.1、4、5、6 节，确认开发和审查没有偏离 | 任一角色未读对应材料，不得判定本轮完成 |
| 开发实施 | 修改代码或文档时，同步接口字段、模块函数、功能状态、测试或验收证据 | 不直接改代码，只输出 P0/P1/P2 问题和证据 | 检查开发是否只在 TODO 范围内推进，是否新增未授权业务范围 | 发现偏航或状态误标，开发 Agent 必须先修 |
| 审查反馈 | 接收审查问题，按 P0/P1/P2 修复；不能用解释代替修复 | 按审查书输出问题表，必须区分已实现、部分实现、接口封装、接口预留、未实现、不做 | 检查审查是否覆盖总控第 27 节和外部证据缺口 | 审查缺表或漏第 27 节时，本轮审查无效 |
| 验收收口 | 运行本轮相关测试、compileall、证据包校验或文档结构校验；记录未能运行项 | 复核测试是否覆盖对应要求，不能把窄测试支持宽结论 | 检查是否把 smoke、模板、local baseline、TTS 入队、Redis ACK、Webhook 200 误写为闭环 | 外部证据缺失时只能保持 partial/open gap |

第 27 节是当前最新开发施工表。新增入口、字段、配置、业务副作用函数、helper 副作用升级或验收声明时，必须同步总控第 27.4 的规则；否则监督 Agent 应标 P1。

## 2. 当前已完成基线

| 能力 | 证据 | 状态 |
|---|---|---|
| OpenAI 兼容主模型接口 | `/v1/chat/completions`、单元测试 | 已实现 |
| MiMo `mimo-v2.5-pro` 接入 | `escort_agent/llm.py`、配置校验 | 已实现 |
| 流式输出 | SSE 单元测试 | 已实现 |
| 应急 RAG | `escort_agent/knowledge.py`、本地小卡索引、RAG 测试 | 已实现 |
| 裸数字转 UN | `_extract_bare_un`、中文数字测试 | 已实现 |
| Agent API 鉴权 | `agent_api_auth_middleware`、API 测试 | 已实现 |
| 车辆事件签名与幂等 | `event_security.py`、SQLite/Redis 幂等测试 | 已实现基础版；无 `event_id/biz_serial_no` 事件无重复保护，生产业务库幂等待后续 |
| 二次确认持久化 | `ConfirmationStore`、`RedisConfirmationStore`、SQLite/Redis 测试 | 已实现，生产业务库确认表待后续 |
| 已知当前状态的合法流转校验 | `validate_status_transition`、Workflow/API 测试 | 已实现基础版 |
| 后台语音/车辆事件播报 outbox | `BroadcastOutbox`、`RedisBroadcastOutbox`、`/admin/broadcasts`、重试测试 | 已实现基础版，Redis 共享 outbox 已复审 |
| 工作流配置、预览、trace | `workflow.py`、trace 测试 | 已实现 |
| 预留接口 reserved 响应 | `scenario_interfaces.py`、API 测试 | 已实现 |

## 2.1 当前下一步焦点

本节用于把“还要推进的真实工作”从历史已关闭项里单独拎出来。开发 Agent、审查 Agent、监督 Agent 每轮优先看这里，再回到下方 P0/P1/P2 大表核对证据。

| 焦点 | 当前口径 | 下一步证据 |
|---|---|---|
| 车辆业务系统真实联调 | 当前任务、状态更新、异常工单、业务日志仍是接口封装/降级；`scripts/business_api_smoke.py` 只是契约级/准真实联调辅助，不得宣称业务闭环完成 | 按 `docs/第一阶段外部验收证据清单.md` 建证据包；先跑只读 smoke 验证当前任务 GET；测试/预发授权后再跑 `--include-mutating`，可选 `--verify-status-readback`、`--include-queue`、`--require-business-ids` 和 `--repeat-idempotency`；用同一 `biz_serial_no` 以及报告里的可追踪业务 ID 做业务侧回读、幂等、落库和队列 ACK 证据；`--output` 报告只进受控联调目录 |
| 真实 xiaozhi 设备端到端回执 | `/agent/speak` handler、在线/TTS 预检和 `scripts/external_acceptance_smoke.py device` 采集辅助已具备，播放完成回执未闭环 | 按 `docs/第一阶段外部验收证据清单.md` 运行 `.venv/bin/python scripts/external_acceptance_smoke.py device --agent-base-url "$ESCORT_AGENT_BASE_URL" --agent-token "$ESCORT_AGENT_API_TOKEN" --xiaozhi-base-url "$XIAOZHI_SERVER_BASE_URL" --xiaozhi-token "$XIAOZHI_SERVER_API_TOKEN" --device-id "$DEVICE_ID" --biz-serial-no "$BIZ_SERIAL_NO" --heard-on-device --output reports/acceptance/<dir>/xiaozhi-device-e2e.json --markdown-output reports/acceptance/<dir>/xiaozhi-device-e2e.md`；真实设备收到播报、失败重试、播放完成或人工听到的临时证据必须由现场提供；没有自动回执时不得写成播放完成回执已闭环 |
| 外部告警平台回调和补偿 | Webhook 通知、Agent 侧告警回执、人工死信审批和 `scripts/external_acceptance_smoke.py alert` 采集辅助已具备，外部平台真实送达/补偿未闭环 | 按 `docs/第一阶段外部验收证据清单.md` 运行 `.venv/bin/python scripts/external_acceptance_smoke.py alert --agent-base-url "$ESCORT_AGENT_BASE_URL" --agent-token "$ESCORT_AGENT_API_TOKEN" --dead-letter-stream "$DEAD_LETTER_STREAM" --dead-letter-message-id "$DEAD_LETTER_MESSAGE_ID" --alert-id "$ALERT_ID" --alert-webhook-result "$ALERT_WEBHOOK_RESULT" --external-message-id "$EXTERNAL_DELIVERY_REF" --human-response "$HUMAN_RESPONSE_REF" --dead-letter-decision "$DEAD_LETTER_DECISION_REF" --replay-or-ack-result "$REPLAY_OR_ACK_REF" --output reports/acceptance/<dir>/alert-webhook-receipt.json --markdown-output reports/acceptance/<dir>/alert-webhook-receipt.md`；外部平台真实送达/人工响应回调、死信审批后的业务补偿编号必须由外部系统或人工验收提供；Webhook 200、本地回执、缺 decision/replay 的 smoke `partial` 不等于人工响应或补偿闭环 |
| 业务库生产闭环 | 业务库队列只是提交契约，不接管确认/幂等/outbox/消费 ACK；`scripts/external_acceptance_smoke.py queue` 只格式化外部提供的 ACK/补偿证据，不生成外部事实 | 按 `docs/第一阶段外部验收证据清单.md` 记录业务库确认表、幂等表、outbox、队列消费 ACK、补偿和多实例压测证据；业务方给出 `queue_id/message_id`、队列表记录和 `consumer_ack` 后运行 `.venv/bin/python scripts/external_acceptance_smoke.py queue --queue events --event-type \"$EVENT_TYPE\" --biz-serial-no \"$BIZ_SERIAL_NO\" --agent-publish-result \"$AGENT_PUBLISH_RESULT\" --queue-id \"$BUSINESS_QUEUE_ID\" --message-id \"$BUSINESS_MESSAGE_ID\" --business-queue-record \"$BUSINESS_QUEUE_RECORD_REF\" --consumer-ack \"$BUSINESS_CONSUMER_ACK_REF\" --idempotency-result \"$BUSINESS_IDEMPOTENCY_REF\" --output reports/acceptance/<dir>/business-queue-ack.json --markdown-output reports/acceptance/<dir>/business-queue-ack.md`；缺 `business_queue_record/consumer_ack` 时只能 partial |
| 远程知识库联调 | 已在 `reports/acceptance/20260619-0237-local-local-20260619-023706` 采集 direct `remote_kb_only` 和本地 Agent `full_agent_rag` 受控证据；`remote_kb=pass` 只代表该单项证据充分，第一阶段整体仍是 `manifest.result=pending`、校验 `partial` | direct 单项 KB 可运行 `.venv/bin/python scripts/remote_kb_smoke.py --base-url "$ESCORT_KB_BASE_URL" --token "$ESCORT_KB_API_TOKEN" --auth-scheme "${ESCORT_KB_AUTH_SCHEME:-bearer}" --auth-header "${ESCORT_KB_AUTH_HEADER:-Authorization}" --query "UN1203 泄漏怎么处理" --output reports/acceptance/<dir>/remote-kb-smoke.json --markdown-output reports/acceptance/<dir>/remote-kb-direct.md`，输出 `mode=remote_kb_only/rag_chain_status=remote_kb_only/agent_endpoint=not_called/llm_model=not_called/smoke_status=ok`，只能作为 `single_integration` 单项证据；完整 Agent RAG 可在 Agent 服务启动后运行 `.venv/bin/python scripts/remote_kb_smoke.py --agent-base-url "$ESCORT_AGENT_BASE_URL" --agent-token "$ESCORT_AGENT_API_TOKEN" --require-llm-rag --query "UN1203 泄漏怎么处理" --output reports/acceptance/<dir>/agent-rag-smoke.json --markdown-output reports/acceptance/<dir>/remote-kb.md`，只有 Agent 返回 `rag=true`、HTTP/业务码成功、显式 `knowledge_source=remote`、显式 `local_index_bypassed=true`、`knowledge_request_method/path` 非空、`sources` 非空、`rag_context_chars>0`、`require_llm_rag=true` 且 `llm_model` 是真实模型名时才允许 `rag_chain_status=full_agent_rag`；smoke 脚本不得从 raw 记录、sources 文本或本地小卡字段推断远程来源；`first_phase result=pass` 必须使用 `full_agent_rag`，且仍需车辆业务回读、真实设备实播、外部告警回执和三方签收；`agent_kb_without_llm/agent_empty_context/agent_trace_incomplete` 不能写成完整 RAG；脚本只写受控报告，不代表第一阶段 pass |
| 第一阶段证据包模板 | 已补 `scripts/create_acceptance_evidence_template.py`，只生成 `pending` 模板，不生成外部事实，不允许单项联调隐式选范围 | 真实联调前可运行 `.venv/bin/python scripts/create_acceptance_evidence_template.py --biz-serial-no <serial> --scope first_phase --pretty`；单项联调必须显式 `--include-business/--include-device/--include-alert/--include-queue/--include-remote-kb` |
| 第一阶段本地基线采集 | 已补 `scripts/collect_local_acceptance_baseline.py`，只采集本地测试、compileall、禁止项扫描、Markdown 结构和证据包校验 | 模板生成后可运行 `.venv/bin/python scripts/collect_local_acceptance_baseline.py reports/acceptance/<dir> --pretty`；只写 `security-scan.md` 和 `manifest.security_scan_result`，不得改外部 `checks/signoff/result/open_risks`；`--skip-xiaozhi` 或 `--skip-verifier` 只能是 `partial`；禁止项矛盾上下文必须失败；`partial` 不得写成验收 pass |
| 第一阶段证据包校验 | 已补 `scripts/verify_acceptance_evidence.py`，只能校验 manifest、`acceptance_scope`、条件文件、最低字段、三方签收角色/时间、单项 pass 内容、pass 声明和敏感明文，不生成真实外部证据 | 每个 `reports/acceptance/<dir>` 必须运行 `.venv/bin/python scripts/verify_acceptance_evidence.py reports/acceptance/<dir> --pretty`；`single_integration pass` 不得写成第一阶段总体验收 pass；`status=partial` 不得写成真实闭环完成；任一外部 check 标 `pass` 时必须通过对应证据内容校验；字段说明表、`是/pass 必填/状态回读必填` 等说明性值不得当证据；`status=failed` 必须先修证据包 |
| 当前测试证据 | 历史 `tests OK` 不能替代本轮验证 | 每轮提交前记录最新命令：Escort Agent `unittest`、xiaozhi-server 相关 `unittest`、compileall、禁止项搜索 |
| 三 Agent 协作闭环 | 本轮总控和审查书已升级到 v0.9，并新增总控第 27 节；TODO 必须持续同步三角色门禁 | 每轮至少要有开发 Agent 自查、审查 Agent P0/P1/P2 反馈、监督 Agent 偏航检查；若只做文档同步，至少运行 Markdown fence/旧口径搜索；若做代码改动，必须运行对应单测和 compileall |

## 2.1.1 本轮验证记录

| 日期 | 范围 | 命令/检查 | 结果 | 说明 |
|---|---|---|---|---|
| 2026-06-20 | Escort Agent 单测 | `.venv/bin/python -m unittest tests.test_core` | 通过，`Ran 275 tests` | 覆盖本轮 `/knowledge/query` 降级字段回归、remote KB smoke 口径修复、Agent RAG 证据字段强校验、空来源拒绝、缺失 `knowledge_request_method/path` 的 Agent RAG trace 拒绝、缺显式 `knowledge_source/local_index_bypassed` 的 Agent RAG trace 拒绝、失败码拒绝、假模型名拒绝、三方签收角色/时间校验、manifest pending 下单项 pass 内容强校验、字段说明表拒绝、设备播放回执负面值、Agent 成功码、设备显式 `online=true/tts_ready=true`、告警外部回执/ID/webhook/receipt/decision/replay 字段、业务队列 ACK 字段和 `queue_ack=not_applicable` 显式配置证据拒绝假通过 |
| 2026-06-19 | xiaozhi-server 相关单测 | `python3 -m unittest tests.test_agent_speak_handler tests.test_escort_agent_plugin`（工作目录 `../xiaozhi-server`） | 通过，`Ran 11 tests` | 只覆盖 handler/plugin 本地单测，不代表真实设备播放完成回执 |
| 2026-06-19 | Python 编译检查 | `.venv/bin/python -m compileall escort_agent scripts tests`；`../escort-agent/.venv/bin/python -m compileall core plugins_func tests`（工作目录 `../xiaozhi-server`） | 通过 | Escort Agent 与 xiaozhi-server 相关目录 compileall OK |
| 2026-06-19 | 函数计数口径 | AST 计数 `FunctionDef/AsyncFunctionDef/ClassDef` 并核对总控/审查书基线 | 通过 | `escort_agent=443`、`escort_agent/main.py=75`、`scripts=158`、`scripts/remote_kb_smoke.py=19`、`scripts/external_acceptance_smoke.py=24`、`scripts/verify_acceptance_evidence.py=62`、`xiaozhi=109`；不得把旧脚本计数或局部 xiaozhi 文件行数当最新总口径 |
| 2026-06-19 | 文档结构 | Markdown fence 计数脚本 | 通过 | `总控=56`、`AI审查书=74`、`TODO=0`、`证据清单=34`、`部署清单=26`、`审查报告=0`，均为偶数 |
| 2026-06-19 | 旧口径搜索 | `rg` 搜索旧 245 条测试记录、旧 LLM/远程证据/历史测试/旧函数计数口径 | 通过，无不当本轮口径命中 | 历史 `239 tests OK` 等引用只允许保留为历史证据，不得写成“本轮”结果 |
| 2026-06-19 | 远程 KB direct 与完整 Agent RAG 受控证据 | `scripts/remote_kb_smoke.py` direct + 本地 Agent `/knowledge/query` `--require-llm-rag` | 通过，`remote_kb=pass` 单项成立 | direct 输出 `remote_kb_only`，Agent 输出 `mode=agent_rag/rag_chain_status=full_agent_rag/knowledge_source=remote/local_index_bypassed=true/llm_model=mimo-v2.5-pro/smoke_status=ok`；已拆分 `remote-kb-direct.md` 和 `remote-kb.md`；不代表第一阶段 pass |
| 2026-06-19 | 第一阶段 pending 证据包 | `scripts/create_acceptance_evidence_template.py` + `scripts/collect_local_acceptance_baseline.py` + `scripts/verify_acceptance_evidence.py` | 本地基线 `pass`，证据包校验 `partial` | 已生成 `reports/acceptance/20260619-0237-local-local-20260619-023706`；`manifest.result=pending`，`security_scan_result.status=pass`，`business_readback/device_e2e/alert_receipt=pending`，`queue_ack=not_applicable`，`remote_kb=pass`；仍不代表第一阶段 pass |
| 2026-06-19 | 设备/告警/业务队列外部证据采集辅助与防误报门禁 | `.venv/bin/python -m unittest tests.test_core.AcceptanceEvidenceVerifierTest tests.test_core.ExternalAcceptanceSmokeScriptTest`；`.venv/bin/python -m compileall escort_agent scripts tests`；`.venv/bin/python scripts/verify_acceptance_evidence.py reports/acceptance/20260619-0237-local-local-20260619-023706 --pretty` | 通过；targeted `Ran 43 tests`；证据包校验仍为 `partial` | 单测使用 fake HTTP，不调用真实 Agent/xiaozhi/外部告警/业务队列接口；`external_acceptance_smoke.py device/alert` 只生成脱敏 JSON/Markdown 采集草稿，`queue` 只格式化外部提供的队列 ACK 字段，三者都不修改 manifest/signoff/result；校验器会拒绝缺 `playback_receipt/outbox_record_id`、`manual not heard` 等负面播放证据、Agent 失败码或设备未显式 `online=true/tts_ready=true` 的设备 pass，拒绝字段说明表、缺 `alert_webhook_result/receipt_payload/dead_letter_decision/replay_or_ack_result`、缺有效 dead-letter/alert ID、webhook/receipt 失败码的告警 pass，拒绝缺 `business_queue_record/consumer_ack` 或 queue/message id 的 queue pass，拒绝用 `Redis ACK/XACK`、Redis Stream message id、`business_queue_result`、Webhook 200、Agent 发布成功、outbox/TTS 入队、xiaozhi accepted、本地回执或告警回执冒充 `business_queue_record/consumer_ack`，以及签收角色/时间错误；alert smoke 缺 dead-letter/alert ID、webhook、external delivery、human response、decision 或 replay/ACK 时只能 partial；queue smoke 缺消费 ACK 时只能 partial，伪 ACK 时 failed；仍缺真实设备实播、外部平台送达/人工响应、业务队列消费 ACK 和三方签收 |

## 2.2 本轮审查修复记录

| 日期 | 反馈来源 | 本地可修问题 | 修复状态 |
|---|---|---|---|
| 2026-06-19 | 审查 Agent Kepler、监督 Agent Peirce | 审查发现 `playback_receipt: manual not heard evidence` 会被旧校验误放过；`_precheck_xiaozhi_device` 和 device smoke 对缺失 `online/tts_ready` 的 200 响应默认过宽；alert smoke 自身缺 dead-letter/alert ID 时可能仍显示 ok；函数计数因并行新增 queue/verifier helper 已落后 | 已修复：播放回执先判负面值，`manual not heard` 失败；主服务和 device smoke 必须显式 `online is True` 且 `tts_ready is True`；alert smoke 增加 `dead_letter_stream/dead_letter_message_id/alert_id` partial check；文档计数同步为 `scripts=158`、`external_acceptance_smoke.py=24`、`verify_acceptance_evidence.py=62`；新增对应回归测试，当前 `tests.test_core` 为 `Ran 275 tests`；证据包仍为 `partial/pending` |
| 2026-06-20 | 审查 Agent Godel、监督 Agent Copernicus、开发 Agent Boyle | 审查/监督指出 `queue_ack=not_applicable` 若只写 `queue disabled`，未来可能被误当成第一阶段 pass 的业务队列不适用证明；旧证据包仍是 `pending/partial`，不得改造成外部事实 | 已修复：`verify_acceptance_evidence.py::_queue_disabled_reason` 只接受 `business_queue_enabled=false` 或 `queue_enabled=false` 等显式配置证据；模板默认 `queue_disabled_reason` 改为 `business_queue_enabled=false`；新增 `test_acceptance_evidence_first_phase_rejects_vague_queue_disabled_reason`；总控、AI 审查书、第一阶段证据清单和审查报告同步；旧证据包仍保持 `manifest.result=pending`、校验 `partial`，没有被写成 pass |
| 2026-06-19 | 开发 Agent 自查、监督 Agent Peirce | 业务库队列 ACK 已有 verifier 字段校验和 business smoke 提交检查，但缺少专门把业务方提供的 `queue_id/message_id`、队列表记录、消费 ACK、补偿或幂等结果整理成受控 `business-queue-ack.md` 的采集辅助，人工手写容易漏字段或把 Agent publish/Redis ACK 误写成业务队列闭环 | 已新增 `external_acceptance_smoke.py queue` 子命令、`build_queue_ack_evidence` 和 `format_queue_ack_markdown`；缺 `business_queue_record/consumer_ack` 时脚本保持 partial，字段齐全时可生成 verifier 可读的 `business-queue-ack.md`；本轮继续收紧 `business_queue_record/consumer_ack` 的 proxy 拒绝，`Redis ACK/XACK`、Webhook 200、Agent 发布成功、outbox/TTS 入队、xiaozhi accepted、本地回执或告警回执不能冒充业务队列 ACK；新增 ExternalAcceptanceSmokeScriptTest 和 AcceptanceEvidenceVerifierTest 覆盖缺 ACK partial、伪 ACK failed、字段齐全 single_integration pass；同步总控、AI 审查书和第一阶段证据清单；仍不代表真实业务队列消费 ACK 已发生 |
| 2026-06-19 | 开发 Agent 自查 | Agent RAG smoke 只要求 `rag=true`、远程来源、`local_index_bypassed=true`、`rag_context_chars>0` 和 sources 非空即可标 `full_agent_rag`，未把 `knowledge_request_method/path`、成功码、`require_llm_rag`、真实模型名和显式远程来源字段纳入完整证据条件，可能让缺少知识库请求路径、MiMo 生成证明或只靠 raw 推断来源的 Agent 响应被误读为完整 RAG 证据 | 已新增 `agent_trace_incomplete` 状态；`run_agent_rag_smoke` 缺 `knowledge_request_method/path`、成功码、Agent 响应显式 `knowledge_source=remote/local_index_bypassed=true`、`require_llm_rag=true` 或真实 `llm_model` 时返回 failed，不再给 `no_fabrication_check=pass`；证据包校验器将 `agent_trace_incomplete` 视为合法但不能通过的 RAG 状态，并强制 `smoke_status=ok`、成功码和真实模型名；已补对应 RemoteKbSmokeScriptTest 和 AcceptanceEvidenceVerifierTest；本轮测试结果以第 2.1.1 节为准 |
| 2026-06-19 | 审查 Agent、监督 Agent | `/knowledge/query` 在知识库未配置时缺少 RAG/来源调试字段；总控第 27.1 将语音 RAG 和 `/knowledge/query` 字段混在同一行；AI 审查书输出章节编号重复；远程 KB direct smoke 的 `llm_answer` 字段名容易被误解为 LLM 调用；TODO 历史测试口径容易误导；证据包校验器对 full Agent RAG 额外字段缺失和 `sources: []` 空来源不够严格 | 已补 `/knowledge/query` 未配置分支同形字段和回归测试；第 27.1 拆为“语音应急 RAG 问答”和“知识库调试/RAG 接口”；AI 审查书新增最终统一输出结构；证据清单和总控明确 direct 模式 `llm_answer` 是知识库直出播报文本；校验器强制 Agent RAG 必填字段、direct 模式 `llm_model=not_called` 和空来源拒绝；此前记录过旧测试数量、compileall OK、文档 fence 和旧口径搜索 OK；当前最新验证以第 2.1.1 节为准 |
| 2026-06-18 | 审查 Agent Dirac、监督 Agent Mendel | `/logs` 被误放入纯预留接口；第 25.4.1 异常字段和 Redis Stream handler 副作用不够细；`_precheck_xiaozhi_device/_validate_vehicle_event_request` 仍在第 25.4.2；第 26.3 车辆事件、后台语音、业务日志漏标可选 Redis Stream 和业务库队列副作用；xiaozhi 状态路径单复数不一致 | 已修总控第 4.3、25.4.1、25.4.2、25.5、26.3；保留外部证据缺口为 partial，不宣称真实闭环 |
| 2026-06-18 | 开发 Agent 自查 | 证据清单要求证据包和三方签收，但缺本地校验工具，容易把缺外部文件、含敏感明文或 false pass 的证据包带入审查 | 已新增 `scripts/verify_acceptance_evidence.py` 和 `AcceptanceEvidenceVerifierTest`；已同步总控、AI 审查任务书、第一阶段证据清单；仍需真实外部证据 |
| 2026-06-18 | 审查 Agent Lagrange、监督 Agent Goodall | 校验器只看文件存在会放过占位证据；超大文本跳过扫描仍可 pass；裸前缀 token 漏检；`pass` 语义未区分第一阶段总体验收和单项联调；字段名存在但字段值为 `failed/none/not heard/local` 仍可能误 pass | 已补 `acceptance_scope`、first_phase 总体验收门禁、证据文件最低字段和值语义校验、占位文件拒绝、pass 下超大未扫描文本 failed、裸前缀 token/长 token 检测、`heard_on_device` 否定值拒绝和对应单测 |
| 2026-06-18 | 开发 Agent 自查 | 校验器能挡错误证据，但真实联调前仍缺安全模板，人工手写 manifest 容易漏字段或误写 pass | 已新增 `scripts/create_acceptance_evidence_template.py` 和 `AcceptanceEvidenceTemplateScriptTest`；模板只生成 pending 占位证据包，仍需真实外部证据和校验器 |
| 2026-06-18 | 审查 Agent Carver、监督 Agent Erdos | 证据清单漏列 `remote-kb.md` 且 manifest 示例和模板默认值不一致；远程知识库 pass 文档允许 local；校验器字段值可能被 `TODO true/confirmed` 这类模板占位误判为肯定；第 26.1 脚本/xiaozhi 数量基线曾误写 | 已修证据清单远程 KB 文件、first_phase manifest 示例、`knowledge_source=remote` 口径；校验器新增字段级 TODO/pending/待补/占位拒绝和强行模板 pass 测试；当前数量基线以总控第 26.1 和第 26.5 为准 |
| 2026-06-18 | 审查 Agent Locke、监督 Agent Huygens | 真实联调前缺可重复采集本地基线的工具；若新增工具，必须防止把本地测试或校验器 partial 误报为外部验收 pass | 已新增 `scripts/collect_local_acceptance_baseline.py` 和 `LocalAcceptanceBaselineScriptTest`；脚本只写 `security-scan.md` 与 `manifest.security_scan_result`，保留外部 checks/signoff/result/open_risks；已补禁止项真实命中失败、Markdown fence 失败、stdout 敏感值脱敏测试；总控、审查书和证据清单已同步 |
| 2026-06-18 | 监督 Agent Fermat | 本地基线脚本跳过 verifier 或 xiaozhi 时可能被误写为 pass；禁止项扫描可能被“先写不做、再写已实现”的矛盾上下文绕过；测试未直接断言 `open_risks` 不变 | 已补 `_local_results_status` 的 skip->partial 规则、`_allowed_forbidden_context` 的矛盾语义失败规则、`open_risks` 保持测试、skip partial 测试和对应文档同步；本地基线仍不产生外部验收事实 |
| 2026-06-19 | 审查 Agent Ampere、监督 Agent Gauss | 远程 KB 证据采集不能用本地小卡冒充远程；不能只写字段形态就宣称远程联调；不能把远程 KB smoke 写成完整 Agent RAG 或第一阶段 pass；证据不得泄露 token/personCode/手机号/精确位置 | 已新增 `scripts/remote_kb_smoke.py` 和 `RemoteKbSmokeScriptTest`，强制绕过本地小卡，记录 `mode`、`knowledge_request_method/path`、`request_method/request_path/remote_response_code/local_index_bypassed/agent_endpoint/rag_chain_status`；后续已扩展 Agent 模式的 `agent_request_method/path`、`agent_http_status`、`agent_response_code`、`rag_context_chars`；输出脱敏 JSON 与 `remote-kb.md`，不改 manifest；总控和证据清单已同步 |
| 2026-06-19 | 监督 Agent Euclid | 扩展完整 Agent RAG smoke 方向不偏离，但必须只作为受控联调证据采集；`remote_kb_only`、`agent_kb_without_llm`、`agent_empty_context`、`agent_trace_incomplete` 都不能写成完整 Agent RAG；`full_agent_rag` 只能在 `/knowledge/query` 返回 `rag=true`、HTTP/业务码成功、Agent 响应显式 `knowledge_source=remote`、Agent 响应显式 `local_index_bypassed=true`、`knowledge_request_method/path` 非空、`sources` 非空、`rag_context_chars>0`、`require_llm_rag=true` 且 `llm_model` 为真实模型名时使用；不得从 raw 推断远程来源 | 已新增 `run_agent_rag_smoke`、`--agent-base-url`、`--agent-token`、`--require-llm-rag`；新增 Agent 模式成功、本地小卡拒绝、`rag=false` 强制失败、缺 trace、假模型名、失败码、Markdown 脱敏输出、缺显式来源字段拒绝测试；文档同步保留不改 manifest/signoff/open_risks 和不宣称第一阶段 pass |
| 2026-06-19 | 审查 Agent、监督 Agent | `run_agent_rag_smoke` 曾可能从 Agent raw 结构或 sources 文本推断远程来源，导致没有显式 `knowledge_source=remote/local_index_bypassed=true` 的响应仍被误看成完整 RAG；AI 审查书 xiaozhi 侧 109 个函数和两个重点文件的计数口径容易混淆；部署清单缺远程 KB 鉴权变量集中说明 | 已修 smoke 口径并新增缺显式来源字段拒绝测试；总控、AI 审查书、证据清单、部署清单已同步显式来源门槛和 xiaozhi 目录级计数；部署清单新增远程 KB 配置补充；本轮验证结果以第 2.1.1 节为准 |
| 2026-06-19 | 开发 Agent 自查 | 总控和 AI 审查书已补 v0.9 和第 27 节，但 TODO 未把第 27 节纳入三 Agent 每轮门禁，可能导致审查/监督继续按旧第 25/26 节收口 | 已新增 TODO 第 1.1 三 Agent 协作门禁，并把第 27 节加入当前焦点、审查必查、监督必查和字段字典持续项；本轮仍需审查 Agent 与监督 Agent 只读复核 |
| 2026-06-19 | 开发 Agent、审查 Agent、监督 Agent | 旧版 `docs/总控规格说明-审查报告.md` 仍是 2026-06-18 结构，不能代表当前 AI 审查书第 27 节后的本轮审查；同时真实外部验收证据仍为空 | 已生成第一阶段 pending 证据包并跑本地基线；已用当前 AI 审查书第 27 节统一输出结构重写 `docs/总控规格说明-审查报告.md`；后续已补远程 KB/Agent RAG 单项证据，仍缺业务侧回读、设备实播、外部告警回执和三方签收 |
| 2026-06-19 | 审查 Agent Harvey、监督 Agent Curie、开发 Agent Descartes | 校验器会把复制的字段说明表误当证据值；设备 pass 未强校验 Agent 成功码和在线/TTS ready；告警 pass 未强校验 dead-letter/alert ID、webhook 成功码、receipt payload 成功状态；alert smoke 缺 decision/replay 也可能 `ok`；审查报告第 19 节过于汇总；当时总控第 25.4 存在批量历史占位描述 | 已收紧 `verify_acceptance_evidence.py`：字段说明表和说明性必填值拒绝、设备 success/ready 校验、告警 ID/webhook/receipt 校验；已扩展 `external_acceptance_smoke.py alert` 的 `--alert-webhook-result`、decision、replay/ACK partial 门禁；新增回归测试并同步总控、AI 审查书和证据清单；审查报告改为条件通过和持续细化口径；第 25.4 占位已由下一条 2026-06-19 记录收口 |
| 2026-06-19 | 审查 Agent Hooke、监督 Agent Raman、开发自查 | 第 25.4 有 436 行历史占位；73 行字段空描述含 keyword-only 或变参漏列；`_parent_writable` 的 `.write-check` 文件探针副作用需写明；AI 审查书把预检/事件校验放在纯 helper 口径容易放过关键安全边界 | 已将第 25.4 历史类/函数记录补成模块/函数族级字段和副作用说明，历史占位从 436 降为 0，字段空描述从 73 降为 0；已补 `_parent_writable` 创建/删除 `.write-check` 说明；已把 `_precheck_xiaozhi_device/_validate_vehicle_event_request/_check_vehicle_event_signature` 纳入 AI 审查书 24.4.1，并从纯 helper 口径排除；本轮新增脚本 helper 也已同步到函数族索引和计数基线；此项只关闭本地文档占位，不代表车辆业务、真实设备、告警平台或业务队列闭环完成 |
| 2026-06-19 | 开发自检 Agent Planck | 占位清零后仍有局部副作用错配：confirmation 写 pending/completed 被写成普通 helper；MiMo complete/stream 外调被写成解析 helper；main.py Redis stream 入口和纯 payload helper 粒度过粗；workflow 关键节点共用泛化文案；xiaozhi 插件 `_request_json/_set_pending/escort_*` 未按 HTTP、pending、业务提交、知识库查询拆分；class 行仍写空泛职责引用 | 已逐行补细：confirmation 内存/SQLite/Redis pending/completed 写入、LLM POST/stream 外调、Redis Stream 手动处理/内部 ACK/死信、workflow 状态/异常/RAG/LLM 节点、xiaozhi 插件 HTTP/pending/completed/业务状态/异常工单/知识库查询均已拆分；46 个 class 聚合行改为类级字段/职责锚点，Pydantic 模型指向第 21/25.2 字段全集；AI 审查书同步 class 行和副作用拆分检查 |
| 2026-06-19 | 开发 Agent Halley、审查 Agent Euler、监督 Agent Noether | direct KB smoke 与 Agent RAG 证据混用同一个 markdown 名称容易被误读；`ESCORT_AGENT_BASE_URL` 环境变量可能让显式 direct KB 参数误切到 Agent 模式；多个远程 KB 候选并存时校验器不应被 direct JSON 干扰完整 RAG 主证据；审查报告仍写远程 KB pending | 已拆分 `remote-kb-direct.md` 和 `remote-kb.md`；`remote_kb_smoke.py` 改为显式 direct 参数优先；`verify_acceptance_evidence.py` 增加候选排序和临时检查，优先采用完整 `remote-kb.md`；已补回归测试；审查报告/TODO/总控/AI 审查书同步；仍缺业务侧回读、真实设备实播、外部告警回执和三方签收 |

## 3. P0/P1/P2 开发 TODO

看板字段说明：

- 负责人：主责角色，不代表其他角色不用配合。
- 总控对应：对应 `docs/总控规格说明.md` 的章节。
- 验收证据：必须能通过测试、运行时接口或文档审查证明。
- 最近审查结论：审查 Agent 或监督 Agent 最新反馈。

### P0：第一阶段验收必须保持

| TODO | 负责人 | 总控对应 | 验收证据 | 最近审查结论 | 当前状态 |
|---|---|---|---|---|---|
| 所有新增接口必须受 `ESCORT_AGENT_API_TOKEN` 保护，`/health` 和 OPTIONS 例外 | 开发 Agent | 第 6、11、13.3 节 | `ApiEndpointTest.test_all_agent_routes_require_token_except_health_and_options`、`test_sensitive_endpoints_require_agent_token_when_configured`；自动遍历当前 Agent 路由；escort-agent 历史本地测试记录 `91 tests OK` | 已将手工 401 抽查升级为路由级自动化回归；Faraday 和 Feynman 复审通过；P0 继续持续检查 | 持续检查 |
| 应急 RAG 不得在知识库无结果时编造 | 开发 Agent | 第 4.5、5.1、13.5 节 | RAG 测试、prompt 审查 | 监督 Agent 要求持续防偏 | 持续检查 |
| 关键状态变更必须二次确认 | 开发 Agent | 第 5.2、11.11、13.6 节 | Workflow/API 测试 | 审查 Agent 确认状态流转边界准确 | 持续检查 |
| reserved 接口必须返回 `code=202`、`status=reserved`、`dispatch=false` | 开发 Agent | 第 11.4-11.7、12.1 节 | Scenario/API 测试；`/logs` 是业务日志适配接口，未配置业务 API 时才返回 reserved 降级 | 审查 Agent 未提出问题 | 持续检查 |
| 日志和 trace 不得暴露 token/JWT/API key/手机号/证件号 | 开发 Agent | 第 6、13.15、14.2 节 | `data_safety.py`、trace 脱敏测试 | 监督 Agent 标为 P0 保持项 | 持续检查 |

### P1：下一步优先开发

| TODO | 负责人 | 总控对应 | 验收证据 | 最近审查结论 | 当前状态 |
|---|---|---|---|---|---|
| 异常上报多轮追问流程 | 开发 Agent | 第 3.1、5.5、13.4、13.6、14、20、22 节 | `WorkflowTest.test_exception_report_collects_facts_and_confirms`、`test_exception_report_preview_does_not_write_pending`、`test_exception_report_confirm_falls_back_when_business_api_missing`、`test_pending_exception_does_not_capture_emergency_rag_question`；历史本地测试记录 `66 tests OK`；业务 API 未配置时降级文案 | Faraday 反馈 P1“异常 pending 吞应急 RAG”，开发已回修并加回归测试；本地追问和确认流程已完成，真实工单 API、后台通知、附件和升级策略仍待接 | 本地追问和确认流程已完成；总能力部分实现，业务 API 待接 |
| 业务日志接口适配 | 开发 Agent | 第 11.8、13.4、13.6、14、16.1、20、22 节 | `BusinessLogTest`、`ApiEndpointTest.test_logs_endpoint_uses_business_log_writer_when_configured`、`test_admin_speech_writes_business_log_without_blocking_dispatch`、`test_vehicle_event_writes_business_log`、`WorkflowTest.test_status_confirm_and_cancel_write_business_logs`、`test_exception_report_confirm_writes_business_log`、`test_emergency_knowledge_query_writes_business_log`；历史本地测试记录 `74 tests OK`；业务 API 未配置时 reserved 降级 | Faraday 复审通过，确认无新 P0/P1/P2；接口封装和触发点已完成，真实业务系统/审计闭环仍待联调，不得宣称日志闭环完成 | 接口适配已完成；总能力部分实现，真实业务系统/审计闭环待接 |
| 车辆业务系统当前任务和状态更新联调 | 开发 Agent | 第 5.2、5.3、13.4、16.1、17、22、24、25、26、27 节 | 已补 `BusinessApiContractTest.test_current_task_uses_contract_get_params_and_bearer_token`、`test_update_status_uses_contract_post_body_and_idempotency_serial`、`test_create_exception_uses_contract_post_body`、`test_write_log_uses_contract_post_body_and_sanitizes_payload`；已补 `BusinessApiSmokeScriptTest` 覆盖只读、变更接口、队列接口、报告脱敏、默认隐藏响应 data、可选输出文件、repeat 复用同一请求体、repeat 无 mutating 时失败、CLI repeat checks、状态更新后回读、回读状态不匹配失败、初始已是目标失败、未知目标状态失败、CLI readback checks、显式 response data 扩展脱敏、`--require-business-ids` 有 ID 通过、直接记录层 `data.id` 通过、缺 ID 失败、嵌套司机/车辆/路线 ID 不通过、无 mutating 时失败且不 POST、CLI ID checks；当前任务/状态/异常/日志 HTTP 契约测试已覆盖；真实业务系统仍需使用 `scripts/business_api_smoke.py` 产出准真实/真实联调报告和业务侧回读证据 | 最新开发/审查/监督三 agent 结论一致：smoke 脚本可作为“契约级/准真实联调准备”，但不得把 smoke 通过写成生产业务闭环、业务幂等闭环或队列 ACK；readback 只能证明当前任务接口从非目标状态回读到目标状态；business ID 检查只能证明响应暴露可追踪 ID，不能证明后台可查或落库 | 部分完成，待真实业务 API 联调和业务侧回读验收 |
| 二次确认 Redis 共享状态 | 开发 Agent | 第 13.7、21.1、21.2、22.6 节 | 已补 `RedisConfirmationStore`；`ConfirmationStoreTest.test_redis_confirmation_store_shares_pending_and_completed_serials`、`test_redis_confirmation_store_removes_expired_pending_and_completed_keys`、`test_main_uses_redis_confirmation_store_when_backend_is_redis`；Redis 后端下 pending 和 completed serial 可跨实例共享；escort-agent 历史本地测试记录 `130 tests OK`；xiaozhi-server 历史本地测试记录 `11 tests OK` | Faraday 复审通过，无 P0/P1/P2；Feynman 监督通过，无 P0/P1，状态同步 P2 已回修；已补 Redis 共享确认表；不得宣称业务库确认表或真实多实例压测已完成 | 已完成，复审关闭 |
| 车辆事件 Redis 幂等 | 开发 Agent | 第 11.3、13.13、21.1、21.2、22.6 节 | 已补 `RedisEventIdempotencyStore`；`EventIdempotencyStoreTest.test_redis_event_idempotency_store_uses_shared_nx_key`、`test_redis_event_idempotency_expired_ttl_does_not_block_reuse`、`test_main_uses_redis_event_idempotency_store_when_backend_is_redis`；`ConfigValidationTest.test_redis_backend_does_not_require_sqlite_confirmation_event_or_broadcast_paths`；Redis 后端用 `SET NX EX` 共享幂等 key；escort-agent 历史本地测试记录 `130 tests OK`；xiaozhi-server 历史本地测试记录 `11 tests OK` | Faraday 复审通过，无 P0/P1/P2；Feynman 监督通过，无 P0/P1，状态同步 P2 已回修；已补 Redis 共享事件幂等；无 `event_id/biz_serial_no` 事件仍无重复保护；业务库幂等仍待后续 | 已完成，复审关闭 |
| API 层 metadata 深度脱敏 | 开发 Agent | 第 6、13.15、14.2、20、21、22 节 | `ApiEndpointTest.test_chat_completions_sanitizes_metadata_before_workflow`、`test_workflow_preview_sanitizes_metadata_before_workflow`；`_request_metadata`；RAG prompt allowlist 既有测试 | 已补 `/v1/chat/completions` 和 `/admin/workflow/preview` 入工作流前递归脱敏；审查 Agent 和监督 Agent 复审通过 | 已完成，复审关闭 |
| xiaozhi 插件双入口重复提交保护 | 开发 Agent | 第 16.2、16.4、22.8 节 | xiaozhi-server `EscortAgentPluginStateToolGuardTest` 历史本地测试记录 `3 tests OK`；xiaozhi-server handler+plugin 历史本地测试记录 `11 tests OK`；配置和日志固定 JWT/API key 形态扫查无命中，测试脱敏假值除外；总控/xiaozhi 配置/部署文档同步 | Faraday 复审通过，Feynman 监督通过；已补 FastAPI Agent 主模型接管时插件状态工具禁用 guard；已清理 xiaozhi config 与 manager-api 日志明文凭证；已暴露凭证建议轮换 | 已完成，复审关闭 |
| xiaozhi 设备在线状态预检 | 开发 Agent | 第 11.9、16.2、16.3、20、22 节 | `ApiEndpointTest.test_admin_speech_precheck_rejects_offline_device_without_enqueue`、`test_admin_speech_precheck_rejects_tts_not_ready_without_enqueue`、`test_admin_speech_precheck_rejects_status_failure_without_enqueue`、`test_admin_speech_precheck_allows_online_device`；escort-agent 历史本地测试记录 `78 tests OK`；xiaozhi-server `AgentSpeakHandlerTest` 设备状态接口 4 个场景，历史本地测试记录 `8 tests OK` | Faraday 复审关闭 P2，确认 `503 + online=false` 保留 503；已补 xiaozhi `/agent/devices/{device_id}/status`、Agent `BusinessService.device_status` 和 `/admin/speech` 预检；真实设备端到端仍待联调 | 已完成，复审关闭 |
| 播报 outbox 自动调度器 | 开发 Agent | 第 11.9、13.4.3、20 节 | `BroadcastRetrySchedulerTest.test_scheduler_loop_dispatches_due_broadcast`、`test_scheduler_stop_cancels_slow_in_flight_tick`；历史本地测试记录 `62 tests OK`；`/admin/broadcasts/scheduler` 状态接口；不得误报生产多实例队列 | 审查 Agent 已关闭 P1；P2 stop 超时取消回修已复审关闭，未发现新的 P0/P1/P2 | 已完成，复审关闭 |
| outbox 并发重复派发防护 | 开发 Agent | 第 11.9、13.4.2、22.3 节 | `BroadcastOutboxTest.test_broadcast_dispatch_claim_prevents_duplicate_speak_calls` | 审查 Agent P1 已反馈，开发已回修，复审关闭原问题 | 已完成 |
| outbox `dispatching` 崩溃恢复 | 开发 Agent | 第 11.9、13.4.2、22.3 节 | `BroadcastOutboxTest.test_broadcast_retry_recovers_stale_dispatching_record`；历史本地测试记录 `59 tests OK`；`py_compile` 通过 | 审查 Agent 已复审关闭，未发现新的 P0/P1/P2 | 已完成，复审关闭 |
| 播报 outbox Redis 共享状态 | 开发 Agent | 第 5.4、11.3、11.9、13.4.2、17、21.1、21.2、22.3 节 | 已补 `RedisBroadcastOutbox`；`BroadcastOutboxTest.test_redis_broadcast_outbox_deduplicates_by_biz_serial_no_across_instances`、`test_redis_broadcast_outbox_recovers_orphan_serial_index`、`test_redis_broadcast_outbox_atomically_writes_serial_and_record`、`test_redis_broadcast_dispatch_claim_prevents_duplicate_speak_calls`、`test_redis_broadcast_retry_recovers_stale_dispatching_record`、`test_main_uses_redis_broadcast_outbox_when_backend_is_redis`；`ConfigValidationTest.test_redis_backend_does_not_require_sqlite_confirmation_event_or_broadcast_paths`；escort-agent 历史本地测试记录 `130 tests OK`；`py_compile` 通过 | Faraday 复审关闭 P1，确认 Lua 原子写已关闭半写入窗口；Feynman 监督通过，无 P0/P1/P2；不得把 Redis outbox 或人工死信审批接口宣称为完整 Redis Streams 队列或业务库队列闭环 | 已完成，复审关闭 |

### P2：生产增强

| TODO | 负责人 | 总控对应 | 验收证据 | 最近审查结论 | 当前状态 |
|---|---|---|---|---|---|
| Redis Streams 基础能力、告警回执和人工死信审批 | 开发 Agent | 第 4.7、9、13.7、13.13、13.4.1、13.4.2、13.12.1-13.12.6、21.1、21.2、22.2.1-22.3.5、24、25、26、27 节 | 已补 Redis Streams 发布端、底层消费/ACK/死信/重领原语、播报/事件/日志流手动 worker、可配置自动后台 worker、基础死信告警 worker、可选脱敏 Webhook 通知、Agent 侧回执记录、人工死信批准重放/拒绝接口；历史本地基线曾记录 escort-agent `239 tests OK`、xiaozhi-server `11 tests OK`、compileall OK，但不能替代本轮验证 | 当前只代表 Redis 基础能力、当前进程 worker、Agent 侧回执记录和人工审批基础版；不得宣称外部平台真实回调联调、业务补偿闭环、业务库消费 ACK 或业务库队列闭环已实现 | 部分完成；业务库消费 ACK、补偿、确认/幂等/outbox 适配和 business 共享状态后端待后续 |
| 业务库队列契约 | 开发 Agent | 第 13.4.1、16.1、21.2、22.2.1、24、25、26、27 节 | `BusinessQueueContractTest.test_business_queue_body_sanitizes_payload_and_extracts_serial`、`test_business_queue_returns_disabled_when_unconfigured`、`test_business_queue_requires_explicit_enable_flag`、`test_business_queue_posts_contract_body_and_bearer_token`、`test_business_queue_reports_business_failure_without_success_status`；`ApiEndpointTest.test_logs_endpoint_submits_business_queue_contract_when_configured`、`test_logs_endpoint_business_queue_failure_does_not_block_log_write`、`test_logs_endpoint_business_queue_timeout_does_not_wait_for_http_timeout`、`test_admin_speech_submits_business_queue_contract_when_configured`、`test_admin_speech_business_queue_failure_does_not_block_dispatch_flow`、`test_vehicle_event_submits_business_queue_contract_when_configured`、`test_reserved_vehicle_event_subroutes_do_not_submit_business_queue`；`ExternalAcceptanceSmokeScriptTest.test_queue_ack_smoke_rejects_proxy_ack_evidence`、`AcceptanceEvidenceVerifierTest.test_acceptance_evidence_rejects_queue_ack_proxy_signals` | 已补显式开关、独立超时、payload/响应 data/失败 msg 脱敏、主流程失败不阻断；只代表向业务系统提交 `queue/event_type/payload/biz_serial_no/created_at` 契约草案；本轮新增业务队列 ACK 证据防误报，拒绝用 Redis ACK/XACK、Webhook 200、Agent 发布成功、outbox/TTS 入队或本地/告警回执冒充业务消费 ACK | 契约提交已接主流程；业务库消费 ACK、补偿、确认/幂等/outbox 适配和 business 共享状态后端待后续 |
| 状态机当前任务状态自动补查 | 开发 Agent | 第 5.2、11.11、13.4、13.6、14、20、22 节 | `BusinessStatusTransitionTest.test_extract_task_status_accepts_common_business_fields`、`WorkflowTest.test_status_reply_fetches_current_task_status_before_transition_when_missing`、`test_status_preview_does_not_fetch_current_task_status_by_default`；业务 API 未配置时保持原降级；escort-agent 历史本地测试记录 `90 tests OK`；xiaozhi-server 历史本地测试记录 `11 tests OK` | 已补 `BusinessService.current_task_status()` 和 `_run_status_intent` 业务当前状态补查；Faraday 和 Feynman 复审通过；真实业务 API 联调仍归 P1 | 已完成，复审关闭 |
| 故障降级方案 | 开发 Agent | 第 5.3、5.4、13、16、17、22 节 | `docs/故障降级方案.md`；总控/审查任务书/README/部署配置清单同步；escort-agent 历史本地测试记录 `85 tests OK`；xiaozhi-server handler+plugin 历史本地测试记录 `11 tests OK`；compileall OK；配置和日志固定 JWT/API key 形态扫查无命中，测试脱敏假值除外 | Faraday 复审通过，Feynman 监督通过；已补 LLM、知识库、业务系统、xiaozhi 播报、outbox、幂等、二次确认、双入口保护降级矩阵；已清理配置和日志明文凭证；已暴露凭证建议轮换 | 已完成，复审关闭 |
| 日志留存和审计策略 | 开发 Agent | 第 6、14.2、17 节 | `docs/日志留存和审计策略.md`、`WorkflowTest.test_workflow_trace_store_compacts_to_max_records`、`ConfirmationStoreTest.test_completed_confirmation_retention_removes_old_serials`、既有事件幂等 TTL/脱敏测试；escort-agent 历史本地测试记录 `82 tests OK`；xiaozhi-server 历史本地测试记录 `8 tests OK` | Faraday 复审通过，Feynman 监督通过；已补本地 trace、确认流水、事件幂等、outbox、业务日志留存和审计边界；不宣称生产审计闭环 | 已完成，复审关闭 |
| 更完整的字段字典和第 27 节施工表 | 开发 Agent | 第 14.2、18、21、22、24、25、26、27 节 | 第 21 节已补 Pydantic 请求模型字段全集、内部结构字段全集、配置字段全集；第 22 节已补函数级字段总索引；第 24 节已补开发执行级清单；第 25.4 已把历史类/函数记录补成具体字段和副作用状态，历史“按第 22 节核对”占位清零，keyword-only/变参漏列清零，class 聚合行补成类级字段/职责锚点；本轮新增外部证据脚本 helper 已同步到函数族索引和计数基线；第 25.4.1 已压实关键副作用函数的 `input_fields/output_fields/read_state/write_state/external_side_effects/security_boundary/test_evidence/open_gap`；第 25.4.2 已归类非外调 helper 和字段治理函数；第 26 节已补功能模块函数字段执行卡；第 27 节已补全功能模块函数字段执行清单，覆盖功能场景、模块函数族、字段族读写和开发同步规则；AI 深度审查任务书已新增总控第 27 节审查任务并同步第 25.4 占位清零、class 行和副作用拆分审查 | 第 27 节用于约束后续新增入口、字段、配置、副作用函数和验收声明；不得把真实业务 API、真实设备 E2E、业务库队列提交、Webhook 外部送达/人工响应、business 共享状态后端、告警回执记录、人工死信审批接口、业务 ID 响应、smoke、证据包校验器、远程 KB smoke、Agent RAG smoke 或第 26/27 节执行卡误写为生产闭环；后续仍需对新增函数做抽样和增量复核 | 本轮文档占位和泛化副作用收口完成；外部闭环仍按第一阶段证据清单 pending/partial |
| RAG 评测集 | 开发 Agent | 第 5.1、13.5、17 节 | `docs/RAG评测集说明.md`、`tests/fixtures/rag_eval_cases.json`、`RAGEvaluationTest.test_rag_eval_cases_cover_local_cards_and_unknown_numbers`、`test_rag_eval_case_covers_empty_knowledge_without_fabrication`、`test_rag_eval_case_covers_llm_fallback_when_model_unconfigured`；escort-agent 历史本地测试记录 `85 tests OK`；xiaozhi-server 历史本地测试记录 `8 tests OK` | Faraday 复审通过，Feynman 监督通过；已补 UN1203 泄漏/火灾、裸数字 1203、中文数字一二零三、未知数字 9999、知识库空结果、LLM 未配置 fallback；CAS/SDS/ERG/远程故障仍留后续扩展 | 已完成，复审关闭 |
| 后台语音敏感内容审核 | 开发 Agent | 第 11.9、13.15、14.2、20、21、22 节 | `ApiEndpointTest.test_admin_speech_rejects_sensitive_text_without_enqueue`、`BusinessLogTest.test_sensitive_text_reasons_and_sanitize_text_mask_embedded_values`；escort-agent 历史本地测试记录 `80 tests OK`；xiaozhi-server 历史本地测试记录 `8 tests OK` | Faraday 复审通过，Feynman 监督通过；已补明显凭证、手机号、身份证号拒绝入队和日志脱敏；不宣称完整 DLP/生产级内容安全 | 已完成，复审关闭 |
| 外部接口错误文案泛化 | 开发 Agent | 第 13.9、22.7 节 | `HttpClientTest.test_http_error_message_uses_service_name`；escort-agent 历史本地测试记录 `80 tests OK` | Faraday 复审通过，已同步 `service_name` 到总控第 13.9/22.7 节 | 已完成，复审关闭 |

## 4. 审查 Agent 必查清单

审查 Agent 每轮必须覆盖：

- 接口字段是否和 `schemas.py`、`main.py` 一致。
- 模块函数是否和第 13/22/25/26/27 节一致。
- 功能场景是否能追到入口、字段、函数、副作用、状态，并与第 25 节代码级全量函数字段索引、第 26 节功能模块函数字段执行卡、第 27 节全功能模块函数字段执行清单一致。
- 外部验收是否按 `docs/第一阶段外部验收证据清单.md` 提供证据包，可用 `scripts/create_acceptance_evidence_template.py` 生成 pending 模板，并必须运行 `scripts/verify_acceptance_evidence.py`；缺业务侧回读、设备实播、外部回执或队列 ACK 时不得判为完成。
- 字段治理是否阻止敏感信息进入 LLM。
- 实现状态是否准确区分：已实现、部分实现、接口封装已实现、接口已预留、未实现、不做。
- SQLite 单实例能力是否被误表述成生产多实例能力。
- 新增代码是否违反禁止事项。

## 5. 监督 Agent 必查清单

监督 Agent 每轮必须判断：

- 开发 Agent 是否只在 P0/P1/P2 TODO 范围内推进。
- 审查 Agent 是否按 `docs/AI深度审查任务书.md` 输出问题。
- 总控、审查任务书、TODO、README、部署配置清单是否随实现同步，尤其总控第 27 节和审查书第 26 节是否被纳入本轮必查。
- 外部证据是否按 `docs/第一阶段外部验收证据清单.md` 收集；模板生成器是否只生成 pending；校验器是否通过；是否未把 evidence `partial` 写成 `pass`。
- 是否出现偏航、路线纠偏、轨迹风险判断、LLM 编造应急处置等禁止方向。
- 是否把“预留接口”或“接口封装”误报为真实业务完成。

## 6. 当前禁止事项

- 不做偏航判断。
- 不做路线纠偏。
- 不做轨迹风险判断。
- 不让 LLM 编造应急处置方案。
- 不在没有司机二次确认时提交关键业务状态。
- 不把真实 token、JWT、API key 写入代码、日志、trace 或文档。
- 不把单元测试、smoke 报告、Webhook 200、Redis ACK、业务 ID 响应、xiaozhi 在线/TTS 预检写成真实业务闭环。
- 不把 SQLite/Redis outbox、幂等表、二次确认表或业务库队列提交契约解释成生产 Redis Streams worker、业务库消费 ACK/补偿闭环或真实集群压测完成。
