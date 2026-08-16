"""指挥中心工具 — 与司机端 escort_agent 完全隔离

工具前缀：command_*
设备标识：通过 config.yaml 中的 command_center.device_id 配置
"""

import json
import logging
import time
import requests
from datetime import datetime
from typing import Any, Dict, Optional, TYPE_CHECKING

from config.logger import setup_logging
from plugins_func.register import Action, ActionResponse, ToolType, register_function
from core.call_session import get_call_session_manager

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

TAG = __name__
logger = setup_logging()

# 指令确认暂存 {session_id: {plate_number, command, mode, timestamp}}
_PENDING_COMMANDS: Dict[str, Dict[str, Any]] = {}


# ---------------------------------------------------------------------------
# 设备判断
# ---------------------------------------------------------------------------

def _is_command_device(conn: "ConnectionHandler") -> bool:
    """判断是否为指挥端设备（通过配置文件中的 device_id 判断）"""
    device_id = conn.headers.get("device-id", "") if hasattr(conn, "headers") else ""
    if not device_id:
        return False
    # 从配置中获取指挥端设备ID
    plugins = conn.config.get("plugins", {})
    command_config = plugins.get("command_center", {})
    command_device_id = command_config.get("device_id", "")
    return device_id == command_device_id


def _command_device_required(func):
    """装饰器：非指挥端设备拒绝调用"""
    def wrapper(conn: "ConnectionHandler", **kwargs):
        if not _is_command_device(conn):
            return ActionResponse(Action.RESPONSE, response="此功能仅限指挥中心使用。")
        return func(conn, **kwargs)
    wrapper.__name__ = func.__name__
    wrapper.__doc__ = func.__doc__
    return wrapper


# ---------------------------------------------------------------------------
# 业务 API 配置
# ---------------------------------------------------------------------------

def _business_config(conn: "ConnectionHandler") -> dict:
    """获取业务系统配置"""
    plugins = conn.config.get("plugins", {})
    command_config = plugins.get("command_center", {})
    return command_config.get("business_api", {})


def _request_api(method: str, base_url: str, path: str, config: dict,
                 json_body: dict = None, params: dict = None) -> dict:
    """调用业务系统 API"""
    url = f"{base_url.rstrip('/')}{path}"
    headers = {"Content-Type": "application/json"}
    token = config.get("api_token", "")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    timeout = config.get("timeout", 10)

    try:
        if method == "GET":
            resp = requests.get(url, headers=headers, params=params, timeout=timeout)
        else:
            resp = requests.post(url, headers=headers, json=json_body, timeout=timeout)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        logger.bind(tag=TAG).error(f"业务 API 调用失败: {url} -> {e}")
        return {"code": -1, "msg": str(e), "data": None}


def _api_success(result: dict) -> bool:
    """判断 API 返回是否成功"""
    code = result.get("code", result.get("status", ""))
    return code in (0, 200, "0", "200", "success")


# ---------------------------------------------------------------------------
# 企微 Webhook
# ---------------------------------------------------------------------------

def _get_wecom_webhook(conn: "ConnectionHandler") -> str:
    """获取企微 Webhook 地址"""
    plugins = conn.config.get("plugins", {})
    notification = plugins.get("notification", {})
    # 优先从 command_center 配置读取
    command_config = plugins.get("command_center", {})
    return command_config.get("wecom_webhook") or notification.get("webhook_url", "")


def _send_wecom_message(webhook_url: str, content: str) -> bool:
    """发送企微消息"""
    if not webhook_url:
        logger.bind(tag=TAG).warning("企微 Webhook 未配置")
        return False

    msg = {
        "msgtype": "markdown",
        "markdown": {"content": content},
    }
    try:
        resp = requests.post(webhook_url, json=msg, timeout=10)
        result = resp.json()
        if result.get("errcode") == 0:
            logger.bind(tag=TAG).info("企微消息发送成功")
            return True
        logger.bind(tag=TAG).error(f"企微发送失败: {result}")
        return False
    except Exception as e:
        logger.bind(tag=TAG).error(f"企微发送异常: {e}")
        return False


def _get_device_info_by_plate(conn: "ConnectionHandler", plate_number: str) -> dict:
    """根据车牌号获取设备信息（支持新旧两种配置格式）"""
    plugins = conn.config.get("plugins", {})
    command_config = plugins.get("command_center", {})
    device_mapping = command_config.get("device_mapping", {})
    mapping_entry = device_mapping.get(plate_number, "")

    # 兼容旧格式：直接是 device_id 字符串
    if isinstance(mapping_entry, str):
        return {"device_id": mapping_entry, "wecom_userid": ""}
    # 新格式：包含 device_id 和 wecom_userid 的字典
    if isinstance(mapping_entry, dict):
        # 确保返回的字典包含所有必要的键
        return {
            "device_id": mapping_entry.get("device_id", ""),
            "wecom_userid": mapping_entry.get("wecom_userid", "") or ""  # 确保不是 None
        }
    return {"device_id": "", "wecom_userid": ""}


def _get_device_id_by_plate(conn: "ConnectionHandler", plate_number: str) -> str:
    """根据车牌号获取设备ID（向后兼容）"""
    return _get_device_info_by_plate(conn, plate_number).get("device_id", "")


def _get_wecom_userid_by_plate(conn: "ConnectionHandler", plate_number: str) -> str:
    """根据车牌号获取司机企微用户ID"""
    return _get_device_info_by_plate(conn, plate_number).get("wecom_userid", "")


