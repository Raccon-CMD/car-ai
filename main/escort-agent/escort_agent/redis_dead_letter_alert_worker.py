import asyncio
import inspect
import time
from contextlib import suppress
from typing import Any, Awaitable, Callable, Dict, Iterable, Optional, Union

from .redis_streams import RedisStreamsPublisher


DeadLetterAlertHandler = Callable[[Dict[str, Any]], Union[Awaitable[Dict[str, Any]], Dict[str, Any]]]


class RedisDeadLetterAlertWorker:
    def __init__(
        self,
        publisher: RedisStreamsPublisher,
        streams: Iterable[str],
        handler: DeadLetterAlertHandler,
        *,
        enabled: bool = False,
        interval_seconds: float = 60,
        count: int = 10,
        block_ms: int = 0,
        claim_stale: bool = False,
        min_idle_time_ms: int = 60000,
        start_id: str = "0-0",
        stop_timeout_seconds: float = 5,
        enabled_check: Optional[Callable[[], bool]] = None,
    ):
        self.publisher = publisher
        self.streams = [_dead_letter_stream(stream, publisher.settings.redis_dead_letter_suffix) for stream in streams if stream]
        self.handler = handler
        self.enabled = bool(enabled)
        self.interval_seconds = max(0.1, float(interval_seconds or 60))
        self.count = max(1, min(int(count or 10), 200))
        self.block_ms = max(0, int(block_ms or 0))
        self.claim_stale = bool(claim_stale)
        self.min_idle_time_ms = max(0, int(min_idle_time_ms or 0))
        self.start_id = start_id or "0-0"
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
            self.last_error = "redis dead-letter alert worker is enabled but Redis shared state is not ready"
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self._run(), name="redis-dead-letter-alert-worker")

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
        return await self.process(
            count=self.count,
            block_ms=self.block_ms,
            claim_stale=self.claim_stale,
            min_idle_time_ms=self.min_idle_time_ms,
            start_id=self.start_id,
        )

    async def process(
        self,
        *,
        count: int = 10,
        block_ms: int = 0,
        claim_stale: bool = False,
        min_idle_time_ms: int = 60000,
        start_id: str = "0-0",
    ) -> Dict[str, Any]:
        self.last_run_at = int(time.time())
        self.tick_count += 1
        results = []
        total = alerted = acked = failed = 0
        try:
            for stream in self.streams:
                result = await self._process_stream(
                    stream,
                    count=count,
                    block_ms=block_ms,
                    claim_stale=claim_stale,
                    min_idle_time_ms=min_idle_time_ms,
                    start_id=start_id,
                )
                results.append(result)
                total += int(result.get("total") or 0)
                alerted += int(result.get("alerted") or 0)
                acked += int(result.get("acked") or 0)
                failed += int(result.get("failed") or 0)
        except Exception as exc:
            self.last_error = str(exc)
            self.last_result = {"code": 500, "status": "alert_failed", "error": self.last_error, "results": results}
            return self.last_result
        self.last_error = ""
        self.last_result = {
            "code": 200,
            "status": "processed",
            "streams": self.streams,
            "total": total,
            "alerted": alerted,
            "acked": acked,
            "failed": failed,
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
            "start_id": self.start_id,
            "stop_timeout_seconds": self.stop_timeout_seconds,
            "streams": self.streams,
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

    async def _process_stream(
        self,
        stream: str,
        *,
        count: int,
        block_ms: int,
        claim_stale: bool,
        min_idle_time_ms: int,
        start_id: str,
    ) -> Dict[str, Any]:
        read_result = self._read(
            stream,
            count=count,
            block_ms=block_ms,
            claim_stale=claim_stale,
            min_idle_time_ms=min_idle_time_ms,
            start_id=start_id,
        )
        messages = read_result.get("messages") or []
        if read_result.get("code") != 200:
            return {
                **read_result,
                "stream": stream,
                "total": 0,
                "alerted": 0,
                "acked": 0,
                "failed": 0,
                "results": [],
            }
        results = [await self._handle_one(stream, message) for message in messages]
        return {
            "code": 200,
            "status": "processed",
            "stream": stream,
            "source_status": read_result.get("status"),
            "total": len(messages),
            "alerted": sum(1 for item in results if item.get("status") in {"alerted", "ack_missing"}),
            "acked": sum(int(item.get("ack_result", {}).get("acked") or 0) for item in results),
            "failed": sum(1 for item in results if item.get("status") == "alert_failed"),
            "results": results,
        }

    def _read(
        self,
        stream: str,
        *,
        count: int,
        block_ms: int,
        claim_stale: bool,
        min_idle_time_ms: int,
        start_id: str,
    ) -> Dict[str, Any]:
        if claim_stale:
            return self.publisher.claim_stale(
                stream,
                min_idle_time_ms=min_idle_time_ms,
                start_id=start_id,
                count=count,
            )
        return self.publisher.consume(stream, count=count, block_ms=block_ms)

    async def _handle_one(self, stream: str, message: Dict[str, Any]) -> Dict[str, Any]:
        message_id = str(message.get("message_id") or "")
        try:
            handler_result = self.handler(message)
            if inspect.isawaitable(handler_result):
                handler_result = await handler_result
            ack_result = self.publisher.ack(stream, message_id)
            acked = int(ack_result.get("acked") or 0)
            return {
                "status": "alerted" if acked else "ack_missing",
                "message_id": message_id,
                "handler_result": handler_result or {},
                "ack_result": ack_result,
            }
        except Exception as exc:
            return {
                "status": "alert_failed",
                "message_id": message_id,
                "error": str(exc),
            }


def _dead_letter_stream(stream: str, suffix: str) -> str:
    suffix = suffix or ".dead"
    return stream if stream.endswith(suffix) else stream + suffix
