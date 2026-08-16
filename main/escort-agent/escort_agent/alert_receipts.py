import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from .data_safety import sanitize_for_trace, sanitize_text


ALERT_RECEIPT_STATUSES = {"sent", "delivered", "acknowledged", "rejected", "failed"}


class AlertReceiptStore:
    def __init__(self, storage_path: str = ""):
        self.storage_path = storage_path
        self._memory: List[Dict[str, Any]] = []
        if self.storage_path:
            self._init_storage()

    def record(self, event: Dict[str, Any]) -> Dict[str, Any]:
        now = int(time.time())
        safe_payload = sanitize_for_trace(event.get("payload") or {})
        if not isinstance(safe_payload, dict):
            safe_payload = {"value": safe_payload}
        record = {
            "id": uuid.uuid4().hex,
            "alert_id": _clean_text(event.get("alert_id")) or _alert_id_from_event(event),
            "status": _status(event.get("status")),
            "dead_letter_stream": _clean_text(event.get("dead_letter_stream")),
            "dead_letter_message_id": _clean_text(event.get("dead_letter_message_id")),
            "external_message_id": _clean_text(event.get("external_message_id")),
            "responder": _clean_text(event.get("responder")),
            "reason": _clean_text(event.get("reason")),
            "payload": safe_payload,
            "created_at": now,
        }
        if self.storage_path:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO alert_receipts (
                        id, alert_id, status, dead_letter_stream, dead_letter_message_id,
                        external_message_id, responder, reason, payload, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    _record_to_row(record),
                )
            return record
        self._memory.append(dict(record))
        return record

    def list(
        self,
        *,
        alert_id: str = "",
        status: str = "",
        dead_letter_stream: str = "",
        dead_letter_message_id: str = "",
        limit: int = 50,
        offset: int = 0,
    ) -> Dict[str, Any]:
        limit = max(1, min(int(limit or 50), 200))
        offset = max(0, int(offset or 0))
        alert_id = (alert_id or "").strip()
        status = (status or "").strip()
        dead_letter_stream = (dead_letter_stream or "").strip()
        dead_letter_message_id = (dead_letter_message_id or "").strip()
        if self.storage_path:
            where, params = _where_clause(
                alert_id=alert_id,
                status=status,
                dead_letter_stream=dead_letter_stream,
                dead_letter_message_id=dead_letter_message_id,
            )
            with self._connect() as conn:
                total = conn.execute(f"SELECT COUNT(*) FROM alert_receipts {where}", params).fetchone()[0]
                rows = conn.execute(
                    f"SELECT * FROM alert_receipts {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                    (*params, limit, offset),
                ).fetchall()
            return {"total": total, "limit": limit, "offset": offset, "list": [_row_to_record(row) for row in rows]}
        records = [
            record
            for record in self._memory
            if (not alert_id or record.get("alert_id") == alert_id)
            and (not status or record.get("status") == status)
            and (not dead_letter_stream or record.get("dead_letter_stream") == dead_letter_stream)
            and (not dead_letter_message_id or record.get("dead_letter_message_id") == dead_letter_message_id)
        ]
        records.sort(key=lambda item: int(item.get("created_at") or 0), reverse=True)
        return {"total": len(records), "limit": limit, "offset": offset, "list": [dict(item) for item in records[offset:offset + limit]]}

    def latest(self, alert_id: str) -> Optional[Dict[str, Any]]:
        if not alert_id:
            return None
        result = self.list(alert_id=alert_id, limit=1)
        items = result.get("list") or []
        return items[0] if items else None

    def _init_storage(self) -> None:
        path = Path(self.storage_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS alert_receipts (
                    id TEXT PRIMARY KEY,
                    alert_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    dead_letter_stream TEXT,
                    dead_letter_message_id TEXT,
                    external_message_id TEXT,
                    responder TEXT,
                    reason TEXT,
                    payload TEXT,
                    created_at INTEGER NOT NULL
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_alert_receipts_alert_id ON alert_receipts(alert_id)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_alert_receipts_status ON alert_receipts(status)")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_alert_receipts_dead_letter ON alert_receipts(dead_letter_stream, dead_letter_message_id)"
            )

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.storage_path)
        conn.row_factory = sqlite3.Row
        return conn


def _status(value: Any) -> str:
    status = str(value or "").strip().lower()
    if status not in ALERT_RECEIPT_STATUSES:
        return "delivered"
    return status


def _alert_id_from_event(event: Dict[str, Any]) -> str:
    stream = _clean_text(event.get("dead_letter_stream"))
    message_id = _clean_text(event.get("dead_letter_message_id"))
    if stream and message_id:
        return f"{stream}:{message_id}"
    external_message_id = _clean_text(event.get("external_message_id"))
    if external_message_id:
        return external_message_id
    return uuid.uuid4().hex


def _clean_text(value: Any) -> str:
    return sanitize_text(str(value or "").strip())


def _record_to_row(record: Dict[str, Any]) -> tuple:
    return (
        record["id"],
        record["alert_id"],
        record["status"],
        record["dead_letter_stream"],
        record["dead_letter_message_id"],
        record["external_message_id"],
        record["responder"],
        record["reason"],
        json.dumps(record["payload"], ensure_ascii=False),
        int(record["created_at"]),
    )


def _row_to_record(row: sqlite3.Row) -> Dict[str, Any]:
    payload_raw = row["payload"] or "{}"
    try:
        payload = json.loads(payload_raw)
    except (TypeError, ValueError):
        payload = {}
    return {
        "id": row["id"],
        "alert_id": row["alert_id"],
        "status": row["status"],
        "dead_letter_stream": row["dead_letter_stream"] or "",
        "dead_letter_message_id": row["dead_letter_message_id"] or "",
        "external_message_id": row["external_message_id"] or "",
        "responder": row["responder"] or "",
        "reason": row["reason"] or "",
        "payload": payload,
        "created_at": int(row["created_at"] or 0),
    }


def _where_clause(**filters: str) -> tuple:
    clauses = []
    params = []
    for key, value in filters.items():
        if value:
            clauses.append(f"{key} = ?")
            params.append(value)
    return (f"WHERE {' AND '.join(clauses)}" if clauses else "", tuple(params))
