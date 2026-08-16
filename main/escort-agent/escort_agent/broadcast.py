import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from .http_client import ApiNotConfigured


SpeakCallable = Callable[[str, str, int, Optional[str]], Awaitable[Dict[str, Any]]]


_REDIS_ENQUEUE_SCRIPT = """
local existing_id = redis.call("GET", KEYS[1])
if existing_id and existing_id ~= false then
  local existing_record = redis.call("GET", ARGV[3] .. existing_id)
  if existing_record and existing_record ~= false then
    return {0, existing_id}
  end
  redis.call("DEL", KEYS[1])
end
redis.call("SET", KEYS[1], ARGV[1])
redis.call("SET", KEYS[2], ARGV[2])
return {1, ARGV[1]}
"""


class BroadcastOutbox:
    def __init__(
        self,
        storage_path: str = "",
        max_attempts: int = 3,
        retry_delay_seconds: int = 60,
        dispatch_lease_seconds: int = 120,
    ):
        self.storage_path = storage_path
        self.max_attempts = max(1, int(max_attempts or 1))
        self.retry_delay_seconds = max(0, int(retry_delay_seconds or 0))
        self.dispatch_lease_seconds = max(1, int(dispatch_lease_seconds or 1))
        self._memory: Dict[str, Dict[str, Any]] = {}
        self._memory_by_serial: Dict[str, str] = {}
        if self.storage_path:
            self._init_storage()

    def enqueue(
        self,
        *,
        device_id: str,
        text: str,
        priority: int = 5,
        biz_serial_no: str = "",
        source: str = "",
        payload: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, Any], bool]:
        serial_no = (biz_serial_no or uuid.uuid4().hex).strip()
        now = int(time.time())
        record = {
            "id": uuid.uuid4().hex,
            "biz_serial_no": serial_no,
            "device_id": (device_id or "").strip(),
            "text": (text or "").strip(),
            "priority": int(priority or 5),
            "source": (source or "").strip(),
            "payload": payload or {},
            "status": "queued",
            "attempts": 0,
            "last_error": "",
            "created_at": now,
            "updated_at": now,
            "next_retry_at": now,
            "sent_at": None,
        }
        if self.storage_path:
            return self._enqueue_persistent(record)
        return self._enqueue_memory(record)

    async def dispatch(self, record: Dict[str, Any], speak: SpeakCallable) -> Dict[str, Any]:
        current = self.get(record.get("id", "")) or record
        claimed, current = self._claim_for_dispatch(current)
        if not claimed:
            status = current.get("status")
            if status == "sent":
                return {"code": 200, "msg": "broadcast already sent", "broadcast": current, "duplicate": True}
            if status == "dispatching":
                return {"code": 202, "msg": "broadcast already dispatching", "broadcast": current, "duplicate": True}
            if int(current.get("attempts") or 0) >= self.max_attempts:
                return {"code": 429, "msg": "broadcast max attempts reached", "broadcast": current}
            return {"code": 202, "msg": "broadcast queued for later retry", "broadcast": current}

        attempts = int(current.get("attempts") or 0)
        try:
            result = await speak(
                current.get("device_id", ""),
                current.get("text", ""),
                int(current.get("priority") or 5),
                current.get("biz_serial_no") or None,
            )
        except ApiNotConfigured as exc:
            updated = self._mark_retryable(current, attempts - 1, str(exc), "queued")
            return {"code": 202, "msg": "xiaozhi speak api not configured, broadcast queued", "broadcast": updated}
        except Exception as exc:
            updated = self._mark_retryable(current, attempts, str(exc), "failed")
            return {"code": 202, "msg": "broadcast dispatch failed, queued for retry", "broadcast": updated}

        if _speak_ok(result):
            updated = self._mark_sent(current, attempts, result)
            return {"code": 200, "msg": "broadcast dispatched", "broadcast": updated, "dispatch_result": result}

        updated = self._mark_retryable(current, attempts, result.get("msg") or "xiaozhi speak failed", "failed")
        return {"code": 202, "msg": "broadcast dispatch failed, queued for retry", "broadcast": updated, "dispatch_result": result}

    async def retry_due(self, speak: SpeakCallable, limit: int = 20) -> Dict[str, Any]:
        records = self.due(limit)
        results = []
        for record in records:
            results.append(await self.dispatch(record, speak))
        return {
            "total": len(records),
            "sent": sum(1 for item in results if item.get("code") == 200),
            "queued": sum(1 for item in results if item.get("code") == 202),
            "results": results,
        }

    def due(self, limit: int = 20) -> List[Dict[str, Any]]:
        now = int(time.time())
        stale_before = now - self.dispatch_lease_seconds
        limit = max(1, min(int(limit or 20), 200))
        if self.storage_path:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT * FROM broadcast_outbox
                    WHERE attempts < ?
                      AND (
                        (status IN ('queued', 'failed') AND next_retry_at <= ?)
                        OR (status = 'dispatching' AND updated_at <= ?)
                      )
                    ORDER BY priority ASC, created_at ASC
                    LIMIT ?
                    """,
                    (self.max_attempts, now, stale_before, limit),
                ).fetchall()
            return [_row_to_record(row) for row in rows]
        records = [
            record
            for record in self._memory.values()
            if int(record["attempts"]) < self.max_attempts
            and (
                record["status"] in ("queued", "failed") and int(record["next_retry_at"]) <= now
                or record["status"] == "dispatching" and int(record["updated_at"]) <= stale_before
            )
        ]
        records.sort(key=lambda item: (int(item.get("priority") or 5), int(item.get("created_at") or 0)))
        return [dict(record) for record in records[:limit]]

    def list(self, status: str = "", limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        limit = max(1, min(int(limit or 50), 200))
        offset = max(0, int(offset or 0))
        status = (status or "").strip()
        if self.storage_path:
            with self._connect() as conn:
                where = "WHERE status = ?" if status else ""
                params: Tuple[Any, ...] = (status,) if status else ()
                total = conn.execute(f"SELECT COUNT(*) FROM broadcast_outbox {where}", params).fetchone()[0]
                rows = conn.execute(
                    f"SELECT * FROM broadcast_outbox {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                    (*params, limit, offset),
                ).fetchall()
            return {"total": total, "limit": limit, "offset": offset, "list": [_row_to_record(row) for row in rows]}
        records = list(self._memory.values())
        if status:
            records = [record for record in records if record.get("status") == status]
        records.sort(key=lambda item: int(item.get("created_at") or 0), reverse=True)
        return {"total": len(records), "limit": limit, "offset": offset, "list": [dict(item) for item in records[offset:offset + limit]]}

    def get(self, record_id: str) -> Optional[Dict[str, Any]]:
        if not record_id:
            return None
        if self.storage_path:
            with self._connect() as conn:
                row = conn.execute("SELECT * FROM broadcast_outbox WHERE id = ?", (record_id,)).fetchone()
            return _row_to_record(row) if row else None
        record = self._memory.get(record_id)
        return dict(record) if record else None

    def _enqueue_memory(self, record: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        existing_id = self._memory_by_serial.get(record["biz_serial_no"])
        if existing_id:
            return dict(self._memory[existing_id]), False
        self._memory[record["id"]] = dict(record)
        self._memory_by_serial[record["biz_serial_no"]] = record["id"]
        return dict(record), True

    def _enqueue_persistent(self, record: Dict[str, Any]) -> Tuple[Dict[str, Any], bool]:
        with self._connect() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO broadcast_outbox (
                        id, biz_serial_no, device_id, text, priority, source, payload,
                        status, attempts, last_error, created_at, updated_at, next_retry_at, sent_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    _record_to_row(record),
                )
                return dict(record), True
            except sqlite3.IntegrityError:
                row = conn.execute(
                    "SELECT * FROM broadcast_outbox WHERE biz_serial_no = ?",
                    (record["biz_serial_no"],),
                ).fetchone()
                return _row_to_record(row), False

    def _mark_sent(self, record: Dict[str, Any], attempts: int, result: Dict[str, Any]) -> Dict[str, Any]:
        now = int(time.time())
        updates = {
            "status": "sent",
            "attempts": attempts,
            "last_error": "",
            "updated_at": now,
            "sent_at": now,
            "payload": {**(record.get("payload") or {}), "last_dispatch_result": result},
        }
        return self._update(record, updates)

    def _mark_retryable(self, record: Dict[str, Any], attempts: int, error: str, status: str) -> Dict[str, Any]:
        now = int(time.time())
        next_retry_at = now + self.retry_delay_seconds
        if attempts >= self.max_attempts:
            next_retry_at = 0
        return self._update(
            record,
            {
                "status": status,
                "attempts": attempts,
                "last_error": error,
                "updated_at": now,
                "next_retry_at": next_retry_at,
            },
        )

    def _claim_for_dispatch(self, record: Dict[str, Any]) -> Tuple[bool, Dict[str, Any]]:
        now = int(time.time())
        stale_before = now - self.dispatch_lease_seconds
        record_id = record.get("id", "")
        if self.storage_path:
            with self._connect() as conn:
                cursor = conn.execute(
                    """
                    UPDATE broadcast_outbox
                    SET status = 'dispatching',
                        attempts = attempts + 1,
                        last_error = '',
                        updated_at = ?
                    WHERE id = ?
                      AND attempts < ?
                      AND (
                        (status IN ('queued', 'failed') AND next_retry_at <= ?)
                        OR (status = 'dispatching' AND updated_at <= ?)
                      )
                    """,
                    (now, record_id, self.max_attempts, now, stale_before),
                )
                row = conn.execute("SELECT * FROM broadcast_outbox WHERE id = ?", (record_id,)).fetchone()
            return cursor.rowcount == 1, _row_to_record(row) if row else record

        current = self._memory.get(record_id, record)
        if (
            not (
                current.get("status") in ("queued", "failed")
                and int(current.get("next_retry_at") or 0) <= now
                or current.get("status") == "dispatching"
                and int(current.get("updated_at") or 0) <= stale_before
            )
            or int(current.get("attempts") or 0) >= self.max_attempts
        ):
            return False, dict(current)
        current = {
            **current,
            "status": "dispatching",
            "attempts": int(current.get("attempts") or 0) + 1,
            "last_error": "",
            "updated_at": now,
        }
        self._memory[record_id] = dict(current)
        return True, dict(current)

    def _update(self, record: Dict[str, Any], updates: Dict[str, Any]) -> Dict[str, Any]:
        merged = {**record, **updates}
        if self.storage_path:
            with self._connect() as conn:
                conn.execute(
                    """
                    UPDATE broadcast_outbox
                    SET status = ?, attempts = ?, last_error = ?, updated_at = ?,
                        next_retry_at = ?, sent_at = ?, payload = ?
                    WHERE id = ?
                    """,
                    (
                        merged.get("status"),
                        int(merged.get("attempts") or 0),
                        merged.get("last_error") or "",
                        int(merged.get("updated_at") or 0),
                        int(merged.get("next_retry_at") or 0),
                        merged.get("sent_at"),
                        json.dumps(merged.get("payload") or {}, ensure_ascii=False),
                        merged.get("id"),
                    ),
                )
            return self.get(merged["id"]) or merged
        self._memory[merged["id"]] = dict(merged)
        self._memory_by_serial[merged["biz_serial_no"]] = merged["id"]
        return dict(merged)

    def _init_storage(self) -> None:
        path = Path(self.storage_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS broadcast_outbox (
                    id TEXT PRIMARY KEY,
                    biz_serial_no TEXT NOT NULL UNIQUE,
                    device_id TEXT NOT NULL,
                    text TEXT NOT NULL,
                    priority INTEGER NOT NULL,
                    source TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempts INTEGER NOT NULL,
                    last_error TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    next_retry_at INTEGER NOT NULL,
                    sent_at INTEGER
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_broadcast_outbox_status_retry ON broadcast_outbox(status, next_retry_at)")

    def _connect(self):
        conn = sqlite3.connect(self.storage_path)
        conn.row_factory = sqlite3.Row
        return conn


class RedisBroadcastOutbox(BroadcastOutbox):
    def __init__(
        self,
        redis_url: str = "",
        max_attempts: int = 3,
        retry_delay_seconds: int = 60,
        dispatch_lease_seconds: int = 120,
        client: Optional[Any] = None,
        key_prefix: str = "escort:broadcast-outbox",
    ):
        super().__init__("", max_attempts, retry_delay_seconds, dispatch_lease_seconds)
        self.redis_url = redis_url
        self._client = client
        self.key_prefix = key_prefix.rstrip(":") or "escort:broadcast-outbox"

    def enqueue(
        self,
        *,
        device_id: str,
        text: str,
        priority: int = 5,
        biz_serial_no: str = "",
        source: str = "",
        payload: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Dict[str, Any], bool]:
        serial_no = (biz_serial_no or uuid.uuid4().hex).strip()
        now = int(time.time())
        record = {
            "id": uuid.uuid4().hex,
            "biz_serial_no": serial_no,
            "device_id": (device_id or "").strip(),
            "text": (text or "").strip(),
            "priority": int(priority or 5),
            "source": (source or "").strip(),
            "payload": payload or {},
            "status": "queued",
            "attempts": 0,
            "last_error": "",
            "created_at": now,
            "updated_at": now,
            "next_retry_at": now,
            "sent_at": None,
        }
        created, record_id = self._atomic_enqueue(record)
        if created:
            return self.get(record["id"]) or dict(record), True
        existing = self.get(record_id)
        if existing:
            return existing, False
        raise RuntimeError("redis broadcast outbox atomic enqueue returned missing record")

    def due(self, limit: int = 20) -> List[Dict[str, Any]]:
        limit = max(1, min(int(limit or 20), 200))
        records = [record for record in self._all_records() if self._record_due(record)]
        records.sort(key=lambda item: (int(item.get("priority") or 5), int(item.get("created_at") or 0)))
        return [dict(record) for record in records[:limit]]

    def list(self, status: str = "", limit: int = 50, offset: int = 0) -> Dict[str, Any]:
        limit = max(1, min(int(limit or 50), 200))
        offset = max(0, int(offset or 0))
        status = (status or "").strip()
        records = self._all_records()
        if status:
            records = [record for record in records if record.get("status") == status]
        records.sort(key=lambda item: int(item.get("created_at") or 0), reverse=True)
        return {"total": len(records), "limit": limit, "offset": offset, "list": [dict(item) for item in records[offset:offset + limit]]}

    def get(self, record_id: str) -> Optional[Dict[str, Any]]:
        if not record_id:
            return None
        raw = self._redis().get(self._record_key(record_id))
        if not raw:
            return None
        try:
            record = json.loads(_to_text(raw))
        except (TypeError, json.JSONDecodeError):
            self._redis().delete(self._record_key(record_id))
            return None
        return record if isinstance(record, dict) else None

    def _claim_for_dispatch(self, record: Dict[str, Any]) -> Tuple[bool, Dict[str, Any]]:
        record_id = record.get("id", "")
        current = self.get(record_id) or record
        if not self._record_due(current):
            return False, dict(current)

        redis_client = self._redis()
        lock_key = self._lock_key(record_id)
        lock_claimed = redis_client.set(lock_key, str(time.time()), nx=True, ex=self.dispatch_lease_seconds)
        if not lock_claimed:
            latest = self.get(record_id) or current
            return False, dict(latest)

        latest = self.get(record_id) or current
        if not self._record_due(latest):
            redis_client.delete(lock_key)
            return False, dict(latest)

        now = int(time.time())
        claimed = {
            **latest,
            "status": "dispatching",
            "attempts": int(latest.get("attempts") or 0) + 1,
            "last_error": "",
            "updated_at": now,
        }
        self._put_record(claimed)
        return True, dict(claimed)

    def _update(self, record: Dict[str, Any], updates: Dict[str, Any]) -> Dict[str, Any]:
        merged = {**record, **updates}
        self._put_record(merged)
        self._redis().set(self._serial_key(merged["biz_serial_no"]), merged["id"])
        if merged.get("status") != "dispatching":
            self._redis().delete(self._lock_key(merged["id"]))
        return self.get(merged["id"]) or merged

    def _get_by_serial(self, serial_no: str) -> Optional[Dict[str, Any]]:
        existing_id = _to_text(self._redis().get(self._serial_key(serial_no)) or "")
        if not existing_id:
            return None
        return self.get(existing_id)

    def _all_records(self) -> List[Dict[str, Any]]:
        records = []
        for key in self._redis().scan_iter(match=f"{self.key_prefix}:record:*"):
            record_id = _to_text(key).rsplit(":", 1)[-1]
            record = self.get(record_id)
            if record:
                records.append(record)
        return records

    def _record_due(self, record: Dict[str, Any]) -> bool:
        now = int(time.time())
        stale_before = now - self.dispatch_lease_seconds
        attempts = int(record.get("attempts") or 0)
        status = record.get("status")
        return attempts < self.max_attempts and (
            status in ("queued", "failed") and int(record.get("next_retry_at") or 0) <= now
            or status == "dispatching" and int(record.get("updated_at") or 0) <= stale_before
        )

    def _put_record(self, record: Dict[str, Any]) -> None:
        self._redis().set(
            self._record_key(record["id"]),
            json.dumps(record, ensure_ascii=False),
        )

    def _atomic_enqueue(self, record: Dict[str, Any]) -> Tuple[bool, str]:
        result = self._redis().eval(
            _REDIS_ENQUEUE_SCRIPT,
            2,
            self._serial_key(record["biz_serial_no"]),
            self._record_key(record["id"]),
            record["id"],
            json.dumps(record, ensure_ascii=False),
            f"{self.key_prefix}:record:",
        )
        if isinstance(result, (list, tuple)) and len(result) >= 2:
            return _to_text(result[0]) == "1", _to_text(result[1])
        raise RuntimeError("redis broadcast outbox atomic enqueue returned invalid result")

    def _record_key(self, record_id: str) -> str:
        return f"{self.key_prefix}:record:{record_id}"

    def _serial_key(self, serial_no: str) -> str:
        return f"{self.key_prefix}:serial:{serial_no}"

    def _lock_key(self, record_id: str) -> str:
        return f"{self.key_prefix}:lock:{record_id}"

    def _redis(self) -> Any:
        if self._client is None:
            try:
                import redis  # type: ignore
            except ModuleNotFoundError as exc:
                raise RuntimeError("redis package is not installed") from exc
            self._client = redis.Redis.from_url(self.redis_url, decode_responses=True)
        return self._client


def _speak_ok(result: Dict[str, Any]) -> bool:
    if not isinstance(result, dict):
        return False
    return int(result.get("code", 200)) == 200


def _record_to_row(record: Dict[str, Any]) -> Tuple[Any, ...]:
    return (
        record["id"],
        record["biz_serial_no"],
        record["device_id"],
        record["text"],
        int(record["priority"]),
        record["source"],
        json.dumps(record.get("payload") or {}, ensure_ascii=False),
        record["status"],
        int(record["attempts"]),
        record["last_error"],
        int(record["created_at"]),
        int(record["updated_at"]),
        int(record["next_retry_at"]),
        record["sent_at"],
    )


def _row_to_record(row) -> Dict[str, Any]:
    return {
        "id": row["id"],
        "biz_serial_no": row["biz_serial_no"],
        "device_id": row["device_id"],
        "text": row["text"],
        "priority": int(row["priority"]),
        "source": row["source"],
        "payload": json.loads(row["payload"] or "{}"),
        "status": row["status"],
        "attempts": int(row["attempts"]),
        "last_error": row["last_error"],
        "created_at": int(row["created_at"]),
        "updated_at": int(row["updated_at"]),
        "next_retry_at": int(row["next_retry_at"]),
        "sent_at": row["sent_at"],
    }


def _to_text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8")
    return str(value)
