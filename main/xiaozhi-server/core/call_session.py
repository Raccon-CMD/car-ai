"""
呼叫会话管理器 — 指挥端 ↔ 司机端双向语音对话

维护活跃呼叫表，提供创建/结束/查询/路由功能。
"""
import asyncio
import logging
import time
import uuid
from typing import Dict, Optional, TYPE_CHECKING

from config.logger import setup_logging

if TYPE_CHECKING:
    from core.connection import ConnectionHandler

TAG = __name__
logger = setup_logging()


class CallSession:
    """单次呼叫会话"""

    __slots__ = (
        "call_id", "command_device_id", "driver_device_id",
        "plate_number", "created_at", "last_active", "status",
    )

    def __init__(self, command_device_id: str, driver_device_id: str,
                 plate_number: str = ""):
        self.call_id = uuid.uuid4().hex[:12]
        self.command_device_id = command_device_id
        self.driver_device_id = driver_device_id
        self.plate_number = plate_number
        self.created_at = time.time()
        self.last_active = time.time()
        self.status = "active"  # active | ended


class CallSessionManager:
    """呼叫会话管理器（模块级单例）"""

    def __init__(self, config: dict = None):
        plugins = (config or {}).get("plugins", {})
        cmd_cfg = plugins.get("command_center", {})
        call_cfg = cmd_cfg.get("call_session", {})

        self._active_calls: Dict[str, CallSession] = {}    # call_id → CallSession
        self._device_in_call: Dict[str, str] = {}           # device_id → call_id
        self._timeout_seconds = call_cfg.get("timeout_seconds", 180)
        self._task: Optional[asyncio.Task] = None
        self._stop_event = asyncio.Event()

    # ------------------------------------------------------------------
    # 会话操作
    # ------------------------------------------------------------------

    def create_call(self, command_device_id: str, driver_device_id: str,
                    plate_number: str = "") -> CallSession:
        if command_device_id in self._device_in_call:
            self.end_call_by_device(command_device_id)
        if driver_device_id in self._device_in_call:
            self.end_call_by_device(driver_device_id)

        session = CallSession(command_device_id, driver_device_id, plate_number)
        self._active_calls[session.call_id] = session
        self._device_in_call[command_device_id] = session.call_id
        self._device_in_call[driver_device_id] = session.call_id

        logger.bind(tag=TAG).info(
            f"呼叫开始: {session.call_id}, "
            f"指挥端={command_device_id}, 司机端={driver_device_id}, 车号={plate_number}"
        )
        return session

    def end_call(self, call_id: str) -> bool:
        session = self._active_calls.pop(call_id, None)
        if not session:
            return False
        session.status = "ended"
        self._device_in_call.pop(session.command_device_id, None)
        self._device_in_call.pop(session.driver_device_id, None)
        logger.bind(tag=TAG).info(f"呼叫结束: {call_id}")
        return True

    def end_call_by_device(self, device_id: str) -> bool:
        call_id = self._device_in_call.get(device_id)
        if call_id:
            return self.end_call(call_id)
        return False

    # ------------------------------------------------------------------
    # 查询
    # ------------------------------------------------------------------

    def get_call_by_device(self, device_id: str) -> Optional[CallSession]:
        call_id = self._device_in_call.get(device_id)
        if call_id:
            return self._active_calls.get(call_id)
        return None

    def get_call_by_driver(self, device_id: str) -> Optional[CallSession]:
        """司机端设备查询当前呼叫"""
        return self.get_call_by_device(device_id)

    def get_call_by_command(self, device_id: str) -> Optional[CallSession]:
        """指挥端设备查询当前呼叫"""
        return self.get_call_by_device(device_id)

    def is_in_call(self, device_id: str) -> bool:
        call_id = self._device_in_call.get(device_id)
        if not call_id:
            return False
        session = self._active_calls.get(call_id)
        return session is not None and session.status == "active"

    def get_active_call_count(self) -> int:
        return len(self._active_calls)

    def touch(self, device_id: str):
        """刷新最后活动时间"""
        call_id = self._device_in_call.get(device_id)
        if call_id and call_id in self._active_calls:
            self._active_calls[call_id].last_active = time.time()

    # ------------------------------------------------------------------
    # 超时清理
    # ------------------------------------------------------------------

    async def start_cleanup(self):
        """启动后台超时清理任务"""
        if self._task is not None:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._cleanup_loop())
        logger.bind(tag=TAG).info(
            f"呼叫会话清理任务启动，超时={self._timeout_seconds}s"
        )

    async def stop_cleanup(self):
        if self._task is None:
            return
        self._stop_event.set()
        if not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None

    async def _cleanup_loop(self):
        try:
            while not self._stop_event.is_set():
                try:
                    await asyncio.wait_for(
                        self._stop_event.wait(), timeout=30
                    )
                    break
                except asyncio.TimeoutError:
                    pass

                now = time.time()
                expired = []
                for call_id, session in self._active_calls.items():
                    if now - session.last_active > self._timeout_seconds:
                        expired.append(call_id)

                for call_id in expired:
                    session = self._active_calls.get(call_id)
                    if session:
                        logger.bind(tag=TAG).info(
                            f"呼叫 {call_id} 超时自动挂断 "
                            f"(车号={session.plate_number})"
                        )
                    self.end_call(call_id)

        except asyncio.CancelledError:
            raise


# 模块级单例
_call_session_manager: Optional[CallSessionManager] = None


def get_call_session_manager(config: dict = None) -> CallSessionManager:
    global _call_session_manager
    if _call_session_manager is None:
        _call_session_manager = CallSessionManager(config)
    return _call_session_manager
