"""Bounded, source-governed samples for expression learning.

New learning runs use authorized inbound text from the exact private
relationship or group. The older confirmed-reply sample path remains readable
so existing rules can still be reviewed and their evidence rechecked.

The samples a learned rule cites are durable evidence: a later ``/reset`` ends
the temporary conversation context but never revokes them, so rechecking a
stored rule reads its governed source and only labels the reset (see
``evidence_reset_at``). Fresh learning samples stay inside the current window.

Samples are form only. They are never republished as facts about the role or
about anyone else, and the prompt contract forbids inferring identity,
personality, mood, health, relationships or stable preference from them. A
learned run may keep one bounded excerpt per cited handle so the reviewed rule
survives conversation cleanup; that excerpt is audit material, not new context.

Every bound is a default for the registered ``expression.learning`` settings;
callers pass the effective values so an operator can widen the window or the
batch without a code change.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
import json

from companion_v2.conversation.scope_family import same_stable_group_scope
from companion_v2.execution.models import TaskContext, TaskError, digest, encode, require, stamp
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind, SourceRef, SubjectKind, VersionRef
from companion_v2.identity_policy.group_audience import group_audience

from .clean_source import extract_top_level_user_plain_text
from .sample_review import ExpressionSampleReviewStore


READ_ACTION = "role.expression.read"
REPLY_OWNER = "conversation.confirmed_reply"
SNAPSHOT_MAX_CHARS = 400


def sample_snapshot(samples, handles):
    """Bounded text for the handles a candidate cites.

    The run window is the durable record of a learned rule.  Conversation
    cleanup may remove the original native input later, so store one short
    excerpt per cited handle; it is review material, never republished as a
    fact and never used for identity inference.
    """
    wanted = {value for value in handles if type(value) is str and value}
    texts = {}
    for sample in samples.samples:
        if sample.handle in wanted:
            texts[sample.handle] = sample.text[:SNAPSHOT_MAX_CHARS]
    return texts if wanted and len(texts) == len(wanted) else {}


def evidence_snapshot(window, handles):
    """Return the saved evidence excerpt in citation order, or ``None``."""
    if type(window) is not dict or type(handles) is not list or not handles:
        return None
    texts = window.get("texts")
    if type(texts) is not dict:
        return None
    if any(type(handle) is not str or handle not in texts for handle in handles):
        return None
    values = []
    for handle in handles:
        value = texts.get(handle) if type(handle) is str else None
        if type(value) is not str or not value.strip() or len(value) > SNAPSHOT_MAX_CHARS:
            return None
        values.append(value)
    return values



REPLY_SAMPLE_SOURCE = "confirmed_reply"
INPUT_SAMPLE_SOURCE = "conversation_input"
MAX_SAMPLE_LIMIT = 64
MAX_SAMPLE_CHARS = 4000
MAX_WINDOW_HOURS = 720
MIN_SAMPLES = 1
DEFAULT_SAMPLE_LIMIT = 60
DEFAULT_SAMPLE_CHARS = 800


@dataclass(frozen=True)
class StyleSample:
    handle: str
    text: str
    sender_id: str | None = None
    received_at: datetime | None = None
    input_sequence: int = 0
    content_hash: str | None = None


@dataclass(frozen=True)
class SampleSet:
    opened_at: datetime
    closed_at: datetime
    samples: tuple[StyleSample, ...]
    source_kind: str = REPLY_SAMPLE_SOURCE

    @property
    def material_hash(self):
        return digest([self.source_kind, *({"handle": item.handle, "text": item.text} for item in self.samples)])


def sample_handles(samples):
    return {item.handle for item in samples.samples}


def sample_document(samples):
    return {"opened_at": stamp(samples.opened_at), "closed_at": stamp(samples.closed_at),
            "handles": [item.handle for item in samples.samples],
            "characters": sum(len(item.text) for item in samples.samples),
            "source_kind": samples.source_kind}


def _trim(value, maximum=DEFAULT_SAMPLE_CHARS):
    value = value.strip()
    return value if len(value) <= maximum else value[:maximum]


def canonicalize_expression_sample_text(raw_text, *, top_level_text_only=False, sample_chars=DEFAULT_SAMPLE_CHARS):
    """Single source of truth for expression sample normalization across prepare and validate."""
    return _trim(_input_material(raw_text, top_level_text_only), sample_chars)


def _input_material(raw_text, top_level_text_only):
    return extract_top_level_user_plain_text(raw_text) if top_level_text_only else str(raw_text or "")


class ExpressionSampleCatalog:
    """Recheckable expression samples from one exact private or group scope."""

    def __init__(self, runtime, *, window_hours=720):
        if type(window_hours) is not int or not 1 <= window_hours <= MAX_WINDOW_HOURS:
            raise ValueError("expression sample window must stay inside its bounded range")
        self.runtime = runtime
        self.messages = None
        self.window = timedelta(hours=window_hours)
        self.reviews = ExpressionSampleReviewStore(runtime)

    def attach(self, messages):
        if messages.runtime is not self.runtime:
            raise ValueError("expression samples must share their conversation runtime")
        self.messages = messages

    def _owner(self):
        if self.messages is None:
            raise TaskError("expression_sample_owner_unavailable",
                            "the conversation owner is not attached")
        return self.messages

    @staticmethod
    def role_owner(context):
        """The role that owns these samples, in the same shape as other role ledgers."""
        return RoleOwnerRef(context.scope.installation_id, context.scope.bot_id,
                            context.role_binding.role.subject_id)

    @staticmethod
    def _authorize(context, at):
        if context.scope.kind is ScopeKind.PRIVATE:
            if (context.audience.recipients != (context.actor.subject,)
                    or context.actor.subject.kind is not SubjectKind.HUMAN):
                raise TaskError("expression_private_audience_required",
                                "style learning needs the current participant's exact private audience")
            return ScopeKind.PRIVATE
        if context.scope.kind is ScopeKind.GROUP:
            if context.audience != group_audience(context.scope, context.actor.subject):
                raise TaskError("expression_group_audience_required",
                                "group style learning needs the collective audience of that group")
            return ScopeKind.GROUP
        raise TaskError("expression_scope_required",
                        "style learning reads one private or group conversation")

    @staticmethod
    def sample_handle(context, part_id):
        return "sample:" + digest([context.key, part_id])

    @staticmethod
    def _original(row):
        return TaskContext.restore(json.loads(row["context_json"]))

    def _text(self, row, original, at):
        owner = getattr(self._owner(), "confirmed_reply_sources", None)
        if owner is None:
            raise TaskError("expression_sample_owner_unavailable",
                            "the confirmed reply owner is not attached")
        reference = SourceRef("sent:" + row["part_id"], REPLY_OWNER, original.scope,
                              VersionRef(row["part_id"], 1), at)
        return owner.materialize(original, reference).payload

    @staticmethod
    def input_handle(event):
        return "input:" + digest([event.scope, event.scoped_key])

    def _input_rows(self, context, opened_at, at, *, limit, after_sequence=0):
        clause = ""
        values = [stamp(opened_at), stamp(at), context.scope.kind.value]
        if context.scope.kind is ScopeKind.PRIVATE:
            clause = "AND b.origin_key = ? "
            values.append(context.key)
        else:
            clause = "AND json_extract(b.context_json, '$.role_binding') = ? "
            values.append(encode(context.role_binding))
        if after_sequence > 0:
            clause += "AND COALESCE(s.rowid, i.rowid) > ? "
            values.append(after_sequence)
        values.append(limit)
        legacy = self.runtime.read_all("""SELECT COALESCE(s.rowid, i.rowid) AS input_sequence,
            i.event_key, i.event_json, b.context_json
            FROM conversation_inputs i JOIN conversation_batches b ON b.batch_id = i.batch_id
            LEFT JOIN sources s ON s.source_id = json_extract(i.event_json, '$.source.source_id')
                AND s.lineage_id = json_extract(i.event_json, '$.source.version.lineage_id')
                AND s.source_revision = json_extract(i.event_json, '$.source.version.revision')
            WHERE i.withdrawn = 0 AND json_extract(i.event_json, '$.received_at') >= ?
              AND json_extract(i.event_json, '$.received_at') <= ?
              AND json_extract(i.event_json, '$.scope.kind') = ?
              """ + clause + "ORDER BY json_extract(i.event_json, '$.received_at') DESC, i.rowid DESC LIMIT ?",
            tuple(values))
        from companion_v2.conversation.messages import source_from_document
        from companion_v2.conversation.models import InboundConversationEvent
        from companion_v2.conversation.native_observations import input_rows_for_context
        native = input_rows_for_context(self.runtime, context, start=stamp(opened_at), end=stamp(at),
                                        after_sequence=after_sequence, limit=limit)
        if not native:
            return legacy
        rows = [dict(row) for row in legacy]
        for row in native:
            original = TaskContext.restore(json.loads(row["context_json"]))
            event = InboundConversationEvent(
                row["event_id"], original.actor.principal, original.scope,
                source_from_document(json.loads(row["source_json"])), "text", row["content_hash"],
                datetime.fromisoformat(row["observed_at"]),
            )
            rows.append({"input_sequence": row["input_sequence"], "event_key": event.scoped_key,
                         "event_json": encode(event), "context_json": row["context_json"],
                         # Carried so a caller that only wants a few named samples can
                         # skip the ones it cannot be looking for. Re-reading one
                         # observation costs several source checks, and the review
                         # page asked for every message in the window to match a
                         # handful of handles.
                         "sample_handle": self.input_handle(event),
                         "native_observation": row,
                         "_received_at": stamp(event.received_at),
                         "_parsed_context": original,
                         "_parsed_event": event})
        rows.sort(key=lambda row: (row.get("_received_at") or json.loads(row["event_json"])["received_at"],
                                   row["input_sequence"]), reverse=True)
        return tuple(rows[:limit])

    @staticmethod
    def _authorize_durable_source(messages, original, at, *, durable: bool):
        """Authorize a sample's originating context, tolerating ``/new`` fence revisions.

        When AstrBot rotates a group's ``conversation_id`` via ``/new``,
        ``GroupAuthority.select()`` increments the superseded window's persona
        binding revision (keeping the exact same role) to fence in-flight reply
        tasks. Durable evidence already cited by a learned rule stays bound to
        the same group and role: if the old scope still resolves unambiguously
        to that exact role, re-authorizing with the current ``RoleBinding``
        preserves all identity, grant, route, audience and source checks.
        """
        if not durable or original.scope.kind is not ScopeKind.GROUP:
            messages.authorize(original, at)
            return original
        try:
            messages.authorize(original, at)
            return original
        except TaskError as error:
            if error.code != "role_binding_changed":
                raise
        current_binding = require(messages.tasks.identity.resolve_role(original.scope, observed_at=at))
        if current_binding.scope != original.scope or current_binding.role != original.role_binding.role:
            raise TaskError("role_binding_changed", "original group sample role is no longer bound")
        refreshed = replace(original, role_binding=current_binding)
        messages.authorize(refreshed, at)
        return refreshed

    def _input_text(self, row, context, at, *, durable=False, _authorized_keys=None):
        from companion_v2.conversation.messages import event_from_document

        try:
            if isinstance(row, dict) and "_parsed_context" in row and "_parsed_event" in row:
                original = row["_parsed_context"]
                event = row["_parsed_event"]
            else:
                original = TaskContext.restore(json.loads(row["context_json"]))
                event = event_from_document(json.loads(row["event_json"]), original)
        except (TypeError, ValueError, KeyError):
            raise TaskError("expression_sample_changed", "original conversation sample is invalid") from None
        if durable and context.scope.kind is ScopeKind.GROUP:
            scope_match = (
                event.scope == original.scope
                and same_stable_group_scope(
                    original.scope,
                    context.scope,
                    left_role=original.role_binding.role,
                    right_role=context.role_binding.role,
                )
            )
        else:
            scope_match = (
                original.scope == context.scope
                and original.role_binding == context.role_binding
                and event.scope == context.scope
            )
        if (not scope_match or event.principal != original.actor.principal
                or (context.scope.kind is ScopeKind.PRIVATE and
                    (original.actor.principal != context.actor.principal
                     or original.actor.subject != context.actor.subject))):
            raise TaskError("expression_sample_changed", "original conversation sample belongs to another scope")
        self._authorize(original, at)
        messages = self._owner()
        if _authorized_keys is None or original.key not in _authorized_keys:
            self._authorize_durable_source(messages, original, at, durable=durable)
            if _authorized_keys is not None:
                _authorized_keys.add(original.key)
        if "native_observation" in row.keys():
            from companion_v2.conversation.native_observations import validate_observation
            from companion_v2.conversation.reset import source_current
            validate_observation(self.runtime, row["native_observation"], original, event.source,
                                 original=original)
            # A reset only ends the temporary context: fresh learning samples
            # must belong to the current window, while a stored rule's evidence
            # rechecks its governed source below (state, expiry, hash, recall).
            if not durable and not source_current(self.runtime, event.source):
                raise TaskError("conversation_context_reset", "the native sample precedes this window's reset")
        record = messages._read_source(event.source, original, event.capability, at)
        if record.content_hash != event.input_hash:
            raise TaskError("expression_sample_changed", "original conversation sample changed")
        return event, record.payload

    @staticmethod
    def _is_bot_self_event(event, original, context) -> bool:
        """Hard anti-self-learning filter: strip bot's own utterances from inbound samples."""
        if getattr(getattr(original, "actor", None), "subject", None) is not None:
            if original.actor.subject.kind is not SubjectKind.HUMAN:
                return True
        sender_id = str(getattr(getattr(event, "principal", None), "native_account_id", "") or "").strip()
        if not sender_id:
            return False
        own_ids = {
            str(getattr(context.scope, "account_id", "") or "").strip(),
            str(getattr(context.scope, "bot_id", "") or "").strip(),
            str(getattr(original.scope, "account_id", "") or "").strip(),
            str(getattr(original.scope, "bot_id", "") or "").strip(),
        }
        own_ids.discard("")
        return sender_id in own_ids

    def _collect_inputs(self, context, opened_at, at, *, sample_limit, sample_chars, member_ids=None,
                        review_enabled=None, top_level_text_only=True):
        rows = self._input_rows(context, opened_at, at, limit=512)
        samples = []
        authorized_keys = set()
        for row in rows:
            try:
                event, raw_text = self._input_text(row, context, at, _authorized_keys=authorized_keys)
            except TaskError:
                continue
            original = row.get("_parsed_context") if isinstance(row, dict) else None
            if original is None:
                try:
                    original = TaskContext.restore(json.loads(row["context_json"]))
                except (TypeError, ValueError, KeyError):
                    continue
            if self._is_bot_self_event(event, original, context):
                continue
            if member_ids is not None and event.principal.native_account_id not in member_ids:
                continue
            content_hash = digest(raw_text)
            text = canonicalize_expression_sample_text(
                raw_text,
                top_level_text_only=top_level_text_only,
                sample_chars=sample_chars,
            )
            if text:
                sample = StyleSample(self.input_handle(event), text, event.principal.native_account_id,
                                     event.received_at, row["input_sequence"], content_hash)
                if review_enabled is not None and not self.reviews.eligible(
                        context, sample, review_enabled=review_enabled):
                    continue
                samples.append(sample)
                if len(samples) == sample_limit:
                    break
        from .legacy_import import samples as legacy_samples
        for sample in legacy_samples(self.runtime, context, opened_at=opened_at, closed_at=at):
            if member_ids is not None and sample.sender_id not in member_ids:
                continue
            if review_enabled is not None and not self.reviews.eligible(context, sample, review_enabled=review_enabled):
                continue
            samples.append(StyleSample(sample.handle, _trim(sample.text, sample_chars), sample.sender_id,
                                       sample.received_at, sample.input_sequence, sample.content_hash))
        samples.sort(key=lambda item: (stamp(item.received_at), item.handle), reverse=True)
        return tuple(samples[:sample_limit])

    def verify_input_handles(self, context, handles, at, *, window_hours, sample_chars,
                             member_ids=None, top_level_text_only=True):
        """Batch-verify multiple ``input:*`` handles in a single bounded scan with early exit."""
        target_handles = {str(h) for h in handles if isinstance(h, str) and h}
        if not target_handles:
            return {}
        self._authorize(context, at)
        opened_at = at - timedelta(hours=window_hours)
        found = {}
        remaining = set(target_handles)
        with self.runtime.read_snapshot():
            self._owner().authorize(context, at)
            from .legacy_import import samples as legacy_samples
            for sample in legacy_samples(self.runtime, context, opened_at=opened_at, closed_at=at):
                if sample.handle not in remaining:
                    continue
                remaining.discard(sample.handle)
                if member_ids is None or sample.sender_id in member_ids:
                    found[sample.handle] = StyleSample(
                        sample.handle, _trim(sample.text, sample_chars), sample.sender_id,
                        sample.received_at, sample.input_sequence, sample.content_hash,
                    )
                if not remaining:
                    return found

            rows = self._input_rows(context, opened_at, at, limit=512)
            authorized_keys = set()
            for row in rows:
                if not remaining:
                    break
                reported = row["sample_handle"] if "sample_handle" in row.keys() else None
                if reported is not None and reported not in remaining:
                    continue
                try:
                    event, raw_text = self._input_text(row, context, at, _authorized_keys=authorized_keys)
                except TaskError:
                    continue
                handle = self.input_handle(event)
                if handle not in remaining:
                    continue
                remaining.discard(handle)
                original = row.get("_parsed_context") if isinstance(row, dict) else None
                if original is None:
                    try:
                        original = TaskContext.restore(json.loads(row["context_json"]))
                    except (TypeError, ValueError, KeyError):
                        continue
                if self._is_bot_self_event(event, original, context):
                    continue
                if member_ids is not None and event.principal.native_account_id not in member_ids:
                    continue
                content_hash = digest(raw_text)
                text = canonicalize_expression_sample_text(
                    raw_text,
                    top_level_text_only=top_level_text_only,
                    sample_chars=sample_chars,
                )
                if not text:
                    continue
                found[handle] = StyleSample(
                    handle, text, event.principal.native_account_id,
                    event.received_at, row["input_sequence"], content_hash,
                )
        return found

    def verify_input_handle(self, context, handle, at, *, window_hours, sample_chars,
                            member_ids=None, top_level_text_only=True):
        """Point-verify a single ``input:*`` handle without re-reading all 512 messages."""
        return self.verify_input_handles(
            context,
            (handle,),
            at,
            window_hours=window_hours,
            sample_chars=sample_chars,
            member_ids=member_ids,
            top_level_text_only=top_level_text_only,
        ).get(handle)

    def _rows(self, context, opened_at, at, *, scope_kind, sample_limit):
        # This query is retained for already-created role-reply evidence.
        actor_clause, actor_values = "", ()
        if scope_kind is ScopeKind.PRIVATE:
            actor_clause = "AND json_extract(b.context_json, '$.actor.subject.subject_id') = ? "
            actor_values = (context.actor.subject.subject_id,)
        return self.runtime.read_all(f"""SELECT h.part_id, h.history_sequence, b.context_json
            FROM conversation_sent_history h
            JOIN conversation_parts p ON p.part_id = h.part_id
            JOIN conversation_batches b ON b.batch_id = h.batch_id
            JOIN conversation_delivery_receipts r ON r.part_id = h.part_id AND r.receipt_ref = h.receipt_ref
            WHERE p.state = 'delivered' AND p.delivered_at > ? AND p.delivered_at <= ?
            AND json_extract(b.context_json, '$.audience.scope.kind') = ?
            AND json_extract(b.context_json, '$.role_binding.role.subject_id') = ?
            AND json_extract(b.context_json, '$.role_binding.scope.bot_id') = ?
            AND json_extract(b.context_json, '$.audience.scope.account_id') = ?
            {actor_clause}
            ORDER BY h.history_sequence DESC LIMIT ?""",
            (stamp(opened_at), stamp(at), scope_kind.value, context.role_binding.role.subject_id,
             context.scope.bot_id, context.scope.account_id, *actor_values, sample_limit))

    def collect(self, context, at, *, window_hours=None, sample_limit=DEFAULT_SAMPLE_LIMIT,
                sample_chars=DEFAULT_SAMPLE_CHARS, source_kind=INPUT_SAMPLE_SOURCE, member_ids=None,
                review_enabled=None, top_level_text_only=True):
        """Read one bounded set and recheck each item's original governed source.

        Defaults strictly to ``INPUT_SAMPLE_SOURCE`` (inbound human utterances) so
        callers can never accidentally train on the bot's own ``confirmed_reply``
        history and enter a self-learning echo loop.
        """
        scope_kind = self._authorize(context, at)
        window = self.window if window_hours is None else timedelta(hours=window_hours)
        if (type(sample_limit) is not int or not 1 <= sample_limit <= MAX_SAMPLE_LIMIT
                or type(sample_chars) is not int or not 1 <= sample_chars <= MAX_SAMPLE_CHARS):
            raise TaskError("expression_sample_bounds_invalid", "sample bounds are outside their range")
        if source_kind not in (REPLY_SAMPLE_SOURCE, INPUT_SAMPLE_SOURCE):
            raise TaskError("expression_sample_source_invalid", "unknown expression sample source")
        opened_at = at - window
        with self.runtime.read_snapshot():
            self._owner().authorize(context, at)
            if source_kind == INPUT_SAMPLE_SOURCE:
                samples = self._collect_inputs(context, opened_at, at, sample_limit=sample_limit,
                    sample_chars=sample_chars, member_ids=member_ids, review_enabled=review_enabled,
                    top_level_text_only=top_level_text_only)
                return SampleSet(opened_at, at, samples, source_kind)
            samples = []
            for row in self._rows(context, opened_at, at, scope_kind=scope_kind, sample_limit=sample_limit):
                try:
                    text = _trim(self._text(row, self._original(row), at), sample_chars)
                except TaskError:
                    continue
                if text:
                    samples.append(StyleSample(self.sample_handle(context, row["part_id"]), text))
            return SampleSet(opened_at, at, tuple(samples), source_kind)

    def new_inputs(self, context, at, *, after_sequence=0, window_hours=720, member_ids=None,
                   top_level_text_only=True):
        """Count source-readable new messages, before the smaller learning sample cap."""
        with self.runtime.read_snapshot():
            rows = self._input_rows(context, at - timedelta(hours=window_hours), at,
                                    limit=512, after_sequence=after_sequence)
            count, latest = 0, after_sequence
            authorized_keys = set()
            for row in rows:
                if row["input_sequence"] <= after_sequence:
                    continue
                try:
                    event, raw_text = self._input_text(row, context, at, _authorized_keys=authorized_keys)
                except TaskError:
                    continue
                text = _input_material(raw_text, top_level_text_only)
                if text.strip() and (member_ids is None or event.principal.native_account_id in member_ids):
                    count += 1
                    latest = max(latest, row["input_sequence"])
            return count, latest

    def inspect_inputs(self, context, at, *, window_hours, sample_chars, member_ids=None,
                       top_level_text_only=True):
        """Expose the bounded source pool, independently of the smaller learning batch."""
        self._authorize(context, at)
        opened_at = at - timedelta(hours=window_hours)
        with self.runtime.read_snapshot():
            self._owner().authorize(context, at)
            samples = self._collect_inputs(context, opened_at, at, sample_limit=512,
                sample_chars=sample_chars, member_ids=member_ids,
                top_level_text_only=top_level_text_only)
        return SampleSet(opened_at, at, samples, INPUT_SAMPLE_SOURCE)

    def resolve_handles(self, handles, opened_at, closed_at, context, at, *, source_kind=REPLY_SAMPLE_SOURCE):
        """Recheck a named set of sample handles inside one closed window."""
        self.describe_handles(handles, opened_at, closed_at, context, at, source_kind=source_kind,
                              durable=True)
        return True

    def evidence_reset_at(self, context, closed_at):
        """The window reset this stored evidence predates, for a review label.

        Evidence a learned rule cites is durable, so a reset neither hides nor
        invalidates it; when the whole sample window closed before the window's
        current boundary the review page can still say the evidence is
        historical. ``None`` means no reset applies to this evidence.
        """
        from companion_v2.conversation.reset import durable_reset_at
        moment = durable_reset_at(self.runtime, context.scope)
        return moment if moment is not None and stamp(closed_at) < moment else None

    def describe_handles(self, handles, opened_at, closed_at, context, at, *,
                         source_kind=REPLY_SAMPLE_SOURCE, durable=False, top_level_text_only=False):
        """Return named samples only after rechecking their original source.

        ``durable`` says the handles are evidence already stored for a rule or
        fact: a window reset dates it but never revokes it. A fresh learning
        batch keeps the default and stays inside the current window.
        """
        scope_kind = self._authorize(context, at)
        requested = tuple(handles)
        known = set(requested)
        if not known:
            raise TaskError("expression_sample_unavailable", "this run has no samples to recheck")
        if len(known) != len(requested):
            raise TaskError("expression_sample_unavailable", "this run has duplicate sample handles")
        if source_kind not in (REPLY_SAMPLE_SOURCE, INPUT_SAMPLE_SOURCE):
            raise TaskError("expression_sample_changed", "stored expression sample source is invalid")
        if source_kind == INPUT_SAMPLE_SOURCE:
            with self.runtime.read_snapshot():
                self._authorize_durable_source(self._owner(), context, at, durable=durable)
                descriptions = {}
                from .legacy_import import samples as legacy_samples
                for sample in legacy_samples(self.runtime, context, opened_at=opened_at, closed_at=closed_at):
                    if sample.handle in known:
                        descriptions[sample.handle] = sample.text
                        known.discard(sample.handle)
                if known:
                    for row in self._input_rows(context, opened_at, closed_at, limit=512):
                        # ``sample_handle`` is the identifier this row would resolve to,
                        # computed without re-reading the message behind it. A row that
                        # cannot be one of the requested samples is skipped instead of
                        # paying a source recheck per message in the window. Legacy rows
                        # carry no identifier and keep the exact old path.
                        reported = row["sample_handle"] if "sample_handle" in row.keys() else None
                        if reported is not None and reported not in known:
                            continue
                        try:
                            event, text = self._input_text(row, context, at, durable=durable)
                        except TaskError:
                            continue
                        handle = self.input_handle(event)
                        if handle in known:
                            descriptions[handle] = _input_material(text, top_level_text_only)
                            known.discard(handle)
                        if not known:
                            break
                if known:
                    raise TaskError("expression_sample_changed", "original conversation samples are no longer available")
                return [descriptions[handle] for handle in requested]
        # The run stored its own batch size, so rechecking never depends on the
        # current configuration and a narrowed batch cannot invalidate a run.
        limit = min(MAX_SAMPLE_LIMIT, max(len(known) * 2, len(known) + 8))
        descriptions = {}
        with self.runtime.read_snapshot():
            self._authorize_durable_source(self._owner(), context, at, durable=durable)
            for row in self._rows(context, opened_at, closed_at, scope_kind=scope_kind, sample_limit=limit):
                handle = self.sample_handle(context, row["part_id"])
                if handle not in known:
                    continue
                descriptions[handle] = self._text(row, self._original(row), at)
                known.discard(handle)
        if known:
            raise TaskError("expression_sample_changed",
                            "original expression samples are no longer available")
        return [descriptions[handle] for handle in requested]

    async def describe_handles_async(self, handles, opened_at, closed_at, context, at, *,
                                     source_kind=REPLY_SAMPLE_SOURCE, durable=False, top_level_text_only=False):
        """Offload ``describe_handles`` SQLite evidence verification off the event loop."""
        return await asyncio.to_thread(
            self.describe_handles,
            handles,
            opened_at,
            closed_at,
            context,
            at,
            source_kind=source_kind,
            durable=durable,
            top_level_text_only=top_level_text_only,
        )

    async def resolve_handles_async(self, handles, opened_at, closed_at, context, at, *,
                                    source_kind=REPLY_SAMPLE_SOURCE):
        """Offload ``resolve_handles`` evidence recheck off the event loop."""
        return await asyncio.to_thread(
            self.resolve_handles,
            handles,
            opened_at,
            closed_at,
            context,
            at,
            source_kind=source_kind,
        )

    async def new_inputs_async(self, context, at, *, after_sequence=0, window_hours=720, member_ids=None,
                               top_level_text_only=True):
        """Offload ``new_inputs`` SQLite scan off the event loop."""
        return await asyncio.to_thread(
            self.new_inputs,
            context,
            at,
            after_sequence=after_sequence,
            window_hours=window_hours,
            member_ids=member_ids,
            top_level_text_only=top_level_text_only,
        )

    async def inspect_inputs_async(self, context, at, *, window_hours, sample_chars, member_ids=None,
                                   top_level_text_only=True):
        """Offload ``inspect_inputs`` SQLite scan off the event loop."""
        return await asyncio.to_thread(
            self.inspect_inputs,
            context,
            at,
            window_hours=window_hours,
            sample_chars=sample_chars,
            member_ids=member_ids,
            top_level_text_only=top_level_text_only,
        )

    async def collect_async(self, context, at, **kwargs):
        """Offload ``collect`` SQLite sample collection off the event loop."""
        return await asyncio.to_thread(self.collect, context, at, **kwargs)

    def catalogue(self, samples):
        return [{"handle": item.handle, "text": item.text} for item in samples.samples]

    def batch_group_evidence_contexts(self, keys, context):
        """Batch-resolve group evidence contexts for many ``context_key``s in O(1) SQL reads."""
        if context.scope.kind is not ScopeKind.GROUP:
            return {}
        unique = tuple(dict.fromkeys(k for k in keys if type(k) is str and len(k) == 64))
        if not unique:
            return {}
        from companion_v2.storage.native_dedup import resolve_context_json

        resolved = {}
        handled = set()

        def _try_accept(key, raw_json, *, mark_on_valid=False):
            if key in resolved:
                return True
            try:
                original = TaskContext.restore(json.loads(resolve_context_json(self.runtime, raw_json)))
            except (TypeError, ValueError, KeyError):
                return False
            if original.key == key:
                if mark_on_valid:
                    handled.add(key)
                if same_stable_group_scope(
                    original.scope,
                    context.scope,
                    left_role=original.role_binding.role,
                    right_role=context.role_binding.role,
                ):
                    resolved[key] = original
                    handled.add(key)
                    return True
            return False

        # 1. Batched latest-per-key conversation_batches lookup (exact match to ORDER BY rowid DESC LIMIT 1).
        for start in range(0, len(unique), 400):
            chunk = unique[start:start + 400]
            marks = ",".join("?" for _ in chunk)
            try:
                rows = self.runtime.read_all(
                    f"""SELECT origin_key, context_json
                        FROM conversation_batches
                        WHERE rowid IN (
                            SELECT MAX(rowid) FROM conversation_batches
                            WHERE origin_key IN ({marks})
                            GROUP BY origin_key
                        )""",
                    chunk,
                )
            except Exception:
                rows = ()
            for row in rows:
                k = row["origin_key"]
                handled.add(k)
                _try_accept(k, row["context_json"])

        # 2. Fast indexed join via conversation_contexts + EXISTS on native input observations.
        missing = [k for k in unique if k not in handled]
        if missing:
            for start in range(0, len(missing), 400):
                chunk = missing[start:start + 400]
                marks = ",".join("?" for _ in chunk)
                try:
                    rows = self.runtime.read_all(
                        f"""SELECT c.context_key, c.context_json
                            FROM conversation_contexts c
                            WHERE c.rowid IN (
                                SELECT MAX(rowid) FROM conversation_contexts
                                WHERE context_key IN ({marks})
                                GROUP BY context_key
                            )
                              AND EXISTS (
                                  SELECT 1 FROM conversation_native_observations o
                                  WHERE o.context_key = c.context_key
                                    AND o.kind = 'input'
                                    AND o.delivery_state = 'input_observed'
                              )""",
                        chunk,
                    )
                except Exception:
                    rows = ()
                for row in rows:
                    _try_accept(row["context_key"], row["context_json"], mark_on_valid=True)

        # 3. Batched fallback for legacy/unhashed keys stored inline in conversation_native_observations.
        still_missing = [k for k in unique if k not in handled]
        if still_missing:
            for start in range(0, len(still_missing), 400):
                chunk = still_missing[start:start + 400]
                marks = ",".join("?" for _ in chunk)
                try:
                    rows = self.runtime.read_all(
                        f"""SELECT context_key, context_json
                            FROM conversation_native_observations
                            WHERE rowid IN (
                                SELECT MAX(rowid) FROM conversation_native_observations
                                WHERE context_key IN ({marks})
                                  AND kind = 'input'
                                  AND delivery_state = 'input_observed'
                                GROUP BY context_key
                            )""",
                        chunk,
                    )
                except Exception:
                    rows = ()
                for row in rows:
                    _try_accept(row["context_key"], row["context_json"], mark_on_valid=True)
        return resolved

    def evidence_context(self, window, context):
        key = window.get("context_key")
        if key is None:
            if context.scope.kind is ScopeKind.PRIVATE:
                return context
            raise TaskError("expression_sample_changed", "original group sample context is unavailable")
        if context.scope.kind is ScopeKind.GROUP:
            if type(key) is not str or len(key) != 64:
                raise TaskError("expression_sample_changed", "original group sample context is invalid")
            rows = self.runtime.read_all("""SELECT context_json FROM conversation_batches
                WHERE origin_key = ? ORDER BY rowid DESC LIMIT 1""", (key,))
            if not rows:
                try:
                    rows = self.runtime.read_all("""SELECT context_json FROM conversation_native_observations
                        WHERE context_key = ? AND kind = 'input' AND delivery_state = 'input_observed'
                        ORDER BY observed_at DESC, rowid DESC LIMIT 1""",
                        (key,))
                except Exception:
                    rows = ()
            from companion_v2.storage.native_dedup import resolve_context_json
            for row in rows:
                try:
                    original = TaskContext.restore(json.loads(resolve_context_json(self.runtime, row["context_json"])))
                except (TypeError, ValueError, KeyError):
                    continue
                if original.key == key and same_stable_group_scope(
                    original.scope,
                    context.scope,
                    left_role=original.role_binding.role,
                    right_role=context.role_binding.role,
                ):
                    return original
            raise TaskError("expression_sample_changed", "original sample belongs to another group or role")
        from .private_scope import current_private_context
        original = current_private_context(self.runtime, key, context.role_binding)
        same_role = (original is not None
            and original.scope.installation_id == context.scope.installation_id
            and original.scope.bot_id == context.scope.bot_id
            and original.role_binding.role == context.role_binding.role)
        if not same_role or original.scope.kind is not ScopeKind.PRIVATE:
            raise TaskError("expression_sample_changed", "original sample belongs to another role or window")
        return original

    def private_source_available(self, source, destination, at):
        """Recheck source authority and role selection before cross-relationship use."""
        if (source.scope.kind is not ScopeKind.PRIVATE
                or destination.scope.kind is not ScopeKind.PRIVATE
                or source.scope.installation_id != destination.scope.installation_id
                or source.scope.bot_id != destination.scope.bot_id
                or source.role_binding.role != destination.role_binding.role
                or source.actor.subject.kind is not SubjectKind.HUMAN):
            return False
        identity = self._owner().tasks.identity
        resolved = identity.resolve_authenticated(source.actor.principal, observed_at=at)
        role = identity.resolve_role(source.scope, observed_at=at)
        if (not resolved.is_success or not role.is_success
                or resolved.unwrap().subject != source.actor.subject
                or resolved.unwrap().binding_id != source.actor.binding_id
                or resolved.unwrap().binding_revision != source.actor.binding_revision
                or role.unwrap() != source.role_binding):
            return False
        try:
            self._owner().authorize(source, at)
            from .configuration import (application_subject_allowed_for_context, read_settings,
                                        source_subject_allowed_for_context)
            source_policy = read_settings(self.runtime, source)
            return (source_policy.private_learning_enabled
                    and source_subject_allowed_for_context(self.runtime, source)
                    and application_subject_allowed_for_context(self.runtime, destination))
        except Exception:
            return False
