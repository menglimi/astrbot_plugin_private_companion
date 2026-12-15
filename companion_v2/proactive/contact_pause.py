"""One temporary contact agreement per private conversation."""

import json

from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.storage.runtime import table_exists

from .configuration import GROUP, pause_time


PREFIX = "proactive.contact.agreement:"


def current(runtime, context, at):
    row = runtime.read_one("SELECT value FROM runtime_metadata WHERE key = ?", (PREFIX + context.key,))
    if row is None:
        return None
    agreement = json.loads(row["value"])
    if agreement["until"] and agreement["until"] <= stamp(at):
        return None
    return {key: agreement[key] for key in ("mode", "until", "created_at", "revision")}


def _turn_inputs(original):
    """Every input of the turn that asked for the pause, including a Telegram burst's items."""
    items = tuple(getattr(original, "telegram_burst", ()) or ()) + (original,)
    event_ids = {item.event_id for item in items} | set(getattr(original, "merged_event_ids", ()) or ())
    return sorted(event_ids), max(stamp(item.at) for item in items)


def resume_on_input(connection, context, event):
    """Called only on first admission, in the transaction recording the real input."""
    if context.scope.kind is ScopeKind.PRIVATE:
        # Rows of the turn that asked for the pause can be recorded after it commits.
        connection.execute("""DELETE FROM runtime_metadata WHERE key = ?
            AND json_extract(value, '$.mode') = 'until_message'
            AND json_extract(value, '$.input_at') <= ?
            AND NOT EXISTS (SELECT 1 FROM json_each(runtime_metadata.value, '$.input_ids') AS ids
                WHERE ids.value = ?)""",
            (PREFIX + context.key, stamp(event.received_at), digest(event.event_id)))


def _already_returned(runtime, context, original):
    # The next message can land before the tool call commits. Check actual inputs
    # only, excluding assistant sends and turn markers without a human message.
    event_ids, at = _turn_inputs(original)
    marks = ", ".join("?" * len(event_ids))
    if table_exists(runtime, "conversation_native_observations"):
        latest = runtime.read_one(f"""SELECT MAX(observed_at) observed_at, MAX(rowid) row_id
            FROM conversation_native_observations
            WHERE context_key = ? AND kind = 'input' AND event_id IN ({marks})""", (context.key, *event_ids))
        at = max(at, latest["observed_at"] or at)
        newer = runtime.read_one(f"""SELECT 1 FROM conversation_native_observations
            WHERE context_key = ? AND kind = 'input' AND delivery_state = 'input_observed'
              AND observed_at >= ? AND event_id NOT IN ({marks})
              AND (observed_at > ? OR rowid > ?)
            LIMIT 1""", (context.key, at, *event_ids, at, latest["row_id"]))
        if newer:
            return True
    return runtime.read_one(f"""SELECT 1 FROM conversation_batches b
        JOIN conversation_inputs i ON i.batch_id = b.batch_id
        WHERE b.origin_key = ? AND i.withdrawn = 0 AND json_extract(i.event_json, '$.received_at') > ?
        AND json_extract(i.event_json, '$.event_id') NOT IN ({marks}) LIMIT 1""",
        (context.key, at, *event_ids)) is not None


def cancel(runtime, context, *, revision=None):
    with runtime.transaction() as connection:
        changed = connection.execute("""DELETE FROM runtime_metadata WHERE key = ?
            AND (? IS NULL OR json_extract(value, '$.revision') = ?)""",
            (PREFIX + context.key, revision, revision)).rowcount
        if not changed and revision is not None:
            raise TaskError("configuration_revision_conflict", "the contact agreement has changed")
        return bool(changed)


def command(app, context, original, *, action, until=None):
    app.require_running()
    now = app.tasks.now()
    if context.scope.kind is not ScopeKind.PRIVATE or context.audience.recipients != (context.actor.subject,):
        raise TaskError("contact_private_required", "select the original private conversation")
    require(app.tasks.check_context_access(context, action=GROUP, observed_at=now))
    if action not in ("until_message", "until_time", "status", "cancel") or (action == "until_time") != (until is not None):
        raise TaskError("invalid_tool_arguments", "only until_time takes a deadline")
    try:
        deadline = pause_time(until)
    except (TypeError, ValueError, OverflowError) as error:
        raise TaskError("invalid_tool_arguments", "use an ISO 8601 deadline with a timezone") from error
    if action == "until_time" and (deadline is None or deadline <= now):
        raise TaskError("invalid_tool_arguments", "choose a future deadline")
    runtime = app.runtime
    changed = False
    if action == "cancel":
        changed = cancel(runtime, context)
    elif action != "status":
        with runtime.transaction() as connection:
            if action == "until_message" and _already_returned(runtime, context, original):
                raise TaskError("contact_conversation_changed", "the other person has already replied")
            event_ids, _ = _turn_inputs(original)
            agreement = {"mode": action, "until": stamp(deadline) if deadline else None,
                         "created_at": stamp(now), "input_at": stamp(original.at),
                         "input_ids": [digest(event_id) for event_id in event_ids]}
            agreement["revision"] = digest([context.key, agreement])
            connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (PREFIX + context.key, encode(agreement)))
            changed = True
    return {"state": "succeeded", "effect": "committed" if changed else "none",
            "payload": {"action": action, "agreement": current(runtime, context, now)}}
