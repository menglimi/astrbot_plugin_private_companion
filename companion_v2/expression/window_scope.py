"""Which stored expression rules one conversation window can actually inject.

A rule that can never be injected in the current window must not consume that
window's active-rule budget, block a restore, or hide a learnable rule from the
learning gate. The review page, the review commands and expression learning all
ask this module, so the capacity they report and the rules reply injection can
really use are one set.

The predicate mirrors every precondition ``conversation.style_context`` checks
before it offers a stored rule to the per-turn rotation: the stored window must
still be the window this turn belongs to, the captured source must still resolve
for this conversation and role, and the approval that admitted the samples must
not have been revoked. The final per-message re-read (``style_context._material``)
stays where it is: it re-reads conversation text, so a budget count must not
depend on it, and it only ever drops a rule the turn is already projecting.

A self-contained rule (``shared_pack``/``legacy_expression``) carries its own
text, so it follows its scope family through AstrBot's conversation rotations.
A dialogue rule (``conversation_input``/``confirmed_reply``) likewise follows
its stable owner across ``/new`` rotations: a group owns its dialogue rules
under ``same_stable_group_scope()`` (installation, platform, bot, account,
group, session and role), while a private participant's windows share one
family and re-authorize the source by participant and role.
"""

from __future__ import annotations

from contextlib import nullcontext
import json

from companion_v2.conversation.scope_family import same_stable_group_scope, scope_family_keys
from companion_v2.execution.models import digest
from companion_v2.foundation.refs import ScopeKind

from .style_evidence import evidence_snapshot


NAMED_SOURCES = ("shared_pack", "legacy_expression")

# Why a listed rule is outside the set reply injection can use. They stay
# separate because they mean different things to the operator: the window moved
# on, the evidence itself cannot be re-read, or the samples it cites were
# withdrawn after they had been approved.
WINDOW_ROTATED = "expression_rule_window_rotated"
SAMPLE_CHANGED = "expression_sample_changed"
REVIEW_REVOKED = "expression_rule_review_revoked"


def source_kind(window):
    """The source kind stored in one run window, or ``None`` when unreadable."""
    if type(window) is not dict:
        return None
    value = window.get("source_kind", "confirmed_reply")
    return value if type(value) is str else None


def handles_allowed(samples, context, handles, *, source=None):
    """Verify sample approvals across both the current and originating window.

    When a group rotates ``conversation_id`` via ``/new``, a sample approval
    withdrawn before the rotation lives under the originating window's scope.
    Checking both preserves revocation semantics across rotations.
    """
    if not samples.reviews.allows_handles(context, handles):
        return False
    if source is not None and source.scope != context.scope:
        return bool(samples.reviews.allows_handles(source, handles))
    return True


def window_rotated(context, scope_key, source_kind, *, family_keys=None, source_scope=None):
    """Whether the rule is bound to a conversation window outside this owner's scope family.

    A group owns its expression rules across AstrBot's ``/new`` conversation
    rotations, anchored to ``same_stable_group_scope()`` (installation,
    platform, bot, account, group, session and role; ignoring ephemeral
    ``conversation_id``). Only a group rule whose scope falls outside the
    stable group scope / family is considered rotated.
    """
    if source_kind is None or scope_key == digest(context.scope):
        return False
    if context.scope.kind is not ScopeKind.GROUP or source_kind in NAMED_SOURCES:
        return False
    if source_scope is not None:
        return not same_stable_group_scope(source_scope, context.scope)
    if family_keys is not None:
        return scope_key not in family_keys
    return True


def _resolve_family_keys(context, *, family_keys=None, samples=None, _cache=None):
    if family_keys is not None:
        return family_keys
    if _cache is not None and "family_keys" in _cache:
        return _cache["family_keys"]
    runtime = getattr(samples, "runtime", None) if samples is not None else None
    if runtime is None:
        return None
    try:
        resolved = frozenset(scope_family_keys(runtime, context))
    except Exception:
        return None
    if _cache is not None:
        _cache["family_keys"] = resolved
    return resolved


