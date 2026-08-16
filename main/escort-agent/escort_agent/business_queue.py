import time
from typing import Any, Dict

from .data_safety import sanitize_for_trace, sanitize_text
from .http_client import ApiNotConfigured, ApiRequestError, HttpClient, api_ok
from .settings import Settings


class BusinessQueuePublisher:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = HttpClient(
            settings.business_base_url,
            settings.business_api_token,
            settings.request_timeout_seconds,
            service_name="车辆业务系统队列接口",
        )

    @property
    def enabled(self) -> bool:
        return bool(
            self.settings.business_queue_enabled
            and (self.settings.business_base_url or "").strip()
            and (self.settings.business_queue_path or "").strip()
        )

    async def publish_event(self, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await self.publish("events", event_type, payload)

    async def publish_broadcast(self, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await self.publish("broadcast", event_type, payload)

    async def publish_log(self, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return await self.publish("logs", event_type, payload)

    async def publish(self, queue: str, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        body = business_queue_body(queue, event_type, payload)
        if not self.enabled:
            return {
                "code": 202,
                "status": "disabled",
                "msg": "业务库队列接口未配置，已跳过业务库队列提交。",
                "data": body,
            }
        try:
            raw = await self.client.post(self.settings.business_queue_path, body)
        except ApiNotConfigured:
            return {
                "code": 202,
                "status": "disabled",
                "msg": "业务库队列接口未配置，已跳过业务库队列提交。",
                "data": body,
            }
        except ApiRequestError as exc:
            result = exc.to_result()
            return {**result, "status": "publish_failed"}
        except Exception as exc:
            return {
                "code": 503,
                "status": "publish_failed",
                "msg": f"业务库队列提交失败：{sanitize_text(str(exc))}",
                "data": None,
            }
        if not api_ok(raw):
            raw_msg = raw.get("msg") or "业务库队列提交失败。"
            return {
                "code": raw.get("code", 500),
                "status": "publish_failed",
                "msg": sanitize_text(str(raw_msg)),
                "data": sanitize_for_trace(raw.get("data")),
            }
        return {
            "code": 200,
            "status": "published",
            "msg": "业务库队列消息已提交。",
            "data": sanitize_for_trace(raw.get("data", raw)),
        }


def business_queue_body(queue: str, event_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    safe_payload = sanitize_for_trace(payload or {})
    biz_serial_no = ""
    if isinstance(safe_payload, dict):
        biz_serial_no = str(safe_payload.get("biz_serial_no") or safe_payload.get("event_id") or "").strip()
    return {
        "queue": str(queue or "").strip(),
        "event_type": str(event_type or "").strip(),
        "payload": safe_payload,
        "biz_serial_no": biz_serial_no,
        "created_at": int(time.time()),
    }
