from typing import Any, Dict, Iterable, Optional


def reserve_location_reminder(payload: Dict[str, Any]) -> Dict[str, Any]:
    area_type = _clean(payload.get("area_type"))
    area_name = _clean(payload.get("area_name") or payload.get("location"))
    broadcast_text = _location_text(area_type, area_name)
    return _reserved_response(
        "special_location_reminder",
        "特殊地点提醒接口已预留。",
        payload,
        broadcast_text,
        ["GPS定位事件预留", "特殊地点配置预留", "小智TTS播报预留", "业务日志预留"],
    )


def reserve_fatigue_reminder(payload: Dict[str, Any]) -> Dict[str, Any]:
    minutes = _safe_int(payload.get("continuous_driving_minutes"))
    threshold = _safe_int(payload.get("threshold_minutes")) or 240
    if minutes is not None and minutes >= threshold:
        broadcast_text = f"你已连续驾驶约{minutes}分钟，请选择安全地点休息至少20分钟。"
    else:
        broadcast_text = "收到驾驶时长事件，后续将根据疲劳驾驶规则判断是否提醒。"
    return _reserved_response(
        "fatigue_driving_reminder",
        "疲劳驾驶提醒接口已预留。",
        payload,
        broadcast_text,
        ["驾驶时长数据", "提醒去重记录", "司机反馈记录", "业务日志"],
    )


def reserve_task_time_reminder(payload: Dict[str, Any]) -> Dict[str, Any]:
    remaining = _safe_int(payload.get("remaining_minutes"))
    threshold = _safe_int(payload.get("near_timeout_minutes")) or 30
    if remaining is None:
        broadcast_text = "收到任务时间事件，后续将根据计划结束时间计算剩余时间。"
    elif remaining < 0:
        broadcast_text = "当前任务已超时，请说明原因，后台将记录超时事件。"
    elif remaining <= threshold:
        broadcast_text = f"当前任务预计还有{remaining}分钟超时，请关注进度。"
    else:
        broadcast_text = f"当前任务剩余约{remaining}分钟。"
    return _reserved_response(
        "task_time_reminder",
        "任务剩余时间提醒接口已预留。",
        payload,
        broadcast_text,
        ["当前任务接口", "计划结束时间", "定时调度器", "超时原因记录", "业务日志"],
    )


def reserve_emergency_triage(payload: Dict[str, Any]) -> Dict[str, Any]:
    escalation = _emergency_escalation_hint(payload)
    return _reserved_response(
        "emergency_triage",
        "紧急情况事实抽取和升级接口已预留。",
        payload,
        escalation["broadcast_text"],
        ["应急RAG", "异常工单", "后台通知", "升级规则", "业务日志"],
        extra={"escalation_hint": escalation},
    )


def reserve_log_event(payload: Dict[str, Any]) -> Dict[str, Any]:
    return _reserved_response(
        "escort_log",
        "日志写入接口已预留。",
        payload,
        "",
        ["现有业务日志API", "幂等业务流水号", "日志检索后台"],
    )


def _reserved_response(
    scenario: str,
    message: str,
    payload: Dict[str, Any],
    broadcast_text: str,
    pending_integrations: Iterable[str],
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    data = {
        "status": "reserved",
        "scenario": scenario,
        "device_id": payload.get("device_id"),
        "vehicle_id": payload.get("vehicle_id"),
        "task_id": payload.get("task_id"),
        "biz_serial_no": payload.get("biz_serial_no"),
        "broadcast_text": broadcast_text,
        "dispatch": False,
        "pending_integrations": list(pending_integrations),
    }
    if extra:
        data.update(extra)
    return {"code": 202, "msg": message, "accepted": True, "data": data}


def _location_text(area_type: str, area_name: str) -> str:
    if area_type in {"highway", "expressway", "高速"}:
        return "即将进入高速，请注意车速、车距和通行规则。"
    if area_type in {"port", "harbor", "terminal", "港区", "码头"}:
        return "即将进入港区，请注意限速、路口、行人和拥堵。"
    if area_name:
        return f"即将进入{area_name}，请按现场规则安全通行。"
    return "收到位置事件，后续将根据区域规则触发安全提醒。"


def _emergency_escalation_hint(payload: Dict[str, Any]) -> Dict[str, str]:
    if payload.get("has_injury") is True:
        return {
            "level": "medical_dispatch",
            "reason": "reported_injury",
            "broadcast_text": "已记录有人受伤，后续将升级急救、调度和人工介入。",
        }
    if payload.get("has_fire") is True or payload.get("has_smoke") is True or payload.get("has_leakage") is True:
        return {
            "level": "major_safety_event",
            "reason": "fire_smoke_or_leakage",
            "broadcast_text": "已记录起火、冒烟或泄漏风险，后续将升级重大安全事件。",
        }
    if payload.get("vehicle_movable") is False:
        return {
            "level": "rescue_or_replacement",
            "reason": "vehicle_not_movable",
            "broadcast_text": "已记录车辆不能移动，后续将升级救援或替换车辆。",
        }
    return {
        "level": "normal_guidance",
        "reason": "no_upgrade_fact_matched",
        "broadcast_text": "已接收紧急情况信息，后续将结合应急知识库给出处置指导。",
    }


def _safe_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _clean(value: Any) -> str:
    return str(value or "").strip()
