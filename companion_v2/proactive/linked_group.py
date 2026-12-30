"""Group-level proactive coordination and cross-platform anti-disturb for private accounts.

This module separates two orthogonal responsibilities:

1. **Channel routing (``active_group``)** — active when private accounts are linked
   under :class:`PrivateAccountLinks` with ``proactive.mode`` in
   ``("specified", "random", "last_active")``:
   - Elects one deterministic planning leader per linked group so sibling windows
     skip duplicate planning ticks (``linked_group_delegated``).
   - Aggregates daily budgets, unanswered counts, and routing targets across the group.

2. **Cross-platform presence anti-disturb (``suppression_peers``)** — decoupled from
   ``proactive.mode`` and governed by ``proactive.contact.cross_platform_quiet_scope``:
   - ``"linked_only"`` (default, multi-user safe): protects explicitly linked private
     accounts EVEN when ``proactive.mode == "off"``.
   - ``"same_role_private"`` (explicit single-owner opt-in): shares presence quiet
     across concrete private windows bound to the same ``(installation_id, role_id)``.
   - ``"off"``: disables cross-platform suppression when ``proactive.mode == "off"``.

Pure-domain module (zero ``astrbot`` / ``astrbot_host`` imports).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
from typing import Any

from companion_v2.execution.models import TaskContext, TaskError, stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.relationships.account_links import PrivateAccountLinks, member_for, member_key
from companion_v2.storage.runtime import table_exists

from .configuration import CROSS_PLATFORM_QUIET_SCOPES, DEFAULT_CROSS_PLATFORM_QUIET_SCOPE

ACTIVE_ROUTING_MODES = frozenset({"specified", "random", "last_active"})
_MAX_SAME_ROLE_PEERS = 64


@dataclass(frozen=True)
class LinkedGroupDecision:
    """Planning boundary decision for one private context in a linked group."""

    group: dict[str, Any]
    leader_member: dict[str, Any]
    is_leader: bool
    member_contexts: tuple[Any, ...]


@dataclass(frozen=True)
class GroupOpeningDecision:
    """Explicit group-wide opening result that separates active busy from zero-history."""

    opening_at: datetime | None
    blocked_by_sibling: bool = False
    is_busy: bool = False

    def blocks(self, at: datetime) -> bool:
        return bool(
            self.is_busy
            or (self.opening_at is not None and _utc_key(at) < _utc_key(self.opening_at))
        )


@dataclass(frozen=True)
class GroupActivitySnapshot:
    """Unified live presence and recent activity across a peer set."""

    foreground_busy: bool = False
    busy_context_key: str | None = None
    sibling_foreground_busy: bool = False
    external_busy_lease: bool = False
    external_busy_context_key: str | None = None
    latest_activity_at: datetime | None = None
    latest_activity_context_key: str | None = None
    latest_sibling_activity_at: datetime | None = None
    latest_sibling_context_key: str | None = None
    latest_input_at: datetime | None = None
    latest_sibling_input_at: datetime | None = None
    latest_reply_at: datetime | None = None
    latest_sibling_reply_at: datetime | None = None
    per_context_activity: dict[str, datetime] = field(default_factory=dict)
    per_context_input: dict[str, datetime] = field(default_factory=dict)


def _parse_iso(raw: Any) -> datetime | None:
    if isinstance(raw, datetime):
        return raw if raw.tzinfo is not None and raw.utcoffset() is not None else None
    if not isinstance(raw, str) or not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def _utc_key(value: datetime) -> datetime:
    return value.astimezone(timezone.utc)


def _max_dt(candidates: Iterable[datetime | None], *, at: datetime | None = None) -> datetime | None:
    best: datetime | None = None
    at_utc = _utc_key(at) if at is not None else None
    for item in candidates:
        if item is None:
            continue
        item_utc = _utc_key(item)
        if at_utc is not None and item_utc > at_utc:
            continue
        if best is None or item_utc > _utc_key(best):
            best = item
    return best


def private_window_latest_input(runtime: Any, scope: Any) -> datetime | None:
    """Read the newest in-memory private input timestamp before debounce persistence."""
    if runtime is None or scope is None or getattr(scope, "kind", None) is not ScopeKind.PRIVATE:
        return None
    try:
        from companion_v2.conversation import native_turns

        window = native_turns._private_window(scope)
        with native_turns._INFLIGHT_LOCK:
            windows = getattr(runtime, "_private_window_inputs", None)
            if not windows:
                return None
            previous, _ = windows.get(window, (None, None))
        return _parse_iso(previous)
    except Exception:
        return None


def cross_platform_quiet_scope(preferences: Any) -> str:
    """Resolve the effective cross-platform quiet scope with safe default ``linked_only``."""
    values = getattr(preferences, "values", None)
    if not isinstance(values, Mapping):
        return DEFAULT_CROSS_PLATFORM_QUIET_SCOPE
    raw = str(values.get("cross_platform_quiet_scope") or DEFAULT_CROSS_PLATFORM_QUIET_SCOPE).strip().lower()
    return raw if raw in CROSS_PLATFORM_QUIET_SCOPES else DEFAULT_CROSS_PLATFORM_QUIET_SCOPE


def cross_platform_quiet_seconds(preferences: Any, *, base_idle_seconds: int = 0) -> int:
    """Effective cross-platform quiet duration (0 inherits ``base_idle_seconds``)."""
    values = getattr(preferences, "values", None)
    configured = 0
    if isinstance(values, Mapping):
        try:
            configured = max(0, int(values.get("cross_platform_quiet_seconds") or 0))
        except (TypeError, ValueError):
            configured = 0
    base = max(0, int(base_idle_seconds or 0))
    return max(base, configured)


class LinkedProactiveCoordinator:
    """Coordinate leader election, presence anti-disturb, and group gates for private accounts."""

    def __init__(
        self,
        runtime: Any,
        *,
        resolve_context: Callable[[dict[str, Any]], Any] | None = None,
        check_persona: Callable[[dict[str, Any]], Any] | None = None,
        account_available: Callable[[Any], bool] | None = None,
    ) -> None:
        self.runtime = runtime
        self._resolve_context = resolve_context
        self._check_persona = check_persona
        self._account_available = account_available

    def _persona_checker(self) -> Callable[[dict[str, Any]], Any] | None:
        if callable(self._check_persona):
            return self._check_persona
        runtime_checker = getattr(self.runtime, "private_account_link_persona", None)
        return runtime_checker if callable(runtime_checker) else None

    def _context_resolver(self) -> Callable[[dict[str, Any]], Any] | None:
        if callable(self._resolve_context):
            return self._resolve_context
        runtime_resolver = getattr(self.runtime, "private_account_link_resolve", None)
        return runtime_resolver if callable(runtime_resolver) else None

    def linked_group(self, context: Any) -> dict[str, Any] | None:
        """Return the persona-verified ``PrivateAccountLinks`` group regardless of ``proactive.mode``."""
        if context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return None
        if getattr(self.runtime, "configuration_store", None) is None:
            return None
        try:
            current = member_for(context)
        except (TaskError, AttributeError, TypeError):
            return None
        group = PrivateAccountLinks(self.runtime).group_for(context)
        if not isinstance(group, dict):
            return None
        check_persona = self._persona_checker()
        if callable(check_persona):
            try:
                if check_persona(current) != group.get("persona_id"):
                    return None
            except Exception:
                return None
        return group

    def active_group(self, context: Any) -> dict[str, Any] | None:
        """Return the active linked routing group when ``proactive.mode`` is routing-enabled."""
        group = self.linked_group(context)
        if group is None:
            return None
        proactive = group.get("proactive")
        if not isinstance(proactive, Mapping) or proactive.get("mode", "off") not in ACTIVE_ROUTING_MODES:
            return None
        return group

    def resolve_member_contexts(
        self,
        context: Any,
        group: Mapping[str, Any],
        *,
        known_contexts: Iterable[Any] = (),
    ) -> list[tuple[dict[str, Any], Any]]:
        """Resolve all authorized sibling contexts belonging to ``group``."""
        current = member_for(context)
        current_key = member_key(current)
        known_by_key: dict[str, Any] = {current_key: context}
        for candidate in known_contexts:
            if candidate is None:
                continue
            try:
                cand_member = member_for(candidate)
            except TaskError:
                continue
            known_by_key.setdefault(member_key(cand_member), candidate)

        resolver = self._context_resolver()
        check_persona = self._persona_checker()
        persona_id = group.get("persona_id")
        resolved: list[tuple[dict[str, Any], Any]] = []
        for member in sorted(group.get("members") or (), key=member_key):
            if callable(check_persona):
                try:
                    if check_persona(member) != persona_id:
                        continue
                except Exception:
                    continue
            mkey = member_key(member)
            ctx = known_by_key.get(mkey)
            if ctx is None and callable(resolver):
                try:
                    ctx = resolver(member)
                except Exception:
                    ctx = None
            if ctx is not None:
                resolved.append((member, ctx))
        return resolved

    def same_role_private_peers(
        self,
        context: Any,
        *,
        known_contexts: Iterable[Any] = (),
    ) -> tuple[Any, ...]:
        """Collect concrete private windows sharing ``(installation_id, role_id)`` (single-owner opt-in)."""
        scope = getattr(context, "scope", None)
        role_id = getattr(getattr(getattr(context, "role_binding", None), "role", None), "subject_id", None)
        if (context is None or getattr(scope, "kind", None) is not ScopeKind.PRIVATE
                or getattr(scope, "native_scope_id", "*") == "*" or not role_id):
            return (context,) if context is not None else ()
        inst_id = scope.installation_id
        by_key: dict[str, Any] = {context.key: context}

        def _accept(cand: Any) -> None:
            if cand is None or len(by_key) >= _MAX_SAME_ROLE_PEERS:
                return
            cscope = getattr(cand, "scope", None)
            crole = getattr(getattr(getattr(cand, "role_binding", None), "role", None), "subject_id", None)
            if (getattr(cscope, "kind", None) is not ScopeKind.PRIVATE
                    or getattr(cscope, "native_scope_id", "*") == "*"
                    or getattr(cscope, "installation_id", None) != inst_id
                    or crole != role_id):
                return
            ckey = getattr(cand, "key", None)
            if ckey and ckey not in by_key:
                by_key[ckey] = cand

        for candidate in known_contexts:
            _accept(candidate)

        if self.runtime is not None and len(by_key) < _MAX_SAME_ROLE_PEERS:
            try:
                if table_exists(self.runtime, "conversation_native_turns"):
                    from companion_v2.storage.native_dedup import resolve_context_json

                    rows = self.runtime.read_all(
                        """SELECT context_key, context_json FROM conversation_native_turns
                           WHERE scope_kind = 'private'
                             AND (
                               (role_binding_key <> ''
                                AND json_extract(role_binding_key, '$.role.installation_id') = ?
                                AND json_extract(role_binding_key, '$.role.subject_id') = ?)
                               OR (role_binding_key = ''
                                   AND json_extract(context_json, '$.audience.scope.installation_id') = ?
                                   AND json_extract(context_json, '$.role_binding.role.subject_id') = ?)
                             )
                           GROUP BY context_key
                           ORDER BY MAX(observed_at) DESC
                           LIMIT ?""",
                        (inst_id, role_id, inst_id, role_id, _MAX_SAME_ROLE_PEERS),
                    )
                    for row in rows:
                        if row["context_key"] in by_key:
                            continue
                        try:
                            raw_json = resolve_context_json(self.runtime, row["context_json"])
                            _accept(TaskContext.restore(json.loads(raw_json)))
                        except Exception:
                            continue
            except Exception:
                pass
            try:
                if len(by_key) < _MAX_SAME_ROLE_PEERS and table_exists(self.runtime, "conversation_batches"):
                    rows = self.runtime.read_all(
                        """SELECT origin_key, context_json FROM conversation_batches
                           WHERE json_extract(context_json, '$.audience.scope.kind') = 'private'
                             AND json_extract(context_json, '$.audience.scope.installation_id') = ?
                             AND json_extract(context_json, '$.role_binding.role.subject_id') = ?
                           GROUP BY origin_key
                           ORDER BY MAX(created_at) DESC
                           LIMIT ?""",
                        (inst_id, role_id, _MAX_SAME_ROLE_PEERS),
                    )
                    for row in rows:
                        if row["origin_key"] in by_key:
                            continue
                        try:
                            _accept(TaskContext.restore(json.loads(row["context_json"])))
                        except Exception:
                            continue
            except Exception:
                pass

        return tuple(by_key.values())

    def suppression_peers(
        self,
        context: Any,
        *,
        preferences: Any = None,
        known_contexts: Iterable[Any] = (),
        routing_group: Mapping[str, Any] | None = None,
    ) -> tuple[Any, ...]:
        """Resolve all private contexts sharing presence anti-disturb with ``context``.

        * When channel routing is active (``mode in ("specified", "random", "last_active")``),
          all linked routing members are always included.
        * Under default ``cross_platform_quiet_scope == "linked_only"``, all verified
          :class:`PrivateAccountLinks` members are included even when ``proactive.mode == "off"``.
        * Under explicit single-owner ``"same_role_private"``, all concrete private windows
          bound to the same ``(installation_id, role_id)`` are included.
        * Under ``"off"`` with ``proactive.mode == "off"``, only ``(context,)`` is returned.
        """
        if context is None or getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            return (context,) if context is not None else ()

        scope = cross_platform_quiet_scope(preferences)
        by_key: dict[str, Any] = {context.key: context}

        active_grp = routing_group if routing_group is not None else self.active_group(context)
        linked_grp = active_grp if active_grp is not None else (
            self.linked_group(context) if scope in ("linked_only", "same_role_private") else None
        )
        if linked_grp is not None:
            for _, ctx in self.resolve_member_contexts(context, linked_grp, known_contexts=known_contexts):
                if getattr(ctx, "key", None):
                    by_key.setdefault(ctx.key, ctx)

        if scope == "same_role_private":
            for ctx in self.same_role_private_peers(context, known_contexts=known_contexts):
                if getattr(ctx, "key", None):
                    by_key.setdefault(ctx.key, ctx)

        return tuple(by_key.values())

    def _is_available(self, ctx: Any) -> bool:
        if not callable(self._account_available):
            return True
        try:
            return bool(self._account_available(ctx))
        except Exception:
            return False

    def member_latest_input_at(
        self,
        context: Any,
        *,
        at: datetime | None = None,
        history: Any = None,
    ) -> datetime | None:
        """Return the latest user input timestamp for one private context (incl. in-memory & media turns)."""
        if context is None:
            return None
        candidates: list[datetime | None] = [private_window_latest_input(self.runtime, getattr(context, "scope", None))]
        end_stamp = stamp(at) if at is not None else None
        if history is not None and at is not None:
            try:
                info = history.interaction(context, at, action="proactive.contact")
                if isinstance(info, Mapping):
                    candidates.append(_parse_iso(info.get("last_input_at")))
            except Exception:
                pass
        if self.runtime is not None and getattr(context, "key", None):
            try:
                from companion_v2.conversation.native_turns import latest_turn_activity

                turn = latest_turn_activity(self.runtime, context.key, end=end_stamp)
                if turn is not None:
                    candidates.append(_parse_iso(turn["observed_at"]))
            except Exception:
                pass
            try:
                if table_exists(self.runtime, "conversation_native_observations"):
                    if end_stamp is not None:
                        row = self.runtime.read_one(
                            """SELECT MAX(observed_at) AS at FROM conversation_native_observations
                               WHERE context_key = ? AND kind = 'input'
                                 AND delivery_state = 'input_observed' AND observed_at <= ?""",
                            (context.key, end_stamp),
                        )
                    else:
                        row = self.runtime.read_one(
                            """SELECT MAX(observed_at) AS at FROM conversation_native_observations
                               WHERE context_key = ? AND kind = 'input'
                                 AND delivery_state = 'input_observed'""",
                            (context.key,),
                        )
                    if row is not None:
                        candidates.append(_parse_iso(row["at"]))
            except Exception:
                pass
            try:
                if table_exists(self.runtime, "conversation_inputs") and table_exists(self.runtime, "conversation_batches"):
                    if end_stamp is not None:
                        row = self.runtime.read_one(
                            """SELECT MAX(b.created_at) AS b_at,
                                      MAX(json_extract(i.event_json, '$.received_at')) AS r_at
                               FROM conversation_inputs i
                               JOIN conversation_batches b ON b.batch_id = i.batch_id
                               WHERE b.origin_key = ? AND i.withdrawn = 0
                                 AND b.created_at <= ?""",
                            (context.key, end_stamp),
                        )
                    else:
                        row = self.runtime.read_one(
                            """SELECT MAX(b.created_at) AS b_at,
                                      MAX(json_extract(i.event_json, '$.received_at')) AS r_at
                               FROM conversation_inputs i
                               JOIN conversation_batches b ON b.batch_id = i.batch_id
                               WHERE b.origin_key = ? AND i.withdrawn = 0""",
                            (context.key,),
                        )
                    if row is not None:
                        candidates.append(_parse_iso(row["b_at"]))
                        candidates.append(_parse_iso(row["r_at"]))
            except Exception:
                pass
        return _max_dt(candidates, at=at)

    def member_latest_reply_at(
        self,
        context: Any,
        *,
        at: datetime | None = None,
        rhythm: Any = None,
    ) -> tuple[bool, datetime | None]:
        """Return ``(reply_active, latest_reply_at)`` across native turns, live hooks, and legacy sends."""
        if context is None:
            return False, None
        reply_active = False
        candidates: list[datetime | None] = []
        end_stamp = stamp(at) if at is not None else None
        if rhythm is not None and callable(getattr(rhythm, "native_reply_activity", None)):
            try:
                active, live_sent_at = rhythm.native_reply_activity(context)
                if active:
                    reply_active = True
                candidates.append(_parse_iso(live_sent_at))
            except Exception:
                pass
        if self.runtime is not None and getattr(context, "key", None):
            try:
                from companion_v2.conversation.native_turns import latest_assistant_reply_at, latest_turn_activity

                turn = latest_turn_activity(self.runtime, context.key, end=end_stamp)
                if turn is not None and turn["last_sent_at"]:
                    # Never treat ``phase_at`` of failed/interrupted/reset turns as an assistant reply.
                    candidates.append(_parse_iso(turn["last_sent_at"]))
                elif table_exists(self.runtime, "conversation_native_turns"):
                    # If the newest turn failed without sending, still preserve the latest confirmed send.
                    if end_stamp is not None:
                        sent_row = self.runtime.read_one(
                            """SELECT MAX(last_sent_at) AS at FROM conversation_native_turns
                               WHERE context_key = ? AND last_sent_at IS NOT NULL
                                 AND trim(last_sent_at) <> '' AND last_sent_at <= ?""",
                            (context.key, end_stamp),
                        )
                    else:
                        sent_row = self.runtime.read_one(
                            """SELECT MAX(last_sent_at) AS at FROM conversation_native_turns
                               WHERE context_key = ? AND last_sent_at IS NOT NULL
                                 AND trim(last_sent_at) <> ''""",
                            (context.key,),
                        )
                    if sent_row is not None:
                        candidates.append(_parse_iso(sent_row["at"]))
                candidates.append(_parse_iso(latest_assistant_reply_at(self.runtime, context.key, end=end_stamp)))
            except Exception:
                pass
            try:
                if table_exists(self.runtime, "conversation_sent_history"):
                    if end_stamp is not None:
                        row = self.runtime.read_one(
                            """SELECT MAX(delivered_at) AS at FROM conversation_sent_history
                               WHERE origin_key = ? AND delivered_at <= ?""",
                            (context.key, end_stamp),
                        )
                    else:
                        row = self.runtime.read_one(
                            "SELECT MAX(delivered_at) AS at FROM conversation_sent_history WHERE origin_key = ?",
                            (context.key,),
                        )
                    if row is not None:
                        candidates.append(_parse_iso(row["at"]))
            except Exception:
                pass
        return reply_active, _max_dt(candidates, at=at)

    def member_latest_activity_at(
        self,
        context: Any,
        *,
        at: datetime | None = None,
        rhythm: Any = None,
        history: Any = None,
    ) -> datetime | None:
        """Latest observable chat activity (user input, media turn, or assistant reply) for one account."""
        inp = self.member_latest_input_at(context, at=at, history=history)
        _, rep = self.member_latest_reply_at(context, at=at, rhythm=rhythm)
        return _max_dt((inp, rep), at=at)

    def elect_leader(
        self,
        context: Any,
        group: Mapping[str, Any],
        *,
        known_contexts: Iterable[Any] = (),
        active_origin_keys: set[str] | frozenset[str] | None = None,
        at: datetime | None = None,
        history: Any = None,
    ) -> LinkedGroupDecision:
        """Deterministically elect ONE logical planning leader for ``group``.

        * ``mode == "specified"``: prefers ``proactive.preferred`` when available,
          falling back deterministically by ``member_key``.
        * ``mode == "last_active"``: picks the eligible member with the newest
          recorded chat activity, breaking ties by optional ``proactive.preferred``
          then ``member_key``.
        * ``mode == "random"``: excludes zero-weight members (unless all are 0)
          and picks one deterministic planning leader by highest weight then
          ``member_key``; actual outbound routing remains weighted-random inside
          :class:`PrivateAccountDelivery`.
        """
        current = member_for(context)
        current_key = member_key(current)
        resolved = self.resolve_member_contexts(context, group, known_contexts=known_contexts)
        member_contexts = tuple(ctx for _, ctx in resolved)

        policy = group.get("proactive") if isinstance(group.get("proactive"), Mapping) else {}
        mode = str(policy.get("mode") or "off")

        resolved_map = {member_key(m): (m, ctx) for m, ctx in resolved}
        raw_members = sorted(group.get("members") or (), key=member_key)

        def _filter_available(members_list: list[dict[str, Any]]) -> list[dict[str, Any]]:
            avail = [
                m for m in members_list
                if (pair := resolved_map.get(member_key(m))) is not None and self._is_available(pair[1])
            ]
            if avail:
                return avail
            present = [m for m in members_list if member_key(m) in resolved_map]
            return present or members_list

        del active_origin_keys
        eligible = _filter_available(raw_members)
        if not eligible:
            leader = current
        elif mode == "specified":
            preferred = policy.get("preferred")
            pref_key = member_key(preferred) if isinstance(preferred, dict) else None
            matched = next((m for m in eligible if member_key(m) == pref_key), None)
            leader = matched if matched is not None else eligible[0]
        elif mode == "last_active":
            preferred = policy.get("preferred")
            pref_key = member_key(preferred) if isinstance(preferred, dict) else None
            scored: list[tuple[int, float, int, str, dict[str, Any]]] = []
            for m in eligible:
                mkey = member_key(m)
                pair = resolved_map.get(mkey)
                act = self.member_latest_activity_at(pair[1], at=at, history=history) if pair is not None else None
                ts = _utc_key(act).timestamp() if act is not None else float("-inf")
                scored.append((0 if act is not None else 1, -ts, 0 if mkey == pref_key else 1, mkey, m))
            scored.sort(key=lambda item: item[:4])
            leader = scored[0][4]
        else:
            # mode == "random": exclude weight=0 members unless every member has weight 0.
            weights_map = {
                member_key(entry["member"]): int(entry["weight"])
                for entry in (policy.get("weights") or ())
                if isinstance(entry, Mapping) and isinstance(entry.get("member"), dict)
            }
            weighted = [m for m in eligible if weights_map.get(member_key(m), 1) > 0]
            pool = weighted or eligible
            pool.sort(key=lambda m: (-weights_map.get(member_key(m), 1), member_key(m)))
            leader = pool[0]

        return LinkedGroupDecision(
            group=dict(group),
            leader_member=leader,
            is_leader=(member_key(leader) == current_key),
            member_contexts=member_contexts,
        )

    def group_foreground_busy(
        self,
        member_contexts: Iterable[Any],
        *,
        at: datetime,
        rhythm: Any = None,
    ) -> bool:
        """True if ANY member in the group currently has a foreground reply in flight."""
        from companion_v2.conversation.native_turns import foreground_busy

        for ctx in member_contexts:
            try:
                if foreground_busy(self.runtime, ctx, at=at):
                    return True
            except Exception:
                pass
            if rhythm is not None and callable(getattr(rhythm, "native_reply_activity", None)):
                try:
                    active, _ = rhythm.native_reply_activity(ctx)
                    if active:
                        return True
                except Exception:
                    pass
        return False

    @staticmethod
    def _check_single_external_busy(checker: Callable[..., Any], ctx: Any) -> bool:
        try:
            return bool(checker(ctx, include_peers=False))
        except TypeError:
            return bool(checker(ctx))

    def group_has_external_busy_lease(self, member_contexts: Iterable[Any]) -> bool:
        """True if ANY member in the peer set holds an active external CEP v2 busy lease."""
        checker = getattr(self.runtime, "has_external_busy_lease", None)
        if not callable(checker):
            return False
        for ctx in member_contexts:
            try:
                if self._check_single_external_busy(checker, ctx):
                    return True
            except Exception:
                continue
        return False

    def group_latest_activity(
        self,
        context: Any,
        member_contexts: Iterable[Any],
        *,
        at: datetime,
        rhythm: Any = None,
        history: Any = None,
        external_busy_fn: Callable[[Any], bool] | None = None,
    ) -> GroupActivitySnapshot:
        """Aggregate live busy signals, in-memory inputs, media turns, reply tails, and leases."""
        from companion_v2.conversation.native_turns import foreground_busy

        self_key = getattr(context, "key", None)
        seen: dict[str, Any] = {}
        for ctx in member_contexts:
            ckey = getattr(ctx, "key", None)
            if ckey and ckey not in seen:
                seen[ckey] = ctx
        if self_key and self_key not in seen:
            seen[self_key] = context

        busy_key: str | None = None
        sibling_busy = False
        lease_key: str | None = None
        lease_checker = external_busy_fn if callable(external_busy_fn) else getattr(self.runtime, "has_external_busy_lease", None)

        latest_act: datetime | None = None
        latest_act_key: str | None = None
        latest_sib_act: datetime | None = None
        latest_sib_key: str | None = None
        latest_inp: datetime | None = None
        latest_sib_inp: datetime | None = None
        latest_rep: datetime | None = None
        latest_sib_rep: datetime | None = None
        per_act: dict[str, datetime] = {}
        per_inp: dict[str, datetime] = {}

        for ckey, ctx in seen.items():
            is_sibling = self_key is not None and ckey != self_key
            ctx_busy = False
            try:
                if foreground_busy(self.runtime, ctx, at=at):
                    ctx_busy = True
            except Exception:
                pass
            reply_active, rep_at = self.member_latest_reply_at(ctx, at=at, rhythm=rhythm)
            if reply_active:
                ctx_busy = True
            if ctx_busy:
                if busy_key is None:
                    busy_key = ckey
                if is_sibling:
                    sibling_busy = True

            if callable(lease_checker) and lease_key is None:
                try:
                    if self._check_single_external_busy(lease_checker, ctx):
                        lease_key = ckey
                except Exception:
                    pass

            inp_at = self.member_latest_input_at(ctx, at=at, history=history)
            act_at = _max_dt((inp_at, rep_at), at=at)
            if inp_at is not None:
                per_inp[ckey] = inp_at
                if latest_inp is None or _utc_key(inp_at) > _utc_key(latest_inp):
                    latest_inp = inp_at
                if is_sibling and (latest_sib_inp is None or _utc_key(inp_at) > _utc_key(latest_sib_inp)):
                    latest_sib_inp = inp_at
            if rep_at is not None:
                if latest_rep is None or _utc_key(rep_at) > _utc_key(latest_rep):
                    latest_rep = rep_at
                if is_sibling and (latest_sib_rep is None or _utc_key(rep_at) > _utc_key(latest_sib_rep)):
                    latest_sib_rep = rep_at
            if act_at is not None:
                per_act[ckey] = act_at
                if latest_act is None or _utc_key(act_at) > _utc_key(latest_act):
                    latest_act = act_at
                    latest_act_key = ckey
                if is_sibling and (latest_sib_act is None or _utc_key(act_at) > _utc_key(latest_sib_act)):
                    latest_sib_act = act_at
                    latest_sib_key = ckey

        return GroupActivitySnapshot(
            foreground_busy=(busy_key is not None),
            busy_context_key=busy_key,
            sibling_foreground_busy=sibling_busy,
            external_busy_lease=(lease_key is not None),
            external_busy_context_key=lease_key,
            latest_activity_at=latest_act,
            latest_activity_context_key=latest_act_key,
            latest_sibling_activity_at=latest_sib_act,
            latest_sibling_context_key=latest_sib_key,
            latest_input_at=latest_inp,
            latest_sibling_input_at=latest_sib_inp,
            latest_reply_at=latest_rep,
            latest_sibling_reply_at=latest_sib_rep,
            per_context_activity=per_act,
            per_context_input=per_inp,
        )

    def group_first_opening(
        self,
        context: Any,
        member_contexts: Iterable[Any],
        preferences: Any,
        at: datetime,
        *,
        rhythm: Any,
        base_idle_seconds: int,
        activity: GroupActivitySnapshot | None = None,
        history: Any = None,
    ) -> GroupOpeningDecision:
        """Compute the earliest group-wide opening, distinguishing foreground-busy from zero-history.

        * Active foreground/streaming reply -> ``is_busy=True, opening_at=None`` (blocks).
        * No peer has any prior chat history -> ``is_busy=False, opening_at=None`` (does NOT block).
        * Recent peer activity -> ``is_busy=False, opening_at=<utc datetime>`` (blocks while ``at < opening_at``).
        """
        snap = activity or self.group_latest_activity(
            context, member_contexts, at=at, rhythm=rhythm, history=history,
        )
        if snap.foreground_busy:
            return GroupOpeningDecision(
                opening_at=None,
                blocked_by_sibling=snap.sibling_foreground_busy,
                is_busy=True,
            )

        cross_quiet = cross_platform_quiet_seconds(preferences, base_idle_seconds=base_idle_seconds)
        self_key = getattr(context, "key", None)
        earliest: datetime | None = None
        sibling_earliest: datetime | None = None

        for ctx in member_contexts:
            ckey = getattr(ctx, "key", None)
            is_sibling = self_key is not None and ckey != self_key
            ctx_inp = snap.per_context_input.get(ckey) if ckey else None
            ctx_act = snap.per_context_activity.get(ckey) if ckey else None
            peer_opening: datetime | None = None
            if ctx_inp is not None and rhythm is not None:
                rhythm_failed = False
                try:
                    peer_opening = rhythm.first_opening(ctx, preferences, at, input_at=ctx_inp)
                except Exception:
                    rhythm_failed = True
                if not rhythm_failed and peer_opening is None:
                    return GroupOpeningDecision(
                        opening_at=None,
                        blocked_by_sibling=is_sibling,
                        is_busy=True,
                    )
            if ctx_act is not None:
                wait_seconds = cross_quiet if is_sibling else max(0, int(base_idle_seconds or 0))
                act_opening = ctx_act + timedelta(seconds=wait_seconds)
                if peer_opening is None or _utc_key(act_opening) > _utc_key(peer_opening):
                    peer_opening = act_opening
            if peer_opening is not None:
                if earliest is None or _utc_key(peer_opening) > _utc_key(earliest):
                    earliest = peer_opening
                if is_sibling and (sibling_earliest is None or _utc_key(peer_opening) > _utc_key(sibling_earliest)):
                    sibling_earliest = peer_opening

        blocked_by_sibling = bool(
            sibling_earliest is not None and _utc_key(sibling_earliest) > _utc_key(at)
        )
        return GroupOpeningDecision(
            opening_at=earliest,
            blocked_by_sibling=blocked_by_sibling,
            is_busy=False,
        )

    def group_has_inflight_contact(
        self,
        member_contexts: Iterable[Any],
        *,
        at: datetime,
        contacts: Any,
        active_workers: Mapping[str, Any] | None = None,
        exclude_task_id: str = "",
        exclude_context_key: str | None = None,
    ) -> bool:
        """True if ANY member in the peer set has an in-flight proactive contact or worker."""
        workers = active_workers or {}
        for ctx in member_contexts:
            if exclude_context_key is not None and getattr(ctx, "key", None) == exclude_context_key:
                continue
            if ctx.key in workers:
                return True
            try:
                if contacts.has_inflight_contact(ctx, at, exclude_task_id=exclude_task_id) is not None:
                    return True
            except TypeError:
                if contacts.has_inflight_contact(ctx, at) is not None:
                    return True
            except Exception:
                continue
        return False

    def group_interaction(
        self,
        leader_context: Any,
        member_contexts: Iterable[Any],
        *,
        at: datetime,
        history: Any,
        action: str,
        exclude_contact_id: str | None = None,
    ) -> dict[str, Any]:
        """Merge interaction stats across all linked/suppression peers.

        * ``last_input_at`` is the latest user message across ANY peer (including
          live in-memory inputs awaiting debounce).
        * ``latest_input`` tracks peer input identity so any sibling message or
          withdrawal invalidates in-flight drafts at continuity/judge fences.
        * ``contacts_since_last_input`` counts confirmed proactive contacts sent
          by ANY peer AFTER ``last_input_at``.
        """
        contexts = list(dict.fromkeys(member_contexts)) or [leader_context]
        if history is None:
            return {"last_input_at": None, "contacts_since_last_input": 0}
        per_member: list[tuple[Any, dict[str, Any]]] = []
        for ctx in contexts:
            try:
                if exclude_contact_id:
                    info = history.interaction(
                        ctx, at, action=action, exclude_contact_id=exclude_contact_id,
                    )
                else:
                    info = history.interaction(ctx, at, action=action)
            except TypeError:
                info = history.interaction(ctx, at, action=action)
            except Exception:
                continue
            if isinstance(info, Mapping):
                per_member.append((ctx, dict(info)))
        if not per_member:
            try:
                if exclude_contact_id:
                    return history.interaction(
                        leader_context, at, action=action, exclude_contact_id=exclude_contact_id,
                    )
            except TypeError:
                pass
            return history.interaction(leader_context, at, action=action)

        from companion_v2.conversation.reset import boundary as reset_boundary
        from companion_v2.storage.runtime import StorageOpenError

        member_resets: dict[str, tuple[int, str]] = {}
        for ctx, _ in per_member:
            ckey = getattr(ctx, "key", None)
            if not ckey or ckey in member_resets:
                continue
            reset_seq, reset_at = 0, ""
            scope = getattr(ctx, "scope", None)
            if self.runtime is not None and scope is not None:
                try:
                    saved = reset_boundary(self.runtime, scope)
                except (StorageOpenError, TaskError):
                    raise
                except (AttributeError, TypeError, ValueError):
                    saved = None
                if isinstance(saved, Mapping):
                    reset_seq = int(saved.get("background_sequence") or 0)
                    reset_at = str(saved.get("reset_at") or "")
            member_resets[ckey] = (reset_seq, reset_at)

        input_dts: list[datetime | None] = [
            _parse_iso(info.get("last_input_at"))
            for _, info in per_member
            if isinstance(info.get("last_input_at"), str) and info["last_input_at"]
        ]
        # Fold in newest in-memory private input (before debounce persistence) so
        # recent_timing, cadence, and idle gates never lag behind an active sibling chat.
        for ctx, _ in per_member:
            mem_in = private_window_latest_input(self.runtime, getattr(ctx, "scope", None))
            if mem_in is not None and _utc_key(mem_in) <= _utc_key(at):
                _, reset_at = member_resets.get(getattr(ctx, "key", ""), (0, ""))
                reset_dt = _parse_iso(reset_at)
                if reset_dt is None or _utc_key(mem_in) > _utc_key(reset_dt):
                    input_dts.append(mem_in)
        latest_input_dt = _max_dt(input_dts, at=at)
        latest_input = stamp(latest_input_dt) if latest_input_dt is not None else None

        origin_keys = sorted(member_resets)
        group_unanswered: int | None = None
        group_unanswered_rounds: int | None = None
        if origin_keys and self.runtime is not None:
            try:
                now_iso = stamp(at)
                excl_sql = " AND c.contact_id != ?" if exclude_contact_id else ""
                excl_args = (exclude_contact_id,) if exclude_contact_id else ()
                round_expr = (
                    "COALESCE("
                    "NULLIF(json_extract(c.record_json, '$.burst_round_origin_id'), ''), "
                    "NULLIF(json_extract(c.record_json, '$.automatic_origin.burst_event.origin_contact_id'), ''), "
                    "c.contact_id)"
                )
                seen_contacts: set[str] = set()
                seen_rounds: set[str] = set()
                for okey in origin_keys:
                    reset_seq, reset_at = member_resets[okey]
                    lower_at = max(latest_input or "", reset_at or "")
                    rows = self.runtime.read_all(
                        f"""SELECT DISTINCT c.contact_id, {round_expr} AS round_key
                            FROM background_deliveries d
                            JOIN proactive_contacts c
                              ON c.contact_id = json_extract(d.request_json, '$.source_ref')
                            WHERE d.origin_key = ?
                              AND c.origin_key = ?
                              AND d.owner = ?
                              AND d.state = 'delivered'
                              AND d.rowid > ?
                              AND d.delivered_at > ?
                              AND d.delivered_at <= ?
                              AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0{excl_sql}""",
                        (okey, okey, action, reset_seq, lower_at, now_iso, *excl_args),
                    )
                    for r in rows:
                        cid = r["contact_id"]
                        rk = r["round_key"]
                        if cid:
                            seen_contacts.add(str(cid))
                        if rk:
                            seen_rounds.add(str(rk))
                group_unanswered = len(seen_contacts)
                group_unanswered_rounds = len(seen_rounds)
            except Exception:
                group_unanswered = None
                group_unanswered_rounds = None

        base = dict(next((info for ctx, info in per_member if ctx.key == leader_context.key), per_member[0][1]))
        base["last_input_at"] = latest_input
        if len(per_member) > 1:
            base["latest_input"] = {
                "leader": base.get("latest_input"),
                "group": {
                    ctx.key: info.get("latest_input")
                    for ctx, info in sorted(per_member, key=lambda pair: getattr(pair[0], "key", ""))
                    if getattr(ctx, "key", None)
                },
            }
        if group_unanswered is not None:
            base["contacts_since_last_input"] = group_unanswered
            base["unanswered_rounds_since_last_input"] = (
                group_unanswered_rounds if group_unanswered_rounds is not None else group_unanswered
            )
        else:
            if latest_input is not None:
                latest_member_counts = [
                    int(info.get("contacts_since_last_input", 0) or 0)
                    for _, info in per_member
                    if info.get("last_input_at") == latest_input
                ]
                base["contacts_since_last_input"] = max(latest_member_counts) if latest_member_counts else 0
                latest_round_counts = [
                    int(info.get("unanswered_rounds_since_last_input", info.get("contacts_since_last_input", 0)) or 0)
                    for _, info in per_member
                    if info.get("last_input_at") == latest_input
                ]
                base["unanswered_rounds_since_last_input"] = max(latest_round_counts) if latest_round_counts else 0
            else:
                base["contacts_since_last_input"] = sum(
                    int(info.get("contacts_since_last_input", 0) or 0) for _, info in per_member
                )
                base["unanswered_rounds_since_last_input"] = sum(
                    int(info.get("unanswered_rounds_since_last_input", info.get("contacts_since_last_input", 0)) or 0)
                    for _, info in per_member
                )
        return base

    def group_last_contact(
        self,
        member_contexts: Iterable[Any],
        *,
        rhythm: Any,
    ) -> Any:
        """Return the most recent confirmed contact snapshot across all linked members."""
        latest = None
        latest_at = None
        for ctx in member_contexts:
            try:
                cand = rhythm.last_contact(ctx)
            except Exception:
                continue
            if cand is None:
                continue
            cand_at = (
                cand.get("delivered_at") or cand.get("at")
                if isinstance(cand, Mapping)
                else getattr(cand, "delivered_at", None) or getattr(cand, "at", None) or cand
            )
            if latest is None or (cand_at is not None and (latest_at is None or cand_at > latest_at)):
                latest = cand
                latest_at = cand_at
        return latest

    def group_recent_attempt_blocking(
        self,
        member_contexts: Iterable[Any],
        *,
        at: datetime,
        cooldown: timedelta,
        check_fn: Callable[..., bool],
        include_skips: bool = False,
        skip_cooldown: timedelta | None = None,
        exclude_task_id: str = "",
    ) -> bool:
        """True if ANY member in the peer set had a recent contact attempt inside ``cooldown``."""
        for ctx in member_contexts:
            try:
                kwargs: dict[str, Any] = {"include_skips": include_skips}
                if skip_cooldown is not None:
                    kwargs["skip_cooldown"] = skip_cooldown
                if exclude_task_id:
                    kwargs["exclude_task_id"] = exclude_task_id
                blocked = check_fn(ctx, at, cooldown, **kwargs)
            except TypeError:
                try:
                    if exclude_task_id:
                        blocked = check_fn(
                            ctx, at, cooldown, include_skips=include_skips, exclude_task_id=exclude_task_id,
                        )
                    else:
                        blocked = check_fn(ctx, at, cooldown, include_skips=include_skips)
                except TypeError:
                    blocked = check_fn(ctx, at, cooldown)
            except Exception:
                blocked = False
            if blocked:
                return True
        return False


def interaction_latest_input_changed(live_interaction: Mapping[str, Any] | None,
                                     saved_interaction: Mapping[str, Any] | None) -> bool:
    """Compare live vs sealed ``latest_input`` safely across single-window and group formats."""
    if not isinstance(live_interaction, Mapping) or not isinstance(saved_interaction, Mapping):
        return False
    if "latest_input" not in saved_interaction:
        return False
    saved = saved_interaction.get("latest_input")
    live = live_interaction.get("latest_input")
    if isinstance(live, Mapping) and "group" in live and not (isinstance(saved, Mapping) and "group" in saved):
        return live.get("leader") != saved
    if isinstance(saved, Mapping) and "group" in saved and not (isinstance(live, Mapping) and "group" in live):
        return live != saved.get("leader")
    return live != saved


__all__ = [
    "ACTIVE_ROUTING_MODES",
    "GroupActivitySnapshot",
    "LinkedGroupDecision",
    "LinkedProactiveCoordinator",
    "cross_platform_quiet_scope",
    "cross_platform_quiet_seconds",
    "interaction_latest_input_changed",
    "private_window_latest_input",
]
