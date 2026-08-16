import json
import time
import uuid
from typing import Any, Dict, Optional, Tuple
from urllib.parse import quote

from .data_safety import sanitize_for_trace, sanitize_text
from .http_client import ApiNotConfigured, ApiRequestError, HttpClient, api_ok
from .settings import Settings


STATUS_LABELS = {
    "task_received": "任务接收",
    "depart": "出车",
    "arrive_terminal": "到码头",
    "load_container": "装箱",
    "leave_terminal": "出码头",
    "arrive_yard": "进堆场",
    "unload_container": "卸箱",
    "leave_yard": "出堆场",
    "completed": "完成",
}
STATUS_FLOW = tuple(STATUS_LABELS.keys())
_STATUS_INDEX = {status: index for index, status in enumerate(STATUS_FLOW)}
_STATUS_BY_LABEL = {label: status for status, label in STATUS_LABELS.items()}


MOCK_TASK_DATA = {
    "code": 200,
    "msg": "success",
    "data": {
        "taskName": "危品押运-A001",
        "containerNo": "BGBU4706816",
        "startPlace": "盛东码头",
        "destination": "芦危堆场",
        "statusName": "作业中-到码头",
        "tripNo": "第 2 趟",
        "unCode": "1090",
        "imdgCode": "3",
        "cargoName": "丙酮",
    },
}


