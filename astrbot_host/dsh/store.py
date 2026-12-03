"""Small integration-owned store: subscriptions, observations and receipts only."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from uuid import uuid4


class BridgeStore:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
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

    def bindings(self, owner=None):
        rows = self.db.execute("SELECT owner,record FROM bindings" + (" WHERE owner=?" if owner else ""),
                               (owner,) if owner else ())
        return [(r["owner"], json.loads(r["record"])) for r in rows]

    def bind(self, owner, session):
        if len(self.bindings(owner)) >= 10 and not any(s["externalSessionId"] == session["externalSessionId"] for _, s in self.bindings(owner)):
            raise ValueError("每个私聊最多绑定十个任务")
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO bindings VALUES(?,?,?)",
                            (owner, session["externalSessionId"], json.dumps(session, ensure_ascii=False)))

    def unbind(self, owner, external_id):
        with self.db:
            self.db.execute("DELETE FROM bindings WHERE owner=? AND external_id=?", (owner, external_id))
            self.db.execute("DELETE FROM observations WHERE owner=? AND external_id=?", (owner, external_id))

    def observation(self, owner, external_id, name):
        row = self.db.execute("SELECT value FROM observations WHERE owner=? AND external_id=? AND name=?",
                              (owner, external_id, name)).fetchone()
        return json.loads(row[0]) if row else None

    def observe(self, owner, external_id, name, value):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO observations VALUES(?,?,?,?)",
                            (owner, external_id, name, json.dumps(value, ensure_ascii=False)))

    def receipt(self, key):
        row = self.db.execute("SELECT state,result FROM receipts WHERE key=?", (key,)).fetchone()
        return {"state": row[0], "result": json.loads(row[1])} if row else None

    def reserve(self, key, *, intent_key=None):
        keys = (key, intent_key) if intent_key and intent_key != key else (key,)
        try:
            with self.db:
                self.db.executemany("INSERT INTO receipts VALUES(?,'unknown','{}')",
                                    [(receipt_key,) for receipt_key in keys])
        except sqlite3.IntegrityError:
            return False
        return True

    def finish(self, key, result, *, intent_key=None):
        with self.db:
            self.db.execute("UPDATE receipts SET state='returned', result=? WHERE key IN (?,?)",
                            (json.dumps(result, ensure_ascii=False), key, intent_key or key))

    def enqueue(self, event_id, owner, external_id, payload):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO reports(id,owner,external_id,payload) VALUES(?,?,?,?)",
                            (event_id, owner, external_id, json.dumps(payload, ensure_ascii=False)))

    def pending_reports(self):
        rows = self.db.execute("SELECT * FROM reports WHERE state='pending' ORDER BY rowid LIMIT 20")
        return [{**dict(row), "payload": json.loads(row["payload"])} for row in rows]

    def report_state(self, event_id, state):
        if state not in {"pending", "unknown", "sent", "expired", "suppressed"}:
            raise ValueError("unknown report state")
        with self.db:
            self.db.execute("UPDATE reports SET state=? WHERE id=?", (state, event_id))

    def close(self):
        self.db.close()
