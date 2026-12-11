"""Idempotent recovery, retry backoff, and user-visible dispatch notice storage for reminders.

Keeps frozen V19/V69 migration fingerprints untouched by managing lightweight
auxiliary tables on demand, mirroring ``proactive/reminder_events.py``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Iterable

from companion_v2.execution.models import stamp
from companion_v2.foundation.refs import ScopeKind, normalize_utc
from companion_v2.storage.runtime import StorageRuntime, table_exists

from .models import AgendaTarget, Reminder


logger = logging.getLogger(__name__)

ATTEMPTS_TABLE = "agenda_dispatch_attempts"
NOTICES_TABLE = "agenda_dispatch_notices"
VALID_NOTICE_KINDS = frozenset({"missed_deadline", "missed_quiet_hours", "delivery_failed", "blocked"})
MAX_PENDING_NOTICES_PER_TURN = 2

REMINDER_NOTICE_INSTRUCTION = (
    "以下是近期未能按时送达用户的私聊提醒事实记录（仅本轮按需提供一次）。"
    "若当前聊天语境自然合适，请按角色自然口吻顺口补提一句刚才耽搁或没能按时提醒到这件事；"
    "不要朗读系统字段或内部原因码，不要编造已送达，本轮之后无需反复提起。"
)

_REASON_LABELS = {
    "task_registered": "已提交后台发送队列",
    "persona_voiced": "已交给角色自然口吻提醒",
    "persona_voice_fallback": "拟人语音受阻，已降级为常规提醒发送",
    "missed_deadline": "因离线或系统停机超过提醒补发时间窗而未能送达",
    "missed_quiet_hours": "原定白天提醒在深夜安静时段未打扰补发",
    "missed_awaiting_memo_completion": "关联备忘尚未完成，本次周期已跳过",
    "role_binding_changed": "会话绑定的角色已切换或解绑，提醒已停止发送",
    "role_binding_missing": "会话当前未绑定有效角色，提醒已停止发送",
    "binding_rebound": "账号身份绑定已变更，提醒已停止发送",
    "authorization_revoked": "提醒投递权限已被撤销",
    "authorization_missing": "缺少提醒投递所需权限",
    "authorization_denied": "当前会话无权执行提醒投递",
    "task_queue_full": "后台任务队列持续繁忙，重试次数已耗尽",
    "task_lane_full": "后台执行通道繁忙，等待重试中",
    "proactive_lane_busy": "主动消息执行通道繁忙，等待重试中",
    "host_account_offline": "发送账号离线，暂无法投递提醒",
    "host_connection_changed": "宿主账号连接发生切换，暂无法投递提醒",
    "platform_circuit_open": "平台发送通道触发熔断保护，暂无法投递",
    "proactive_platform_cooldown": "平台发送通道处于熔断冷却期",
    "delivery_temporarily_unavailable": "外发通道暂时不可用",
    "attempt_budget_exhausted": "外发重试次数已耗尽仍未能送达",
    "not_sent": "消息发送接口拒绝或未能发出该提醒",
    "delivery_failed": "消息外发过程中出现异常，未能送达",
    "calendar_disabled": "日历能力已关闭，关联日程提醒已停止",
    "calendar_source_revoked": "关联日程来源已撤回，提醒已停止",
    "reminder_private_route_required": "提醒仅支持在原私聊会话中投递",
    "schedule_needs_resolution": "后续周期时间在目标时区中无法唯一解析",
    "schedule_out_of_range": "后续周期时间超出支持范围",
}

_SCHEMA_STATEMENTS = (
    f"""CREATE TABLE IF NOT EXISTS {ATTEMPTS_TABLE} (
        occurrence_id TEXT PRIMARY KEY NOT NULL REFERENCES agenda_occurrences(occurrence_id),
        attempt_count INTEGER NOT NULL CHECK(attempt_count > 0),
        first_failed_at TEXT NOT NULL,
        last_failed_at TEXT NOT NULL,
        next_retry_at TEXT NOT NULL,
        last_error_code TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    f"""CREATE INDEX IF NOT EXISTS {ATTEMPTS_TABLE}_retry_idx
        ON {ATTEMPTS_TABLE}(next_retry_at, occurrence_id)""",
    f"""CREATE TABLE IF NOT EXISTS {NOTICES_TABLE} (
        occurrence_id TEXT PRIMARY KEY NOT NULL REFERENCES agenda_occurrences(occurrence_id),
        reminder_id TEXT NOT NULL,
        scope_key TEXT NOT NULL,
        role_id TEXT NOT NULL,
        owner_id TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('missed_deadline', 'missed_quiet_hours', 'delivery_failed', 'blocked')),
        reason_code TEXT NOT NULL,
        due_at TEXT NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        surfaced_at TEXT
    )""",
    f"""CREATE INDEX IF NOT EXISTS {NOTICES_TABLE}_pending_idx
        ON {NOTICES_TABLE}(scope_key, role_id, owner_id, surfaced_at, expires_at)""",
)


