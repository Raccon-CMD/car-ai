#!/usr/bin/env python3
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any, Awaitable, Dict, List, Optional, Set

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from escort_agent.business import STATUS_LABELS, _extract_task_status, normalize_task_status
from escort_agent.business_queue import business_queue_body
from escort_agent.data_safety import sanitize_for_trace
from escort_agent.http_client import ApiRequestError, HttpClient, api_ok
from escort_agent.settings import Settings


MUTATING_WARNING = (
    "status/exception/log/queue checks call real business endpoints. "
    "Use them only against a staging or explicitly approved test environment."
)
SMOKE_REPORT_SENSITIVE_KEY_FRAGMENTS = (
    "driver",
    "plate",
    "license",
    "vehicle_no",
    "car_no",
    "task_detail",
    "route",
    "trajectory",
    "track",
    "gps",
    "latitude",
    "longitude",
    "location",
    "address",
)


async def run_business_smoke(
    settings: Settings,
    *,
    device_id: str,
    task_id: str = "",
    target_status: str = "depart",
    include_mutating: bool = False,
    include_queue: bool = False,
    repeat_idempotency: bool = False,
    verify_status_readback: bool = False,
    require_business_ids: bool = False,
    include_response_data: bool = False,
    biz_serial_no: str = "",
) -> Dict[str, Any]:
    serial = biz_serial_no or f"smoke-{int(time.time())}"
    client = HttpClient(
        settings.business_base_url,
        settings.business_api_token,
        settings.request_timeout_seconds,
        service_name="车辆业务系统联调",
    )
    report: Dict[str, Any] = {
        "code": 200,
        "status": "ok",
        "mode": "mutating" if include_mutating else "read_only",
        "repeat_idempotency": repeat_idempotency,
        "verify_status_readback": verify_status_readback,
        "require_business_ids": require_business_ids,
        "include_response_data": include_response_data,
        "business_base_url_configured": bool(settings.business_base_url),
        "device_id": device_id,
        "task_id": task_id,
        "biz_serial_no": serial,
        "warnings": [],
        "checks": [],
    }
    if include_mutating:
        report["warnings"].append(MUTATING_WARNING)
    if repeat_idempotency:
        report["warnings"].append(
            "repeat checks only prove duplicate requests were sent and accepted or rejected as duplicates; "
            "business idempotency still requires backend readback evidence."
        )
    if verify_status_readback:
        report["warnings"].append(
            "status readback checks only prove the current task endpoint returned the target status in this environment; "
            "business closure still requires backend evidence."
        )
    if require_business_ids:
        report["warnings"].append(
            "business id checks only prove the response exposed traceable IDs; backend lookup and closure still require business-side evidence."
        )
    if include_response_data:
        report["warnings"].append(
            "response data may contain business-sensitive fields. Store the report only in a controlled integration directory."
        )
    if not settings.business_base_url:
        _append_check(report, "business_base_url", "failed", {"msg": "ESCORT_BUSINESS_BASE_URL is required"})
        return _finalize(report)
    if not device_id:
        _append_check(report, "device_id", "failed", {"msg": "--device-id is required"})
        return _finalize(report)

    current_task_response = await _check(
        report,
        "current_task",
        client.get(settings.business_current_task_path, {"device_id": device_id, "task_id": task_id}),
        request={"method": "GET", "path": settings.business_current_task_path, "params": {"device_id": device_id, "task_id": task_id}},
    )
    initial_status = _task_status_from_response(current_task_response)
    if not include_mutating:
        _append_check(report, "status_update", "skipped", {"reason": "requires --include-mutating"})
        _append_check(report, "exception_create", "skipped", {"reason": "requires --include-mutating"})
        _append_check(report, "log_write", "skipped", {"reason": "requires --include-mutating"})
        _append_check(report, "business_queue", "skipped", {"reason": "requires --include-mutating --include-queue"})
        if repeat_idempotency:
            _append_check(report, "idempotency_repeat", "failed", {"reason": "requires --include-mutating"})
        if verify_status_readback:
            _append_check(report, "status_readback", "failed", {"reason": "requires --include-mutating"})
        if require_business_ids:
            _append_check(report, "business_ids", "failed", {"reason": "requires --include-mutating"})
        return _finalize(report)

    status_label = STATUS_LABELS.get(target_status, target_status)
    status_body = {
        "device_id": device_id,
        "task_id": task_id,
        "status": target_status,
        "status_label": status_label,
        "remark": "Escort Agent business API smoke test",
        "biz_serial_no": f"{serial}-status",
    }
    mutating_calls: List[Dict[str, Any]] = [
        {
            "name": "status_update",
            "path": settings.business_update_status_path,
            "body": status_body,
        }
    ]

    exception_body = {
        "device_id": device_id,
        "vehicle_id": "",
        "task_id": task_id,
        "exception_type": "other",
        "description": "Escort Agent business API smoke test",
        "location": "测试环境",
        "has_injury": False,
        "vehicle_movable": True,
        "has_fire": False,
        "has_smoke": False,
        "has_leakage": False,
        "need_emergency_help": False,
        "biz_serial_no": f"{serial}-exception",
    }
    mutating_calls.append(
        {
            "name": "exception_create",
            "path": settings.business_exception_path,
            "body": exception_body,
        }
    )

    log_body = sanitize_for_trace(
        {
            "event_type": "business_api_smoke",
            "device_id": device_id,
            "vehicle_id": "",
            "task_id": task_id,
            "level": "info",
            "content": "Escort Agent business API smoke test",
            "payload": {"biz_serial_no": serial},
            "biz_serial_no": f"{serial}-log",
        }
    )
    mutating_calls.append(
        {
            "name": "log_write",
            "path": settings.business_log_path,
            "body": log_body,
        }
    )

    if include_queue:
        queue_body = business_queue_body(
            "events",
            "business_api_smoke",
            {"device_id": device_id, "task_id": task_id, "biz_serial_no": f"{serial}-queue"},
        )
        mutating_calls.append(
            {
                "name": "business_queue",
                "path": settings.business_queue_path,
                "body": queue_body,
            }
        )

    mutating_responses: Dict[str, Dict[str, Any]] = {}
    for item in mutating_calls:
        mutating_responses[item["name"]] = await _check(
            report,
            item["name"],
            client.post(item["path"], item["body"]),
            request={"method": "POST", "path": item["path"], "json": item["body"]},
        )
    if not include_queue:
        _append_check(report, "business_queue", "skipped", {"reason": "requires --include-queue"})

    if require_business_ids:
        _check_business_id(report, "exception_create", mutating_responses.get("exception_create", {}))
        _check_business_id(report, "log_write", mutating_responses.get("log_write", {}))
        if include_queue:
            _check_business_id(report, "business_queue", mutating_responses.get("business_queue", {}))

    if verify_status_readback:
        await _check_status_readback(
            report,
            client.get(settings.business_current_task_path, {"device_id": device_id, "task_id": task_id}),
            request={"method": "GET", "path": settings.business_current_task_path, "params": {"device_id": device_id, "task_id": task_id}},
            target_status=target_status,
            initial_status=initial_status,
        )

    if repeat_idempotency:
        for item in mutating_calls:
            await _check(
                report,
                f"{item['name']}_repeat",
                client.post(item["path"], item["body"]),
                request={"method": "POST", "path": item["path"], "json": item["body"]},
                allow_business_codes={409, "409"},
                require_idempotency_hint=True,
            )
    return _finalize(report)