class BusinessService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.business = HttpClient(
            settings.business_base_url,
            settings.business_api_token,
            settings.request_timeout_seconds,
            service_name="车辆业务系统接口",
        )
        self.xiaozhi = HttpClient(
            settings.xiaozhi_base_url,
            settings.xiaozhi_api_token,
            settings.request_timeout_seconds,
            service_name="xiaozhi-server 播报接口",
        )
        self._use_mock = not settings.business_base_url

    async def current_task(self, device_id: str, task_id: str = "") -> str:
        if self._use_mock:
            return _format_task(MOCK_TASK_DATA.get("data"))
        raw = await self._current_task_response(device_id, task_id)
        if not api_ok(raw):
            return raw.get("msg") or "当前任务查询失败。"
        return _format_task(raw.get("data", raw))

    async def current_task_status(self, device_id: str, task_id: str = "") -> str:
        raw = await self._current_task_response(device_id, task_id)
        if not api_ok(raw):
            return ""
        return _extract_task_status(raw.get("data", raw))

    async def _current_task_response(self, device_id: str, task_id: str = "") -> Dict[str, Any]:
        if not self.settings.business_base_url:
            raise ApiNotConfigured("business api is not configured")

        inner_no = self.settings.vehicle_inner_no or device_id
        # 调用业务系统 GetAppTaskList 接口
        raw = await self.business.get(
            self.settings.business_task_list_path,
            {"innerNo": inner_no, "type": 2, "pageNum": 1, "rowLength": 10},
        )
        return raw

    async def update_status(self, pending: Dict[str, Any]) -> str:
        if self._use_mock:
            label = pending.get("status_label") or pending.get("target_status")
            return f"Mock 模式：已记录状态变更→{label}。（真实 API 接入后将提交到业务系统）"
        if not self.settings.business_base_url:
            label = pending.get("status_label") or pending.get("target_status")
            return f"已完成二次确认，但业务状态接口未配置，暂未提交。待提交状态：{label}。"

        inner_no = self.settings.vehicle_inner_no or pending.get("device_id", "")
        task_code = pending.get("task_id", "")
        # 调用业务系统 UpdateTaskStatus 接口
        body = {
            "taskCode": task_code,
            "taskNodeIndex": pending.get("target_status", ""),
            "carInnerNo": inner_no,
            "driverJobNumber": "",
            "driverName": "",
            "supercargoJobNumber": "",
            "supercargoName": "",
            "lon": "",
            "lat": "",
        }
        raw = await self.business.post(self.settings.business_update_task_status_path, body)
        if not api_ok(raw):
            return raw.get("msg") or "任务状态提交失败。"
        return f"已确认，并提交任务状态：{pending.get('status_label')}。"

    async def create_exception(self, event: Dict[str, Any]) -> str:
        if self._use_mock:
            exc_type = event.get("exception_type", "未知异常")
            return f"Mock 模式：已记录异常→{exc_type}。（真实 API 接入后将创建异常工单）"
        if not self.settings.business_base_url:
            return "异常信息已接收，但异常工单接口未配置，暂未提交业务系统。"

        # 调用业务系统 AddCargoDamaged 接口
        task_cargo_str = json.dumps([{
            "taskCode": event.get("task_id", ""),
            "boxNo": event.get("box_no", ""),
            "damageDescription": event.get("description", ""),
        }])
        body = {
            "taskCargoStr": task_cargo_str,
            "lon": event.get("location", ""),
            "lat": "",
        }
        raw = await self.business.post(self.settings.business_add_cargo_damaged_path, body)
        if not api_ok(raw):
            return raw.get("msg") or "异常工单提交失败。"
        return "异常已上报后台，请保持安全位置并等待调度联系。"

    async def query_exception(self, exception_id: str) -> Dict[str, Any]:
        """查询工单详情"""
        if self._use_mock:
            return {
                "code": 200,
                "msg": "Mock 模式",
                "data": {
                    "id": exception_id,
                    "status": "pending",
                    "status_label": "待处理",
                    "exception_type": "vehicle_fault",
                    "exception_type_label": "车辆故障",
                },
            }
        path = self.settings.business_exception_query_path.format(
            exception_id=quote(exception_id, safe="")
        )
        raw = await self.business.get(path)
        return raw

    async def list_exceptions(
        self,
        vehicle_id: str = "",
        status: str = "",
        limit: int = 20,
        offset: int = 0,
    ) -> Dict[str, Any]:
        """查询工单列表"""
        if self._use_mock:
            return {
                "code": 200,
                "msg": "Mock 模式",
                "data": {"list": [], "total": 0},
            }
        params = {
            "vehicle_id": vehicle_id,
            "status": status,
            "limit": limit,
            "offset": offset,
        }
        raw = await self.business.get(self.settings.business_exception_list_path, params)
        return raw

    async def update_exception_status(
        self, exception_id: str, new_status: str, remark: str = ""
    ) -> str:
        """更新工单状态"""
        if self._use_mock:
            return f"Mock 模式：工单状态已更新为 {new_status}。"
        body = {"status": new_status, "remark": remark}
        path = self.settings.business_exception_status_path.format(
            exception_id=quote(exception_id, safe="")
        )
        raw = await self.business.put(path, body)
        if not api_ok(raw):
            return raw.get("msg") or "工单状态更新失败。"
        return "工单状态已更新。"

    async def write_log(self, event: Dict[str, Any]) -> Dict[str, Any]:
        body = _log_body(event)
        if self._use_mock:
            return {"code": 200, "msg": "Mock 模式：日志已记录（真实 API 接入后将写入业务系统）", "data": body}
        if not self.settings.business_base_url:
            return _reserved_log_result(body)
        try:
            raw = await self.business.post(self.settings.business_log_path, body)
        except ApiRequestError as exc:
            return exc.to_result()
        if not api_ok(raw):
            raw_msg = raw.get("msg") or "业务日志写入失败。"
            return {
                "code": raw.get("code", 500),
                "msg": sanitize_text(str(raw_msg)),
                "data": sanitize_for_trace(raw.get("data")),
            }
        return {"code": 200, "msg": "业务日志已写入业务系统。", "data": sanitize_for_trace(raw.get("data", raw))}

    async def speak(self, device_id: str, text: str, priority: int, biz_serial_no: Optional[str] = None) -> Dict[str, Any]:
        if not self.settings.xiaozhi_base_url:
            raise ApiNotConfigured("xiaozhi speak api is not configured")
        body = {
            "device_id": device_id,
            "text": text,
            "priority": priority,
            "biz_serial_no": biz_serial_no or uuid.uuid4().hex,
        }
        return await self.xiaozhi.post(self.settings.xiaozhi_speak_path, body)

    async def device_status(self, device_id: str) -> Dict[str, Any]:
        if self._use_mock:
            return {"code": 200, "online": True, "tts_ready": True, "data": {"device_id": device_id, "status": "online"}}
        if not self.settings.xiaozhi_base_url:
            raise ApiNotConfigured("xiaozhi device status api is not configured")
        path = self.settings.xiaozhi_device_status_path.format(device_id=quote(device_id or "", safe=""))
        return await self.xiaozhi.get(path)

    async def test_business_api(self, device_id: str = "") -> Dict[str, Any]:
        """测试业务系统接口连通性"""
        results = {}
        inner_no = self.settings.vehicle_inner_no or device_id

        # 测试 1: 任务列表查询
        try:
            raw = await self.business.get(
                self.settings.business_task_list_path,
                {"innerNo": inner_no, "type": 2, "pageNum": 1, "rowLength": 1},
            )
            results["task_list"] = {
                "status": "ok" if api_ok(raw) else "failed",
                "code": raw.get("code"),
                "msg": raw.get("msg", ""),
                "data_count": len(raw.get("data", {}).get("dataList", raw.get("data", {}).get("list", []))) if isinstance(raw.get("data"), dict) else 0,
            }
        except Exception as exc:
            results["task_list"] = {"status": "error", "msg": str(exc)}

        # 测试 2: 任务状态查询（selectTaskStatus 需要船名航次箱号）
        try:
            raw = await self.business.get(
                "/apis/task/selectTaskStatus",
                {"shipEnglishName": "", "vesselVoyage": "", "boxNo": ""},
            )
            results["task_status"] = {
                "status": "ok" if api_ok(raw) else "failed",
                "code": raw.get("code"),
                "task_status": raw.get("data"),
            }
        except Exception as exc:
            results["task_status"] = {"status": "error", "msg": str(exc)}

        return {
            "code": 200,
            "msg": "业务系统接口测试完成",
            "data": {
                "base_url": self.settings.business_base_url,
                "vehicle_inner_no": inner_no,
                "tests": results,
            },
        }


