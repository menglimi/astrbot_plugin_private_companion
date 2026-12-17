"""One durable state-review appointment per scheduled role."""

from datetime import timedelta
import json

from companion_v2.execution.models import TaskError, encode, stamp


KEY = "role.state.review_appointment:"
MAX_MINUTES = 7 * 24 * 60
COALESCE_SECONDS = 60
RETRY_BACKOFF_MINUTES = (5, 15, 45, 120)
CONTRACT_FAILURE_SETTLE_LIMIT = 3
CONTRACT_FAILURE_CODES = frozenset({
    "role_state_contract",
    "role_cycle_contract",
    "role_mood_contract",
    "combined_intervention_output_invalid",
})


def minutes(value):
    return value if type(value) is int and 1 <= value <= MAX_MINUTES else None


def is_contract_failure(code):
    if not isinstance(code, str) or not code:
        return False
    return code in CONTRACT_FAILURE_CODES or code.endswith("_contract") or code.endswith("_output_invalid")


def retry_backoff_minutes(failures):
    """Exponential retry cadence for failed review appointments: 5m -> 15m -> 45m -> 120m."""
    idx = 0 if type(failures) is not int or failures < 0 else min(failures, len(RETRY_BACKOFF_MINUTES) - 1)
    return RETRY_BACKOFF_MINUTES[idx]


def next_retry_at(appointment, at):
    failures = appointment.get("retry_failures", 0) if isinstance(appointment, dict) else 0
    return stamp(at + timedelta(minutes=retry_backoff_minutes(failures)))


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


def record_failure(runtime, connection, schedule_key, observed_revision, *, code, at):
    """Apply exponential backoff to a failed due review appointment, auto-settling repeated contract failures.

    Returns ``None`` if the appointment was already settled or rescheduled concurrently.
    Foreground-active deferrals keep a short retry without incrementing failure streaks.
    """
    current = read(runtime, schedule_key, connection=connection)
    if current.get("due_at") is None or current.get("revision") != observed_revision:
        return None
    failure_code = str(code or "").strip()
    if failure_code == "state_foreground_active":
        retry_at = stamp(at + timedelta(minutes=RETRY_BACKOFF_MINUTES[0]))
        updated = {**current, "retry_at": retry_at}
        write(connection, schedule_key, updated)
        return {"action": "deferred", "appointment": updated, "delay_minutes": RETRY_BACKOFF_MINUTES[0], "code": failure_code}

    prev_failures = current.get("retry_failures", 0)
    prev_failures = prev_failures if type(prev_failures) is int and prev_failures >= 0 else 0
    failures = prev_failures + 1
    if is_contract_failure(failure_code):
        prev_same = current.get("same_code_failures", 0)
        prev_same = prev_same if type(prev_same) is int and prev_same >= 0 else 0
        same_code = (prev_same + 1) if current.get("last_failure_code") == failure_code else 1
    else:
        same_code = 0

    if same_code >= CONTRACT_FAILURE_SETTLE_LIMIT:
        settled = reschedule(connection, schedule_key, current, after_minutes=None, at=at)
        return {
            "action": "settled",
            "appointment": settled,
            "failures": failures,
            "same_code_failures": same_code,
            "code": failure_code,
        }

    delay_minutes = retry_backoff_minutes(prev_failures)
    updated = {
        "revision": current["revision"],
        "due_at": current["due_at"],
        "retry_at": stamp(at + timedelta(minutes=delay_minutes)),
        "retry_failures": failures,
        "last_failure_code": failure_code,
        "same_code_failures": same_code,
    }
    write(connection, schedule_key, updated)
    return {
        "action": "backoff",
        "appointment": updated,
        "delay_minutes": delay_minutes,
        "failures": failures,
        "same_code_failures": same_code,
        "code": failure_code,
    }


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