def rule_reason(context, scope_key, window, handles, *, samples=None, at=None,
                family_keys=None, _cache=None):
    """Why reply injection would skip this stored rule here, or ``None``.

    ``samples`` is the source catalogue: it resolves the window the samples were
    captured in, re-authorizes a private source, and reads the sample approvals.
    Without it only the window itself can be judged, which is what the cheap
    candidate scans need.
    """
    kind = source_kind(window)
    if kind is None:
        return SAMPLE_CHANGED
    effective_family = None
    if (context.scope.kind is ScopeKind.GROUP and kind not in NAMED_SOURCES
            and scope_key != digest(context.scope)):
        effective_family = _resolve_family_keys(
            context, family_keys=family_keys, samples=samples, _cache=_cache)
    if window_rotated(context, scope_key, kind, family_keys=effective_family):
        return WINDOW_ROTATED
    if kind in NAMED_SOURCES or samples is None:
        # A self-contained rule carries its own text and re-reads nothing.
        return None
    if type(handles) is not list or any(type(value) is not str for value in handles):
        return SAMPLE_CHANGED
    context_cache = _cache["evidence"] if _cache is not None else None
    window_ctx_key = window.get("context_key")
    cache_key = (
        (context.scope.kind, window_ctx_key)
        if context_cache is not None and window_ctx_key is not None
        else None
    )

    def resolve_source():
        if cache_key is not None and cache_key in context_cache:
            return context_cache[cache_key]
        try:
            resolved = samples.evidence_context(window, context)
        except Exception:
            if cache_key is not None:
                context_cache[cache_key] = None
            return None
        if cache_key is not None:
            context_cache[cache_key] = resolved
        return resolved

    snapshot = evidence_snapshot(window, handles)
    if snapshot is not None:
        # A saved evidence excerpt keeps the reviewed rule usable after the
        # conversation input itself was cleaned; it is bounded review material,
        # not a new conversation source. The approval gate still applies.
        if kind == "conversation_input":
            try:
                source = resolve_source() if window_ctx_key is not None else None
                if not handles_allowed(samples, context, handles, source=source):
                    return REVIEW_REVOKED
            except Exception:
                return SAMPLE_CHANGED
        return None
    source = resolve_source()
    if source is None:
        # The window the samples were captured in no longer resolves for this
        # conversation, so the rule cannot be re-read from it.
        return SAMPLE_CHANGED
    if at is not None and context.scope.kind is ScopeKind.PRIVATE:
        avail_cache = _cache["private_available"] if _cache is not None else None
        source_key = getattr(source, "key", None)
        if avail_cache is not None and source_key is not None and source_key in avail_cache:
            available = avail_cache[source_key]
        else:
            try:
                available = bool(samples.private_source_available(source, context, at))
            except Exception:
                available = False
            if avail_cache is not None and source_key is not None:
                avail_cache[source_key] = available
        if not available:
            return SAMPLE_CHANGED
    if kind == "conversation_input":
        # ``handles_allowed`` is the approval gate injection applies last: a
        # rejected or withdrawn sample ends the rule's influence even though the
        # rule row itself is intact.
        try:
            if not handles_allowed(samples, context, handles, source=source):
                return REVIEW_REVOKED
        except Exception:
            return SAMPLE_CHANGED
    return None


def row_usable(context, row, *, samples=None, at=None, family_keys=None):
    """The same judgement for a joined ``expression_style_runs``/signals row."""
    try:
        window = json.loads(row["sample_json"])
        handles = json.loads(row["evidence_json"])
    except (TypeError, ValueError):
        return False
    return rule_reason(context, row["scope_key"], window, handles,
                       samples=samples, at=at, family_keys=family_keys) is None


def rule_scope_counts(runtime, context, owner_key, family_keys, *, samples=None,
                      at=None, connection=None):
    """Return injectable pending/adopted counts by state and rotated row count.

    ``rotated`` is the number of stored rows that are intact but belong to an
    earlier window outside the current stable scope family. It is deliberately
    separate from rows whose evidence cannot be re-read or whose samples were
    withdrawn: the page may say how many rules are window-bound without calling
    them broken.
    """
    keys = tuple(family_keys)
    if not keys:
        return {}, 0
    key_set = frozenset(keys)
    placeholders = ",".join("?" for _ in keys)
    statement = f"""SELECT s.state, s.scope_key, s.evidence_json, r.sample_json
        FROM expression_style_signals s JOIN expression_style_runs r ON r.run_id = s.run_id
        WHERE s.owner_key = ? AND s.scope_key IN ({placeholders})
          AND s.state IN ('pending', 'adopted')"""
    parameters = (owner_key, *keys)
    snapshot = (
        runtime.read_snapshot()
        if connection is None and callable(getattr(runtime, "read_snapshot", None))
        else nullcontext()
    )
    with snapshot:
        rows = (connection.execute(statement, parameters).fetchall()
                if connection is not None else runtime.read_all(statement, parameters))
        counts, rotated = {}, 0
        cache = {"evidence": {}, "private_available": {}, "family_keys": key_set}
        for row in rows:
            try:
                window = json.loads(row["sample_json"])
                handles = json.loads(row["evidence_json"])
            except (TypeError, ValueError):
                continue
            kind = source_kind(window)
            if kind is None:
                continue
            if rule_reason(context, row["scope_key"], window, handles,
                           samples=samples, at=at, family_keys=key_set, _cache=cache) is None:
                counts[row["state"]] = counts.get(row["state"], 0) + 1
            elif window_rotated(context, row["scope_key"], kind, family_keys=key_set):
                rotated += 1
        return counts, rotated


def usable_rule_counts(runtime, context, owner_key, family_keys, *, samples=None,
                       at=None, connection=None):
    """Pending and adopted rules this window can inject, by state."""
    return rule_scope_counts(runtime, context, owner_key, family_keys, samples=samples,
                             at=at, connection=connection)[0]


def active_rule_count(runtime, context, owner_key, family_keys, *, samples=None,
                      at=None, connection=None):
    """Pending or adopted rules of this family that this window can inject."""
    return sum(usable_rule_counts(runtime, context, owner_key, family_keys, samples=samples,
                                  at=at, connection=connection).values())
