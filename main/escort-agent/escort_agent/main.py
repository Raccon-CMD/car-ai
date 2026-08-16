import asyncio
import json
import time
import uuid
from typing import Any, AsyncIterator, Dict, Optional

from fastapi import FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from .alert_receipts import AlertReceiptStore
from .alerts import AlertNotifier
from .broadcast import BroadcastOutbox, RedisBroadcastOutbox
from .broadcast_scheduler import BroadcastRetryScheduler
from .business import BusinessService, STATUS_LABELS, new_pending_status, validate_status_transition
from .business_queue import BusinessQueuePublisher
from .chat_service import ChatService
from .config_validation import _redis_streams_ready, validate_settings
from .confirmation import ConfirmationStore, RedisConfirmationStore
from .data_safety import sanitize_for_trace, sensitive_text_reasons
from .event_security import (
    EventIdempotencyStore,
    EventSecurityError,
    RedisEventIdempotencyStore,
    event_idempotency_key,
    validate_event_signature,
)
from .http_client import ApiNotConfigured, api_ok
from .knowledge import DEFAULT_PATHS, KnowledgeService
from .llm import LLMChatClient
from .redis_streams import RedisStreamsPublisher
from .redis_dead_letter_alert_worker import RedisDeadLetterAlertWorker
from .redis_stream_auto_worker import RedisStreamAutoWorker
from .redis_stream_worker import RedisStreamWorker
from .schemas import (
    AdminSpeechRequest,
    AlertReceiptRequest,
    BroadcastRetryRequest,
    ChatCompletionRequest,
    ConfirmationRequest,
    EmergencyTriageRequest,
    EscortLogRequest,
    FatigueReminderRequest,
    KnowledgeQueryRequest,
    LocationReminderRequest,
    RedisDeadLetterDecisionRequest,
    RedisStreamProcessRequest,
    TaskStatusPrepareRequest,
    TaskTimeReminderRequest,
    VehicleEvent,
    WorkflowPreviewRequest,
    WorkflowUpdateRequest,
)
from .scenario_interfaces import (
    reserve_emergency_triage,
    reserve_fatigue_reminder,
    reserve_location_reminder,
    reserve_log_event,
    reserve_task_time_reminder,
)
from .settings import Settings
from .workflow import WorkflowConfigStore, WorkflowTraceStore, _build_emergency_rag_prompt, _is_unusable_llm_answer


def _redis_shared_state_enabled(settings: Settings) -> bool:
    return (settings.shared_state_backend or "").lower() == "redis" and bool(settings.redis_url)


def _new_confirmation_store(settings: Settings):
    if _redis_shared_state_enabled(settings):
        return RedisConfirmationStore(
            settings.confirmation_ttl_seconds,
            settings.redis_url,
            settings.confirmation_completed_retention_seconds,
        )
    return ConfirmationStore(
        settings.confirmation_ttl_seconds,
        settings.confirmation_store_path,
        settings.confirmation_completed_retention_seconds,
    )


def _new_event_idempotency_store(settings: Settings):
    if _redis_shared_state_enabled(settings):
        return RedisEventIdempotencyStore(
            settings.vehicle_event_idempotency_ttl_seconds,
            settings.redis_url,
        )
    return EventIdempotencyStore(
        settings.vehicle_event_idempotency_ttl_seconds,
        settings.vehicle_event_idempotency_store_path,
    )


def _new_broadcast_outbox(settings: Settings):
    if _redis_shared_state_enabled(settings):
        return RedisBroadcastOutbox(
            settings.redis_url,
            settings.broadcast_max_attempts,
            settings.broadcast_retry_delay_seconds,
            settings.broadcast_dispatch_lease_seconds,
        )
    return BroadcastOutbox(
        settings.broadcast_outbox_store_path,
        settings.broadcast_max_attempts,
        settings.broadcast_retry_delay_seconds,
        settings.broadcast_dispatch_lease_seconds,
    )


settings = Settings()
business = BusinessService(settings)
business_queue = BusinessQueuePublisher(settings)
alert_notifier = AlertNotifier(settings)
alert_receipts = AlertReceiptStore(settings.alert_receipt_store_path)
knowledge = KnowledgeService(settings)
confirmations = _new_confirmation_store(settings)
broadcast_outbox = _new_broadcast_outbox(settings)
broadcast_scheduler = BroadcastRetryScheduler(
    broadcast_outbox,
    business.speak,
    enabled=settings.broadcast_auto_retry_enabled,
    interval_seconds=settings.broadcast_auto_retry_interval_seconds,
    limit=settings.broadcast_auto_retry_limit,
    stop_timeout_seconds=settings.broadcast_auto_retry_stop_timeout_seconds,
)
llm = LLMChatClient(settings)
workflow_config_store = WorkflowConfigStore(settings.workflow_config_path)
workflow_trace_store = WorkflowTraceStore(settings.workflow_trace_path, settings.workflow_trace_max_records)
chat_service = ChatService(business, knowledge, confirmations, llm, workflow_config_store, workflow_trace_store)
event_idempotency_store = _new_event_idempotency_store(settings)
redis_streams = RedisStreamsPublisher(settings)
redis_stream_worker = RedisStreamWorker(redis_streams)
redis_stream_auto_worker = None
redis_dead_letter_alert_worker = None

app = FastAPI(title="AI Escort Assistant Agent", version="0.1.0")


@app.on_event("startup")
async def start_background_workers() -> None:
    await broadcast_scheduler.start()
    await _get_redis_stream_auto_worker().start()
    await _get_redis_dead_letter_alert_worker().start()


@app.on_event("shutdown")
async def stop_background_workers() -> None:
    if redis_dead_letter_alert_worker:
        await redis_dead_letter_alert_worker.stop()
    if redis_stream_auto_worker:
        await redis_stream_auto_worker.stop()
    await broadcast_scheduler.stop()


