"""Day anchors and one bounded insomnia window, in the relationship's local time.

V1 produced one morning, noon and evening greeting window per local day and kept
one low-pressure message for nights the role was awake. V2 keeps the same anchors
as explicit local windows, computed on the relationship's existing
``quiet_timezone``, and routes both through the single automatic contact
opportunity: one durable decision per anchor and local day, and one per night
slot.

Neither path can bypass a rule: an anchor or night message is still a voluntary
contact that answers to its purpose switch, the pause, the quiet hours, the
24-hour allowance and every send-boundary recheck. The configured night window in
particular does **not** exempt a message from quiet hours -- a night message is
only possible where the relationship's quiet hours leave room for it.
"""

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from companion_v2.conversation.date_context import period_label
from companion_v2.execution.models import TaskError, digest, require, stamp
from companion_v2.role_work.life.timezone_policy import (
    resolve_role_timezone_policy,
    sleep_receipt_plausible_for_wake,
)
from companion_v2.role_work.state.humanized import energy_phrase

from .configuration import anchor_window, local_time
from .contact_models import ContactIntent
from .models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from .prospective import parse_custom_anchor_windows


ANCHOR_PURPOSE = "greeting"
INSOMNIA_PURPOSE = "care"
DAY_ANCHORS = ("morning_greeting", "noon_greeting", "evening_greeting")
LATE_NIGHT_SLEEP_START = time(1, 0)
LATE_NIGHT_SLEEP_END = time(5, 30)
LATE_NIGHT_MORNING_GRACE_MINUTES = 240
ANCHOR_MEANING = {
    "morning_greeting": ("早上有一个轻轻碰面的机会", "早上"),
    "noon_greeting": ("午间有一个自然开口的机会", "午间"),
    "evening_greeting": ("晚上有一个轻轻碰面的机会", "晚上")}


def window_bounds(value):
    """A configured anchor window as two validated local times."""
    start, _, end = anchor_window(value).partition("-")
    return local_time(start), local_time(end)


def _local_wall_to_utc(day, wall_time, zone, *, bound="start"):
    """Anchor a local (date, wall_time) boundary onto the real UTC timeline.

    - Unambiguous local wall times convert directly to their unique UTC instant.
    - Fall-back repeated wall times (fold=0 earlier than fold=1) anchor window
      starts at fold=0 (first occurrence) and window ends at fold=1 (second
      occurrence) so every instant inside the local wall window satisfies
      ``opened_utc <= at_utc < closed_utc``.
    - Spring-forward nonexistent gap wall times (fold=0 later than fold=1 in
      PEP 495 arithmetic) snap to the exact UTC transition instant where local
      clocks jump forward past ``wall_time``.
    """
    base = datetime.combine(day, wall_time, tzinfo=zone)
    utc0 = base.replace(fold=0).astimezone(timezone.utc)
    utc1 = base.replace(fold=1).astimezone(timezone.utc)
    if utc0 == utc1:
        return utc0
    if utc0 < utc1:
        return utc0 if bound == "start" else utc1
    target_naive = datetime.combine(day, wall_time)
    lo_s = int(utc1.timestamp())
    hi_s = int(utc0.timestamp())
    while lo_s < hi_s:
        mid_s = (lo_s + hi_s) // 2
        mid_local = datetime.fromtimestamp(mid_s, tz=zone).replace(tzinfo=None)
        if mid_local < target_naive:
            lo_s = mid_s + 1
        else:
            hi_s = mid_s
    return datetime.fromtimestamp(lo_s, tz=timezone.utc)


