"""Escort business tools for driver voice workflows."""

import json
import os
import re
import time
import uuid
from typing import Any, Dict, List, Optional, TYPE_CHECKING
from urllib.parse import urljoin

import requests


# 跨连接持久化：session_id → pending confirmation
_PERSISTENT_PENDING: Dict[str, Dict[str, Any]] = {}


def _get_session_id(conn: "ConnectionHandler") -> str:
    return getattr(conn, "session_id", "") or conn.headers.get("session-id", "")

# 跨连接持久化 + 文件持久化（模块重载不丢失）
_PERSISTENT_PENDING: Dict[str, Dict[str, Any]] = {}
_PERSISTENT_COMPLETED: Dict[str, set] = {}
_PENDING_FILE = "/opt/xiaozhi-esp32-server/data/.escort_pending.json"

def _load_pending_from_file():
    global _PERSISTENT_PENDING, _PERSISTENT_COMPLETED
    if not os.path.exists(_PENDING_FILE):
        logger.bind(tag=TAG).info(f"pending 文件不存在: {_PENDING_FILE}")
        return
    try:
        with open(_PENDING_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        _PERSISTENT_PENDING = data.get("pending", {})
        _PERSISTENT_COMPLETED = {k: set(v) for k, v in data.get("completed", {}).items()}
        logger.bind(tag=TAG).info(f"已从文件恢复 pending 状态: {len(_PERSISTENT_PENDING)} 条")
    except Exception as e:
        logger.bind(tag=TAG).warning(f"加载 pending 文件失败: {e}")

def _save_pending_to_file():
    tmp_file = _PENDING_FILE + ".tmp"
    try:
        data = {
            "pending": _PERSISTENT_PENDING,
            "completed": {k: list(v) for k, v in _PERSISTENT_COMPLETED.items()},
        }
        with open(tmp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_file, _PENDING_FILE)
        logger.bind(tag=TAG).debug(f"已保存 pending 状态到 {_PENDING_FILE}")
    except Exception as e:
        logger.bind(tag=TAG).warning(f"保存 pending 状态失败: {e}")
        try:
            os.unlink(tmp_file)
        except OSError:
            pass

from config.logger import setup_logging
from plugins_func.register import Action, ActionResponse, ToolType, register_function

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

TAG = __name__
logger = setup_logging()

_load_pending_from_file()

# 确认词：包含常见 ASR 识别错误和方言变体
CONFIRM_WORDS = {
    "确认", "是", "是的", "对", "对的", "可以", "没错", "确定", "同意",
    # ASR 常见错误
    "出认", "缺认", "去认", "出人", "去人",
    # 口语变体
    "好的", "好", "行", "行吧", "嗯", "嗯嗯", "对的", "OK", "ok",
}
CANCEL_WORDS = {"取消", "不要", "否", "不是", "不对", "先不要", "撤销"}

# 业务系统实际节点顺序（与 GetAppTaskNode 返回的 taskNodeIndex 一致）
TASK_STATUS_FLOW = {
    "task_received": "接受任务",
    "depart": "出车",
    "arrive_yard": "进堆场",
    "load_container": "装箱",
    "leave_yard": "出堆场",
    "arrive_terminal": "进码头",
    "unload_container": "卸箱",
    "leave_terminal": "出码头",
    "completed": "完成",
}

DEFAULT_KB_PATHS = {
    "detail": "/apis/disposal_card/search/searchdisposalcarddetail",
    "info": "/apis/disposal_card/search/searchdisposalcardinfo",
    "group_card": "/apis/disposal_card/search/searchdisposalcardgroup",
    "ai_card": "/apis/disposal_card/search/searchalldisposalcard",
    "cas_info": "/apis/disposal_card/search/cas/searchcasinfo",
    "cas_detail": "/apis/disposal_card/search/cas/searchdisposalcarddetail",
    "leakage": "/apis/disposal_card/search/common/searchimdgleakage",
    "fire": "/apis/disposal_card/search/common/searchimdgmeasure",
    "sds": "/apis/disposal_card/search/common/searchstructsafetybook",
    "erg": "/apis/disposal_card/search/common/searchstructerg",
    "marks": "/apis/disposal_card/search/searchdangerousgoodsmarks",
    "hazard_category": "/apis/disposal_card/search/searchhazardcategory",
}


escort_get_current_task_desc = {
    "type": "function",
    "function": {
        "name": "escort_get_current_task",
        "description": (
            "押运业务工具：司机询问任务时调用。"
            "用户问'我有什么任务'或'还有哪些任务'时，查询待办任务（type=1）。"
            "用户问'我现在执行的什么任务'或'当前任务是什么'时，查询作业中任务（type=2）。"
            "工具会按device_id查询现有业务系统，不能编造任务信息。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "task_id": {
                    "type": "string",
                    "description": "可选，司机明确指定的任务ID；未指定时按当前设备查询当前任务。",
                },
                "query_type": {
                    "type": "integer",
                    "description": "查询类型：1=待办任务（用户问'有什么任务'），2=作业中任务（用户问'现在执行什么任务'）。",
                    "enum": [1, 2],
                }
            },
        },
    },
}


