"""Role-owned plans alongside conversation-owned reports and commitments."""

from datetime import datetime, timedelta, timezone
import json

from companion_v2.execution.models import TaskError, digest, stamp
from companion_v2.foundation.refs import RoleOwnerRef, normalize_utc
from companion_v2.identity_policy.personas import PersonaDirectory
from companion_v2.storage.codec import scope_from_row
from companion_v2.storage.versioned_records import (
    VersionedRecords,
    decode_schedule_cursor,
    encode_schedule_cursor,
    owner_key as conversation_owner_key,
    schedule_sort_key,
)


def calendar_role_owner(context):
    return RoleOwnerRef(context.scope.installation_id, context.scope.bot_id,
                        context.role_binding.role.subject_id)


def _active_since(record, lower_bound):
    schedule = record["schedule"]
    return record["state"] != "cancelled" and (
        schedule["frequency"] != "once"
        or any(datetime.fromisoformat(value) >= lower_bound
               for value in (schedule["anchor"], *record["exceptions"].values()) if value)
    )


def _active_until(record, upper_bound):
    schedule = record["schedule"]
    return (
        schedule["frequency"] != "once"
        or any(datetime.fromisoformat(value) < upper_bound
               for value in (schedule["anchor"], *record["exceptions"].values()) if value)
    )


