"""押运业务系统 Mock — 模拟真实 /apis/task/ 接口，零依赖。

启动：py -3 mock_business_api.py --port 8081
"""

import argparse
import json
import time
import uuid
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

# ======================== 数据存储 ========================

DEVICE_VEHICLE_MAP = {
    "10:20:ba:6c:d6:f0": "574",
}

INITIAL_TASKS = [
    {
        "uniqueCode": "2066650610097762304",
        "taskCode": "2066650610097762304",
        "businessName": "疏港（禁止双拖）",
        "businessType": 1,
        "boxNo": "HAMU2193623",
        "departureGateName": "冠东",
        "destinationGateName": "芦危堆场",
        "taskStatus": 1,
        "taskStatusName": "待办",
        "beginTime": "2026-06-16 07:34:29",
        "unCode": "1203",
        "imdgCode": "3",
        "carInnerNo": "574",
    },
    {
        "uniqueCode": "2066650081628041217",
        "taskCode": "2066650081628041217",
        "businessName": "空车",
        "businessType": 9,
        "departureGateName": "外高桥停车场",
        "taskStatus": 2,
        "taskStatusName": "作业中",
        "beginTime": "2026-06-16 06:32:31",
        "carInnerNo": "574",
    },
    {
        "uniqueCode": "2066693510135328768",
        "taskCode": "2066693510135328768",
        "businessName": "空车",
        "businessType": 9,
        "departureGateName": "芦危堆场",
        "destinationGateName": "芦危堆场",
        "taskStatus": 2,
        "taskStatusName": "作业中",
        "beginTime": "2026-06-16 09:25:14",
        "carInnerNo": "574",
    },
]

STATUS_NODES = {
    1: [{"nodeIndex": 1, "nodeName": "任务接收", "status": 0},
        {"nodeIndex": 2, "nodeName": "出车", "status": 0},
        {"nodeIndex": 3, "nodeName": "到码头", "status": 0},
        {"nodeIndex": 4, "nodeName": "装箱", "status": 0},
        {"nodeIndex": 5, "nodeName": "出码头", "status": 0},
        {"nodeIndex": 6, "nodeName": "进堆场", "status": 0},
        {"nodeIndex": 7, "nodeName": "卸箱", "status": 0},
        {"nodeIndex": 8, "nodeName": "出堆场", "status": 0},
        {"nodeIndex": 9, "nodeName": "完成", "status": 0}],
}

tasks_db = {t["taskCode"]: dict(t) for t in INITIAL_TASKS}
vehicle_tasks = {"574": list(tasks_db.keys())}
status_logs = []
exceptions = []
event_logs = []
lock = threading.Lock()


