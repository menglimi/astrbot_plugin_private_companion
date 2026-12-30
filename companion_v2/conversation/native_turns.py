"""Native turn origins for background domains, separate from model telemetry.

These rows describe AstrBot's real run and send callback. They do not create V2
reply batches or platform receipts, and do not run a model or send a message.
"""

import asyncio
from collections import OrderedDict
from datetime import datetime, timedelta
import json
import threading
import time

from companion_v2.execution.models import TaskContext, TaskError, encode, stamp
from companion_v2.storage.native_conversation_schema import (
    OPEN_TURN_STATES,
    ensure_native_conversation_schema,
)
from companion_v2.storage.native_dedup import (
    has_unhashed_context_rows,
    matching_context_hashes,
    resolve_context_json,
    resolve_role_instruction,
    resolve_rows_context,
    role_instruction_matches,
    store_context_json,
    store_role_instruction,
)
from companion_v2.storage.read_cache import cached_read
from companion_v2.storage.runtime import table_exists

from .messages import source_from_document
from .models import InboundConversationEvent
from .reset import source_current


TABLE = "conversation_native_turns"
TERMINAL_TURN_STATES = ("completed", "failed", "absorbed")
VALID_TURN_STATES = ("prepared", "running", "completed", "failed", "absorbed")
_INFLIGHT_TTL_SECONDS = 240.0
_PREPARED_TURN_TTL_SECONDS = 90.0
_INFLIGHT_LOCK = threading.Lock()


def _inflight_map(runtime):
    mapping = getattr(runtime, "_native_inflight_turns", None)
    if mapping is None:
        mapping = {}
        try:
            setattr(runtime, "_native_inflight_turns", mapping)
        except (AttributeError, TypeError):
            return None
    return mapping


def _inflight_role_map(runtime):
    mapping = getattr(runtime, "_native_inflight_role_turns", None)
    if mapping is None:
        mapping = {}
        try:
            setattr(runtime, "_native_inflight_role_turns", mapping)
        except (AttributeError, TypeError):
            return None
    return mapping


def _role_owner_key(context):
    scope = getattr(context, "scope", None)
    role = getattr(getattr(context, "role_binding", None), "role", None)
    inst = getattr(scope, "installation_id", None)
    bot = getattr(scope, "bot_id", None)
    role_id = getattr(role, "subject_id", None)
    if not (inst and bot and role_id):
        return None
    return (str(inst), str(bot), str(role_id))