async def _check(
    report: Dict[str, Any],
    name: str,
    call: Awaitable[Dict[str, Any]],
    *,
    request: Dict[str, Any],
    allow_business_codes: Optional[Set[Any]] = None,
    require_idempotency_hint: bool = False,
) -> Dict[str, Any]:
    try:
        response = await call
    except ApiRequestError as exc:
        response = exc.to_result()
        status = "ok" if _accepted_response(response, allow_business_codes, require_idempotency_hint=require_idempotency_hint) else "failed"
        _append_check(report, name, status, {"request": request, "response": response})
        return response
    except Exception as exc:
        _append_check(report, name, "failed", {"request": request, "response": {"code": 503, "msg": str(exc), "data": None}})
        return {"code": 503, "msg": str(exc), "data": None}
    status = "ok" if _accepted_response(response, allow_business_codes, require_idempotency_hint=require_idempotency_hint) else "failed"
    _append_check(report, name, status, {"request": request, "response": response})
    return response


async def _check_status_readback(
    report: Dict[str, Any],
    call: Awaitable[Dict[str, Any]],
    *,
    request: Dict[str, Any],
    target_status: str,
    initial_status: str = "",
) -> None:
    expected_status = normalize_task_status(target_status)
    try:
        response = await call
    except ApiRequestError as exc:
        _append_check(
            report,
            "status_readback",
            "failed",
            {"request": request, "expected_status": expected_status, "extracted_status": "", "response": exc.to_result()},
        )
        return
    except Exception as exc:
        _append_check(
            report,
            "status_readback",
            "failed",
            {
                "request": request,
                "expected_status": expected_status,
                "extracted_status": "",
                "response": {"code": 503, "msg": str(exc), "data": None},
            },
        )
        return
    extracted_status = _task_status_from_response(response)
    already_target = bool(expected_status and initial_status == expected_status)
    status = "ok" if expected_status and not already_target and api_ok(response) and extracted_status == expected_status else "failed"
    _append_check(
        report,
        "status_readback",
        status,
        {
            "request": request,
            "initial_status": initial_status,
            "expected_status": expected_status,
            "extracted_status": extracted_status,
            "already_target_before_update": already_target,
            "response": response,
        },
    )