def _send_wecom_to_user(conn: "ConnectionHandler", userid: str, content: str) -> bool:
    """发送企微消息给指定用户（通过企微应用API）"""
    if not userid:
        logger.bind(tag=TAG).warning("企微用户ID为空")
        return False

    plugins = conn.config.get("plugins", {})
    notification = plugins.get("notification", {})
    wecom_config = notification.get("wecom", {})

    corpid = wecom_config.get("corpid", "")
    corpsecret = wecom_config.get("corpsecret", "")
    agentid = wecom_config.get("agentid", "")

    if not corpid or not corpsecret or not agentid:
        logger.bind(tag=TAG).warning("企微应用配置不完整，无法发送个人消息")
        return False

    # 获取 access_token
    token_url = f"https://qyapi.weixin.qq.com/cgi-bin/gettoken?corpid={corpid}&corpsecret={corpsecret}"
    try:
        token_resp = requests.get(token_url, timeout=10)
        token = token_resp.json().get("access_token", "")
        if not token:
            logger.bind(tag=TAG).error(f"获取企微access_token失败: {token_resp.json()}")
            return False
    except Exception as e:
        logger.bind(tag=TAG).error(f"获取企微access_token异常: {e}")
        return False

    # 发送消息
    url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={token}"
    msg = {
        "touser": userid,
        "msgtype": "markdown",
        "agentid": int(agentid),
        "markdown": {"content": content},
    }
    try:
        resp = requests.post(url, json=msg, timeout=10)
        result = resp.json()
        if result.get("errcode") == 0:
            logger.bind(tag=TAG).info(f"企微个人消息发送成功: {userid}")
            return True
        logger.bind(tag=TAG).error(f"企微个人消息发送失败: {result}")
        return False
    except Exception as e:
        logger.bind(tag=TAG).error(f"企微个人消息发送异常: {e}")
        return False


def _send_to_robot(conn: "ConnectionHandler", device_id: str, text: str) -> bool:
    """向车载机器人发送语音指令（直接操作目标设备连接，不走HTTP）"""
    if not device_id:
        logger.bind(tag=TAG).warning("设备ID为空，无法发送机器人指令")
        return False

    import asyncio
    import uuid as uuid_mod

    # 直接获取目标设备的连接
    server = getattr(conn, "server", None)
    if server is None:
        logger.bind(tag=TAG).error("无法获取 WebSocket 服务器引用")
        return False

    # 从 active_connections 获取目标设备连接
    target_conn = server.active_connections.get(device_id)
    if target_conn is None:
        logger.bind(tag=TAG).warning(f"设备 {device_id} 不在线")
        return False

    if target_conn.tts is None:
        logger.bind(tag=TAG).warning(f"设备 {device_id} TTS 未就绪")
        return False

    # 复用 sentence_id
    sentence_id = target_conn.sentence_id or uuid_mod.uuid4().hex
    target_conn.sentence_id = sentence_id
    target_conn.client_abort = False

    logger.bind(tag=TAG).info(f"机器人指令: device={device_id}, text={text[:50]}")

    # 创建异步任务，在后台执行，不阻塞当前工具
    async def _do_robot_speak():
        try:
            # 发送 JSON 消息让设备显示文字
            agent_msg = json.dumps({
                "type": "agent_speak",
                "text": text,
                "sentence_id": sentence_id,
            })
            await target_conn.websocket.send(agent_msg)
            logger.bind(tag=TAG).info(f"WebSocket 消息已发送到设备 {device_id}")

            # 触发 TTS 播报
            from core.providers.tts.dto.dto import ContentType, SentenceType, TTSMessageDTO

            target_conn.tts.store_tts_text(sentence_id, text)
            target_conn.tts.tts_text_queue.put(
                TTSMessageDTO(
                    sentence_id=sentence_id,
                    sentence_type=SentenceType.FIRST,
                    content_type=ContentType.ACTION,
                )
            )
            target_conn.tts.tts_one_sentence(
                target_conn,
                ContentType.TEXT,
                content_detail=text,
                sentence_id=sentence_id,
            )
            target_conn.tts.tts_text_queue.put(
                TTSMessageDTO(
                    sentence_id=sentence_id,
                    sentence_type=SentenceType.LAST,
                    content_type=ContentType.ACTION,
                )
            )
            logger.bind(tag=TAG).info(f"机器人指令执行成功: device={device_id}")
        except Exception as e:
            logger.bind(tag=TAG).error(f"机器人指令后台执行失败: {type(e).__name__}: {e}")

    # 获取事件循环并调度异步任务
    loop = conn.loop if hasattr(conn, "loop") and conn.loop else asyncio.get_event_loop()
    asyncio.run_coroutine_threadsafe(_do_robot_speak(), loop)

    logger.bind(tag=TAG).info(f"机器人指令已调度到后台执行: device={device_id}")
    return True


# ---------------------------------------------------------------------------
# 统计 API 路由配置
# ---------------------------------------------------------------------------

