import asyncio
import time
from contextlib import suppress
from typing import Any, Awaitable, Callable, Dict, Optional

from .broadcast import BroadcastOutbox


SpeakCallable = Callable[[str, str, int, Optional[str]], Awaitable[Dict[str, Any]]]


class BroadcastRetryScheduler:
    def __init__(
        self,
        outbox: BroadcastOutbox,
        speak: SpeakCallable,
        *,
        enabled: bool = False,
        interval_seconds: float = 30,
        limit: int = 20,
        stop_timeout_seconds: float = 5,
    ):
        self.outbox = outbox
        self.speak = speak
        self.enabled = bool(enabled)
        self.interval_seconds = max(0.1, float(interval_seconds or 30))
        self.limit = max(1, min(int(limit or 20), 200))
        self.stop_timeout_seconds = max(0.1, float(stop_timeout_seconds or 5))
        self._task: Optional[asyncio.Task] = None
        self._stop_event: Optional[asyncio.Event] = None
        self.last_run_at: Optional[int] = None
        self.last_result: Optional[Dict[str, Any]] = None
        self.last_error: str = ""
        self.tick_count = 0

    @property
    def running(self) -> bool:
        return bool(self._task and not self._task.done())

    async def start(self) -> None:
        if not self.enabled or self.running:
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._run(), name="broadcast-retry-scheduler")

    async def stop(self) -> None:
        if self._stop_event:
            self._stop_event.set()
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=self.stop_timeout_seconds)
            except asyncio.TimeoutError:
                self._task.cancel()
                with suppress(asyncio.CancelledError):
                    await self._task

    async def tick(self) -> Dict[str, Any]:
        self.last_run_at = int(time.time())
        self.tick_count += 1
        try:
            result = await self.outbox.retry_due(self.speak, self.limit)
        except Exception as exc:
            self.last_error = str(exc)
            self.last_result = {"error": self.last_error}
            return self.last_result
        self.last_error = ""
        self.last_result = result
        return result

    def status(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "running": self.running,
            "interval_seconds": self.interval_seconds,
            "limit": self.limit,
            "stop_timeout_seconds": self.stop_timeout_seconds,
            "last_run_at": self.last_run_at,
            "last_error": self.last_error,
            "last_result": self.last_result,
            "tick_count": self.tick_count,
        }

    async def _run(self) -> None:
        stop_event = self._stop_event
        if not stop_event:
            return
        while not stop_event.is_set():
            await self.tick()
            with suppress(asyncio.TimeoutError):
                await asyncio.wait_for(stop_event.wait(), timeout=self.interval_seconds)