def reason_label(reason_code: str | None) -> str:
    """Human-readable Chinese status summary for an internal dispatch reason code."""
    if not reason_code:
        return "等待到点提醒"
    return _REASON_LABELS.get(str(reason_code), "提醒派发状态异常，请查看详情或重新安排")


def ensure_agenda_recovery_schema(runtime: StorageRuntime) -> None:
    """Create retry-attempt and dispatch-notice side tables idempotently on demand."""
    if table_exists(runtime, ATTEMPTS_TABLE) and table_exists(runtime, NOTICES_TABLE):
        return
    with runtime.transaction() as connection:
        for statement in _SCHEMA_STATEMENTS:
            connection.execute(statement)


def get_retry_attempt(runtime: StorageRuntime, occurrence_id: str):
    if not table_exists(runtime, ATTEMPTS_TABLE):
        return None
    return runtime.read_one(
        f"SELECT * FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?",
        (occurrence_id,),
    )


def clear_retry_attempt(runtime: StorageRuntime, occurrence_id: str, *, connection=None) -> None:
    if not table_exists(runtime, ATTEMPTS_TABLE):
        return
    if connection is not None:
        connection.execute(f"DELETE FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?", (occurrence_id,))
        return
    with runtime.transaction() as tx:
        tx.execute(f"DELETE FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?", (occurrence_id,))


def record_retry_attempt(
    runtime: StorageRuntime,
    occurrence_id: str,
    *,
    error_code: str,
    now: datetime,
    backoff_seconds: tuple[int, ...],
    max_attempts: int,
    catchup_deadline: datetime,
) -> tuple[bool, int, datetime | None]:
    """Advance retry state for a transient dispatch failure.

    Returns ``(scheduled_retry, attempt_count, next_retry_at)``. When the retry
    budget is exhausted or the next retry would fall outside ``catchup_deadline``,
    any attempt row is cleaned up and ``(False, attempt_count, None)`` is returned.
    """
    ensure_agenda_recovery_schema(runtime)
    now = normalize_utc(now, field="retry failed timestamp")
    catchup_deadline = normalize_utc(catchup_deadline, field="catchup deadline")
    now_stamp = stamp(now)
    with runtime.transaction() as connection:
        existing = connection.execute(
            f"SELECT attempt_count, first_failed_at FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?",
            (occurrence_id,),
        ).fetchone()
        attempt_count = (int(existing["attempt_count"]) if existing is not None else 0) + 1
        first_failed_at = existing["first_failed_at"] if existing is not None else now_stamp
        if attempt_count >= max_attempts:
            connection.execute(f"DELETE FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?", (occurrence_id,))
            return False, attempt_count, None
        delay_index = min(attempt_count - 1, len(backoff_seconds) - 1)
        next_retry_at = now + timedelta(seconds=backoff_seconds[delay_index])
        if next_retry_at >= catchup_deadline:
            connection.execute(f"DELETE FROM {ATTEMPTS_TABLE} WHERE occurrence_id = ?", (occurrence_id,))
            return False, attempt_count, None
        connection.execute(
            f"""INSERT INTO {ATTEMPTS_TABLE}
                (occurrence_id, attempt_count, first_failed_at, last_failed_at,
                 next_retry_at, last_error_code, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(occurrence_id) DO UPDATE SET
                    attempt_count = excluded.attempt_count,
                    last_failed_at = excluded.last_failed_at,
                    next_retry_at = excluded.next_retry_at,
                    last_error_code = excluded.last_error_code,
                    updated_at = excluded.updated_at""",
            (occurrence_id, attempt_count, first_failed_at, now_stamp,
             stamp(next_retry_at), error_code, now_stamp),
        )
        return True, attempt_count, next_retry_at


