from typing import Any, Dict, Optional

import httpx

from .data_safety import sanitize_for_trace, sanitize_text
from .settings import Settings


class AlertNotifier:
    def __init__(self, settings: Settings, transport: Optional[httpx.AsyncBaseTransport] = None):
        self.settings = settings
        self._transport = transport

    @property
    def enabled(self) -> bool:
        return bool((self.settings.alert_webhook_url or "").strip())

    async def notify(self, event: Dict[str, Any]) -> Dict[str, Any]:
        url = (self.settings.alert_webhook_url or "").strip()
        safe_event = sanitize_for_trace(event or {})
        if not url:
            return {
                "code": 202,
                "status": "disabled",
                "msg": "告警通知 Webhook 未配置，已跳过外部通知。",
                "data": safe_event,
            }
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.alert_webhook_timeout_seconds,
                transport=self._transport,
            ) as client:
                response = await client.post(url, json=safe_event, headers=self._headers())
        except Exception as exc:
            return {"code": 503, "status": "notify_failed", "msg": f"告警通知发送失败：{sanitize_text(str(exc))}", "data": None}
        if response.status_code >= 400:
            return {
                "code": response.status_code,
                "status": "notify_failed",
                "msg": f"告警通知发送失败，HTTP {response.status_code}。",
                "data": _response_data(response),
            }
        return {
            "code": 200,
            "status": "sent",
            "msg": "告警通知已发送。",
            "http_status": response.status_code,
            "data": _response_data(response),
        }

    def _headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        token = (self.settings.alert_webhook_token or "").strip()
        if token:
            scheme = (self.settings.alert_webhook_auth_scheme or "bearer").strip().lower()
            headers["Authorization"] = token if scheme == "raw" else f"Bearer {token}"
        return headers


def _response_data(response: httpx.Response) -> Dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        data = {"text": response.text}
    return sanitize_for_trace(data if isinstance(data, dict) else {"data": data})