# stat_type → (HTTP方法, API路径, groupType或None)
_STAT_API_CONFIG = {
    # === 数字统计（POST TaskStatisticsCount）===
    "今日概览":   ("POST", "/apis/statistics/TaskStatisticsCount", None),
    "作业车辆数": ("POST", "/apis/statistics/TaskStatisticsCount", None),
    "空闲车辆数": ("POST", "/apis/statistics/TaskStatisticsCount", None),
    "待接车辆数": ("POST", "/apis/statistics/TaskStatisticsCount", None),
    "异常车辆数": ("POST", "/apis/statistics/TaskStatisticsCount", None),
    "作业任务数": ("POST", "/apis/statistics/TaskStatisticsCount", None),
    "已完成任务数": ("POST", "/apis/statistics/TaskStatisticsCount", None),
    "待办任务数": ("POST", "/apis/statistics/TaskStatisticsCount", None),
    "取消任务数": ("POST", "/apis/statistics/TaskStatisticsCount", None),
    "箱量统计":   ("POST", "/apis/statistics/TaskStatisticsCount", None),
    # === 分组排名（POST TaskStatisticsByExample）===
    "司机排名":     ("POST", "/apis/statistics/TaskStatisticsByExample", "driverJobNumber"),
    "车辆排名":     ("POST", "/apis/statistics/TaskStatisticsByExample", "carInnerNo"),
    "业务类型分布": ("POST", "/apis/statistics/TaskStatisticsByExample", "businessType"),
    "箱型分布":     ("POST", "/apis/statistics/TaskStatisticsByExample", "boxPiles"),
    # === 空放统计（POST EmptyTask）===
    "空放率":       ("POST", "/apis/emptyTask/EmptyTaskStatisticsCount", None),
    "空放车辆排名": ("POST", "/apis/emptyTask/EmptyTaskStatisticsCar", None),
    "空放人员排名": ("POST", "/apis/emptyTask/EmptyTaskStatisticsPerson", None),
    # === 查询（GET）===
    "港区耗时": ("GET", "/apis/statistics/PortStatistics", None),
    "签到统计": ("GET", "/apis/statistics/SignStatisticsCount", None),
}

# 使用 TaskStatisticsCount 的 stat_type 集合
_STAT_COUNT_TYPES = {
    "今日概览", "作业车辆数", "空闲车辆数", "待接车辆数", "异常车辆数",
    "作业任务数", "已完成任务数", "待办任务数", "取消任务数", "箱量统计",
}


def _fmt_stat_response(stat_type: str, data: dict, time_label: str) -> str:
    """将 API 返回数据格式化为语音友好的回复"""
    if not data:
        return f"查询{stat_type}暂无数据。"

    # ── 数字统计类 ──
    if stat_type in _STAT_COUNT_TYPES:
        w_car = data.get("workingCarCount", 0) or 0
        w_car_wait = data.get("waitingCarCount", 0) or 0
        f_car = data.get("freeCarCount", 0) or 0
        e_car = data.get("errorCarCount", 0) or 0
        w_task = data.get("workingTaskCount", 0) or 0
        c_task = data.get("completeTaskCount", 0) or 0
        w_task_wait = data.get("waitingTaskCount", 0) or 0
        l_task = data.get("lapseTaskCount", 0) or 0
        s_box = data.get("sumBoxCount", 0) or 0
        c_box = data.get("completeBoxCount", 0) or 0
        w_box = data.get("waitBoxCount", 0) or 0
        e_box = data.get("errorBoxCount", 0) or 0
        box_list = data.get("boxCountList") or []

        box_detail = ""
        if box_list:
            parts = [f"{b.get('boxSize', '?')}尺{b.get('count', 0)}箱" for b in box_list]
            box_detail = "（" + "、".join(parts) + "）"

        fmt_map = {
            "今日概览": (
                f"{time_label}运行概况："
                f"作业中车辆{w_car}辆、空闲{f_car}辆、待接{w_car_wait}辆、异常{e_car}辆；"
                f"作业中任务{w_task}个、已完成{c_task}个、待办{w_task_wait}个、取消{l_task}个；"
                f"总箱量{s_box}箱、已完成{c_box}箱、待完成{w_box}箱{box_detail}。"
            ),
            "作业车辆数": f"{time_label}作业车辆 {w_car} 辆。",
            "空闲车辆数": f"{time_label}空闲车辆 {f_car} 辆。",
            "待接车辆数": f"{time_label}待接车辆 {w_car_wait} 辆。",
            "异常车辆数": f"{time_label}异常车辆 {e_car} 辆。",
            "作业任务数": f"{time_label}作业中任务 {w_task} 个。",
            "已完成任务数": f"{time_label}已完成任务 {c_task} 个。",
            "待办任务数": f"{time_label}待办任务 {w_task_wait} 个。",
            "取消任务数": f"{time_label}取消任务 {l_task} 个。",
            "箱量统计": (
                f"{time_label}总箱量 {s_box} 箱，已完成 {c_box} 箱，"
                f"待完成 {w_box} 箱{box_detail}。"
            ),
        }
        return fmt_map.get(stat_type, json.dumps(data, ensure_ascii=False))

    # ── 分组排名类 ──
    if stat_type in ("司机排名", "车辆排名", "业务类型分布", "箱型分布"):
        data_list = data.get("dataList") or data.get("records") or []
        total = data.get("totalItems", len(data_list))

        if not data_list:
            return f"{time_label}{stat_type}暂无数据。"

        top_n = data_list[:5]
        label_map = {
            "司机排名": "司机",
            "车辆排名": "车辆",
            "业务类型分布": "业务类型",
            "箱型分布": "箱型",
        }
        item_label = label_map.get(stat_type, "")

        parts = []
        for i, item in enumerate(top_n, 1):
            name = item.get("showName", item.get("carInnerNo", item.get("driverName", "未知")))
            boxes = item.get("sumBoxCount", 0) or 0
            parts.append(f"{i}.{name} {boxes}箱")
            # 附加空放率（空放排名类有该字段）
            rate = item.get("emptyTaskRateShow") or item.get("emptyKilometersRate") or ""
            if rate:
                parts[-1] += f" 空放率{rate}"

        ranking = "、".join(parts)
        return f"{time_label}{stat_type}前5（共{total}）：{ranking}。"

    # ── 空放数字汇总 ──
    if stat_type == "空放率":
        e_num = data.get("emptyTaskNumber", 0) or 0
        t_num = data.get("taskNumber", 0) or 0
        e_km = data.get("emptyKilometers", 0) or 0
        e_rate = data.get("emptyTaskRateShow") or f"{round((data.get('emptyTaskRate', 0) or 0) * 100, 1)}%"
        return (
            f"{time_label}空放率 {e_rate}，"
            f"空放任务 {e_num} 个，总任务 {t_num} 个，"
            f"空放公里 {e_km:.0f} 公里。"
        )

    # ── 空放排名（车辆/人员）──
    if stat_type in ("空放车辆排名", "空放人员排名"):
        data_list = data.get("dataList") or data.get("records") or []
        total = data.get("totalItems", len(data_list))

        if not data_list:
            return f"{time_label}{stat_type}暂无数据。"

        top_n = data_list[:5]
        parts = []
        for i, item in enumerate(top_n, 1):
            if stat_type == "空放车辆排名":
                name = item.get("carInnerNo", "未知")
            else:
                name = item.get("driverName", "未知")
            e_km = item.get("emptyKilometers", 0) or 0
            rate = item.get("emptyTaskRateShow") or ""
            parts.append(f"{i}.{name} {e_km:.0f}公里" + (f"({rate})" if rate else ""))

        ranking = "、".join(parts)
        return f"{time_label}{stat_type}前5（共{total}）：{ranking}。"

    # ── 港区耗时 ──
    if stat_type == "港区耗时":
        records = data.get("records") or data.get("dataList") or []
        if not records:
            return f"{time_label}港区耗时暂无数据。"

        parts = []
        for r in records[:5]:
            gate = r.get("destinationGateName", "未知")
            avg_t = r.get("avgTime", 0) or 0
            max_t = r.get("maxTime", 0) or 0
            parts.append(f"{gate} 平均{avg_t:.0f}分钟、最长{max_t:.0f}分钟")

        detail = "；".join(parts)
        return f"{time_label}港区耗时：{detail}。"

    # ── 签到统计 ──
    if stat_type == "签到统计":
        if isinstance(data, list):
            total_sum = sum((d.get("sumCount", 0) or 0) for d in data)
            total_yes = sum((d.get("yesCount", 0) or 0) for d in data)
            total_no = sum((d.get("noCount", 0) or 0) for d in data)
        else:
            total_sum = data.get("sumCount", 0) or 0
            total_yes = data.get("yesCount", 0) or 0
            total_no = data.get("noCount", 0) or 0

        return (
            f"{time_label}签到统计："
            f"总人数 {total_sum} 人，已签到 {total_yes} 人，未签到 {total_no} 人。"
        )

    # ── 兜底 ──
    return f"{stat_type}结果：{json.dumps(data, ensure_ascii=False)}"


