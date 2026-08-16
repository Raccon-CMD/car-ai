import inspect
from typing import Any, Awaitable, Callable, Dict, Union

from .redis_streams import RedisStreamsPublisher


StreamHandler = Callable[[Dict[str, Any]], Union[Awaitable[Dict[str, Any]], Dict[str, Any]]]


class RedisStreamWorker:
    def __init__(self, publisher: RedisStreamsPublisher):
        self.publisher = publisher

    async def process(
        self,
        stream: str,
        handler: StreamHandler,
        *,
        count: int = 10,
        block_ms: int = 0,
        claim_stale: bool = False,
        min_idle_time_ms: int = 60000,
        start_id: str = "0-0",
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
                "total": 0,
                "handled": 0,
                "acked": 0,
                "dead_lettered": 0,
                "results": [],
            }

        results = []
        for message in messages:
            results.append(await self._handle_one(stream, message, handler))
        return {
            "code": 200,
            "status": "processed",
            "stream": stream,
            "source_status": read_result.get("status"),
            "total": len(messages),
            "handled": sum(1 for item in results if item.get("status") in {"acked", "ack_missing"}),
            "acked": sum(int(item.get("ack_result", {}).get("acked") or 0) for item in results),
            "dead_lettered": sum(1 for item in results if str(item.get("status", "")).startswith("dead_letter")),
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

    async def _handle_one(
        self,
        stream: str,
        message: Dict[str, Any],
        handler: StreamHandler,
    ) -> Dict[str, Any]:
        message_id = str(message.get("message_id") or "")
        try:
            handler_result = handler(message)
            if inspect.isawaitable(handler_result):
                handler_result = await handler_result
            ack_result = self.publisher.ack(stream, message_id)
            acked = int(ack_result.get("acked") or 0)
            return {
                "status": "acked" if acked else "ack_missing",
                "message_id": message_id,
                "handler_result": handler_result or {},
                "ack_result": ack_result,
            }
        except Exception as exc:
            dead_result = self.publisher.dead_letter(stream, message, str(exc), ack_original=True)
            return {
                "status": dead_result.get("status", "dead_lettered"),
                "message_id": message_id,
                "error": str(exc),
                "dead_letter_result": dead_result,
            }