class CalendarRecords(VersionedRecords):
    def __init__(self, runtime, identity):
        super().__init__(runtime, "calendar")
        self.identity = identity
        self._legacy_cache = {}

    def role_key(self, context):
        return digest(["calendar-role.v1", calendar_role_owner(context)])

    def conversation_key(self, context):
        return conversation_owner_key(context)

    def _legacy_role_plans(self, context):
        role_key = self.role_key(context)
        if role_key in self._legacy_cache:
            return self._legacy_cache[role_key]
        rows = self.runtime.read_all("""SELECT r.owner_key, r.record_id, r.revision, r.record_json,
                o.installation_id, o.platform, o.scope_kind, o.native_scope_id, o.bot_id,
                o.account_id, o.conversation_id, o.session_id
            FROM calendar_records AS r
            JOIN calendar_history AS h ON h.owner_key = r.owner_key
                AND h.record_id = r.record_id AND h.revision = r.revision
            JOIN operations AS o ON o.operation_id = h.operation_id
            WHERE r.owner_key != ? AND json_extract(r.record_json, '$.kind') = 'role_plan'
                AND json_extract(r.record_json, '$.planning.phone_context') IS NULL
            ORDER BY r.record_id""", (role_key,))
        personas = PersonaDirectory(self.runtime)
        matches = []
        for row in rows:
            try:
                scope = scope_from_row(row)
                if (scope.installation_id != context.scope.installation_id
                        or scope.bot_id != context.scope.bot_id):
                    continue
                record = json.loads(row["record_json"])
                if record.get("reminder_id") and not record.get("reminder_context_key"):
                    continue
                binding = self.identity.resolve_role(
                    scope, observed_at=datetime.fromisoformat(record["updated_at"]))
                if not binding.is_success or binding.unwrap().role != context.role_binding.role:
                    continue
                route = personas.route(scope)
                if route is None or route.user is None:
                    continue
                if row["owner_key"] != digest([scope, binding.unwrap().role, route.user]):
                    continue
                matches.append({"owner_key": row["owner_key"], "record": record})
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
        self._legacy_cache[role_key] = tuple(matches)
        return self._legacy_cache[role_key]

    def _move_to_role(self, local_key, role_key, identifier):
        with self.runtime.transaction() as connection:
            connection.execute("""INSERT OR IGNORE INTO calendar_records
                SELECT ?, record_id, revision, updated_at, record_json FROM calendar_records
                WHERE owner_key = ? AND record_id = ?""", (role_key, local_key, identifier))
            connection.execute("""INSERT OR IGNORE INTO calendar_history
                SELECT ?, record_id, revision, operation_id, record_json FROM calendar_history
                WHERE owner_key = ? AND record_id = ?""", (role_key, local_key, identifier))
            connection.execute("""INSERT OR IGNORE INTO calendar_receipts
                SELECT operation_id, ?, record_id, result_json FROM calendar_receipts
                WHERE owner_key = ? AND record_id = ?""", (role_key, local_key, identifier))
            connection.execute("DELETE FROM calendar_history WHERE owner_key = ? AND record_id = ?",
                               (local_key, identifier))
            connection.execute("DELETE FROM calendar_receipts WHERE owner_key = ? AND record_id = ?",
                               (local_key, identifier))
            connection.execute("DELETE FROM calendar_records WHERE owner_key = ? AND record_id = ?",
                               (local_key, identifier))

    def adopt_legacy_role_plans(self, context):
        role_key = self.role_key(context)
        for item in self._legacy_role_plans(context):
            identifier = item["record"]["id"]
            if super().get(context, identifier, storage_key=role_key) is None:
                self._move_to_role(item["owner_key"], role_key, identifier)
        self._legacy_cache.pop(role_key, None)

    def get(self, context, identifier, *, storage_key=None):
        if storage_key is not None:
            return super().get(context, identifier, storage_key=storage_key)
        shared = super().get(context, identifier, storage_key=self.role_key(context))
        if shared is not None:
            return shared
        legacy = next((item["record"] for item in self._legacy_role_plans(context)
                       if item["record"]["id"] == identifier), None)
        return legacy or super().get(context, identifier, storage_key=self.conversation_key(context))

    def list(self, context, *, after_id="", limit=100, kinds=None, active_since=None,
             active_until=None, include_cancelled=False, order_by="id"):
        if type(limit) is not int or not 1 <= limit <= 100 or type(after_id) is not str:
            raise TaskError("record_page_invalid", "invalid record page")
        if order_by not in ("id", "schedule", "proposed_first"):
            raise TaskError("record_page_invalid", "invalid record ordering")
        if kinds is not None:
            kinds = tuple(kinds)
            if not kinds or any(type(kind) is not str or not kind for kind in kinds):
                raise TaskError("record_page_invalid", "invalid record kind filter")
        role_key, local_key = self.role_key(context), self.conversation_key(context)
        schedule_cursor = None
        if order_by != "id" and after_id:
            schedule_cursor = decode_schedule_cursor(after_id, order_by=order_by)
            if schedule_cursor is None:
                anchor, identifier = decode_schedule_cursor(after_id) or ("", after_id)
                record = self.get(context, identifier) or {"id": identifier, "schedule": {"anchor": anchor}}
                schedule_cursor = schedule_sort_key(record, order_by=order_by)
                after_id = encode_schedule_cursor(record, order_by=order_by)
        shared = super().list(context, after_id=after_id, limit=limit, storage_key=role_key, kinds=kinds,
                              active_since=active_since, active_until=active_until,
                              include_cancelled=include_cancelled, order_by=order_by)
        local = super().list(context, after_id=after_id, limit=limit, storage_key=local_key, kinds=kinds,
                             active_since=active_since, active_until=active_until,
                             include_cancelled=include_cancelled, order_by=order_by)
        kind_set = set(kinds) if kinds is not None else None
        records = {item["id"]: item for item in shared}
        for item in self._legacy_role_plans(context):
            record = item["record"]
            if not include_cancelled and record.get("state") == "cancelled":
                continue
            if active_since is not None and not _active_since(record, active_since):
                continue
            if active_until is not None and not _active_until(record, active_until):
                continue
            if kind_set is not None and record.get("kind") not in kind_set:
                continue
            if order_by != "id":
                if schedule_cursor is not None and schedule_sort_key(record, order_by=order_by) <= schedule_cursor:
                    continue
            elif record["id"] <= after_id:
                continue
            records.setdefault(record["id"], record)
        for record in local:
            records.setdefault(record["id"], record)
        if order_by != "id":
            return tuple(sorted(records.values(), key=lambda record: schedule_sort_key(record, order_by=order_by))[:limit])
        return tuple(records[key] for key in sorted(records)[:limit])

    def shared_role_plans(self, context, *, limit=100, active_since=None):
        if type(limit) is not int or not 1 <= limit <= 100:
            raise TaskError("record_page_invalid", "invalid shared role-plan page")
        shared = super().list(context, limit=limit, storage_key=self.role_key(context),
                              kinds=("role_plan",), active_since=active_since)
        records = {item["id"]: item for item in shared}
        for item in self._legacy_role_plans(context):
            record = item["record"]
            if record["id"] and (active_since is None or _active_since(record, active_since)):
                records.setdefault(record["id"], record)
        ordered = tuple(records[key] for key in sorted(records))
        return ordered[:limit], len(shared) == limit or len(ordered) > limit

    def recent_daily_plans(self, context, *, start, end, limit=24):
        """Read shareable one-off daily plans by their scheduled time, newest first."""
        beginning, ending = stamp(start), stamp(end)
        rows = self.runtime.read_all(
            """WITH daily_plans AS (
                   SELECT record_id, record_json,
                       CASE WHEN json_type(record_json, '$.exceptions."0"') IS NULL
                           THEN json_extract(record_json, '$.schedule.anchor')
                           ELSE json_extract(record_json, '$.exceptions."0"') END AS scheduled_start
                   FROM calendar_records WHERE owner_key = ?
                       AND json_extract(record_json, '$.kind') = 'role_plan'
                       AND json_extract(record_json, '$.planning.mode') = 'daily'
                       AND json_extract(record_json, '$.state') = 'accepted'
                       AND json_extract(record_json, '$.schedule.frequency') = 'once'
                       AND json_extract(record_json, '$.sources') = '[]'
               )
               SELECT record_json, scheduled_start FROM daily_plans
               WHERE scheduled_start >= ? AND scheduled_start < ?
               ORDER BY scheduled_start DESC, record_id DESC LIMIT ?""",
            (self.role_key(context), beginning, ending, limit + 1),
        )
        plans = {}
        for row in rows:
            record = json.loads(row["record_json"])
            plans[record["id"]] = (row["scheduled_start"], record)
        for item in self._legacy_role_plans(context):
            record = item["record"]
            if (record["state"] != "accepted" or record.get("sources") != []
                    or (record.get("planning") or {}).get("mode") != "daily"
                    or record["schedule"]["frequency"] != "once"):
                continue
            due = record["exceptions"].get("0", record["schedule"]["anchor"])
            if due is not None and beginning <= due < ending:
                plans.setdefault(record["id"], (due, record))
        ordered = sorted(plans.values(), key=lambda item: (item[0], item[1]["id"]), reverse=True)
        return ordered[:limit], len(ordered) > limit

    def pending_daily_plans(self, context, *, start, end):
        """Read the current day's unstarted generated plans independently of the inventory page."""
        first_day = normalize_utc(start, field="planning start").date().isoformat()
        last_day = normalize_utc(end, field="planning end").date().isoformat()
        rows = self.runtime.read_all(
            """SELECT record_json FROM calendar_records WHERE owner_key = ?
               AND json_extract(record_json, '$.kind') = 'role_plan'
               AND json_extract(record_json, '$.planning.mode') = 'daily'
               AND json_extract(record_json, '$.state') = 'accepted'
               AND substr(json_extract(record_json, '$.schedule.anchor'), 1, 10) BETWEEN ? AND ?""",
            (self.role_key(context), first_day, last_day),
        )
        records = {}
        for record in (json.loads(row["record_json"]) for row in rows):
            records[record["id"]] = record
        for item in self._legacy_role_plans(context):
            record = item["record"]
            records.setdefault(record["id"], record)
        return tuple(
            record for _, record in sorted(records.items())
            if record["state"] == "accepted" and (record.get("planning") or {}).get("mode") == "daily"
            and (record.get("planning") or {}).get("fixed") is not True
            and (record.get("planning") or {}).get("source") != "weekly_schedule"
            and record["schedule"]["frequency"] == "once" and not record["exceptions"]
            and not record.get("reminder_id") and (record.get("changed_by") or {}).get("kind") != "human"
            and start <= datetime.fromisoformat(record["schedule"]["anchor"]) < end
        )

    @staticmethod
    def _is_foreign_timezone_record(record, anchor: datetime, effective_tz: str, target_zone) -> bool:
        slot = (record.get("planning") or {}).get("slot")
        schedule = record.get("schedule") or {}
        plan_tz = schedule.get("timezone_name") or schedule.get("timezone")
        if not isinstance(plan_tz, str) or not plan_tz.strip():
            if isinstance(slot, str) and slot.startswith(("daily:", "horizon:")):
                parts = slot.split(":")
                if len(parts) >= 2 and parts[1].strip():
                    plan_tz = parts[1].strip()
        if isinstance(plan_tz, str) and plan_tz.strip():
            return plan_tz.strip() != effective_tz
        if anchor.tzinfo is not None:
            return anchor.utcoffset() != anchor.astimezone(target_zone).utcoffset()
        return False

    def in_progress_foreign_timezone_daily_plans(self, context, *, at, effective_tz: str):
        """Return accepted in-progress daily role plans generated under a different timezone."""
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            target_zone = ZoneInfo(effective_tz)
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            return ()
        at_utc = normalize_utc(at, field="timezone switch time")
        first_day = (at_utc - timedelta(days=1)).date().isoformat()
        last_day = (at_utc + timedelta(days=1)).date().isoformat()
        rows = self.runtime.read_all(
            """SELECT record_json FROM calendar_records WHERE owner_key = ?
               AND json_extract(record_json, '$.kind') = 'role_plan'
               AND json_extract(record_json, '$.planning.mode') = 'daily'
               AND json_extract(record_json, '$.state') = 'accepted'
               AND substr(json_extract(record_json, '$.schedule.anchor'), 1, 10) BETWEEN ? AND ?""",
            (self.role_key(context), first_day, last_day),
        )
        records = {}
        for record in (json.loads(row["record_json"]) for row in rows):
            records[record["id"]] = record
        for item in self._legacy_role_plans(context):
            record = item["record"]
            records.setdefault(record["id"], record)
        foreign = []
        for _, record in sorted(records.items()):
            if (record["state"] != "accepted"
                    or (record.get("planning") or {}).get("mode") != "daily"
                    or (record.get("planning") or {}).get("fixed") is True
                    or (record.get("planning") or {}).get("source") == "weekly_schedule"
                    or record["schedule"]["frequency"] != "once"
                    or record["exceptions"]
                    or record.get("reminder_id")
                    or (record.get("changed_by") or {}).get("kind") == "human"):
                continue
            try:
                anchor = datetime.fromisoformat(record["schedule"]["anchor"])
                duration_minutes = int(record.get("duration_minutes") or 0)
            except (TypeError, ValueError, KeyError):
                continue
            if anchor.tzinfo is None:
                continue
            anchor_utc = anchor.astimezone(timezone.utc)
            end_utc = anchor_utc + timedelta(minutes=max(1, duration_minutes))
            if not (anchor_utc <= at_utc < end_utc):
                continue
            if self._is_foreign_timezone_record(record, anchor, effective_tz, target_zone):
                foreign.append(record)
        return tuple(foreign)

    def foreign_timezone_same_day_plans(self, context, *, at, effective_tz: str):
        """Return accepted in-progress or upcoming same-day daily/routine plans from another timezone."""
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            target_zone = ZoneInfo(effective_tz)
        except (ZoneInfoNotFoundError, ValueError, TypeError):
            return ()
        at_utc = normalize_utc(at, field="timezone switch time")
        local_day = at_utc.astimezone(target_zone).date()
        tomorrow = local_day + timedelta(days=1)
        local_day_end_utc = datetime(
            tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=target_zone,
        ).astimezone(timezone.utc)
        first_day = (at_utc - timedelta(days=1)).date().isoformat()
        last_day = (local_day_end_utc + timedelta(days=1)).date().isoformat()
        rows = self.runtime.read_all(
            """SELECT record_json FROM calendar_records WHERE owner_key = ?
               AND json_extract(record_json, '$.kind') = 'role_plan'
               AND json_extract(record_json, '$.planning.mode') IN ('daily', 'routine')
               AND json_extract(record_json, '$.state') = 'accepted'
               AND substr(json_extract(record_json, '$.schedule.anchor'), 1, 10) BETWEEN ? AND ?""",
            (self.role_key(context), first_day, last_day),
        )
        records = {}
        for record in (json.loads(row["record_json"]) for row in rows):
            records[record["id"]] = record
        for item in self._legacy_role_plans(context):
            record = item["record"]
            records.setdefault(record["id"], record)
        foreign = []
        for _, record in sorted(records.items()):
            planning = record.get("planning") or {}
            if (record["state"] != "accepted"
                    or planning.get("mode") not in ("daily", "routine")
                    or planning.get("fixed") is True
                    or planning.get("source") == "weekly_schedule"
                    or record["schedule"]["frequency"] != "once"
                    or record["exceptions"]
                    or record.get("reminder_id")
                    or (record.get("changed_by") or {}).get("kind") == "human"):
                continue
            try:
                anchor = datetime.fromisoformat(record["schedule"]["anchor"])
                duration_minutes = int(record.get("duration_minutes") or 0)
            except (TypeError, ValueError, KeyError):
                continue
            if anchor.tzinfo is None:
                continue
            anchor_utc = anchor.astimezone(timezone.utc)
            end_utc = anchor_utc + timedelta(minutes=max(1, duration_minutes))
            if not (end_utc > at_utc and anchor_utc < local_day_end_utc):
                continue
            if self._is_foreign_timezone_record(record, anchor, effective_tz, target_zone):
                foreign.append(record)
        return tuple(foreign)

    def version(self, context, identifier, revision, *, storage_key=None):
        if storage_key is not None:
            return super().version(context, identifier, revision, storage_key=storage_key)
        if super().get(context, identifier, storage_key=self.role_key(context)) is not None:
            return super().version(context, identifier, revision, storage_key=self.role_key(context))
        legacy = next((item["owner_key"] for item in self._legacy_role_plans(context)
                       if item["record"]["id"] == identifier), None)
        for key in (self.role_key(context), legacy, self.conversation_key(context)):
            if key is None:
                continue
            try:
                return super().version(context, identifier, revision, storage_key=key)
            except TaskError as error:
                if error.code != "record_version_unavailable":
                    raise
        raise TaskError("record_version_unavailable", "original record version is unavailable")

    def receipt(self, context, operation_id, *, storage_key=None):
        if storage_key is not None:
            return super().receipt(context, operation_id, storage_key=storage_key)
        keys = (self.role_key(context), *(item["owner_key"] for item in self._legacy_role_plans(context)),
                self.conversation_key(context))
        for key in dict.fromkeys(keys):
            try:
                return super().receipt(context, operation_id, storage_key=key)
            except TaskError as error:
                if error.code != "operation_unavailable":
                    raise
        raise TaskError("operation_unavailable", "original domain operation is unavailable")

    def storage_key_for_change(self, context, identifier, kind):
        self.adopt_legacy_role_plans(context)
        if kind != "role_plan":
            return self.conversation_key(context)
        role_key, local_key = self.role_key(context), self.conversation_key(context)
        current = super().get(context, identifier, storage_key=role_key)
        if current is not None:
            return role_key
        legacy = super().get(context, identifier, storage_key=local_key)
        if legacy is not None and legacy.get("kind") == "role_plan":
            if ((legacy.get("planning") or {}).get("phone_context")
                    or legacy.get("reminder_id") and not legacy.get("reminder_context_key")):
                return local_key
            self._move_to_role(local_key, role_key, identifier)
        return role_key

    def storage_key_for(self, context, identifier):
        if super().get(context, identifier, storage_key=self.role_key(context)) is not None:
            return self.role_key(context)
        return self.conversation_key(context)
