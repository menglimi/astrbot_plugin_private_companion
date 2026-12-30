"""Dashboard review of model-suggested expression-style signals.

Adopting a signal is the only way it can influence later replies, and it is
always reversible: ``retire`` pauses an adopted rule while keeping its history
and ``restore`` can bring it back after the original evidence is checked
again. Rejecting is available even when the sampled writing has since been
withdrawn, so an operator is never left with an undecidable row.

``unavailable_reason`` only reports that the original evidence can no longer
be read (withdrawn, revoked or expired) and the run has no bounded excerpt to
fall back to. The rule itself is kept: its form, observation, proposal and
applicability stay listed, because an unreadable source never unlearns what the
operator already reviewed. A window reset is not unreadability; stored evidence
survives it and is only labelled with the reset moment (``evidence_reset_at``).
"""

from __future__ import annotations

import json
from datetime import datetime

from companion_v2.execution.models import TaskError, digest, encode, require, stamp
from companion_v2.execution.service import outcome
from companion_v2.foundation.refs import RoleOwnerRef, ScopeKind
from companion_v2.identity_policy.object_access import ObjectAccessPolicy

from ..conversation.scope_family import scope_family_keys
from ..role_work.growth.management import RoleGrowthManagement
from . import feedback as style_feedback
from . import style_rotation
from . import rule_details
from . import rule_support
from . import style_eviction
from .configuration import read_settings
from .learning import (
    DIMENSIONS,
    candidate_signature,
    form_identity,
    forms_match_duplicate,
    normalize_applicability,
)
from .sharing import MAX_IMPORT_SIGNALS, build_pack, normalize_pack
from .style_evidence import evidence_snapshot
from .window_scope import active_rule_count, handles_allowed, row_usable, rule_reason, rule_scope_counts


SHARE_PACK_SOURCE = "shared_pack"
DEDUPE_ACTOR = "system:dedupe"
VALID_KINDS = ("style", "grammar")
MAX_DEDUPE_PREVIEW_GROUPS = 24
# ``_run`` needs "the caller already looked this row up" to be distinguishable
# from "the lookup found nothing": the latter must still raise.
_UNREAD = object()


def _row_kind(row, detail=None):
    """Classify one expression signal into ``style`` or ``grammar``."""
    form = detail["form"] if isinstance(detail, dict) and isinstance(detail.get("form"), dict) else None
    if form is not None and form.get("kind") in VALID_KINDS:
        return form["kind"]
    return "grammar" if row["dimension"] == "sentence_rhythm" else "style"


def _effective_dedupe_form(row, detail=None):
    """Return stored concrete form, or derive one for legacy rules without metadata."""
    form = detail["form"] if isinstance(detail, dict) and isinstance(detail.get("form"), dict) else None
    if form is not None:
        return form
    pattern = " ".join(str(row["proposal"] or "").split())
    situation = " ".join(str(row["observation"] or "").split())
    if not pattern:
        return None
    return {
        "kind": _row_kind(row, None),
        "situation": situation,
        "pattern": pattern,
        "avoid": "",
    }


def _is_folded_dedupe_row(row):
    """Rows archived by ``dedupe_rules`` stay in SQLite for audit, out of active tab noise."""
    return row["state"] in ("retired", "rejected") and row["decided_by"] == DEDUPE_ACTOR


def _exported_form_identity(dimension, observation, proposal):
    """The form a rule without one is exported and re-imported as.

    ``sharing.build_pack`` writes such a rule as kind/situation/pattern, and
    ``normalize_pack`` turns those back into a form. Deriving the same form
    identity from the stored rule keeps its own share pack from adding a second
    copy. A rule whose fields cannot form a valid form exports none either, so
    the ordinary field signature still recognises that round trip.
    """
    try:
        return form_identity({"kind": "grammar" if dimension == "sentence_rhythm" else "style",
            "situation": " ".join(observation.split()), "pattern": " ".join(proposal.split()),
            "avoid": ""})
    except (TypeError, ValueError, AttributeError):
        return None


# A page cursor names the ``(created_at, signal_id)`` of the last row of the
# page. A bare signal id is the cursor older builds emitted when this list was
# ordered and paged by the identifier; that order cannot be resumed under the
# time order, so it is refused.
CURSOR_SEPARATOR = "|"


def page_cursor(row):
    """The page key: creation time, then the identifier as its tie-break."""
    return row["created_at"] + CURSOR_SEPARATOR + row["signal_id"]


def _page_after(value):
    """Decode a page cursor into the ``(created_at, signal_id)`` bound it names.

    A bare signal id was emitted by builds that paged this bucket by the
    identifier, ascending and unrelated to creation time. Resuming it under the
    time order cannot be both complete and duplicate free, so the page re-reads
    from the first page instead.
    """
    if value is None:
        return None, None
    created_at, separator, signal_id = value.partition(CURSOR_SEPARATOR)
    if not separator:
        raise TaskError("expression_query_invalid",
                        "the rule list was reordered; reload the list before loading more")
    try:
        named = datetime.fromisoformat(created_at)
    except ValueError:
        raise TaskError("expression_query_invalid", "invalid style cursor") from None
    if named.tzinfo is None or named.utcoffset() is None or not signal_id:
        raise TaskError("expression_query_invalid", "invalid style cursor")
    return stamp(named), signal_id


