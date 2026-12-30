"""Voluntary rhythm: burst rounds, local-hour weighting and closing silence.

V1 shaped proactive timing with a burst follow-up, an hourly activity curve, an
intensity tier, a closing grace period and a per-moment share probability. V2
keeps those inputs in the existing ``proactive.contact`` preference group and
applies them where the single automatic opportunity is already decided, so no
second scheduler and no second send path appears.

Every value this module reads is registered configuration. Named companion
intensity presets (``live``, ``high_private``, ``balanced``, ``low``) define
calibrated tier curves for slot intervals, unanswered slowdown and closing
thresholds, while ``custom`` honors the raw configured field values directly.
No second scheduler and no second send path appears.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import math
from zoneinfo import ZoneInfo

from companion_v2.execution.models import digest, stamp
from companion_v2.storage.read_cache import cached_read

from .configuration import CURVE_CEILING, CURVE_FLOOR, INTENSITY_PRESETS, hour_activity_curve, intensity_preset


# An unclaimed burst slot is gone, exactly like an unclaimed ordinary slot: the
# window is the same five minutes the ordinary opportunity already uses.
SLOT_WINDOW = timedelta(minutes=5)
POST_REPLY_MIN_COOLDOWN_SECONDS = 60
# A clean model skip should cool briefly rather than locking out an entire 24-60m base interval.
SKIP_COOLDOWN_CAP_SECONDS = 600
# 8-22m micro-continuation corridor bridging the dead zone between burst (15-180s)
# and ordinary slot intervals (24-60m): fires at most once per unanswered round.
MICRO_CONTINUATION_MIN_SECONDS = 8 * 60
MICRO_CONTINUATION_MAX_SECONDS = 22 * 60
MICRO_CONTINUATION_WINDOW = timedelta(minutes=8)
# Only role-share candidates (activity and journal sharing) answer to the share
# probability; reminders, alerts and weather keep their own event authorization.
# ``followup`` (including two-stage emotional afterglow) is intentionally excluded
# from both burst and micro-continuation origins so bounded follow-up arcs never
# trigger follow-on burst bubbles or hijack Stage-2 callbacks.
SHARE_PURPOSES = frozenset({"life", "creation"})
BURST_ORIGIN_PURPOSES = frozenset({"chat", "life", "creation", "affection", "care", "play"})
MICRO_CONTINUATION_ORIGIN_PURPOSES = BURST_ORIGIN_PURPOSES


def sample(parts):
    """A stable draw in [0, 1) from the sealed inputs; never a wall-clock random."""
    return int(digest(list(parts))[:12], 16) / float(16**12)


def effects(value):
    """The tier effects for an already stored value."""
    try:
        name = intensity_preset(value)
    except (AttributeError, ValueError):
        name = "custom"
    return name, dict(INTENSITY_PRESETS[name])


@dataclass(frozen=True)
class BurstSlot:
    """One bounded continuation of a burst round, tied to its original contact."""

    opened_at: datetime
    expires_at: datetime
    index: int
    limit: int
    gap_seconds: int
    origin_contact_id: str

    def document(self):
        return {"index": self.index, "limit": self.limit, "gap_seconds": self.gap_seconds,
                "opened_at": stamp(self.opened_at), "expires_at": stamp(self.expires_at),
                "origin_contact_id": self.origin_contact_id}


@dataclass(frozen=True)
class MicroContinuationSlot:
    """One bounded 8-22m afterthought slot bridging burst (<=3m) and ordinary (24-60m) cadence."""

    opened_at: datetime
    expires_at: datetime
    gap_seconds: int
    origin_contact_id: str

    def document(self):
        return {
            "gap_seconds": self.gap_seconds,
            "opened_at": stamp(self.opened_at),
            "expires_at": stamp(self.expires_at),
            "origin_contact_id": self.origin_contact_id,
        }


def tier(preferences):
    """The tier name and its effects for the current preferences."""
    return effects(preferences.values["proactive_intensity_preset"])


def base_interval_seconds(preferences):
    """The configured slot interval after the tier factor, without the unanswered slowdown."""
    _, preset = tier(preferences)
    return max(1, int(preferences.values["interval_seconds"] * preset["interval_factor"]))


def skip_cooldown_seconds(preferences):
    """Short pacing window after a clean model skip, capped at 10 minutes."""
    return min(base_interval_seconds(preferences), SKIP_COOLDOWN_CAP_SECONDS)


def interval_seconds(preferences, *, unanswered):
    """The ordinary slot interval after the tier factor and tier-calibrated unanswered slowdown."""
    _, preset = tier(preferences)
    preset_start = int(preset.get("unanswered_slowdown_start") or 0)
    preset_max_mult = float(preset.get("unanswered_max_mult") or 0.0)
    if preset_start > 0 or preset_max_mult > 0.0:
        configured_start = int(preferences.values["unanswered_slowdown_start"])
        configured_max = float(preferences.values["unanswered_max_interval_multiplier"])
        effective_start = max(configured_start, preset_start) if preset_start > 0 else configured_start
        effective_max = min(configured_max, preset_max_mult) if preset_max_mult > 0.0 else configured_max
        steps = max(0, int(unanswered) - effective_start + 1)
        multiplier = min(effective_max, 1.0 + steps * 0.35)
        base = math.ceil(preferences.values["interval_seconds"] * multiplier)
    else:
        base = preferences.contact_interval_seconds(unanswered)
    return max(1, int(base * preset["interval_factor"]))


def followup_after_minutes(preferences):
    """Effective follow-up delay scaled by active intensity preset."""
    _, preset = tier(preferences)
    configured = int(preferences.values["contact_followup_after_minutes"])
    factor = float(preset.get("followup_factor") or 1.0)
    if factor >= 1.0:
        return configured
    return max(10, round(configured * factor))


def followup_cooldown_minutes(preferences):
    """Effective follow-up cooldown scaled by active intensity preset."""
    _, preset = tier(preferences)
    configured = int(preferences.values["contact_followup_cooldown_minutes"])
    factor = float(preset.get("followup_cooldown_factor") or 1.0)
    if factor >= 1.0:
        return configured
    return max(15, round(configured * factor))


def idle_seconds(preferences):
    """The first opportunity after input, after the tier factor."""
    _, preset = tier(preferences)
    return max(0, int(preferences.values["idle_seconds"] * preset["idle_factor"]))


def burst_limit(preferences):
    """Messages allowed in one round; 1 means no burst continuation."""
    if not preferences.values["enable_proactive_burst"]:
        return 1
    name, preset = tier(preferences)
    if name == "off":
        return 1
    configured = preferences.values["proactive_burst_max_messages"]
    if preset["burst_messages"] <= 0:
        return max(1, configured)
    return max(1, min(configured, preset["burst_messages"]))


def body_chars(preferences):
    """A body-length hint, or 0 when neither the field nor the tier sets one."""
    _, preset = tier(preferences)
    return preferences.values["proactive_intensity_body_chars"] or preset["body_chars"]


class ContactRhythm:
    def __init__(self, runtime):
        self.runtime = runtime
        self.native_reply_activity = None

    # ---- intensity tier -------------------------------------------------
    tier = staticmethod(tier)
    base_interval_seconds = staticmethod(base_interval_seconds)
    skip_cooldown_seconds = staticmethod(skip_cooldown_seconds)
    interval_seconds = staticmethod(interval_seconds)
    followup_after_minutes = staticmethod(followup_after_minutes)
    followup_cooldown_minutes = staticmethod(followup_cooldown_minutes)
    idle_seconds = staticmethod(idle_seconds)
    burst_limit = staticmethod(burst_limit)
    body_chars = staticmethod(body_chars)

    def first_opening(self, context, preferences, at, *, input_at):
        """Return the first eligible time, or None while a native reply is still active."""
        from companion_v2.conversation.native_turns import turns_available

        live_sent_at = None
        if self.native_reply_activity is not None:
            active, live_sent_at = self.native_reply_activity(context)
            if active:
                return None

        idle = self.idle_seconds(preferences)
        first = input_at + timedelta(seconds=idle)
        burst_gap = (preferences.values["proactive_burst_gap_min_seconds"]
                     if preferences.values["enable_proactive_burst"] else 0)
        configured_idle = preferences.values["idle_seconds"]
        after_reply = timedelta(seconds=max(idle, burst_gap, min(configured_idle, POST_REPLY_MIN_COOLDOWN_SECONDS)))
        if not after_reply:
            return first
        params = (context.key, stamp(first - after_reply), stamp(at))
        at_stamp = params[2]
        lower_stamp = params[1]
        legacy_max = cached_read(
            self.runtime,
            ("rhythm.legacy_max_delivered", context.key),
            frozenset({"conversation_sent_history"}),
            lambda: (
                row["at"]
                if (row := self.runtime.read_one(
                    "SELECT MAX(delivered_at) AS at FROM conversation_sent_history WHERE origin_key = ?",
                    (context.key,),
                ))
                else None
            ),
        )
        if legacy_max is None or legacy_max <= lower_stamp:
            legacy_at = None
        elif legacy_max <= at_stamp:
            legacy_at = legacy_max
        else:
            row = self.runtime.read_one("""SELECT MAX(delivered_at) AS at FROM conversation_sent_history
                WHERE origin_key = ? AND delivered_at > ? AND delivered_at <= ?""", params)
            legacy_at = row["at"] if row else None
        native_at = None
        if turns_available(self.runtime):
            native_max = cached_read(
                self.runtime,
                ("rhythm.native_max_sent", context.key),
                frozenset({"conversation_native_turns"}),
                lambda: (
                    row["at"]
                    if (row := self.runtime.read_one(
                        "SELECT MAX(last_sent_at) AS at FROM conversation_native_turns WHERE context_key = ?",
                        (context.key,),
                    ))
                    else None
                ),
            )
            if native_max is None or native_max <= lower_stamp:
                native_at = None
            elif native_max <= at_stamp:
                native_at = native_max
            else:
                row = self.runtime.read_one("""SELECT MAX(last_sent_at) AS at FROM conversation_native_turns
                    WHERE context_key = ? AND last_sent_at > ? AND last_sent_at <= ?""", params)
                native_at = row["at"] if row else None
        latest = max((datetime.fromisoformat(value) for value in (legacy_at, native_at)
                      if value), default=first - after_reply)
        if live_sent_at is not None:
            latest = max(latest, live_sent_at)
        return latest + after_reply

    # ---- hourly activity curve ------------------------------------------
    def hour_allows(self, context, preferences, opened_at, *, observed_at=None, curve=None):
        """Voluntary opportunity weighting by the relationship's local hour.

        The curve is opt-in: an unconfigured deployment keeps the exact slot grid
        it had, and an enabled curve only removes slots that fall in the
        relationship's less active local hours. The draw is seeded by the sealed
        slot, so polling never re-rolls it. Event producers may use the current
        observation's hour while sharing that stable slot: a long interval must
        not apply yesterday's afternoon weight to a news item found overnight.
        """
        if not preferences.values["proactive_hour_activity_enabled"]:
            return True
        if isinstance(curve, (tuple, list)) and len(curve) == 24:
            weights = tuple(max(CURVE_FLOOR, min(CURVE_CEILING, float(value))) for value in curve)
        else:
            weights = hour_activity_curve(preferences.values["proactive_hour_activity_curve"])
        zone = ZoneInfo(preferences.values["quiet_timezone"])
        weight = weights[(observed_at or opened_at).astimezone(zone).hour]
        share = min(1.0, weight / max(weights))
        return sample([context.key, "hour-activity", stamp(opened_at)]) < share

    # ---- burst rounds ----------------------------------------------------
    def _window_reset_watermark(self, context) -> tuple[int, str]:
        if self.runtime is None or context is None:
            return 0, ""
        scope = getattr(context, "scope", None)
        if scope is None:
            return 0, ""
        from companion_v2.conversation.reset import boundary
        from companion_v2.execution.models import TaskError
        from companion_v2.storage.runtime import StorageOpenError

        try:
            reset = boundary(self.runtime, scope)
        except (StorageOpenError, TaskError):
            raise
        except (AttributeError, TypeError, ValueError):
            return 0, ""
        if not isinstance(reset, dict):
            return 0, ""
        return int(reset.get("background_sequence") or 0), str(reset.get("reset_at") or "")

    def _member_reset_entries(
        self,
        context,
        *,
        member_contexts=None,
        origin_keys: tuple[str, ...] | None = None,
    ) -> list[tuple[str, int, str]]:
        by_key: dict[str, tuple[int, str]] = {}
        for ctx in (member_contexts or ()):
            key = getattr(ctx, "key", None)
            if key and key not in by_key:
                by_key[key] = self._window_reset_watermark(ctx)
        if origin_keys:
            for key in origin_keys:
                if key and key not in by_key:
                    if context is not None and key == getattr(context, "key", None):
                        by_key[key] = self._window_reset_watermark(context)
                    else:
                        by_key[key] = (0, "")
        if not by_key and context is not None and getattr(context, "key", None):
            by_key[context.key] = self._window_reset_watermark(context)
        return [(key, *by_key[key]) for key in sorted(by_key)]

    def last_contact(self, context):
        """The newest non-skip, non-admin post-reset sealed contact of this window with its delivery time."""
        reset_seq, reset_at = self._window_reset_watermark(context)
        row = self.runtime.read_one("""SELECT c.contact_id, c.created_at, c.record_json,
                (SELECT MAX(d.delivered_at) FROM background_deliveries d
                 WHERE d.origin_key = c.origin_key AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                   AND d.rowid > ? AND d.delivered_at > ?
                   AND json_extract(d.request_json, '$.source_ref') = c.contact_id) AS delivered_at
            FROM proactive_contacts c
            WHERE c.origin_key = ?
              AND c.created_at > ?
              AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0
              AND COALESCE(json_extract(c.record_json, '$.decision'), 'send') != 'skip'
              AND COALESCE(json_extract(c.record_json, '$.transient_model_failure'), 0) = 0
            ORDER BY c.created_at DESC, c.contact_id DESC LIMIT 1""", (reset_seq, reset_at, context.key, reset_at))
        return self._contact_history(row)

    @staticmethod
    def _contact_history(row):
        """Read stored contact metadata with timestamps safe for timeline comparisons."""
        if row is None:
            return None
        try:
            record = json.loads(row["record_json"])
            created_at = datetime.fromisoformat(row["created_at"])
            delivered_at = (datetime.fromisoformat(row["delivered_at"])
                            if row["delivered_at"] is not None else None)
        except (TypeError, ValueError):
            return None
        if (not isinstance(record, dict) or created_at.tzinfo is None
                or (delivered_at is not None and delivered_at.tzinfo is None)):
            return None
        purpose = record.get("purpose")
        origin = record.get("automatic_origin")
        is_micro = isinstance(origin, dict) and isinstance(origin.get("micro_continuation_event"), dict)
        is_burst = isinstance(origin, dict) and isinstance(origin.get("burst_event"), dict)
        followup_marker = origin.get("followup_event") if isinstance(origin, dict) else None
        is_afterglow = bool(
            purpose == "followup"
            or (isinstance(origin, dict) and (
                origin.get("unanswered_afterglow") is True
                or origin.get("afterglow_stage") in (1, 2)
            ))
            or (isinstance(followup_marker, dict) and (
                followup_marker.get("afterglow") is True
                or followup_marker.get("afterglow_stage") in (1, 2)
            ))
        )
        return {"contact_id": row["contact_id"], "created_at": created_at,
                "delivered_at": delivered_at,
                "purpose": purpose if isinstance(purpose, str) else "",
                "is_micro_continuation": is_micro,
                "is_burst": is_burst,
                "is_afterglow": is_afterglow}

    def _has_active_afterglow(self, context, at, interaction, *, group_contexts=None) -> bool:
        """True when an unexpired, unsuperseded two-stage emotional afterglow is pending."""
        if self.runtime is None or context is None:
            return False
        from .afterglow import AfterglowStateStore, dedupe_contexts

        contexts = dedupe_contexts(group_contexts, context)
        return AfterglowStateStore(self.runtime).live_for_group(
            contexts,
            at=at,
            last_input_at=(interaction.get("last_input_at") if isinstance(interaction, dict) else None),
            clear_dead=False,
        ) is not None

    @staticmethod
    def _round_length(interaction):
        return interaction["contacts_since_last_input"] if interaction else 0

    def burst_slot(self, context, preferences, at, *, interaction, last_contact, group_contexts=None):
        """The next message of an open burst round, bounded by the configured tier and gaps.

        Disabled by default (``enable_proactive_burst=False`` yields ``limit=1``).
        When explicitly enabled, continues only from a confirmed conversational or
        share contact and never stacks behind an unresolved delivery.
        """
        limit = self.burst_limit(preferences)
        run = self._round_length(interaction)
        if limit <= 1 or not 0 < run < limit or preferences.reason("chat"):
            return None
        if interaction and interaction.get("unresolved_contacts"):
            return None
        if (last_contact is None or last_contact.get("delivered_at") is None
                or last_contact.get("is_micro_continuation")
                or last_contact.get("is_afterglow")
                or last_contact["purpose"] not in BURST_ORIGIN_PURPOSES):
            return None
        if self._has_active_afterglow(context, at, interaction, group_contexts=group_contexts):
            return None
        gap = self.burst_gap(context, preferences, last_contact["contact_id"])
        anchor_at = last_contact["delivered_at"]
        opened = anchor_at + timedelta(seconds=gap)
        expires = opened + min(timedelta(seconds=gap), SLOT_WINDOW)
        if at < opened or at >= expires:
            return None
        return BurstSlot(opened, expires, run, limit, gap, last_contact["contact_id"])

    def burst_gap(self, context, preferences, origin_contact_id):
        """The deterministic gap after one contact; the same round never re-rolls it."""
        low = preferences.values["proactive_burst_gap_min_seconds"]
        high = max(low, preferences.values["proactive_burst_gap_max_seconds"])
        gap = low + int(sample([context.key, origin_contact_id, "burst-gap"]) * (high - low + 1))
        return min(gap, high)

    def _effective_burst_counts(
        self,
        context,
        at,
        interaction,
        *,
        exclude_contact_id: str = "",
        origin_keys: tuple[str, ...] | None = None,
        member_contexts=None,
    ):
        from companion_v2.delivery.history import UNRESOLVED_LOOKBACK

        run = self._round_length(interaction)
        unresolved = int(interaction.get("unresolved_contacts") or 0) if interaction else 0
        excluded_ref = str(exclude_contact_id or "").strip()
        if not excluded_ref or self.runtime is None or interaction is None:
            return run, unresolved
        entries = self._member_reset_entries(
            context, member_contexts=member_contexts, origin_keys=origin_keys,
        )
        at_stamp = stamp(at)
        unresolved_cutoff = stamp(at - UNRESOLVED_LOOKBACK)
        last_input_at = str(interaction.get("last_input_at") or "")
        if unresolved > 0:
            unres_refs: set[str] = set()
            for key, reset_seq, reset_at in entries:
                lower_unres = max(unresolved_cutoff, reset_at) if reset_at else unresolved_cutoff
                rows = self.runtime.read_all(
                    """SELECT DISTINCT json_extract(request_json, '$.source_ref') AS ref
                       FROM background_deliveries
                       WHERE origin_key = ? AND owner = 'proactive.contact'
                         AND state IN ('dispatched', 'accepted', 'unknown')
                         AND dispatched_at >= ? AND dispatched_at <= ? AND rowid > ?
                         AND COALESCE(json_extract(request_json, '$.source_ref'), '') != ?""",
                    (key, lower_unres, at_stamp, reset_seq, excluded_ref),
                )
                for row in rows:
                    if row["ref"]:
                        unres_refs.add(str(row["ref"]))
            unresolved = min(unresolved, len(unres_refs))
        self_delivered = False
        for key, reset_seq, reset_at in entries:
            lower_at = max(last_input_at, reset_at) if reset_at else last_input_at
            row_self = self.runtime.read_one(
                """SELECT 1 FROM background_deliveries
                   WHERE origin_key = ? AND owner = 'proactive.contact' AND state = 'delivered'
                     AND delivered_at > ? AND delivered_at <= ? AND rowid > ?
                     AND COALESCE(json_extract(request_json, '$.source_ref'), '') = ?
                   LIMIT 1""",
                (key, lower_at, at_stamp, reset_seq, excluded_ref),
            )
            if row_self is not None:
                self_delivered = True
                break
        if self_delivered and run > 0:
            # Guard against double-decrementing when ``interaction`` already excluded ``excluded_ref``.
            other_refs: set[str] = set()
            for key, reset_seq, reset_at in entries:
                lower_at = max(last_input_at, reset_at) if reset_at else last_input_at
                rows = self.runtime.read_all(
                    """SELECT DISTINCT json_extract(request_json, '$.source_ref') AS ref
                       FROM background_deliveries
                       WHERE origin_key = ? AND owner = 'proactive.contact' AND state = 'delivered'
                         AND delivered_at > ? AND delivered_at <= ? AND rowid > ?
                         AND COALESCE(json_extract(request_json, '$.source_ref'), '') != ?""",
                    (key, lower_at, at_stamp, reset_seq, excluded_ref),
                )
                for row in rows:
                    if row["ref"]:
                        other_refs.add(str(row["ref"]))
            run = min(run, len(other_refs))
        return run, unresolved

    def validate_burst(
        self,
        context,
        preferences,
        marker,
        at,
        *,
        interaction,
        exclude_contact_id: str = "",
        origin_keys: tuple[str, ...] | None = None,
        member_contexts=None,
    ):
        """Re-derive the sealed burst slot from its own origin contact and round."""
        expected = {"index", "limit", "gap_seconds", "opened_at", "expires_at", "origin_contact_id"}
        if not isinstance(marker, dict) or set(marker) != expected:
            return False
        entries = self._member_reset_entries(
            context, member_contexts=member_contexts, origin_keys=origin_keys,
        )
        reset_by_key = {key: (seq, reset_at) for key, seq, reset_at in entries}
        keys = tuple(reset_by_key)
        marks = ",".join("?" for _ in keys)
        limit = self.burst_limit(preferences)
        run, unresolved = self._effective_burst_counts(
            context, at, interaction, exclude_contact_id=exclude_contact_id,
            origin_keys=keys, member_contexts=member_contexts,
        )
        if (limit <= 1 or preferences.reason("chat") or not 0 < marker["index"] < limit
                or not 0 < run <= marker["index"] or marker["limit"] != limit):
            return False
        if unresolved:
            return False
        row = self.runtime.read_one(f"""SELECT c.origin_key, c.contact_id, c.created_at, c.record_json,
                (SELECT MAX(d.delivered_at) FROM background_deliveries d
                 WHERE d.origin_key = c.origin_key AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                   AND json_extract(d.request_json, '$.source_ref') = c.contact_id) AS delivered_at
            FROM proactive_contacts c
            WHERE c.contact_id = ? AND c.origin_key IN ({marks})""", (marker["origin_contact_id"], *keys))
        if row is not None:
            row_keys = row.keys() if hasattr(row, "keys") else ()
            row_origin = row["origin_key"] if "origin_key" in row_keys else context.key
            owner_seq, owner_reset_at = reset_by_key.get(row_origin, (0, ""))
            if owner_reset_at and (row["created_at"] <= owner_reset_at or (row["delivered_at"] or "") <= owner_reset_at):
                return False
            if owner_seq > 0:
                valid_del = self.runtime.read_one(
                    """SELECT 1 FROM background_deliveries
                       WHERE origin_key = ? AND owner = 'proactive.contact' AND state = 'delivered'
                         AND rowid > ? AND json_extract(request_json, '$.source_ref') = ?
                       LIMIT 1""",
                    (row_origin, owner_seq, row["contact_id"]),
                )
                if valid_del is None:
                    return False
        contact = self._contact_history(row)
        if (contact is None or contact["purpose"] not in BURST_ORIGIN_PURPOSES
                or contact.get("is_micro_continuation")
                or contact.get("is_afterglow")
                or contact["delivered_at"] is None):
            return False
        gap = self.burst_gap(context, preferences, contact["contact_id"])
        if gap != marker["gap_seconds"]:
            return False
        opened = contact["delivered_at"] + timedelta(seconds=gap)
        expires = opened + min(timedelta(seconds=gap), SLOT_WINDOW)
        return (stamp(opened) == marker["opened_at"]
                and stamp(expires) == marker["expires_at"] and opened <= at < expires)

    # ---- 8-22m micro-continuation corridor -------------------------------
    @staticmethod
    def micro_continuation_enabled(preferences) -> bool:
        """Enabled on live/high_private presets or when burst is explicitly on (never on off)."""
        name, _ = tier(preferences)
        if name == "off":
            return False
        return name in ("live", "high_private") or bool(preferences.values.get("enable_proactive_burst"))

    @staticmethod
    def micro_continuation_gap(context, origin_contact_id: str) -> int:
        """Deterministic gap in [8m, 22m] seeded by (context, origin_contact_id)."""
        span = MICRO_CONTINUATION_MAX_SECONDS - MICRO_CONTINUATION_MIN_SECONDS
        gap = MICRO_CONTINUATION_MIN_SECONDS + int(
            sample([context.key, origin_contact_id, "micro-continuation-gap"]) * (span + 1)
        )
        return min(gap, MICRO_CONTINUATION_MAX_SECONDS)

    def micro_continuation_slot(self, context, preferences, at, *, interaction, last_contact, group_contexts=None):
        """Return one bounded 8-22m afterthought slot when base_interval exceeds the corridor.

        Strictly isolated from burst rounds (never adds a 4th message after a
        multi-bubble burst) and from two-stage emotional afterglow arcs (never
        hijacks Stage-1 or crowds out Stage-2).
        """
        if not self.micro_continuation_enabled(preferences) or preferences.reason("chat"):
            return None
        if not interaction or interaction.get("unresolved_contacts"):
            return None
        unanswered_rounds = int(
            interaction.get("unanswered_rounds_since_last_input", interaction.get("contacts_since_last_input", 0))
        )
        raw_contacts = self._round_length(interaction)
        if unanswered_rounds != 1 or raw_contacts != 1:
            return None
        if (last_contact is None or last_contact.get("delivered_at") is None
                or last_contact.get("is_micro_continuation")
                or last_contact.get("is_burst")
                or last_contact.get("is_afterglow")
                or last_contact["purpose"] not in MICRO_CONTINUATION_ORIGIN_PURPOSES):
            return None
        if self._has_active_afterglow(context, at, interaction, group_contexts=group_contexts):
            return None
        gap = self.micro_continuation_gap(context, last_contact["contact_id"])
        if self.base_interval_seconds(preferences) <= gap:
            return None
        opened = last_contact["delivered_at"] + timedelta(seconds=gap)
        expires = opened + MICRO_CONTINUATION_WINDOW
        if at < opened or at >= expires:
            return None
        return MicroContinuationSlot(opened, expires, gap, last_contact["contact_id"])

    def validate_micro_continuation(
        self,
        context,
        preferences,
        marker,
        at,
        *,
        interaction,
        exclude_contact_id: str = "",
        origin_keys: tuple[str, ...] | None = None,
        member_contexts=None,
    ) -> bool:
        """Re-derive and validate a sealed 8-22m micro-continuation marker."""
        expected = {"gap_seconds", "opened_at", "expires_at", "origin_contact_id"}
        if not isinstance(marker, dict) or set(marker) != expected:
            return False
        if not self.micro_continuation_enabled(preferences) or preferences.reason("chat"):
            return False
        entries = self._member_reset_entries(
            context, member_contexts=member_contexts, origin_keys=origin_keys,
        )
        reset_by_key = {key: (seq, reset_at) for key, seq, reset_at in entries}
        keys = tuple(reset_by_key)
        marks = ",".join("?" for _ in keys)
        effective_contacts, unresolved = self._effective_burst_counts(
            context, at, interaction, exclude_contact_id=exclude_contact_id,
            origin_keys=keys, member_contexts=member_contexts,
        )
        if unresolved or effective_contacts != 1:
            return False
        unanswered_rounds = int(
            interaction.get("unanswered_rounds_since_last_input", interaction.get("contacts_since_last_input", 0))
        ) if interaction else 0
        # Query group-wide (or single-window) distinct round count excluding self with
        # per-member /reset boundaries so multi-account groups never diverge from ``group_interaction``.
        effective_rounds = unanswered_rounds
        if exclude_contact_id and self.runtime is not None and interaction is not None:
            last_input_at = str(interaction.get("last_input_at") or "")
            at_stamp = stamp(at)
            excluded_ref = str(exclude_contact_id).strip()
            round_ids: set[str] = set()
            for key, reset_seq, reset_at in entries:
                lower_at = max(last_input_at, reset_at) if reset_at else last_input_at
                rows = self.runtime.read_all(
                    """SELECT DISTINCT COALESCE(
                           NULLIF(json_extract(c.record_json, '$.burst_round_origin_id'), ''),
                           NULLIF(json_extract(c.record_json, '$.automatic_origin.burst_event.origin_contact_id'), ''),
                           json_extract(d.request_json, '$.source_ref')
                       ) AS round_key
                       FROM background_deliveries d
                       LEFT JOIN proactive_contacts c
                         ON c.contact_id = json_extract(d.request_json, '$.source_ref')
                       WHERE d.origin_key = ? AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                         AND d.delivered_at > ? AND d.delivered_at <= ? AND d.rowid > ?
                         AND COALESCE(json_extract(d.request_json, '$.source_ref'), '') != ?""",
                    (key, lower_at, at_stamp, reset_seq, excluded_ref),
                )
                for r in rows:
                    if r["round_key"]:
                        round_ids.add(str(r["round_key"]))
            effective_rounds = len(round_ids)
        if effective_rounds != 1:
            return False
        if self._has_active_afterglow(context, at, interaction, group_contexts=member_contexts):
            return False
        row = self.runtime.read_one(f"""SELECT c.origin_key, c.contact_id, c.created_at, c.record_json,
                (SELECT MAX(d.delivered_at) FROM background_deliveries d
                 WHERE d.origin_key = c.origin_key AND d.owner = 'proactive.contact' AND d.state = 'delivered'
                   AND json_extract(d.request_json, '$.source_ref') = c.contact_id) AS delivered_at
            FROM proactive_contacts c
            WHERE c.contact_id = ? AND c.origin_key IN ({marks})""", (marker["origin_contact_id"], *keys))
        if row is not None:
            row_keys = row.keys() if hasattr(row, "keys") else ()
            row_origin = row["origin_key"] if "origin_key" in row_keys else context.key
            owner_seq, owner_reset_at = reset_by_key.get(row_origin, (0, ""))
            if owner_reset_at and (row["created_at"] <= owner_reset_at or (row["delivered_at"] or "") <= owner_reset_at):
                return False
            if owner_seq > 0:
                valid_del = self.runtime.read_one(
                    """SELECT 1 FROM background_deliveries
                       WHERE origin_key = ? AND owner = 'proactive.contact' AND state = 'delivered'
                         AND rowid > ? AND json_extract(request_json, '$.source_ref') = ?
                       LIMIT 1""",
                    (row_origin, owner_seq, row["contact_id"]),
                )
                if valid_del is None:
                    return False
        contact = self._contact_history(row)
        if (contact is None or contact["delivered_at"] is None
                or contact.get("is_micro_continuation")
                or contact.get("is_burst")
                or contact.get("is_afterglow")
                or contact["purpose"] not in MICRO_CONTINUATION_ORIGIN_PURPOSES):
            return False
        gap = self.micro_continuation_gap(context, contact["contact_id"])
        if gap != marker["gap_seconds"] or self.base_interval_seconds(preferences) <= gap:
            return False
        opened = contact["delivered_at"] + timedelta(seconds=gap)
        expires = opened + MICRO_CONTINUATION_WINDOW
        return (stamp(opened) == marker["opened_at"]
                and stamp(expires) == marker["expires_at"] and opened <= at < expires)

    # ---- closing silence -------------------------------------------------
    def closing_hold(self, preferences, at, *, interaction, last_contact):
        """The instant a closing silence ends, while a run of contacts is unwinding.

        Continuous voluntary contact ends in a held silence instead of an endless
        monologue; a new accepted input, or the end of the grace period, releases
        the ordinary slot again.
        """
        grace = preferences.values["proactive_closing_grace_minutes"]
        threshold = preferences.values["proactive_closing_contacts_threshold"]
        if grace <= 0 or threshold <= 0 or last_contact is None:
            return None
        _, preset = self.tier(preferences)
        preset_threshold = int(preset.get("closing_threshold") or 0)
        effective_threshold = max(threshold, preset_threshold) if preset_threshold > 0 else threshold
        if self._round_length(interaction) < effective_threshold:
            return None
        hold = last_contact["created_at"] + timedelta(minutes=grace)
        return hold if at < hold else None

    # ---- share probability ----------------------------------------------
    def share_allowed(self, context, preferences, opportunity_id, *, purpose):
        """V1's proactive share probability, applied to role-share candidates only.

        The draw is seeded by the sealed opportunity, so a suppressed share is
        suppressed for good instead of reappearing on the next tick.
        """
        if purpose not in SHARE_PURPOSES:
            return True
        probability = preferences.values["proactive_share_probability"]
        if probability >= 100:
            return True
        if probability <= 0:
            return False
        return sample([context.key, "share-probability", opportunity_id, purpose]) < probability / 100.0
