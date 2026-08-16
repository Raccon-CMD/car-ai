from pathlib import Path
from typing import Any, Dict, List

from .settings import Settings


def validate_settings(settings: Settings, profile: str = "dev") -> Dict[str, Any]:
    profile = "prod" if profile == "prod" else "dev"
    checks: List[Dict[str, str]] = []
    deployment_mode = (settings.deployment_mode or "single").strip().lower()
    shared_state_backend = (settings.shared_state_backend or "sqlite").strip().lower()

    _check(
        checks,
        "agent_api_token",
        "security",
        bool(settings.agent_api_token),
        "Agent API token 已配置。",
        "Agent API token 未配置；开发环境允许，生产环境必须配置 ESCORT_AGENT_API_TOKEN。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "deployment_mode",
        "runtime",
        deployment_mode in {"single", "multi"},
        "部署模式配置有效。",
        "部署模式无效；ESCORT_AGENT_DEPLOYMENT_MODE 只能是 single 或 multi。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "shared_state_backend",
        "runtime",
        _shared_state_ready(settings, deployment_mode, shared_state_backend),
        "共享状态后端满足当前部署模式要求。",
        "多实例部署当前必须配置 ESCORT_SHARED_STATE_BACKEND=redis 并配置 ESCORT_REDIS_URL；business 共享状态后端尚未实现，SQLite 仅支持单实例。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "redis_streams",
        "runtime",
        _redis_streams_ready(settings, shared_state_backend),
        "Redis Streams 配置完整或未启用 Redis 后端。",
        "选择 Redis 共享状态时，必须配置 ESCORT_REDIS_URL、ESCORT_REDIS_STREAM_EVENTS、ESCORT_REDIS_STREAM_BROADCAST、ESCORT_REDIS_STREAM_LOGS、ESCORT_REDIS_CONSUMER_GROUP、ESCORT_REDIS_CONSUMER_NAME、ESCORT_REDIS_CONSUMER_GROUP_START_ID、ESCORT_REDIS_DEAD_LETTER_SUFFIX。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "redis_stream_auto_worker",
        "runtime",
        not settings.redis_stream_auto_worker_enabled
        or (shared_state_backend == "redis" and _redis_streams_ready(settings, shared_state_backend)),
        "Redis Stream 自动后台 worker 未启用，或 Redis 配置满足启动要求。",
        "Redis Stream 自动后台 worker 已启用，但未配置 Redis 共享状态和完整 Stream/消费者组参数。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "redis_dead_letter_alert",
        "runtime",
        not settings.redis_dead_letter_alert_enabled
        or (shared_state_backend == "redis" and _redis_streams_ready(settings, shared_state_backend)),
        "Redis 死信告警 worker 未启用，或 Redis 配置满足启动要求。",
        "Redis 死信告警 worker 已启用，但未配置 Redis 共享状态和完整 Stream/消费者组参数。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "alert_webhook",
        "alert",
        bool(settings.alert_webhook_url),
        "告警通知 Webhook 已配置。",
        "告警通知 Webhook 未配置；死信告警只会写业务日志，不会通知外部调度或告警系统。",
        error_in_prod=False,
        profile=profile,
    )
    _check(
        checks,
        "alert_receipt_store",
        "storage",
        _parent_writable(settings.alert_receipt_store_path),
        "告警回执存储路径可写。",
        "告警回执存储路径不可写；外部告警送达和人工响应回调无法本地落账。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "llm",
        "llm",
        bool(settings.llm_api_url and settings.llm_api_key and settings.llm_model),
        "LLM 配置完整。",
        "LLM 配置不完整；需要 ESCORT_AGENT_LLM_API_URL、ESCORT_AGENT_LLM_API_KEY、ESCORT_AGENT_LLM_MODEL。",
        error_in_prod=True,
        profile=profile,
    )
    local_index_exists = bool(settings.knowledge_local_index_path and Path(settings.knowledge_local_index_path).exists())
    _check(
        checks,
        "knowledge_source",
        "knowledge",
        bool(local_index_exists or settings.knowledge_base_url),
        "应急知识库来源已配置。",
        "应急知识库未配置；需要本地小卡索引 ESCORT_KB_LOCAL_INDEX 或 ESCORT_KB_BASE_URL。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "knowledge_local_index",
        "knowledge",
        local_index_exists,
        "本地应急小卡索引存在。",
        "本地应急小卡索引不存在；裸数字 UN 检索和本地 RAG 会受影响。",
        error_in_prod=False,
        profile=profile,
    )
    _check(
        checks,
        "workflow_config_path",
        "storage",
        _parent_writable(settings.workflow_config_path),
        "工作流配置路径可写。",
        "工作流配置路径不可写；/admin/workflow 保存可能失败。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "workflow_trace_path",
        "storage",
        _parent_writable(settings.workflow_trace_path),
        "工作流 trace 路径可写。",
        "工作流 trace 路径不可写；执行轨迹无法落盘。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "business_api",
        "business",
        bool(settings.business_base_url),
        "车辆业务系统 Base URL 已配置。",
        "车辆业务系统 Base URL 未配置；任务查询、状态更新、工单、业务日志仍为占位或降级。",
        error_in_prod=False,
        profile=profile,
    )
    _check(
        checks,
        "business_queue",
        "business",
        not settings.business_queue_enabled or bool(settings.business_base_url and settings.business_queue_path),
        "业务库队列未启用，或队列接口契约配置已填写。",
        "业务库队列已启用但接口未完整配置；需要 ESCORT_BUSINESS_BASE_URL 和 ESCORT_BUSINESS_QUEUE_PATH。该能力不能作为业务库队列闭环或 business 共享状态后端。",
        error_in_prod=False,
        profile=profile,
    )
    _check(
        checks,
        "vehicle_event_secret",
        "security",
        bool(settings.vehicle_event_secret),
        "车辆事件 Webhook 签名密钥已配置。",
        "车辆事件 Webhook 签名密钥未配置；/vehicle-events* 无法校验业务系统来源。",
        error_in_prod=False,
        profile=profile,
    )
    _check(
        checks,
        "vehicle_event_idempotency_store",
        "storage",
        _shared_or_parent_writable(settings.vehicle_event_idempotency_store_path, shared_state_backend),
        "车辆事件幂等存储路径可写，或 Redis 共享状态已启用。",
        "车辆事件幂等存储路径不可写；未启用 Redis 共享状态时，Webhook 重复投递保护无法持久化。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "confirmation_store",
        "storage",
        _shared_or_parent_writable(settings.confirmation_store_path, shared_state_backend),
        "二次确认存储路径可写，或 Redis 共享状态已启用。",
        "二次确认存储路径不可写；未启用 Redis 共享状态时，pending confirmation 和已完成流水无法持久化。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "broadcast_outbox_store",
        "storage",
        _shared_or_parent_writable(settings.broadcast_outbox_store_path, shared_state_backend),
        "播报 outbox 存储路径可写，或 Redis 共享状态已启用。",
        "播报 outbox 存储路径不可写；未启用 Redis 共享状态时，后台语音和车辆事件播报无法排队重试。",
        error_in_prod=True,
        profile=profile,
    )
    _check(
        checks,
        "broadcast_scheduler",
        "broadcast",
        not settings.broadcast_auto_retry_enabled
        or shared_state_backend == "redis"
        or bool(settings.broadcast_outbox_store_path),
        "播报 outbox 自动调度配置可用。",
        "播报 outbox 自动调度已启用，但 outbox 未持久化；进程重启会丢失待播报。",
        error_in_prod=False,
        profile=profile,
    )
    _check(
        checks,
        "xiaozhi_speak",
        "xiaozhi",
        bool(settings.xiaozhi_base_url),
        "xiaozhi-server 播报地址已配置。",
        "xiaozhi-server 播报地址未配置；后台语音和主动播报会降级为 accepted。",
        error_in_prod=False,
        profile=profile,
    )
    _check(
        checks,
        "cors",
        "security",
        "*" not in settings.cors_origins,
        "CORS 未使用通配来源。",
        "CORS 包含通配来源；生产环境应限定后台域名。",
        error_in_prod=False,
        profile=profile,
    )

    summary = {
        "ok": sum(1 for item in checks if item["level"] == "ok"),
        "warnings": sum(1 for item in checks if item["level"] == "warning"),
        "errors": sum(1 for item in checks if item["level"] == "error"),
    }
    status = "error" if summary["errors"] else "warning" if summary["warnings"] else "ok"
    return {
        "profile": profile,
        "status": status,
        "summary": summary,
        "checks": checks,
    }