def release_retry_hold_for_error(runtime: StorageRuntime, error_code: str, *, now: datetime) -> int:
    """Immediately wake occurrences deferred only by ``error_code`` (e.g. queue capacity freed)."""
    if not table_exists(runtime, ATTEMPTS_TABLE):
        return 0
    now_stamp = stamp(normalize_utc(now, field="retry wake timestamp"))
    with runtime.transaction() as connection:
        return connection.execute(
            f"""UPDATE {ATTEMPTS_TABLE}
                SET next_retry_at = ?, updated_at = ?
                WHERE last_error_code = ? AND next_retry_at > ?""",
            (now_stamp, now_stamp, error_code, now_stamp),
        ).rowcount


def earliest_retry_wake(runtime: StorageRuntime) -> datetime | None:
    if not table_exists(runtime, ATTEMPTS_TABLE):
        return None
    row = runtime.read_one(f"SELECT MIN(next_retry_at) AS next_at FROM {ATTEMPTS_TABLE}", ())
    if row is None or not row["next_at"]:
        return None
    return datetime.fromisoformat(row["next_at"])


def record_dispatch_notice(
    runtime: StorageRuntime,
    *,
    occurrence_id: str,
    reminder_id: str,
    target: AgendaTarget,
    kind: str,
    reason_code: str,
    due_at: datetime,
    now: datetime,
    ttl_seconds: int = 86400,
    connection=None,
) -> None:
    """Persist a bounded, scope+role+owner isolated user-visible failure/miss notice."""
    if kind not in VALID_NOTICE_KINDS:
        raise ValueError(f"unsupported reminder dispatch notice kind: {kind}")
    ensure_agenda_recovery_schema(runtime)
    now = normalize_utc(now, field="notice created time")
    due_at = normalize_utc(due_at, field="notice due time")
    now_stamp = stamp(now)
    expires_stamp = stamp(now + timedelta(seconds=max(60, int(ttl_seconds))))
    params = (
        occurrence_id,
        reminder_id,
        target.scope.key,
        target.role.subject_id,
        target.owner.subject_id,
        kind,
        str(reason_code or kind),
        stamp(due_at),
        now_stamp,
        expires_stamp,
    )

    def _write(conn) -> None:
        conn.execute(
            f"DELETE FROM {NOTICES_TABLE} WHERE expires_at <= ?",
            (now_stamp,),
        )
        conn.execute(
            f"""INSERT INTO {NOTICES_TABLE}
                (occurrence_id, reminder_id, scope_key, role_id, owner_id,
                 kind, reason_code, due_at, created_at, expires_at, surfaced_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                ON CONFLICT(occurrence_id) DO UPDATE SET
                    kind = excluded.kind,
                    reason_code = excluded.reason_code,
                    created_at = excluded.created_at,
                    expires_at = excluded.expires_at,
                    surfaced_at = NULL""",
            params,
        )

    if connection is not None:
        _write(connection)
        return
    with runtime.transaction() as tx:
        _write(tx)


def list_pending_notices(
    runtime: StorageRuntime,
    *,
    scope_key: str,
    role_id: str,
    owner_id: str,
    now: datetime,
    limit: int = MAX_PENDING_NOTICES_PER_TURN,
) -> tuple[dict, ...]:
    """Read unsurfaced, unexpired notices isolated strictly to ``(scope, role, owner)``."""
    if limit <= 0 or not table_exists(runtime, NOTICES_TABLE):
        return ()
    now_stamp = stamp(normalize_utc(now, field="notice query time"))
    rows = runtime.read_all(
        f"""SELECT occurrence_id, reminder_id, scope_key, role_id, owner_id,
                   kind, reason_code, due_at, created_at, expires_at
            FROM {NOTICES_TABLE}
            WHERE scope_key = ? AND role_id = ? AND owner_id = ?
              AND surfaced_at IS NULL AND expires_at > ?
            ORDER BY due_at DESC, created_at DESC
            LIMIT ?""",
        (scope_key, role_id, owner_id, now_stamp, limit),
    )
    return tuple(dict(row) for row in rows)


def list_notices_by_ids(
    runtime: StorageRuntime,
    occurrence_ids: Iterable[str],
    *,
    scope_key: str,
    role_id: str,
    owner_id: str,
) -> tuple[dict, ...]:
    """Read sealed notice rows by exact IDs while enforcing ``(scope, role, owner)`` isolation."""
    ids = tuple(dict.fromkeys(oid for oid in occurrence_ids if isinstance(oid, str) and oid))
    if not ids or not table_exists(runtime, NOTICES_TABLE):
        return ()
    marks = ",".join("?" for _ in ids)
    rows = runtime.read_all(
        f"""SELECT occurrence_id, reminder_id, scope_key, role_id, owner_id,
                   kind, reason_code, due_at, created_at, expires_at
            FROM {NOTICES_TABLE}
            WHERE scope_key = ? AND role_id = ? AND owner_id = ?
              AND occurrence_id IN ({marks})
            ORDER BY due_at DESC, created_at DESC""",
        (scope_key, role_id, owner_id, *ids),
    )
    return tuple(dict(row) for row in rows)


