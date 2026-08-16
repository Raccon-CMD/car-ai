import hashlib
import hmac
import math
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple


class EventSecurityError(RuntimeError):
    pass


class EventIdempotencyStore:
    def __init__(self, ttl_seconds: int = 86400, storage_path: str = ""):
        self.ttl_seconds = ttl_seconds
        self.storage_path = storage_path
        self._seen: Dict[str, float] = {}
        if self.storage_path:
            self._init_storage()

    def mark_if_new(self, key: str) -> bool:
        if not key:
            return True
        now = time.time()
        self._cleanup(now)
        if self.storage_path:
            return self._mark_if_new_persistent(key, now)
        expires_at = self._seen.get(key)
        if expires_at and expires_at >= now:
            return False
        self._seen[key] = now + self.ttl_seconds
        return True

    def _cleanup(self, now: Optional[float] = None) -> None:
        now = now or time.time()
        expired = [key for key, expires_at in self._seen.items() if expires_at < now]
        for key in expired:
            self._seen.pop(key, None)
        if self.storage_path:
            with self._connect() as conn:
                conn.execute("DELETE FROM event_idempotency WHERE expires_at < ?", (now,))

    def _init_storage(self) -> None:
        path = Path(self.storage_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS event_idempotency (
                    idempotency_key TEXT PRIMARY KEY,
                    expires_at REAL NOT NULL
                )
                """
            )

    def _connect(self):
        return sqlite3.connect(self.storage_path, timeout=5)

    def _mark_if_new_persistent(self, key: str, now: float) -> bool:
        expires_at = now + self.ttl_seconds
        with self._connect() as conn:
            row = conn.execute(
                "SELECT expires_at FROM event_idempotency WHERE idempotency_key = ?",
                (key,),
            ).fetchone()
            if row and float(row[0] or 0) >= now:
                return False
            conn.execute(
                """
                INSERT OR REPLACE INTO event_idempotency(idempotency_key, expires_at)
                VALUES (?, ?)
                """,
                (key, expires_at),
            )
        self._seen[key] = expires_at
        return True


class RedisEventIdempotencyStore:
    def __init__(
        self,
        ttl_seconds: int = 86400,
        redis_url: str = "",
        client: Optional[Any] = None,
        key_prefix: str = "escort:event-idempotency",
    ):
        self.ttl_seconds = ttl_seconds
        self.redis_url = redis_url
        self._client = client
        self.key_prefix = key_prefix.rstrip(":") or "escort:event-idempotency"
        self._seen: Dict[str, float] = {}

    def mark_if_new(self, key: str) -> bool:
        if not key:
            return True
        now = time.time()
        if self.ttl_seconds <= 0:
            self._seen.pop(key, None)
            self._redis().delete(self._key(key))
            return True
        result = self._redis().set(
            self._key(key),
            str(now + self.ttl_seconds),
            nx=True,
            ex=max(1, int(math.ceil(self.ttl_seconds))),
        )
        if result:
            self._seen[key] = now + self.ttl_seconds
            return True
        return False

    def _key(self, key: str) -> str:
        return f"{self.key_prefix}:{key}"

    def _redis(self) -> Any:
        if self._client is None:
            try:
                import redis  # type: ignore
            except ModuleNotFoundError as exc:
                raise RuntimeError("redis package is not installed") from exc
            self._client = redis.Redis.from_url(self.redis_url, decode_responses=True)
        return self._client


def validate_event_signature(
    *,
    secret: str,
    body: bytes,
    headers: Dict[str, str],
    replay_window_seconds: int = 300,
    now: Optional[float] = None,
) -> None:
    if not secret:
        return
    normalized_headers = {key.lower(): value for key, value in headers.items()}
    timestamp = normalized_headers.get("x-timestamp", "").strip()
    nonce = normalized_headers.get("x-nonce", "").strip()
    signature = normalized_headers.get("x-signature", "").strip()
    if not timestamp or not nonce or not signature:
        raise EventSecurityError("missing vehicle event signature headers")
    try:
        timestamp_value = int(timestamp)
    except ValueError as exc:
        raise EventSecurityError("invalid vehicle event timestamp") from exc
    current = int(now if now is not None else time.time())
    if abs(current - timestamp_value) > replay_window_seconds:
        raise EventSecurityError("vehicle event timestamp outside replay window")
    expected = sign_event_body(secret, body, timestamp, nonce)
    provided = signature[7:] if signature.lower().startswith("sha256=") else signature
    if not hmac.compare_digest(expected, provided):
        raise EventSecurityError("invalid vehicle event signature")


def sign_event_body(secret: str, body: bytes, timestamp: str, nonce: str) -> str:
    message = b".".join([timestamp.encode("utf-8"), nonce.encode("utf-8"), body])
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def event_idempotency_key(payload: Dict[str, Any]) -> Tuple[str, str]:
    event_id = str(payload.get("event_id") or "").strip()
    if event_id:
        return "event_id", event_id
    biz_serial_no = str(payload.get("biz_serial_no") or "").strip()
    if biz_serial_no:
        return "biz_serial_no", biz_serial_no
    return "", ""
