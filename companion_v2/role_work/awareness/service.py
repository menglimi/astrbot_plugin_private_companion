"""Role-level cross-window presence: one bounded view, audience-filtered.

This service does not decide who may speak, send, or read a source.  It records
only that the same role recently saw the same human in another window and
projects a small metadata view back into the current prompt.  The two audiences
are deliberately asymmetric:

* a private turn may see the current person's own recent public group wording;
* a group turn gets a familiarity signal and a coarse window transition hint
  for the current speaker's private activity.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import unicodedata

from companion_v2.foundation.refs import ScopeKind, ScopeRef, SourceRef, VersionRef, normalize_utc

from .focus_stream import FOCUS_STREAM_MAX_PROMPT_CHARS, FocusStreamStore, project_focus_stream
from .models import (
    ATTENTION_MINUTES, MAX_ALLOWED_PROMPT_ITEMS, MAX_PROMPT_ITEMS, RETENTION_HOURS, WINDOW_HOURS,
    valid_document,
)
from .store import RoleAwarenessStore


def _when(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=timezone.utc)


CONTINUITY_SIMILARITY = 0.62
HANDOFF_CUES = frozenset({"来了", "我来了", "继续", "继续吧", "然后呢", "刚才那个", "刚才说的", "那个"})
HANDOFF_REPLY_MARKERS = ("私聊", "来找我", "来私聊", "到这里", "继续")


def _normalized_topic(value):
    normalized = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return "".join(char for char in normalized if char.isalnum())


def _topic_similarity(left, right):
    """Cheap deterministic near-duplicate score for short cross-window text."""
    left, right = _normalized_topic(left), _normalized_topic(right)
    if len(left) < 4 or len(right) < 4:
        return 0.0
    if left == right:
        return 1.0
    if min(len(left), len(right)) >= 5 and (left in right or right in left):
        return 0.92
    ratio = SequenceMatcher(None, left, right, autojunk=False).ratio()
    left_grams = {left[index:index + 2] for index in range(len(left) - 1)}
    right_grams = {right[index:index + 2] for index in range(len(right) - 1)}
    union = left_grams | right_grams
    jaccard = len(left_grams & right_grams) / len(union) if union else 0.0
    return max(ratio, jaccard)


def _source_ref(value):
    if type(value) is not dict or type(value.get("scope")) is not dict or type(value.get("version")) is not dict:
        return None
    try:
        return SourceRef(value["source_id"], value["owner"], ScopeRef.restore(value["scope"]),
                         VersionRef(**value["version"]), datetime.fromisoformat(value["issued_at"]),
                         datetime.fromisoformat(value["expires_at"]) if value.get("expires_at") else None)
    except (KeyError, TypeError, ValueError):
        return None


class RoleAwareness:
    def __init__(self, runtime, *, acquaintance=None, store=None, source_validator=None, focus_stream=None, recalled=None):
        self.runtime = runtime
        self.acquaintance = acquaintance
        self.store = store or RoleAwarenessStore(runtime)
        self.focus_stream = focus_stream or FocusStreamStore(runtime)
        self.source_validator = source_validator
        self.recalled = recalled

    def _focus_enabled(self, context):
        values = self._values(context)
        return (context.scope.is_resolved and values.get("person.acquaintance_enabled") is True
                and values.get("person.cross_window_awareness_enabled") is True)

    def record_focus_moment(
        self,
        context,
        *,
        at,
        summary: str,
        active_mood: str = "",
        unresolved_hook: str = "",
        source,
        content_hash: str,
        trigger_id: str,
        connection=None,
    ):
        """A delivered reply cannot promote itself to a public role-state entry."""
        if (not self._focus_enabled(context) or source.scope != context.scope
                or not content_hash or not trigger_id):
            return None
        return self.focus_stream.append(
            context,
            at=at,
            summary=summary,
            active_mood=active_mood,
            unresolved_hook=unresolved_hook,
            source=source,
            content_hash=content_hash,
            trigger_id=trigger_id,
            connection=connection,
        )

    def focus_stream_snapshot(self, context, at, *, entries=None, max_entries: int = 4,
                              max_chars: int = FOCUS_STREAM_MAX_PROMPT_CHARS):
        if not self._focus_enabled(context) or self.source_validator is None or not callable(self.recalled):
            return None
        from companion_v2.conversation.reset import boundary
        from .focus_stream import _context_group_id, _group_scope_digest

        reset = boundary(self.runtime, context.scope)
        is_group = context.scope.kind is ScopeKind.GROUP
        expected_group_scope = _group_scope_digest(context) if is_group else ""
        expected_group_id = _context_group_id(context) if is_group else ""
        allowed = []
        for entry in self.focus_stream.read_entries(context, at=at):
            if entries is not None and entry not in entries:
                continue
            if not entry.trigger_id or not entry.content_hash:
                continue
            if is_group:
                if (entry.visibility != "group_public"
                        or not entry.origin_group_id
                        or entry.origin_group_id != expected_group_id
                        or entry.origin_scope_key not in (expected_group_scope, context.key)):
                    continue
            elif entry.visibility != "private_pair" or entry.origin_scope_key != context.key:
                continue
            source = _source_ref(entry.source)
            if (source is None or source.owner != "conversation.native_assistant" or source.scope != context.scope
                    or (reset and source.issued_at <= datetime.fromisoformat(reset["reset_at"]))):
                continue
            sender_to_check = entry.origin_sender_id or context.actor.principal.native_account_id
            if self.recalled(context.scope, entry.trigger_id, sender_to_check):
                continue
            if sender_to_check != context.actor.principal.native_account_id and self.recalled(
                context.scope, entry.trigger_id, context.actor.principal.native_account_id
            ):
                continue
            visible = self.source_validator.validate_reference_for_audience(
                source, recipient=context.actor.subject, observed_at=at, expected_content_hash=entry.content_hash,
            )
            if visible.is_success:
                allowed.append(entry)
            elif (is_group and visible.failure.code == "source_audience_denied"
                  and self._verified_group_reply(context, source, entry, at)):
                allowed.append(entry)
        return project_focus_stream(context, allowed, at=at, max_entries=max_entries, max_chars=max_chars)

    def _verified_group_reply(self, context, source, entry, at):
        """Share only a settled group send whose original audience is still valid."""
        from companion_v2.conversation.native_history import group_author
        from companion_v2.conversation.native_observations import observations_available, validate_observation
        from companion_v2.execution.models import TaskError

        if not observations_available(self.runtime):
            return False
        row = self.runtime.read_one(
            """SELECT * FROM conversation_native_observations
               WHERE observation_id = ? AND event_id = ? AND kind = 'assistant'
                 AND delivery_state = 'send_returned' AND content_hash = ?""",
            (source.source_id, entry.trigger_id, entry.content_hash),
        )
        if row is None:
            return False
        try:
            original = group_author(self.runtime, row, context)
            if original.actor.principal.native_account_id != entry.origin_sender_id:
                return False
            validate_observation(self.runtime, row, original, source, original=original)
        except (TaskError, TypeError, ValueError, KeyError):
            return False
        return self.source_validator.validate_reference_for_audience(
            source, recipient=original.actor.subject, observed_at=at, expected_content_hash=entry.content_hash,
        ).is_success

    def enabled(self, context) -> bool:
        return self._enabled(context, self._values(context))

    def _values(self, context):
        settings = getattr(self.acquaintance, "settings", None)
        reader = getattr(settings, "read", None)
        if not callable(reader):
            return {}
        try:
            values = reader(context)
        except Exception:
            values = None
        return values if isinstance(values, dict) and values else {"person.cross_window_awareness_enabled": False}

    def _enabled(self, context, values) -> bool:
        """The acquaintance switch and the explicit cross-window switch both gate it."""
        if values:
            return (values.get("person.acquaintance_enabled", True) is not False
                    and values.get("person.cross_window_awareness_enabled", True) is not False)
        acquaintance = self.acquaintance
        available = getattr(acquaintance, "available", None)
        if not callable(available):
            return False
        try:
            return bool(available(context))
        except Exception:
            return False

    @staticmethod
    def _integer(values, name, default, minimum, maximum):
        value = values.get(name, default)
        return value if type(value) is int and minimum <= value <= maximum else default

    def peer_minutes(self, context, values=None):
        values = self._values(context) if values is None else values
        return self._integer(values, "person.cross_window_peer_minutes", 5, 1, 60)

    def record_input(self, connection, context, at, text, event_key="", *, source=None, peer_count=0,
                     quote_sender_ids=(), enabled=None):
        if enabled is False or (enabled is None and not self.enabled(context)):
            return None
        return self.store.observe_input(connection, context, normalize_utc(at, field="awareness time"),
                                        text, event_key, source, peer_count, quote_sender_ids)

    def record_reply(self, connection, context, at, *, text="", event_key="", enabled=None, source=None):
        if enabled is False or (enabled is None and not self.enabled(context)):
            return None
        return self.store.observe_reply(connection, context, normalize_utc(at, field="awareness time"),
                                        text=text, event_key=event_key, source=source)

    def record_together_experience(self, connection, context, at, *, text="", event_key=""):
        """Persist one private-only desensitized Together room summary for the owner."""
        if context.scope.kind is not ScopeKind.PRIVATE or not str(text or "").strip():
            return None
        return self.store.observe_together_experience(
            connection, context, normalize_utc(at, field="awareness time"),
            text=text, event_key=event_key)

    def snapshot(self, context, at, *, current_text="", input_at=None):
        at = normalize_utc(at, field="awareness time")
        values = self._values(context)
        awareness_enabled = self._enabled(context, values)
        document = self.store.read(context)
        if document is None or not valid_document(document):
            return None
        transitioned = awareness_enabled and self._recent_window_transition(document, context, at, input_at, values)
        if context.scope.kind is ScopeKind.PRIVATE:
            together = self._recent_together_activity(document, context, at)
            if not awareness_enabled:
                return {"recent_together_activity": together} if together else None
            hours = self._integer(values, "person.cross_window_private_group_hours", WINDOW_HOURS, 1, 48)
            limit = self._integer(values, "person.cross_window_max_items", MAX_PROMPT_ITEMS, 1, MAX_ALLOWED_PROMPT_ITEMS)
            minutes = self._integer(values, "person.cross_window_attention_minutes", ATTENTION_MINUTES, 0, 120)
            peer_reply_minutes = self._integer(values, "person.cross_window_peer_reply_minutes", 60, 1, 720)
            recent = self._recent_group_activity(document, context, at, hours=hours, limit=limit)
            attention = self._attention(document, context, at, minutes_limit=minutes)
            peer_replies, peer_repliers = self._peer_replies(
                document, context, at, minutes=peer_reply_minutes)
            continuity = self._continuity(document, context, at, current_text, values)
            payload = {}
            if recent:
                payload["recent_group_activity"] = recent
            if together:
                payload["recent_together_activity"] = together
            if attention:
                payload["attention"] = attention
            if peer_replies:
                payload["peer_replies"] = peer_replies
            if peer_repliers:
                payload["peer_repliers"] = peer_repliers
            if continuity is not None:
                payload["continuity"] = continuity
            if transitioned:
                payload["recent_window_transition"] = True
            return payload or None
        if not awareness_enabled:
            return None
        if context.scope.kind is ScopeKind.GROUP:
            payload = {}
            if self._private_contact(context, at, values):
                payload["private_contact"] = True
            if transitioned:
                payload["recent_window_transition"] = True
            if values.get("person.cross_window_cross_group_enabled", True) is not False:
                cross_group = self._recent_cross_group_activity(
                    document, context, at,
                    hours=self._integer(values, "person.cross_window_private_group_hours", WINDOW_HOURS, 1, 48),
                    limit=self._integer(values, "person.cross_window_max_items", MAX_PROMPT_ITEMS, 1, MAX_ALLOWED_PROMPT_ITEMS),
                )
                if cross_group:
                    payload["cross_group_activity"] = cross_group
            return payload or None
        return None

    @staticmethod
    def _same_route(item, context):
        return (item["platform"] == context.scope.platform
                and item["account_id"] == (context.scope.account_id or ""))

    def _source_current(self, item, at):
        if item.get("source") is None or self.source_validator is None:
            return True
        reference = _source_ref(item["source"])
        if reference is None:
            return False
        try:
            return self.source_validator.validate_reference(reference, observed_at=at).is_success
        except Exception:
            return False

    def _visible_topic(self, item, context, at):
        """Only the same speaker can resume their authorized group turn in private."""
        if (context.scope.kind is not ScopeKind.PRIVATE
                or context.audience.recipients != (context.actor.subject,)
                or self.source_validator is None):
            return False
        if item["kind"] == "spoke":
            if (item["subject"] != context.actor.subject.subject_id
                    or item["speaker_account"] != context.actor.principal.native_account_id):
                return False
        elif item["kind"] != "reply" or item["subject"] != context.role_binding.role.subject_id:
            return False
        source = _source_ref(item.get("source"))
        if (source is None or source.scope.kind is not ScopeKind.GROUP
                or source.scope.bot_id != context.scope.bot_id
                or source.scope.account_id != context.scope.account_id
                or source.scope.platform != context.scope.platform
                or source.scope.native_scope_id != item["group_id"]):
            return False
        from companion_v2.conversation.reset import boundary
        for scope in (source.scope, context.scope):
            reset = boundary(self.runtime, scope)
            if reset and source.issued_at <= datetime.fromisoformat(reset["reset_at"]):
                return False
        return self.source_validator.validate_reference_for_audience(
            source, recipient=context.actor.subject, observed_at=at,
        ).is_success

    def _recent_window_transition(self, document, context, at, input_at, values):
        if (input_at is None or context.scope.kind not in (ScopeKind.PRIVATE, ScopeKind.GROUP)
                or values.get("person.cross_window_continuity_enabled", True) is False
                or (context.scope.kind is ScopeKind.GROUP
                    and values.get("person.cross_window_group_identity_enabled", True) is False)):
            return False
        before = min(at, normalize_utc(input_at, field="awareness input time"))
        minutes = self._integer(values, "person.cross_window_continuity_minutes", 30, 5, 180)
        cutoff = before - timedelta(minutes=minutes)
        subject = context.actor.subject.subject_id
        for item in reversed(document["events"]):
            if (item["kind"] != "spoke" or item["subject"] != subject or not self._same_route(item, context)):
                continue
            when = _when(item["at"])
            if when is not None and cutoff <= when < before:
                return item["window"] != context.scope.kind.value and self._source_current(item, at)
        return False

    def _continuity(self, document, context, at, current_text, values):
        """Match a private follow-up to the same person's recent group question.

        The capsule is intentionally narrow: only the current person's own public
        group wording and this role's own reply are eligible.  The match is used
        as conversational continuity, never as authorization or a new fact.
        """
        if values.get("person.cross_window_continuity_enabled", True) is False:
            return None
        current = _normalized_topic(current_text)
        if not current:
            return None
        minutes = self._integer(values, "person.cross_window_continuity_minutes", 30, 5, 180)
        cutoff = at - timedelta(minutes=minutes)
        subject = context.actor.subject.subject_id
        timeline = []
        for index, item in enumerate(document["events"]):
            when = _when(item["at"])
            if when is None or when < cutoff or when > at or not self._same_route(item, context):
                continue
            if item["window"] != "group" or item["kind"] not in ("spoke", "reply"):
                continue
            # Retain a redacted boundary for other speakers. Removing it would
            # incorrectly connect the next reply to this person's question.
            if not self._visible_topic(item, context, at):
                item = {**item, "topic": ""}
            timeline.append((when, index, item))
        timeline.sort(key=lambda row: (row[0], row[1]))

        if current in HANDOFF_CUES:
            # The user explicitly followed a group invitation into private chat.
            # Keep the same run's prior request, but only when the role's own
            # group reply actually invited them here; otherwise "来了" is just
            # an ordinary greeting.
            for when, index, item in reversed(timeline):
                if item["kind"] != "spoke" or item["subject"] != subject or not item["topic"]:
                    continue
                prior_reply = ""
                for later_at, later_index, later in timeline:
                    if later_index <= index:
                        continue
                    if later["group_id"] != item["group_id"]:
                        continue
                    if later["kind"] == "spoke":
                        break
                    if later["kind"] == "reply" and later["topic"]:
                        prior_reply = later["topic"]
                        break
                if prior_reply and any(marker in prior_reply for marker in HANDOFF_REPLY_MARKERS):
                    return {"state": "handoff",
                            "minutes_ago": max(0, int((at - when).total_seconds() // 60)),
                            "prior_question": item["topic"], "prior_reply": prior_reply}
            return None
        if len(current) < 4:
            return None
        best = None
        for when, index, item in timeline:
            if item["kind"] != "spoke" or item["subject"] != subject or not item["topic"]:
                continue
            score = _topic_similarity(current, item["topic"])
            if score < CONTINUITY_SIMILARITY:
                continue
            if best is None or score > best[0] or (score == best[0] and when > best[1]):
                best = (score, when, index, item)
        if best is None:
            return None

        _, question_at, question_index, question = best
        prior_reply = ""
        for when, index, item in timeline:
            if index <= question_index:
                continue
            if item["group_id"] != question["group_id"]:
                continue
            if item["kind"] == "spoke":
                # Another person spoke before the role answered; do not attribute
                # that later reply to this question.
                break
            if item["kind"] == "reply" and item["topic"]:
                prior_reply = item["topic"]
                break
        return {
            "state": "repeat",
            "minutes_ago": max(0, int((at - question_at).total_seconds() // 60)),
            "prior_question": question["topic"],
            "prior_reply": prior_reply,
        }

    def _recent_cross_group_activity(self, document, context, at, *, hours=WINDOW_HOURS,
                                     limit=MAX_PROMPT_ITEMS):
        """Presence only. This group is not the original audience."""
        cutoff = at - timedelta(hours=hours)
        subject = context.actor.subject.subject_id
        current_group = context.scope.native_scope_id
        items = []
        for item in document["events"]:
            when = _when(item["at"])
            if (item["window"] != "group" or item["kind"] != "spoke"
                    or item["subject"] != subject or item["group_id"] == current_group
                    or not item["topic"] or not self._same_route(item, context)
                    or when is None or when < cutoff or when > at
                    or not self._source_current(item, at)):
                continue
            items.append({"at": item["at"]})
        items.sort(key=lambda item: item["at"])
        return items[-limit:]

    def _recent_group_activity(self, document, context, at, *, hours=WINDOW_HOURS, limit=MAX_PROMPT_ITEMS):
        cutoff = at - timedelta(hours=hours)
        subject = context.actor.subject.subject_id
        timeline = []
        for index, item in enumerate(document["events"]):
            when = _when(item["at"])
            if (item["window"] != "group" or item["kind"] not in ("spoke", "reply")
                    or not self._same_route(item, context)
                    or when is None or when < cutoff or when > at):
                continue
            timeline.append((when, index, item))
        timeline.sort(key=lambda row: (row[0], row[1]))

        items = []
        for pos, (_when_at, _index, item) in enumerate(timeline):
            if (item["kind"] != "spoke" or item["subject"] != subject
                    or not item["topic"] or not self._visible_topic(item, context, at)):
                continue
            entry = {
                "at": item["at"],
                "group_id": item["group_id"],
                "topic": item["topic"],
                "peers": item["peer_count"],
            }
            # Pair with the role's immediate reply in the same group (before any
            # intervening speaker) so standalone private turns remember both sides.
            for _later_at, _later_idx, later in timeline[pos + 1:]:
                if later["group_id"] != item["group_id"]:
                    continue
                if later["kind"] == "spoke":
                    break
                if later["kind"] == "reply" and later["topic"] and self._visible_topic(later, context, at):
                    entry["reply"] = later["topic"]
                    break
            items.append(entry)
        items.sort(key=lambda item: item["at"])
        return items[-limit:]

    def _recent_together_activity(self, document, context, at, *, hours=RETENTION_HOURS, limit=3):
        """Private-only desensitized summaries from this person's recent Together rooms."""
        if context.scope.kind is not ScopeKind.PRIVATE:
            return []
        cutoff = at - timedelta(hours=hours)
        subject = context.actor.subject.subject_id
        items = []
        for item in document["events"]:
            when = _when(item["at"])
            if (item["window"] != "private" or item["kind"] != "together_room"
                    or item["subject"] != subject or not item["topic"]
                    or not self._same_route(item, context)
                    or when is None or when < cutoff or when > at):
                continue
            items.append({"at": item["at"], "topic": item["topic"]})
        items.sort(key=lambda item: item["at"])
        return items[-limit:]

    def _peer_replies(self, document, context, at, *, minutes=60):
        cutoff = at - timedelta(minutes=minutes)
        subject = context.actor.subject.subject_id
        count, speakers = 0, set()
        for item in document["events"]:
            when = _when(item["at"])
            if (item["kind"] != "peer_reply" or item["subject"] != subject
                    or not self._same_route(item, context)
                    or when is None or when < cutoff or when > at
                    or not self._source_current(item, at)):
                continue
            count += 1
            if item["speaker_account"]:
                speakers.add(item["speaker_account"])
        return min(64, count), min(64, len(speakers))

    @staticmethod
    def _attention(document, context, at, *, minutes_limit=ATTENTION_MINUTES):
        """The current person's own last window, never another member's activity."""
        if minutes_limit <= 0:
            return {}
        subject = context.actor.subject.subject_id
        latest = None
        for item in document["events"]:
            if item["subject"] != subject or not RoleAwareness._same_route(item, context):
                continue
            when = _when(item["at"])
            if when is None or when > at:
                continue
            if latest is None or when > latest[0]:
                latest = (when, item["window"])
        if latest is None or latest[1] != "group":
            return {}
        minutes = max(0, int((at - latest[0]).total_seconds() // 60))
        if minutes > minutes_limit:
            return {}
        return {"last_inbound_window": "group", "minutes_ago": minutes}

    def _private_contact(self, context, at, values=None) -> bool:
        values = self._values(context) if values is None else values
        if values.get("person.cross_window_group_identity_enabled", True) is False:
            return False
        reader = getattr(self.acquaintance, "private_contact", None)
        if not callable(reader):
            return False
        try:
            return bool(reader(context, at))
        except Exception:
            return False


__all__ = ["RoleAwareness"]
