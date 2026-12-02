"""One durable state-review appointment per scheduled role."""

from datetime import timedelta
import json

from companion_v2.execution.models import TaskError, encode, stamp


KEY = "role.state.review_appointment:"
MAX_MINUTES = 7 * 24 * 60
COALESCE_SECONDS = 60


def minutes(value):
    return value if type(value) is int and 1 <= value <= MAX_MINUTES else None


def decode(value):
    return json.loads(value) if value is not None else {"revision": 0, "due_at": None, "retry_at": None}


def read(runtime, schedule_key, *, connection=None):
    query = "SELECT value FROM runtime_metadata WHERE key = ?"
    params = (KEY + schedule_key,)
    row = (connection.execute(query, params).fetchone() if connection is not None
           else runtime.read_one(query, params))
    return decode(row["value"] if row else None)


def write(connection, schedule_key, appointment):
    connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
        (KEY + schedule_key, encode(appointment)))


def reschedule(connection, schedule_key, current, *, after_minutes, at):
    due_at = stamp(at + timedelta(minutes=after_minutes)) if after_minutes is not None else None
    result = {"revision": current["revision"] + 1, "due_at": due_at, "retry_at": None}
    write(connection, schedule_key, result)
    return result


def is_due(appointment, at, *, include_retry=False):
    due_at = appointment["due_at"]
    if due_at is None:
        return False
    now = stamp(at)
    retry_at = appointment["retry_at"]
    return due_at <= now and (not include_retry or retry_at is None or retry_at <= now)


def settle(runtime, connection, schedule_key, observed, *, after_minutes, due, at):
    if (after_minutes is not None or due) and read(runtime, schedule_key, connection=connection)["revision"] == observed["revision"]:
        return reschedule(connection, schedule_key, observed, after_minutes=after_minutes, at=at)
    return None


def validate_command(action, after_minutes):
    if (action not in ("set", "cancel", "status")
            or (action == "set" and minutes(after_minutes) is None)
            or (action != "set" and after_minutes is not None)):
        raise TaskError("invalid_tool_arguments", "choose set with minutes, or cancel/status without minutes")