def mark_notices_surfaced(
    runtime: StorageRuntime,
    occurrence_ids: Iterable[str],
    *,
    now: datetime,
    connection=None,
) -> int:
    ids = tuple(dict.fromkeys(oid for oid in occurrence_ids if isinstance(oid, str) and oid))
    if not ids or not table_exists(runtime, NOTICES_TABLE):
        return 0
    now_stamp = stamp(normalize_utc(now, field="notice surfaced time"))
    marks = ",".join("?" for _ in ids)
    sql = f"""UPDATE {NOTICES_TABLE}
              SET surfaced_at = ?
              WHERE surfaced_at IS NULL AND occurrence_id IN ({marks})"""
    params = (now_stamp, *ids)
    if connection is not None:
        return connection.execute(sql, params).rowcount
    with runtime.transaction() as tx:
        return tx.execute(sql, params).rowcount


def format_late_static_message(
    reminder: Reminder,
    due_at: datetime,
    message: str,
    *,
    queued_at: datetime,
) -> str:
    """Deterministic honest prefix for Tier 2 late-catchup static reminders."""
    due_utc = normalize_utc(due_at, field="reminder due time")
    queued_utc = normalize_utc(queued_at, field="reminder queue time")
    late_minutes = max(1, int(round((queued_utc - due_utc).total_seconds() / 60.0)))
    local_due = due_utc.astimezone(reminder.schedule.zone()).strftime("%H:%M")
    return f"原定 {local_due} 的提醒（耽搁了约 {late_minutes} 分钟）：{message}"


def last_dispatch_summary(
    runtime: StorageRuntime,
    reminder_id: str,
    reminder_revision: int,
) -> dict | None:
    """Build read-only dispatch visibility metadata for ``reminder.list`` / ``reminder.read``."""
    latest_occ = runtime.read_one(
        """SELECT occurrence_id, sequence, due_at, state, updated_at
           FROM agenda_occurrences
           WHERE reminder_id = ? AND reminder_revision = ?
           ORDER BY sequence DESC LIMIT 1""",
        (reminder_id, reminder_revision),
    )
    if latest_occ is None:
        return None

    # Prefer the most recent occurrence that has an active retry attempt or recorded dispatch
    # so a recurring reminder's freshly-scheduled next period never masks a just-failed period.
    attempts_exist = table_exists(runtime, ATTEMPTS_TABLE)
    if attempts_exist:
        tracked_occ = runtime.read_one(
            f"""SELECT o.occurrence_id, o.sequence, o.due_at, o.state, o.updated_at
                FROM agenda_occurrences o
                WHERE o.reminder_id = ? AND o.reminder_revision = ?
                  AND (EXISTS (SELECT 1 FROM agenda_dispatches d WHERE d.occurrence_id = o.occurrence_id)
                       OR EXISTS (SELECT 1 FROM {ATTEMPTS_TABLE} a WHERE a.occurrence_id = o.occurrence_id))
                ORDER BY o.sequence DESC LIMIT 1""",
            (reminder_id, reminder_revision),
        )
    else:
        tracked_occ = runtime.read_one(
            """SELECT o.occurrence_id, o.sequence, o.due_at, o.state, o.updated_at
               FROM agenda_occurrences o
               WHERE o.reminder_id = ? AND o.reminder_revision = ?
                 AND EXISTS (SELECT 1 FROM agenda_dispatches d WHERE d.occurrence_id = o.occurrence_id)
               ORDER BY o.sequence DESC LIMIT 1""",
            (reminder_id, reminder_revision),
        )
    occ = tracked_occ or latest_occ
    occ_id = occ["occurrence_id"]
    next_due_at = (
        latest_occ["due_at"]
        if tracked_occ is not None and latest_occ["occurrence_id"] != tracked_occ["occurrence_id"]
        and latest_occ["state"] == "scheduled"
        else None
    )

    dispatch = runtime.read_one(
        "SELECT * FROM agenda_dispatches WHERE occurrence_id = ?",
        (occ_id,),
    )
    if dispatch is not None:
        delivery = (
            runtime.read_one(
                "SELECT state, reason, delivered_at FROM background_deliveries WHERE delivery_id = ?",
                (dispatch["delivery_id"],),
            )
            if dispatch["delivery_id"]
            else None
        )
        delivery_state = delivery["state"] if delivery is not None else "not_started"
        reason = (delivery["reason"] if delivery is not None and delivery["reason"] else None) or dispatch["reason"]
        if dispatch["state"] == "queued":
            if delivery_state == "delivered":
                state = "delivered"
            elif delivery_state in ("failed", "cancelled", "expired", "dead_letter"):
                state = "delivery_failed"
            else:
                state = "queued"
        else:
            state = dispatch["state"]
        summary = {
            "occurrence_id": occ_id,
            "due_at": occ["due_at"],
            "state": state,
            "reason": reason,
            "reason_label": reason_label(reason),
            "delivery_state": delivery_state,
            "next_sequence": dispatch["next_sequence"],
            "observed_at": (
                delivery["delivered_at"]
                if delivery is not None and delivery["delivered_at"]
                else dispatch["observed_at"]
            ),
        }
        if next_due_at is not None:
            summary["next_due_at"] = next_due_at
        return summary

    attempt = get_retry_attempt(runtime, occ_id)
    if attempt is not None:
        return {
            "occurrence_id": occ_id,
            "due_at": occ["due_at"],
            "state": "retrying",
            "reason": attempt["last_error_code"],
            "reason_label": reason_label(attempt["last_error_code"]),
            "delivery_state": "not_started",
            "attempt_count": int(attempt["attempt_count"]),
            "next_retry_at": attempt["next_retry_at"],
            "observed_at": attempt["last_failed_at"],
        }

    return {
        "occurrence_id": occ_id,
        "due_at": occ["due_at"],
        "state": occ["state"],
        "reason": None,
        "reason_label": reason_label(None),
        "delivery_state": "not_started",
        "observed_at": occ["updated_at"],
    }