def _default_time_range(start_time: str, end_time: str):
    """补全默认时间范围：start_time 默认当月1号，end_time 默认当前"""
    now = datetime.now()
    if not start_time:
        start_time = now.strftime("%Y-%m-01 00:00:00")
    if not end_time:
        end_time = now.strftime("%Y-%m-%d 23:59:59")
    return start_time, end_time


def _time_label(start_time: str, end_time: str) -> str:
    """生成简短的时间范围标签，如'本月'、'今日'"""
    now = datetime.now()
    month_start = now.strftime("%Y-%m-01 00:00:00")
    today_start = now.strftime("%Y-%m-%d 00:00:00")
    today_end = now.strftime("%Y-%m-%d 23:59:59")

    if start_time == today_start and end_time == today_end:
        return "今日"
    if start_time == month_start:
        return "本月"
    return ""


# ---------------------------------------------------------------------------
# 工具 1：查询统计数据
# ---------------------------------------------------------------------------

command_query_stats_desc = {
    "type": "function",
    "function": {
        "name": "command_query_stats",
        "description": (
            "指挥中心工具：查询运输业务统计数据。支持数字汇总、排名、空放、港区、签到等多维度。\n"
            "时间范围默认当月，可通过 start_time/end_time 指定。\n"
            "stat_type 选哪个：\n"
            "- 整体情况/概览 → 今日概览\n"
            "- 车辆数 → 作业车辆数/空闲车辆数/待接车辆数/异常车辆数\n"
            "- 任务数 → 作业任务数/已完成任务数/待办任务数/取消任务数\n"
            "- 箱量 → 箱量统计\n"
            "- 排名 → 司机排名/车辆排名/业务类型分布/箱型分布\n"
            "- 空放 → 空放率/空放车辆排名/空放人员排名\n"
            "- 港区效率 → 港区耗时\n"
            "- 签到/出勤 → 签到统计"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "stat_type": {
                    "type": "string",
                    "enum": [
                        "今日概览", "作业车辆数", "空闲车辆数", "待接车辆数", "异常车辆数",
                        "作业任务数", "已完成任务数", "待办任务数", "取消任务数",
                        "箱量统计",
                        "司机排名", "车辆排名", "业务类型分布", "箱型分布",
                        "空放率", "空放车辆排名", "空放人员排名",
                        "港区耗时", "签到统计",
                    ],
                    "description": "统计类型",
                },
                "start_time": {
                    "type": "string",
                    "description": "开始时间，格式 yyyy-MM-dd HH:mm:ss，不传则默认当月1号",
                },
                "end_time": {
                    "type": "string",
                    "description": "结束时间，格式 yyyy-MM-dd HH:mm:ss，不传则默认当前时间",
                },
                "page_num": {
                    "type": "integer",
                    "description": "页码（默认1），仅排名类有效",
                },
            },
            "required": ["stat_type"],
        },
    },
}


