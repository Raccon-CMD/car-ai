from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""


class ChatCompletionRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    model: str = "escort-agent"
    messages: List[ChatMessage]
    stream: bool = False
    user: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class VehicleEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    event_type: str
    event_id: Optional[str] = None
    schema_version: Optional[str] = None
    event_time: Optional[str] = None
    device_id: Optional[str] = None
    vehicle_id: Optional[str] = None
    task_id: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    biz_serial_no: Optional[str] = None


class LocationReminderRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    device_id: Optional[str] = None
    vehicle_id: Optional[str] = None
    task_id: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    location: Optional[str] = None
    area_type: Optional[str] = None
    area_name: Optional[str] = None
    rule_code: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    biz_serial_no: Optional[str] = None


class FatigueReminderRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    device_id: Optional[str] = None
    vehicle_id: Optional[str] = None
    task_id: Optional[str] = None
    continuous_driving_minutes: Optional[int] = None
    threshold_minutes: int = 240
    last_rest_time: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    biz_serial_no: Optional[str] = None


class TaskTimeReminderRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    device_id: Optional[str] = None
    vehicle_id: Optional[str] = None
    task_id: Optional[str] = None
    planned_end_time: Optional[str] = None
    remaining_minutes: Optional[int] = None
    near_timeout_minutes: int = 30
    task_status: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    biz_serial_no: Optional[str] = None


class EmergencyTriageRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    device_id: Optional[str] = None
    vehicle_id: Optional[str] = None
    task_id: Optional[str] = None
    description: str = ""
    emergency_type: Optional[str] = None
    has_injury: Optional[bool] = None
    vehicle_movable: Optional[bool] = None
    has_fire: Optional[bool] = None
    has_smoke: Optional[bool] = None
    has_leakage: Optional[bool] = None
    location_reliable: Optional[bool] = None
    location: Optional[str] = None
    cargo_type: Optional[str] = None
    un_number: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
    biz_serial_no: Optional[str] = None


class EscortLogRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    event_type: str
    device_id: Optional[str] = None
    vehicle_id: Optional[str] = None
    task_id: Optional[str] = None
    level: str = "info"
    content: str = ""
    payload: Dict[str, Any] = Field(default_factory=dict)
    biz_serial_no: Optional[str] = None


class AdminSpeechRequest(BaseModel):
    device_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=500)
    priority: int = 5
    biz_serial_no: Optional[str] = None

    @field_validator("device_id", "text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = (value or "").strip()
        if not value:
            raise ValueError("field must not be blank")
        return value


class BroadcastRetryRequest(BaseModel):
    limit: int = 20


class RedisStreamProcessRequest(BaseModel):
    count: int = 10
    block_ms: int = 0
    claim_stale: bool = False
    min_idle_time_ms: int = 60000
    start_id: str = "0-0"


class RedisDeadLetterDecisionRequest(BaseModel):
    dead_letter_stream: str = Field(min_length=1, max_length=200)
    dead_letter_message_id: str = Field(min_length=1, max_length=128)
    action: Literal["approve_replay", "reject"]
    decided_by: str = Field(min_length=1, max_length=128)
    reason: Optional[str] = Field(default="", max_length=500)

    @field_validator("dead_letter_stream", "dead_letter_message_id", "decided_by")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = (value or "").strip()
        if not value:
            raise ValueError("field must not be blank")
        return value

    @field_validator("reason")
    @classmethod
    def _reason_trimmed(cls, value: Optional[str]) -> str:
        return (value or "").strip()


class AlertReceiptRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    alert_id: Optional[str] = Field(default="", max_length=256)
    status: Literal["sent", "delivered", "acknowledged", "rejected", "failed"] = "delivered"
    dead_letter_stream: Optional[str] = Field(default="", max_length=200)
    dead_letter_message_id: Optional[str] = Field(default="", max_length=128)
    external_message_id: Optional[str] = Field(default="", max_length=256)
    responder: Optional[str] = Field(default="", max_length=128)
    reason: Optional[str] = Field(default="", max_length=500)
    payload: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("alert_id", "dead_letter_stream", "dead_letter_message_id", "external_message_id", "responder", "reason")
    @classmethod
    def _trim_optional(cls, value: Optional[str]) -> str:
        return (value or "").strip()


class KnowledgeQueryRequest(BaseModel):
    query: str
    event_type: Optional[str] = None
    cargo_type: Optional[str] = None
    un_number: Optional[str] = None
    cas_number: Optional[str] = None
    vehicle_id: Optional[str] = None
    task_id: Optional[str] = None
    location: Optional[str] = None


class TaskStatusPrepareRequest(BaseModel):
    device_id: str
    target_status: str
    current_status: Optional[str] = None
    task_id: Optional[str] = None
    remark: Optional[str] = None
    biz_serial_no: Optional[str] = None


class ConfirmationRequest(BaseModel):
    device_id: str
    answer: str


class WorkflowUpdateRequest(BaseModel):
    config: Dict[str, Any]


class WorkflowPreviewRequest(BaseModel):
    device_id: str = "preview-device"
    text: str
    metadata: Dict[str, Any] = Field(default_factory=dict)
    messages: List[ChatMessage] = Field(default_factory=list)
    execute: bool = False