def _task_status_from_response(response: Dict[str, Any]) -> str:
    if not isinstance(response, dict) or not api_ok(response):
        return ""
    return _extract_task_status(response.get("data", response))


def _check_business_id(report: Dict[str, Any], source_check: str, response: Dict[str, Any]) -> None:
    candidates = _business_id_candidates(source_check)
    field, value, path = _find_business_id(response, candidates)
    status = "ok" if api_ok(response) and field and str(value).strip() else "failed"
    _append_check(
        report,
        f"{source_check}_business_id",
        status,
        {
            "source_check": source_check,
            "candidate_fields": list(candidates),
            "business_id_field": field,
            "business_id_value": value if field else "",
            "business_id_path": path if field else "",
            "response_code": response.get("code") if isinstance(response, dict) else None,
            "response_msg": response.get("msg") if isinstance(response, dict) else "",
        },
    )


def _business_id_candidates(source_check: str) -> tuple[str, ...]:
    if source_check == "exception_create":
        return (
            "work_order_id",
            "workOrderId",
            "exception_id",
            "exceptionId",
            "ticket_id",
            "ticketId",
            "order_id",
            "orderId",
            "id",
        )
    if source_check == "log_write":
        return ("log_id", "logId", "audit_id", "auditId", "record_id", "recordId", "id")
    if source_check == "business_queue":
        return ("queue_id", "queueId", "message_id", "messageId", "stream_id", "streamId", "id")
    return ("id",)


def _find_business_id(value: Any, candidates: tuple[str, ...]) -> tuple[str, str, str]:
    return _find_business_id_at(value, candidates, ())


def _find_business_id_at(value: Any, candidates: tuple[str, ...], path: tuple[Any, ...]) -> tuple[str, str, str]:
    candidate_lookup = {candidate.lower().replace("_", ""): candidate for candidate in candidates}
    explicit_lookup = {key: candidate for key, candidate in candidate_lookup.items() if key != "id"}
    if isinstance(value, dict):
        for key, item in value.items():
            lookup_key = str(key).lower().replace("_", "")
            if lookup_key in explicit_lookup and _business_id_scalar(item):
                return str(key), str(item), _format_business_id_path(path + (key,))
        for key, item in value.items():
            lookup_key = str(key).lower().replace("_", "")
            if lookup_key == "id" and "id" in candidate_lookup and _business_id_record_context(path) and _business_id_scalar(item):
                return str(key), str(item), _format_business_id_path(path + (key,))
        for nested_key in ("data", "result", "record", "item"):
            field, item, item_path = _find_business_id_at(value.get(nested_key), candidates, path + (nested_key,))
            if field:
                return field, item, item_path
        for key, item in value.items():
            if str(key) in {"data", "result", "record", "item"}:
                continue
            if isinstance(item, (dict, list)):
                field, nested_value, nested_path = _find_business_id_at(item, candidates, path + (key,))
                if field:
                    return field, nested_value, nested_path
    if isinstance(value, list):
        for index, item in enumerate(value):
            field, nested_value, nested_path = _find_business_id_at(item, candidates, path + (index,))
            if field:
                return field, nested_value, nested_path
    return "", "", ""


def _business_id_scalar(value: Any) -> bool:
    return isinstance(value, (str, int, float)) and str(value).strip() != ""


def _business_id_record_context(path: tuple[Any, ...]) -> bool:
    if not path:
        return True
    record_keys = {"data", "result", "record", "item"}
    if str(path[-1]) in record_keys:
        return True
    if len(path) >= 2 and isinstance(path[-1], int) and str(path[-2]) in record_keys:
        return True
    return False


def _format_business_id_path(path: tuple[Any, ...]) -> str:
    formatted = "$"
    for part in path:
        if isinstance(part, int):
            formatted += f"[{part}]"
        else:
            formatted += f".{part}"
    return formatted


def _accepted_response(
    response: Dict[str, Any],
    allow_business_codes: Optional[Set[Any]] = None,
    *,
    require_idempotency_hint: bool = False,
) -> bool:
    if api_ok(response):
        return True
    if response.get("code") not in (allow_business_codes or set()):
        return False
    if not require_idempotency_hint:
        return True
    return _has_idempotency_hint(response)


