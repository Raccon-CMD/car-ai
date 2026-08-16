#!/usr/bin/env python3
import argparse
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import quote, urljoin

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from escort_agent.data_safety import sanitize_for_trace
from escort_agent.http_client import api_ok
from escort_agent.settings import Settings


async def run_device_e2e_smoke(
    settings: Settings,
    *,
    agent_base_url: str,
    agent_api_token: str = "",
    device_id: str,
    text: str,
    priority: int = 3,
    biz_serial_no: str = "",
    heard_on_device: bool = False,
    playback_receipt: str = "",
    xiaozhi_base_url: str = "",
    xiaozhi_api_token: str = "",
) -> Dict[str, Any]:
    serial = biz_serial_no or f"device-e2e-{int(time.time())}"
    device_id_masked = _mask_identifier(device_id)
    report: Dict[str, Any] = {
        "code": 200,
        "status": "partial",
        "mode": "xiaozhi_device_e2e",
        "agent_base_url_configured": bool(agent_base_url),
        "xiaozhi_base_url_configured": bool(xiaozhi_base_url or settings.xiaozhi_base_url),
        "device_id_masked": device_id_masked,
        "biz_serial_no": serial,
        "agent_request_method": "POST",
        "agent_request_path": "/admin/speech",
        "agent_http_status": "",
        "agent_response_code": "",
        "device_status_before": "not_checked",
        "outbox_record_id": "",
        "xiaozhi_speak_result": "",
        "heard_on_device": "confirmed" if heard_on_device else "not_confirmed",
        "playback_receipt": playback_receipt or "not_provided",
        "retry_evidence": "",
        "checks": [],
        "warnings": [
            "This script records controlled device evidence fields only. It does not prove playback unless a human or device receipt is supplied.",
            "Do not mark device_e2e/result/signoff as pass unless the real device playback evidence is reviewed.",
        ],
    }
    if not agent_base_url:
        _append_check(report, "agent_base_url", "failed", {"msg": "--agent-base-url or ESCORT_AGENT_BASE_URL is required"})
        return _finalize(report)
    if not device_id:
        _append_check(report, "device_id", "failed", {"msg": "--device-id is required"})
        return _finalize(report)
    if not text:
        _append_check(report, "text", "failed", {"msg": "--text is required"})
        return _finalize(report)

    status_result = await _query_xiaozhi_device_status(
        settings,
        device_id=device_id,
        xiaozhi_base_url=xiaozhi_base_url,
        xiaozhi_api_token=xiaozhi_api_token,
    )
    if status_result:
        report["device_status_before"] = _device_status_summary(status_result)
        _append_check(report, "device_status_before", "ok" if _device_ready(status_result) else "failed", {"response": _redact_device(status_result, device_id)})
    else:
        _append_check(report, "device_status_before", "skipped", {"reason": "xiaozhi base url not configured for direct status check"})

    body = {"device_id": device_id, "text": text, "priority": priority, "biz_serial_no": serial}
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await client.post(
                urljoin(agent_base_url.rstrip("/") + "/", "admin/speech"),
                json=body,
                headers=_auth_headers(agent_api_token),
            )
        report["agent_http_status"] = response.status_code
        data = response.json()
    except Exception as exc:
        _append_check(report, "agent_speech", "failed", {"msg": f"Agent /admin/speech failed: {exc}"})
        return _finalize(report)
    if not isinstance(data, dict):
        _append_check(report, "agent_speech", "failed", {"msg": "Agent response is not a JSON object"})
        return _finalize(report)

    report["agent_response_code"] = data.get("code", response.status_code)
    payload = data.get("data") if isinstance(data.get("data"), dict) else {}
    broadcast = payload.get("broadcast") if isinstance(payload.get("broadcast"), dict) else {}
    dispatch_result = payload.get("dispatch_result") if isinstance(payload.get("dispatch_result"), dict) else {}
    report["outbox_record_id"] = str(broadcast.get("id") or "")
    report["xiaozhi_speak_result"] = _speak_result_summary(payload, dispatch_result)
    if str(broadcast.get("status") or "").lower() in {"failed", "queued"}:
        report["retry_evidence"] = f"outbox_status={broadcast.get('status')}; attempts={broadcast.get('attempts')}"
    agent_ok = response.status_code < 400 and api_ok(data)
    _append_check(report, "agent_speech", "ok" if agent_ok else "failed", {"response": _redact_device(data, device_id)})
    _append_check(report, "outbox_record", "ok" if report["outbox_record_id"] else "failed", {"outbox_record_id": report["outbox_record_id"]})
    _append_check(report, "xiaozhi_speak_result", "ok" if _positive_result(report["xiaozhi_speak_result"]) else "failed", {"xiaozhi_speak_result": report["xiaozhi_speak_result"]})
    _append_check(report, "heard_on_device", "ok" if heard_on_device else "skipped", {"heard_on_device": report["heard_on_device"]})
    _append_check(
        report,
        "playback_receipt",
        "ok" if playback_receipt else "partial",
        {"playback_receipt": report["playback_receipt"], "reason": "required for automatic playback receipt; manual hearing alone is temporary evidence"},
    )
    return _finalize(report)


