import os
from dataclasses import dataclass
from pathlib import Path


def _load_local_env() -> None:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_local_env()


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_bool(name: str, default: bool = False) -> bool:
    value = _env(name)
    if not value:
        return default
    return value.lower() in {"1", "true", "yes", "y", "on"}


@dataclass(frozen=True)
class Settings:
    service_name: str = "escort-agent"
    deployment_mode: str = _env("ESCORT_AGENT_DEPLOYMENT_MODE", "single").lower()
    shared_state_backend: str = _env("ESCORT_SHARED_STATE_BACKEND", "sqlite").lower()
    redis_url: str = _env("ESCORT_REDIS_URL")
    redis_stream_events: str = _env("ESCORT_REDIS_STREAM_EVENTS", "escort.events")
    redis_stream_broadcast: str = _env("ESCORT_REDIS_STREAM_BROADCAST", "escort.broadcast")
    redis_stream_logs: str = _env("ESCORT_REDIS_STREAM_LOGS", "escort.logs")
    redis_consumer_group: str = _env("ESCORT_REDIS_CONSUMER_GROUP", "escort-agent")
    redis_consumer_name: str = _env("ESCORT_REDIS_CONSUMER_NAME", "escort-agent")
    redis_consumer_group_start_id: str = _env("ESCORT_REDIS_CONSUMER_GROUP_START_ID", "0-0")
    redis_dead_letter_suffix: str = _env("ESCORT_REDIS_DEAD_LETTER_SUFFIX", ".dead")
    redis_stream_auto_worker_enabled: bool = _env_bool("ESCORT_REDIS_STREAM_AUTO_WORKER_ENABLED", False)
    redis_stream_auto_worker_interval_seconds: float = float(_env("ESCORT_REDIS_STREAM_AUTO_WORKER_INTERVAL", "30"))
    redis_stream_auto_worker_count: int = int(_env("ESCORT_REDIS_STREAM_AUTO_WORKER_COUNT", "10"))
    redis_stream_auto_worker_block_ms: int = int(_env("ESCORT_REDIS_STREAM_AUTO_WORKER_BLOCK_MS", "0"))
    redis_stream_auto_worker_claim_stale: bool = _env_bool("ESCORT_REDIS_STREAM_AUTO_WORKER_CLAIM_STALE", False)
    redis_stream_auto_worker_min_idle_time_ms: int = int(_env("ESCORT_REDIS_STREAM_AUTO_WORKER_MIN_IDLE_MS", "60000"))
    redis_stream_auto_worker_stop_timeout_seconds: float = float(_env("ESCORT_REDIS_STREAM_AUTO_WORKER_STOP_TIMEOUT", "5"))
    redis_dead_letter_alert_enabled: bool = _env_bool("ESCORT_REDIS_DEAD_LETTER_ALERT_ENABLED", False)
    redis_dead_letter_alert_interval_seconds: float = float(_env("ESCORT_REDIS_DEAD_LETTER_ALERT_INTERVAL", "60"))
    redis_dead_letter_alert_count: int = int(_env("ESCORT_REDIS_DEAD_LETTER_ALERT_COUNT", "10"))
    redis_dead_letter_alert_block_ms: int = int(_env("ESCORT_REDIS_DEAD_LETTER_ALERT_BLOCK_MS", "0"))
    redis_dead_letter_alert_claim_stale: bool = _env_bool("ESCORT_REDIS_DEAD_LETTER_ALERT_CLAIM_STALE", False)
    redis_dead_letter_alert_min_idle_time_ms: int = int(_env("ESCORT_REDIS_DEAD_LETTER_ALERT_MIN_IDLE_MS", "60000"))
    redis_dead_letter_alert_stop_timeout_seconds: float = float(_env("ESCORT_REDIS_DEAD_LETTER_ALERT_STOP_TIMEOUT", "5"))
    alert_webhook_url: str = _env("ESCORT_ALERT_WEBHOOK_URL")
    alert_webhook_token: str = _env("ESCORT_ALERT_WEBHOOK_TOKEN")
    alert_webhook_auth_scheme: str = _env("ESCORT_ALERT_WEBHOOK_AUTH_SCHEME", "bearer")
    alert_webhook_timeout_seconds: float = float(_env("ESCORT_ALERT_WEBHOOK_TIMEOUT", _env("ESCORT_REQUEST_TIMEOUT", "8")))
    alert_receipt_store_path: str = _env(
        "ESCORT_ALERT_RECEIPT_STORE",
        str(Path(__file__).resolve().parents[1] / "data" / "alert-receipts.sqlite3"),
    )
    agent_api_token: str = _env("ESCORT_AGENT_API_TOKEN")
    business_base_url: str = _env("ESCORT_BUSINESS_BASE_URL")
    business_api_token: str = _env("ESCORT_BUSINESS_API_TOKEN")
    business_current_task_path: str = _env("ESCORT_BUSINESS_CURRENT_TASK_PATH", "/api/escort/tasks/current")
    business_update_status_path: str = _env("ESCORT_BUSINESS_UPDATE_STATUS_PATH", "/api/escort/tasks/status")
    business_exception_path: str = _env("ESCORT_BUSINESS_EXCEPTION_PATH", "/api/escort/exceptions")
    business_exception_query_path: str = _env("ESCORT_BUSINESS_EXCEPTION_QUERY_PATH", "/api/escort/exceptions/{exception_id}")
    business_exception_list_path: str = _env("ESCORT_BUSINESS_EXCEPTION_LIST_PATH", "/api/escort/exceptions")
    business_exception_status_path: str = _env("ESCORT_BUSINESS_EXCEPTION_STATUS_PATH", "/api/escort/exceptions/{exception_id}/status")
    business_log_path: str = _env("ESCORT_BUSINESS_LOG_PATH", "/api/escort/logs")
    # 业务系统任务接口（对应 /apis/task/*）
    business_task_list_path: str = _env("ESCORT_BUSINESS_TASK_LIST_PATH", "/apis/task/GetAppTaskList")
    business_task_detail_path: str = _env("ESCORT_BUSINESS_TASK_DETAIL_PATH", "/apis/task/GetAppTaskDetail")
    business_update_task_status_path: str = _env("ESCORT_BUSINESS_UPDATE_TASK_STATUS_PATH", "/apis/task/UpdateTaskStatus")
    business_add_cargo_damaged_path: str = _env("ESCORT_BUSINESS_ADD_CARGO_DAMAGED_PATH", "/apis/task/AddCargoDamaged")
    # 车辆内部标识（用于对接业务系统 innerNo）
    vehicle_inner_no: str = _env("ESCORT_VEHICLE_INNER_NO", "")
    business_queue_enabled: bool = _env_bool("ESCORT_BUSINESS_QUEUE_ENABLED", False)
    business_queue_path: str = _env("ESCORT_BUSINESS_QUEUE_PATH", "/api/escort/queue/messages")
    business_queue_timeout_seconds: float = float(_env("ESCORT_BUSINESS_QUEUE_TIMEOUT", "1"))
    vehicle_event_secret: str = _env("ESCORT_VEHICLE_EVENT_SECRET")
    vehicle_event_replay_window_seconds: int = int(_env("ESCORT_VEHICLE_EVENT_REPLAY_WINDOW", "300"))
    vehicle_event_idempotency_ttl_seconds: int = int(_env("ESCORT_VEHICLE_EVENT_IDEMPOTENCY_TTL", "86400"))
    vehicle_event_idempotency_store_path: str = _env(
        "ESCORT_VEHICLE_EVENT_IDEMPOTENCY_STORE",
        str(Path(__file__).resolve().parents[1] / "data" / "event-idempotency.sqlite3"),
    )
    confirmation_ttl_seconds: int = int(_env("ESCORT_CONFIRMATION_TTL", "120"))
    confirmation_completed_retention_seconds: int = int(_env("ESCORT_CONFIRMATION_COMPLETED_RETENTION", "86400"))
    confirmation_store_path: str = _env(
        "ESCORT_CONFIRMATION_STORE",
        str(Path(__file__).resolve().parents[1] / "data" / "confirmations.sqlite3"),
    )
    broadcast_outbox_store_path: str = _env(
        "ESCORT_BROADCAST_OUTBOX_STORE",
        str(Path(__file__).resolve().parents[1] / "data" / "broadcast-outbox.sqlite3"),
    )
    broadcast_max_attempts: int = int(_env("ESCORT_BROADCAST_MAX_ATTEMPTS", "3"))
    broadcast_retry_delay_seconds: int = int(_env("ESCORT_BROADCAST_RETRY_DELAY", "60"))
    broadcast_dispatch_lease_seconds: int = int(_env("ESCORT_BROADCAST_DISPATCH_LEASE", "120"))
    broadcast_auto_retry_enabled: bool = _env_bool("ESCORT_BROADCAST_AUTO_RETRY_ENABLED", False)
    broadcast_auto_retry_interval_seconds: float = float(_env("ESCORT_BROADCAST_AUTO_RETRY_INTERVAL", "30"))
    broadcast_auto_retry_limit: int = int(_env("ESCORT_BROADCAST_AUTO_RETRY_LIMIT", "20"))
    broadcast_auto_retry_stop_timeout_seconds: float = float(_env("ESCORT_BROADCAST_AUTO_RETRY_STOP_TIMEOUT", "5"))

    xiaozhi_base_url: str = _env("XIAOZHI_SERVER_BASE_URL")
    xiaozhi_speak_path: str = _env("XIAOZHI_SERVER_SPEAK_PATH", "/agent_speak")
    xiaozhi_device_status_path: str = _env("XIAOZHI_SERVER_DEVICE_STATUS_PATH", "/agent/devices/{device_id}/status")
    xiaozhi_api_token: str = _env("XIAOZHI_SERVER_API_TOKEN")

    knowledge_base_url: str = _env("ESCORT_KB_BASE_URL")
    knowledge_api_token: str = _env("ESCORT_KB_API_TOKEN")
    knowledge_auth_scheme: str = _env("ESCORT_KB_AUTH_SCHEME", "bearer")
    knowledge_auth_header: str = _env("ESCORT_KB_AUTH_HEADER", "Authorization")
    knowledge_query_path: str = _env("ESCORT_KB_QUERY_PATH")
    knowledge_query_method: str = _env("ESCORT_KB_QUERY_METHOD", "POST").upper()
    knowledge_person_code: str = _env("ESCORT_KB_PERSON_CODE", "escort-agent")
    knowledge_template_code: str = _env("ESCORT_KB_TEMPLATE_CODE")
    knowledge_local_index_path: str = _env(
        "ESCORT_KB_LOCAL_INDEX",
        str(Path(__file__).resolve().parents[1] / "data" / "disposal_cards.json"),
    )

    # RAGFlow 知识库配置
    ragflow_base_url: str = _env("RAGFLOW_BASE_URL")
    ragflow_api_key: str = _env("RAGFLOW_API_KEY")
    ragflow_dataset_ids: str = _env("RAGFLOW_DATASET_IDS", "")

    request_timeout_seconds: float = float(_env("ESCORT_REQUEST_TIMEOUT", "8"))

    llm_api_url: str = _env("ESCORT_AGENT_LLM_API_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    llm_api_key: str = _env("ESCORT_AGENT_LLM_API_KEY", _env("DASHSCOPE_API_KEY"))
    llm_model: str = _env("ESCORT_AGENT_LLM_MODEL", "qwen-plus")
    llm_temperature: float = float(_env("ESCORT_AGENT_LLM_TEMPERATURE", "0.2"))
    llm_max_tokens: int = int(_env("ESCORT_AGENT_LLM_MAX_TOKENS", "500"))
    llm_timeout_seconds: float = float(_env("ESCORT_AGENT_LLM_TIMEOUT", _env("ESCORT_REQUEST_TIMEOUT", "8")))
    llm_thinking_type: str = _env("ESCORT_AGENT_LLM_THINKING", "disabled")
    llm_system_prompt: str = _env(
        "ESCORT_AGENT_SYSTEM_PROMPT",
        "你是AI押运员小助手，负责押运任务查询、关键节点二次确认、异常上报、应急处置知识库查询和后台播报。"
        "回答要简短、清楚、适合语音播报。关键业务节点必须先二次确认。"
        "应急处置只依据知识库接口返回内容，不编造方案。不做偏航、路线纠偏、轨迹风险判断。",
    )
    stream_fast_ack: str = _env("ESCORT_AGENT_STREAM_ACK", "好的。")
    workflow_config_path: str = _env(
        "ESCORT_AGENT_WORKFLOW_CONFIG",
        str(Path(__file__).resolve().parents[1] / "data" / "workflow.json"),
    )
    workflow_trace_path: str = _env(
        "ESCORT_AGENT_WORKFLOW_TRACE_PATH",
        str(Path(__file__).resolve().parents[1] / "data" / "workflow-traces.jsonl"),
    )
    workflow_trace_max_records: int = int(_env("ESCORT_AGENT_WORKFLOW_TRACE_MAX_RECORDS", "2000"))
    cors_origins: str = _env("ESCORT_AGENT_CORS_ORIGINS", "http://localhost:8001,http://127.0.0.1:8001")