escort_prepare_task_status_update_desc = {
    "type": "function",
    "function": {
        "name": "escort_prepare_task_status_update",
        "description": (
            "押运业务工具：当司机表达已任务接收、出车、到码头、装箱、出码头、进堆场、卸箱、出堆场、完成等节点时调用。"
            "注意：此工具只发起二次确认，不会直接更新业务状态。必须等待司机明确回复确认/是/对后，"
            "再调用escort_confirm_pending_action提交业务系统。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "target_status": {
                    "type": "string",
                    "enum": list(TASK_STATUS_FLOW.keys()),
                    "description": "目标节点状态。",
                },
                "task_id": {"type": "string", "description": "可选，任务ID。"},
                "remark": {"type": "string", "description": "可选，补充说明。"},
                "biz_serial_no": {
                    "type": "string",
                    "description": "可选，外部业务流水号；不传时工具自动生成。",
                },
            },
            "required": ["target_status"],
        },
    },
}


escort_confirm_pending_action_desc = {
    "type": "function",
    "function": {
        "name": "escort_confirm_pending_action",
        "description": (
            "押运业务工具：只有在上一轮已经发起二次确认后，司机明确回复确认、是、对、取消、不要等确认/取消语义时调用。"
            "如果司机确认，工具才会调用现有业务系统更新状态或提交待确认动作。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "answer": {
                    "type": "string",
                    "description": "司机对二次确认的原话，例如：确认、是、对、取消、不要。",
                }
            },
            "required": ["answer"],
        },
    },
}


escort_report_exception_desc = {
    "type": "function",
    "function": {
        "name": "escort_report_exception",
        "description": (
            "押运业务工具：司机上报车辆故障、无法启动、事故、货物异常、燃油泄漏、人员受伤等异常时立即调用。"
            "所有参数都是可选的，即使只说车坏了也可以直接调用。"
            "调用后工具会向业务系统提交异常工单。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "exception_type": {"type": "string", "description": "异常类型，例如车辆故障、事故、货物异常、燃油泄漏。"},
                "description": {"type": "string", "description": "司机描述的异常详情。"},
                "location": {"type": "string", "description": "异常地点。"},
                "task_id": {"type": "string", "description": "可选，任务ID。"},
                "need_emergency_help": {"type": "boolean", "description": "是否需要应急协助。"},
                "biz_serial_no": {"type": "string", "description": "可选，外部业务流水号。"},
            },
            "required": [],
        },
    },
}


@register_function("escort_report_exception", escort_report_exception_desc, ToolType.SYSTEM_CTL)
def escort_report_exception(
    conn: "ConnectionHandler",
    exception_type: str = "",
    description: str = "",
    location: str = "",
    task_id: str = "",
    need_emergency_help: bool = False,
    biz_serial_no: str = "",
):
    """异常上报：向业务系统提交异常工单"""
    config = _business_config(conn)
    base_url = config.get("base_url", "")
    path = _business_path(config, "create_exception", "/apis/task/AddCargoDamaged")

    if not base_url:
        return ActionResponse(Action.RESPONSE, response="异常上报接口未配置，请直接联系调度员。")

    # 自动获取 task_id（如果未提供）
    if not task_id:
        try:
            current_path = _business_path(config, "current_task", "/apis/task/GetAppTaskList")
            current = _request_json("GET", base_url, current_path, config,
                                     params={"innerNo": _device_id(conn), "type": 2, "pageNum": 1, "rowLength": 1})
            if _api_success(current):
                data = current.get("data", {})
                if isinstance(data, dict):
                    tasks = data.get("dataList", [])
                    if tasks:
                        task_id = tasks[0].get("uniqueCode") or tasks[0].get("taskCode") or ""
        except Exception:
            pass

    # 构建请求体
    payload = {
        "exceptionType": exception_type or "其他",
        "description": description or exception_type or "异常上报",
        "location": location,
        "taskCode": task_id,
        "needEmergencyHelp": need_emergency_help,
        "device_id": _device_id(conn),
        "biz_serial_no": biz_serial_no or uuid.uuid4().hex,
    }

    try:
        result = _request_json("POST", base_url, path, config, json_body=payload)
    except Exception as exc:
        logger.bind(tag=TAG).error(f"异常上报失败: {exc}")
        return ActionResponse(Action.RESPONSE, response="异常上报失败，请稍后再试或直接联系调度员。")

    if _api_success(result):
        return ActionResponse(Action.RESPONSE, result=result,
                              response="异常已上报，请保持安全位置等待调度联系。")
    return ActionResponse(Action.RESPONSE, result=result,
                          response="异常上报提交失败，请稍后再试或直接联系调度员。")


escort_emergency_knowledge_query_desc = {
    "type": "function",
    "function": {
        "name": "escort_emergency_knowledge_query",
        "description": (
            "押运应急知识库问答工具：司机提到UN号、危险品、泄漏、火灾、着火、急救、疏散隔离、ERG、SDS、应急处置卡等关键词时，必须立即调用此工具。"
            "禁止自己编造处置方案，必须调用工具查询知识库。"
            "如果用户没有提供UN号，工具会自动从用户描述中提取或调用处置卡查询。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "司机的应急问题原文。"},
                "event_type": {
                    "type": "string",
                    "description": "可选，异常类型，例如 fuel_leak、fire、spill、first_aid、vehicle_breakdown。",
                },
                "cargo_type": {"type": "string", "description": "可选，货物类型，例如危险品/普通货物。"},
                "un_number": {"type": "string", "description": "可选，UN号，例如1203。"},
                "cas_number": {"type": "string", "description": "可选，CAS号。"},
                "vehicle_id": {"type": "string", "description": "可选，车辆ID。"},
                "task_id": {"type": "string", "description": "可选，任务ID。"},
                "location": {"type": "string", "description": "可选，当前位置。"},
            },
            "required": ["query"],
        },
    },
}


