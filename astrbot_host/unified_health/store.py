"""SQLite persistence for platform-agnostic daily health snapshots.

Stored in the Reality data directory, physically isolated from Huawei Health.
Enforces unique key (user_id, source, date), monotonic captured_at guard, and 90-day retention.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import threading
from typing import Any

from companion_v2.conversation.unified_health import RETENTION_DAYS, daily_health_fresh

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS health_daily (
    user_id TEXT NOT NULL,
    source TEXT NOT NULL,
    date TEXT NOT NULL,
    timezone TEXT NOT NULL,
    captured_at REAL NOT NULL,
    payload_json TEXT NOT NULL,
    request_id TEXT NOT NULL DEFAULT '',
    device_json TEXT NOT NULL DEFAULT '{}',
    updated_at REAL NOT NULL,
    PRIMARY KEY (user_id, source, date)
);
CREATE INDEX IF NOT EXISTS idx_health_daily_user_updated
    ON health_daily (user_id, updated_at DESC);
"""


class UnifiedHealthStore:
    """Thread-safe SQLite store for POST /health/snapshot."""

    DATABASE_FILENAME = "unified_health.db"

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        self._lock = threading.RLock()
        self._initialized = False
        self._last_purge_day = ""

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        if not self._initialized:
            conn.executescript(_SCHEMA_SQL)
            self._initialized = True
        return conn

    def _purge_expired_locked(self, conn: sqlite3.Connection, now_dt: datetime) -> int:
        today_str = now_dt.astimezone(timezone.utc).date().isoformat()
        if self._last_purge_day == today_str:
            return 0
        cutoff_date = (now_dt.astimezone(timezone.utc).date() - timedelta(days=RETENTION_DAYS)).isoformat()
        cutoff_ts = now_dt.timestamp() - RETENTION_DAYS * 86400
        cur = conn.execute(
            "DELETE FROM health_daily WHERE date < ? OR updated_at < ?",
            (cutoff_date, cutoff_ts),
        )
        self._last_purge_day = today_str
        return max(0, cur.rowcount or 0)

    def upsert_batch(
        self,
        *,
        user_id: str,
        validated: dict[str, Any],
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Upsert validated daily health rows with monotonic captured_at guard."""
        now_dt = now if (isinstance(now, datetime) and now.tzinfo is not None) else datetime.now(timezone.utc)
        now_epoch = round(now_dt.timestamp(), 3)
        source = str(validated["source"])
        tz_name = str(validated["timezone"])
        captured_at = float(validated["captured_at"])
        request_id = str(validated.get("request_id") or "")
        device_json = json.dumps(validated.get("device") or {}, ensure_ascii=False, separators=(",", ":"))
        days: list[dict[str, Any]] = list(validated.get("days") or [])
        rejected: list[dict[str, str]] = list(validated.get("rejected") or [])

        days_written = 0
        dedup_hits = 0

        with self._lock:
            conn = self._connect()
            try:
                with conn:
                    self._purge_expired_locked(conn, now_dt)
                    for day in days:
                        day_str = str(day["date"])
                        row = conn.execute(
                            "SELECT captured_at FROM health_daily WHERE user_id = ? AND source = ? AND date = ?",
                            (user_id, source, day_str),
                        ).fetchone()
                        if row is not None:
                            existing_cap = float(row["captured_at"])
                            if captured_at < existing_cap:
                                rejected.append({"date": day_str, "reason": "stale_captured_at"})
                                continue
                            if captured_at == existing_cap:
                                dedup_hits += 1
                        payload_json = json.dumps(day, ensure_ascii=False, separators=(",", ":"))
                        conn.execute(
                            """
                            INSERT INTO health_daily (
                                user_id, source, date, timezone, captured_at,
                                payload_json, request_id, device_json, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(user_id, source, date) DO UPDATE SET
                                timezone = excluded.timezone,
                                captured_at = excluded.captured_at,
                                payload_json = excluded.payload_json,
                                request_id = excluded.request_id,
                                device_json = excluded.device_json,
                                updated_at = excluded.updated_at
                            """,
                            (
                                user_id, source, day_str, tz_name, captured_at,
                                payload_json, request_id, device_json, now_epoch,
                            ),
                        )
                        days_written += 1
            finally:
                conn.close()

        return {
            "accepted": days_written > 0,
            "days_written": days_written,
            "days_rejected": rejected,
            "deduplicated": days_written > 0 and dedup_hits == days_written,
            "received_at": int(now_epoch),
        }

    @staticmethod
    def read_dashboard_summary(db_path: Path | None) -> dict[str, Any]:
        """Read installation-wide source counts without creating a database."""
        empty = {
            "available": False,
            "fresh": False,
            "sources": [],
            "total_days": 0,
            "latest_date": "",
            "latest_source": "",
            "latest_captured_at": 0,
        }
        if db_path is None:
            return empty

        try:
            if not db_path.is_file():
                return empty
            conn = sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2.0)
            try:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    """
                    SELECT source, COUNT(DISTINCT date) AS days, MAX(date) AS latest_date,
                           MAX(captured_at) AS captured_at,
                           (SELECT COUNT(DISTINCT date) FROM health_daily) AS total_days
                    FROM health_daily
                    GROUP BY source
                    ORDER BY MAX(captured_at) DESC, source
                    """
                ).fetchall()
            finally:
                conn.close()
        except (OSError, sqlite3.Error):
            return empty
        if not rows:
            return empty

        sources = [
            {
                "source": row["source"], "days": row["days"],
                "latest_date": row["latest_date"], "captured_at": row["captured_at"],
            }
            for row in rows
        ]
        latest = sources[0]
        return {
            "available": True,
            "fresh": daily_health_fresh(latest["captured_at"], datetime.now(timezone.utc).timestamp()),
            "sources": sources,
            "total_days": rows[0]["total_days"],
            "latest_date": latest["latest_date"],
            "latest_source": latest["source"],
            "latest_captured_at": latest["captured_at"],
        }

    def list_recent(
        self,
        user_id: str,
        *,
        limit: int = 14,
        source: str | None = None,
    ) -> list[dict[str, Any]]:
        """Read recent daily rows for a private user; returns empty list if DB absent."""
        if not user_id or not self.db_path.exists():
            return []
        cap_limit = max(1, min(60, int(limit)))
        with self._lock:
            conn = self._connect()
            try:
                if source:
                    rows = conn.execute(
                        """
                        SELECT user_id, source, date, timezone, captured_at, payload_json, updated_at
                        FROM health_daily
                        WHERE user_id = ? AND source = ?
                        ORDER BY date DESC, captured_at DESC
                        LIMIT ?
                        """,
                        (user_id, source, cap_limit),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT user_id, source, date, timezone, captured_at, payload_json, updated_at
                        FROM health_daily
                        WHERE user_id = ?
                        ORDER BY captured_at DESC, date DESC
                        LIMIT ?
                        """,
                        (user_id, cap_limit),
                    ).fetchall()
            finally:
                conn.close()
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                payload = json.loads(row["payload_json"])
            except ValueError:
                continue
            out.append({
                "user_id": row["user_id"],
                "source": row["source"],
                "date": row["date"],
                "timezone": row["timezone"],
                "captured_at": float(row["captured_at"]),
                "updated_at": float(row["updated_at"]),
                "payload": payload,
            })
        return out
