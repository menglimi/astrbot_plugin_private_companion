"""Run explicitly scheduled browsing-copy retention under the original role and grant."""

from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
import sqlite3

from companion_v2.execution.models import TaskContext, TaskError, encode, require, stamp
from companion_v2.identity_policy.models import AuthenticatedHostPrincipal
from companion_v2.identity_policy.repository import PersistentIdentityDirectory
from companion_v2.storage.album_retention import evaluate_album_retention, read_album_retention_policy

_PREFIX = "image.album.schedule.v1:"
_INTERVAL = timedelta(days=1)
logger = logging.getLogger(__name__)


def set_schedule(db, owner, *, context, operator, scope_key, policy, at):
    if not policy.enabled or not policy.scheduled:
        db.execute("DELETE FROM runtime_metadata WHERE key=?", (_PREFIX + owner,))
        return
    job = {"context": context, "operator": operator.principal, "scope": scope_key,
           "due": stamp(at + _INTERVAL), "policy": policy.to_dict()}
    db.execute("INSERT INTO runtime_metadata(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (_PREFIX + owner, encode(job)))


def advance_album_schedules(app, now):
    """Invoked by the existing periodic maintenance worker, never from the chat loop."""
    from .management import ReferenceMaterialManagement

    runtime = app.runtime
    rows = runtime.read_all(
        "SELECT key,value FROM runtime_metadata WHERE key>=? AND key<?", (_PREFIX, _PREFIX[:-1] + ";")
    )
    if not rows:
        return 0
    manager = ReferenceMaterialManagement(app)
    count = 0
    for row in rows:
        try:
            job = json.loads(row["value"])
            if datetime.fromisoformat(job["due"]) > now:
                continue
            owner = row["key"][len(_PREFIX):]
            context = TaskContext.restore(job["context"])
            principal = AuthenticatedHostPrincipal(**job["operator"])
            policy = read_album_retention_policy(runtime, owner)
            if not policy.enabled or not policy.scheduled or job["policy"] != policy.to_dict():
                continue

            def authorize():
                current = app.now()
                operator = require(PersistentIdentityDirectory(runtime).resolve_authenticated(
                    principal, observed_at=current))
                stored = runtime.read_one("SELECT value FROM runtime_metadata WHERE key=?", (row["key"],))
                if (not stored or stored["value"] != row["value"]
                        or manager._purge_scope(operator, context) != job["scope"]
                        or manager._admit(operator, context, current) != owner):
                    raise ValueError("album maintenance authorization changed")

            authorize()
            options = dict(owner=owner, role_id=context.role_binding.role.subject_id, policy=policy,
                           now=now, today_iso=manager._local_date(app, context, now),
                           scope_key=job["scope"], authorize=authorize)
            preview = evaluate_album_retention(runtime, **options)
            if preview["confirmation_token"]:
                result = evaluate_album_retention(runtime, **options, apply=True,
                                                  confirmation_token=preview["confirmation_token"])
                count += result["removed_files"]
            with runtime.transaction() as db:
                job["due"] = stamp(now + _INTERVAL)
                db.execute("UPDATE runtime_metadata SET value=? WHERE key=? AND value=?",
                           (encode(job), row["key"], row["value"]))
        except (TypeError, ValueError, KeyError, TaskError, sqlite3.Error, OSError) as error:
            logger.warning("相册定期回收未完成，保留未核对的副本 error_type=%s", type(error).__name__)
    return count