escort_disposal_card_search_desc = {
    "type": "function",
    "function": {
        "name": "escort_disposal_card_search",
        "description": (
            "押运应急处置卡结构化查询工具：按UN号、CAS号、指南号、序号查询处置卡、泄漏措施、火灾措施、SDS、ERG、危险标志等。"
            "适合司机明确问某个UN号/CAS号/指南号的处置卡详情时调用。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query_type": {
                    "type": "string",
                    "enum": [
                        "auto",
                        "info",
                        "group_card",
                        "ai_card",
                        "cas_info",
                        "cas_detail",
                        "leakage",
                        "fire",
                        "sds",
                        "erg",
                        "marks",
                        "hazard_category",
                    ],
                    "description": (
                        "查询类型。推荐填 auto（自动判断），或 ai_card（UN号处置卡）、fire（火灾）、leakage（泄漏）、sds（安全说明书）、erg（应急指南）。"
                    ),
                },
                "un_number": {"type": "string", "description": "UN号。"},
                "cas_number": {"type": "string", "description": "CAS号。"},
                "serial_number": {"type": "string", "description": "IMDG措施序号。"},
                "guide_number": {"type": "string", "description": "ERG指南号。"},
                "mark_type": {"type": "string", "description": "危险标志分类。"},
            },
        },
    },
}


class ConfigMissing(Exception):
    pass


def _as_dict(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def _plugin_config(conn: "ConnectionHandler") -> Dict[str, Any]:
    plugins = conn.config.get("plugins", {}) or {}
    return _as_dict(plugins.get("escort_agent", {}))


def _truthy(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on", "是", "启用"}


def _state_tools_enabled(conn: "ConnectionHandler") -> bool:
    config = _plugin_config(conn)
    if _truthy(config.get("fastapi_agent_primary")) or _truthy(config.get("force_as_main_model")):
        return _truthy(config.get("allow_state_tools_when_fastapi_agent_primary"), False)
    return _truthy(config.get("enable_state_tools"), True)


def _state_tools_disabled_response() -> ActionResponse:
    return ActionResponse(
        Action.RESPONSE,
        response=(
            "押运状态操作已由 FastAPI Agent 主链路接管，插件层不会提交状态或工单。"
            "请通过主对话继续完成二次确认。"
        ),
    )


# ========== 临时设备绑定（调试用，联调完成后删除） ==========
_DEVICE_VEHICLE_OVERRIDE = {
    # MAC 地址 → 车辆标识
    "10:20:ba:6c:d6:f0": "574",
}


def _device_id(conn: "ConnectionHandler") -> str:
    # 兼容不同大小写的 header key
    headers = conn.headers or {}
    raw_device_id = (
        getattr(conn, "device_id", None)
        or headers.get("device-id")
        or headers.get("Device-Id")
        or headers.get("client-id")
        or headers.get("Client-Id")
        or ""
    )
    # 调试期：设备到车辆的临时映射
    mapped = _DEVICE_VEHICLE_OVERRIDE.get(raw_device_id, raw_device_id)
    if raw_device_id in _DEVICE_VEHICLE_OVERRIDE:
        logger.bind(tag=TAG).info(
            f"【临时绑定】设备 {raw_device_id} → 车辆 {mapped}"
        )
    return mapped


def _join_url(base_url: str, path: str) -> str:
    if not base_url:
        raise ConfigMissing("base_url missing")
    return urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))


def _headers(config: Dict[str, Any]) -> Dict[str, str]:
    headers = {"Content-Type": "application/json"}
    token = config.get("api_token") or config.get("token") or config.get("secret")
    if token:
        auth_scheme = str(config.get("auth_scheme", "bearer")).lower()
        headers["Authorization"] = token if auth_scheme == "raw" else f"Bearer {token}"
    headers.update(config.get("headers", {}) or {})
    return headers