async def run_alert_receipt_smoke(
    settings: Settings,
    *,
    agent_base_url: str,
    agent_api_token: str = "",
    alert_id: str = "",
    status: str = "delivered",
    dead_letter_stream: str = "",
    dead_letter_message_id: str = "",
    external_message_id: str = "",
    alert_webhook_result: str = "",
    responder: str = "",
    reason: str = "",
    human_response: str = "",
    dead_letter_decision: str = "",
    replay_or_ack_result: str = "",
) -> Dict[str, Any]:
    report: Dict[str, Any] = {
        "code": 200,
        "status": "partial",
        "mode": "alert_receipt",
        "agent_base_url_configured": bool(agent_base_url),
        "agent_request_method": "POST",
        "agent_request_path": "/admin/alerts/receipts",
        "agent_http_status": "",
        "agent_response_code": "",
        "dead_letter_stream": dead_letter_stream,
        "dead_letter_message_id": dead_letter_message_id,
        "alert_id": alert_id,
        "alert_webhook_result": alert_webhook_result or "not_checked_by_this_script",
        "external_delivery_ref": external_message_id or "not_provided",
        "receipt_payload": "",
        "human_response": human_response or "not_confirmed",
        "dead_letter_decision": dead_letter_decision or "not_checked",
        "replay_or_ack_result": replay_or_ack_result or "not_checked",
        "checks": [],
        "warnings": [
            "This script records an Agent alert receipt callback. Webhook 200 or local receipt storage does not prove external human response by itself.",
            "Do not mark alert_receipt/result/signoff as pass without an external delivery reference and reviewed human response evidence.",
        ],
    }
    if not agent_base_url:
        _append_check(report, "agent_base_url", "failed", {"msg": "--agent-base-url or ESCORT_AGENT_BASE_URL is required"})
        return _finalize(report)
    body = {
        "alert_id": alert_id,
        "status": status,
        "dead_letter_stream": dead_letter_stream,
        "dead_letter_message_id": dead_letter_message_id,
        "external_message_id": external_message_id,
        "responder": responder,
        "reason": reason,
        "payload": {
            "human_response": human_response,
            "dead_letter_decision": dead_letter_decision,
            "replay_or_ack_result": replay_or_ack_result,
        },
    }
    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
            response = await client.post(
                urljoin(agent_base_url.rstrip("/") + "/", "admin/alerts/receipts"),
                json=body,
                headers=_auth_headers(agent_api_token),
            )
        report["agent_http_status"] = response.status_code
        data = response.json()
    except Exception as exc:
        _append_check(report, "alert_receipt", "failed", {"msg": f"Agent /admin/alerts/receipts failed: {exc}"})
        return _finalize(report)
    if not isinstance(data, dict):
        _append_check(report, "alert_receipt", "failed", {"msg": "Agent response is not a JSON object"})
        return _finalize(report)

    report["agent_response_code"] = data.get("code", response.status_code)
    report["receipt_payload"] = _receipt_summary(data)
    agent_ok = response.status_code < 400 and api_ok(data)
    _append_check(report, "alert_receipt", "ok" if agent_ok else "failed", {"response": sanitize_for_trace(data)})
    _append_check(report, "dead_letter_stream", "ok" if _positive_result(dead_letter_stream) else "partial", {"dead_letter_stream": dead_letter_stream or "not_provided"})
    _append_check(
        report,
        "dead_letter_message_id",
        "ok" if _positive_result(dead_letter_message_id) else "partial",
        {"dead_letter_message_id": dead_letter_message_id or "not_provided"},
    )
    _append_check(report, "alert_id", "ok" if _positive_result(alert_id) else "partial", {"alert_id": alert_id or "not_provided"})
    _append_check(report, "alert_webhook_result", "ok" if _positive_result(report["alert_webhook_result"]) else "partial", {"alert_webhook_result": report["alert_webhook_result"]})
    _append_check(report, "external_delivery_ref", "ok" if _positive_result(report["external_delivery_ref"]) else "partial", {"external_delivery_ref": report["external_delivery_ref"]})
    _append_check(report, "human_response", "ok" if _positive_result(report["human_response"]) else "partial", {"human_response": report["human_response"]})
    _append_check(report, "dead_letter_decision", "ok" if _positive_result(report["dead_letter_decision"]) else "partial", {"dead_letter_decision": report["dead_letter_decision"]})
    _append_check(report, "replay_or_ack_result", "ok" if _positive_result(report["replay_or_ack_result"]) else "partial", {"replay_or_ack_result": report["replay_or_ack_result"]})
    return _finalize(report)