@_command_device_required
@register_function("command_query_stats", command_query_stats_desc, ToolType.SYSTEM_CTL)
def command_query_stats(conn: "ConnectionHandler", stat_type: str = "",
                        start_time: str = "", end_time: str = "",
                        page_num: int = 1):
    """查询运输统计数据（对接新统计 API）"""
    logger.bind(tag=TAG).info(
        f"command_query_stats 被调用: stat_type={stat_type}, "
        f"start_time={start_time}, end_time={end_time}, page_num={page_num}"
    )
    config = _business_config(conn)
    base_url = config.get("base_url", "")

    # 参数校验
    api_cfg = _STAT_API_CONFIG.get(stat_type)
    if not api_cfg:
        return ActionResponse(Action.RESPONSE,
                              response=f"不支持的统计类型：{stat_type}，请换个查询方式试试。")

    method, path, group_type = api_cfg

    # 时间默认值
    start_time, end_time = _default_time_range(start_time, end_time)
    label = _time_label(start_time, end_time)

    # ── 构造请求 ──
    if method == "POST":
        body = {
            "beginTime": start_time,
            "completeTime": end_time,
        }
        # 排名类加 groupType + 分页
        if group_type:
            body["groupType"] = group_type
            body["pageNum"] = page_num or 1
            body["rowLength"] = 10
        else:
            # 数字统计也要分页参数（服务端可能需要）
            body["pageNum"] = 1
            body["rowLength"] = 1

        result = _request_api("POST", base_url, path, config, json_body=body)
    else:
        # GET 接口
        params = {
            "startTime": start_time,
            "endTime": end_time,
        }
        if stat_type == "港区耗时":
            params["pageNum"] = page_num or 1
            params["rowLength"] = 10
        result = _request_api("GET", base_url, path, config, params=params)

    if not _api_success(result):
        return ActionResponse(Action.RESPONSE,
                              response=f"查询{stat_type}失败，请稍后重试。")

    data = result.get("data", {})
    response = _fmt_stat_response(stat_type, data, label)

    return ActionResponse(Action.RESPONSE, result=result, response=response)


# ---------------------------------------------------------------------------
# 工具 2：向驾驶员下发消息（机器人语音播报，两步确认）
# ---------------------------------------------------------------------------

command_send_driver_command_desc = {
    "type": "function",
    "function": {
        "name": "command_send_driver_command",
        "description": (
            "指挥中心工具：向指定车辆的驾驶员下发消息（第一步，需二次确认）。"
            "消息通过车载机器人语音播报给驾驶员。"
            "command 参数就是驾驶员会听到的完整内容，需用口语化、适合语音播报的语言。"
            "示例：'您下午的运输任务已取消，收到请回复'。"
            "调用后需要用户确认，确认后 LLM 再调用 command_confirm_pending_command 执行播报。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "plate_number": {
                    "type": "string",
                    "description": "车号，例如'574'",
                },
                "command": {
                    "type": "string",
                    "description": (
                        "驾驶员将听到的完整语音内容。用口语化的中文，"
                        "简洁明了，适合语音播报，结尾可加'收到请回复'。"
                    ),
                },
            },
            "required": ["plate_number", "command"],
        },
    },
}


@_command_device_required
@register_function("command_send_driver_command", command_send_driver_command_desc, ToolType.SYSTEM_CTL)
def command_send_driver_command(conn: "ConnectionHandler",
                                 plate_number: str = "",
                                 command: str = ""):
    """向驾驶员下发消息（第一步：暂存，等待确认）"""
    logger.bind(tag=TAG).info(
        f"command_send_driver_command 被调用: plate_number={plate_number}, "
        f"command={command[:50]}"
    )
    if not plate_number or not command:
        return ActionResponse(Action.RESPONSE, response="请提供车号和消息内容。")

    session_id = conn.session_id if hasattr(conn, "session_id") else "default"

    _PENDING_COMMANDS[session_id] = {
        "plate_number": plate_number,
        "command": command,
        "mode": "robot",
        "timestamp": time.time(),
    }

    response = f"确认向车辆 {plate_number} 下发消息「{command}」吗？"
    return ActionResponse(Action.RESPONSE, response=response)


command_confirm_pending_command_desc = {
    "type": "function",
    "function": {
        "name": "command_confirm_pending_command",
        "description": (
            "指挥中心工具：确认并执行暂存的指令（第二步）。"
            "当用户明确说'确认'/'好的'/'可以'等确认词后调用此工具，"
            "将消息播报到驾驶员的车载机器人上。"
            "如果用户说'取消'/'不要'，传 confirmed=false。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "confirmed": {
                    "type": "boolean",
                    "description": "用户是否确认，true=执行播报，false=取消",
                },
            },
            "required": ["confirmed"],
        },
    },
}


