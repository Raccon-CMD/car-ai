import json
import math
import re
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Optional


CONFIRM_WORDS = {"确认", "是", "是的", "对", "对的", "可以", "没错", "确定", "同意"}
CANCEL_WORDS = {"取消", "不要", "否", "不是", "不对", "先不要", "撤销"}


class ConfirmationStore:
    def __init__(self, ttl_seconds: int = 120, storage_path: str = "", completed_retention_seconds: int = 86400):
        self.ttl_seconds = ttl_seconds
        self.storage_path = storage_path
        self.completed_retention_seconds = completed_retention_seconds
        self._pending: Dict[str, Dict[str, Any]] = {}
        self._completed: set[str] = set()
        if self.storage_path:
            self._init_storage()

    def put(self, device_id: str, payload: Dict[str, Any]) -> None:
        pending = {**payload, "expires_at": time.time() + self.ttl_seconds}
        self._pending[device_id] = pending
        if self.storage_path:
            self._put_persistent(device_id, pending)

    def get(self, device_id: str) -> Optional[Dict[str, Any]]:
        payload = self._get_persistent(device_id) if self.storage_path else self._pending.get(device_id)
        if not payload:
            return None
        if payload.get("expires_at", 0) < time.time():
            self.clear(device_id)
            return None
        self._pending[device_id] = payload
        return payload

    def clear(self, device_id: str) -> None:
        self._pending.pop(device_id, None)
        if self.storage_path:
            with self._connect() as conn:
                conn.execute("DELETE FROM pending_confirmations WHERE device_id = ?", (device_id,))

    def is_completed(self, serial_no: str) -> bool:
        if not serial_no:
            return False
        if self.storage_path:
            self._cleanup_completed()
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT serial_no FROM completed_confirmations WHERE serial_no = ?",
                    (serial_no,),
                ).fetchone()
            if row:
                self._completed.add(serial_no)
                return True
        return serial_no in self._completed

    def mark_completed(self, serial_no: str) -> None:
        if serial_no:
            self._completed.add(serial_no)
            if self.storage_path:
                with self._connect() as conn:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO completed_confirmations(serial_no, completed_at)
                        VALUES (?, ?)
                        """,
                        (serial_no, time.time()),
                    )

    def _init_storage(self) -> None:
        path = Path(self.storage_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pending_confirmations (
                    device_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    expires_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS completed_confirmations (
                    serial_no TEXT PRIMARY KEY,
                    completed_at REAL NOT NULL
                )
                """
            )

    def _connect(self):
        return sqlite3.connect(self.storage_path, timeout=5)

    def _put_persistent(self, device_id: str, payload: Dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO pending_confirmations(device_id, payload_json, expires_at)
                VALUES (?, ?, ?)
                """,
                (device_id, json.dumps(payload, ensure_ascii=False), float(payload.get("expires_at", 0))),
            )

    def _get_persistent(self, device_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json, expires_at FROM pending_confirmations WHERE device_id = ?",
                (device_id,),
            ).fetchone()
        if not row:
            return None
        payload_json, expires_at = row
        if float(expires_at or 0) < time.time():
            self.clear(device_id)
            return None
        try:
            payload = json.loads(payload_json)
        except json.JSONDecodeError:
            self.clear(device_id)
            return None
        return payload if isinstance(payload, dict) else None

    def _cleanup_completed(self) -> None:
        if not self.completed_retention_seconds:
            return
        cutoff = time.time() - self.completed_retention_seconds
        with self._connect() as conn:
            conn.execute("DELETE FROM completed_confirmations WHERE completed_at < ?", (cutoff,))


class RedisConfirmationStore:
    def __init__(
        self,
        ttl_seconds: int = 120,
        redis_url: str = "",
        completed_retention_seconds: int = 86400,
        client: Optional[Any] = None,
        key_prefix: str = "escort:confirmations",
    ):
        self.ttl_seconds = ttl_seconds
        self.redis_url = redis_url
        self.completed_retention_seconds = completed_retention_seconds
        self._client = client
        self.key_prefix = key_prefix.rstrip(":") or "escort:confirmations"
        self._pending: Dict[str, Dict[str, Any]] = {}
        self._completed: set[str] = set()

    def put(self, device_id: str, payload: Dict[str, Any]) -> None:
        pending = {**payload, "expires_at": time.time() + self.ttl_seconds}
        self._pending[device_id] = pending
        self._redis().set(
            self._pending_key(device_id),
            json.dumps(pending, ensure_ascii=False),
            ex=_redis_ttl(self.ttl_seconds),
        )

    def get(self, device_id: str) -> Optional[Dict[str, Any]]:
        raw = self._redis().get(self._pending_key(device_id))
        if not raw:
            return None
        try:
            payload = json.loads(_to_text(raw))
        except (TypeError, json.JSONDecodeError):
            self.clear(device_id)
            return None
        if not isinstance(payload, dict):
            self.clear(device_id)
            return None
        if payload.get("expires_at", 0) < time.time():
            self.clear(device_id)
            return None
        self._pending[device_id] = payload
        return payload

    def clear(self, device_id: str) -> None:
        self._pending.pop(device_id, None)
        self._redis().delete(self._pending_key(device_id))

    def is_completed(self, serial_no: str) -> bool:
        if not serial_no:
            return False
        if self._redis().exists(self._completed_key(serial_no)):
            self._completed.add(serial_no)
            return True
        self._completed.discard(serial_no)
        return False

    def mark_completed(self, serial_no: str) -> None:
        if not serial_no:
            return
        if self.completed_retention_seconds <= 0:
            self._completed.discard(serial_no)
            self._redis().delete(self._completed_key(serial_no))
            return
        self._completed.add(serial_no)
        self._redis().set(
            self._completed_key(serial_no),
            str(time.time()),
            ex=_redis_ttl(self.completed_retention_seconds),
        )

    def _pending_key(self, device_id: str) -> str:
        return f"{self.key_prefix}:pending:{device_id}"

    def _completed_key(self, serial_no: str) -> str:
        return f"{self.key_prefix}:completed:{serial_no}"

    def _redis(self) -> Any:
        if self._client is None:
            try:
                import redis  # type: ignore
            except ModuleNotFoundError as exc:
                raise RuntimeError("redis package is not installed") from exc
            self._client = redis.Redis.from_url(self.redis_url, decode_responses=True)
        return self._client


def is_confirm(text: str) -> bool:
    return _compact_reply(text) in CONFIRM_WORDS


def is_cancel(text: str) -> bool:
    return _compact_reply(text) in CANCEL_WORDS


def _compact_reply(text: str) -> str:
    return re.sub(r"[\s,，.。!！?？;；:：\"'“”‘’、]+", "", (text or "").strip())


def _redis_ttl(seconds: int) -> Optional[int]:
    if seconds <= 0:
        return None
    return max(1, int(math.ceil(seconds)))


def _to_text(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)