def format_device_markdown(report: Dict[str, Any]) -> str:
    lines = ["# xiaozhi Device E2E Evidence", ""]
    for field in (
        "device_id_masked",
        "biz_serial_no",
        "agent_response_code",
        "device_status_before",
        "outbox_record_id",
        "xiaozhi_speak_result",
        "heard_on_device",
        "playback_receipt",
        "retry_evidence",
    ):
        lines.append(f"{field}: {_markdown_value(report.get(field))}")
    lines.append("")
    lines.append("notes: This file is generated by external_acceptance_smoke.py device. It is not sufficient to mark first-phase acceptance pass without real playback evidence and review/supervisor signoff.")
    return "\n".join(lines) + "\n"


def format_alert_markdown(report: Dict[str, Any]) -> str:
    lines = ["# Alert Webhook Receipt Evidence", ""]
    for field in (
        "dead_letter_stream",
        "dead_letter_message_id",
        "alert_id",
        "alert_webhook_result",
        "external_delivery_ref",
        "receipt_payload",
        "human_response",
        "dead_letter_decision",
        "replay_or_ack_result",
    ):
        lines.append(f"{field}: {_markdown_value(report.get(field))}")
    lines.append("")
    lines.append("notes: This file is generated by external_acceptance_smoke.py alert. It is not sufficient to mark first-phase acceptance pass without external delivery and human response evidence.")
    return "\n".join(lines) + "\n"


def build_queue_ack_evidence(
    *,
    queue: str,
    event_type: str,
    biz_serial_no: str,
    agent_publish_result: str = "",
    queue_id: str = "",
    message_id: str = "",
    business_queue_record: str = "",
    consumer_ack: str = "",
    idempotency_result: str = "",
) -> Dict[str, Any]:
    report: Dict[str, Any] = {
        "code": 200,
        "status": "partial",
        "mode": "business_queue_ack",
        "queue": queue,
        "event_type": event_type,
        "biz_serial_no": biz_serial_no,
        "agent_publish_result": agent_publish_result or "not_provided",
        "queue_id": queue_id,
        "message_id": message_id,
        "business_queue_record": business_queue_record or "not_provided",
        "consumer_ack": consumer_ack or "not_provided",
        "idempotency_result": idempotency_result or "not_checked",
        "checks": [],
        "warnings": [
            "This command formats business queue ACK evidence supplied by the business system or operator.",
            "Agent publish success alone does not prove consumer ACK, compensation, or business database closure.",
            "Redis ACK, Webhook 200, outbox/TTS queued, local receipt, or xiaozhi accepted are proxy signals and cannot be used as business queue ACK evidence.",
            "Do not mark queue_ack/result/signoff as pass without a traceable queue ID and consumer ACK or compensation evidence.",
        ],
    }
    _append_check(report, "queue", "ok" if queue in {"events", "broadcast", "logs"} else "failed", {"queue": queue})
    _append_check(report, "event_type", "ok" if _positive_result(event_type) else "partial", {"event_type": event_type or "not_provided"})
    _append_check(report, "biz_serial_no", "ok" if _positive_result(biz_serial_no) else "partial", {"biz_serial_no": biz_serial_no or "not_provided"})
    _append_check(
        report,
        "agent_publish_result",
        "ok" if _positive_result(agent_publish_result) else ("failed" if str(agent_publish_result or "").strip() else "partial"),
        {"agent_publish_result": agent_publish_result or "not_provided"},
    )
    queue_ref = queue_id or message_id
    _append_check(report, "queue_or_message_id", "ok" if _positive_result(queue_ref) else "partial", {"queue_id": queue_id, "message_id": message_id})
    _append_check(
        report,
        "business_queue_record",
        "ok" if _business_queue_record_result(business_queue_record) else ("failed" if _queue_ack_proxy_result(business_queue_record) else "partial"),
        {"business_queue_record": business_queue_record or "not_provided"},
    )
    _append_check(
        report,
        "consumer_ack",
        "ok" if _business_queue_consumer_ack_result(consumer_ack) else ("failed" if _queue_ack_proxy_result(consumer_ack) else "partial"),
        {"consumer_ack": consumer_ack or "not_provided"},
    )
    if idempotency_result:
        _append_check(
            report,
            "idempotency_result",
            "ok" if _positive_result(idempotency_result) else "partial",
            {"idempotency_result": idempotency_result},
        )
    return _finalize(report)


