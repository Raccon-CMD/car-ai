import json
import time
from typing import Any, Dict, Optional

from .data_safety import sanitize_for_trace
from .settings import Settings


class RedisStreamsPublisher:
    def __init__(self, settings: Settings, client: Optional[Any] = None):
        self.settings = settings
        self._client = client

    @property
    def enabled(self) -> bool:
        return (self.settings.shared_state_backend or "").lower() == "redis" and bool(self.settings.redis_url)

    def publish_event(self, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.publish(self.settings.redis_stream_events, event_type, payload)

    def publish_broadcast(self, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.publish(self.settings.redis_stream_broadcast, event_type, payload)

    def publish_log(self, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self.publish(self.settings.redis_stream_logs, event_type, payload)

    def publish(self, stream: str, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        if not self.enabled:
            return {"code": 202, "status": "disabled", "stream": stream or "", "message_id": ""}
        if not stream:
            return {"code": 400, "status": "invalid_stream", "stream": "", "message_id": ""}
        try:
            message_id = self._redis().xadd(stream, _stream_fields(event_type, payload))
        except Exception as exc:
            return {"code": 503, "status": "publish_failed", "stream": stream, "message_id": "", "msg": str(exc)}
        return {"code": 200, "status": "published", "stream": stream, "message_id": str(message_id)}

    def ensure_group(self, stream: str) -> Dict[str, Any]:
        if not self.enabled:
            return {"code": 202, "status": "disabled", "stream": stream or "", "group": ""}
        if not stream:
            return {"code": 400, "status": "invalid_stream", "stream": "", "group": ""}
        group = self._consumer_group()
        if not group:
            return {"code": 400, "status": "invalid_group", "stream": stream, "group": ""}
        try:
            self._redis().xgroup_create(
                name=stream,
                groupname=group,
                id=getattr(self.settings, "redis_consumer_group_start_id", "0-0") or "0-0",
                mkstream=True,
            )
        except Exception as exc:
            if "BUSYGROUP" in str(exc).upper():
                return {"code": 200, "status": "group_exists", "stream": stream, "group": group}
            return {"code": 503, "status": "group_create_failed", "stream": stream, "group": group, "msg": str(exc)}
        return {"code": 200, "status": "group_created", "stream": stream, "group": group}

    def consume(self, stream: str, *, count: int = 10, block_ms: int = 0) -> Dict[str, Any]:
        group_result = self.ensure_group(stream)
        if group_result["code"] != 200:
            group_result["messages"] = []
            return group_result
        consumer = self._consumer_name()
        if not consumer:
            return {"code": 400, "status": "invalid_consumer", "stream": stream, "group": self._consumer_group(), "messages": []}
        try:
            raw = self._redis().xreadgroup(
                self._consumer_group(),
                consumer,
                {stream: ">"},
                count=max(1, int(count or 1)),
                block=max(0, int(block_ms or 0)),
            )
        except Exception as exc:
            return {"code": 503, "status": "consume_failed", "stream": stream, "group": self._consumer_group(), "messages": [], "msg": str(exc)}
        return {
            "code": 200,
            "status": "consumed",
            "stream": stream,
            "group": self._consumer_group(),
            "consumer": consumer,
            "messages": _normalize_stream_messages(raw),
        }

    def claim_stale(
        self,
        stream: str,
        *,
        min_idle_time_ms: int,
        start_id: str = "0-0",
        count: int = 10,
    ) -> Dict[str, Any]:
        group_result = self.ensure_group(stream)
        if group_result["code"] != 200:
            group_result["messages"] = []
            return group_result
        consumer = self._consumer_name()
        if not consumer:
            return {"code": 400, "status": "invalid_consumer", "stream": stream, "group": self._consumer_group(), "messages": []}
        try:
            raw = self._redis().xautoclaim(
                stream,
                self._consumer_group(),
                consumer,
                max(0, int(min_idle_time_ms or 0)),
                start_id=start_id or "0-0",
                count=max(1, int(count or 1)),
            )
        except Exception as exc:
            return {"code": 503, "status": "claim_failed", "stream": stream, "group": self._consumer_group(), "messages": [], "msg": str(exc)}
        next_id, messages = _normalize_xautoclaim(raw, stream)
        return {
            "code": 200,
            "status": "claimed",
            "stream": stream,
            "group": self._consumer_group(),
            "consumer": consumer,
            "next_id": next_id,
            "messages": messages,
        }

    def read_message(self, stream: str, message_id: str) -> Dict[str, Any]:
        if not self.enabled:
            return {"code": 202, "status": "disabled", "stream": stream or "", "message_id": message_id or ""}
        if not stream or not message_id:
            return {"code": 400, "status": "invalid_message", "stream": stream or "", "message_id": message_id or ""}
        try:
            raw = self._redis().xrange(stream, min=message_id, max=message_id, count=1)
        except Exception as exc:
            return {"code": 503, "status": "read_failed", "stream": stream, "message_id": message_id, "msg": str(exc)}
        if not raw:
            return {"code": 404, "status": "not_found", "stream": stream, "message_id": message_id}
        raw_message_id, fields = raw[0]
        return {
            "code": 200,
            "status": "found",
            "stream": stream,
            "message_id": _to_text(raw_message_id),
            "message": _normalize_stream_message(stream, raw_message_id, fields or {}),
        }

    def ack(self, stream: str, message_id: str) -> Dict[str, Any]:
        if not self.enabled:
            return {"code": 202, "status": "disabled", "stream": stream or "", "message_id": message_id or "", "acked": 0}
        if not stream or not message_id:
            return {"code": 400, "status": "invalid_ack", "stream": stream or "", "message_id": message_id or "", "acked": 0}
        try:
            acked = self._redis().xack(stream, self._consumer_group(), message_id)
        except Exception as exc:
            return {"code": 503, "status": "ack_failed", "stream": stream, "message_id": message_id, "acked": 0, "msg": str(exc)}
        return {"code": 200, "status": "acked", "stream": stream, "message_id": message_id, "acked": int(acked or 0)}

    def dead_letter(
        self,
        stream: str,
        message: Dict[str, Any],
        reason: str,
        *,
        ack_original: bool = True,
    ) -> Dict[str, Any]:
        if not self.enabled:
            return {"code": 202, "status": "disabled", "stream": stream or "", "dead_letter_stream": "", "message_id": ""}
        if not stream:
            return {"code": 400, "status": "invalid_stream", "stream": "", "dead_letter_stream": "", "message_id": ""}
        dead_letter_stream = stream + (getattr(self.settings, "redis_dead_letter_suffix", ".dead") or ".dead")
        original_id = str(message.get("message_id") or message.get("id") or "")
        event_type = str(message.get("event_type") or "")
        payload = message.get("payload")
        if payload is None:
            payload = _payload_from_fields(message.get("raw_fields") or {})
        fields = _stream_fields(event_type, payload if isinstance(payload, dict) else {"value": payload})
        fields.update(
            {
                "original_stream": stream,
                "original_message_id": original_id,
                "dead_reason": str(sanitize_for_trace({"reason": reason or ""}).get("reason") or ""),
                "dead_at": str(int(time.time())),
            }
        )
        try:
            dead_letter_id = self._redis().xadd(dead_letter_stream, fields)
        except Exception as exc:
            return {
                "code": 503,
                "status": "dead_letter_failed",
                "stream": stream,
                "dead_letter_stream": dead_letter_stream,
                "message_id": original_id,
                "msg": str(exc),
            }
        ack_result = {"code": 202, "status": "ack_skipped", "acked": 0}
        if ack_original and original_id:
            ack_result = self.ack(stream, original_id)
        status = "dead_lettered"
        code = 200
        if ack_original and original_id:
            acked = int(ack_result.get("acked") or 0)
            if ack_result.get("code") != 200:
                code = 207
                status = "dead_lettered_ack_failed"
            elif acked == 0:
                code = 207
                status = "dead_lettered_ack_missing"
        return {
            "code": code,
            "status": status,
            "stream": stream,
            "dead_letter_stream": dead_letter_stream,
            "message_id": original_id,
            "dead_letter_id": str(dead_letter_id),
            "acked": int(ack_result.get("acked") or 0),
            "ack_result": ack_result,
        }

    def decide_dead_letter(
        self,
        dead_letter_stream: str,
        dead_letter_message_id: str,
        action: str,
        *,
        decided_by: str,
        reason: str = "",
    ) -> Dict[str, Any]:
        action = (action or "").strip()
        if action not in {"approve_replay", "reject"}:
            return {
                "code": 400,
                "status": "invalid_action",
                "dead_letter_stream": dead_letter_stream or "",
                "dead_letter_message_id": dead_letter_message_id or "",
            }
        message_result = self.read_message(dead_letter_stream, dead_letter_message_id)
        if message_result.get("code") != 200:
            return {
                **message_result,
                "dead_letter_stream": dead_letter_stream or "",
                "dead_letter_message_id": dead_letter_message_id or "",
            }
        message = message_result.get("message") or {}
        marker_key = _dead_letter_decision_marker_key(dead_letter_stream, dead_letter_message_id)
        decision = sanitize_for_trace(
            {
                "action": action,
                "decided_by": decided_by,
                "reason": reason,
                "decided_at": int(time.time()),
            }
        )
        try:
            marked = self._redis().set(marker_key, json.dumps(decision, ensure_ascii=False, sort_keys=True), nx=True)
        except Exception as exc:
            return {
                "code": 503,
                "status": "decision_marker_failed",
                "dead_letter_stream": dead_letter_stream,
                "dead_letter_message_id": dead_letter_message_id,
                "msg": str(exc),
            }
        if not marked:
            return {
                "code": 409,
                "status": "already_decided",
                "dead_letter_stream": dead_letter_stream,
                "dead_letter_message_id": dead_letter_message_id,
            }

        replay_result = {"code": 202, "status": "replay_skipped", "stream": "", "message_id": ""}
        if action == "approve_replay":
            replay_result = self._replay_dead_letter_message(message, dead_letter_stream, dead_letter_message_id, decision)
            if replay_result.get("code") != 200:
                self._delete_decision_marker(marker_key)
                return replay_result

        ack_result = self.ack(dead_letter_stream, dead_letter_message_id)
        status = "replayed" if action == "approve_replay" else "rejected"
        code = 200
        if ack_result.get("code") != 200:
            code = 207
            status = status + "_ack_failed"
        elif int(ack_result.get("acked") or 0) == 0:
            code = 207
            status = status + "_ack_missing"
        return {
            "code": code,
            "status": status,
            "action": action,
            "dead_letter_stream": dead_letter_stream,
            "dead_letter_message_id": dead_letter_message_id,
            "decision_marker_key": marker_key,
            "replay_result": replay_result,
            "ack_result": ack_result,
        }

    def _replay_dead_letter_message(
        self,
        message: Dict[str, Any],
        dead_letter_stream: str,
        dead_letter_message_id: str,
        decision: Dict[str, Any],
    ) -> Dict[str, Any]:
        raw_fields = message.get("raw_fields") if isinstance(message.get("raw_fields"), dict) else {}
        payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
        original_stream = str(raw_fields.get("original_stream") or payload.get("original_stream") or "").strip()
        original_message_id = str(raw_fields.get("original_message_id") or payload.get("original_message_id") or "").strip()
        if not original_stream:
            return {
                "code": 400,
                "status": "missing_original_stream",
                "dead_letter_stream": dead_letter_stream,
                "dead_letter_message_id": dead_letter_message_id,
            }
        fields = _stream_fields(str(message.get("event_type") or ""), payload)
        fields.update(
            {
                "replayed_from_dead_letter_stream": dead_letter_stream,
                "dead_letter_message_id": dead_letter_message_id,
                "original_message_id": original_message_id,
                "replay_decided_by": str(decision.get("decided_by") or ""),
                "replay_reason": str(decision.get("reason") or ""),
                "replayed_at": str(int(time.time())),
            }
        )
        try:
            replay_message_id = self._redis().xadd(original_stream, fields)
        except Exception as exc:
            return {
                "code": 503,
                "status": "replay_failed",
                "dead_letter_stream": dead_letter_stream,
                "dead_letter_message_id": dead_letter_message_id,
                "stream": original_stream,
                "message_id": "",
                "msg": str(exc),
            }
        return {
            "code": 200,
            "status": "replayed",
            "stream": original_stream,
            "message_id": str(replay_message_id),
            "original_message_id": original_message_id,
        }

    def _delete_decision_marker(self, marker_key: str) -> None:
        try:
            self._redis().delete(marker_key)
        except Exception:
            return

    def _redis(self) -> Any:
        if self._client is None:
            try:
                import redis  # type: ignore
            except ModuleNotFoundError as exc:
                raise RuntimeError("redis package is not installed") from exc
            self._client = redis.Redis.from_url(self.settings.redis_url, decode_responses=True)
        return self._client

    def _consumer_group(self) -> str:
        return (getattr(self.settings, "redis_consumer_group", "") or "").strip()

    def _consumer_name(self) -> str:
        return (getattr(self.settings, "redis_consumer_name", "") or "").strip()


def _stream_fields(event_type: str, payload: Dict[str, Any]) -> Dict[str, str]:
    safe_payload = sanitize_for_trace(payload or {})
    return {
        "event_type": (event_type or "").strip(),
        "payload_json": json.dumps(safe_payload, ensure_ascii=False, sort_keys=True),
        "created_at": str(int(time.time())),
    }


def _normalize_stream_messages(raw: Any) -> list[Dict[str, Any]]:
    messages = []
    for stream, stream_messages in raw or []:
        stream_name = _to_text(stream)
        for message_id, fields in stream_messages or []:
            messages.append(_normalize_stream_message(stream_name, message_id, fields or {}))
    return messages


def _normalize_stream_message(stream: str, message_id: Any, fields: Dict[str, Any]) -> Dict[str, Any]:
    normalized_fields = {_to_text(key): _to_text(value) for key, value in (fields or {}).items()}
    return {
        "stream": stream,
        "message_id": _to_text(message_id),
        "event_type": normalized_fields.get("event_type", ""),
        "payload": _payload_from_fields(normalized_fields),
        "raw_fields": normalized_fields,
    }


def _payload_from_fields(fields: Dict[str, Any]) -> Dict[str, Any]:
    payload_json = _to_text((fields or {}).get("payload_json", "{}"))
    try:
        payload = json.loads(payload_json)
    except (TypeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {"value": payload}


def _normalize_xautoclaim(raw: Any, stream: str = "") -> tuple[str, list[Dict[str, Any]]]:
    if not raw:
        return "0-0", []
    next_id = raw[0]
    claimed = raw[1] if len(raw) > 1 else []
    messages = []
    for message_id, fields in claimed or []:
        messages.append(_normalize_stream_message(stream, message_id, fields or {}))
    return _to_text(next_id), messages


def _dead_letter_decision_marker_key(stream: str, message_id: str) -> str:
    return f"escort:dead-letter-decisions:{stream}:{message_id}"


def _to_text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)
