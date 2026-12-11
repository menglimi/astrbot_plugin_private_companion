"""Voluntary rhythm: burst rounds, local-hour weighting and closing silence.

V1 shaped proactive timing with a burst follow-up, an hourly activity curve, an
intensity tier, a closing grace period and a per-moment share probability. V2
keeps those inputs in the existing ``proactive.contact`` preference group and
applies them where the single automatic opportunity is already decided, so no
second scheduler and no second send path appears.

Every value this module reads is registered configuration; every decision it
returns is a bound on an existing window (interval, idle gate, opportunity
width, 24-hour allowance). A rhythm decision can only hold a voluntary contact
back: it never widens an allowance, changes an audience or waives a rule.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
import json
from zoneinfo import ZoneInfo

from companion_v2.execution.models import digest, stamp
from companion_v2.storage.read_cache import cached_read

from .configuration import CURVE_CEILING, CURVE_FLOOR, INTENSITY_PRESETS, hour_activity_curve, intensity_preset


# An unclaimed burst slot is gone, exactly like an unclaimed ordinary slot: the
# window is the same five minutes the ordinary opportunity already uses.
SLOT_WINDOW = timedelta(minutes=5)
POST_REPLY_MIN_COOLDOWN_SECONDS = 60
# Only role-share candidates (activity and journal sharing) answer to the share
# probability; reminders, alerts and weather keep their own event authorization.
SHARE_PURPOSES = frozenset({"life", "creation"})
BURST_ORIGIN_PURPOSES = frozenset({"chat", "life", "creation", "affection", "care", "play", "followup"})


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


def tier(preferences):
    """The tier name and its effects for the current preferences."""
    return effects(preferences.values["proactive_intensity_preset"])


def base_interval_seconds(preferences):
    """The configured slot interval after the tier factor, without the unanswered slowdown."""
    _, preset = tier(preferences)
    return max(1, int(preferences.values["interval_seconds"] * preset["interval_factor"]))


def interval_seconds(preferences, *, unanswered):
    """The ordinary slot interval after the tier factor and the unanswered slowdown."""
    _, preset = tier(preferences)
    base = preferences.contact_interval_seconds(unanswered)
    return max(1, int(base * preset["interval_factor"]))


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
    interval_seconds = staticmethod(interval_seconds)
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
    def last_contact(self, context):
        """The newest sealed contact of this window with its recorded purpose."""
        row = self.runtime.read_one("""SELECT c.contact_id, c.created_at, c.record_json,
                (SELECT MAX(d.delivered_at) FROM background_deliveries d
                 WHERE d.owner = 'proactive.contact' AND d.state = 'delivered'
                   AND json_extract(d.request_json, '$.source_ref') = c.contact_id) AS delivered_at
            FROM proactive_contacts c
            WHERE c.origin_key = ? ORDER BY c.created_at DESC, c.contact_id DESC LIMIT 1""", (context.key,))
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
        return {"contact_id": row["contact_id"], "created_at": created_at,
                "delivered_at": delivered_at,
                "purpose": purpose if isinstance(purpose, str) else ""}

    @staticmethod
    def _round_length(interaction):
        return interaction["contacts_since_last_input"] if interaction else 0

    def burst_slot(self, context, preferences, at, *, interaction, last_contact):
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
                or last_contact["purpose"] not in BURST_ORIGIN_PURPOSES):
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

    def _effective_burst_counts(self, context, at, interaction, *, exclude_contact_id: str = ""):
        run = self._round_length(interaction)
        unresolved = int(interaction.get("unresolved_contacts") or 0) if interaction else 0
        excluded_ref = str(exclude_contact_id or "").strip()
        if not excluded_ref or self.runtime is None or interaction is None:
            return run, unresolved
        at_stamp = stamp(at)
        last_input_at = str(interaction.get("last_input_at") or "")
        if unresolved > 0:
            row_unres = self.runtime.read_one(
                """SELECT COUNT(DISTINCT json_extract(request_json, '$.source_ref')) AS cnt
                   FROM background_deliveries
                   WHERE origin_key = ? AND owner = 'proactive.contact'
                     AND state IN ('dispatched', 'accepted', 'unknown')
                     AND dispatched_at <= ?
                     AND COALESCE(json_extract(request_json, '$.source_ref'), '') != ?""",
                (context.key, at_stamp, excluded_ref),
            )
            if row_unres is not None:
                unresolved = min(unresolved, int(row_unres["cnt"] or 0))
        row_self_delivered = self.runtime.read_one(
            """SELECT 1 FROM background_deliveries
               WHERE origin_key = ? AND owner = 'proactive.contact' AND state = 'delivered'
                 AND delivered_at > ? AND delivered_at <= ?
                 AND COALESCE(json_extract(request_json, '$.source_ref'), '') = ?
               LIMIT 1""",
            (context.key, last_input_at, at_stamp, excluded_ref),
        )
        if row_self_delivered is not None and run > 0:
            # Guard against double-decrementing when ``interaction`` already excluded ``excluded_ref``.
            row_other_delivered = self.runtime.read_one(
                """SELECT COUNT(DISTINCT json_extract(request_json, '$.source_ref')) AS cnt
                   FROM background_deliveries
                   WHERE origin_key = ? AND owner = 'proactive.contact' AND state = 'delivered'
                     AND delivered_at > ? AND delivered_at <= ?
                     AND COALESCE(json_extract(request_json, '$.source_ref'), '') != ?""",
                (context.key, last_input_at, at_stamp, excluded_ref),
            )
            if row_other_delivered is not None:
                run = min(run, int(row_other_delivered["cnt"] or 0))
        return run, unresolved

    def validate_burst(self, context, preferences, marker, at, *, interaction, exclude_contact_id: str = ""):
        """Re-derive the sealed burst slot from its own origin contact and round."""
        expected = {"index", "limit", "gap_seconds", "opened_at", "expires_at", "origin_contact_id"}
        if not isinstance(marker, dict) or set(marker) != expected:
            return False
        limit = self.burst_limit(preferences)
        run, unresolved = self._effective_burst_counts(
            context, at, interaction, exclude_contact_id=exclude_contact_id,
        )
        if (limit <= 1 or preferences.reason("chat") or not 0 < marker["index"] < limit
                or not 0 < run <= marker["index"] or marker["limit"] != limit):
            return False
        if unresolved:
            return False
        row = self.runtime.read_one("""SELECT c.contact_id, c.created_at, c.record_json,
                (SELECT MAX(d.delivered_at) FROM background_deliveries d
                 WHERE d.owner = 'proactive.contact' AND d.state = 'delivered'
                   AND json_extract(d.request_json, '$.source_ref') = c.contact_id) AS delivered_at
            FROM proactive_contacts c
            WHERE c.contact_id = ? AND c.origin_key = ?""", (marker["origin_contact_id"], context.key))
        contact = self._contact_history(row)
        if (contact is None or contact["purpose"] not in BURST_ORIGIN_PURPOSES
                or contact["delivered_at"] is None):
            return False
        gap = self.burst_gap(context, preferences, contact["contact_id"])
        if gap != marker["gap_seconds"]:
            return False
        opened = contact["delivered_at"] + timedelta(seconds=gap)
        expires = opened + min(timedelta(seconds=gap), SLOT_WINDOW)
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
        if self._round_length(interaction) < threshold:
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