def format_queue_ack_markdown(report: Dict[str, Any]) -> str:
    lines = ["# Business Queue ACK Evidence", ""]
    for field in (
        "queue",
        "event_type",
        "biz_serial_no",
        "agent_publish_result",
        "queue_id",
        "message_id",
        "business_queue_record",
        "consumer_ack",
        "idempotency_result",
    ):
        lines.append(f"{field}: {_markdown_value(report.get(field))}")
    lines.append("")
    lines.append("notes: This file is generated by external_acceptance_smoke.py queue from externally supplied queue evidence. It does not prove queue consumption unless business_queue_record and consumer_ack are real reviewed references.")
    return "\n".join(lines) + "\n"


async def _query_xiaozhi_device_status(
    settings: Settings,
    *,
    device_id: str,
    xiaozhi_base_url: str = "",
    xiaozhi_api_token: str = "",
) -> Dict[str, Any]:
    base_url = (xiaozhi_base_url or settings.xiaozhi_base_url or "").strip()
    if not base_url:
        return {}
    token = xiaozhi_api_token or settings.xiaozhi_api_token
    path = settings.xiaozhi_device_status_path.format(device_id=quote(device_id or "", safe=""))
    async with httpx.AsyncClient(timeout=settings.request_timeout_seconds) as client:
        response = await client.get(
            urljoin(base_url.rstrip("/") + "/", path.lstrip("/")),
            headers=_auth_headers(token),
        )
    try:
        data = response.json()
    except ValueError:
        data = {"code": response.status_code, "msg": response.text, "data": None}
    if isinstance(data, dict) and "code" not in data:
        data["code"] = response.status_code
    return data if isinstance(data, dict) else {"code": response.status_code, "data": data}


def _device_ready(status: Dict[str, Any]) -> bool:
    code = str(status.get("code", 200))
    data = status.get("data") if isinstance(status.get("data"), dict) else {}
    online = status.get("online", data.get("online"))
    tts_ready = status.get("tts_ready", data.get("tts_ready"))
    return code in {"0", "200"} and online is True and tts_ready is True


def _device_status_summary(status: Dict[str, Any]) -> str:
    if not status:
        return "not_checked"
    summary = {
        "code": status.get("code", ""),
        "online": status.get("online", ""),
        "tts_ready": status.get("tts_ready", ""),
        "msg": status.get("msg", ""),
    }
    data = status.get("data")
    if isinstance(data, dict):
        for key in ("online", "tts_ready", "session_id"):
            if key in data:
                summary[key] = data[key] if key != "session_id" else _mask_identifier(str(data[key]))
    return ", ".join(f"{key}={value}" for key, value in summary.items() if value not in ("", None))


def _speak_result_summary(payload: Dict[str, Any], dispatch_result: Dict[str, Any]) -> str:
    if dispatch_result:
        code = dispatch_result.get("code", "")
        msg = dispatch_result.get("msg") or "accepted"
        return f"code={code}, msg={msg}"
    code = payload.get("code", "")
    msg = payload.get("msg") or "not_returned"
    return f"code={code}, msg={msg}"


def _receipt_summary(data: Dict[str, Any]) -> str:
    payload = data.get("data") if isinstance(data.get("data"), dict) else data
    summary = {
        "code": data.get("code", ""),
        "id": payload.get("id", "") if isinstance(payload, dict) else "",
        "status": payload.get("status", "") if isinstance(payload, dict) else "",
        "external_message_id": payload.get("external_message_id", "") if isinstance(payload, dict) else "",
    }
    return ", ".join(f"{key}={value}" for key, value in summary.items() if value not in ("", None))