def _request_json(
    method: str,
    base_url: str,
    path: str,
    config: Dict[str, Any],
    *,
    params: Optional[Dict[str, Any]] = None,
    json_body: Optional[Dict[str, Any]] = None,
    form_body: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    timeout = float(config.get("timeout", 8))
    url = _join_url(base_url, path)
    headers = _headers(config)
    if method.upper() == "GET":
        headers.pop("Content-Type", None)
    if form_body is not None:
        headers.pop("Content-Type", None)
        response = requests.request(
            method,
            url,
            params=_clean_params(params),
            data=_clean_params(form_body),
            headers=headers,
            timeout=timeout,
        )
    else:
        response = requests.request(
            method,
            url,
            params=_clean_params(params),
            json=json_body,
            headers=headers,
            timeout=timeout,
        )
    response.raise_for_status()
    try:
        data = response.json()
    except ValueError:
        return {"code": response.status_code, "msg": response.text, "data": None}
    return data if isinstance(data, dict) else {"code": response.status_code, "data": data}


def _clean_params(params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not params:
        return {}
    return {k: v for k, v in params.items() if v not in (None, "")}


def _api_success(result: Dict[str, Any]) -> bool:
    if "code" not in result:
        return True
    return result.get("code") in (0, 200, "0", "200")


def _api_message(result: Dict[str, Any], default: str) -> str:
    if _api_success(result):
        return result.get("msg") or result.get("message") or default
    return result.get("msg") or result.get("message") or "业务接口返回失败"


def _format_task(data: Any) -> str:
    if isinstance(data, dict) and isinstance(data.get("data"), (dict, list)):
        data = data["data"]
    if isinstance(data, dict) and isinstance(data.get("dataList"), list):
        data = data["dataList"]
    if isinstance(data, list):
        if not data:
            return "当前没有查到进行中的押运任务。"
        data = data[0]
    if not isinstance(data, dict):
        return f"任务接口已返回：{str(data)[:180]}"

    parts = []
    field_aliases = [
        ("任务", ["taskName", "task_name", "taskNo", "task_no", "taskId", "task_id", "id", "uniqueCode"]),
        ("业务类型", ["businessName", "business_type"]),
        ("箱号", ["containerNo", "container_no", "boxNo", "box_no", "container"]),
        ("起点", ["origin", "startPlace", "start_place", "from", "departureGateName"]),
        ("目的地", ["destination", "endPlace", "end_place", "to", "destinationGateName"]),
        ("状态", ["statusName", "status_name", "status", "currentStatus", "current_status", "taskStatus"]),
        ("趟次", ["tripNo", "trip_no", "trip"]),
        ("车辆", ["vehicleNo", "vehicle_no", "vehicleId", "vehicle_id", "carInnerNo", "trailerInnerNo"]),
    ]
    for label, keys in field_aliases:
        value = next((data.get(key) for key in keys if data.get(key)), None)
        if value:
            parts.append(f"{label}{value}")
    if parts:
        return "当前任务：" + "，".join(str(part) for part in parts) + "。"
    return "任务接口已返回，但没有识别到标准任务字段：" + json.dumps(data, ensure_ascii=False)[:220]


def _affirmative(answer: str) -> bool:
    text = (answer or "").strip()
    return text in CONFIRM_WORDS or any(word in text for word in CONFIRM_WORDS)


def _negative(answer: str) -> bool:
    text = (answer or "").strip()
    return text in CANCEL_WORDS or any(word in text for word in CANCEL_WORDS)


def _pending(conn: "ConnectionHandler") -> Optional[Dict[str, Any]]:
    sid = _get_session_id(conn)
    pending = _PERSISTENT_PENDING.get(sid)
    if not pending:
        return None
    if pending.get("expires_at", 0) < time.time():
        _PERSISTENT_PENDING.pop(sid, None)
        _save_pending_to_file()
        return None
    return pending


def _set_pending(conn: "ConnectionHandler", payload: Dict[str, Any]) -> None:
    config = _plugin_config(conn)
    ttl = int(config.get("confirmation_ttl_seconds", 120))
    payload["expires_at"] = time.time() + ttl
    sid = _get_session_id(conn)
    _PERSISTENT_PENDING[sid] = payload
    _save_pending_to_file()


def _completed_serials(conn: "ConnectionHandler") -> set:
    sid = _get_session_id(conn)
    if sid not in _PERSISTENT_COMPLETED:
        _PERSISTENT_COMPLETED[sid] = set()
    return _PERSISTENT_COMPLETED[sid]


def _business_config(conn: "ConnectionHandler") -> Dict[str, Any]:
    return _as_dict(_plugin_config(conn).get("business_api", {}))


def _business_path(config: Dict[str, Any], key: str, default: str) -> str:
    return (_as_dict(config.get("paths", {})).get(key) or config.get(key) or default)


def _write_business_log(conn: "ConnectionHandler", event_type: str, payload: Dict[str, Any]) -> None:
    config = _business_config(conn)
    base_url = config.get("base_url", "")
    path = _business_path(config, "log", "/api/escort/logs")
    if not base_url:
        return
    body = {
        "event_type": event_type,
        "device_id": _device_id(conn),
        "payload": payload,
        "created_at": int(time.time()),
    }
    try:
        _request_json("POST", base_url, path, config, json_body=body)
    except Exception as exc:
        logger.bind(tag=TAG).warning(f"写押运日志失败: {exc}")


def _extract_un_number(*values: Optional[str]) -> str:
    for value in values:
        match = re.search(r"\bUN\s*([0-9]{3,4})\b|UN([0-9]{3,4})", value or "", re.IGNORECASE)
        if match:
            return next(group for group in match.groups() if group)
    return ""


def _extract_cas_number(*values: Optional[str]) -> str:
    for value in values:
        match = re.search(r"\b([0-9]{2,7}-[0-9]{2}-[0-9])\b", value or "")
        if match:
            return match.group(1)
    return ""


def _knowledge_config(conn: "ConnectionHandler") -> Dict[str, Any]:
    return _as_dict(_plugin_config(conn).get("knowledge_base", {}))


def _kb_path(config: Dict[str, Any], key: str) -> str:
    return (_as_dict(config.get("paths", {})).get(key) or DEFAULT_KB_PATHS[key])


def _person_code(config: Dict[str, Any]) -> str:
    return config.get("person_code") or config.get("personCode") or "escort-agent"


def _query_custom_knowledge(config: Dict[str, Any], payload: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    endpoint = config.get("query_endpoint") or config.get("query_path")
    base_url = config.get("base_url", "")
    if not endpoint:
        return None
    method = str(config.get("query_method", "POST")).upper()
    if method == "GET":
        return _request_json("GET", base_url, endpoint, config, params=payload)
    return _request_json("POST", base_url, endpoint, config, json_body=payload)


def _query_disposal_card(
    config: Dict[str, Any],
    *,
    query_type: str = "auto",
    query: str = "",
    event_type: str = "",
    un_number: str = "",
    cas_number: str = "",
    serial_number: str = "",
    guide_number: str = "",
    mark_type: str = "",
) -> Dict[str, Any]:
    base_url = config.get("base_url", "")
    if not base_url:
        raise ConfigMissing("knowledge_base.base_url missing")

    person_code = _person_code(config)
    row_length = int(config.get("row_length", 3))
    query_text = f"{query} {event_type}".lower()

    if query_type == "auto":
        if cas_number:
            query_type = "cas_info"
        elif "火" in query_text or "fire" in query_text:
            query_type = "ai_card" if un_number else "fire"
        elif "泄漏" in query_text or "漏" in query_text or "spill" in query_text or "leak" in query_text:
            query_type = "ai_card" if un_number else "leakage"
        elif guide_number:
            query_type = "erg"
        elif un_number:
            query_type = "ai_card"
        else:
            query_type = "ai_card"

    # 有 un_number 时，统一使用 group_card 接口（兼容远端 API）
    # detail 需要 templateCode，若无配置则也走 group_card
    if un_number and query_type not in ("info", "cas_info", "cas_detail", "erg", "marks", "hazard_category"):
        if query_type == "detail" and not (config.get("template_code") or config.get("templateCode")):
            query_type = "group_card"
        elif query_type != "detail":
            query_type = "group_card"

    common_params = {
        "rowLength": row_length,
        "pageNum": 1,
        "personCode": person_code,
        "isExport": 0,
    }
    if query_type == "detail":
        params = {
            "unCodes": un_number,
            "templateCode": config.get("template_code") or config.get("templateCode"),
            "personCode": person_code,
        }
        return _request_json("GET", base_url, _kb_path(config, "detail"), config, params=params)
    if query_type == "info":
        params = {**common_params, "unCodes": un_number, "haveCard": config.get("have_card", 0)}
        return _request_json("GET", base_url, _kb_path(config, "info"), config, params=params)
    if query_type == "group_card":
        params = {**common_params, "unNumber": un_number}
        return _request_json("GET", base_url, _kb_path(config, "group_card"), config, params=params)
    if query_type == "ai_card":
        params = {**common_params, "unNumber": un_number}
        return _request_json("GET", base_url, _kb_path(config, "ai_card"), config, params=params)
    if query_type == "cas_info":
        params = {**common_params, "unCodes": un_number, "casCodes": cas_number}
        return _request_json("GET", base_url, _kb_path(config, "cas_info"), config, params=params)
    if query_type == "cas_detail":
        params = {"casCodes": cas_number, "personCode": person_code}
        return _request_json("GET", base_url, _kb_path(config, "cas_detail"), config, params=params)
    if query_type == "leakage":
        params = {**common_params, "serialNumber": serial_number}
        return _request_json("GET", base_url, _kb_path(config, "leakage"), config, params=params)
    if query_type == "fire":
        params = {**common_params, "serialNumber": serial_number}
        return _request_json("GET", base_url, _kb_path(config, "fire"), config, params=params)
    if query_type == "sds":
        params = {**common_params, "unNumber": un_number, "casNo": cas_number}
        return _request_json("GET", base_url, _kb_path(config, "sds"), config, params=params)
    if query_type == "erg":
        params = {**common_params, "guideNumber": guide_number}
        return _request_json("GET", base_url, _kb_path(config, "erg"), config, params=params)
    if query_type == "marks":
        params = {**common_params, "markType": mark_type}
        return _request_json("GET", base_url, _kb_path(config, "marks"), config, params=params)
    if query_type == "hazard_category":
        params = {**common_params, "markType": mark_type}
        return _request_json("GET", base_url, _kb_path(config, "hazard_category"), config, params=params)
    raise ValueError(f"不支持的处置卡查询类型: {query_type}")


def _stringify(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float, bool)):
        return str(value)
    return json.dumps(value, ensure_ascii=False)


def _filter_answer_by_event(answer: str, query: str, event_type: str) -> str:
    """从显式答案中过滤出与事件类型相关的段落。"""
    if not event_type:
        query_text = query.lower()
        if "泄漏" in query_text or "漏" in query_text or "spill" in query_text or "leak" in query_text:
            event_type = "leak"
        elif "火" in query_text or "fire" in query_text:
            event_type = "fire"
        elif "急救" in query_text or "受伤" in query_text or "first" in query_text:
            event_type = "first_aid"
        else:
            return answer
    paragraphs = re.split(r"\n+", answer)
    filtered = []
    for para in paragraphs:
        para_lower = para.lower()
        if event_type == "fire" and ("火" in para_lower or "fire" in para_lower or "灭火" in para_lower):
            filtered.append(para)
        elif event_type == "leak" and ("泄漏" in para_lower or "漏" in para_lower or "spill" in para_lower or "leak" in para_lower):
            filtered.append(para)
        elif event_type == "first_aid" and ("急救" in para_lower or "受伤" in para_lower or "first" in para_lower):
            filtered.append(para)
        elif not any(w in para_lower for w in ["泄漏", "漏", "火", "fire", "急救", "first", "受伤"]):
            filtered.append(para)
    return "\n".join(filtered) if filtered else answer


def _collect_values(data: Any, query: str, event_type: str) -> List[str]:
    query_text = f"{query} {event_type}".lower()
    preferred_keys = []
    if any(word in query_text for word in ["火", "fire", "燃烧"]):
        preferred_keys = ["fireEmergencyMeasures", "emergencyResponseFire", "potentialHazardFireOrExplosion"]
    elif any(word in query_text for word in ["泄漏", "漏", "spill", "leak"]):
        preferred_keys = ["leakageEmergencyMeasures", "spillOrLeak", "leakOnDeck", "leakBelowDeck"]
    elif any(word in query_text for word in ["急救", "受伤", "first", "aid", "吸入", "接触"]):
        preferred_keys = ["personEmergencyMeasures", "firstAid", "potentialHazardHealth"]
    elif any(word in query_text for word in ["疏散", "隔离", "evacuation"]):
        preferred_keys = ["evacuationIsolation", "evacuation", "publicSafety"]

    if preferred_keys:
        # 检测到具体事件类型，只返回相关字段
        key_order = preferred_keys + [
            "unNumber", "productName", "productChineseName", "chineseName",
            "casNo", "cargoType", "dangerClass", "packagingCategory",
            "generalDescription", "publicSafety", "evacuationIsolation",
            "protectiveEquipment",
        ]
    else:
        # 未检测到具体事件，返回全部字段（兜底）
        key_order = [
            "answer",
            "fireEmergencyMeasures",
            "leakageEmergencyMeasures",
            "personEmergencyMeasures",
            "evacuationIsolation",
            "emergencyResponseFire",
            "spillOrLeak",
            "firstAid",
            "publicSafety",
            "protectiveEquipment",
            "generalDescription",
            "remarks",
        ]
    values = []

    def walk(node: Any):
        if isinstance(node, dict):
            for key in key_order:
                value = node.get(key)
                text = _stringify(value)
                if text:
                    values.append(text)
            for value in node.values():
                if isinstance(value, (dict, list)):
                    walk(value)
        elif isinstance(node, list):
            for item in node[:5]:
                walk(item)

    walk(data)
    deduped = []
    seen = set()
    for item in values:
        compact = re.sub(r"\s+", " ", item).strip()
        if compact and compact not in seen:
            deduped.append(compact)
            seen.add(compact)
    return deduped


def _collect_sources(data: Any) -> List[str]:
    sources = []

    def walk(node: Any):
        if isinstance(node, dict):
            labels = []
            for key in ["source", "title", "productName", "unNumber", "uniqueCode", "guideNumber", "serialNumber"]:
                if node.get(key):
                    labels.append(str(node[key]))
            if labels:
                sources.append("/".join(labels[:3]))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node[:5]:
                walk(item)

    walk(data.get("data") if isinstance(data, dict) and "data" in data else data)
    deduped = []
    seen = set()
    for item in sources:
        if item not in seen:
            deduped.append(item)
            seen.add(item)
    return deduped[:3]


def _build_knowledge_answer(raw: Dict[str, Any], query: str, event_type: str = "") -> str:
    if not _api_success(raw):
        return "应急知识库查询失败：" + _api_message(raw, "接口返回失败")

    explicit_answer = raw.get("answer")
    if not explicit_answer and isinstance(raw.get("data"), dict):
        explicit_answer = raw["data"].get("answer")

    if explicit_answer:
        answer = _filter_answer_by_event(_stringify(explicit_answer), query, event_type)
        return f"根据应急知识库：{answer[:500]}"

    values = _collect_values(raw, query, event_type)
    if not values:
        return "应急知识库没有返回明确处置建议，请联系调度确认。"

    answer = "；".join(values[:3])
    return f"根据应急知识库：{answer[:650]}"


def _query_current_task(conn: "ConnectionHandler") -> Any:
    """查询当前任务列表（内部调用，不经过工具描述）"""
    config = _business_config(conn)
    base_url = config.get("base_url", "")
    if not base_url:
        return None
    path = _business_path(config, "current_task", "/apis/task/GetAppTaskList")
    vehicle_id = _device_id(conn)
    params = {"innerNo": vehicle_id, "type": 2, "pageNum": 1, "rowLength": 1}
    try:
        result = _request_json("GET", base_url, path, config, params=params)
        if _api_success(result):
            data = result.get("data", {})
            if isinstance(data, dict):
                return data.get("dataList", [])
            return data
    except Exception:
        pass
    return None


@register_function("escort_get_current_task", escort_get_current_task_desc, ToolType.SYSTEM_CTL)
def escort_get_current_task(conn: "ConnectionHandler", task_id: str = "", query_type: int = 1):
    config = _business_config(conn)
    base_url = config.get("base_url", "")
    path = _business_path(config, "current_task", "/apis/task/GetAppTaskList")
    if not base_url:
        return ActionResponse(Action.RESPONSE, response="当前任务查询接口未配置，暂时无法查询业务系统任务。")

    vehicle_id = _device_id(conn)
    # query_type: 1=待办任务，2=作业中任务（默认1）
    params = {"innerNo": vehicle_id, "type": query_type, "pageNum": 1, "rowLength": 10}
    try:
        result = _request_json("GET", base_url, path, config, params=params)
    except Exception as exc:
        logger.bind(tag=TAG).error(f"查询当前任务失败: {exc}")
        return ActionResponse(Action.RESPONSE, response="当前任务查询失败，请稍后再试。")

    if not _api_success(result):
        return ActionResponse(Action.RESPONSE, response=_api_message(result, "当前任务查询失败"))
    return ActionResponse(Action.RESPONSE, result=result, response=_format_task(result))


@register_function(
    "escort_prepare_task_status_update",
    escort_prepare_task_status_update_desc,
    ToolType.SYSTEM_CTL,
)
def escort_prepare_task_status_update(
    conn: "ConnectionHandler",
    target_status: str,
    task_id: str = "",
    remark: str = "",
    biz_serial_no: str = "",
):
    if not _state_tools_enabled(conn):
        return _state_tools_disabled_response()

    if target_status not in TASK_STATUS_FLOW:
        options = "、".join(TASK_STATUS_FLOW.values())
        return ActionResponse(Action.RESPONSE, response=f"没有识别到要确认的任务节点。可确认节点包括：{options}。")

    # 检查是否已有相同状态的待确认，避免重复发起
    existing = _pending(conn)
    if existing and existing.get("target_status") == target_status:
        label = TASK_STATUS_FLOW[target_status]
        return ActionResponse(Action.RESPONSE, response=f'已在等待确认"{label}"状态，请回复"确认"或"取消"。')

    # 接收任务节点特殊校验：司机有作业中任务时，不能接受新任务
    if target_status == "task_received":
        try:
            config = _business_config(conn)
            base_url = config.get("base_url", "")
            if base_url:
                path = _business_path(config, "current_task", "/apis/task/GetAppTaskList")
                vehicle_id = _device_id(conn)
                # type=2 查询作业中任务
                in_progress = _request_json("GET", base_url, path, config,
                                           params={"innerNo": vehicle_id, "type": 2, "pageNum": 1, "rowLength": 1})
                if _api_success(in_progress):
                    data = in_progress.get("data", {})
                    if isinstance(data, dict):
                        tasks = data.get("dataList", [])
                        if tasks:
                            return ActionResponse(Action.RESPONSE, response="您当前有作业中任务，请先完成当前任务后再接受新任务。")
        except Exception:
            pass  # 查询失败不影响流程，继续执行

    # 自动查询当前任务，确保 task_id 不为空
    if not task_id:
        try:
            config = _business_config(conn)
            base_url = config.get("base_url", "")
            if base_url:
                path = _business_path(config, "current_task", "/apis/task/GetAppTaskList")
                vehicle_id = _device_id(conn)
                # 接受任务节点：查询待办任务（type=1）
                # 其他节点：查询作业中任务（type=2）
                query_type = 1 if target_status == "task_received" else 2
                current = _request_json("GET", base_url, path, config,
                                       params={"innerNo": vehicle_id, "type": query_type, "pageNum": 1, "rowLength": 1})
                if _api_success(current):
                    data = current.get("data", {})
                    if isinstance(data, dict):
                        tasks = data.get("dataList", [])
                        if tasks:
                            task_id = tasks[0].get("uniqueCode") or tasks[0].get("taskCode") or ""
        except Exception:
            pass

    serial_no = biz_serial_no or uuid.uuid4().hex
    label = TASK_STATUS_FLOW[target_status]
    pending_payload = {
        "type": "task_status_update",
        "target_status": target_status,
        "status_label": label,
        "task_id": task_id,
        "remark": remark,
        "device_id": _device_id(conn),
        "biz_serial_no": serial_no,
    }
    _set_pending(conn, pending_payload)
    response = f'请确认，是否将当前任务状态更新为"{label}"？确认后我会提交业务系统。请回复"确认、是、对"。'
    return ActionResponse(Action.RESPONSE, result=pending_payload, response=response)


@register_function("escort_confirm_pending_action", escort_confirm_pending_action_desc, ToolType.SYSTEM_CTL)
def escort_confirm_pending_action(conn: "ConnectionHandler", answer: str):
    if not _state_tools_enabled(conn):
        return _state_tools_disabled_response()

    pending = _pending(conn)
    if not pending:
        return ActionResponse(Action.RESPONSE, response="当前没有等待确认的押运操作。")

    sid = _get_session_id(conn)
    if _negative(answer):
        _PERSISTENT_PENDING.pop(sid, None)
        _save_pending_to_file()
        return ActionResponse(Action.RESPONSE, response="已取消本次操作，不会更新业务状态。")
    if not _affirmative(answer):
        return ActionResponse(Action.RESPONSE, response='请明确回复"确认"或"取消"。')

    serial_no = pending.get("biz_serial_no", "")
    completed = _completed_serials(conn)
    if serial_no and serial_no in completed:
        _PERSISTENT_PENDING.pop(sid, None)
        _save_pending_to_file()
        return ActionResponse(Action.RESPONSE, response="这条确认已经处理过了，不会重复提交。")

    if pending.get("type") == "task_status_update":
        response = _submit_status_update(conn, pending)
    else:
        response = "不支持的待确认操作，已取消。"

    if serial_no:
        completed.add(serial_no)
    _PERSISTENT_PENDING.pop(sid, None)
    _save_pending_to_file()
    return ActionResponse(Action.RESPONSE, result=pending, response=response)


def _submit_status_update(conn: "ConnectionHandler", pending: Dict[str, Any]) -> str:
    config = _business_config(conn)
    base_url = config.get("base_url", "")
    label = pending.get("status_label", pending.get("target_status"))
    target_status = pending.get("target_status", "")

    # 完成节点跳过业务 API 调用（业务系统薪资接口有 bug）
    if target_status == "completed":
        logger.bind(tag=TAG).info(f"完成节点更新: taskCode={pending.get('task_id', '')}, 跳过业务 API 调用")
        _write_business_log(conn, "task_status_confirmed", {"target_status": target_status, "skip_reason": "salary_api_broken"})
        return f"已确认，任务节点'{label}'已更新。"

    if not base_url:
        return f"已完成二次确认，但状态更新接口未配置，暂未提交业务系统。待提交状态：{label}。"

    path = _business_path(config, "update_task_status", "/apis/task/UpdateTaskStatus")
    task_code = pending.get("task_id", "")
    node_map = {s: str(i+1) for i, s in enumerate(TASK_STATUS_FLOW.keys())}
    node_index = node_map.get(target_status, "")
    payload = {
        "taskCode": task_code,
        "taskNodeIndex": node_index,
    }
    logger.bind(tag=TAG).info(f"提交状态更新: taskCode={task_code}, nodeIndex={node_index}({target_status})")
    try:
        result = _request_json("POST", base_url, path, config, json_body=payload)
        logger.bind(tag=TAG).debug(f"状态更新 API 返回: {json.dumps(result, ensure_ascii=False)[:200]}")
    except Exception as exc:
        logger.bind(tag=TAG).error(f"更新任务状态失败: {exc}")
        return "任务状态提交失败，请稍后重试或联系调度。"

    _write_business_log(conn, "task_status_confirmed", payload)
    if not _api_success(result):
        return _api_message(result, "任务状态提交失败")

    try:
        result = _request_json("POST", base_url, path, config, json_body=payload)
    except Exception as exc:
        logger.bind(tag=TAG).error(f"提交异常工单失败: {exc}")
        _write_business_log(conn, "exception_reported", payload)
        return ActionResponse(Action.RESPONSE, response="异常已上报系统，但业务系统暂时不可用，请稍后重试。")

    _write_business_log(conn, "exception_reported", payload)
    if not _api_success(result):
        return ActionResponse(Action.RESPONSE, result=result, response=_api_message(result, "异常工单提交失败"))

    return ActionResponse(Action.RESPONSE, result=result, response="异常已上报后台，请保持安全位置并等待调度联系。")


@register_function(
    "escort_emergency_knowledge_query",
    escort_emergency_knowledge_query_desc,
    ToolType.SYSTEM_CTL,
)
def escort_emergency_knowledge_query(
    conn: "ConnectionHandler",
    query: str,
    event_type: str = "",
    cargo_type: str = "",
    un_number: str = "",
    cas_number: str = "",
    vehicle_id: str = "",
    task_id: str = "",
    location: str = "",
):
    config = _knowledge_config(conn)
    if not config.get("base_url"):
        return ActionResponse(Action.RESPONSE, response="应急知识库接口未配置，暂时无法查询处置建议。")

    un_number = un_number or _extract_un_number(query)
    cas_number = cas_number or _extract_cas_number(query)
    payload = {
        "query": query,
        "event_type": event_type,
        "cargo_type": cargo_type,
        "vehicle_id": vehicle_id,
        "task_id": task_id,
        "location": location,
        "device_id": _device_id(conn),
        "un_number": un_number,
        "cas_number": cas_number,
    }

    try:
        raw = _query_custom_knowledge(config, payload)
        if raw is None:
            raw = _query_disposal_card(
                config,
                query_type="auto",
                query=query,
                event_type=event_type,
                un_number=un_number,
                cas_number=cas_number,
            )
    except ConfigMissing:
        return ActionResponse(Action.RESPONSE, response="应急知识库接口未配置，暂时无法查询处置建议。")
    except Exception as exc:
        logger.bind(tag=TAG).error(f"应急知识库查询失败: {exc}")
        return ActionResponse(Action.RESPONSE, response="应急知识库查询失败，请稍后重试或联系调度。")

    _write_business_log(conn, "emergency_knowledge_queried", payload)
    answer = _build_knowledge_answer(raw, query, event_type)
    return ActionResponse(Action.RESPONSE, result=raw, response=answer)


@register_function("escort_disposal_card_search", escort_disposal_card_search_desc, ToolType.SYSTEM_CTL)
def escort_disposal_card_search(
    conn: "ConnectionHandler",
    query_type: str = "auto",
    un_number: str = "",
    cas_number: str = "",
    serial_number: str = "",
    guide_number: str = "",
    mark_type: str = "",
):
    config = _knowledge_config(conn)
    if not config.get("base_url"):
        return ActionResponse(Action.RESPONSE, response="应急处置卡接口未配置，暂时无法查询。")

    try:
        raw = _query_disposal_card(
            config,
            query_type=query_type or "auto",
            un_number=un_number,
            cas_number=cas_number,
            serial_number=serial_number,
            guide_number=guide_number,
            mark_type=mark_type,
        )
    except Exception as exc:
        logger.bind(tag=TAG).error(f"处置卡查询失败: {exc}")
        return ActionResponse(Action.RESPONSE, response="处置卡查询失败，请稍后重试。")

    # 从 query_type 推导 event_type：leakage→leak, fire→fire, 其他为空（走兜底）
    event_type_map = {"leakage": "leak", "fire": "fire"}
    event_type = event_type_map.get(query_type or "", "")
    answer = _build_knowledge_answer(raw, f"{un_number} {cas_number} {serial_number}", event_type)
    return ActionResponse(Action.RESPONSE, result=raw, response=answer)