@_command_device_required
@register_function("command_confirm_pending_command", command_confirm_pending_command_desc, ToolType.SYSTEM_CTL)
def command_confirm_pending_command(conn: "ConnectionHandler", confirmed: bool = True):
    """确认并执行暂存的指令（第二步）"""
    logger.bind(tag=TAG).info(
        f"command_confirm_pending_command 被调用: confirmed={confirmed}"
    )
    session_id = conn.session_id if hasattr(conn, "session_id") else "default"

    if session_id not in _PENDING_COMMANDS:
        return ActionResponse(Action.RESPONSE, response="没有待确认的指令。")

    pending = _PENDING_COMMANDS[session_id]

    # 超时检查（5分钟）
    if time.time() - pending.get("timestamp", 0) > 300:
        del _PENDING_COMMANDS[session_id]
        return ActionResponse(Action.RESPONSE, response="指令已超时，请重新下发。")

    if not confirmed:
        del _PENDING_COMMANDS[session_id]
        return ActionResponse(Action.RESPONSE, response="已取消指令下发。")

    plate_number = pending["plate_number"]
    command = pending["command"]
    mode = pending.get("mode", "robot")

    # 构建机器人语音文本（直接使用 LLM 构造的口语化内容，不加前缀）
    robot_text = command

    # 播报到驾驶员车载机器人
    success = False
    try:
        device_id = _get_device_id_by_plate(conn, plate_number)
        if device_id:
            success = _send_to_robot(conn, device_id, robot_text)
        else:
            logger.bind(tag=TAG).warning(f"未找到车号 {plate_number} 对应的设备ID映射")
    except Exception as e:
        logger.bind(tag=TAG).error(f"机器人推送异常: {e}")

    del _PENDING_COMMANDS[session_id]

    if success:
        response = f"已向车辆 {plate_number} 成功下发消息。"
    elif not _get_device_id_by_plate(conn, plate_number):
        response = f"车号 {plate_number} 未配置设备映射，消息发送失败。"
    else:
        response = f"向车辆 {plate_number} 发送消息失败，设备可能不在线。"

    return ActionResponse(Action.RESPONSE, response=response)


# ---------------------------------------------------------------------------
# 工具 3：同步信息到企微
# ---------------------------------------------------------------------------

command_sync_to_wecom_desc = {
    "type": "function",
    "function": {
        "name": "command_sync_to_wecom",
        "description": (
            "指挥中心工具：将信息同步到企微群。"
            "仅当用户明确说'同步到企微'、'发送到企微群'、'通知企微'等关键词时调用，不要自动推断。"
            "例如：'今天天气不好，注意驾驶，同步到企微' 才调用此工具。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "title": {
                    "type": "string",
                    "description": "消息标题",
                },
                "content": {
                    "type": "string",
                    "description": "消息内容",
                },
            },
            "required": ["title", "content"],
        },
    },
}


@_command_device_required
@register_function("command_sync_to_wecom", command_sync_to_wecom_desc, ToolType.SYSTEM_CTL)
def command_sync_to_wecom(conn: "ConnectionHandler",
                           title: str = "",
                           content: str = ""):
    """同步信息到企微"""
    logger.bind(tag=TAG).info(
        f"command_sync_to_wecom 被调用: title={title}, content={content[:50]}"
    )
    if not title or not content:
        return ActionResponse(Action.RESPONSE, response="请提供标题和内容。")

    markdown_content = f"## {title}\n\n{content}"

    webhook_url = _get_wecom_webhook(conn)
    success = _send_wecom_message(webhook_url, markdown_content)

    if success:
        response = f"已将「{title}」同步到企微群。"
    else:
        response = f"信息记录成功，但企微推送失败。"

    return ActionResponse(Action.RESPONSE, response=response)


# ---------------------------------------------------------------------------
# 工具 4：查询任务详情
# ---------------------------------------------------------------------------

command_query_task_detail_desc = {
    "type": "function",
    "function": {
        "name": "command_query_task_detail",
        "description": (
            "指挥中心工具：查询指定任务的详细信息，包括节点状态、箱号、司机等。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "task_code": {
                    "type": "string",
                    "description": "任务编号",
                },
            },
            "required": ["task_code"],
        },
    },
}


@_command_device_required
@register_function("command_query_task_detail", command_query_task_detail_desc, ToolType.SYSTEM_CTL)
def command_query_task_detail(conn: "ConnectionHandler", task_code: str = ""):
    """查询任务详情"""
    logger.bind(tag=TAG).info(f"command_query_task_detail 被调用: task_code={task_code}")
    if not task_code:
        return ActionResponse(Action.RESPONSE, response="请提供任务编号。")

    config = _business_config(conn)
    base_url = config.get("base_url", "")
    path = "/apis/task/GetAppTaskDetail"

    result = _request_api("GET", base_url, path, config, params={"taskCode": task_code})

    if not _api_success(result):
        return ActionResponse(Action.RESPONSE, response=f"任务 {task_code} 查询失败。")

    data = result.get("data", {})

    # 提取关键信息
    task_info = (
        f"任务 {task_code} 详情：\n"
        f"状态：{data.get('taskStatus', '未知')}\n"
        f"司机：{data.get('driverName', '未知')}\n"
        f"车牌：{data.get('carNumber', '未知')}\n"
        f"箱号：{data.get('boxNo', '未知')}"
    )

    return ActionResponse(Action.RESPONSE, result=result, response=task_info)


# ---------------------------------------------------------------------------
# 工具 5：查询装货状态
# ---------------------------------------------------------------------------