@app.middleware("http")
async def agent_api_auth_middleware(request: Request, call_next):
    if _agent_request_authorized(request):
        return await call_next(request)
    return JSONResponse({"code": 401, "msg": "unauthorized"}, status_code=401)

if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "service": settings.service_name,
        "business_api_configured": bool(settings.business_base_url),
        "business_queue_configured": business_queue.enabled,
        "alert_webhook_configured": alert_notifier.enabled,
        "alert_receipt_store_configured": bool(settings.alert_receipt_store_path),
        "knowledge_base_configured": bool(settings.knowledge_base_url),
        "xiaozhi_speak_configured": bool(settings.xiaozhi_base_url),
        "llm_configured": llm.configured,
        "llm_model": settings.llm_model,
        "workflow_config_path": settings.workflow_config_path,
        "workflow_trace_path": settings.workflow_trace_path,
    }


@app.get("/admin/business/test")
async def test_business_api(device_id: str = "") -> Dict[str, Any]:
    """测试业务系统接口连通性"""
    return await business.test_business_api(device_id)


@app.post("/v1/chat/completions")
async def chat_completions(request: ChatCompletionRequest):
    user_text = _last_user_text(request)
    request_metadata = _request_metadata(request.metadata)
    device_id = request_metadata.get("device_id") or request.user or "unknown-device"
    messages = [message.model_dump() for message in request.messages]
    if request.stream:
        pieces = chat_service.stream_reply(device_id, user_text, request_metadata, messages)
        return StreamingResponse(
            _stream_response(request.model, pieces, settings.stream_fast_ack),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    answer = await chat_service.reply(device_id, user_text, request_metadata, messages)
    return _chat_response(request.model, answer)


@app.post("/vehicle-events")
async def vehicle_events(event: VehicleEvent, request: Request) -> Dict[str, Any]:
    security_result = await _validate_vehicle_event_request(request, event.model_dump())
    if security_result:
        return security_result
    return await _process_vehicle_event(event, publish_event_stream=True, stream_source="vehicle_events")


async def _process_vehicle_event(
    event: VehicleEvent,
    *,
    publish_event_stream: bool,
    stream_source: str = "",
) -> Dict[str, Any]:
    text = _event_to_broadcast(event)
    event_payload = event.model_dump()
    stream_result = {"code": 202, "status": "skipped", "stream": settings.redis_stream_events, "message_id": ""}
    business_queue_result = await _publish_business_queue("events", event.event_type, event_payload)
    if publish_event_stream:
        stream_result = redis_streams.publish_event(
            event.event_type,
            _stream_processed_payload(event_payload, stream_source or "vehicle_events"),
        )
    if event.device_id and text:
        broadcast, created = broadcast_outbox.enqueue(
            device_id=event.device_id,
            text=text,
            priority=3,
            biz_serial_no=event.biz_serial_no or event.event_id or "",
            source=f"vehicle_event:{event.event_type}",
            payload=event_payload,
        )
        result = await broadcast_outbox.dispatch(broadcast, business.speak)
        result["created"] = created
        result["stream_result"] = stream_result
        result["business_queue_result"] = business_queue_result
        log_result = await _write_business_log(
            "vehicle_event_received",
            event_payload,
            f"车辆事件已接收：{event.event_type}",
            payload_extra={"broadcast_text": text, "dispatch_result": result},
        )
        result["log_result"] = log_result
        return {
            "code": result["code"],
            "msg": "event accepted, " + result["msg"],
            "broadcast_text": text,
            "data": result,
        }
    await _write_business_log(
        "vehicle_event_received",
        event_payload,
        f"车辆事件已接收：{event.event_type}",
        payload_extra={"broadcast_text": text},
    )
    return {
        "code": 200,
        "msg": "event accepted",
        "broadcast_text": text,
        "stream_result": stream_result,
        "business_queue_result": business_queue_result,
    }


@app.post("/vehicle-events/location")
async def vehicle_location_event(payload: LocationReminderRequest, request: Request) -> Dict[str, Any]:
    security_result = await _validate_vehicle_event_request(request, payload.model_dump())
    if security_result:
        return security_result
    return reserve_location_reminder(payload.model_dump())


@app.post("/vehicle-events/fatigue")
async def vehicle_fatigue_event(payload: FatigueReminderRequest, request: Request) -> Dict[str, Any]:
    security_result = await _validate_vehicle_event_request(request, payload.model_dump())
    if security_result:
        return security_result
    return reserve_fatigue_reminder(payload.model_dump())


@app.post("/vehicle-events/task-time")
async def vehicle_task_time_event(payload: TaskTimeReminderRequest, request: Request) -> Dict[str, Any]:
    security_result = await _validate_vehicle_event_request(request, payload.model_dump())
    if security_result:
        return security_result
    return reserve_task_time_reminder(payload.model_dump())


@app.post("/vehicle-events/emergency-triage")
async def vehicle_emergency_triage_event(payload: EmergencyTriageRequest, request: Request) -> Dict[str, Any]:
    security_result = await _validate_vehicle_event_request(request, payload.model_dump())
    if security_result:
        return security_result
    return reserve_emergency_triage(payload.model_dump())


@app.post("/emergency/triage")
async def emergency_triage(request: EmergencyTriageRequest) -> Dict[str, Any]:
    return reserve_emergency_triage(request.model_dump())


@app.post("/logs")
async def escort_logs(request: EscortLogRequest) -> Dict[str, Any]:
    payload = request.model_dump()
    stream_result = redis_streams.publish_log(
        request.event_type,
        _stream_processed_payload(sanitize_for_trace(payload), "logs_api"),
    )
    business_queue_result = await _publish_business_queue("logs", request.event_type, payload)
    result = await business.write_log(payload)
    safe_result = sanitize_for_trace(result)
    if not isinstance(safe_result, dict):
        safe_result = {"code": 500, "msg": "业务日志写入失败。", "data": None}
    safe_result["stream_result"] = sanitize_for_trace(stream_result)
    safe_result["business_queue_result"] = business_queue_result
    return safe_result


@app.post("/admin/speech")
async def admin_speech(request: AdminSpeechRequest) -> Dict[str, Any]:
    sensitive_reasons = sensitive_text_reasons(request.text)
    if sensitive_reasons:
        result = {
            "code": 400,
            "msg": "播报文本包含敏感信息，已拒绝入队。",
            "data": {"reasons": sensitive_reasons, "precheck": "admin_speech_sensitive_content"},
        }
        result["log_result"] = await _write_business_log(
            "admin_speech_rejected",
            request.model_dump(),
            result["msg"],
            level="warning",
            payload_extra={"reject_reason": "sensitive_content", "sensitive_reasons": sensitive_reasons},
        )
        return result
    status_result = await _precheck_xiaozhi_device(request.device_id)
    if status_result:
        await _write_business_log(
            "admin_speech_rejected",
            request.model_dump(),
            status_result["msg"],
            level="warning",
            payload_extra={"precheck_result": status_result},
        )
        return status_result
    broadcast, created = broadcast_outbox.enqueue(
        device_id=request.device_id,
        text=request.text,
        priority=request.priority,
        biz_serial_no=request.biz_serial_no or "",
        source="admin_speech",
        payload={},
    )
    stream_result = redis_streams.publish_broadcast("admin_speech", {"request": request.model_dump(), "broadcast": broadcast})
    business_queue_result = await _publish_business_queue(
        "broadcast",
        "admin_speech",
        {
            "biz_serial_no": request.biz_serial_no or broadcast.get("biz_serial_no") or "",
            "device_id": request.device_id,
            "request": request.model_dump(),
            "broadcast": broadcast,
        },
    )
    result = await broadcast_outbox.dispatch(broadcast, business.speak)
    result["created"] = created
    result["stream_result"] = stream_result
    result["business_queue_result"] = business_queue_result
    result["log_result"] = await _write_business_log(
        "admin_speech_dispatched",
        request.model_dump(),
        "后台语音下发已处理。",
        payload_extra={"dispatch_result": result},
    )
    return {"code": result["code"], "msg": result["msg"], "data": result}


@app.get("/admin/broadcasts")
async def list_broadcasts(
    status: str = "",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    return {"code": 0, "msg": "ok", "data": broadcast_outbox.list(status=status, limit=limit, offset=offset)}


@app.post("/admin/broadcasts/retry")
async def retry_broadcasts(request: BroadcastRetryRequest) -> Dict[str, Any]:
    return {"code": 0, "msg": "ok", "data": await broadcast_outbox.retry_due(business.speak, request.limit)}


@app.get("/admin/broadcasts/scheduler")
async def broadcast_scheduler_status() -> Dict[str, Any]:
    return {"code": 0, "msg": "ok", "data": broadcast_scheduler.status()}


@app.get("/admin/exceptions/{exception_id}")
async def get_exception(exception_id: str) -> Dict[str, Any]:
    result = await business.query_exception(exception_id)
    return {"code": result.get("code", 500), "msg": "ok", "data": result.get("data")}


@app.get("/admin/exceptions")
async def list_exceptions(
    vehicle_id: str = "",
    status: str = "",
    limit: int = Query(20, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    result = await business.list_exceptions(vehicle_id, status, limit, offset)
    return {"code": result.get("code", 500), "msg": "ok", "data": result.get("data")}


@app.put("/admin/exceptions/{exception_id}/status")
async def update_exception_status(exception_id: str, request: Request) -> Dict[str, Any]:
    body = await request.json()
    result_msg = await business.update_exception_status(
        exception_id, body.get("status", ""), body.get("remark", "")
    )
    return {"code": 200, "msg": result_msg}


@app.get("/admin/redis-streams/scheduler")
async def redis_stream_scheduler_status() -> Dict[str, Any]:
    return {"code": 0, "msg": "ok", "data": _get_redis_stream_auto_worker().status()}


@app.get("/admin/redis-streams/dead-letter-alerts/scheduler")
async def redis_dead_letter_alert_scheduler_status() -> Dict[str, Any]:
    return {"code": 0, "msg": "ok", "data": _get_redis_dead_letter_alert_worker().status()}


@app.post("/admin/redis-streams/dead-letter-alerts/process")
async def process_dead_letter_alerts(request: RedisStreamProcessRequest) -> Dict[str, Any]:
    result = await _get_redis_dead_letter_alert_worker().process(
        count=request.count,
        block_ms=request.block_ms,
        claim_stale=request.claim_stale,
        min_idle_time_ms=request.min_idle_time_ms,
        start_id=request.start_id,
    )
    return {"code": result.get("code", 200), "msg": result.get("status", "processed"), "data": result}


@app.post("/admin/redis-streams/dead-letters/decision")
async def decide_dead_letter(request: RedisDeadLetterDecisionRequest) -> Dict[str, Any]:
    payload = request.model_dump()
    result = redis_streams.decide_dead_letter(
        request.dead_letter_stream,
        request.dead_letter_message_id,
        request.action,
        decided_by=request.decided_by,
        reason=request.reason or "",
    )
    code = int(result.get("code") or 0)
    level = "info" if code < 400 else "warning"
    result["log_result"] = await _write_business_log(
        "redis_dead_letter_decided",
        payload,
        f"Redis Stream 死信审批已处理：{request.action}",
        level=level,
        payload_extra={"decision_result": result},
    )
    return {"code": result.get("code", 200), "msg": result.get("status", "decided"), "data": result}


@app.post("/admin/alerts/receipts")
async def record_alert_receipt(request: AlertReceiptRequest) -> Dict[str, Any]:
    payload = request.model_dump()
    record = alert_receipts.record(payload)
    log_result = await _write_business_log(
        "alert_receipt_recorded",
        payload,
        f"告警回执已记录：{record['status']}",
        payload_extra={"receipt": record},
    )
    return {"code": 200, "msg": "alert receipt recorded", "data": {**record, "log_result": log_result}}


@app.get("/admin/alerts/receipts")
async def list_alert_receipts(
    alert_id: str = "",
    status: str = "",
    dead_letter_stream: str = "",
    dead_letter_message_id: str = "",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    return {
        "code": 0,
        "msg": "ok",
        "data": alert_receipts.list(
            alert_id=alert_id,
            status=status,
            dead_letter_stream=dead_letter_stream,
            dead_letter_message_id=dead_letter_message_id,
            limit=limit,
            offset=offset,
        ),
    }


@app.post("/admin/redis-streams/broadcast/process")
async def process_broadcast_stream(request: RedisStreamProcessRequest) -> Dict[str, Any]:
    result = await redis_stream_worker.process(
        settings.redis_stream_broadcast,
        _handle_broadcast_stream_message,
        count=request.count,
        block_ms=request.block_ms,
        claim_stale=request.claim_stale,
        min_idle_time_ms=request.min_idle_time_ms,
        start_id=request.start_id,
    )
    return {"code": result.get("code", 200), "msg": result.get("status", "processed"), "data": result}


@app.post("/admin/redis-streams/events/process")
async def process_event_stream(request: RedisStreamProcessRequest) -> Dict[str, Any]:
    result = await redis_stream_worker.process(
        settings.redis_stream_events,
        _handle_event_stream_message,
        count=request.count,
        block_ms=request.block_ms,
        claim_stale=request.claim_stale,
        min_idle_time_ms=request.min_idle_time_ms,
        start_id=request.start_id,
    )
    return {"code": result.get("code", 200), "msg": result.get("status", "processed"), "data": result}


@app.post("/admin/redis-streams/logs/process")
async def process_log_stream(request: RedisStreamProcessRequest) -> Dict[str, Any]:
    result = await redis_stream_worker.process(
        settings.redis_stream_logs,
        _handle_log_stream_message,
        count=request.count,
        block_ms=request.block_ms,
        claim_stale=request.claim_stale,
        min_idle_time_ms=request.min_idle_time_ms,
        start_id=request.start_id,
    )
    return {"code": result.get("code", 200), "msg": result.get("status", "processed"), "data": result}


@app.post("/knowledge/query")
async def knowledge_query(request: KnowledgeQueryRequest) -> Dict[str, Any]:
    payload = request.model_dump()
    extractor = getattr(knowledge, "extract_query_params", None)
    query_params = extractor(payload) if callable(extractor) else payload
    try:
        raw = await knowledge.query(query_params)
    except ApiNotConfigured:
        request_method, request_path = _knowledge_request_evidence(query_params)
        await _write_business_log(
            "emergency_knowledge_queried",
            payload,
            "知识库调试查询失败：接口未配置。",
            level="warning",
            payload_extra={"query_params": query_params, "error": "knowledge_api_not_configured"},
        )
        return {
            "code": 503,
            "msg": "knowledge base api not configured",
            "answer": "",
            "llm_model": "not_called",
            "query_params": query_params,
            "knowledge_source": "unknown",
            "local_index_bypassed": False,
            "sources": [],
            "knowledge_request_method": request_method,
            "knowledge_request_path": request_path,
            "rag": False,
            "rag_context": "",
            "reason": "knowledge_api_not_configured",
            "raw": {},
        }
    source_evidence = _knowledge_source_evidence(raw, query_params)
    event_type = query_params.get("event_type") or request.event_type or ""
    fallback_answer = knowledge.to_voice_answer(raw, request.query, event_type)
    rag_context = ""
    to_rag_context = getattr(knowledge, "to_rag_context", None)
    if callable(to_rag_context):
        rag_context = to_rag_context(raw, request.query, event_type)
    answer = fallback_answer
    rag = False
    reason = "empty_context" if not rag_context else "llm_not_configured"
    if rag_context and getattr(llm, "configured", False):
        generated_answer = await llm.complete(
            [{"role": "user", "content": _build_emergency_rag_prompt(request.query, rag_context, query_params)}]
        )
        if not _is_unusable_llm_answer(generated_answer):
            answer = generated_answer
            rag = True
            reason = ""
        else:
            reason = "llm_unusable"
    await _write_business_log(
        "emergency_knowledge_queried",
        payload,
        "知识库调试查询已处理。",
        payload_extra={
            "answer": answer,
            "query_params": query_params,
            "rag": rag,
            "reason": reason,
            "context_chars": len(rag_context),
            "knowledge_source": source_evidence["knowledge_source"],
            "local_index_bypassed": source_evidence["local_index_bypassed"],
        },
    )
    return {
        "code": 200,
        "answer": answer,
        "llm_model": settings.llm_model if rag else "not_called",
        "query_params": query_params,
        **source_evidence,
        "rag": rag,
        "rag_context": rag_context,
        "reason": reason,
        "raw": raw,
    }


def _knowledge_source_evidence(raw: Dict[str, Any], query_params: Dict[str, Any]) -> Dict[str, Any]:
    local_source = _knowledge_raw_is_local(raw)
    remote_ok = bool(raw) and api_ok(raw) and not local_source
    request_method, request_path = _knowledge_request_evidence(query_params)
    return {
        "knowledge_source": "local" if local_source else "remote" if remote_ok else "unknown",
        "local_index_bypassed": bool(remote_ok),
        "sources": _knowledge_sources(raw),
        "knowledge_request_method": request_method,
        "knowledge_request_path": request_path,
    }


def _knowledge_request_evidence(query_params: Dict[str, Any]) -> tuple[str, str]:
    if settings.knowledge_query_path:
        return settings.knowledge_query_method, settings.knowledge_query_path
    query_type = str((query_params or {}).get("query_type") or "ai_card")
    return "GET", DEFAULT_PATHS.get(query_type, DEFAULT_PATHS["ai_card"])


def _knowledge_raw_is_local(raw: Dict[str, Any]) -> bool:
    source = str((raw or {}).get("source") or "").strip().lower()
    return source in {"local_disposal_card", "local_disposal_cards"}


def _knowledge_sources(raw: Dict[str, Any]) -> list[str]:
    sources: list[str] = []

    def add(value: Any) -> None:
        text = str(value or "").strip()
        if text and text not in sources:
            sources.append(" ".join(text.split())[:180])

    if isinstance(raw, dict):
        add(raw.get("sourceName") or raw.get("source_name"))
        data = raw.get("data")
    else:
        data = raw

    for record in _knowledge_records(data):
        add(record.get("uniqueCode") or record.get("cardCode") or record.get("id"))
        un_number = record.get("unNumber") or record.get("un_number")
        product = record.get("productChineseName") or record.get("productName") or record.get("chineseName")
        if un_number or product:
            add(" ".join(str(item) for item in (un_number, product) if item))
    return sources[:8]


def _knowledge_records(data: Any) -> list[Dict[str, Any]]:
    records: list[Dict[str, Any]] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if any(key in node for key in ("unNumber", "uniqueCode", "cardCode", "productName", "productChineseName", "casNo", "answer")):
                records.append(node)
            for value in node.values():
                if isinstance(value, (dict, list)):
                    walk(value)
        elif isinstance(node, list):
            for item in node[:8]:
                walk(item)

    walk(data)
    return records


@app.post("/tools/task-status/prepare")
async def prepare_task_status(request: TaskStatusPrepareRequest) -> Dict[str, Any]:
    if request.target_status not in STATUS_LABELS:
        return {"code": 400, "msg": "unsupported target_status"}
    allowed, reason = validate_status_transition(request.current_status, request.target_status)
    if not allowed:
        return {"code": 409, "msg": reason}
    pending = new_pending_status(
        request.device_id,
        request.target_status,
        request.task_id or "",
        request.remark or "",
        request.biz_serial_no or "",
    )
    confirmations.put(request.device_id, pending)
    return {
        "code": 200,
        "msg": f"请确认，是否将当前任务状态更新为“{STATUS_LABELS[request.target_status]}”？",
        "data": pending,
    }


@app.post("/tools/confirm")
async def confirm_action(request: ConfirmationRequest) -> Dict[str, Any]:
    return {"code": 200, "msg": await chat_service.confirm(request.device_id, request.answer)}


@app.get("/admin/workflow")
async def get_workflow() -> Dict[str, Any]:
    return {"code": 0, "msg": "ok", "data": workflow_config_store.describe()}


@app.put("/admin/workflow")
async def update_workflow(request: WorkflowUpdateRequest) -> Dict[str, Any]:
    workflow_config_store.update(request.config)
    return {"code": 0, "msg": "workflow saved", "data": workflow_config_store.describe()}


@app.post("/admin/workflow/reset")
async def reset_workflow() -> Dict[str, Any]:
    workflow_config_store.reset()
    return {"code": 0, "msg": "workflow reset", "data": workflow_config_store.describe()}


@app.post("/admin/workflow/preview")
async def preview_workflow(request: WorkflowPreviewRequest) -> Dict[str, Any]:
    messages = [message.model_dump() for message in request.messages]
    if not messages and request.text:
        messages = [{"role": "user", "content": request.text}]
    request_metadata = _request_metadata(request.metadata)
    result = await chat_service.preview(
        request.device_id,
        request.text,
        request_metadata,
        messages,
        execute_external=request.execute,
    )
    return {"code": 0, "msg": "ok", "data": result}


@app.get("/admin/workflow/traces")
async def list_workflow_traces(
    device_id: str = "",
    matched_node: str = "",
    keyword: str = "",
    dry_run: Optional[bool] = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    return {
        "code": 0,
        "msg": "ok",
        "data": workflow_trace_store.query(
            device_id=device_id,
            matched_node=matched_node,
            keyword=keyword,
            dry_run=dry_run,
            limit=limit,
            offset=offset,
        ),
    }


@app.get("/admin/workflow/traces/{trace_id}")
async def get_workflow_trace(trace_id: str) -> Dict[str, Any]:
    record = workflow_trace_store.get(trace_id)
    if not record:
        return {"code": 404, "msg": "trace not found", "data": None}
    return {"code": 0, "msg": "ok", "data": record}


@app.get("/admin/config/validation")
async def validate_config(profile: str = Query("dev", pattern="^(dev|prod)$")) -> Dict[str, Any]:
    data = validate_settings(settings, profile)
    msg = "config ok" if data["status"] == "ok" else f"config has {data['status']}"
    return {"code": 0, "msg": msg, "data": data}


def _last_user_text(request: ChatCompletionRequest) -> str:
    for message in reversed(request.messages):
        if message.role == "user":
            return message.content
    return ""


def _request_metadata(metadata: Dict[str, Any]) -> Dict[str, Any]:
    safe = sanitize_for_trace(metadata or {})
    return safe if isinstance(safe, dict) else {}


def _get_redis_stream_auto_worker() -> RedisStreamAutoWorker:
    global redis_stream_auto_worker
    if redis_stream_auto_worker is None:
        redis_stream_auto_worker = RedisStreamAutoWorker(
            redis_stream_worker,
            [
                (settings.redis_stream_broadcast, _handle_broadcast_stream_message),
                (settings.redis_stream_events, _handle_event_stream_message),
                (settings.redis_stream_logs, _handle_log_stream_message),
            ],
            enabled=settings.redis_stream_auto_worker_enabled,
            interval_seconds=settings.redis_stream_auto_worker_interval_seconds,
            count=settings.redis_stream_auto_worker_count,
            block_ms=settings.redis_stream_auto_worker_block_ms,
            claim_stale=settings.redis_stream_auto_worker_claim_stale,
            min_idle_time_ms=settings.redis_stream_auto_worker_min_idle_time_ms,
            stop_timeout_seconds=settings.redis_stream_auto_worker_stop_timeout_seconds,
            enabled_check=lambda: _redis_stream_auto_worker_ready(settings),
        )
    return redis_stream_auto_worker


def _get_redis_dead_letter_alert_worker() -> RedisDeadLetterAlertWorker:
    global redis_dead_letter_alert_worker
    if redis_dead_letter_alert_worker is None:
        redis_dead_letter_alert_worker = RedisDeadLetterAlertWorker(
            redis_streams,
            [
                settings.redis_stream_broadcast,
                settings.redis_stream_events,
                settings.redis_stream_logs,
            ],
            _handle_dead_letter_alert_message,
            enabled=settings.redis_dead_letter_alert_enabled,
            interval_seconds=settings.redis_dead_letter_alert_interval_seconds,
            count=settings.redis_dead_letter_alert_count,
            block_ms=settings.redis_dead_letter_alert_block_ms,
            claim_stale=settings.redis_dead_letter_alert_claim_stale,
            min_idle_time_ms=settings.redis_dead_letter_alert_min_idle_time_ms,
            stop_timeout_seconds=settings.redis_dead_letter_alert_stop_timeout_seconds,
            enabled_check=lambda: _redis_stream_auto_worker_ready(settings),
        )
    return redis_dead_letter_alert_worker


def _redis_stream_auto_worker_ready(current_settings: Settings) -> bool:
    backend = (current_settings.shared_state_backend or "").strip().lower()
    return _redis_shared_state_enabled(current_settings) and _redis_streams_ready(current_settings, backend)


async def _handle_dead_letter_alert_message(message: Dict[str, Any]) -> Dict[str, Any]:
    raw_fields = message.get("raw_fields") if isinstance(message.get("raw_fields"), dict) else {}
    payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
    original_stream = str(raw_fields.get("original_stream") or payload.get("original_stream") or "").strip()
    original_message_id = str(raw_fields.get("original_message_id") or payload.get("original_message_id") or "").strip()
    dead_reason = str(raw_fields.get("dead_reason") or payload.get("dead_reason") or "").strip()
    dead_at = str(raw_fields.get("dead_at") or payload.get("dead_at") or "").strip()
    alert_source = {
        "device_id": _first_payload_value(payload, "device_id"),
        "vehicle_id": _first_payload_value(payload, "vehicle_id"),
        "task_id": _first_payload_value(payload, "task_id"),
        "biz_serial_no": _first_payload_value(payload, "biz_serial_no"),
    }
    alert_payload = sanitize_for_trace(
        {
            "dead_letter_stream": message.get("stream", ""),
            "dead_letter_message_id": message.get("message_id", ""),
            "original_stream": original_stream,
            "original_message_id": original_message_id,
            "dead_reason": dead_reason,
            "dead_at": dead_at,
            "event_type": message.get("event_type", ""),
            "payload": payload,
        }
    )
    event = sanitize_for_trace(
        {
            "event_type": "redis_dead_letter_alerted",
            "device_id": alert_source.get("device_id"),
            "vehicle_id": alert_source.get("vehicle_id"),
            "task_id": alert_source.get("task_id"),
            "level": "error",
            "content": f"Redis Stream 死信告警：{original_stream or message.get('stream', '')}/{original_message_id or message.get('message_id', '')}",
            "payload": alert_payload,
            "biz_serial_no": alert_source.get("biz_serial_no"),
        }
    )
    result = await business.write_log(event)
    code = int(result.get("code") or 0)
    if code >= 400:
        raise RuntimeError(result.get("msg") or "dead-letter alert log write failed")
    alert_result = await alert_notifier.notify(event)
    alert_code = int(alert_result.get("code") or 0)
    if alert_code >= 400:
        raise RuntimeError(alert_result.get("msg") or "dead-letter alert notify failed")
    return {
        "code": code or 200,
        "status": "alerted",
        "original_stream": original_stream,
        "original_message_id": original_message_id,
        "log_result": result,
        "alert_result": alert_result,
    }


async def _handle_broadcast_stream_message(message: Dict[str, Any]) -> Dict[str, Any]:
    payload = message.get("payload") or {}
    broadcast = payload.get("broadcast") if isinstance(payload, dict) else None
    if not isinstance(broadcast, dict):
        raise ValueError("missing broadcast payload")
    record_id = str(broadcast.get("id") or "")
    if not record_id:
        raise ValueError("missing broadcast id")
    record = broadcast_outbox.get(record_id)
    if not record:
        raise ValueError("broadcast record not found in outbox")
    result = await broadcast_outbox.dispatch(record, business.speak)
    return {"code": result.get("code", 0), "status": result.get("msg", ""), "dispatch_result": result}


async def _handle_event_stream_message(message: Dict[str, Any]) -> Dict[str, Any]:
    payload = _stream_payload_dict(message)
    if _stream_already_processed(payload):
        return {"code": 202, "status": "skipped_already_processed"}

    payload = _strip_stream_processing(payload)
    event = VehicleEvent(**payload)
    event_payload = event.model_dump()
    key_type, key = event_idempotency_key(event_payload)
    idempotency_key = f"{key_type}:{key}" if key else _stream_message_idempotency_key(message)
    if not idempotency_key:
        raise ValueError("missing event idempotency key")
    if not event_idempotency_store.mark_if_new(idempotency_key):
        return {"code": 200, "status": "skipped_duplicate", "idempotency_key": idempotency_key}

    result = await _process_vehicle_event(event, publish_event_stream=False, stream_source="event_stream_worker")
    return {"code": result.get("code", 200), "status": "event_processed", "event_result": result}


async def _handle_log_stream_message(message: Dict[str, Any]) -> Dict[str, Any]:
    payload = _stream_payload_dict(message)
    if _stream_already_processed(payload):
        return {"code": 202, "status": "skipped_already_processed"}

    payload = _strip_stream_processing(payload)
    event = sanitize_for_trace(payload)
    if not isinstance(event, dict):
        raise ValueError("invalid log payload")
    if not event.get("event_type"):
        event["event_type"] = str(message.get("event_type") or "").strip()
    if not event.get("event_type"):
        raise ValueError("missing log event_type")

    result = await business.write_log(event)
    code = int(result.get("code") or 0)
    if code >= 400:
        raise RuntimeError(result.get("msg") or "business log write failed")
    return {"code": code or 200, "status": result.get("msg") or "log_processed", "log_result": result}


def _stream_payload_dict(message: Dict[str, Any]) -> Dict[str, Any]:
    payload = message.get("payload")
    if not isinstance(payload, dict):
        raise ValueError("invalid stream payload")
    return dict(payload)


def _strip_stream_processing(payload: Dict[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in payload.items() if key != "_stream_processing"}


def _stream_already_processed(payload: Dict[str, Any]) -> bool:
    marker = payload.get("_stream_processing") if isinstance(payload, dict) else None
    return isinstance(marker, dict) and marker.get("status") == "already_processed"


def _stream_processed_payload(payload: Dict[str, Any], source: str) -> Dict[str, Any]:
    safe_payload = sanitize_for_trace(payload or {})
    if not isinstance(safe_payload, dict):
        safe_payload = {"value": safe_payload}
    safe_payload["_stream_processing"] = {
        "status": "already_processed",
        "source": (source or "inline").strip(),
        "processed_at": int(time.time()),
    }
    return safe_payload


def _stream_message_idempotency_key(message: Dict[str, Any]) -> str:
    stream = str(message.get("stream") or "").strip()
    message_id = str(message.get("message_id") or message.get("id") or "").strip()
    if not stream or not message_id:
        return ""
    return f"stream_message:{stream}:{message_id}"


def _first_payload_value(value: Any, key: str) -> str:
    if isinstance(value, dict):
        if key in value and value.get(key) is not None:
            return str(value.get(key) or "").strip()
        for nested in value.values():
            found = _first_payload_value(nested, key)
            if found:
                return found
    if isinstance(value, list):
        for item in value:
            found = _first_payload_value(item, key)
            if found:
                return found
    return ""


def _chat_response(model: str, content: str) -> Dict[str, Any]:
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
    }


async def _stream_response(model: str, pieces: AsyncIterator[str], fast_ack: str = ""):
    response_id = f"chatcmpl-{uuid.uuid4().hex}"
    first = {
        "id": response_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "delta": {"role": "assistant"}, "finish_reason": None}],
    }
    yield "data: " + json.dumps(first, ensure_ascii=False) + "\n\n"

    ack_text = _normalize_fast_ack(fast_ack)
    filtering_ack = bool(ack_text)
    pending = ""
    if ack_text:
        yield "data: " + json.dumps(
            _stream_content_payload(response_id, model, ack_text),
            ensure_ascii=False,
        ) + "\n\n"

    async for piece in pieces:
        if not piece:
            continue
        if filtering_ack:
            pending += piece
            piece, done_filtering = _strip_duplicate_fast_ack(pending)
            if not done_filtering:
                continue
            filtering_ack = False
            pending = ""
            if not piece:
                continue
        payload = _stream_content_payload(response_id, model, piece)
        yield "data: " + json.dumps(payload, ensure_ascii=False) + "\n\n"

    if filtering_ack and pending:
        yield "data: " + json.dumps(
            _stream_content_payload(response_id, model, pending),
            ensure_ascii=False,
        ) + "\n\n"
    done = {
        "id": response_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
    }
    yield "data: " + json.dumps(done, ensure_ascii=False) + "\n\n"
    yield "data: [DONE]\n\n"


def _stream_content_payload(response_id: str, model: str, content: str) -> Dict[str, Any]:
    return {
        "id": response_id,
        "object": "chat.completion.chunk",
        "created": int(time.time()),
        "model": model,
        "choices": [{"index": 0, "delta": {"content": content}, "finish_reason": None}],
    }


def _normalize_fast_ack(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    if text[-1] not in "。！？!?,，；;：:":
        text += "。"
    return text


def _strip_duplicate_fast_ack(text: str) -> tuple[str, bool]:
    prefixes = (
        "收到。", "收到，", "收到,", "收到",
        "好的。", "好的，", "好的,", "好的",
        "明白。", "明白，", "明白,", "明白",
    )
    candidate = text.lstrip()
    if not candidate:
        return "", False

    for prefix in prefixes:
        if prefix.startswith(candidate) and len(candidate) < len(prefix):
            return "", False

    for prefix in sorted(prefixes, key=len, reverse=True):
        if candidate.startswith(prefix):
            remainder = candidate[len(prefix):].lstrip(" ，,。.!！?？；;：:")
            return remainder, True

    return text, True


def _event_to_broadcast(event: VehicleEvent) -> str:
    if event.event_type == "task_assigned":
        return "收到新的押运任务，请确认是否接收。"
    if event.event_type == "warning":
        return str(event.payload.get("message") or "收到后台预警，请注意安全。")
    if event.event_type == "emergency":
        return str(event.payload.get("message") or "收到应急事件，请按调度要求处置。")
    return str(event.payload.get("message") or "")


async def _write_business_log(
    event_type: str,
    source: Dict[str, Any],
    content: str,
    *,
    level: str = "info",
    payload_extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    safe_source = sanitize_for_trace(source or {})
    payload = dict(safe_source or {})
    if payload_extra:
        payload.update(sanitize_for_trace(payload_extra))
    event = sanitize_for_trace(
        {
            "event_type": event_type,
            "device_id": (safe_source or {}).get("device_id"),
            "vehicle_id": (safe_source or {}).get("vehicle_id"),
            "task_id": (safe_source or {}).get("task_id"),
            "level": level,
            "content": content,
            "payload": payload,
            "biz_serial_no": (safe_source or {}).get("biz_serial_no") or (safe_source or {}).get("event_id"),
        }
    )
    stream_result = redis_streams.publish_log(
        event_type,
        _stream_processed_payload(event, "business_log_writer"),
    )
    business_queue_result = await _publish_business_queue("logs", event_type, event)
    try:
        result = await business.write_log(event)
    except Exception as exc:  # pragma: no cover - logging must not block API flow
        result = {"code": 500, "msg": f"业务日志写入失败：{exc}", "data": None}
    safe_result = sanitize_for_trace(result)
    if not isinstance(safe_result, dict):
        safe_result = {"code": 500, "msg": "业务日志写入失败。", "data": None}
    safe_result["stream_result"] = sanitize_for_trace(stream_result)
    safe_result["business_queue_result"] = business_queue_result
    return safe_result


async def _publish_business_queue(queue: str, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    try:
        timeout = max(0.01, float(settings.business_queue_timeout_seconds or 1))
        result = await asyncio.wait_for(
            _do_publish_business_queue(queue, event_type, payload),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        result = {
            "code": 202,
            "status": "publish_timeout",
            "msg": "业务库队列提交超时，主流程已继续。",
            "data": None,
        }
    except Exception as exc:  # pragma: no cover - queue submission must not block primary flow
        result = {"code": 500, "status": "publish_failed", "msg": f"业务库队列提交失败：{exc}", "data": None}
    safe_result = sanitize_for_trace(result)
    if not isinstance(safe_result, dict):
        safe_result = {"code": 500, "status": "publish_failed", "msg": "业务库队列提交失败。", "data": None}
    return safe_result


async def _do_publish_business_queue(queue: str, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if queue == "events":
        return await business_queue.publish_event(event_type, payload)
    if queue == "broadcast":
        return await business_queue.publish_broadcast(event_type, payload)
    if queue == "logs":
        return await business_queue.publish_log(event_type, payload)
    return await business_queue.publish(queue, event_type, payload)


async def _precheck_xiaozhi_device(device_id: str) -> Optional[Dict[str, Any]]:
    if not settings.xiaozhi_base_url:
        return None
    try:
        status = await business.device_status(device_id)
    except ApiNotConfigured:
        return None
    except Exception as exc:
        return {
            "code": 503,
            "msg": f"xiaozhi设备在线状态查询失败：{exc}",
            "data": {"device_id": device_id, "online": False, "precheck": "failed"},
        }
    data = status.get("data") if isinstance(status.get("data"), dict) else {}
    online = status.get("online", data.get("online"))
    tts_ready = status.get("tts_ready", data.get("tts_ready"))
    code = status.get("code", 200)
    code_text = str(code)
    if code_text in ("0", "200") and online is True and tts_ready is True:
        return None
    if code_text == "404" or (code_text in ("0", "200") and online is False):
        msg = "设备不在线，后台语音未入队。"
        result_code = 404
    elif code_text == "409" or (code_text in ("0", "200") and tts_ready is False):
        msg = "设备TTS未就绪，后台语音未入队。"
        result_code = 409
    else:
        msg = status.get("msg") or "设备状态不可用，后台语音未入队。"
        result_code = 503 if code_text in ("0", "200") else int(code) if isinstance(code, int) and code > 0 else 503
    return {
        "code": result_code,
        "msg": msg,
        "data": {"device_id": device_id, "status": status, "precheck": "xiaozhi_device_status"},
    }


async def _validate_vehicle_event_request(request: Request, payload: Dict[str, Any]) -> Optional[Any]:
    try:
        await _check_vehicle_event_signature(request)
    except EventSecurityError as exc:
        return JSONResponse({"code": 401, "msg": str(exc), "accepted": False}, status_code=401)

    key_type, key = event_idempotency_key(payload)
    if key and not event_idempotency_store.mark_if_new(f"{key_type}:{key}"):
        return {
            "code": 200,
            "msg": "duplicate vehicle event ignored",
            "accepted": True,
            "duplicate": True,
            "idempotency_key": key,
            "idempotency_key_type": key_type,
        }
    return None


async def _check_vehicle_event_signature(request: Request) -> None:
    if not settings.vehicle_event_secret:
        return
    body = await request.body()
    validate_event_signature(
        secret=settings.vehicle_event_secret,
        body=body,
        headers=dict(request.headers),
        replay_window_seconds=settings.vehicle_event_replay_window_seconds,
    )


def _agent_request_authorized(request: Request) -> bool:
    token = settings.agent_api_token
    if not token:
        return True
    if request.method == "OPTIONS" or request.url.path == "/health":
        return True
    authorization = request.headers.get("Authorization", "").strip()
    if authorization.startswith("Bearer "):
        authorization = authorization[7:].strip()
    return authorization == token or request.headers.get("X-Agent-Token", "").strip() == token