def _has_idempotency_hint(response: Dict[str, Any]) -> bool:
    text = json.dumps(response, ensure_ascii=False).lower()
    hints = (
        "duplicate",
        "idempotent",
        "already processed",
        "already exists",
        "重复",
        "幂等",
        "已处理",
        "已存在",
    )
    return any(hint in text for hint in hints)


def _append_check(report: Dict[str, Any], name: str, status: str, detail: Dict[str, Any]) -> None:
    report["checks"].append({"name": name, "status": status, **_sanitize_smoke_report(detail)})


def _redact_response_data(report: Dict[str, Any]) -> None:
    for check in report.get("checks", []):
        response = check.get("response")
        if isinstance(response, dict) and "data" in response:
            response["data"] = "***"


def _finalize(report: Dict[str, Any]) -> Dict[str, Any]:
    failures = [check for check in report["checks"] if check.get("status") == "failed"]
    if failures:
        report["code"] = 500
        report["status"] = "failed"
    report = _sanitize_smoke_report(report)
    if not report.get("include_response_data"):
        _redact_response_data(report)
    return report


def _sanitize_smoke_report(value: Any, *, key: str = "") -> Any:
    if _is_smoke_report_sensitive_key(key):
        return "***"
    value = sanitize_for_trace(value)
    if isinstance(value, dict):
        return {item_key: _sanitize_smoke_report(item_value, key=str(item_key)) for item_key, item_value in value.items()}
    if isinstance(value, list):
        return [_sanitize_smoke_report(item, key=key) for item in value]
    return value


def _is_smoke_report_sensitive_key(key: str) -> bool:
    lowered = str(key or "").lower().replace("-", "_")
    return any(fragment in lowered for fragment in SMOKE_REPORT_SENSITIVE_KEY_FRAGMENTS)


def main() -> int:
    parser = argparse.ArgumentParser(description="Smoke test Escort Agent vehicle business API contract.")
    parser.add_argument("--base-url", default="", help="Override ESCORT_BUSINESS_BASE_URL")
    parser.add_argument("--token", default="", help="Override ESCORT_BUSINESS_API_TOKEN; never printed")
    parser.add_argument("--device-id", required=True, help="Device ID bound to a staging vehicle/task")
    parser.add_argument("--task-id", default="", help="Optional task ID for current task and mutating checks")
    parser.add_argument("--target-status", default="depart", choices=sorted(STATUS_LABELS.keys()), help="Status used only with --include-mutating")
    parser.add_argument("--biz-serial-no", default="", help="Optional smoke serial prefix; defaults to smoke timestamp")
    parser.add_argument("--include-mutating", action="store_true", help="Also call status, exception and log endpoints")
    parser.add_argument("--include-queue", action="store_true", help="With --include-mutating, also call the business queue endpoint")
    parser.add_argument("--repeat-idempotency", action="store_true", help="With --include-mutating, repeat enabled mutating calls with the same biz_serial_no")
    parser.add_argument("--verify-status-readback", action="store_true", help="With --include-mutating, read current task again and verify it reports target status")
    parser.add_argument("--require-business-ids", action="store_true", help="With --include-mutating, require exception/log/enabled queue responses to expose traceable IDs")
    parser.add_argument("--include-response-data", action="store_true", help="Keep sanitized response data in the report; default redacts response data")
    parser.add_argument("--output", default="", help="Optional path to write the sanitized JSON report")
    args = parser.parse_args()

    env_settings = Settings()
    settings = Settings(
        business_base_url=args.base_url or env_settings.business_base_url,
        business_api_token=args.token or env_settings.business_api_token,
        business_current_task_path=env_settings.business_current_task_path,
        business_update_status_path=env_settings.business_update_status_path,
        business_exception_path=env_settings.business_exception_path,
        business_log_path=env_settings.business_log_path,
        business_queue_path=env_settings.business_queue_path,
        request_timeout_seconds=env_settings.request_timeout_seconds,
    )
    report = asyncio.run(
        run_business_smoke(
            settings,
            device_id=args.device_id,
            task_id=args.task_id,
            target_status=args.target_status,
            include_mutating=args.include_mutating,
            include_queue=args.include_queue,
            repeat_idempotency=args.repeat_idempotency,
            verify_status_readback=args.verify_status_readback,
            require_business_ids=args.require_business_ids,
            include_response_data=args.include_response_data,
            biz_serial_no=args.biz_serial_no,
        )
    )
    report_json = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(report_json + "\n", encoding="utf-8")
    print(report_json)
    return 0 if report.get("code") == 200 else 1


if __name__ == "__main__":
    raise SystemExit(main())