def _role_owner_from_json(raw_json):
    if not isinstance(raw_json, str) or not raw_json:
        return None
    try:
        doc = json.loads(raw_json)
    except (TypeError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    rb = doc.get("role_binding") if "role_binding" in doc else doc
    if not isinstance(rb, dict):
        return None
    scope = rb.get("scope") if isinstance(rb.get("scope"), dict) else {}
    role = rb.get("role") if isinstance(rb.get("role"), dict) else {}
    inst = scope.get("installation_id")
    bot = scope.get("bot_id")
    role_id = role.get("subject_id")
    if not (inst and bot and role_id):
        return None
    return (str(inst), str(bot), str(role_id))


def begin_inflight_turn(runtime, context_key, turn_id, *, role_owner=None):
    """Record an in-memory foreground admission before background SQLite writes land."""
    if runtime is None or not context_key or not turn_id:
        return
    deadline = time.monotonic() + _INFLIGHT_TTL_SECONDS
    owner_key = (
        role_owner if isinstance(role_owner, tuple) and len(role_owner) == 3
        else _role_owner_key(role_owner) if role_owner is not None
        else None
    )
    with _INFLIGHT_LOCK:
        mapping = _inflight_map(runtime)
        if mapping is None:
            return
        mapping.setdefault(context_key, {})[turn_id] = deadline
        if owner_key is not None:
            role_map = _inflight_role_map(runtime)
            if role_map is not None:
                role_map.setdefault(owner_key, {})[(context_key, turn_id)] = deadline


def end_inflight_turn(runtime, context_key, turn_id, *, role_owner=None):
    """Release an in-memory foreground admission once the turn reaches a terminal phase."""
    if runtime is None or not context_key or not turn_id:
        return
    owner_key = (
        role_owner if isinstance(role_owner, tuple) and len(role_owner) == 3
        else _role_owner_key(role_owner) if role_owner is not None
        else None
    )
    with _INFLIGHT_LOCK:
        mapping = getattr(runtime, "_native_inflight_turns", None)
        if mapping:
            turns = mapping.get(context_key)
            if turns:
                turns.pop(turn_id, None)
                if not turns:
                    mapping.pop(context_key, None)
        role_map = getattr(runtime, "_native_inflight_role_turns", None)
        if role_map:
            if owner_key is not None:
                rturns = role_map.get(owner_key)
                if rturns:
                    rturns.pop((context_key, turn_id), None)
                    if not rturns:
                        role_map.pop(owner_key, None)
            else:
                pair = (context_key, turn_id)
                for rk in list(role_map):
                    rturns = role_map.get(rk)
                    if rturns and pair in rturns:
                        rturns.pop(pair, None)
                        if not rturns:
                            role_map.pop(rk, None)


def clear_inflight_turns(runtime):
    """Clear all in-memory foreground admissions for one runtime (shutdown/recovery)."""
    if runtime is None:
        return
    with _INFLIGHT_LOCK:
        mapping = getattr(runtime, "_native_inflight_turns", None)
        if mapping:
            mapping.clear()
        role_map = getattr(runtime, "_native_inflight_role_turns", None)
        if role_map:
            role_map.clear()


def has_inflight_turn_for_role(runtime, context):
    """True while any private or group turn for this role is admitted in memory."""
    owner_key = _role_owner_key(context)
    if runtime is None or owner_key is None:
        return False
    now = time.monotonic()
    with _INFLIGHT_LOCK:
        role_map = getattr(runtime, "_native_inflight_role_turns", None)
        if not role_map:
            return False
        turns = role_map.get(owner_key)
        if not turns:
            return False
        expired = [key for key, deadline in turns.items() if deadline <= now]
        for key in expired:
            turns.pop(key, None)
        if not turns:
            role_map.pop(owner_key, None)
            return False
        return True


def has_inflight_turn(runtime, context_key):
    """True while an admitted foreground turn has not yet reached a terminal phase."""
    if runtime is None or not context_key:
        return False
    now = time.monotonic()
    with _INFLIGHT_LOCK:
        mapping = getattr(runtime, "_native_inflight_turns", None)
        if not mapping:
            return False
        turns = mapping.get(context_key)
        if not turns:
            return False
        expired = [tid for tid, deadline in turns.items() if deadline <= now]
        for tid in expired:
            turns.pop(tid, None)
        if not turns:
            mapping.pop(context_key, None)
            return False
        return True


def note_private_window_input(runtime, window, at):
    """Observe the trusted native window before debounce or database capture."""
    with _INFLIGHT_LOCK:
        windows = getattr(runtime, "_private_window_inputs", None)
        if windows is None:
            windows = runtime._private_window_inputs = OrderedDict()
        previous, wake = windows.pop(window, (None, None))
        windows[window] = (max(previous, at) if previous is not None else at, None)
        if len(windows) > 4096:
            windows.popitem(last=False)
    if wake is not None:
        wake.set()


def _private_window(scope):
    return scope.platform, scope.account_id, scope.bot_id, scope.session_id


def watch_private_window_input(runtime, scope):
    """Share a signal between native sends waiting in the same private window."""
    window = _private_window(scope)
    with _INFLIGHT_LOCK:
        windows = getattr(runtime, "_private_window_inputs", None)
        if windows is None:
            windows = runtime._private_window_inputs = OrderedDict()
        previous, wake = windows.pop(window, (None, None))
        if wake is None:
            wake = asyncio.Event()
        windows[window] = (previous, wake)
        if len(windows) > 4096:
            windows.popitem(last=False)
    return wake


def private_window_input_after(runtime, scope, at):
    if scope.kind.value != "private":
        return False
    with _INFLIGHT_LOCK:
        windows = getattr(runtime, "_private_window_inputs", {})
        previous, _ = windows.get(_private_window(scope), (None, None))
    return previous is not None and previous > at


def turns_available(runtime):
    return table_exists(runtime, TABLE)


def project(row, runtime=None):
    if row is None:
        return None
    data = dict(row)
    if "context_json" in data:
        data["context_json"] = resolve_context_json(runtime, data["context_json"])
    if "role_instruction" in data:
        data["role_instruction"] = resolve_role_instruction(runtime, data["role_instruction"])
    return {**data, "batch_id": row["turn_id"], "origin_key": row["context_key"],
            "created_at": row["observed_at"], "execution_path": "astrbot_core",
            "flow_state": "complete" if row["generation_state"] == "completed" else row["generation_state"],
            "state": "ready" if row["generation_state"] == "completed" else row["generation_state"]}


def latest(runtime, context_key):
    if not turns_available(runtime):
        return None
    return project(runtime.read_one("""SELECT * FROM conversation_native_turns
        WHERE context_key = ? AND generation_state != 'absorbed'
        ORDER BY observed_at DESC, rowid DESC LIMIT 1""", (context_key,)), runtime=runtime)


_NATIVE_TURN_TABLES = frozenset({"conversation_native_turns"})
_NATIVE_SCOPE_TABLES = frozenset({
    "conversation_native_turns",
    "conversation_contexts",
    "role_instruction_blobs",
})


def _load_latest_scope(runtime, scope_params):
    hashes = matching_context_hashes(
        runtime,
        """json_extract(context_json, '$.audience.scope.installation_id') = ?
           AND json_extract(context_json, '$.audience.scope.platform') = ?
           AND json_extract(context_json, '$.audience.scope.kind') = ?
           AND json_extract(context_json, '$.audience.scope.native_scope_id') = ?
           AND json_extract(context_json, '$.audience.scope.bot_id') = ?
           AND json_extract(context_json, '$.audience.scope.account_id') = ?
           AND json_extract(context_json, '$.audience.scope.session_id') = ?""",
        scope_params,
    )
    if hashes:
        best_row = None
        for start in range(0, len(hashes), 400):
            chunk = hashes[start:start + 400]
            marks = ",".join("?" for _ in chunk)
            candidate = runtime.read_one(
                f"""SELECT rowid AS _rid, * FROM conversation_native_turns
                    WHERE context_hash IN ({marks}) AND generation_state != 'absorbed'
                    ORDER BY observed_at DESC, rowid DESC LIMIT 1""",
                chunk,
            )
            if candidate is not None and (
                best_row is None
                or (candidate["observed_at"], candidate["_rid"]) > (best_row["observed_at"], best_row["_rid"])
            ):
                best_row = candidate
        if best_row is not None:
            data = dict(best_row)
            data.pop("_rid", None)
            return project(data, runtime=runtime)
    return project(runtime.read_one("""SELECT * FROM conversation_native_turns
        WHERE generation_state != 'absorbed'
          AND json_extract(context_json, '$.audience.scope.installation_id') = ?
          AND json_extract(context_json, '$.audience.scope.platform') = ?
          AND json_extract(context_json, '$.audience.scope.kind') = ?
          AND json_extract(context_json, '$.audience.scope.native_scope_id') = ?
          AND json_extract(context_json, '$.audience.scope.bot_id') = ?
          AND json_extract(context_json, '$.audience.scope.account_id') = ?
          AND json_extract(context_json, '$.audience.scope.session_id') = ?
        ORDER BY observed_at DESC, rowid DESC LIMIT 1""", scope_params), runtime=runtime)


def latest_scope(runtime, scope):
    if not turns_available(runtime):
        return None
    scope_params = (
        scope.installation_id,
        scope.platform,
        scope.kind.value,
        scope.native_scope_id,
        scope.bot_id,
        scope.account_id,
        scope.session_id,
    )
    cached = cached_read(
        runtime,
        ("native_turns.latest_scope", scope_params),
        _NATIVE_SCOPE_TABLES,
        lambda: _load_latest_scope(runtime, scope_params),
    )
    return dict(cached) if cached is not None else None


def latest_input(runtime, context_key):
    """Newest completed turn for this context that still has an input.

    A text-less native message (image, sticker, video) is admitted as a turn
    with ``input_observation_id = NULL``. Automatic contact must not stay frozen
    on that turn until the user happens to send text again, so it anchors to the
    newest turn that can still prove an authenticated input.
    """
    if not turns_available(runtime):
        return None
    return project(runtime.read_one("""SELECT * FROM conversation_native_turns
        WHERE context_key = ? AND input_observation_id IS NOT NULL
          AND input_observation_id <> ''
          AND generation_state = 'completed' AND trim(role_instruction) <> ''
        ORDER BY observed_at DESC, rowid DESC LIMIT 1""", (context_key,)), runtime=runtime)


def context_rows(runtime, *, kind=None, open_only=False):
    """The newest turn of every context, optionally only while it is still open.

    ``open_only`` exists because a caller that acts only on in-flight turns must
    not pay for a latest-per-context answer over the whole table: restricting the
    outer scan to the open phases leaves a handful of rows, and
    ``conversation_native_open_turn_idx`` serves that filter without reading a
    finished turn. The predicate is the same question in both spellings — a row is
    the newest of its context exactly when no newer row shares its ``context_key``
    — so filtering first and filtering after the probe return the same turns.

    The phases are written as literals on purpose: SQLite only applies a partial
    index when the statement provably implies the index predicate, and a bound
    parameter cannot be proven. ``OPEN_TURN_STATES`` is the single source for both
    spellings.
    """
    if not turns_available(runtime):
        return ()
    if open_only:
        phases = ", ".join(f"'{state}'" for state in OPEN_TURN_STATES)
        where = f"WHERE n.generation_state IN ({phases}) AND "
        parameters: tuple[object, ...] = ()
        if kind:
            where += "n.scope_kind = ? AND "
            parameters = (kind,)
        rows = runtime.read_all("SELECT n.* FROM conversation_native_turns n " + where + """
            NOT EXISTS (SELECT 1 FROM conversation_native_turns newer
                WHERE newer.context_key = n.context_key
                AND (newer.observed_at, newer.rowid) > (n.observed_at, n.rowid))
            ORDER BY n.observed_at DESC, n.rowid DESC""", parameters)
        resolved = resolve_rows_context(runtime, rows, resolve_role=True)
        return tuple(project(row, runtime=runtime) for row in resolved)
    # Full latest-turn-per-context reads (e.g. expression review over groups)
    # jump across distinct context_keys via a loose index scan on
    # conversation_native_turn_context_recent_idx instead of scanning the full
    # table and its large role_instruction/context_json blobs.
    kind_filter = ""
    parameters = ()
    if kind:
        kind_filter = " AND n.scope_kind = ?"
        parameters = (kind,)
    rows = runtime.read_all("""WITH RECURSIVE keys(k) AS (
            SELECT MIN(context_key) FROM conversation_native_turns
            UNION ALL
            SELECT (SELECT MIN(t.context_key) FROM conversation_native_turns t WHERE t.context_key > keys.k)
            FROM keys WHERE keys.k IS NOT NULL
        )
        SELECT n.* FROM conversation_native_turns n
        WHERE n.rowid IN (
            SELECT (SELECT t.rowid FROM conversation_native_turns t
                    WHERE t.context_key = keys.k
                    ORDER BY t.observed_at DESC, t.rowid DESC LIMIT 1)
            FROM keys WHERE keys.k IS NOT NULL
        )""" + kind_filter + " ORDER BY n.observed_at DESC, n.rowid DESC", parameters)
    resolved = resolve_rows_context(runtime, rows, resolve_role=True)
    return tuple(project(row, runtime=runtime) for row in resolved)


def latest_role_contexts(runtime, *, kind, limit=8):
    """Newest ``context_json`` per distinct role binding of one scope kind.

    Uses a loose index scan over the materialized covering index
    ``idx_native_turns_kind_role_obs(scope_kind, role_binding_key, observed_at)``
    so group and private discovery never scan table pages or large
    ``role_instruction`` blobs, and never shadow ``conversation_native_open_turn_idx``.
    """
    if not turns_available(runtime) or (limit is not None and limit <= 0):
        return ()
    # The dashboard needs all distinct bindings, including quiet groups outside
    # the scheduler's most recent discovery batch.
    if limit is None:
        limit = -1
    rows = runtime.read_all("""WITH RECURSIVE roles(rb) AS (
            SELECT MIN(role_binding_key)
            FROM conversation_native_turns
            WHERE scope_kind = ? AND role_binding_key > ''
            UNION ALL
            SELECT (
                SELECT MIN(t.role_binding_key)
                FROM conversation_native_turns t
                WHERE t.scope_kind = ?
                  AND t.role_binding_key > roles.rb
            )
            FROM roles WHERE roles.rb IS NOT NULL
        ),
        top_roles(rid, obs) AS (
            SELECT (
                SELECT t.rowid FROM conversation_native_turns t
                WHERE t.scope_kind = ?
                  AND t.role_binding_key = roles.rb
                ORDER BY t.observed_at DESC, t.rowid DESC LIMIT 1
            ) AS rid,
            (
                SELECT t.observed_at FROM conversation_native_turns t
                WHERE t.scope_kind = ?
                  AND t.role_binding_key = roles.rb
                ORDER BY t.observed_at DESC, t.rowid DESC LIMIT 1
            ) AS obs
            FROM roles WHERE roles.rb IS NOT NULL
            ORDER BY obs DESC, rid DESC LIMIT ?
        )
        SELECT n.context_json
        FROM top_roles l
        JOIN conversation_native_turns n ON n.rowid = l.rid
        ORDER BY l.obs DESC, l.rid DESC""", (kind, kind, kind, kind, limit))
    return resolve_rows_context(runtime, rows)


def has_open_turn(runtime, context_key, *, scope_kind=None, after=None, prepared_after=None):
    """True when an open turn for this context advanced after the given cutoff."""
    if not turns_available(runtime):
        return False

    def _load():
        if scope_kind:
            row = runtime.read_one(
                """SELECT
                       MAX(CASE WHEN generation_state = 'running' THEN phase_at END) AS running_at,
                       MAX(CASE WHEN generation_state = 'prepared' THEN phase_at END) AS prepared_at
                   FROM conversation_native_turns
                   WHERE scope_kind = ? AND context_key = ?
                     AND generation_state IN ('prepared', 'running')""",
                (scope_kind, context_key),
            )
        else:
            row = runtime.read_one(
                """SELECT
                       MAX(CASE WHEN generation_state = 'running' THEN phase_at END) AS running_at,
                       MAX(CASE WHEN generation_state = 'prepared' THEN phase_at END) AS prepared_at
                   FROM conversation_native_turns
                   WHERE context_key = ?
                     AND generation_state IN ('prepared', 'running')""",
                (context_key,),
            )
        if row is None:
            return (None, None)
        return (row["running_at"], row["prepared_at"])

    running_at, prepared_at = cached_read(
        runtime,
        ("native_turns.has_open_turn", scope_kind or "", context_key),
        _NATIVE_TURN_TABLES,
        _load,
    )
    if running_at and (after is None or running_at > after):
        return True
    effective_prepared_after = prepared_after if prepared_after is not None else after
    return bool(prepared_at and (effective_prepared_after is None or prepared_at > effective_prepared_after))


def latest_turn_activity(runtime, context_key, *, end=None, after=None):
    """Newest native turn activity (including media turns and absorbed follow-ups)."""
    if not turns_available(runtime):
        return None
    clauses = ["context_key = ?"]
    params = [context_key]
    if end is not None:
        clauses.append("observed_at <= ?")
        params.append(end)
    if after is not None:
        clauses.append("observed_at >= ?")
        params.append(after)
    return runtime.read_one(
        f"""SELECT turn_id, input_observation_id, observed_at, phase_at, last_sent_at, generation_state
            FROM conversation_native_turns
            WHERE {' AND '.join(clauses)}
            ORDER BY observed_at DESC, rowid DESC LIMIT 1""",
        tuple(params),
    )


def latest_assistant_reply_at(runtime, context_key, *, end=None):
    """Latest confirmed assistant reply timestamp for this context, or None."""
    if not table_exists(runtime, "conversation_native_observations"):
        return None
    clauses = [
        "context_key = ?",
        "kind = 'assistant'",
        "delivery_state = 'send_returned'",
    ]
    params = [context_key]
    if end is not None:
        clauses.append("effective_at <= ?")
        params.append(end)
    row = runtime.read_one(
        f"""SELECT effective_at FROM conversation_native_observations
            WHERE {' AND '.join(clauses)}
            ORDER BY effective_at DESC, rowid DESC LIMIT 1""",
        tuple(params),
    )
    if row is None or not row["effective_at"]:
        return None
    try:
        return datetime.fromisoformat(row["effective_at"])
    except ValueError:
        return None


def open_turn_cutoff(at, *, state=None):
    ttl = _PREPARED_TURN_TTL_SECONDS if state == "prepared" else _INFLIGHT_TTL_SECONDS
    return stamp(at - timedelta(seconds=ttl))


def has_open_turn_for_role(runtime, context, *, after=None, prepared_after=None):
    """True when ANY private or group native turn for this role is still prepared or running.

    Scans only open rows via ``conversation_native_open_turn_idx`` (typically 0-3 rows)
    so background maintenance never commits mid-group-turn or mid-private-turn, while
    respecting the open-turn staleness cutoff when ``after`` is supplied.
    """
    owner_key = _role_owner_key(context)
    if owner_key is None or not turns_available(runtime):
        return False

    def _load():
        rows = runtime.read_all(
            """SELECT context_json, role_binding_key, generation_state, phase_at
               FROM conversation_native_turns
               WHERE generation_state IN ('prepared', 'running')""",
            (),
        )
        latest_running = None
        latest_prepared = None
        for row in rows:
            candidate = _role_owner_from_json(row["role_binding_key"])
            if candidate is None:
                candidate = _role_owner_from_json(resolve_context_json(runtime, row["context_json"]))
            if candidate == owner_key:
                phase_at = row["phase_at"] or ""
                if row["generation_state"] == "prepared":
                    if latest_prepared is None or phase_at > latest_prepared:
                        latest_prepared = phase_at
                else:
                    if latest_running is None or phase_at > latest_running:
                        latest_running = phase_at
        return (latest_running, latest_prepared)

    running_at, prepared_at = cached_read(
        runtime,
        ("native_turns.has_open_turn_for_role", owner_key),
        _NATIVE_SCOPE_TABLES,
        _load,
    )
    if running_at is not None and (after is None or (running_at and running_at > after)):
        return True
    effective_prepared_after = prepared_after if prepared_after is not None else after
    return bool(prepared_at is not None
                and (effective_prepared_after is None or (prepared_at and prepared_at > effective_prepared_after)))


def _reconcile_inflight_turns(runtime, context_key):
    """Drop in-memory inflight entries whose persisted native turn already reached a terminal phase."""
    if runtime is None or not context_key or not turns_available(runtime):
        return
    with _INFLIGHT_LOCK:
        mapping = getattr(runtime, "_native_inflight_turns", None)
        turn_ids = tuple((mapping.get(context_key) or {}).keys()) if mapping else ()
    if not turn_ids:
        return
    marks = ",".join("?" for _ in turn_ids)
    rows = runtime.read_all(
        f"SELECT turn_id, generation_state FROM conversation_native_turns WHERE turn_id IN ({marks})",
        turn_ids,
    )
    for row in rows:
        if row["generation_state"] in TERMINAL_TURN_STATES:
            end_inflight_turn(runtime, context_key, row["turn_id"])


def _reconcile_inflight_role_turns(runtime, context):
    """Drop role-wide in-memory inflight entries whose persisted turn already reached a terminal phase."""
    owner_key = _role_owner_key(context)
    if runtime is None or owner_key is None or not turns_available(runtime):
        return
    with _INFLIGHT_LOCK:
        role_map = getattr(runtime, "_native_inflight_role_turns", None)
        pairs = tuple((role_map.get(owner_key) or {}).keys()) if role_map else ()
    if not pairs:
        return
    turn_ids = tuple({turn_id for _, turn_id in pairs})
    marks = ",".join("?" for _ in turn_ids)
    rows = runtime.read_all(
        f"SELECT turn_id, generation_state FROM conversation_native_turns WHERE turn_id IN ({marks})",
        turn_ids,
    )
    terminal_ids = {row["turn_id"] for row in rows if row["generation_state"] in TERMINAL_TURN_STATES}
    for ctx_key, turn_id in pairs:
        if turn_id in terminal_ids:
            end_inflight_turn(runtime, ctx_key, turn_id, role_owner=owner_key)


def foreground_busy(runtime, context, *, at=None, role_wide=False):
    if has_inflight_turn(runtime, context.key):
        _reconcile_inflight_turns(runtime, context.key)
        if has_inflight_turn(runtime, context.key):
            return True
    if role_wide and has_inflight_turn_for_role(runtime, context):
        _reconcile_inflight_role_turns(runtime, context)
        if has_inflight_turn_for_role(runtime, context):
            return True
    cutoff = open_turn_cutoff(at) if at is not None else None
    prepared_cutoff = open_turn_cutoff(at, state="prepared") if at is not None else None
    if has_open_turn(
        runtime,
        context.key,
        scope_kind=context.scope.kind.value,
        after=cutoff,
        prepared_after=prepared_cutoff,
    ):
        return True
    if role_wide and has_open_turn_for_role(runtime, context, after=cutoff, prepared_after=prepared_cutoff):
        return True
    row = latest_scope(runtime, context.scope)
    if row is None or row["generation_state"] not in OPEN_TURN_STATES:
        return False
    row_cutoff = prepared_cutoff if row["generation_state"] == "prepared" else cutoff
    return bool(row_cutoff is None or row["phase_at"] > row_cutoff)


def input_event(messages, row, at):
    from .native_observations import validate_observation

    context = TaskContext.restore(json.loads(resolve_context_json(messages.runtime, row["context_json"])))
    original = messages.runtime.read_one("SELECT * FROM conversation_native_observations WHERE observation_id = ?",
                                         (row["input_observation_id"],))
    if original is None or original["kind"] != "input" or original["turn_id"] != row["turn_id"]:
        raise TaskError("native_turn_input_unavailable", "the native turn has no original authenticated input")
    reference = source_from_document(json.loads(original["source_json"]))
    validate_observation(messages.runtime, original, context, reference)
    if not source_current(messages.runtime, reference):
        raise TaskError("conversation_context_reset", "the native turn precedes this window's reset")
    record = messages._read_source(reference, context, "text", at)
    if record.content_hash != original["content_hash"] or reference.issued_at > at:
        raise TaskError("native_turn_input_changed", "the native input no longer matches its source")
    return InboundConversationEvent(original["event_id"], context.actor.principal, context.scope, reference,
                                    "text", record.content_hash, datetime.fromisoformat(original["observed_at"]))


class NativeConversationTurns:
    def __init__(self, runtime):
        self.runtime = runtime
        ensure_native_conversation_schema(runtime)

    def interrupt_open(self, *, at):
        """Close runs whose host runner disappeared; never retry model or send."""
        clear_inflight_turns(self.runtime)
        stamped_at = stamp(at)
        with self.runtime.transaction() as connection:
            completed = connection.execute("""UPDATE conversation_native_turns
                SET generation_state = 'completed', phase_at = ?
                WHERE generation_state IN ('prepared', 'running')
                  AND last_sent_at IS NOT NULL AND trim(last_sent_at) <> ''""", (stamped_at,)).rowcount
            failed = connection.execute("""UPDATE conversation_native_turns
                SET generation_state = 'failed', phase_at = ?
                WHERE generation_state IN ('prepared', 'running')""", (stamped_at,)).rowcount
            return completed + failed

    def admit(self, context, native_input, turn_id, input_reference):
        at = stamp(native_input.at)
        scope_kind = context.scope.kind.value
        role_binding_key = encode(context.role_binding)
        raw_context_json = encode(context)
        with self.runtime.transaction() as connection:
            existing = connection.execute("SELECT * FROM conversation_native_turns WHERE turn_id = ?", (turn_id,)).fetchone()
            if existing is not None and (existing["context_key"] != context.key
                    or not role_instruction_matches(connection, existing["role_instruction"], native_input.instruction)):
                raise TaskError("native_turn_conflict", "the admitted native turn changed")
            stored_ctx, ctx_hash = store_context_json(
                connection,
                raw_context_json,
                context_key=context.key,
                scope_kind=scope_kind,
                role_binding_key=role_binding_key,
                created_at=at,
            )
            stored_role = store_role_instruction(connection, native_input.instruction, created_at=at)
            connection.execute("""INSERT INTO conversation_native_turns
                (turn_id, context_key, context_json, role_instruction, input_observation_id,
                 observed_at, generation_state, phase_at, last_sent_at, scope_kind, role_binding_key, context_hash)
                VALUES (?, ?, ?, ?, ?, ?, 'prepared', ?, NULL, ?, ?, ?)
                ON CONFLICT(turn_id) DO UPDATE SET input_observation_id = excluded.input_observation_id""",
                (turn_id, context.key, stored_ctx, stored_role,
                 input_reference.source_id if input_reference is not None else None, at, at,
                 scope_kind, role_binding_key, ctx_hash))
            if scope_kind == "private" and table_exists(self.runtime, "agenda_reminder_followups"):
                connection.execute(
                    """UPDATE agenda_reminder_followups
                       SET state = 'cancelled_by_reply', next_followup_at = NULL, updated_at = ?
                       WHERE scope_key = ? AND state = 'active' AND last_reminded_at < ?""",
                    (at, context.scope.key, at),
                )

    def mark(self, prepared, state, *, at):
        if state not in VALID_TURN_STATES:
            raise ValueError("invalid native generation phase")
        context, turn_id = prepared["context"], prepared["turn_id"]
        observed = getattr(prepared.get("native_input"), "at", at)
        stamped_observed = stamp(observed)
        stamped_at = stamp(at)
        scope_kind = context.scope.kind.value
        role_binding_key = encode(context.role_binding)
        raw_context_json = encode(context)
        with self.runtime.transaction() as connection:
            current = connection.execute("SELECT * FROM conversation_native_turns WHERE turn_id = ?", (turn_id,)).fetchone()
            if current is not None and (current["context_key"] != context.key
                    or not role_instruction_matches(connection, current["role_instruction"], prepared["instruction"])):
                raise TaskError("native_turn_conflict", "the admitted native turn changed")
            if current is not None and (current["phase_at"] > stamped_at
                    or current["generation_state"] in TERMINAL_TURN_STATES and state in OPEN_TURN_STATES):
                if state in TERMINAL_TURN_STATES:
                    end_inflight_turn(self.runtime, context.key, turn_id)
                return
            stored_ctx, ctx_hash = store_context_json(
                connection,
                raw_context_json,
                context_key=context.key,
                scope_kind=scope_kind,
                role_binding_key=role_binding_key,
                created_at=stamped_observed,
            )
            stored_role = store_role_instruction(connection, prepared["instruction"], created_at=stamped_observed)
            connection.execute("""INSERT INTO conversation_native_turns
                (turn_id, context_key, context_json, role_instruction, input_observation_id,
                 observed_at, generation_state, phase_at, last_sent_at, scope_kind, role_binding_key, context_hash)
                VALUES (?, ?, ?, ?, NULL, ?, ?, ?, NULL, ?, ?, ?)
                ON CONFLICT(turn_id) DO UPDATE SET generation_state = excluded.generation_state, phase_at = excluded.phase_at""",
                (turn_id, context.key, stored_ctx, stored_role, stamped_observed, state, stamped_at,
                 scope_kind, role_binding_key, ctx_hash))
        if state in TERMINAL_TURN_STATES:
            end_inflight_turn(self.runtime, context.key, turn_id)

    def sent(self, turn_id, observed_at, *, observation_id=None):
        stamped = stamp(observed_at)
        closed_context_key = None
        with self.runtime.transaction() as connection:
            if observation_id is not None:
                connection.execute("""INSERT INTO conversation_native_sends(observation_id, turn_id, sent_at)
                    VALUES (?, ?, ?) ON CONFLICT(observation_id) DO NOTHING""", (observation_id, turn_id, stamped))
            row = connection.execute(
                """SELECT context_key, generation_state FROM conversation_native_turns WHERE turn_id = ?""",
                (turn_id,),
            ).fetchone()
            if row is not None and row["generation_state"] == "prepared":
                closed_context_key = row["context_key"]
            connection.execute("""UPDATE conversation_native_turns
                SET last_sent_at = MAX(COALESCE(last_sent_at, ''), ?),
                    generation_state = CASE WHEN generation_state = 'prepared' THEN 'completed' ELSE generation_state END,
                    phase_at = CASE WHEN generation_state = 'prepared' THEN MAX(COALESCE(phase_at, ''), ?) ELSE phase_at END
                WHERE turn_id = ?""", (stamped, stamped, turn_id))
        if closed_context_key:
            end_inflight_turn(self.runtime, closed_context_key, turn_id)

    def latest(self, context_key):
        return latest(self.runtime, context_key)

    def contexts(self, *, kind=None, open_only=False):
        return context_rows(self.runtime, kind=kind, open_only=open_only)


def _private_role_context_hashes(runtime, context) -> tuple[str, ...]:
    owner = _role_owner_key(context)
    if owner is None:
        return ()
    inst, bot, role_id = owner
    return matching_context_hashes(
        runtime,
        """scope_kind = 'private'
           AND json_extract(context_json, '$.role_binding.role.subject_id') = ?
           AND json_extract(context_json, '$.role_binding.scope.bot_id') = ?
           AND json_extract(context_json, '$.role_binding.scope.installation_id') = ?""",
        (role_id, bot, inst),
    )


def has_open_private_turn_for_role(runtime, context, *, at: datetime) -> bool:
    """True when any private native turn for this role is currently prepared or running."""
    if runtime is None or not turns_available(runtime):
        return False
    owner_key = _role_owner_key(context)
    if owner_key is None:
        return False
    running_cutoff = open_turn_cutoff(at)
    prepared_cutoff = open_turn_cutoff(at, state="prepared")
    hashes = _private_role_context_hashes(runtime, context)
    if hashes:
        for start in range(0, len(hashes), 400):
            chunk = hashes[start:start + 400]
            marks = ",".join("?" for _ in chunk)
            rows = runtime.read_all(
                f"""SELECT generation_state, phase_at
                    FROM conversation_native_turns
                    WHERE context_hash IN ({marks})
                      AND scope_kind = 'private'
                      AND generation_state IN ('prepared', 'running')""",
                chunk,
            )
            for row in rows:
                phase_at = row["phase_at"] or ""
                cutoff = prepared_cutoff if row["generation_state"] == "prepared" else running_cutoff
                if phase_at > cutoff:
                    return True
    if not has_unhashed_context_rows(runtime, "conversation_native_turns"):
        return False
    rows = runtime.read_all(
        """SELECT context_json, role_binding_key, generation_state, phase_at
           FROM conversation_native_turns
           WHERE scope_kind = 'private'
             AND generation_state IN ('prepared', 'running')
             AND (context_hash = '' OR context_hash IS NULL)""",
        (),
    )
    for row in rows:
        candidate = _role_owner_from_json(row["role_binding_key"])
        if candidate is None:
            candidate = _role_owner_from_json(resolve_context_json(runtime, row["context_json"]))
        if candidate != owner_key:
            continue
        phase_at = row["phase_at"] or ""
        cutoff = prepared_cutoff if row["generation_state"] == "prepared" else running_cutoff
        if phase_at > cutoff:
            return True
    return False


def has_recent_private_turn_for_role(
    runtime,
    context,
    *,
    cutoff_at: datetime,
    now_at: datetime,
    lookback_hours: int = 2,
) -> bool:
    """True when any private native turn for this role was active in ``[cutoff_at, now_at]``.

    Uses indexed ``context_key`` / ``context_hash`` existence lookups bounded by
    ``lookback_hours`` with ``SELECT 1 ... LIMIT 1`` (zero full-history scan, zero
    ``USE TEMP B-TREE``, and zero shadowing by newer failed/aborted turns). Skips the
    legacy unhashed fallback in O(1) via ``has_unhashed_context_rows``.
    """
    if runtime is None or not turns_available(runtime):
        return False
    owner_key = _role_owner_key(context)
    if owner_key is None:
        return False
    cutoff_s = stamp(cutoff_at)
    now_s = stamp(now_at)
    lookback_s = stamp(cutoff_at - timedelta(hours=max(1, int(lookback_hours))))

    def _row_recent(row) -> bool:
        for field in ("last_sent_at", "phase_at", "observed_at"):
            ts = row[field] or ""
            if cutoff_s <= ts <= now_s:
                return True
        return False

    scope_kind_val = getattr(getattr(getattr(context, "scope", None), "kind", None), "value", None)
    if scope_kind_val == "private":
        direct_rows = runtime.read_all(
            """SELECT 1
               FROM conversation_native_turns
               WHERE context_key = ?
                 AND scope_kind = 'private'
                 AND observed_at >= ? AND observed_at <= ?
                 AND (
                   (last_sent_at >= ? AND last_sent_at <= ?)
                   OR (phase_at >= ? AND phase_at <= ?)
                   OR (observed_at >= ? AND observed_at <= ?)
                 )
               LIMIT 1""",
            (context.key, lookback_s, now_s, cutoff_s, now_s, cutoff_s, now_s, cutoff_s, now_s),
        )
        if direct_rows:
            return True

    hashes = _private_role_context_hashes(runtime, context)
    if hashes:
        for start in range(0, len(hashes), 400):
            chunk = hashes[start:start + 400]
            marks = ",".join("?" for _ in chunk)
            rows = runtime.read_all(
                f"""SELECT 1
                    FROM conversation_native_turns
                    WHERE context_hash IN ({marks})
                      AND scope_kind = 'private'
                      AND observed_at >= ? AND observed_at <= ?
                      AND (
                        (last_sent_at >= ? AND last_sent_at <= ?)
                        OR (phase_at >= ? AND phase_at <= ?)
                        OR (observed_at >= ? AND observed_at <= ?)
                      )
                    LIMIT 1""",
                (*chunk, lookback_s, now_s, cutoff_s, now_s, cutoff_s, now_s, cutoff_s, now_s),
            )
            if rows:
                return True

    if not has_unhashed_context_rows(runtime, "conversation_native_turns"):
        return False

    for hash_predicate in ("context_hash = ''", "context_hash IS NULL"):
        legacy_rows = runtime.read_all(
            f"""SELECT scope_kind, observed_at, phase_at, last_sent_at, role_binding_key, context_json
                FROM conversation_native_turns
                WHERE {hash_predicate}
                  AND observed_at >= ? AND observed_at <= ?""",
            (lookback_s, now_s),
        )
        for row in legacy_rows:
            if row["scope_kind"] and row["scope_kind"] != "private":
                continue
            candidate = _role_owner_from_json(row["role_binding_key"])
            if candidate is None:
                candidate = _role_owner_from_json(resolve_context_json(runtime, row["context_json"]))
            if candidate != owner_key:
                continue
            if _row_recent(row):
                return True
    return False