def _shared_state_ready(settings: Settings, deployment_mode: str, shared_state_backend: str) -> bool:
    if deployment_mode != "multi":
        return True
    if shared_state_backend == "redis":
        return bool(settings.redis_url)
    return False


def _redis_streams_ready(settings: Settings, shared_state_backend: str) -> bool:
    if shared_state_backend != "redis":
        return True
    return bool(
        settings.redis_url
        and settings.redis_stream_events
        and settings.redis_stream_broadcast
        and settings.redis_stream_logs
        and settings.redis_consumer_group
        and settings.redis_consumer_name
        and settings.redis_consumer_group_start_id
        and settings.redis_dead_letter_suffix
    )


def _shared_or_parent_writable(path: str, shared_state_backend: str) -> bool:
    if shared_state_backend == "redis":
        return True
    return _parent_writable(path)


def _check(
    checks: List[Dict[str, str]],
    check_id: str,
    category: str,
    passed: bool,
    ok_message: str,
    fail_message: str,
    *,
    error_in_prod: bool,
    profile: str,
) -> None:
    if passed:
        level = "ok"
        message = ok_message
    else:
        level = "error" if error_in_prod and profile == "prod" else "warning"
        message = fail_message
    checks.append(
        {
            "id": check_id,
            "category": category,
            "level": level,
            "message": message,
        }
    )


def _parent_writable(path_value: str) -> bool:
    if not path_value:
        return False
    path = Path(path_value)
    parent = path.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
        probe = parent / ".write-check"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False
