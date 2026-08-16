"""
运输日报定时推送模块

每天固定时间（默认 18:00）自动生成日报并推送到企业微信群。
"""
import asyncio
import json
import logging
import time
from datetime import datetime

import requests

from config.logger import setup_logging

TAG = __name__
logger = setup_logging()


class DailyReportScheduler:
    """日报定时调度器"""

    def __init__(self, config: dict):
        plugins = config.get("plugins", {})
        cmd_cfg = plugins.get("command_center", {})
        report_cfg = cmd_cfg.get("daily_report", {})

        self.enabled = report_cfg.get("enabled", True)
        self.report_time = report_cfg.get("time", "18:00")
        self._task = None
        self._stop_event = asyncio.Event()

        # 业务 API
        self.base_url = cmd_cfg.get("business_api", {}).get("base_url", "")
        self.api_timeout = cmd_cfg.get("business_api", {}).get("timeout", 10)

        # 企微 Webhook
        notif = plugins.get("notification", {})
        self.webhook_url = cmd_cfg.get("wecom_webhook") or notif.get("webhook_url", "")

        # 当天是否已发送
        self._sent_date = None

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------

    async def start(self):
        if not self.enabled:
            logger.bind(tag=TAG).info("日报调度器未启用")
            return
        if self._task is not None:
            logger.bind(tag=TAG).warning("日报调度器已在运行")
            return

        logger.bind(tag=TAG).info(
            f"日报调度器已启动，每天 {self.report_time} 推送日报"
        )
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop())

    async def stop(self):
        if self._task is None:
            return
        logger.bind(tag=TAG).info("停止日报调度器")
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    # ------------------------------------------------------------------
    # 主循环
    # ------------------------------------------------------------------

    async def _loop(self):
        try:
            while not self._stop_event.is_set():
                # 立即检查，之后每30秒检查一次
                now = datetime.now()
                today_str = now.strftime("%Y-%m-%d")
                current_time = now.strftime("%H:%M")

                if current_time == self.report_time and self._sent_date != today_str:
                    logger.bind(tag=TAG).info(f"触发日报推送: {today_str} {current_time}")
                    try:
                        markdown = await self._generate_report(today_str)
                        success = await self._send_report(markdown)
                        if success:
                            self._sent_date = today_str
                            logger.bind(tag=TAG).info("日报推送成功")
                        else:
                            logger.bind(tag=TAG).error("日报推送失败")
                    except Exception as e:
                        logger.bind(tag=TAG).error(f"日报生成或推送异常: {e}")

                # 跨天重置
                if self._sent_date and self._sent_date != today_str:
                    self._sent_date = None

                # 等待30秒再检查
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(), timeout=30
                    )
                    break
                except asyncio.TimeoutError:
                    pass

        except asyncio.CancelledError:
            logger.bind(tag=TAG).info("日报调度循环被取消")
            raise

    # ------------------------------------------------------------------
    # 数据采集
    # ------------------------------------------------------------------

    async def _generate_report(self, today_str: str) -> str:
        """采集各API数据，生成日报 Markdown"""
        loop = asyncio.get_running_loop()

        # 时间范围：今天 00:00:00 ~ 23:59:59
        start = f"{today_str} 00:00:00"
        end = f"{today_str} 23:59:59"

        # 并行调用 API
        count_data, sign_data = await asyncio.gather(
            loop.run_in_executor(None, self._call_task_statistics_count, start, end),
            loop.run_in_executor(None, self._call_sign_statistics_count, start, end),
        )

        # 提取指标
        # 1. 可用车辆数 = 作业中车辆
        working_cars = self._safe_int(count_data, "workingCarCount")

        # 2. 当前运单辆数 = 作业中任务
        working_tasks = self._safe_int(count_data, "workingTaskCount")

        # 3. 待命司机数 / 总司机数
        total_drivers = 0
        standby_drivers = 0
        if isinstance(sign_data, list):
            total_drivers = sum(
                self._safe_int(d, "sumCount") for d in sign_data
            )
            standby_drivers = sum(
                self._safe_int(d, "yesCount") for d in sign_data
            )

        # 4. 单车日均任务量 = 已完成任务 / 作业车辆（当天单日即日均）
        complete_tasks = self._safe_int(count_data, "completeTaskCount")
        avg_tasks_per_car = (
            f"{complete_tasks / working_cars:.1f}" if working_cars else "—"
        )

        # 5. 司机日均工作时长 — 暂无数据源
        # 6. 运力缺口天数 — 暂无数据源

        # 格式化
        return (
            f"## 运输日报（{today_str}）\n\n"
            f"> 可用车辆数：**{working_cars}** 辆\n"
            f"> 当前运单辆数：**{working_tasks}** 辆\n"
            f"> 待命司机数 / 总司机数：**{standby_drivers}** / **{total_drivers}** 人\n"
            f"> 单车日均任务量：**{avg_tasks_per_car}** 单/车\n"
            f"> 司机日均工作时长：暂无数据源\n"
            f"> 运力缺口天数：暂无数据源\n"
        )

    # ------------------------------------------------------------------
    # API 调用
    # ------------------------------------------------------------------

    def _call_task_statistics_count(self, start: str, end: str) -> dict:
        """POST /apis/statistics/TaskStatisticsCount"""
        url = f"{self.base_url.rstrip('/')}/apis/statistics/TaskStatisticsCount"
        body = {
            "beginTime": start,
            "completeTime": end,
            "pageNum": 1,
            "rowLength": 1,
        }
        try:
            resp = requests.post(url, json=body, timeout=self.api_timeout)
            resp.raise_for_status()
            result = resp.json()
            if result.get("code") in (0, 200):
                return result.get("data", {})
            logger.bind(tag=TAG).error(f"TaskStatisticsCount 失败: {result}")
        except Exception as e:
            logger.bind(tag=TAG).error(f"TaskStatisticsCount 异常: {e}")
        return {}

    def _call_sign_statistics_count(self, start: str, end: str):
        """GET /apis/statistics/SignStatisticsCount"""
        url = f"{self.base_url.rstrip('/')}/apis/statistics/SignStatisticsCount"
        params = {"startTime": start, "endTime": end}
        try:
            resp = requests.get(url, params=params, timeout=self.api_timeout)
            resp.raise_for_status()
            result = resp.json()
            if result.get("code") in (0, 200):
                return result.get("data", [])
            logger.bind(tag=TAG).error(f"SignStatisticsCount 失败: {result}")
        except Exception as e:
            logger.bind(tag=TAG).error(f"SignStatisticsCount 异常: {e}")
        return []

    # ------------------------------------------------------------------
    # 企微推送
    # ------------------------------------------------------------------

    async def _send_report(self, markdown: str) -> bool:
        """发送日报到企微群"""
        if not self.webhook_url:
            logger.bind(tag=TAG).warning("企微 Webhook 未配置，跳过推送")
            return False

        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._do_send, markdown)

    def _do_send(self, markdown: str) -> bool:
        msg = {"msgtype": "markdown", "markdown": {"content": markdown}}
        try:
            resp = requests.post(self.webhook_url, json=msg, timeout=10)
            result = resp.json()
            if result.get("errcode") == 0:
                logger.bind(tag=TAG).info("日报已推送到企微群")
                return True
            logger.bind(tag=TAG).error(f"企微推送失败: {result}")
        except Exception as e:
            logger.bind(tag=TAG).error(f"企微推送异常: {e}")
        return False

    # ------------------------------------------------------------------
    # 工具函数
    # ------------------------------------------------------------------

    @staticmethod
    def _safe_int(data: dict, key: str, default: int = 0) -> int:
        val = data.get(key, default)
        return int(val) if val is not None else default
