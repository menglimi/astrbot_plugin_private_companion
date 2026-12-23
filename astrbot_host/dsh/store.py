"""Small integration-owned store: subscriptions, observations and receipts only."""
from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path
from uuid import uuid4

from ..fast_toolset import clone_json_value


BUSY_TIMEOUT_MS = 5000
MAX_RECEIPTS = 2000
MAX_TERMINAL_REPORTS = 1000


class BridgeStore:
    def __init__(self, path, *, max_receipts: int = MAX_RECEIPTS, max_terminal_reports: int = MAX_TERMINAL_REPORTS):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._max_receipts = max(10, int(max_receipts))
        self._max_terminal_reports = max(10, int(max_terminal_reports))
        self._revision = 0
        self._bindings_cache: dict[str | None, list[tuple[str, dict]]] = {}
        self._observations_cache: dict[tuple[str, str, str], object] = {}
        self._cache_revision = -1
        self.db = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000.0, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS bindings(owner TEXT NOT NULL, external_id TEXT NOT NULL,
                record TEXT NOT NULL, PRIMARY KEY(owner,external_id));
            CREATE TABLE IF NOT EXISTS observations(owner TEXT NOT NULL, external_id TEXT NOT NULL,
                name TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(owner,external_id,name));
            CREATE TABLE IF NOT EXISTS receipts(key TEXT PRIMARY KEY, state TEXT NOT NULL, result TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY, owner TEXT NOT NULL,
                external_id TEXT NOT NULL, payload TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'pending');
        """)
        self.db.execute("INSERT OR IGNORE INTO meta VALUES('namespace',?)", ("companion-" + uuid4().hex,))
        self.db.commit()
        self.namespace = self.db.execute("SELECT value FROM meta WHERE key='namespace'").fetchone()[0]

    @property
    def revision(self) -> int:
        return self._revision

    def _invalidate_read_cache(self) -> None:
        self._revision += 1
        self._bindings_cache.clear()
        self._observations_cache.clear()
        self._cache_revision = self._revision

    def _sync_cache_revision(self) -> None:
        if self._cache_revision != self._revision:
            self._bindings_cache.clear()
            self._observations_cache.clear()
            self._cache_revision = self._revision

    def bindings(self, owner=None):
        with self._lock:
            self._sync_cache_revision()
            cached = self._bindings_cache.get(owner)
            if cached is not None:
                return [(row_owner, clone_json_value(record)) for row_owner, record in cached]
            rows = self.db.execute("SELECT owner,record FROM bindings" + (" WHERE owner=?" if owner else ""),
                                   (owner,) if owner else ()).fetchall()
            parsed = [(r["owner"], json.loads(r["record"])) for r in rows]
            self._bindings_cache[owner] = parsed
            return [(row_owner, clone_json_value(record)) for row_owner, record in parsed]

    def bind(self, owner, session):
        with self._lock:
            existing = self.bindings(owner)
            if len(existing) >= 10 and not any(s["externalSessionId"] == session["externalSessionId"] for _, s in existing):
                raise ValueError("每个私聊最多绑定十个任务")
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO bindings VALUES(?,?,?)",
                                (owner, session["externalSessionId"], json.dumps(session, ensure_ascii=False)))
            self._invalidate_read_cache()

    def unbind(self, owner, external_id):
        with self._lock:
            with self.db:
                self.db.execute("DELETE FROM bindings WHERE owner=? AND external_id=?", (owner, external_id))
                self.db.execute("DELETE FROM observations WHERE owner=? AND external_id=?", (owner, external_id))
            self._invalidate_read_cache()

    def observation(self, owner, external_id, name):
        key = (owner, external_id, name)
        with self._lock:
            self._sync_cache_revision()
            if key in self._observations_cache:
                return clone_json_value(self._observations_cache[key])
            row = self.db.execute("SELECT value FROM observations WHERE owner=? AND external_id=? AND name=?",
                                  (owner, external_id, name)).fetchone()
            parsed = json.loads(row[0]) if row else None
            self._observations_cache[key] = parsed
            return clone_json_value(parsed)

    def observe(self, owner, external_id, name, value):
        with self._lock:
            with self.db:
                self.db.execute("INSERT OR REPLACE INTO observations VALUES(?,?,?,?)",
                                (owner, external_id, name, json.dumps(value, ensure_ascii=False)))
            self._invalidate_read_cache()

    def receipt(self, key):
        with self._lock:
            row = self.db.execute("SELECT state,result FROM receipts WHERE key=?", (key,)).fetchone()
            return {"state": row[0], "result": json.loads(row[1])} if row else None

    def reserve(self, key, *, intent_key=None):
        keys = (key, intent_key) if intent_key and intent_key != key else (key,)
        with self._lock:
            try:
                with self.db:
                    self.db.executemany("INSERT INTO receipts VALUES(?,'unknown','{}')",
                                        [(receipt_key,) for receipt_key in keys])
            except sqlite3.IntegrityError:
                return False
            return True

    def _prune_receipts_locked(self) -> int:
        count = int(self.db.execute("SELECT COUNT(*) FROM receipts").fetchone()[0] or 0)
        if count <= self._max_receipts:
            return 0
        cur = self.db.execute(
            """DELETE FROM receipts WHERE rowid NOT IN (
                   SELECT rowid FROM receipts ORDER BY rowid DESC LIMIT ?
               )""",
            (self._max_receipts,),
        )
        return max(0, cur.rowcount or 0)

    def _prune_reports_locked(self) -> int:
        count = int(self.db.execute("SELECT COUNT(*) FROM reports WHERE state != 'pending'").fetchone()[0] or 0)
        if count <= self._max_terminal_reports:
            return 0
        cur = self.db.execute(
            """DELETE FROM reports WHERE state != 'pending' AND rowid NOT IN (
                   SELECT rowid FROM reports WHERE state != 'pending' ORDER BY rowid DESC LIMIT ?
               )""",
            (self._max_terminal_reports,),
        )
        return max(0, cur.rowcount or 0)

    def prune(self) -> dict[str, int]:
        with self._lock:
            with self.db:
                return {
                    "receipts": self._prune_receipts_locked(),
                    "reports": self._prune_reports_locked(),
                }

    def finish(self, key, result, *, intent_key=None):
        with self._lock:
            with self.db:
                self.db.execute("UPDATE receipts SET state='returned', result=? WHERE key IN (?,?)",
                                (json.dumps(result, ensure_ascii=False), key, intent_key or key))
                self._prune_receipts_locked()

    def enqueue(self, event_id, owner, external_id, payload):
        with self._lock:
            with self.db:
                self.db.execute("INSERT OR IGNORE INTO reports(id,owner,external_id,payload) VALUES(?,?,?,?)",
                                (event_id, owner, external_id, json.dumps(payload, ensure_ascii=False)))

    def pending_reports(self):
        with self._lock:
            rows = self.db.execute("SELECT * FROM reports WHERE state='pending' ORDER BY rowid LIMIT 20").fetchall()
            return [{**dict(row), "payload": json.loads(row["payload"])} for row in rows]

    def report_state(self, event_id, state):
        if state not in {"pending", "unknown", "sent", "expired", "suppressed"}:
            raise ValueError("unknown report state")
        with self._lock:
            with self.db:
                self.db.execute("UPDATE reports SET state=? WHERE id=?", (state, event_id))
                if state != "pending":
                    self._prune_reports_locked()

    def close(self):
        with self._lock:
            self._invalidate_read_cache()
            self.db.close()