class ExpressionStyleManagement:
    def __init__(self, app):
        self.app = app
        self.runtime = app.runtime
        self.samples = app.expression_samples
        self.management = RoleGrowthManagement(app.role_growth)

    def list_samples(self, **arguments):
        from .sample_management import ExpressionSampleManagement
        return ExpressionSampleManagement(self).list(**arguments)

    def sample_command(self, **arguments):
        from .sample_management import ExpressionSampleManagement
        return ExpressionSampleManagement(self).command(**arguments)

    def sample_batch_command(self, **arguments):
        from .sample_management import ExpressionSampleManagement
        return ExpressionSampleManagement(self).batch_command(**arguments)

    def learn(self, **arguments):
        from .sample_management import ExpressionSampleManagement
        return ExpressionSampleManagement(self).learn(**arguments)

    def prepare_learn(self, **arguments):
        from .sample_management import ExpressionSampleManagement
        return ExpressionSampleManagement(self).prepare_learn(**arguments)

    def revise(self, **arguments):
        from .rule_management import revise
        return revise(self, **arguments)

    def _token(self, operator, context, row, policy_revision, *, pins=None):
        pin = (pins.get(row["signal_id"]) if pins is not None
               else style_eviction.read_pin(self.runtime, row["signal_id"]))
        return digest(["expression-style-decision.v2", operator.subject, operator.binding_id,
            operator.binding_revision, context.key, row["signal_id"], row["run_id"],
            row["state"], row["decision_key"], row["decided_at"], policy_revision,
            (pin or {}).get("operation_key")])

    def _family(self, context):
        """Current window plus the earlier windows of the same owner.

        A private family is the participant's own windows; a group family is
        every window of that group and role, including the synthetic identity
        scope the V1 group import wrote under. Both the review page and reply
        injection resolve the family here, so a rule can never be listed but
        unusable, or usable but unlisted.
        """
        return scope_family_keys(self.runtime, context)

    def _row(self, signal_id, owner, context, *, keys=None):
        if (type(signal_id) is not str or not signal_id.strip() or len(signal_id) > 512
                or signal_id != signal_id.strip()):
            raise TaskError("expression_signal_invalid", "select an original style signal")
        keys = keys if keys is not None else self._family(context)
        row = self.runtime.read_one(
            "SELECT * FROM expression_style_signals WHERE signal_id = ? AND owner_key = ? "
            "AND scope_key IN (" + ",".join("?" * len(keys)) + ")",
            (signal_id, digest(owner), *keys))
        if row is None:
            raise TaskError("expression_signal_unavailable", "style signal is unavailable in this role")
        return row

    def _page_runs(self, page_rows, owner_key):
        """Every stored run window one page cites, in one statement."""
        run_ids = tuple({row["run_id"] for row in page_rows})
        if not run_ids:
            return {}
        rows = self.runtime.read_all("""SELECT * FROM expression_style_runs
            WHERE owner_key = ? AND run_id IN (""" + ",".join("?" * len(run_ids)) + ")",
            (owner_key, *run_ids))
        return {(row["run_id"], row["scope_key"]): row for row in rows}

    def _run(self, row, owner, context, *, run=_UNREAD):
        if run is _UNREAD:
            run = self.runtime.read_one("""SELECT * FROM expression_style_runs
                WHERE run_id = ? AND owner_key = ? AND scope_key = ?""",
                (row["run_id"], digest(owner), row["scope_key"]))
        if run is None:
            raise TaskError("expression_signal_unavailable", "style run is unavailable in this role")
        try:
            window = json.loads(run["sample_json"])
            handles = json.loads(row["evidence_json"])
        except (TypeError, ValueError):
            raise TaskError("expression_sample_changed", "stored style samples are invalid") from None
        required = {"opened_at", "closed_at", "handles", "characters"}
        if (type(window) is not dict or not required <= set(window)
                or set(window) - required - {"context_key", "source_kind", "legacy", "texts"}
                or ("texts" in window and evidence_snapshot(window, handles) is None)
                or ("context_key" in window and (type(window["context_key"]) is not str
                    or len(window["context_key"]) != 64))
                or window.get("source_kind", "confirmed_reply") not in
                   ("confirmed_reply", "conversation_input", SHARE_PACK_SOURCE, "legacy_expression")
                or type(window.get("handles")) is not list
                or type(window.get("characters")) is not int or window["characters"] < 0
                or type(handles) is not list
                or (window.get("source_kind") == SHARE_PACK_SOURCE and (handles or window["handles"] or window["characters"] != 0))
                or (window.get("source_kind") not in (SHARE_PACK_SOURCE, "legacy_expression") and not handles)
                or any(type(value) is not str or value not in window["handles"] for value in handles)):
            raise TaskError("expression_sample_changed", "stored style samples are invalid")
        return run, window, handles

    def _authorize(self, operator, context, at):
        if context.scope.kind is ScopeKind.PRIVATE:
            return self.management._authorize(operator, context, at)
        if context.scope.kind is not ScopeKind.GROUP:
            raise TaskError("expression_scope_required", "select a private or group conversation")
        self.samples._authorize(context, at)
        current = require(self.app.tasks.identity.resolve_role(context.scope, observed_at=at))
        if current != context.role_binding:
            raise TaskError("expression_binding_changed", "the original group role is no longer bound")
        access = require(ObjectAccessPolicy(self.runtime).scope_access(operator, scope=context.scope,
            action="configuration.read", observed_at=at, core_only=True))
        owner = RoleOwnerRef(context.scope.installation_id, context.scope.bot_id,
                             context.role_binding.role.subject_id)
        return owner, access.policy_revision

    def _evidence_context(self, window, context):
        return self.samples.evidence_context(window, context)

    def _window(self, window, at):
        try:
            opened_at = datetime.fromisoformat(window["opened_at"])
            closed_at = datetime.fromisoformat(window["closed_at"])
        except (TypeError, ValueError):
            raise TaskError("expression_sample_changed", "stored style window is invalid") from None
        if (opened_at.tzinfo is None or opened_at.utcoffset() is None
                or closed_at.tzinfo is None or closed_at.utcoffset() is None):
            raise TaskError("expression_sample_changed", "stored style window is invalid")
        if opened_at > closed_at or closed_at > at:
            raise TaskError("expression_sample_changed", "style window is not yet complete")
        return opened_at, closed_at

    def _basis(self, row, owner, context, at):
        """Recheck only the samples this signal cites."""
        _, window, handles = self._run(row, owner, context)
        snapshot = evidence_snapshot(window, handles)
        if snapshot is not None:
            if window.get("source_kind") == "conversation_input":
                sample_context = None
                if window.get("context_key"):
                    try:
                        sample_context = self._evidence_context(window, context)
                    except TaskError:
                        sample_context = None
                if not handles_allowed(self.samples, context, handles, source=sample_context):
                    raise TaskError("expression_sample_changed", "sample approval was revoked")
            return list(snapshot)
        opened_at, closed_at = self._window(window, at)
        if window.get("source_kind") == SHARE_PACK_SOURCE:
            return []
        if window.get("source_kind") == "legacy_expression":
            from .legacy_import import evidence
            return evidence(window, handles)
        try:
            sample_context = self._evidence_context(window, context)
            if (window.get("source_kind") == "conversation_input"
                    and not handles_allowed(self.samples, context, handles, source=sample_context)):
                raise TaskError("expression_sample_changed", "sample approval was revoked")
            # The rule's own evidence is durable: a later /reset dates it but
            # never revokes it, so adopting, restoring or editing still works.
            return self.samples.describe_handles(handles, opened_at, closed_at, sample_context, at,
                source_kind=window.get("source_kind", "confirmed_reply"), durable=True)
        except TaskError as error:
            raise TaskError("expression_sample_changed", str(error)) from None

    @outcome
    def list(self, *, operator, context, state="pending", dimension=None, kind=None, limit=20, after_id=None):
        if state not in ("pending", "adopted", "rejected", "retired"):
            raise TaskError("expression_query_invalid", "unknown style signal state")
        if dimension is not None and dimension not in DIMENSIONS:
            raise TaskError("expression_query_invalid", "unknown style dimension")
        if kind is not None and kind not in VALID_KINDS:
            raise TaskError("expression_query_invalid", "unknown style kind")
        if type(limit) is not int or not 1 <= limit <= 50 or (after_id is not None and
                (type(after_id) is not str or not after_id.strip() or len(after_id) > 512)):
            raise TaskError("expression_query_invalid", "invalid style page")
        at = self.management.ledger.now()
        # A review page is a live projection; decision tokens fence concurrent changes.
        # Keep the SQLite lock around each read, not the full source recheck.
        owner, policy_revision = self._authorize(operator, context, at)
        owner_key = digest(owner)
        keys = self._family(context)
        placeholders = ",".join("?" * len(keys))
        after_created, after_signal = _page_after(after_id)
        # Compute authoritative kind counts over the full visible state bucket
        # before applying pagination, and exclude rows folded by reversible
        # duplicate consolidation from retired/rejected tab noise.
        meta_rows = self.runtime.read_all(f"""SELECT signal_id, dimension, state, decided_by, created_at
            FROM expression_style_signals
            WHERE owner_key = ? AND scope_key IN ({placeholders}) AND state = ?
              AND (? IS NULL OR dimension = ?)
            ORDER BY created_at DESC, signal_id DESC""",
            (owner_key, *keys, state, dimension, dimension))
        visible_meta = [row for row in meta_rows if not _is_folded_dedupe_row(row)]
        forms_all = rule_details.read_many(self.runtime, [row["signal_id"] for row in visible_meta])
        kind_counts = {"style": 0, "grammar": 0}
        filtered_meta = []
        for row in visible_meta:
            row_kind = _row_kind(row, forms_all.get(row["signal_id"]))
            kind_counts[row_kind] = kind_counts.get(row_kind, 0) + 1
            if kind is not None and row_kind != kind:
                continue
            filtered_meta.append(row)
        if after_created is not None:
            cursor_meta = [
                row for row in filtered_meta
                if row["created_at"] < after_created
                or (row["created_at"] == after_created and row["signal_id"] < after_signal)
            ]
        else:
            cursor_meta = filtered_meta
        has_next = len(cursor_meta) > limit
        page_meta = cursor_meta[:limit]
        page_ids = [row["signal_id"] for row in page_meta]
        if page_ids:
            fetched = self.runtime.read_all(
                "SELECT * FROM expression_style_signals WHERE owner_key = ? AND signal_id IN ("
                + ",".join("?" * len(page_ids)) + ")",
                (owner_key, *page_ids))
            by_id = {row["signal_id"]: row for row in fetched}
            page_rows = [by_id[signal_id] for signal_id in page_ids if signal_id in by_id]
        else:
            page_rows = []
        items = []
        evidence_cache = {}

        def describe_once(handles, opened_at, closed_at, sample_context, source_kind):
            key = (sample_context.key, source_kind, stamp(opened_at), stamp(closed_at), tuple(handles))
            if key not in evidence_cache:
                try:
                    evidence_cache[key] = (True, self.samples.describe_handles(
                        handles, opened_at, closed_at, sample_context, at,
                        source_kind=source_kind, durable=True))
                except TaskError as error:
                    evidence_cache[key] = (False, error.code)
            available, value = evidence_cache[key]
            if not available:
                raise TaskError(value, "stored expression evidence is unavailable")
            return list(value)

        # Adopted rules rotate by how recently they were injected, so the
        # review view reports that ledger: a rule used on every turn while
        # others wait is exactly the distribution this page has to show.
        # A rule that negative feedback returned to review keeps that
        # ledger, so pending rules report it too instead of reading as new.
        usage_map = {}
        if state in ("pending", "adopted", "retired"):
            # One scan answers every window of the family, not one scan per window.
            rotation = style_rotation.usage_many(self.runtime, owner_key, keys)
            for scope_key in keys:
                for signal_id, (injections, last) in rotation[scope_key].items():
                    previous = usage_map.get(signal_id, (0, None))
                    latest = max((item for item in (previous[1], last) if item is not None),
                                 default=None)
                    usage_map[signal_id] = (previous[0] + injections, latest)
        feedback_map = {}
        for scope_key in keys:
            feedback_map.update(style_feedback.usage(self.runtime, owner_key, scope_key))
        # The family holds rules from every window, but only the rules reply
        # injection can really use here may consume the budget, count in the
        # state tabs, or hide a learnable rule from the learning gate.
        usable_counts, rotated_rules = rule_scope_counts(self.runtime, context, owner_key, keys,
                                                         samples=self.samples, at=at)
        capacity = {"active": sum(usable_counts.values()),
                    "limit": read_settings(self.runtime, context).active_signal_limit}
        counts = {}
        for scope_key in keys:
            for item in self.runtime.read_all("""SELECT state, COUNT(*) AS count
                    FROM expression_style_signals
                    WHERE owner_key = ? AND scope_key = ?
                      AND NOT (state IN ('retired', 'rejected') AND COALESCE(decided_by, '') = ?)
                    GROUP BY state""",
                    (owner_key, scope_key, DEDUPE_ACTOR)):
                counts[item["state"]] = counts.get(item["state"], 0) + item["count"]
        # The state tabs read the same injectable set as the capacity: a
        # rotated group dialogue rule is still listed, but not as an available
        # enabled rule. Its row count stays visible as ``rotated_rules``.
        for name in ("pending", "adopted"):
            counts[name] = usable_counts.get(name, 0)
        # Everything below is per row, so the lookups a whole page shares are read
        # once: the stored run window and the stored form. Each of them used to be
        # its own statement per rule, and every statement waits on the one storage
        # lock, so the page cost grew with the number of rules instead of the page.
        runs = self._page_runs(page_rows, owner_key)
        forms = forms_all
        page_signal_ids = [row["signal_id"] for row in page_rows]
        pins = style_eviction.pin_records(self.runtime, page_signal_ids)
        retire_reasons = (
            style_eviction.read_retire_reasons_many(self.runtime, page_signal_ids)
            if state == "retired"
            else {}
        )
        for row in page_rows:
            unavailable, evidence = None, []
            applicability = None
            source_kind = "confirmed_reply"
            reset_at = None
            run = None
            snapshot = None
            # Whether reply injection would really use this rule here. It is
            # the answer the capacity, the state tabs, the restore gate, the
            # learning budget and the import preview share, so it is decided
            # by the predicate alone and never by what the page can display.
            injectable = False
            # The stored run window is the rule's own record. When it cannot
            # be read the reviewed form is unknown, so the body stays hidden;
            # that is a different failure from a rule this window can no
            # longer inject.
            damaged = False
            if state in ("pending", "adopted", "retired", "rejected"):
                try:
                    applicability = normalize_applicability(json.loads(row["applicability_json"]))
                except (TypeError, ValueError):
                    unavailable = "expression_applicability_invalid"
                if unavailable is None:
                    try:
                        run, window, handles = self._run(row, owner, context,
                            run=runs.get((row["run_id"], row["scope_key"])))
                        snapshot = evidence_snapshot(window, handles)
                        source_kind = window.get("source_kind", "confirmed_reply")
                        opened_at, closed_at = self._window(window, at)
                    except TaskError as error:
                        unavailable, damaged = error.code, True
                    except (TypeError, ValueError):
                        # Damaged stored evidence is unreadable evidence; it
                        # is not a problem with the rule's applicability.
                        unavailable, damaged = "expression_sample_changed", True
                    else:
                        # The rule itself is intact; the only question is
                        # whether reply injection would really use it here.
                        # Window ownership, a re-readable source and the
                        # sample approval are the same preconditions
                        # injection applies.
                        unavailable = rule_reason(context, row["scope_key"], window, handles,
                                                  samples=self.samples, at=at, family_keys=keys)
                        injectable = unavailable is None and row["state"] in ("pending", "adopted")
                        if unavailable is None and snapshot is not None:
                            # The run owns a bounded excerpt of the evidence it
                            # cited.  The original conversation may already be
                            # gone, but the reviewed form can still be rechecked
                            # against that immutable excerpt.
                            evidence = list(snapshot)
                        elif unavailable is None:
                            try:
                                if source_kind == "legacy_expression":
                                    from .legacy_import import evidence as legacy_evidence
                                    evidence = legacy_evidence(window, handles)
                                elif source_kind != SHARE_PACK_SOURCE:
                                    sample_context = self._evidence_context(window, context)
                                    evidence = describe_once(handles, opened_at, closed_at,
                                                             sample_context, source_kind)
                                    reset_at = self.samples.evidence_reset_at(sample_context, closed_at)
                            except TaskError as error:
                                # Only the text behind the rule cannot be shown.
                                # The rule is still injectable here, so the page
                                # may say the reference is unreadable without
                                # pretending the rule stopped working.
                                unavailable = error.code
                            except (TypeError, ValueError):
                                unavailable = "expression_applicability_invalid"
                        if unavailable is None and source_kind == "conversation_input":
                            for extra in rule_support.observations(self.runtime, row["signal_id"]):
                                try:
                                    extra_window, extra_handles = extra["window"], extra["handles"]
                                    extra_start, extra_end = self._window(extra_window, at)
                                    extra_context = self._evidence_context(extra_window, context)
                                    if handles_allowed(self.samples, context, extra_handles, source=extra_context):
                                        evidence.extend(describe_once(extra_handles,
                                            extra_start, extra_end, extra_context,
                                            "conversation_input"))
                                except (TaskError, KeyError, TypeError, ValueError):
                                    continue
            pinned = pins.get(row["signal_id"], {}).get("pinned") is True
            can_pin = state == "adopted" and (pinned or unavailable is None)
            if state == "pending":
                actions = ["reject"] if unavailable is not None else ["adopt", "reject"]
            elif state == "adopted":
                # A rule can always be paused, even if the source has
                # since become unavailable. The pause itself does not
                # depend on re-reading the old evidence.
                actions = ["retire", "unpin" if pinned else "pin"] if can_pin else ["retire"]
            elif state == "retired":
                actions = [] if unavailable is not None else ["restore"]
            else:
                actions = [] if unavailable is not None else ["reconsider"]
            injections, last = usage_map.get(row["signal_id"], (0, None))
            feedback = feedback_map.get(row["signal_id"], {})
            detail = forms.get(row["signal_id"])
            legacy = rule_details.legacy_counts(detail)
            injections += legacy["use_count"]
            # A rule whose window moved on or whose approval was withdrawn
            # keeps its reviewed form: the rule is intact, only its influence
            # ended. Unreadable evidence keeps the body too and only hides the
            # cited text. A damaged stored record still hides the body,
            # because nothing verifiable is left to show.
            visible = unavailable is None or not damaged
            retire_meta = retire_reasons.get(row["signal_id"]) or {}
            auto_retired = bool(
                row["state"] == "retired"
                and (row["decided_by"] == style_eviction.AUTO_EVICT_ACTOR or retire_meta.get("reason"))
            )
            retire_reason = retire_meta.get("reason") or (
                "capacity_auto_evict" if row["state"] == "retired" and row["decided_by"] == style_eviction.AUTO_EVICT_ACTOR else None
            )
            from types import SimpleNamespace as _SimpleNamespace
            from .prereview import classify_candidate_tier
            prereview_tier = None
            prereview_reason = None
            if row["state"] == "pending" and visible and unavailable is None:
                try:
                    raw_handles = json.loads(row["evidence_json"])
                    if not isinstance(raw_handles, list):
                        raw_handles = []
                except (TypeError, ValueError):
                    raw_handles = []
                tier_eval = classify_candidate_tier(
                    _SimpleNamespace(
                        dimension=row["dimension"],
                        confidence=row["confidence"],
                        evidence_handles=tuple(raw_handles),
                        applicability=applicability,
                        expression=detail["form"] if detail else None,
                        proposal=row["proposal"],
                        is_persona_roleplay_echo=False,
                    ),
                    source_kind=source_kind,
                )
                prereview_tier = tier_eval.tier
                prereview_reason = tier_eval.reason
            items.append({"signal_id": row["signal_id"], "run_id": row["run_id"],
                "dimension": row["dimension"], "source_kind": source_kind,
                "applicability": applicability,
                # An unreadable source never removes the rule itself: only
                # the evidence it can no longer recheck is withheld, so the
                # reviewed form stays visible and actionable. A damaged
                # stored record is the exception: nothing verifiable is
                # left, so the body stays hidden.
                "expression": detail["form"] if detail and visible else None,
                "observation": row["observation"] if visible else None,
                "proposal": row["proposal"] if visible else None,
                "evidence": evidence if unavailable is None else [],
                "evidence_snapshot": bool(snapshot),
                "evidence_reset_at": reset_at if unavailable is None else None,
                "confidence": row["confidence"], "state": row["state"],
                "prereview_tier": prereview_tier, "prereview_reason": prereview_reason,
                "pinned": pinned, "can_pin": can_pin,
                "auto_retired": auto_retired, "retire_reason": retire_reason,
                "created_at": row["created_at"], "decided_at": row["decided_at"],
                "injections": injections,
                "last_injected_at": last.isoformat() if last is not None else None,
                "positive_feedback": feedback.get("positive_count", 0) + legacy.get("positive_feedback", 0),
                "negative_feedback": feedback.get("negative_count", 0) + legacy.get("negative_feedback", 0),
                "last_feedback": feedback.get("last_feedback"),
                "last_feedback_at": feedback.get("last_feedback_at"),
                "review_reason": feedback.get("review_reason"),
                "source_title": run["summary"] if visible and source_kind in (SHARE_PACK_SOURCE, "legacy_expression") else None,
                "unavailable_reason": unavailable, "injectable": injectable, "actions": actions,
                # Editing, restoring and reconsidering all recheck the
                # original evidence, so they stay closed while it cannot be
                # read; retiring never needed it.
                "can_revise": unavailable is None,
                "view_token": self._token(operator, context, row, policy_revision, pins=pins)})
        current_owner, current_revision = self._authorize(operator, context, self.management.ledger.now())
        if current_owner != owner or current_revision != policy_revision:
            raise TaskError("expression_view_stale", "the rule view changed while it was being read")
        return {"items": items, "state": state,
            "next_cursor": page_cursor(page_rows[-1]) if has_next and page_rows else None,
            "context_key": context.key, "role_id": owner.persona_id, "capacity": capacity,
            "counts": counts, "kind_counts": kind_counts,
            "total_count": kind_counts["style"] + kind_counts["grammar"],
            "rotated_rules": rotated_rules}

    def preview_dedupe(self, *, operator, context):
        """Read-only preview of duplicate expression rules across this scope family."""
        return self.dedupe_rules(operator=operator, context=context, dry_run=True)

    @staticmethod
    def _dedupe_entry_summary(entry, *, action=None):
        form = entry["form"]
        payload = {
            "signal_id": entry["row"]["signal_id"],
            "state": entry["row"]["state"],
            "kind": entry["kind"],
            "pattern": (form.get("pattern") if isinstance(form, dict) else "") or entry["row"]["proposal"] or "",
            "situation": (form.get("situation") if isinstance(form, dict) else "") or entry["row"]["observation"] or "",
            "injections": entry["injections"],
        }
        if action is not None:
            payload["action"] = action
        return payload

    def _plan_dedupe(self, context, owner_key, keys, at, *, connection=None):
        placeholders = ",".join("?" * len(keys))
        statement = f"""SELECT s.*, r.sample_json
            FROM expression_style_signals s
            JOIN expression_style_runs r ON r.run_id = s.run_id
            WHERE s.owner_key = ? AND s.scope_key IN ({placeholders})
              AND NOT (s.state IN ('retired', 'rejected') AND COALESCE(s.decided_by, '') = ?)
            ORDER BY s.created_at DESC, s.signal_id DESC"""
        parameters = (owner_key, *keys, DEDUPE_ACTOR)
        rows = (connection.execute(statement, parameters).fetchall()
                if connection is not None else self.runtime.read_all(statement, parameters))
        if not rows:
            return []
        forms_by_id = rule_details.read_many(self.runtime, [row["signal_id"] for row in rows])
        rotation = style_rotation.usage_many(self.runtime, owner_key, keys)
        usage_map = {}
        for scope_key in keys:
            for signal_id, (injections, last) in rotation[scope_key].items():
                previous = usage_map.get(signal_id, (0, None))
                latest = max((item for item in (previous[1], last) if item is not None), default=None)
                usage_map[signal_id] = (previous[0] + injections, latest)

        entries_by_state = {"adopted": [], "pending": [], "retired": [], "rejected": []}
        for row in rows:
            state = row["state"]
            if state not in entries_by_state:
                continue
            detail = forms_by_id.get(row["signal_id"])
            form = _effective_dedupe_form(row, detail)
            if form is None:
                continue
            try:
                handles = json.loads(row["evidence_json"])
                if type(handles) is not list:
                    handles = []
            except (TypeError, ValueError):
                handles = []
            try:
                window = json.loads(row["sample_json"])
                if type(window) is not dict:
                    window = {}
            except (TypeError, ValueError):
                window = {}
            rot_injections, last_injected = usage_map.get(row["signal_id"], (0, None))
            legacy_use = rule_details.legacy_counts(detail).get("use_count", 0)
            total_injections = rot_injections + legacy_use
            injectable = (row_usable(context, row, samples=self.samples, at=at, family_keys=keys)
                          if state in ("adopted", "pending") else False)
            entries_by_state[state].append({
                "row": row,
                "form": form,
                "kind": _row_kind(row, detail),
                "handles": tuple(value for value in handles if isinstance(value, str)),
                "window": window,
                "injections": total_injections,
                "last_injected": last_injected,
                "injectable": injectable,
            })

        def rank_key(entry):
            row = entry["row"]
            return (1 if entry["injectable"] else 0, entry["injections"], row["created_at"], row["signal_id"])

        def matches(survivor, candidate):
            return forms_match_duplicate(
                survivor["form"],
                candidate["form"],
                left_handles=survivor["handles"],
                right_handles=candidate["handles"],
                same_scope=(survivor["row"]["scope_key"] == candidate["row"]["scope_key"]),
            )

        def cluster(entries, *, action):
            ordered = sorted(entries, key=rank_key, reverse=True)
            claimed = set()
            survivors = []
            clusters = []
            for entry in ordered:
                signal_id = entry["row"]["signal_id"]
                if signal_id in claimed:
                    continue
                claimed.add(signal_id)
                survivors.append(entry)
                duplicates = []
                for other in ordered:
                    other_id = other["row"]["signal_id"]
                    if other_id in claimed:
                        continue
                    if matches(entry, other):
                        claimed.add(other_id)
                        duplicates.append((other, action))
                if duplicates:
                    clusters.append({"survivor": entry, "duplicates": duplicates})
            return survivors, clusters

        plan = []
        adopted_survivors, adopted_clusters = cluster(entries_by_state["adopted"], action="retire_and_merge")
        plan.extend(adopted_clusters)

        # Pending rules that duplicate an already-adopted rule fold into that adopted survivor.
        adopted_index = {entry["row"]["signal_id"]: entry for entry in adopted_survivors}
        plan_by_survivor = {item["survivor"]["row"]["signal_id"]: item for item in plan}
        remaining_pending = []
        for entry in sorted(entries_by_state["pending"], key=rank_key, reverse=True):
            matched_adopted = next((surv for surv in adopted_survivors if matches(surv, entry)), None)
            if matched_adopted is not None:
                surv_id = matched_adopted["row"]["signal_id"]
                bucket = plan_by_survivor.get(surv_id)
                if bucket is None:
                    bucket = {"survivor": adopted_index[surv_id], "duplicates": []}
                    plan.append(bucket)
                    plan_by_survivor[surv_id] = bucket
                bucket["duplicates"].append((entry, "reject_and_merge"))
            else:
                remaining_pending.append(entry)
        _, pending_clusters = cluster(remaining_pending, action="reject_and_merge")
        plan.extend(pending_clusters)

        _, retired_clusters = cluster(entries_by_state["retired"], action="fold_duplicate")
        plan.extend(retired_clusters)
        _, rejected_clusters = cluster(entries_by_state["rejected"], action="fold_duplicate")
        plan.extend(rejected_clusters)
        return plan

    @outcome
    def dedupe_rules(self, *, operator, context, dry_run=True, operation_key=None):
        """Safely preview or consolidate duplicate rules without deleting database rows.

        Duplicate ``adopted`` rules merge their support observations and injection
        counts into the highest-usage / newest injectable survivor and are
        reversibly retired with a ``merged_into`` audit marker. Duplicate
        ``pending``, ``retired``, and ``rejected`` entries are folded with the
        same reversible audit trail.
        """
        if type(dry_run) is not bool:
            raise TaskError("expression_command_invalid", "dry_run must be a boolean")
        if not dry_run:
            self.management._validate_operation_key(operation_key)
        at = self.management.ledger.now()

        def format_plan(plan, *, applied):
            by_state = {"adopted": 0, "pending": 0, "retired": 0, "rejected": 0}
            groups = []
            duplicate_count = 0
            for item in plan:
                survivor = item["survivor"]
                dups = item["duplicates"]
                duplicate_count += len(dups)
                for dup, _ in dups:
                    dup_state = dup["row"]["state"]
                    if dup_state in by_state:
                        by_state[dup_state] += 1
                if len(groups) < MAX_DEDUPE_PREVIEW_GROUPS:
                    groups.append({
                        "state": survivor["row"]["state"],
                        "kind": survivor["kind"],
                        "survivor": self._dedupe_entry_summary(survivor),
                        "duplicates": [self._dedupe_entry_summary(dup, action=action) for dup, action in dups],
                    })
            return {
                "dry_run": dry_run,
                "replayed": False,
                "group_count": len(plan),
                "duplicate_count": duplicate_count,
                "merged_count": duplicate_count if applied else 0,
                "by_state": by_state,
                "groups": groups,
            }

        if dry_run:
            with self.runtime.read_snapshot():
                owner, _ = self._authorize(operator, context, at)
                owner_key = digest(owner)
                keys = self._family(context)
                plan = self._plan_dedupe(context, owner_key, keys, at)
                return format_plan(plan, applied=False)

        receipt_key = rule_details.DEDUPE_OP_PREFIX + digest([operator.subject, context.key, operation_key])
        with self.runtime.transaction() as connection:
            owner, _ = self._authorize(operator, context, at)
            existing_receipt = connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?", (receipt_key,)).fetchone()
            if existing_receipt is not None:
                try:
                    cached = json.loads(existing_receipt["value"])
                except (TypeError, ValueError):
                    cached = None
                if isinstance(cached, dict):
                    return {**cached, "replayed": True}
            owner_key = digest(owner)
            keys = self._family(context)
            plan = self._plan_dedupe(context, owner_key, keys, at, connection=connection)
            merged_total = 0
            for item in plan:
                survivor = item["survivor"]
                surv_row = survivor["row"]
                surv_id = surv_row["signal_id"]
                surv_handles = list(survivor["handles"])
                for dup, action in item["duplicates"]:
                    dup_row = dup["row"]
                    dup_id = dup_row["signal_id"]
                    dup_state = dup_row["state"]
                    if dup_state in ("adopted", "pending") and surv_row["state"] in ("adopted", "pending"):
                        if dup["window"].get("source_kind") == "conversation_input":
                            rule_support.merge_from(
                                self.runtime,
                                surv_id,
                                dup_id,
                                source_window=dup["window"],
                                source_handles=dup["handles"],
                                target_original_handles=surv_handles,
                                connection=connection,
                            )
                    if dup_state == "adopted" and surv_row["state"] == "adopted":
                        if dup["injections"] > 0 or dup["last_injected"] is not None:
                            style_rotation.add_usage(
                                self.runtime,
                                owner_key=owner_key,
                                scope_key=surv_row["scope_key"],
                                signal_id=surv_id,
                                delta=dup["injections"],
                                last_injected_at=dup["last_injected"],
                                connection=connection,
                            )
                    target_state = "retired" if dup_state in ("adopted", "retired") else "rejected"
                    decision_key = digest([operator.subject, context.key, operation_key, dup_id, "dedupe", surv_id])
                    changed = connection.execute("""UPDATE expression_style_signals
                        SET state = ?, decided_at = ?, decided_by = ?, decision_key = ?
                        WHERE signal_id = ? AND owner_key = ? AND scope_key = ? AND state = ?""",
                        (target_state, stamp(at), DEDUPE_ACTOR, decision_key,
                         dup_id, owner_key, dup_row["scope_key"], dup_state))
                    if changed.rowcount == 1:
                        rule_details.write_merge(
                            self.runtime,
                            dup_id,
                            merged_into=surv_id,
                            previous_state=dup_state,
                            at=at,
                            actor=operator.subject.subject_id,
                            operation_key=operation_key,
                            connection=connection,
                        )
                        merged_total += 1
            result = format_plan(plan, applied=True)
            result["merged_count"] = merged_total
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (receipt_key, encode(result)))
        self.app.notify()
        return result

    @outcome
    def cleanup_unreadable(self, *, operator, context, operation_key):
        """Reject pending candidates whose original evidence is already gone.

        A retention/reset can remove the cited conversation while the learned
        candidate remains.  Such a row can never be adopted (the source cannot
        be rechecked) and would otherwise require one click per card.  This is
        deliberately a batch *reject*, never an adoption path: the rule text is
        kept in the rejected tab for audit, but no unverified rule is enabled.
        """
        self.management._validate_operation_key(operation_key)
        at = self.management.ledger.now()
        with self.runtime.transaction() as connection:
            owner, policy_revision = self._authorize(operator, context, at)
            keys = self._family(context)
            placeholders = ",".join("?" * len(keys))
            rows = self.runtime.read_all(f"""SELECT * FROM expression_style_signals
                WHERE owner_key = ? AND scope_key IN ({placeholders}) AND state = 'pending'
                ORDER BY created_at DESC, signal_id DESC LIMIT 500""",
                (digest(owner), *keys))
            rejected = 0
            for row in rows:
                try:
                    _, window, handles = self._run(row, owner, context)
                    if rule_reason(context, row["scope_key"], window, handles,
                                   samples=self.samples, at=at, family_keys=keys) is None:
                        continue
                except TaskError:
                    pass
                decision_key = digest([operator.subject, context.key, operation_key,
                                       row["signal_id"], "cleanup"])
                changed = connection.execute("""UPDATE expression_style_signals
                    SET state = 'rejected', decided_at = ?, decided_by = ?, decision_key = ?
                    WHERE signal_id = ? AND owner_key = ? AND scope_key = ? AND state = 'pending'""",
                    (stamp(at), "system:cleanup", decision_key, row["signal_id"],
                     digest(owner), row["scope_key"]))
                rejected += changed.rowcount
            self.app.notify()
            return {"rejected": rejected}

    @outcome
    def command(self, *, operator, context, signal_id, action, view_token, operation_key):
        if action not in ("adopt", "reject", "retire", "restore", "reconsider", "pin", "unpin"):
            raise TaskError("expression_command_invalid", "select adopt, reject, retire, restore, pin or unpin")
        self.management._validate_operation_key(operation_key)
        at = self.management.ledger.now()
        with self.runtime.transaction() as connection:
            owner, policy_revision = self._authorize(operator, context, at)
            keys = self._family(context)
            row = self._row(signal_id, owner, context, keys=keys)
            row_detail = rule_details.read_many(self.runtime, [signal_id]).get(signal_id)
            row_kind = _row_kind(row, row_detail)
            decision_key = digest([operator.subject, context.key, operation_key, signal_id, action])
            if action in ("pin", "unpin"):
                if row["state"] != "adopted":
                    raise TaskError("expression_command_invalid", "only adopted style rules can be pinned or unpinned")
                desired_pin = action == "pin"
                existing_pin = style_eviction.read_pin(self.runtime, signal_id, connection=connection)
                if (existing_pin is not None
                        and existing_pin.get("operation_key") == decision_key
                        and existing_pin.get("pinned") is desired_pin):
                    next_pins = {signal_id: existing_pin}
                    return {
                        "signal_id": signal_id, "state": "adopted", "previous_state": "adopted",
                        "dimension": row["dimension"], "kind": row_kind,
                        "pinned": desired_pin, "replayed": True, "counts_delta": {},
                        "view_token": self._token(operator, context, row, policy_revision, pins=next_pins),
                    }
                if type(view_token) is not str or view_token != self._token(
                    operator, context, row, policy_revision, pins={signal_id: existing_pin},
                ):
                    raise TaskError("expression_view_stale", "refresh the style signal before deciding")
                if desired_pin:
                    self._basis(row, owner, context, at)
                pin_doc = style_eviction.set_pin(
                    self.runtime,
                    signal_id,
                    pinned=desired_pin,
                    at=at,
                    actor=operator.subject.subject_id,
                    operation_key=decision_key,
                    connection=connection,
                )
                next_pins = {signal_id: pin_doc}
                next_token = self._token(operator, context, row, policy_revision, pins=next_pins)
                self.app.notify()
                return {
                    "signal_id": signal_id, "state": "adopted", "previous_state": "adopted",
                    "dimension": row["dimension"], "kind": row_kind,
                    "pinned": desired_pin, "replayed": False, "counts_delta": {},
                    "view_token": next_token,
                }
            if row["decision_key"] == decision_key and row["state"] == self._target(action):
                return {
                    "signal_id": signal_id, "state": row["state"], "previous_state": row["state"],
                    "dimension": row["dimension"], "kind": row_kind,
                    "replayed": True, "counts_delta": {},
                    "view_token": self._token(operator, context, row, policy_revision),
                }
            if type(view_token) is not str or view_token != self._token(operator, context, row, policy_revision):
                raise TaskError("expression_view_stale", "refresh the style signal before deciding")
            allowed = {
                "pending": {"adopt", "reject"},
                "adopted": {"retire"},
                "retired": {"restore"},
                "rejected": {"reconsider"},
            }
            if action not in allowed.get(row["state"], set()):
                if row["state"] == "rejected":
                    raise TaskError("expression_decided", "style signal has already been rejected")
                raise TaskError("expression_command_invalid", "this style signal cannot use that action")
            if action in ("adopt", "restore", "reconsider"):
                self._basis(row, owner, context, at)
            if action in ("restore", "reconsider"):
                active = active_rule_count(self.runtime, context, digest(owner), keys,
                                           samples=self.samples, at=at, connection=connection)
                if active >= read_settings(self.runtime, context).active_signal_limit:
                    raise TaskError("expression_capacity_reached", "retire an unused rule before restoring another")
            previous_state = row["state"]
            target_state = self._target(action)
            decided_at_str = stamp(at)
            was_usable = True
            if previous_state in ("pending", "adopted") and target_state in ("retired", "rejected"):
                run_row = connection.execute(
                    """SELECT sample_json FROM expression_style_runs
                    WHERE run_id = ? AND owner_key = ? AND scope_key = ?""",
                    (row["run_id"], digest(owner), row["scope_key"]),
                ).fetchone()
                if run_row is None:
                    was_usable = False
                else:
                    was_usable = row_usable(
                        context,
                        {**dict(row), "sample_json": run_row["sample_json"]},
                        samples=self.samples,
                        at=at,
                        family_keys=frozenset(keys),
                    )
            changed = connection.execute("""UPDATE expression_style_signals
                SET state = ?, decided_at = ?, decided_by = ?, decision_key = ?
                WHERE signal_id = ? AND owner_key = ? AND scope_key = ? AND state = ?""",
                (target_state, decided_at_str, operator.subject.subject_id, decision_key,
                 signal_id, digest(owner), row["scope_key"], previous_state))
            if changed.rowcount != 1:
                raise TaskError("expression_decided", "style signal changed during decision")
            if action == "retire":
                style_eviction.clear_pin(self.runtime, signal_id, connection=connection)
            elif action == "restore":
                style_eviction.clear_retire_reason(self.runtime, signal_id, connection=connection)
            updated_row = {
                **dict(row),
                "state": target_state,
                "decided_at": decided_at_str,
                "decided_by": operator.subject.subject_id,
                "decision_key": decision_key,
            }
            next_token = self._token(operator, context, updated_row, policy_revision, pins={})
            self.app.notify()
            counts_delta = {}
            if previous_state != target_state:
                if previous_state not in ("pending", "adopted") or was_usable:
                    counts_delta[previous_state] = -1
                if target_state not in ("pending", "adopted") or was_usable:
                    counts_delta[target_state] = 1
            return {
                "signal_id": signal_id,
                "state": target_state,
                "previous_state": previous_state,
                "dimension": row["dimension"],
                "kind": row_kind,
                "replayed": False,
                "counts_delta": counts_delta,
                "view_token": next_token,
            }

    @outcome
    def batch_command(self, *, operator, context, items, operation_key):
        """Decide up to 100 expression signals atomically inside a single SQLite transaction."""
        if not isinstance(items, list) or not 1 <= len(items) <= 100:
            raise TaskError("expression_command_invalid", "select between 1 and 100 style signals")
        self.management._validate_operation_key(operation_key)
        valid_actions = {"adopt", "reject", "retire", "restore", "reconsider", "pin", "unpin"}
        normalized = []
        seen_ids = set()
        for entry in items:
            if not isinstance(entry, dict):
                raise TaskError("expression_command_invalid", "invalid batch style item")
            sig_id = entry.get("signal_id")
            action = entry.get("action")
            view_token = entry.get("view_token")
            if (type(sig_id) is not str or not sig_id.strip() or len(sig_id) > 512
                    or action not in valid_actions
                    or type(view_token) is not str or not view_token or sig_id in seen_ids):
                raise TaskError("expression_command_invalid", "invalid batch style item")
            seen_ids.add(sig_id)
            normalized.append((sig_id, action, view_token))

        from .prereview import PrereviewAuditLog
        audit_log = PrereviewAuditLog(self.runtime)
        at = self.management.ledger.now()
        decided_at_str = stamp(at)
        allowed_map = {
            "pending": {"adopt", "reject"},
            "adopted": {"retire"},
            "retired": {"restore"},
            "rejected": {"reconsider"},
        }
        results = []
        counts_delta = {}
        changed_any = False
        all_ids = [sid for sid, _, _ in normalized]
        # Phase 1: pre-verify evidence, usability, and rule_details under read_snapshot so BEGIN IMMEDIATE stays short.
        prechecked_basis: dict[str, tuple[str, str, str | None]] = {}
        prechecked_usable: dict[str, bool] = {}
        with self.runtime.read_snapshot():
            snap_owner, _ = self._authorize(operator, context, at)
            snap_owner_key = digest(snap_owner)
            snap_keys = self._family(context)
            snap_key_set = frozenset(snap_keys)
            details_map = rule_details.read_many(self.runtime, all_ids)
            snap_rows = []
            if snap_keys and all_ids:
                s_ph = ",".join("?" for _ in snap_keys)
                i_ph = ",".join("?" for _ in all_ids)
                snap_rows = self.runtime.read_all(
                    f"""SELECT * FROM expression_style_signals
                    WHERE owner_key = ? AND scope_key IN ({s_ph}) AND signal_id IN ({i_ph})""",
                    (snap_owner_key, *snap_keys, *all_ids),
                )
            snap_runs = self._page_runs(snap_rows, snap_owner_key) if snap_rows else {}
            for s_row in snap_rows:
                s_run = snap_runs.get((s_row["run_id"], s_row["scope_key"]))
                if s_run is None:
                    prechecked_usable[s_row["signal_id"]] = False
                else:
                    prechecked_usable[s_row["signal_id"]] = row_usable(
                        context,
                        {**dict(s_row), "sample_json": s_run["sample_json"]},
                        samples=self.samples,
                        at=at,
                        family_keys=snap_key_set,
                    )
            for signal_id, action, _ in normalized:
                if action not in ("adopt", "restore", "reconsider", "pin") or signal_id in prechecked_basis:
                    continue
                try:
                    snap_row = self._row(signal_id, snap_owner, context, keys=snap_keys)
                except TaskError:
                    continue
                try:
                    self._basis(snap_row, snap_owner, context, at)
                    basis_err = None
                except TaskError as err:
                    basis_err = err.code
                prechecked_basis[signal_id] = (
                    str(snap_row["run_id"]),
                    str(snap_row["evidence_json"]),
                    basis_err,
                )

        def _verify_basis_cached(row_obj, owner_obj):
            cached = prechecked_basis.get(row_obj["signal_id"])
            if (
                cached is not None
                and cached[0] == str(row_obj["run_id"])
                and cached[1] == str(row_obj["evidence_json"])
            ):
                if cached[2] is not None:
                    raise TaskError(cached[2], "evidence unavailable")
                return
            self._basis(row_obj, owner_obj, context, at)

        active_states = frozenset({"pending", "adopted"})
        pending_audits_by_scope: dict[str, list[dict]] = {}
        with self.runtime.transaction() as connection:
            owner, policy_revision = self._authorize(operator, context, at)
            owner_key = digest(owner)
            keys = self._family(context)
            limit_cap = read_settings(self.runtime, context).active_signal_limit
            active_count = None
            rows_by_id = {}
            if keys and all_ids:
                scope_ph = ",".join("?" for _ in keys)
                id_ph = ",".join("?" for _ in all_ids)
                for fetched in connection.execute(
                    f"""SELECT * FROM expression_style_signals
                    WHERE owner_key = ? AND scope_key IN ({scope_ph}) AND signal_id IN ({id_ph})
                    ORDER BY created_at DESC, signal_id DESC""",
                    (owner_key, *keys, *all_ids),
                ).fetchall():
                    rows_by_id.setdefault(fetched["signal_id"], fetched)
            pins_map = style_eviction.pin_records(self.runtime, all_ids, connection=connection)
            for idx, (signal_id, action, view_token) in enumerate(normalized):
                row = rows_by_id.get(signal_id)
                if row is None:
                    results.append({"signal_id": signal_id, "ok": False, "code": "expression_signal_unavailable"})
                    continue
                row_kind = _row_kind(row, details_map.get(signal_id))
                item_op_key = f"{operation_key}:{idx}"
                decision_key = digest([operator.subject, context.key, item_op_key, signal_id, action])
                if action in ("pin", "unpin"):
                    if row["state"] != "adopted":
                        results.append({"signal_id": signal_id, "ok": False, "code": "expression_command_invalid"})
                        continue
                    desired_pin = action == "pin"
                    existing_pin = pins_map.get(signal_id)
                    if (existing_pin is not None
                            and existing_pin.get("operation_key") == decision_key
                            and existing_pin.get("pinned") is desired_pin):
                        results.append({
                            "signal_id": signal_id, "ok": True, "state": "adopted", "previous_state": "adopted",
                            "dimension": row["dimension"], "kind": row_kind, "pinned": desired_pin, "replayed": True,
                            "view_token": self._token(operator, context, row, policy_revision, pins=pins_map),
                        })
                        continue
                    if view_token != self._token(operator, context, row, policy_revision, pins=pins_map):
                        results.append({"signal_id": signal_id, "ok": False, "code": "expression_view_stale"})
                        continue
                    if desired_pin:
                        try:
                            _verify_basis_cached(row, owner)
                        except TaskError as err:
                            results.append({"signal_id": signal_id, "ok": False, "code": err.code})
                            continue
                    pin_doc = style_eviction.set_pin(
                        self.runtime, signal_id, pinned=desired_pin, at=at,
                        actor=operator.subject.subject_id, operation_key=decision_key, connection=connection,
                    )
                    pins_map[signal_id] = pin_doc
                    changed_any = True
                    results.append({
                        "signal_id": signal_id, "ok": True, "state": "adopted", "previous_state": "adopted",
                        "dimension": row["dimension"], "kind": row_kind, "pinned": desired_pin, "replayed": False,
                        "view_token": self._token(operator, context, row, policy_revision, pins=pins_map),
                    })
                    continue
                target_state = self._target(action)
                if row["decision_key"] == decision_key and row["state"] == target_state:
                    results.append({
                        "signal_id": signal_id, "ok": True, "state": row["state"], "previous_state": row["state"],
                        "dimension": row["dimension"], "kind": row_kind, "replayed": True,
                        "view_token": self._token(operator, context, row, policy_revision, pins=pins_map),
                    })
                    continue
                if view_token != self._token(operator, context, row, policy_revision, pins=pins_map):
                    results.append({"signal_id": signal_id, "ok": False, "code": "expression_view_stale"})
                    continue
                if action not in allowed_map.get(row["state"], set()):
                    code = "expression_decided" if row["state"] == "rejected" else "expression_command_invalid"
                    results.append({"signal_id": signal_id, "ok": False, "code": code})
                    continue
                if action in ("adopt", "restore", "reconsider"):
                    try:
                        _verify_basis_cached(row, owner)
                    except TaskError as err:
                        results.append({"signal_id": signal_id, "ok": False, "code": err.code})
                        continue
                previous_state = row["state"]
                was_active = previous_state in active_states
                will_active = target_state in active_states
                if not was_active and will_active:
                    if active_count is None:
                        active_count = active_rule_count(
                            self.runtime, context, owner_key, keys,
                            samples=self.samples, at=at, connection=connection,
                        )
                    if active_count >= limit_cap:
                        results.append({"signal_id": signal_id, "ok": False, "code": "expression_capacity_reached"})
                        continue
                changed = connection.execute("""UPDATE expression_style_signals
                    SET state = ?, decided_at = ?, decided_by = ?, decision_key = ?
                    WHERE signal_id = ? AND owner_key = ? AND scope_key = ? AND state = ?""",
                    (target_state, decided_at_str, operator.subject.subject_id, decision_key,
                     signal_id, owner_key, row["scope_key"], previous_state))
                if changed.rowcount != 1:
                    results.append({"signal_id": signal_id, "ok": False, "code": "expression_decided"})
                    continue
                if action == "retire":
                    style_eviction.clear_pin(self.runtime, signal_id, connection=connection)
                    pins_map.pop(signal_id, None)
                elif action == "restore":
                    style_eviction.clear_retire_reason(self.runtime, signal_id, connection=connection)
                if active_count is not None:
                    if not was_active and will_active:
                        active_count += 1
                    elif was_active and not will_active:
                        # A retired/rejected rule may have been rotated/uninjectable and never counted
                        # in active_rule_count; invalidate cache so any later revival reads true count.
                        active_count = None
                if previous_state != target_state:
                    row_was_usable = prechecked_usable.get(signal_id, True)
                    if previous_state not in active_states or row_was_usable:
                        counts_delta[previous_state] = counts_delta.get(previous_state, 0) - 1
                    if target_state not in active_states or row_was_usable:
                        counts_delta[target_state] = counts_delta.get(target_state, 0) + 1
                pending_audits_by_scope.setdefault(row["scope_key"], []).append({
                    "signal_id": signal_id,
                    "previous_state": previous_state,
                    "next_state": target_state,
                    "tier": "batch",
                    "actor": operator.subject.subject_id,
                    "reason": f"batch_{action}",
                    "summary": row["proposal"],
                })
                updated_row = {
                    **dict(row),
                    "state": target_state,
                    "decided_at": decided_at_str,
                    "decided_by": operator.subject.subject_id,
                    "decision_key": decision_key,
                }
                changed_any = True
                results.append({
                    "signal_id": signal_id, "ok": True, "state": target_state,
                    "previous_state": previous_state, "dimension": row["dimension"], "kind": row_kind,
                    "replayed": False, "view_token": self._token(operator, context, updated_row, policy_revision, pins=pins_map),
                })
            if pending_audits_by_scope:
                audit_log.record_many(owner_key, pending_audits_by_scope, at=at, connection=connection)
        if changed_any:
            self.app.notify()
        succeeded = sum(1 for item in results if item.get("ok"))
        return {
            "results": results,
            "succeeded": succeeded,
            "failed": len(results) - succeeded,
            "counts_delta": counts_delta,
        }

    @outcome
    def list_prereview_audit(self, *, operator, context, days=7):
        """List recent 7-day auto-adopt / auto-filter / batch expression review audit records."""
        if type(days) is not int or not 1 <= days <= 7:
            raise TaskError("expression_query_invalid", "audit window must be 1 to 7 days")
        from .prereview import PrereviewAuditLog
        at = self.management.ledger.now()
        with self.runtime.read_snapshot():
            owner, _ = self._authorize(operator, context, at)
            owner_key = digest(owner)
            keys = self._family(context)
            entries = PrereviewAuditLog(self.runtime).list_recent(owner_key, keys, at=at, days=days)
        return {"entries": entries, "days": days, "rollbackable_count": sum(
            1 for item in entries
            if not item.get("rolled_back")
            and item.get("previous_state") in ("pending", "adopted", "retired", "rejected")
            and item.get("previous_state") != item.get("next_state")
        )}

    @outcome
    def rollback_prereview_audit(self, *, operator, context, audit_ids=None, operation_key=""):
        """One-click rollback of auto-adopted or batch-decided rules within the 7-day audit window."""
        self.management._validate_operation_key(operation_key)
        if audit_ids is not None:
            if (not isinstance(audit_ids, list) or not audit_ids or len(audit_ids) > 200
                    or any(type(aid) is not str or not aid.strip() or len(aid) > 128 for aid in audit_ids)):
                raise TaskError("expression_command_invalid", "invalid audit_ids selection")
        from .prereview import PrereviewAuditLog
        audit_log = PrereviewAuditLog(self.runtime)
        at = self.management.ledger.now()
        rolled_at = stamp(at)
        valid_states = {"pending", "adopted", "retired", "rejected"}
        op_receipt_key = "expression.prereview_rollback.op.v1:" + digest([
            operator.subject,
            context.key,
            operation_key,
            sorted(set(audit_ids)) if audit_ids is not None else "all",
        ])
        restored = []
        skipped = []
        # Phase 1: pre-verify evidence outside BEGIN IMMEDIATE write lock under read_snapshot.
        rb_prechecked: dict[tuple[str, str], tuple[str, str, bool]] = {}
        with self.runtime.read_snapshot():
            snap_owner, _ = self._authorize(operator, context, at)
            snap_owner_key = digest(snap_owner)
            snap_keys = self._family(context)
            snap_recent = audit_log.list_recent(snap_owner_key, snap_keys, at=at, days=7)
            snap_selected = set(audit_ids) if audit_ids is not None else {
                item["audit_id"] for item in snap_recent if not item.get("rolled_back")
            }
            for item in snap_recent:
                if item.get("audit_id") not in snap_selected or item.get("rolled_back"):
                    continue
                prev_s = item.get("previous_state")
                next_s = item.get("next_state")
                if not (prev_s == "adopted" or (prev_s == "pending" and next_s != "adopted")):
                    continue
                sig_k = (str(item.get("signal_id") or ""), str(item.get("scope_key") or ""))
                if sig_k in rb_prechecked:
                    continue
                snap_row = self.runtime.read_one(
                    """SELECT * FROM expression_style_signals
                    WHERE signal_id = ? AND owner_key = ? AND scope_key = ?""",
                    (sig_k[0], snap_owner_key, sig_k[1]),
                )
                if snap_row is None:
                    continue
                try:
                    self._basis(snap_row, snap_owner, context, at)
                    ok_basis = True
                except TaskError:
                    ok_basis = False
                rb_prechecked[sig_k] = (
                    str(snap_row["run_id"]),
                    str(snap_row["evidence_json"]),
                    ok_basis,
                )

        active_states = frozenset({"pending", "adopted"})
        with self.runtime.transaction() as connection:
            owner, _ = self._authorize(operator, context, at)
            existing_receipt = connection.execute(
                "SELECT value FROM runtime_metadata WHERE key = ?",
                (op_receipt_key,),
            ).fetchone()
            if existing_receipt is not None:
                try:
                    loaded = json.loads(existing_receipt["value"])
                    if isinstance(loaded, dict) and "restored" in loaded and "skipped" in loaded:
                        return {**loaded, "replayed": True}
                except (TypeError, ValueError):
                    pass
            owner_key = digest(owner)
            keys = self._family(context)
            limit_cap = read_settings(self.runtime, context).active_signal_limit
            active_count = None
            recent = audit_log.list_recent(owner_key, keys, at=at, days=7, connection=connection)
            selected_ids = set(audit_ids) if audit_ids is not None else {
                item["audit_id"] for item in recent if not item.get("rolled_back")
            }
            seen_ids = set()
            rolled_ids = set()
            for item in recent:
                aid = item.get("audit_id")
                if aid not in selected_ids:
                    continue
                seen_ids.add(aid)
                if item.get("rolled_back"):
                    skipped.append({"audit_id": aid, "reason": "already_rolled_back"})
                    continue
                prev_state = item.get("previous_state")
                next_state = item.get("next_state")
                sig_id = item.get("signal_id")
                scope_key = item.get("scope_key")
                if prev_state not in valid_states or prev_state == next_state:
                    skipped.append({"audit_id": aid, "reason": "non_restorable"})
                    continue
                row = connection.execute(
                    """SELECT * FROM expression_style_signals
                    WHERE signal_id = ? AND owner_key = ? AND scope_key = ?""",
                    (sig_id, owner_key, scope_key),
                ).fetchone()
                if row is None or row["state"] != next_state:
                    skipped.append({"audit_id": aid, "reason": "state_diverged"})
                    continue
                # Only require re-verifying original evidence on promotion/revival paths;
                # downgrading an active rule (adopted -> pending) must always remain available.
                if prev_state == "adopted" or (prev_state == "pending" and next_state != "adopted"):
                    cached_b = rb_prechecked.get((str(sig_id), str(scope_key)))
                    if (
                        cached_b is not None
                        and cached_b[0] == str(row["run_id"])
                        and cached_b[1] == str(row["evidence_json"])
                    ):
                        if not cached_b[2]:
                            skipped.append({"audit_id": aid, "reason": "evidence_unavailable"})
                            continue
                    else:
                        try:
                            self._basis(row, owner, context, at)
                        except TaskError:
                            skipped.append({"audit_id": aid, "reason": "evidence_unavailable"})
                            continue
                was_active = next_state in active_states
                will_active = prev_state in active_states
                if not was_active and will_active:
                    if active_count is None:
                        active_count = active_rule_count(
                            self.runtime, context, owner_key, keys,
                            samples=self.samples, at=at, connection=connection,
                        )
                    if active_count >= limit_cap:
                        skipped.append({"audit_id": aid, "reason": "expression_capacity_reached"})
                        continue
                decision_key = digest([operator.subject, context.key, operation_key, aid, "rollback"])
                changed = connection.execute(
                    """UPDATE expression_style_signals
                    SET state = ?, decided_at = ?, decided_by = ?, decision_key = ?
                    WHERE signal_id = ? AND owner_key = ? AND scope_key = ? AND state = ?""",
                    (
                        prev_state,
                        rolled_at if prev_state != "pending" else None,
                        f"rollback:{operator.subject.subject_id}" if prev_state != "pending" else None,
                        decision_key if prev_state != "pending" else None,
                        sig_id,
                        owner_key,
                        scope_key,
                        next_state,
                    ),
                )
                if changed.rowcount == 1:
                    if next_state == "adopted" and prev_state != "adopted":
                        style_eviction.clear_pin(self.runtime, sig_id, connection=connection)
                    elif prev_state == "adopted":
                        style_eviction.clear_retire_reason(self.runtime, sig_id, connection=connection)
                    if active_count is not None:
                        if not was_active and will_active:
                            active_count += 1
                        elif was_active and not will_active:
                            # Leaving active state may involve a rotated/uninjectable rule;
                            # re-query exact active_rule_count before any subsequent revival.
                            active_count = None
                    rolled_ids.add(aid)
                    restored.append({"audit_id": aid, "signal_id": sig_id, "restored_state": prev_state})
                else:
                    skipped.append({"audit_id": aid, "reason": "state_diverged"})
            if audit_ids is not None:
                for aid in audit_ids:
                    if aid not in seen_ids:
                        skipped.append({"audit_id": aid, "reason": "not_found_or_expired"})
            if rolled_ids:
                audit_log.mark_rolled_back(
                    owner_key, keys, rolled_ids, at=at, actor=operator.subject.subject_id, connection=connection,
                )
            receipt = {"restored": restored, "restored_count": len(restored), "skipped": skipped}
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (op_receipt_key, encode(receipt)),
            )
            connection.execute(
                """DELETE FROM runtime_metadata
                WHERE key LIKE 'expression.prereview_rollback.op.v1:%'
                  AND rowid NOT IN (
                      SELECT rowid FROM runtime_metadata
                      WHERE key LIKE 'expression.prereview_rollback.op.v1:%'
                      ORDER BY rowid DESC
                      LIMIT 100
                  )"""
            )
        if restored:
            self.app.notify()
        return {**receipt, "replayed": False}

    def _share_preview(self, *, operator, context, owner, policy_revision, pack, at):
        owner_key = digest(owner)
        # Capacity and duplicates follow the same scope family as the review
        # page and reply injection: a share-pack rule imported in an earlier
        # window of this group is still injectable here.
        keys = self._family(context)
        placeholders = ",".join("?" * len(keys))
        # The budget is the family's *injectable* rows, exactly as the review
        # page, the restore gate and the learning budget count them: a rule this
        # window cannot inject holds no slot.
        active_count = active_rule_count(self.runtime, context, owner_key, keys,
                                         samples=self.samples, at=at)
        limit = read_settings(self.runtime, context).active_signal_limit
        rows = [row for row in self.runtime.read_all(f"""SELECT s.signal_id, s.dimension,
                s.observation, s.proposal, s.applicability_json, s.state,
                s.scope_key, s.evidence_json, r.sample_json
            FROM expression_style_signals s JOIN expression_style_runs r ON r.run_id = s.run_id
            WHERE s.owner_key = ? AND s.scope_key IN ({placeholders})
              AND s.state IN ('pending', 'adopted')""", (owner_key, *keys))
            if row_usable(context, row, samples=self.samples, at=at, family_keys=keys)]
        existing, known_forms = set(), set()
        for row in rows:
            applicability = normalize_applicability(json.loads(row["applicability_json"]))
            form = rule_details.form_for(self.runtime, row)
            existing.add(candidate_signature(row["dimension"], row["observation"],
                                             row["proposal"], applicability, form))
            identity = (form_identity(form) if form is not None else
                        _exported_form_identity(row["dimension"], row["observation"], row["proposal"]))
            if identity is not None:
                known_forms.add(identity)
        # The same situation and pattern is the same rule here just as it is in
        # learning, so a reworded observation cannot import a second live copy.
        # Rejected and retired rules stay dormant: importing a pack again is the
        # operator's explicit recovery path once the original evidence is gone.
        rejected = list(pack["rejected"])
        in_pack_duplicates = sum(item["reason"] == "duplicate_in_pack" for item in rejected)
        candidates, duplicate_count, blocked_count = [], in_pack_duplicates, 0
        remaining = max(0, limit - active_count)
        for signal in pack["signals"]:
            signature = candidate_signature(signal["dimension"], signal["observation"], signal["proposal"],
                                            signal["applicability"], signal.get("expression"))
            identity = form_identity(signal.get("expression"))
            if (identity is not None and identity in known_forms) or signature in existing:
                duplicate_count += 1
                continue
            existing.add(signature)
            if identity is not None:
                known_forms.add(identity)
            if len(candidates) < remaining:
                candidates.append(signal)
            else:
                blocked_count += 1
        invalid_count = len(rejected) - in_pack_duplicates
        token = digest(["expression-share-preview.v1", operator.subject, operator.binding_id,
            operator.binding_revision, context.key, owner, policy_revision, pack, active_count,
            limit, candidates, duplicate_count, blocked_count])
        return {"title": pack["title"], "group_count": pack["group_count"],
            "rule_count": len(pack["signals"]) + in_pack_duplicates + invalid_count,
            "importable_group_count": len(candidates), "importable_rule_count": len(candidates),
            "duplicate_rule_count": duplicate_count, "capacity_blocked_count": blocked_count,
            "rejected_count": invalid_count, "rejected": rejected[:20], "candidates": candidates,
            "capacity": {"active": active_count, "limit": limit}, "preview_token": token}

    @outcome
    def export_pack(self, *, operator, context, signal_ids=None):
        if signal_ids is not None and (type(signal_ids) is not list or not signal_ids
                or len(signal_ids) > MAX_IMPORT_SIGNALS
                or any(type(value) is not str or not value.strip() or len(value) > 512 for value in signal_ids)
                or len(set(signal_ids)) != len(signal_ids)):
            raise TaskError("expression_export_invalid", "select up to 200 unique adopted rules")
        at = self.management.ledger.now()
        with self.runtime.read_snapshot():
            owner, _ = self._authorize(operator, context, at)
            # Export what the review page shows: the adopted rules of this
            # conversation's family, so a group rule learned in an earlier
            # window can still be shared.
            keys = self._family(context)
            placeholders = ",".join("?" * len(keys))
            rows = self.runtime.read_all(f"""SELECT * FROM expression_style_signals
                WHERE owner_key = ? AND scope_key IN ({placeholders})
                  AND state = 'adopted' ORDER BY signal_id""", (digest(owner), *keys))
            if signal_ids is not None:
                selected = set(signal_ids)
                rows = [row for row in rows if row["signal_id"] in selected]
            if signal_ids is not None and len(rows) != len(signal_ids):
                raise TaskError("expression_signal_unavailable", "some selected rules are not adopted in this role")
            if len(rows) > MAX_IMPORT_SIGNALS:
                raise TaskError("expression_export_limit", "select no more than 200 adopted rules to export")
            signals, excluded = [], 0
            for row in rows:
                try:
                    _, window, _ = self._run(row, owner, context)
                    self._window(window, at)
                    if window.get("source_kind") != SHARE_PACK_SOURCE:
                        self._basis(row, owner, context, at)
                except TaskError:
                    excluded += 1
                    continue
                signals.append({"dimension": row["dimension"], "observation": row["observation"],
                                "proposal": row["proposal"],
                                "expression": rule_details.form_for(self.runtime, row),
                                "applicability": normalize_applicability(json.loads(row["applicability_json"])),
                                "confidence": row["confidence"]})
        if not signals:
            raise TaskError("expression_export_empty", "there are no adopted rules with usable sources to export")
        package = build_pack(signals, title="陪伴表达分享", exported_at=stamp(at))
        return {"package": package, "rule_count": len(signals), "excluded_count": excluded}

    @outcome
    def preview_import(self, *, operator, context, raw_pack):
        try:
            pack = normalize_pack(raw_pack)
        except (TypeError, ValueError, OverflowError) as error:
            raise TaskError("expression_pack_invalid", "the expression share pack is invalid or unsupported") from error
        at = self.management.ledger.now()
        with self.runtime.read_snapshot():
            owner, policy_revision = self._authorize(operator, context, at)
            return self._share_preview(operator=operator, context=context, owner=owner,
                                       policy_revision=policy_revision, pack=pack, at=at)

    @outcome
    def import_pack(self, *, operator, context, raw_pack, preview_token, operation_key):
        self.management._validate_operation_key(operation_key)
        try:
            pack = normalize_pack(raw_pack)
        except (TypeError, ValueError, OverflowError) as error:
            raise TaskError("expression_pack_invalid", "the expression share pack is invalid or unsupported") from error
        at = self.management.ledger.now()
        material_hash = digest(["expression-share-pack.v1", pack])
        run_id = "expression-share-import:" + digest([operator.subject, context.key, operation_key])
        inserted = 0
        with self.runtime.transaction() as connection:
            owner, policy_revision = self._authorize(operator, context, at)
            existing_run = connection.execute("""SELECT material_hash FROM expression_style_runs
                WHERE run_id = ? AND owner_key = ? AND scope_key = ?""",
                (run_id, digest(owner), digest(context.scope))).fetchone()
            if existing_run is not None:
                if existing_run["material_hash"] != material_hash:
                    raise TaskError("expression_operation_conflict", "the import operation key was used for another pack")
                count = connection.execute("SELECT COUNT(*) AS count FROM expression_style_signals WHERE run_id = ?",
                                          (run_id,)).fetchone()["count"]
                # Report the same family and injectable capacity as the preview
                # and the review page, not this window's raw row count.
                keys = self._family(context)
                active = active_rule_count(self.runtime, context, digest(owner), keys,
                                           samples=self.samples, at=at, connection=connection)
                return {"imported_count": int(count), "state": "pending_review", "replayed": True,
                        "capacity": {"active": int(active),
                            "limit": read_settings(self.runtime, context).active_signal_limit}}
            if type(preview_token) is not str or len(preview_token) != 64:
                raise TaskError("expression_import_stale", "preview this share pack again before importing")
            preview = self._share_preview(operator=operator, context=context, owner=owner,
                                          policy_revision=policy_revision, pack=pack, at=at)
            if preview["preview_token"] != preview_token:
                raise TaskError("expression_import_stale", "the target or import preview changed; preview again")
            candidates = preview["candidates"]
            if not candidates:
                return {"imported_count": 0, "state": "pending_review", "replayed": False,
                        "capacity": preview["capacity"]}
            window = {"opened_at": stamp(at), "closed_at": stamp(at), "handles": [],
                      "characters": 0, "source_kind": SHARE_PACK_SOURCE}
            connection.execute("""INSERT INTO expression_style_runs
                (run_id, owner_key, scope_key, sample_json, material_hash, summary, state, created_at, decided_at)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, NULL)""",
                (run_id, digest(owner), digest(context.scope), encode(window), material_hash,
                 pack["title"], stamp(at)))
            for ordinal, signal in enumerate(candidates):
                signal_id = "expression-share-signal:" + digest([run_id, ordinal])
                connection.execute("""INSERT INTO expression_style_signals
                    (signal_id, run_id, owner_key, scope_key, dimension, observation, proposal, applicability_json,
                     confidence, evidence_json, state, created_at, decided_at, decided_by, decision_key, ordinal)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, NULL, NULL, NULL, ?)""",
                    (signal_id, run_id, digest(owner), digest(context.scope), signal["dimension"],
                     signal["observation"], signal["proposal"], encode(signal["applicability"]),
                     signal["confidence"], encode([]),
                     stamp(at), ordinal))
                inserted += 1
                if signal.get("expression") is not None:
                    rule_details.write(self.runtime, signal_id, signal["expression"], at=at,
                                       actor=operator.subject.subject_id, operation_key=operation_key)
        self.app.notify()
        return {"imported_count": inserted, "state": "pending_review", "replayed": False,
                "capacity": {"active": preview["capacity"]["active"] + inserted,
                             "limit": preview["capacity"]["limit"]}}

    @staticmethod
    def _target(action):
        return {"adopt": "adopted", "reject": "rejected", "retire": "retired",
                "restore": "adopted", "reconsider": "pending"}[action]
