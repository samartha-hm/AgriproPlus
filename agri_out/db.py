"""SQLite persistence layer (WAL mode for Raspberry Pi SD card safety)."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any


class AgriDatabase:
    """Thread-safe SQLite store for telemetry, alerts, AI observations, and SMS logs."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS telemetry_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    station_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_telemetry_station_ts
                    ON telemetry_history(station_id, ts DESC);

                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    severity TEXT NOT NULL,
                    source TEXT NOT NULL,
                    code TEXT NOT NULL,
                    message TEXT NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts DESC);

                CREATE TABLE IF NOT EXISTS actuator_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    actor TEXT NOT NULL,
                    target TEXT NOT NULL,
                    action TEXT NOT NULL,
                    detail TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ai_observations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    station_id TEXT NOT NULL,
                    crop TEXT NOT NULL,
                    observation TEXT NOT NULL,
                    category TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    severity TEXT NOT NULL,
                    image_path TEXT NOT NULL,
                    annotated_path TEXT NOT NULL,
                    details_json TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sms_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    recipient TEXT NOT NULL,
                    alert_code TEXT NOT NULL,
                    message TEXT NOT NULL,
                    status TEXT NOT NULL,
                    provider TEXT NOT NULL
                );
                """
            )

    def record_telemetry(self, station_id: str, payload: dict[str, Any], ts: float | None = None) -> None:
        now = ts if ts is not None else time.time()
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO telemetry_history (ts, station_id, payload_json) VALUES (?, ?, ?)",
                (now, station_id, json.dumps(payload)),
            )
            # Keep last 2,000 rows per station to avoid unbounded growth on Pi SD card
            conn.execute(
                """
                DELETE FROM telemetry_history
                WHERE station_id = ?
                  AND id NOT IN (
                      SELECT id FROM telemetry_history
                      WHERE station_id = ?
                      ORDER BY id DESC
                      LIMIT 2000
                  )
                """,
                (station_id, station_id),
            )

    def get_telemetry_history(self, station_id: str, limit: int = 60) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT ts, payload_json FROM telemetry_history WHERE station_id = ? ORDER BY id DESC LIMIT ?",
                (station_id, limit),
            ).fetchall()
        out = []
        for row in reversed(rows):
            item = json.loads(row["payload_json"])
            item["_recorded_ts"] = row["ts"]
            out.append(item)
        return out

    def add_alert(self, severity: str, source: str, code: str, message: str, ts: float | None = None) -> int:
        now = ts if ts is not None else time.time()
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO alerts (ts, severity, source, code, message, acknowledged) VALUES (?, ?, ?, ?, ?, 0)",
                (now, severity, source, code, message),
            )
            return int(cur.lastrowid)

    def get_alerts(self, limit: int = 50, unacknowledged_only: bool = False) -> list[dict[str, Any]]:
        query = "SELECT * FROM alerts"
        if unacknowledged_only:
            query += " WHERE acknowledged = 0"
        query += " ORDER BY id DESC LIMIT ?"
        with self._lock, self._connect() as conn:
            rows = conn.execute(query, (limit,)).fetchall()
        return [dict(r) for r in rows]

    def acknowledge_alert(self, alert_id: int | None = None) -> None:
        with self._lock, self._connect() as conn:
            if alert_id is None:
                conn.execute("UPDATE alerts SET acknowledged = 1 WHERE acknowledged = 0")
            else:
                conn.execute("UPDATE alerts SET acknowledged = 1 WHERE id = ?", (alert_id,))

    def log_actuator(self, actor: str, target: str, action: str, detail: str = "") -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO actuator_log (ts, actor, target, action, detail) VALUES (?, ?, ?, ?, ?)",
                (time.time(), actor, target, action, detail),
            )

    def get_actuator_log(self, limit: int = 40) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM actuator_log ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    def record_ai_observation(
        self,
        station_id: str,
        crop: str,
        observation: str,
        category: str,
        confidence: float,
        severity: str,
        image_path: str,
        annotated_path: str,
        details: dict[str, Any],
    ) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO ai_observations
                (ts, station_id, crop, observation, category, confidence, severity, image_path, annotated_path, details_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    time.time(),
                    station_id,
                    crop,
                    observation,
                    category,
                    confidence,
                    severity,
                    image_path,
                    annotated_path,
                    json.dumps(details),
                ),
            )
            return int(cur.lastrowid)

    def get_ai_observations(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_observations ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        results = []
        for r in rows:
            item = dict(r)
            item["details"] = json.loads(item.pop("details_json"))
            results.append(item)
        return results

    def record_sms(self, recipient: str, alert_code: str, message: str, status: str, provider: str) -> int:
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO sms_log (ts, recipient, alert_code, message, status, provider) VALUES (?, ?, ?, ?, ?, ?)",
                (time.time(), recipient, alert_code, message, status, provider),
            )
            return int(cur.lastrowid)

    def get_sms_log(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM sms_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