command_query_loading_status_desc = {
    "type": "function",
    "function": {
        "name": "command_query_loading_status",
        "description": (
            "指挥中心工具：查询装货/卸货状态和节点信息。"
            "用于确认货物是否装完、缺箱情况等。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "task_code": {
                    "type": "string",
                    "description": "任务编号",
                },
            },
            "required": ["task_code"],
        },
    },
}


@_command_device_required
@register_function("command_query_loading_status", command_query_loading_status_desc, ToolType.SYSTEM_CTL)
def command_query_loading_status(conn: "ConnectionHandler", task_code: str = ""):
    """查询装货状态"""
    logger.bind(tag=TAG).info(
        f"command_query_loading_status 被调用: task_code={task_code}"
    )
    if not task_code:
        return ActionResponse(Action.RESPONSE, response="请提供任务编号。")

    config = _business_config(conn)
    base_url = config.get("base_url", "")
    path = "/apis/task/GetAppTaskNode"

    result = _request_api("GET", base_url, path, config, params={"taskCode": task_code})

    if not _api_success(result):
        return ActionResponse(Action.RESPONSE, response=f"任务 {task_code} 节点查询失败。")

    nodes = result.get("data", [])

    if not nodes:
        return ActionResponse(Action.RESPONSE, response=f"任务 {task_code} 暂无节点信息。")

    # 格式化节点状态
    node_info = []
    for node in nodes:
        name = node.get("taskNodeName", "")
        status = node.get("taskNodeStatus", 0)
        status_text = "已完成" if status else "待执行"
        node_info.append(f"- {name}: {status_text}")

    response = f"任务 {task_code} 装货状态：\n" + "\n".join(node_info)

    return ActionResponse(Action.RESPONSE, result=result, response=response)


# ---------------------------------------------------------------------------
# 工具 6：生成当日日报（指挥端机器人播报）
# ---------------------------------------------------------------------------

command_daily_report_desc = {
    "type": "function",
    "function": {
        "name": "command_daily_report",
        "description": (
            "指挥中心工具：生成当日运输日报并播报到指挥端机器人。"
            "当用户说'查看日报''今日日报''当日日报''今天的日报'等关键词时调用。"
            "日报包含：可用车辆数、当前运单辆数、待命司机数/总司机数、单车日均任务量、"
            "司机日均工作时长、运力缺口天数。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "date": {
                    "type": "string",
                    "description": "日期，格式 yyyy-MM-dd，不传默认今天",
                },
            },
            "required": [],
        },
    },
}


@_command_device_required
@register_function("command_daily_report", command_daily_report_desc, ToolType.SYSTEM_CTL)
def command_daily_report(conn: "ConnectionHandler", date: str = ""):
    """生成当日运输日报"""
    logger.bind(tag=TAG).info(f"command_daily_report 被调用: date={date}")

    from datetime import datetime as dt
    if not date:
        date = dt.now().strftime("%Y-%m-%d")

    start = f"{date} 00:00:00"
    end = f"{date} 23:59:59"

    config = _business_config(conn)
    base_url = config.get("base_url", "")

    # 调用 TaskStatisticsCount
    count_result = _request_api(
        "POST", base_url, "/apis/statistics/TaskStatisticsCount", config,
        json_body={"beginTime": start, "completeTime": end, "pageNum": 1, "rowLength": 1}
    )
    # 调用 SignStatisticsCount
    sign_result = _request_api(
        "GET", base_url, "/apis/statistics/SignStatisticsCount", config,
        params={"startTime": start, "endTime": end}
    )

    api_ok = _api_success(count_result) or _api_success(sign_result)

    # 提取数据
    count_data = count_result.get("data", {}) if _api_success(count_result) else {}
    sign_data = sign_result.get("data", []) if _api_success(sign_result) else []

    working_cars = count_data.get("workingCarCount", 0) or 0
    working_tasks = count_data.get("workingTaskCount", 0) or 0
    complete_tasks = count_data.get("completeTaskCount", 0) or 0

    total_drivers = 0
    standby_drivers = 0
    if isinstance(sign_data, list):
        total_drivers = sum((d.get("sumCount", 0) or 0) for d in sign_data)
        standby_drivers = sum((d.get("yesCount", 0) or 0) for d in sign_data)

    avg_tasks = f"{complete_tasks / working_cars:.1f}" if working_cars else "—"

    if not api_ok and not working_cars and not total_drivers:
        return ActionResponse(Action.RESPONSE,
            response="日报生成失败，业务系统暂不可用，请稍后重试。")

    report = (
        f"{date} 运输日报："
        f"可用车辆 {working_cars} 辆，"
        f"当前运单 {working_tasks} 辆，"
        f"待命司机 {standby_drivers} 人、总司机 {total_drivers} 人，"
        f"单车日均任务量 {avg_tasks} 单每车，"
        f"司机日均工作时长暂无数据，运力缺口天数暂无数据。"
    )

    return ActionResponse(Action.RESPONSE, response=report)


# ---------------------------------------------------------------------------
# 工具 7：呼叫司机（建立双向语音对话）
# ---------------------------------------------------------------------------

command_call_driver_desc = {
    "type": "function",
    "function": {
        "name": "command_call_driver",
        "description": (
            "指挥中心工具：呼叫指定车辆的驾驶员，建立双向语音对话。"
            "用于询问、确认等需要司机回复的场景。"
            "当用户说'问574车...''呼叫574车''让574车回复...''574车在不在'等关键词时调用。"
            "注意：如果用户只是通知/下发指令（不含询问），使用 command_send_driver_command。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "plate_number": {
                    "type": "string",
                    "description": "车号，例如'574'",
                },
                "message": {
                    "type": "string",
                    "description": (
                        "呼叫内容，口语化，如'你到哪了''装完了吗''收到请回复'。"
                    ),
                },
            },
            "required": ["plate_number", "message"],
        },
    },
}