def success_response(data=None, msg="success"):
    return {"code": 200, "msg": msg, "data": data}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print(f"[Mock] {fmt % args}")

    def _send_json(self, data, status=200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length:
            raw = self.rfile.read(length).decode("utf-8")
            # 支持 form-urlencoded
            if "=" in raw and "&" not in raw.split("=")[0].split("&")[0]:
                return dict(pair.split("=", 1) for pair in raw.split("&") if "=" in pair)
            return json.loads(raw)
        return {}

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        params = parse_qs(parsed.query)

        if path == "/apis/task/GetAppTaskList":
            self._get_task_list(params)
        elif path == "/apis/task/GetAppTaskDetail":
            self._get_task_detail(params)
        elif path == "/apis/task/selectTaskStatus":
            self._select_task_status(params)
        elif path == "/api/escort/debug":
            self._debug()
        else:
            self._send_json({"code": 404, "msg": "not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_body()
        except Exception:
            body = {}

        if path == "/apis/task/UpdateTaskStatus":
            self._update_status(body)
        elif path == "/apis/task/AddCargoDamaged":
            self._add_cargo_damaged(body)
        elif path == "/apis/task/operation/UploadDocumentConfirmation":
            self._upload_document(body)
        elif path == "/api/escort/exceptions":
            self._create_exception(body)
        elif path == "/api/escort/logs":
            self._write_log(body)
        else:
            self._send_json({"code": 404, "msg": "not found"}, 404)

    def _get_task_list(self, params):
        inner_no = params.get("innerNo", [""])[0]
        vehicle = DEVICE_VEHICLE_MAP.get(inner_no, inner_no)
        # 如果 innerNo 为空，尝试用 device_id 映射
        if not vehicle or vehicle not in vehicle_tasks:
            # 尝试从 headers 中获取 device_id 映射
            vehicle = "574"  # 默认测试车辆
        task_ids = vehicle_tasks.get(vehicle, [])
        result = [tasks_db[tid] for tid in task_ids if tid in tasks_db]
        self._send_json(success_response({
            "pageNum": int(params.get("pageNum", [1])[0]),
            "pageSize": int(params.get("rowLength", [10])[0]),
            "currentSize": len(result), "totalItems": len(result),
            "totalPages": 1, "dataList": result,
        }))

    def _get_task_detail(self, params):
        task_code = params.get("taskCode", [""])[0]
        task = tasks_db.get(task_code)
        if task:
            self._send_json(success_response(task))
        else:
            self._send_json({"code": 404, "msg": "任务不存在"}, 404)

    def _select_task_status(self, params):
        self._send_json(success_response(1))  # 1=待办

    def _update_status(self, body):
        with lock:
            task_code = body.get("taskCode", "")
            car_inner_no = body.get("carInnerNo", "")
            node_index = body.get("taskNodeIndex", "")
            vehicle = DEVICE_VEHICLE_MAP.get(car_inner_no, car_inner_no)
            task = tasks_db.get(task_code)
            if task:
                # 更新节点状态
                task["taskStatus"] = 2  # 作业中
                task["taskStatusName"] = "作业中"
            log_entry = {
                "id": uuid.uuid4().hex, "taskCode": task_code,
                "vehicle": vehicle, "nodeIndex": node_index,
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            status_logs.append(log_entry)
            print(f"[状态更新] 车辆{vehicle} 任务{task_code} 节点{node_index}")
        self._send_json(success_response({"id": log_entry["id"]}))

    def _add_cargo_damaged(self, body):
        with lock:
            task_code = body.get("taskCode", "")
            desc = body.get("taskCargoStr", "")[:100]
            exc = {
                "id": uuid.uuid4().hex, "taskCode": task_code,
                "description": desc, "status": "open",
                "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            exceptions.append(exc)
            print(f"[破损箱] 任务{task_code} | {desc}")
        self._send_json(success_response({"id": exc["id"]}))

    def _upload_document(self, body):
        with lock:
            log = {
                "id": uuid.uuid4().hex,
                "event_type": "document_upload",
                "taskCode": body.get("taskCode", ""),
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            event_logs.append(log)
        self._send_json(success_response({"id": log["id"]}))

    def _create_exception(self, body):
        with lock:
            exc = {
                "id": uuid.uuid4().hex,
                "exception_type": body.get("exception_type", ""),
                "description": body.get("description", ""),
                "status": "open",
                "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            exceptions.append(exc)
        self._send_json(success_response({"id": exc["id"]}))

    def _write_log(self, body):
        with lock:
            log = {
                "id": uuid.uuid4().hex,
                "event_type": body.get("event_type", ""),
                "time": time.strftime("%Y-%m-%d %H:%M:%S"),
            }
            event_logs.append(log)
        self._send_json(success_response({"id": log["id"]}))

    def _debug(self):
        self._send_json({
            "device_vehicle_map": DEVICE_VEHICLE_MAP,
            "tasks": list(tasks_db.values()),
            "vehicle_tasks": vehicle_tasks,
            "status_logs": status_logs,
            "exceptions": exceptions,
            "event_logs": event_logs,
        })


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()
    server = HTTPServer(("0.0.0.0", args.port), Handler)
    print(f"押运业务 Mock 已启动: http://0.0.0.0:{args.port}")
    print(f"设备绑定: {DEVICE_VEHICLE_MAP}")
    print(f"初始任务: {len(INITIAL_TASKS)} 条")
    print(f"GET  /apis/task/GetAppTaskList?innerNo=574")
    print(f"POST /apis/task/UpdateTaskStatus")
    print(f"POST /apis/task/AddCargoDamaged")
    print(f"调试: GET http://127.0.0.1:{args.port}/api/escort/debug")
    print("-" * 60)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n业务 Mock 已关闭")
        server.shutdown()