class GreetingContactEvents:
    """Morning/noon/evening anchors plus the bounded insomnia night slot."""

    def __init__(self, contacts, role_state=None, health_source=None, *, health_source_for=None):
        if role_state is not None and contacts.runtime is not role_state.runtime:
            raise ValueError("greeting contacts must share the original role runtime")
        self.contacts, self.role_state, self.runtime = contacts, role_state, contacts.runtime
        self.health_source = health_source
        self.health_source_for = health_source_for

    def _user_sleep_hint(self, context, at):
        from .sleep_context import from_health_source
        source = self.health_source_for(context, at) if self.health_source_for else self.health_source
        sleep = from_health_source(source, at)
        return sleep.morning_hint() if sleep is not None else ""

    # ---- shared helpers --------------------------------------------------
    @staticmethod
    def _zone(preferences):
        return ZoneInfo(preferences.values["quiet_timezone"])

    def _idle_ok(self, preferences, at, interaction):
        """The shorter anchor idle gate; a very recent input postpones the greeting."""
        minutes = preferences.values["greeting_idle_minutes"]
        if minutes <= 0 or interaction is None:
            return True
        last = interaction.get("last_input_at")
        if not last:
            return True
        return at >= datetime.fromisoformat(last) + timedelta(minutes=minutes)

    def _morning_sleep_grace_ok(self, preferences, at, interaction, marker):
        """Protect late-night sleepers from premature morning greetings.

        When the user's latest message fell in local late-night hours
        (``01:00–05:30``) on the same local day, hold morning anchors (both
        built-in ``morning_greeting`` and morning custom anchors starting
        before 11:30) until at least ``LATE_NIGHT_MORNING_GRACE_MINUTES``
        (4 hours) have elapsed.
        """
        if not isinstance(marker, dict) or marker.get("kind") != "day_anchor" or interaction is None:
            return True
        is_morning_anchor = marker.get("anchor") == "morning_greeting"
        if not is_morning_anchor and marker.get("custom_anchor"):
            window_text = str(marker.get("window") or "")
            start_str = window_text.partition("-")[0]
            try:
                is_morning_anchor = bool(start_str) and local_time(start_str) < time(11, 30)
            except ValueError:
                is_morning_anchor = False
        if not is_morning_anchor:
            return True
        last = interaction.get("last_input_at")
        if not last:
            return True
        try:
            last_dt = datetime.fromisoformat(str(last).strip().replace("Z", "+00:00"))
            zone = self._zone(preferences)
            last_local = last_dt.replace(tzinfo=zone) if last_dt.tzinfo is None else last_dt.astimezone(zone)
            at_local = at.replace(tzinfo=zone) if at.tzinfo is None else at.astimezone(zone)
            if (last_local.date() == at_local.date()
                    and LATE_NIGHT_SLEEP_START <= last_local.time() < LATE_NIGHT_SLEEP_END):
                return (
                    at_local.astimezone(timezone.utc)
                    >= last_local.astimezone(timezone.utc) + timedelta(minutes=LATE_NIGHT_MORNING_GRACE_MINUTES)
                )
        except Exception:
            return True
        return True

    def _sleep_hint(self, context, at):
        """The role's own live sleep condition as a hint only, when it is readable."""
        if self.role_state is None:
            return ""
        try:
            state = self.role_state.read(context, at=at)
        except (TaskError, ValueError, TypeError, KeyError):
            return ""
        conditions = (state.get("values") or {}).get("conditions") or []
        texts = [item.get("text", "") for item in conditions
                 if isinstance(item, dict) and item.get("kind") == "sleep" and item.get("text")]
        if texts:
            return texts[0][:200]
        body_clock = getattr(self.role_state, "body_clock", None)
        if body_clock is not None:
            try:
                sleep_exec = state.get("sleep_execution")
                body_sleep = state.get("body_sleep") or {}
                if (isinstance(sleep_exec, dict) and sleep_exec.get("state") == "awake"
                        and isinstance(sleep_exec.get("ended_at"), str)):
                    if sleep_receipt_plausible_for_wake(self.runtime, context, sleep_exec):
                        woke_at = datetime.fromisoformat(sleep_exec["ended_at"])
                        elapsed_min = int((at - woke_at).total_seconds() // 60)
                        if 0 <= elapsed_min <= 90:
                            slept_min = max(1, int(sleep_exec.get("slept_minutes") or 0))
                            return f"角色已醒来约{elapsed_min}分钟（共睡约{slept_min}分钟）"
                elif isinstance(body_sleep, dict) and body_sleep.get("state") == "awake":
                    last = body_sleep.get("last_completed")
                    if (isinstance(last, dict) and isinstance(last.get("completed_at"), str)
                            and sleep_receipt_plausible_for_wake(self.runtime, context, body_sleep)):
                        woke_at = datetime.fromisoformat(last["completed_at"])
                        elapsed_min = int((at - woke_at).total_seconds() // 60)
                        if 0 <= elapsed_min <= 90:
                            slept_min = max(1, int((last.get("slept_seconds") or 0) // 60))
                            return f"角色已醒来约{elapsed_min}分钟（共睡约{slept_min}分钟）"
            except Exception:
                pass
        return ""

    def _state_hint(self, context, at):
        """A short, non-binding summary of the role's own current energy/mood/sleep."""
        if self.role_state is None:
            return ""
        try:
            state = self.role_state.read(context, at=at)
        except (TaskError, ValueError, TypeError, KeyError):
            return ""
        values = state.get("values") or {}
        if not isinstance(values, dict):
            return ""
        parts = []
        if isinstance(values.get("energy"), int):
            phrase = energy_phrase(values["energy"])
            if phrase:
                parts.append(phrase)
        for key in ("sleep", "busy"):
            if isinstance(values.get(key), str) and values[key].strip():
                parts.append(values[key].strip()[:60])
        mood_val = values.get("mood")
        if isinstance(mood_val, str) and mood_val.strip():
            parts.append("心情=" + mood_val.strip()[:60])
        elif isinstance(mood_val, dict) and isinstance(mood_val.get("description"), str) and mood_val["description"].strip():
            parts.append("心情=" + mood_val["description"].strip()[:60])
        sleep_hint = self._sleep_hint(context, at)
        if sleep_hint and sleep_hint not in parts:
            parts.append(sleep_hint[:80])
        return "；".join(parts)[:180]

    # ---- day anchors -----------------------------------------------------
    def _anchor_slots(self, context, preferences, at):
        """Return all currently open built-in and custom day-anchor slots in priority order."""
        if not preferences.values["enable_daily_greetings"] or preferences.reason(ANCHOR_PURPOSE):
            return ()
        at_utc = at.astimezone(timezone.utc)
        zone = self._zone(preferences)
        day = at_utc.astimezone(zone).date()
        slots = []
        for name in DAY_ANCHORS:
            start, end = window_bounds(preferences.values["greeting_" + name.split("_")[0] + "_window"])
            opened_utc = _local_wall_to_utc(day, start, zone, bound="start")
            expires_utc = _local_wall_to_utc(day, end, zone, bound="end")
            if expires_utc <= opened_utc or not opened_utc <= at_utc < expires_utc:
                continue
            opportunity = Opportunity("greeting-" + digest([context.key, name, day.isoformat()]),
                context.scope, opened_utc, expires_utc)
            marker = {"kind": "day_anchor", "anchor": name, "local_date": day.isoformat(),
                      "timezone": zone.key, "opened_at": stamp(opportunity.opened_at),
                      "expires_at": stamp(opportunity.expires_at)}
            slots.append((opportunity, marker))
        raw_custom = preferences.values.get("custom_anchor_windows", "")
        if raw_custom:
            try:
                custom_windows = parse_custom_anchor_windows(raw_custom)
            except ValueError:
                custom_windows = ()
            for custom in custom_windows:
                opened_utc = _local_wall_to_utc(day, custom.start, zone, bound="start")
                expires_utc = _local_wall_to_utc(day, custom.end, zone, bound="end")
                if expires_utc <= opened_utc or not opened_utc <= at_utc < expires_utc:
                    continue
                opportunity = Opportunity("greeting-" + digest([context.key, custom.anchor_id, day.isoformat()]),
                    context.scope, opened_utc, expires_utc)
                marker = {
                    "kind": "day_anchor",
                    "anchor": custom.anchor_id,
                    "anchor_label": custom.label,
                    "window": custom.window,
                    "custom_anchor": True,
                    "local_date": day.isoformat(),
                    "timezone": zone.key,
                    "opened_at": stamp(opportunity.opened_at),
                    "expires_at": stamp(opportunity.expires_at),
                }
                slots.append((opportunity, marker))
        return tuple(slots)

    def _anchor_slot(self, context, preferences, at):
        slots = self._anchor_slots(context, preferences, at)
        return slots[0] if slots else None

    # ---- insomnia night --------------------------------------------------
    def _night(self, preferences, at):
        """The current night slot: a bounded, evenly divided UTC-anchored window."""
        limit = preferences.values["insomnia_night_daily_limit"]
        if limit <= 0:
            return None
        at_utc = at.astimezone(timezone.utc)
        zone = self._zone(preferences)
        local_day = at_utc.astimezone(zone).date()
        start = local_time(preferences.values["insomnia_night_start"])
        end = local_time(preferences.values["insomnia_night_end"])
        if start == end:
            return None
        candidate_nights = (local_day,) if start < end else (local_day, local_day - timedelta(days=1))
        for night in candidate_nights:
            end_day = night if start < end else night + timedelta(days=1)
            opened_utc = _local_wall_to_utc(night, start, zone, bound="start")
            closed_utc = _local_wall_to_utc(end_day, end, zone, bound="end")
            if closed_utc <= opened_utc or not opened_utc <= at_utc < closed_utc:
                continue
            width = (closed_utc - opened_utc) / limit
            if width <= timedelta(0):
                continue
            index = min(limit - 1, max(0, (at_utc - opened_utc) // width))
            slot_opened = opened_utc + width * index
            slot_expires = closed_utc if index == limit - 1 else opened_utc + width * (index + 1)
            return {
                "night_key": night.isoformat(),
                "slot": index,
                "limit": limit,
                "zone": zone.key,
                "opened": slot_opened,
                "expires": slot_expires,
            }
        return None

    def _insomnia_slot(self, context, preferences, at):
        if not preferences.values["allow_insomnia_night_message"] or preferences.reason(INSOMNIA_PURPOSE):
            return None
        night = self._night(preferences, at)
        if night is None:
            return None
        if preferences.values["insomnia_require_sleep_state"] and not self._sleep_hint(context, at):
            return None
        opportunity = Opportunity("insomnia-" + digest([context.key, night["night_key"], night["slot"]]),
            context.scope, night["opened"], night["expires"])
        marker = {"kind": "insomnia_night", "night_key": night["night_key"], "slot": night["slot"],
                  "slot_limit": night["limit"], "timezone": night["zone"],
                  "opened_at": stamp(opportunity.opened_at), "expires_at": stamp(opportunity.expires_at)}
        return opportunity, marker

    # ---- selection and validation ---------------------------------------
    def _slots(self, context, preferences, at, interaction=None):
        """Return all currently eligible greeting/insomnia slots so overlapping custom anchors are not starved."""
        if not self._idle_ok(preferences, at, interaction):
            return ()
        candidates = []
        insomnia = self._insomnia_slot(context, preferences, at)
        if insomnia is not None and self._morning_sleep_grace_ok(preferences, at, interaction, insomnia[1]):
            candidates.append(insomnia)
        for anchor_slot in self._anchor_slots(context, preferences, at):
            if self._morning_sleep_grace_ok(preferences, at, interaction, anchor_slot[1]):
                candidates.append(anchor_slot)
        return tuple(candidates)

    def _slot(self, context, preferences, at, interaction=None):
        slots = self._slots(context, preferences, at, interaction=interaction)
        return slots[0] if slots else None

    def select(self, context, preferences, at, interaction=None):
        candidates = self._slots(context, preferences, at, interaction=interaction)
        if not candidates:
            return None
        chosen = None
        for opportunity, marker in candidates:
            task_id = self.contacts.task_id(context, opportunity)
            if (self.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id = ?", (task_id,))
                    or self.runtime.read_one("SELECT 1 FROM proactive_contacts WHERE task_id = ?", (task_id,))):
                continue
            if marker["kind"] == "day_anchor" and marker.get("anchor") == "morning_greeting":
                # Do not stack a second morning greeting on the same local day when the
                # morning chain already sent or queued a role_morning greeting.
                existing_morning = self.runtime.read_one(
                    """SELECT 1 FROM proactive_contacts
                       WHERE origin_key = ?
                         AND json_extract(record_json, '$.automatic_origin.morning_event.kind') = 'morning'
                         AND json_extract(record_json, '$.automatic_origin.morning_event.action') = 'role_morning'
                         AND json_extract(record_json, '$.automatic_origin.morning_event.local_date') = ?
                         AND COALESCE(json_extract(record_json, '$.decision'), 'send') != 'skip'
                       LIMIT 1""",
                    (context.key, marker["local_date"]),
                )
                if existing_morning is not None:
                    continue
            chosen = (opportunity, marker)
            break
        if chosen is None:
            return None
        opportunity, marker = chosen
        if marker["kind"] == "insomnia_night":
            hint = self._sleep_hint(context, at)
            summary = ("现在落在配置的夜间低压力问候窗口，可以留一句轻的话；不把时段当成事实，不报时、不报日期和星期、不追问、不要求回应。"
                       + ("角色状态里有一条睡眠相关的临时状况：" + hint if hint else ""))
            purpose = INSOMNIA_PURPOSE
        else:
            if marker["anchor"] in ANCHOR_MEANING:
                why, topic = ANCHOR_MEANING[marker["anchor"]]
            else:
                topic = str(marker.get("anchor_label") or "约定时刻").strip() or "约定时刻"
                why = f"落在了双方偏好的「{topic}」轻碰面时段"
            user_sleep = self._user_sleep_hint(context, at) if marker["anchor"] == "morning_greeting" else ""
            tz_policy = resolve_role_timezone_policy(
                self.runtime, context, user_timezone=preferences.values["quiet_timezone"],
            )
            cross_tz_hint = ""
            if tz_policy.is_cross_timezone:
                role_local = at.astimezone(ZoneInfo(tz_policy.effective_role_timezone))
                role_period = period_label(role_local.hour)
                cross_tz_hint = (
                    f"（对方时区 {tz_policy.user_timezone} 的问候窗口；角色自身当前当地时间为 "
                    f"{role_local.strftime('%H:%M')}（{role_period}，{tz_policy.effective_role_timezone}），"
                    "不要因为对方的时段而写成角色刚醒或刚起床。）"
                )
            summary = (
                f"现在是本地日期 {marker['local_date']} 的「{topic}」时段：{why}。"
                "像熟人随口搭一句就好，结合角色此刻真实体感、手边日常或昨晚余温从自己这边自然起话（跨夜后先不替对方猜位置、醒睡或是否在身边），没有自然切口再留白。"
                + cross_tz_hint
                + ("（用户最近睡眠参考：" + user_sleep + "）" if user_sleep else "")
            )
            purpose = ANCHOR_PURPOSE
        thought = Thought("greeting-event-" + digest(marker), opportunity, ThoughtKind.CONVERSATION,
                          summary, EvidenceSnapshot(context.scope, at), 1.0)
        return opportunity, (ContactIntent(purpose, thought),), marker

    def validate(self, context, marker, at, interaction=None):
        if type(marker) is not dict or marker.get("kind") not in ("day_anchor", "insomnia_night"):
            raise TaskError("contact_greeting_invalid", "greeting contact requires its original local slot")
        preferences = require(self.contacts.preferences.read(context, observed_at=at))
        active_slots = self._slots(context, preferences, at, interaction=interaction)
        if not any(current_marker == marker for _, current_marker in active_slots):
            raise TaskError("contact_greeting_expired", "original greeting slot is no longer current")
        preferences.require_contact(INSOMNIA_PURPOSE if marker["kind"] == "insomnia_night" else ANCHOR_PURPOSE)