def _redact_device(value: Any, device_id: str) -> Any:
    masked = _mask_identifier(device_id)
    safe = sanitize_for_trace(value)
    encoded = json.dumps(safe, ensure_ascii=False)
    encoded = encoded.replace(device_id, masked)
    return json.loads(encoded)


def _auth_headers(token: str = "") -> Dict[str, str]:
    headers = {"Content-Type": "application/json"}
    token = (token or "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _append_check(report: Dict[str, Any], name: str, status: str, detail: Dict[str, Any]) -> None:
    report["checks"].append({"name": name, "status": status, **sanitize_for_trace(detail)})


def _finalize(report: Dict[str, Any]) -> Dict[str, Any]:
    statuses = [check.get("status") for check in report.get("checks", [])]
    if any(status == "failed" for status in statuses):
        report["status"] = "failed"
        report["code"] = 500
    elif any(status in {"skipped", "partial"} for status in statuses):
        report["status"] = "partial"
        report["code"] = 200
    else:
        report["status"] = "ok"
        report["code"] = 200
    return sanitize_for_trace(report)


def _positive_result(value: Any) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return False
    negatives = ("not_", "not ", "none", "failed", "failure", "false", "no ", "未", "无", "失败")
    if any(text.startswith(item) or item in text for item in negatives):
        return False
    code_matches = re.findall(r"\b(?:code|status|http_status|response_code)\s*=\s*([0-9]{1,3})\b", text)
    if code_matches:
        return all(int(code) == 0 or 200 <= int(code) < 300 for code in code_matches)
    return True


def _business_queue_record_result(value: Any) -> bool:
    text = str(value or "").strip().lower()
    if not _positive_result(text) or _queue_ack_proxy_result(text):
        return False
    markers = (
        "business",
        "queue table",
        "queue record",
        "table",
        "record",
        "row",
        "database",
        "db",
        "ledger",
        "reviewed",
        "业务",
        "队列表",
        "队列记录",
        "业务库",
        "落库",
        "可查",
        "记录",
    )
    return any(marker in text for marker in markers)


def _business_queue_consumer_ack_result(value: Any) -> bool:
    text = str(value or "").strip().lower()
    if not _positive_result(text) or _queue_ack_proxy_result(text):
        return False
    markers = (
        "consumer",
        "ack",
        "compensation",
        "compensated",
        "manual",
        "operator",
        "handled",
        "processed",
        "worker",
        "消费",
        "消费者",
        "已消费",
        "消费成功",
        "回执",
        "补偿",
        "人工",
        "处理",
    )
    return any(marker in text for marker in markers)


def _queue_ack_proxy_result(value: Any) -> bool:
    text = str(value or "").strip().lower()
    proxy_tokens = (
        "redis",
        "xack",
        "xreadgroup",
        "stream ack",
        "stream message",
        "escort.events",
        "escort.broadcast",
        "escort.logs",
        "agent publish",
        "agent_publish",
        "business_queue_result",
        "webhook",
        "http_status=200",
        "http status 200",
        "outbox",
        "tts",
        "xiaozhi",
        "device status",
        "local receipt",
        "alert receipt",
        "本地回执",
        "入队",
        "播报",
    )
    return any(token in text for token in proxy_tokens)


def _mask_identifier(value: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) <= 4:
        return "***"
    return f"{text[:2]}***{text[-2:]}"


def _markdown_value(value: Any) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(sanitize_for_trace(value), ensure_ascii=False)
    return " ".join(str(value).split())


def _write_outputs(report: Dict[str, Any], *, output: str = "", markdown_output: str = "", markdown: str = "") -> None:
    if output:
        path = Path(output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if markdown_output:
        path = Path(markdown_output)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(markdown, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Collect controlled external acceptance smoke evidence.")
    subparsers = parser.add_subparsers(dest="mode", required=True)

    device = subparsers.add_parser("device", help="Collect xiaozhi device E2E evidence fields")
    _add_common_args(device)
    device.add_argument("--device-id", required=True)
    device.add_argument("--text", default="测试播报，请回复收到。")
    device.add_argument("--priority", type=int, default=3)
    device.add_argument("--biz-serial-no", default="")
    device.add_argument("--heard-on-device", action="store_true")
    device.add_argument("--playback-receipt", default="")
    device.add_argument("--xiaozhi-base-url", default="")
    device.add_argument("--xiaozhi-token", default="")

    alert = subparsers.add_parser("alert", help="Collect alert receipt evidence fields")
    _add_common_args(alert)
    alert.add_argument("--alert-id", default="")
    alert.add_argument("--status", default="delivered", choices=["sent", "delivered", "acknowledged", "rejected", "failed"])
    alert.add_argument("--dead-letter-stream", default="")
    alert.add_argument("--dead-letter-message-id", default="")
    alert.add_argument("--external-message-id", default="")
    alert.add_argument("--alert-webhook-result", default="")
    alert.add_argument("--responder", default="")
    alert.add_argument("--reason", default="")
    alert.add_argument("--human-response", default="")
    alert.add_argument("--dead-letter-decision", default="")
    alert.add_argument("--replay-or-ack-result", default="")

    queue = subparsers.add_parser("queue", help="Format business queue ACK evidence fields")
    queue.add_argument("--queue", required=True, choices=["events", "broadcast", "logs"])
    queue.add_argument("--event-type", required=True)
    queue.add_argument("--biz-serial-no", required=True)
    queue.add_argument("--agent-publish-result", default="")
    queue.add_argument("--queue-id", default="")
    queue.add_argument("--message-id", default="")
    queue.add_argument("--business-queue-record", default="")
    queue.add_argument("--consumer-ack", default="")
    queue.add_argument("--idempotency-result", default="")
    queue.add_argument("--output", default="", help="Optional path to write sanitized JSON report")
    queue.add_argument("--markdown-output", default="", help="Optional path to write evidence markdown")

    args = parser.parse_args()
    settings = Settings()
    if args.mode == "device":
        agent_base_url = args.agent_base_url or os.getenv("ESCORT_AGENT_BASE_URL", "").strip()
        agent_token = args.agent_token or settings.agent_api_token
        report = asyncio.run(
            run_device_e2e_smoke(
                settings,
                agent_base_url=agent_base_url,
                agent_api_token=agent_token,
                device_id=args.device_id,
                text=args.text,
                priority=args.priority,
                biz_serial_no=args.biz_serial_no,
                heard_on_device=args.heard_on_device,
                playback_receipt=args.playback_receipt,
                xiaozhi_base_url=args.xiaozhi_base_url,
                xiaozhi_api_token=args.xiaozhi_token,
            )
        )
        markdown = format_device_markdown(report)
    elif args.mode == "alert":
        agent_base_url = args.agent_base_url or os.getenv("ESCORT_AGENT_BASE_URL", "").strip()
        agent_token = args.agent_token or settings.agent_api_token
        report = asyncio.run(
            run_alert_receipt_smoke(
                settings,
                agent_base_url=agent_base_url,
                agent_api_token=agent_token,
                alert_id=args.alert_id,
                status=args.status,
                dead_letter_stream=args.dead_letter_stream,
                dead_letter_message_id=args.dead_letter_message_id,
                external_message_id=args.external_message_id,
                alert_webhook_result=args.alert_webhook_result,
                responder=args.responder,
                reason=args.reason,
                human_response=args.human_response,
                dead_letter_decision=args.dead_letter_decision,
                replay_or_ack_result=args.replay_or_ack_result,
            )
        )
        markdown = format_alert_markdown(report)
    else:
        report = build_queue_ack_evidence(
            queue=args.queue,
            event_type=args.event_type,
            biz_serial_no=args.biz_serial_no,
            agent_publish_result=args.agent_publish_result,
            queue_id=args.queue_id,
            message_id=args.message_id,
            business_queue_record=args.business_queue_record,
            consumer_ack=args.consumer_ack,
            idempotency_result=args.idempotency_result,
        )
        markdown = format_queue_ack_markdown(report)
    _write_outputs(report, output=args.output, markdown_output=args.markdown_output, markdown=markdown)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0 if report.get("code") == 200 else 1


def _add_common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--agent-base-url", default="", help="Agent base URL; defaults to ESCORT_AGENT_BASE_URL")
    parser.add_argument("--agent-token", default="", help="Override ESCORT_AGENT_API_TOKEN; never printed")
    parser.add_argument("--output", default="", help="Optional path to write sanitized JSON report")
    parser.add_argument("--markdown-output", default="", help="Optional path to write evidence markdown")


if __name__ == "__main__":
    raise SystemExit(main())
