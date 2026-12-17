"""Morning contact producer: one role greeting, then at most one wake nudge.

The producer only reads typed routine/device/receipt data and returns a normal
``ContactIntent``.  It never sends, never writes its own ledger and never
bypasses the existing proactive gates: the opportunity is queued through the
same ``proactive_contacts`` task id as every other automatic contact.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, time, timedelta
import json
import logging
from zoneinfo import ZoneInfo

from companion_v2.conversation.date_context import period_label
from companion_v2.execution.models import TaskError, digest, require, stamp
from companion_v2.foundation.refs import normalize_utc
from companion_v2.role_work.life.timezone_policy import (
    resolve_role_timezone_policy,
    sleep_receipt_plausible_for_wake,
)
from companion_v2.identity_policy.private_domain import source_ref as restore_source_ref
from companion_v2.role_work.life import rest_gate
from companion_v2.storage.read_cache import cached_read
from companion_v2.storage.runtime import table_exists

from .configuration import GROUP
from .contact_models import ContactIntent
from .models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from .morning_rhythm import (
    MORNING_INSTRUCTION, NUDGE_INSTRUCTION, MorningContact, RoutineSample,
    estimate, manual_wake_window, morning_plan, predict_wake_window, rhythm_adjustment, role_wake_at,
)
from .wake_detection import (
    AWAKE_STATES, NEGATIVE, SIGNALS, evidence_from_mobile_snapshot,
    evidence_from_wakeup_session, intent_summary, observe,
)


SLOT_WINDOW = timedelta(minutes=5)
logger = logging.getLogger(__name__)
MORNING_KIND = "morning"
MARKER_KEYS = frozenset({"kind", "action", "episode_key", "local_date", "window_start",
                         "window_end", "confidence", "source", "samples"})
_PROFILE_TABLES = frozenset({
    "conversation_inputs",
    "conversation_batches",
    "conversation_native_observations",
    "proactive_contacts",
    "background_deliveries",
})
_PROFILE_CACHE_BUCKET_SECONDS = 60




def _minutes(value, fallback):
    try:
        hour, minute = str(value).split(":", 1)
        parsed = int(hour) * 60 + int(minute)
    except (TypeError, ValueError):
        return fallback
    return parsed if 0 <= parsed < 1440 else fallback


class WakeContactEvents:
    """Reuse the contact ledger for role-morning and wake-nudge opportunities."""

    def __init__(self, contacts, role_state=None, port=None):
        self.contacts, self.runtime = contacts, contacts.runtime
        self.role_state = role_state
        self.port = port
        self.last_diagnostic = None

    # ---- reads -----------------------------------------------------------
    def _body_sleep(self, context, at):
        if self.role_state is None:
            return {}
        try:
            state = self.role_state.read(context, at=at)
        except (TaskError, ValueError, TypeError, KeyError, AttributeError):
            return {}
        if not isinstance(state, Mapping):
            return {}
        sleep = state.get("sleep_execution")
        if isinstance(sleep, Mapping):
            return sleep
        body = state.get("body_sleep")
        return body if isinstance(body, Mapping) else {}

    def _wake_window(self, preferences, profile, at, zone):
        if not preferences.values["routine_learning_enabled"]:
            return manual_wake_window(
                at=at,
                zone=zone.key,
                morning_start_minutes=_minutes(preferences.values["wake_morning_start"], 300),
                morning_end_minutes=_minutes(preferences.values["wake_morning_end"], 690),
            )
        return predict_wake_window(
            profile,
            at=at,
            zone=zone.key,
            confidence_floor=preferences.values["morning_wake_confidence_floor"],
        )

    def _role_woke_at(self, context, at, profile, zone, confidence_floor=0.2, *, window=None):
        """The role's own wake receipt, or the active window opening as fallback.

        Role state is optional. An installation without an enabled body clock
        still gets the configured daily morning rhythm: once the wake window
        opens, the role may greet first. This never uses user silence as
        evidence.
        """
        body_sleep = self._body_sleep(context, at)
        woke = role_wake_at(body_sleep)
        if woke is not None:
            tz_policy = resolve_role_timezone_policy(self.runtime, context, user_timezone=zone.key)
            if sleep_receipt_plausible_for_wake(self.runtime, context, body_sleep, policy=tz_policy):
                return woke
        active_window = window or predict_wake_window(profile, at=at, zone=zone.key,
                                                      confidence_floor=confidence_floor)
        if active_window.source == "manual":
            return active_window.start_at
        return active_window.start_at - timedelta(minutes=15)

    def _port_snapshot(self, context):
        if not callable(self.port):
            return {}
        try:
            value = self.port(context)
        except Exception:
            return {}
        return value if isinstance(value, Mapping) else {}

    def _routine_samples(self, context, at, *, zone, window_days):
        window = max(1, int(window_days))
        cutoff = at - timedelta(days=window)
        batch_cutoff = stamp(cutoff - timedelta(days=1))
        rows = self.runtime.read_all("""SELECT i.event_json
            FROM conversation_inputs i JOIN conversation_batches b ON b.batch_id = i.batch_id
            WHERE b.origin_key = ? AND i.withdrawn = 0
              AND b.created_at >= ?
              AND json_extract(i.event_json, '$.received_at') >= ?
            ORDER BY b.created_at DESC LIMIT 600""",
            (context.key, batch_cutoff, stamp(cutoff)))
        times_by_day: dict[str, set[datetime]] = {}
        for row in rows:
            try:
                payload = json.loads(row["event_json"])
                received = datetime.fromisoformat(payload["received_at"])
            except (TypeError, ValueError, KeyError):
                continue
            if received.tzinfo is None:
                continue
            local = received.astimezone(zone)
            times_by_day.setdefault(local.date().isoformat(), set()).add(received)
        if table_exists(self.runtime, "conversation_native_observations"):
            native_rows = self.runtime.read_all(
                """SELECT observed_at FROM conversation_native_observations
                   WHERE context_key = ? AND kind = 'input'
                     AND delivery_state = 'input_observed'
                     AND observed_at >= ? AND observed_at <= ?
                   ORDER BY observed_at DESC LIMIT 600""",
                (context.key, stamp(cutoff), stamp(at)),
            )
            for row in native_rows:
                try:
                    received = datetime.fromisoformat(row["observed_at"])
                except (TypeError, ValueError, KeyError):
                    continue
                if received.tzinfo is None:
                    continue
                local = received.astimezone(zone)
                times_by_day.setdefault(local.date().isoformat(), set()).add(received)
        contacts_by_day = self._morning_contacts_by_day(context, zone, at=at, window_days=window)
        samples = []
        for day in sorted(set(times_by_day) | set(contacts_by_day)):
            moments = sorted(times_by_day.get(day, ()))
            first = moments[0].astimezone(zone) if moments else None
            contact = contacts_by_day.get(day)
            replied, delay = False, None
            if contact is not None:
                sent = contact["sent_at"]
                after = [moment for moment in moments if moment > sent]
                if after:
                    replied = True
                    delay = max(0, int((after[0] - sent).total_seconds() // 60))
            samples.append(RoutineSample(day,
                wake_minutes=(first.hour * 60 + first.minute) if first is not None else None,
                sleep_minutes=None,
                morning_contact=contact is not None,
                replied_after_contact=replied,
                response_delay_minutes=delay))
        return tuple(samples)

    def _morning_contacts_by_day(self, context, zone, *, at=None, window_days=35):
        ref_at = at or self.contacts.tasks.now()
        cutoff = ref_at - timedelta(days=max(35, int(window_days) + 2))
        rows = self.runtime.read_all("""SELECT c.created_at, c.record_json,
                (SELECT MAX(d.delivered_at) FROM background_deliveries d
                 WHERE d.owner = 'proactive.contact' AND d.state = 'delivered'
                   AND json_extract(d.request_json, '$.source_ref') = c.contact_id) AS delivered_at
            FROM proactive_contacts c
            WHERE c.origin_key = ?
              AND c.created_at >= ?
              AND json_extract(c.record_json, '$.automatic_origin.morning_event.kind') = 'morning'
            ORDER BY c.created_at DESC LIMIT 120""", (context.key, stamp(cutoff)))
        found = {}
        for row in rows:
            try:
                saved = json.loads(row["record_json"])
            except (TypeError, ValueError):
                continue
            if saved.get("decision") == "skip":
                continue
            marker = (saved.get("automatic_origin") or {}).get("morning_event")
            if not isinstance(marker, Mapping) or marker.get("action") != "role_morning":
                continue
            raw = row["delivered_at"] or row["created_at"]
            try:
                sent = datetime.fromisoformat(raw)
            except (TypeError, ValueError):
                continue
            if sent.tzinfo is None:
                continue
            day = sent.astimezone(zone).date().isoformat()
            if day not in found or sent > found[day]["sent_at"]:
                found[day] = {"sent_at": sent}
        return found

    def profile(self, context, at):
        preferences = require(self.contacts.preferences.read(context, observed_at=at))
        return self._profile(context, preferences, at)

    def _profile(self, context, preferences, at):
        zone = ZoneInfo(preferences.values["quiet_timezone"])
        if not preferences.values["routine_learning_enabled"]:
            return estimate((), now=at, zone=zone.key)
        window_days = preferences.values["routine_window_days"]
        bucket = int(at.timestamp() // _PROFILE_CACHE_BUCKET_SECONDS)
        token = getattr(getattr(preferences, "snapshot", None), "resolution_token", None)
        cache_key = (
            "wake_events.profile",
            context.key,
            token,
            zone.key,
            window_days,
            bucket,
        )
        return cached_read(
            self.runtime,
            cache_key,
            _PROFILE_TABLES,
            lambda: estimate(
                self._routine_samples(context, at, zone=zone, window_days=window_days),
                now=at,
                zone=zone.key,
                window_days=window_days,
            ),
        )

    def adjusted_curve(self, context, preferences, at, curve):
        if not preferences.values["morning_chain_enabled"] or not preferences.values["routine_learning_enabled"]:
            return None
        try:
            return rhythm_adjustment(self._profile(context, preferences, at)).apply(curve)
        except (TaskError, ValueError, TypeError, KeyError):
            return None

    def _evidence(self, context, at):
        snapshot = self._port_snapshot(context)
        mobile = snapshot.get("mobile") if isinstance(snapshot.get("mobile"), Mapping) else {}
        wakeup = snapshot.get("wakeup") if isinstance(snapshot.get("wakeup"), Mapping) else {}
        return (*evidence_from_mobile_snapshot(mobile, at=at),
                *evidence_from_wakeup_session(wakeup, at=at))

    def _morning_contact(self, context, observation, at, interaction, zone):
        local = at.astimezone(zone)
        day_start = datetime.combine(local.date(), time.min, tzinfo=zone)
        day_end = datetime.combine(local.date() + timedelta(days=1), time.min, tzinfo=zone)
        rows = self.runtime.read_all("""SELECT c.contact_id, c.created_at, c.record_json,
                (SELECT MAX(d.delivered_at) FROM background_deliveries d
                 WHERE d.owner = 'proactive.contact' AND d.state = 'delivered'
                   AND json_extract(d.request_json, '$.source_ref') = c.contact_id) AS delivered_at
            FROM proactive_contacts c
            WHERE c.origin_key = ?
              AND c.created_at >= ? AND c.created_at < ?
              AND json_extract(c.record_json, '$.automatic_origin.morning_event.kind') = 'morning'
            ORDER BY c.created_at DESC LIMIT 60""", (context.key, stamp(day_start), stamp(day_end)))
        role_sent, nudge_count, last_nudge = None, 0, None
        for row in rows:
            try:
                saved = json.loads(row["record_json"])
            except (TypeError, ValueError):
                continue
            if saved.get("decision") == "skip":
                continue
            marker = (saved.get("automatic_origin") or {}).get("morning_event")
            if not isinstance(marker, Mapping):
                continue
            action = marker.get("action")
            if action not in ("role_morning", "wake_nudge"):
                continue
            raw = row["delivered_at"] or row["created_at"]
            try:
                sent = datetime.fromisoformat(raw)
            except (TypeError, ValueError):
                continue
            if sent.tzinfo is None:
                continue
            if action == "role_morning":
                if role_sent is None or sent > role_sent:
                    role_sent = sent
            elif marker.get("episode_key") == observation.episode_key and row["delivered_at"]:
                nudge_count += 1
                if last_nudge is None or sent > last_nudge:
                    last_nudge = sent
        if role_sent is None:
            return MorningContact()
        replied = None
        if isinstance(interaction, Mapping) and interaction.get("last_input_at"):
            try:
                latest = datetime.fromisoformat(interaction["last_input_at"])
            except (TypeError, ValueError):
                latest = None
            if latest is not None and latest.tzinfo is not None and latest > role_sent:
                replied = latest
        return MorningContact(sent_at=role_sent, user_replied_at=replied,
                              nudge_count=nudge_count, last_nudge_at=last_nudge)

    def _daily_count(self, context, at, zone):
        local = at.astimezone(zone)
        start = datetime.combine(local.date(), time.min, tzinfo=zone)
        end = datetime.combine(local.date() + timedelta(days=1), time.min, tzinfo=zone)
        row = self.runtime.read_one("""SELECT COUNT(*) FROM proactive_contacts
            WHERE origin_key = ?
              AND json_extract(record_json, '$.automatic_origin.morning_event.kind') = 'morning'
              AND json_extract(record_json, '$.automatic_origin.morning_event.action') = 'wake_nudge'
              AND COALESCE(json_extract(record_json, '$.decision'), 'send') != 'skip'
              AND created_at >= ? AND created_at < ?""",
            (context.key, stamp(start), stamp(end)))
        return row[0] if row is not None else 0

    def _latest_private_realtime_interaction_at(self, context, at, *, interaction=None) -> datetime | None:
        """Latest real-time private user input or foreground assistant reply timestamp <= at."""
        at_utc = normalize_utc(at, field="wake backlog time")
        candidates: list[datetime] = []

        def _add(raw):
            if isinstance(raw, datetime):
                dt = raw
            elif isinstance(raw, str) and raw:
                try:
                    dt = datetime.fromisoformat(raw)
                except ValueError:
                    return
            else:
                return
            if dt.tzinfo is None:
                return
            dt_utc = normalize_utc(dt, field="interaction time")
            if dt_utc <= at_utc:
                candidates.append(dt_utc)

        if isinstance(interaction, Mapping):
            _add(interaction.get("last_input_at"))
            _add(interaction.get("last_reply_at"))
        elif self.contacts.history is not None:
            try:
                loaded = self.contacts.history.interaction(context, at, action=GROUP)
            except Exception:
                loaded = None
            if isinstance(loaded, Mapping):
                _add(loaded.get("last_input_at"))
                _add(loaded.get("last_reply_at"))

        at_stamp = stamp(at_utc)
        try:
            row = self.runtime.read_one(
                """SELECT MAX(delivered_at) AS last_reply_at
                   FROM conversation_sent_history
                   WHERE origin_key = ? AND delivered_at <= ?""",
                (context.key, at_stamp),
            )
            if row is not None:
                _add(row["last_reply_at"])
        except Exception:
            pass
        try:
            if table_exists(self.runtime, "conversation_native_observations"):
                row = self.runtime.read_one(
                    """SELECT MAX(observed_at) AS last_reply_at
                       FROM conversation_native_observations
                       WHERE context_key = ? AND kind = 'assistant'
                         AND delivery_state IN ('send_returned', 'delivered')
                         AND observed_at <= ?""",
                    (context.key, at_stamp),
                )
                if row is not None:
                    _add(row["last_reply_at"])
                row_in = self.runtime.read_one(
                    """SELECT MAX(observed_at) AS last_input_at
                       FROM conversation_native_observations
                       WHERE context_key = ? AND kind = 'input'
                         AND delivery_state = 'input_observed'
                         AND observed_at <= ?""",
                    (context.key, at_stamp),
                )
                if row_in is not None:
                    _add(row_in["last_input_at"])
        except Exception:
            pass
        try:
            if table_exists(self.runtime, "conversation_native_turns"):
                row = self.runtime.read_one(
                    """SELECT MAX(last_sent_at) AS last_turn_at
                       FROM conversation_native_turns
                       WHERE context_key = ? AND generation_state = 'completed'
                         AND last_sent_at IS NOT NULL AND last_sent_at <= ?""",
                    (context.key, at_stamp),
                )
                if row is not None:
                    _add(row["last_turn_at"])
        except Exception:
            pass
        return max(candidates) if candidates else None

    def _backlog_superseded_by_interaction(self, context, entries, at, *, interaction=None) -> bool:
        if not entries:
            return False
        latest_entry_at = None
        for entry in entries:
            raw_at = entry.get("at") if isinstance(entry, Mapping) else None
            if not isinstance(raw_at, str) or not raw_at:
                continue
            try:
                parsed = normalize_utc(datetime.fromisoformat(raw_at), field="backlog time")
            except ValueError:
                continue
            if latest_entry_at is None or parsed > latest_entry_at:
                latest_entry_at = parsed
        if latest_entry_at is None:
            return False
        latest_interaction = self._latest_private_realtime_interaction_at(
            context, at, interaction=interaction,
        )
        return latest_interaction is not None and latest_interaction > latest_entry_at

    def _clear_superseded_backlog(self, context, at) -> None:
        try:
            rest_gate.consume(self.runtime, context, now=at, force=True)
        except Exception as error:
            logger.warning("V2 wake backlog supersede cleanup failed error_type=%s", type(error).__name__)

    def _read_backlog_prompt(self, context, at, *, interaction=None):
        """Render pending rest_backlog entries after wake using authorized source reads."""
        try:
            entries = rest_gate.pending(self.runtime, context, now=at)
        except Exception:
            return (), ""
        if not entries:
            return (), ""
        try:
            if rest_gate.active_sleep_execution(self.runtime, context, now=at)["resting"]:
                return (), ""
            life_settings = rest_gate.read_settings(self.runtime, context)
        except Exception:
            return (), ""
        if not life_settings.enable_rest_backlog_reply:
            return (), ""
        if self._backlog_superseded_by_interaction(context, entries, at, interaction=interaction):
            self._clear_superseded_backlog(context, at)
            return (), ""
        texts = []
        sources = getattr(self.contacts, "sources", None)
        for entry in entries:
            raw_text = None
            raw_source = entry.get("source")
            if raw_source is not None and sources is not None:
                try:
                    ref = restore_source_ref(raw_source)
                    checked = sources.validate_reference_for_audience(
                        ref, recipient=context.actor.subject, observed_at=at,
                    )
                    if checked.is_success:
                        row = self.runtime.read_one(
                            """SELECT payload_json FROM sources
                               WHERE source_id = ? AND lineage_id = ? AND source_revision = ?
                                 AND state = 'active'""",
                            (ref.source_id, ref.version.lineage_id, ref.version.revision),
                        )
                        if row is not None and row["payload_json"]:
                            decoded = json.loads(row["payload_json"])
                            if isinstance(decoded, str) and decoded.strip():
                                raw_text = decoded
                except Exception:
                    raw_text = None
            texts.append(raw_text)
        rendered = rest_gate.backlog_prompt(
            entries,
            texts,
            timezone=life_settings.sleep_timezone,
            max_messages=life_settings.max_backlog(),
            now=at,
        )
        return entries, rendered

    def _select_wake_backlog(self, context, preferences, at, *, source=None, interaction=None):
        """Produce a gentle wake-up catch-up contact when held sleep backlog awaits."""
        entries, backlog_text = self._read_backlog_prompt(context, at, interaction=interaction)
        if not entries or not backlog_text:
            return None
        reason = preferences.reason("greeting")
        if reason:
            return None
        zone = ZoneInfo(preferences.values["quiet_timezone"])
        local_date = at.astimezone(zone).date().isoformat()
        episode_key = "wake-backlog:" + digest([
            (entry.get("at"), entry.get("sleep"), entry.get("source")) for entry in entries
        ])
        opportunity = Opportunity(
            "morning-" + digest([context.key, "wake_backlog", episode_key]),
            context.scope,
            at,
            at + SLOT_WINDOW,
        )
        task_id = self.contacts.task_id(context, opportunity)
        if (self.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id = ?", (task_id,))
                or self.runtime.read_one("SELECT 1 FROM proactive_contacts WHERE task_id = ?", (task_id,))):
            return None
        summary = (
            "角色刚睡醒，可顺着当下刚醒来时的自然神态与自身口吻先打声招呼，再顺手接住这些留言（不必逐条机械盘点）：\n"
            + backlog_text
        )
        thought = Thought(
            "morning-thought-" + digest([context.key, "wake_backlog", episode_key]),
            opportunity,
            ThoughtKind.CONVERSATION,
            summary,
            EvidenceSnapshot(context.scope, at, (source,) if source is not None else ()),
            1.0,
        )
        marker = {
            "kind": MORNING_KIND,
            "action": "wake_backlog",
            "episode_key": episode_key,
            "local_date": local_date,
            "window_start": stamp(at),
            "window_end": stamp(at + timedelta(hours=2)),
            "confidence": 1.0,
            "source": "rest_backlog",
            "samples": len(entries),
        }
        return opportunity, (ContactIntent("greeting", thought),), marker

    def select(self, context, preferences, at, *, source=None, interaction=None):
        self.last_diagnostic = None
        if not preferences.values["morning_chain_enabled"]:
            backlog_candidate = self._select_wake_backlog(
                context, preferences, at, source=source, interaction=interaction,
            )
            if backlog_candidate is not None:
                return backlog_candidate
            self.last_diagnostic = {"reason": "morning_chain_disabled"}
            return None
        if not preferences.values["morning_role_greeting_enabled"] and not preferences.values["morning_nudge_enabled"]:
            backlog_candidate = self._select_wake_backlog(
                context, preferences, at, source=source, interaction=interaction,
            )
            if backlog_candidate is not None:
                return backlog_candidate
            self.last_diagnostic = {"reason": "morning_actions_disabled"}
            return None
        reason = preferences.reason("greeting")
        if reason:
            self.last_diagnostic = {"reason": reason}
            return None
        zone = ZoneInfo(preferences.values["quiet_timezone"])
        profile = self._profile(context, preferences, at)
        window = self._wake_window(preferences, profile, at, zone)
        evidence = self._evidence(context, at)
        observation = observe(evidence, at=at, zone=zone.key)
        role_woke = self._role_woke_at(context, at, profile, zone,
                                       preferences.values["morning_wake_confidence_floor"],
                                       window=window)
        if interaction is None and self.contacts.history is not None:
            interaction = self.contacts.history.interaction(context, at, action=GROUP)
        contact = self._morning_contact(context, observation, at, interaction, zone)
        negative = None
        for item in evidence:
            if SIGNALS[item.kind].polarity == NEGATIVE:
                negative = item.observed_at if negative is None else max(negative, item.observed_at)
        last_input = None
        raw_input = (interaction or {}).get("last_input_at")
        if isinstance(raw_input, str):
            try:
                last_input = datetime.fromisoformat(raw_input)
            except ValueError:
                last_input = None
        step = morning_plan(profile, at=at, zone=zone.key, role_woke_at=role_woke,
                            contact=contact,
                            user_last_input_at=last_input,
                            negative_evidence_at=negative,
                            nudge_delay_minutes=preferences.values["morning_nudge_delay_minutes"],
                            max_nudges=preferences.values["morning_nudge_max_attempts"],
                            morning_start_minutes=_minutes(preferences.values["wake_morning_start"], 300),
                            morning_end_minutes=_minutes(preferences.values["wake_morning_end"], 690),
                            wake_confidence_floor=preferences.values["morning_wake_confidence_floor"],
                            window=window)
        self.last_diagnostic = {"reason": step.reason, "next_at": step.due_at,
                                "state": observation.state, "confidence": observation.confidence}
        if step.action == "role_morning" and not preferences.values["morning_role_greeting_enabled"]:
            backlog_candidate = self._select_wake_backlog(
                context, preferences, at, source=source, interaction=interaction,
            )
            if backlog_candidate is not None:
                return backlog_candidate
            self.last_diagnostic = {"reason": "role_morning_disabled", "next_at": step.due_at}
            return None
        if step.action == "wake_nudge" and not preferences.values["morning_nudge_enabled"]:
            backlog_candidate = self._select_wake_backlog(
                context, preferences, at, source=source, interaction=interaction,
            )
            if backlog_candidate is not None:
                return backlog_candidate
            self.last_diagnostic = {"reason": "nudge_disabled", "next_at": step.due_at}
            return None
        if step.action not in ("role_morning", "wake_nudge"):
            backlog_candidate = self._select_wake_backlog(
                context, preferences, at, source=source, interaction=interaction,
            )
            if backlog_candidate is not None:
                return backlog_candidate
            return None
        tz_policy = resolve_role_timezone_policy(self.runtime, context, user_timezone=zone.key)
        role_local = at.astimezone(ZoneInfo(tz_policy.effective_role_timezone))
        if step.action == "role_morning" and tz_policy.is_cross_timezone:
            if role_local.hour < 5 or role_local.hour >= 22:
                self.last_diagnostic = {"reason": "role_nighttime_cross_timezone"}
                return None
        local_date = at.astimezone(zone).date().isoformat()
        episode_key = (f"morning-role:{local_date}" if step.action == "role_morning"
                       else (observation.episode_key or f"morning-nudge:{local_date}"))
        if step.action == "wake_nudge":
            nudge_blocked = None
            if observation.state not in AWAKE_STATES:
                nudge_blocked = {"reason": "wake_state_not_confirmed", "state": observation.state}
            elif observation.confidence < preferences.values["wake_contact_min_confidence"]:
                nudge_blocked = {"reason": "wake_confidence_below_threshold",
                                 "confidence": observation.confidence}
            elif observation.woke_at is not None and at - observation.woke_at > timedelta(
                    minutes=preferences.values["wake_contact_window_minutes"]):
                nudge_blocked = {"reason": "wake_window_elapsed"}
            elif preferences.values["wake_require_device_evidence"] and not any(
                    item.source.startswith("mobile.") for item in observation.evidence):
                nudge_blocked = {"reason": "device_evidence_required"}
            elif self._daily_count(context, at, zone) >= preferences.values["wake_contact_max_daily"]:
                nudge_blocked = {"reason": "wake_daily_cap"}
            if nudge_blocked is not None:
                backlog_candidate = self._select_wake_backlog(
                    context, preferences, at, source=source, interaction=interaction,
                )
                if backlog_candidate is not None:
                    return backlog_candidate
                self.last_diagnostic = nudge_blocked
                return None
        opportunity = Opportunity("morning-" + digest([context.key, step.action, episode_key]),
            context.scope, at, at + SLOT_WINDOW)
        task_id = self.contacts.task_id(context, opportunity)
        if (self.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id = ?", (task_id,))
                or self.runtime.read_one("SELECT 1 FROM proactive_contacts WHERE task_id = ?", (task_id,))):
            backlog_candidate = self._select_wake_backlog(
                context, preferences, at, source=source, interaction=interaction,
            )
            if backlog_candidate is not None:
                return backlog_candidate
            self.last_diagnostic = {"reason": "slot_already_processed"}
            return None
        if step.action == "role_morning":
            summary = MORNING_INSTRUCTION
            _, backlog_text = self._read_backlog_prompt(context, at, interaction=interaction)
            if backlog_text:
                summary = summary + "\n" + backlog_text
        else:
            nudge_note = "注意：上述设备或活跃线索仅代表用户本人刚醒来，不代表角色刚醒。"
            if tz_policy.is_cross_timezone:
                role_period = period_label(role_local.hour)
                nudge_note += (
                    f"角色自身当前当地时间为 {role_local.strftime('%H:%M')}（{role_period}，"
                    f"{tz_policy.effective_role_timezone}），切勿写成角色刚醒或刚起床。"
                )
            summary = NUDGE_INSTRUCTION + "\n" + intent_summary(observation) + "\n" + nudge_note
        thought = Thought("morning-thought-" + digest([context.key, step.action, episode_key]),
            opportunity, ThoughtKind.CONVERSATION, summary,
            EvidenceSnapshot(context.scope, at, (source,) if source is not None else ()), 1.0)
        marker = {"kind": MORNING_KIND, "action": step.action, "episode_key": episode_key,
                  "local_date": local_date, "window_start": stamp(step.window.start_at),
                  "window_end": stamp(step.window.end_at), "confidence": observation.confidence,
                  "source": step.window.source, "samples": profile.sample_days}
        return opportunity, (ContactIntent("greeting", thought),), marker

    def validate(self, context, marker, at, *, interaction=None):
        if not isinstance(marker, Mapping) or set(marker) != MARKER_KEYS or marker.get("kind") != MORNING_KIND:
            raise TaskError("contact_morning_invalid", "morning candidate marker is invalid")
        preferences = require(self.contacts.preferences.read(context, observed_at=at))
        preferences.require_contact("greeting")
        zone = ZoneInfo(preferences.values["quiet_timezone"])
        local_date = at.astimezone(zone).date().isoformat()
        action = marker.get("action")
        if action == "wake_backlog":
            if marker.get("local_date") != local_date:
                raise TaskError("contact_morning_changed", "the wake backlog candidate belongs to another local day")
            if rest_gate.active_sleep_execution(self.runtime, context, now=at)["resting"]:
                raise TaskError("contact_morning_expired", "the role returned to sleep before wake catch-up")
            entries = rest_gate.pending(self.runtime, context, now=at)
            if not entries:
                raise TaskError("contact_morning_superseded", "the held rest backlog was already consumed")
            if self._backlog_superseded_by_interaction(context, entries, at, interaction=interaction):
                self._clear_superseded_backlog(context, at)
                raise TaskError("contact_morning_superseded", "real-time private interaction superseded the held rest backlog")
            return True
        if not preferences.values["morning_chain_enabled"]:
            raise TaskError("contact_morning_disabled", "the morning chain was disabled after selection")
        if marker.get("local_date") != local_date:
            raise TaskError("contact_morning_changed", "the morning candidate belongs to another local day")
        profile = self._profile(context, preferences, at)
        window = self._wake_window(preferences, profile, at, zone)
        if stamp(window.start_at) != marker.get("window_start") or stamp(window.end_at) != marker.get("window_end"):
            raise TaskError("contact_morning_changed", "the wake window changed after selection")
        if action == "role_morning":
            if not preferences.values["morning_role_greeting_enabled"]:
                raise TaskError("contact_morning_disabled", "role morning greeting was disabled")
            tz_policy = resolve_role_timezone_policy(self.runtime, context, user_timezone=zone.key)
            if tz_policy.is_cross_timezone:
                role_local = at.astimezone(ZoneInfo(tz_policy.effective_role_timezone))
                if role_local.hour < 5 or role_local.hour >= 22:
                    raise TaskError("contact_morning_expired", "role local time is nighttime in cross-timezone mode")
            role_woke = self._role_woke_at(context, at, profile, zone,
                                       preferences.values["morning_wake_confidence_floor"],
                                       window=window)
            if at - role_woke > timedelta(minutes=180):
                raise TaskError("contact_morning_expired", "the role woke too long ago for this morning greeting")
            latest = window.end_at if window.source == "manual" else window.end_at + timedelta(minutes=60)
            if at > latest:
                raise TaskError("contact_morning_expired", "the wake window has closed")
            return True
        if action == "wake_nudge":
            if not preferences.values["morning_nudge_enabled"]:
                raise TaskError("contact_morning_disabled", "wake-up nudge was disabled")
            evidence = self._evidence(context, at)
            observation = observe(evidence, at=at, zone=zone.key)
            if observation.episode_key != marker.get("episode_key"):
                raise TaskError("contact_morning_changed", "the wake episode changed after selection")
            if observation.state not in AWAKE_STATES:
                raise TaskError("contact_morning_changed", "the user wake evidence is no longer current")
            if observation.confidence < preferences.values["wake_contact_min_confidence"]:
                raise TaskError("contact_morning_changed", "the wake confidence fell below the threshold")
            if not window.start_at <= at <= window.end_at:
                raise TaskError("contact_morning_expired", "the learned wake window is no longer open")
            if interaction is None and self.contacts.history is not None:
                interaction = self.contacts.history.interaction(context, at, action=GROUP)
            contact = self._morning_contact(context, observation, at, interaction, zone)
            if contact.user_replied_at is not None:
                raise TaskError("contact_morning_superseded", "the user already took the conversation")
            if contact.nudge_count >= preferences.values["morning_nudge_max_attempts"]:
                raise TaskError("contact_morning_expired", "the wake-up nudge budget is exhausted")
            return True
        raise TaskError("contact_morning_invalid", "unknown morning action")
