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


def resume_on_input(connection, context, event):
    """Called only on first admission, in the transaction recording the real input."""
    if context.scope.kind is ScopeKind.PRIVATE:
        connection.execute("""DELETE FROM runtime_metadata WHERE key = ?
            AND json_extract(value, '$.mode') = 'until_message'
            AND json_extract(value, '$.input_at') <= ?
            AND json_extract(value, '$.input_id') <> ?""",
            (PREFIX + context.key, stamp(event.received_at), digest(event.event_id)))


def _already_returned(runtime, context, original):
    # The next message can land before the tool call commits. Check actual inputs
    # only, excluding assistant sends and turn markers without a human message.
    at = stamp(original.at)
    if table_exists(runtime, "conversation_native_observations"):
        newer = runtime.read_one("""SELECT 1 FROM conversation_native_observations
            WHERE context_key = ? AND kind = 'input' AND delivery_state = 'input_observed'
              AND observed_at >= ? AND event_id <> ?
              AND (observed_at > ? OR rowid > (SELECT rowid FROM conversation_native_observations
                  WHERE context_key = ? AND kind = 'input' AND event_id = ? LIMIT 1))
            LIMIT 1""", (context.key, at, original.event_id, at, context.key, original.event_id))
        if newer:
            return True
    return runtime.read_one("""SELECT 1 FROM conversation_batches b
        JOIN conversation_inputs i ON i.batch_id = b.batch_id
        WHERE b.origin_key = ? AND i.withdrawn = 0 AND json_extract(i.event_json, '$.received_at') > ?
        AND json_extract(i.event_json, '$.event_id') <> ? LIMIT 1""",
        (context.key, at, original.event_id)) is not None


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
            agreement = {"mode": action, "until": stamp(deadline) if deadline else None,
                         "created_at": stamp(now), "input_at": stamp(original.at),
                         "input_id": digest(original.event_id)}
            agreement["revision"] = digest([context.key, agreement])
            connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
                (PREFIX + context.key, encode(agreement)))
            changed = True
    return {"state": "succeeded", "effect": "committed" if changed else "none",
            "payload": {"action": action, "agreement": current(runtime, context, now)}}