def _format_task(data: Any) -> str:
    data = _first_task_record(data)
    if not isinstance(data, dict) or not data:
        return "当前没有查到进行中的押运任务。"
    # 兼容业务系统字段名
    fields = [
        ("任务", ["uniqueCode", "taskName", "task_name", "taskNo", "task_no", "taskId", "task_id", "id"]),
        ("箱号", ["boxNo", "containerNo", "container_no", "boxNo", "box_no"]),
        ("起点", ["departureGateName", "origin", "startPlace", "start_place"]),
        ("目的地", ["destinationGateName", "destination", "endPlace", "end_place"]),
        ("业务", ["businessName", "statusName", "status_name", "status", "currentStatus", "current_status"]),
        ("UN号", ["unCode", "un_number"]),
        ("危类", ["imdgCode", "imdg_code"]),
    ]
    parts = []
    for label, keys in fields:
        value = next((data.get(key) for key in keys if data.get(key)), None)
        if value:
            parts.append(f"{label}{value}")
    return "当前任务：" + "，".join(parts) + "。" if parts else "任务接口已返回，但没有标准任务摘要字段。"


def _extract_task_status(data: Any) -> str:
    data = _first_task_record(data)
    if not isinstance(data, dict):
        return ""
    keys = (
        "currentStatus",
        "current_status",
        "taskStatus",
        "task_status",
        "status",
        "statusCode",
        "status_code",
        "statusName",
        "status_name",
    )
    for key in keys:
        status = normalize_task_status(data.get(key))
        if status:
            return status
    return ""


def _first_task_record(data: Any) -> Any:
    if isinstance(data, list):
        return data[0] if data else {}
    if not isinstance(data, dict):
        return data
    # 业务系统格式：data.dataList
    for key in ("dataList", "list", "records", "items"):
        value = data.get(key)
        if isinstance(value, list):
            return value[0] if value else {}
    # 嵌套 data 对象
    for key in ("current_task", "currentTask", "task", "record", "data"):
        value = data.get(key)
        if isinstance(value, dict):
            return value
    return data


def _log_body(event: Dict[str, Any]) -> Dict[str, Any]:
    event = event or {}
    body = {
        "event_type": str(event.get("event_type") or "").strip(),
        "device_id": event.get("device_id") or "",
        "vehicle_id": event.get("vehicle_id") or "",
        "task_id": event.get("task_id") or "",
        "level": str(event.get("level") or "info").strip() or "info",
        "content": event.get("content") or "",
        "payload": event.get("payload") or {},
        "biz_serial_no": event.get("biz_serial_no") or "",
    }
    return sanitize_for_trace(body)


def _reserved_log_result(body: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "code": 202,
        "msg": "日志写入接口已预留。",
        "accepted": True,
        "data": {
            "status": "reserved",
            "scenario": "escort_log",
            "device_id": body.get("device_id"),
            "vehicle_id": body.get("vehicle_id"),
            "task_id": body.get("task_id"),
            "biz_serial_no": body.get("biz_serial_no"),
            "broadcast_text": "",
            "dispatch": False,
            "pending_integrations": ["现有业务日志API", "幂等业务流水号", "日志检索后台"],
        },
    }


def normalize_task_status(value: Any) -> str:
    status = str(value or "").strip()
    if status in STATUS_LABELS:
        return status
    return _STATUS_BY_LABEL.get(status, "")


def validate_status_transition(current_status: Any, target_status: Any) -> Tuple[bool, str]:
    target = normalize_task_status(target_status)
    if not target:
        return False, "unsupported target_status"

    current = normalize_task_status(current_status)
    if not current:
        return True, ""

    current_label = STATUS_LABELS[current]
    target_label = STATUS_LABELS[target]
    if current == target:
        return False, f"当前任务状态已经是“{target_label}”，无需重复更新。"

    current_index = _STATUS_INDEX[current]
    target_index = _STATUS_INDEX[target]
    if target_index == current_index + 1:
        return True, ""

    if current_index + 1 < len(STATUS_FLOW):
        next_status = STATUS_FLOW[current_index + 1]
        return False, (
            f"当前任务状态为“{current_label}”，不能直接更新为“{target_label}”。"
            f"下一步应为“{STATUS_LABELS[next_status]}”。"
        )
    return False, f"当前任务状态为“{current_label}”，不能继续更新为“{target_label}”。"


def new_pending_status(device_id: str, target_status: str, task_id: str = "", remark: str = "", biz_serial_no: str = "") -> Dict[str, Any]:
    return {
        "type": "task_status_update",
        "device_id": device_id,
        "target_status": target_status,
        "status_label": STATUS_LABELS[target_status],
        "task_id": task_id,
        "remark": remark,
        "biz_serial_no": biz_serial_no or uuid.uuid4().hex,
        "created_at": int(time.time()),
    }
