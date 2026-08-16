import asyncio
import time
from contextlib import suppress
from typing import Any, Callable, Dict, Iterable, Optional, Tuple

from .redis_stream_worker import RedisStreamWorker, StreamHandler


StreamBinding = Tuple[str, StreamHandler]


class RedisStreamAutoWorker:
    def __init__(
        self,
        worker: RedisStreamWorker,
        bindings: Iterable[StreamBinding],
        *,
        enabled: bool = False,
        interval_seconds: float = 30,
        count: int = 10,
        block_ms: int = 0,
        claim_stale: bool = False,
        min_idle_time_ms: int = 60000,
        stop_timeout_seconds: float = 5,
        enabled_check: Optional[Callable[[], bool]] = None,
    ):
        self.worker = worker
        self.bindings = list(bindings)
        self.enabled = bool(enabled)
        self.interval_seconds = max(0.1, float(interval_seconds or 30))
        self.count = max(1, min(int(count or 10), 200))
        self.block_ms = max(0, int(block_ms or 0))
        self.claim_stale = bool(claim_stale)
        self.min_idle_time_ms = max(0, int(min_idle_time_ms or 0))
        self.stop_timeout_seconds = max(0.1, float(stop_timeout_seconds or 5))
        self.enabled_check = enabled_check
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
        if self.enabled_check and not self.enabled_check():
            self.last_error = "redis stream auto worker is enabled but Redis shared state is not ready"
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._run(), name="redis-stream-auto-worker")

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
        results = []
        total = handled = acked = dead_lettered = 0
        try:
            for stream, handler in self.bindings:
                result = await self.worker.process(
                    stream,
                    handler,
                    count=self.count,
                    block_ms=self.block_ms,
                    claim_stale=self.claim_stale,
                    min_idle_time_ms=self.min_idle_time_ms,
                )
                results.append(result)
                total += int(result.get("total") or 0)
                handled += int(result.get("handled") or 0)
                acked += int(result.get("acked") or 0)
                dead_lettered += int(result.get("dead_lettered") or 0)
        except Exception as exc:
            self.last_error = str(exc)
            self.last_result = {"error": self.last_error, "results": results}
            return self.last_result
        self.last_error = ""
        self.last_result = {
            "total": total,
            "handled": handled,
            "acked": acked,
            "dead_lettered": dead_lettered,
            "results": results,
        }
        return self.last_result

    def status(self) -> Dict[str, Any]:
        return {
            "enabled": self.enabled,
            "running": self.running,
            "interval_seconds": self.interval_seconds,
            "count": self.count,
            "block_ms": self.block_ms,
            "claim_stale": self.claim_stale,
            "min_idle_time_ms": self.min_idle_time_ms,
            "stop_timeout_seconds": self.stop_timeout_seconds,
            "streams": [stream for stream, _handler in self.bindings],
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