@_command_device_required
@register_function("command_call_driver", command_call_driver_desc, ToolType.SYSTEM_CTL)
def command_call_driver(conn: "ConnectionHandler",
                         plate_number: str = "",
                         message: str = ""):
    """呼叫司机建立双向对话"""
    logger.bind(tag=TAG).info(
        f"command_call_driver 被调用: plate_number={plate_number}, message={message[:50]}"
    )
    if not plate_number or not message:
        return ActionResponse(Action.RESPONSE, response="请提供车号和呼叫内容。")

    driver_device_id = _get_device_id_by_plate(conn, plate_number)
    if not driver_device_id:
        return ActionResponse(Action.RESPONSE,
            response=f"车号 {plate_number} 未配置设备映射，无法呼叫。")

    server = getattr(conn, "server", None)
    if server is None:
        return ActionResponse(Action.RESPONSE, response="无法获取服务器连接。")

    driver_conn = server.active_connections.get(driver_device_id)
    if driver_conn is None:
        return ActionResponse(Action.RESPONSE,
            response=f"车辆 {plate_number} 不在线，无法呼叫。")

    # 获取指挥端 device_id
    command_device_id = conn.headers.get("device-id", "")

    # 创建呼叫会话
    mgr = get_call_session_manager()
    session = mgr.create_call(command_device_id, driver_device_id, plate_number)

    # 向司机端播报呼叫内容
    call_text = f"指挥中心呼叫：{message}"
    success = _send_to_robot(conn, driver_device_id, call_text)

    if success:
        return ActionResponse(Action.RESPONSE,
            response=f"正在呼叫 {plate_number} 车。司机回复后会自动播报。说'挂断'结束通话。")
    else:
        mgr.end_call(session.call_id)
        return ActionResponse(Action.RESPONSE,
            response=f"呼叫 {plate_number} 车失败，设备可能不在线。")


# ---------------------------------------------------------------------------
# 工具 8：挂断通话
# ---------------------------------------------------------------------------

command_end_call_desc = {
    "type": "function",
    "function": {
        "name": "command_end_call",
        "description": (
            "指挥中心工具：结束当前与司机的双向语音通话。"
            "当用户说'挂断''结束通话''好的收到'（在通话中确认收到回复后）时调用。"
        ),
        "parameters": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
}


@_command_device_required
@register_function("command_end_call", command_end_call_desc, ToolType.SYSTEM_CTL)
def command_end_call(conn: "ConnectionHandler"):
    """结束当前通话"""
    logger.bind(tag=TAG).info("command_end_call 被调用")

    command_device_id = conn.headers.get("device-id", "")
    mgr = get_call_session_manager()
    session = mgr.get_call_by_command(command_device_id)

    if not session:
        return ActionResponse(Action.RESPONSE, response="当前没有进行中的通话。")

    plate = session.plate_number
    mgr.end_call(session.call_id)

    # 通知司机端通话结束
    driver_device_id = session.driver_device_id
    if driver_device_id:
        _send_to_robot(conn, driver_device_id, "通话已结束。")

    return ActionResponse(Action.RESPONSE, response=f"与 {plate} 车的通话已结束。")


# ---------------------------------------------------------------------------
# 工具 9：司机回复（系统内部调用，司机端语音输入在通话中自动路由到此）
# ---------------------------------------------------------------------------

command_call_reply_desc = {
    "type": "function",
    "function": {
        "name": "command_call_reply",
        "description": (
            "系统内部工具：当司机端设备在通话中回复时，自动将回复语音转发到指挥端播报。"
            "不应由LLM主动调用，由系统在通话拦截时自动触发。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "reply_text": {
                    "type": "string",
                    "description": "司机的回复内容（ASR识别文本）",
                },
            },
            "required": ["reply_text"],
        },
    },
}


async def route_driver_reply_to_command(conn: "ConnectionHandler", reply_text: str):
    """系统调用：将司机回复路由到指挥端

    此函数由 connection.py 中的通话拦截逻辑调用，
    不经过 LLM function_call 流程。
    """
    logger.bind(tag=TAG).info(f"route_driver_reply: text={reply_text[:50]}")

    driver_device_id = conn.headers.get("device-id", "") if hasattr(conn, "headers") else ""
    mgr = get_call_session_manager()
    session = mgr.get_call_by_driver(driver_device_id)

    if not session or session.status != "active":
        logger.bind(tag=TAG).warning(f"司机 {driver_device_id} 无活跃通话，忽略回复")
        return False

    mgr.touch(driver_device_id)

    # 找到指挥端的 ConnectionHandler
    server = getattr(conn, "server", None)
    if server is None:
        return False

    command_conn = server.active_connections.get(session.command_device_id)
    if command_conn is None:
        logger.bind(tag=TAG).warning(f"指挥端 {session.command_device_id} 不在线")
        mgr.end_call(session.call_id)
        return False

    # 拼回复文本
    plate = session.plate_number
    reply_msg = f"{plate} 车司机回复：{reply_text}"

    # 向指挥端播报
    _send_to_robot(command_conn, session.command_device_id, reply_msg)

    logger.bind(tag=TAG).info(
        f"司机回复已转发: call={session.call_id}, text={reply_text[:30]}"
    )
    return True