def build_notice_prompt_items(
    agenda,
    context,
    *,
    now: datetime,
    limit: int = MAX_PENDING_NOTICES_PER_TURN,
    consume: bool = True,
    occurrence_ids: Iterable[str] | None = None,
) -> tuple[dict, ...]:
    """Read (and optionally consume once) pending missed/failed reminder notices for a private turn.

    Strictly verifies ``(scope, role, owner)`` ownership before exposing any
    reminder text, and drops notices whose linked memo was deleted.
    """
    if (context.scope.kind is not ScopeKind.PRIVATE
            or not context.scope.is_resolved
            or context.audience.recipients != (context.actor.subject,)):
        return ()
    runtime = agenda.runtime
    if occurrence_ids is not None:
        notices = list_notices_by_ids(
            runtime,
            occurrence_ids,
            scope_key=context.scope.key,
            role_id=context.role_binding.role.subject_id,
            owner_id=context.actor.subject.subject_id,
        )
    else:
        notices = list_pending_notices(
            runtime,
            scope_key=context.scope.key,
            role_id=context.role_binding.role.subject_id,
            owner_id=context.actor.subject.subject_id,
            now=now,
            limit=limit,
        )
    if not notices:
        return ()
    items = []
    consumed_ids = []
    for notice in notices:
        occ_id = notice["occurrence_id"]
        reminder = agenda.repository.reminder(notice["reminder_id"])
        if (reminder is None
                or reminder.target.scope != context.scope
                or reminder.target.role != context.role_binding.role
                or reminder.target.owner != context.actor.subject):
            consumed_ids.append(occ_id)
            continue
        message = reminder.message
        if reminder.memo_id:
            memo = agenda.repository.memo(reminder.memo_id)
            if memo is None or memo.state == "deleted":
                consumed_ids.append(occ_id)
                continue
            message = memo.title + ("\n" + memo.body if memo.body else "")
        due_utc = datetime.fromisoformat(notice["due_at"])
        scheduled_local = due_utc.astimezone(reminder.schedule.zone()).strftime("%Y-%m-%d %H:%M")
        items.append({
            "basis": "agenda_dispatch_notice",
            "occurrence_id": occ_id,
            "reminder_id": reminder.reminder_id,
            "kind": notice["kind"],
            "reason_label": reason_label(notice["reason_code"]),
            "scheduled_local_time": scheduled_local,
            "due_at": notice["due_at"],
            "message": message,
        })
        consumed_ids.append(occ_id)
    if consume and consumed_ids:
        mark_notices_surfaced(runtime, consumed_ids, now=now)
    return tuple(items)
