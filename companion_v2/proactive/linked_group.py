"""Group-level proactive coordination for explicitly linked private accounts.

When multiple private accounts of the same persona are linked under
:class:`PrivateAccountLinks` with ``proactive.mode`` set to ``"specified"`` or
``"random"``, this coordinator prevents N-way duplicate scheduling by:

1. Electing a single deterministic planning leader per linked group so sibling
   members skip duplicate planning ticks (``linked_group_delegated``).
2. Aggregating ``foreground_busy``, in-flight proactive tasks/workers,
   unanswered contact counts, latest confirmed contact timestamps, mutual
   cooldowns, and daily delivery budgets across ALL members of the group.

Unlinked accounts or groups with ``proactive.mode == "off"`` are untouched.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from companion_v2.execution.models import TaskError
from companion_v2.foundation.refs import ScopeKind
from companion_v2.relationships.account_links import PrivateAccountLinks, member_for, member_key


@dataclass(frozen=True)
class LinkedGroupDecision:
    """Planning boundary decision for one private context in a linked group."""

    group: dict[str, Any]
    leader_member: dict[str, Any]
    is_leader: bool
    member_contexts: tuple[Any, ...]


class LinkedProactiveCoordinator:
    """Coordinate leader election and group-wide gates for linked private accounts."""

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

    def active_group(self, context: Any) -> dict[str, Any] | None:
        """Return the active linked group when ``proactive.mode`` is ``specified`` or ``random``."""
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
        proactive = group.get("proactive")
        if not isinstance(proactive, Mapping) or proactive.get("mode", "off") not in ("specified", "random"):
            return None
        check_persona = self._persona_checker()
        if callable(check_persona):
            try:
                if check_persona(current) != group.get("persona_id"):
                    return None
            except Exception:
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

    def _is_available(self, ctx: Any) -> bool:
        if not callable(self._account_available):
            return True
        try:
            return bool(self._account_available(ctx))
        except Exception:
            return False

    def elect_leader(
        self,
        context: Any,
        group: Mapping[str, Any],
        *,
        known_contexts: Iterable[Any] = (),
        active_origin_keys: set[str] | frozenset[str] | None = None,
    ) -> LinkedGroupDecision:
        """Deterministically elect ONE logical planning leader for ``group``.

        * ``mode == "specified"``: prefers ``proactive.preferred`` when available,
          falling back deterministically by ``member_key``.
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

        # Build ordered candidate members: prefer resolved + currently available members,
        # falling back to resolved members, and finally to raw group members.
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

        # If a specific subset of members is present in this tick's candidate set and
        # no preferred override exists, still elect deterministically across ALL
        # available group members so two members never both believe they are leader.
        del active_origin_keys
        eligible = _filter_available(raw_members)
        if not eligible:
            leader = current
        elif mode == "specified":
            preferred = policy.get("preferred")
            pref_key = member_key(preferred) if isinstance(preferred, dict) else None
            matched = next((m for m in eligible if member_key(m) == pref_key), None)
            leader = matched if matched is not None else eligible[0]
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
    ) -> bool:
        """True if ANY member in the linked group currently has a foreground reply in flight."""
        from companion_v2.conversation.native_turns import foreground_busy

        for ctx in member_contexts:
            try:
                if foreground_busy(self.runtime, ctx, at=at):
                    return True
            except Exception:
                continue
        return False

    def group_has_inflight_contact(
        self,
        member_contexts: Iterable[Any],
        *,
        at: datetime,
        contacts: Any,
        active_workers: Mapping[str, Any] | None = None,
        exclude_task_id: str = "",
    ) -> bool:
        """True if ANY member in the linked group has an in-flight proactive contact or worker."""
        workers = active_workers or {}
        for ctx in member_contexts:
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
        """Merge interaction stats across all linked members.

        * ``last_input_at`` is the latest user message across ANY linked account.
        * ``contacts_since_last_input`` counts confirmed proactive contacts sent
          by ANY linked account AFTER ``last_input_at`` (so replying on account A
          immediately resets unanswered count for the whole linked group!).
        """
        contexts = list(member_contexts) or [leader_context]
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

        input_stamps = [
            info["last_input_at"]
            for _, info in per_member
            if isinstance(info.get("last_input_at"), str) and info["last_input_at"]
        ]
        latest_input = max(input_stamps) if input_stamps else None

        # Count distinct proactive contacts delivered across ALL member origin_keys
        # strictly after the group-wide latest user input (excluding admin tests).
        origin_keys = sorted({ctx.key for ctx, _ in per_member if getattr(ctx, "key", None)})
        group_unanswered: int | None = None
        if origin_keys and self.runtime is not None:
            try:
                marks = ",".join("?" for _ in origin_keys)
                from companion_v2.execution.models import stamp

                now_iso = stamp(at)
                excl_sql = " AND c.contact_id != ?" if exclude_contact_id else ""
                excl_args = (exclude_contact_id,) if exclude_contact_id else ()
                if latest_input is not None:
                    row = self.runtime.read_one(
                        f"""SELECT COUNT(DISTINCT c.contact_id) AS cnt
                            FROM proactive_contacts c
                            JOIN background_deliveries d
                              ON json_extract(d.request_json, '$.source_ref') = c.contact_id
                            WHERE c.origin_key IN ({marks})
                              AND d.owner = ?
                              AND d.state = 'delivered'
                              AND d.delivered_at > ?
                              AND d.delivered_at <= ?
                              AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0{excl_sql}""",
                        (*origin_keys, action, latest_input, now_iso, *excl_args),
                    )
                else:
                    row = self.runtime.read_one(
                        f"""SELECT COUNT(DISTINCT c.contact_id) AS cnt
                            FROM proactive_contacts c
                            JOIN background_deliveries d
                              ON json_extract(d.request_json, '$.source_ref') = c.contact_id
                            WHERE c.origin_key IN ({marks})
                              AND d.owner = ?
                              AND d.state = 'delivered'
                              AND d.delivered_at <= ?
                              AND COALESCE(json_extract(c.record_json, '$.administrator_test'), 0) = 0{excl_sql}""",
                        (*origin_keys, action, now_iso, *excl_args),
                    )
                if row is not None:
                    group_unanswered = int(row["cnt"] or 0)
            except Exception:
                group_unanswered = None

        base = dict(next((info for ctx, info in per_member if ctx.key == leader_context.key), per_member[0][1]))
        base["last_input_at"] = latest_input
        if group_unanswered is not None:
            base["contacts_since_last_input"] = group_unanswered
        else:
            # Fallback when runtime tables are stubbed in minimal unit tests:
            # if a sibling has a strictly newer user reply than leader's last contact,
            # use the minimum unanswered count from the member with latest input.
            if latest_input is not None:
                latest_member_counts = [
                    int(info.get("contacts_since_last_input", 0) or 0)
                    for _, info in per_member
                    if info.get("last_input_at") == latest_input
                ]
                base["contacts_since_last_input"] = max(latest_member_counts) if latest_member_counts else 0
            else:
                base["contacts_since_last_input"] = sum(
                    int(info.get("contacts_since_last_input", 0) or 0) for _, info in per_member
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
        exclude_task_id: str = "",
    ) -> bool:
        """True if ANY member in the linked group had a recent contact attempt inside ``cooldown``."""
        for ctx in member_contexts:
            try:
                if exclude_task_id:
                    blocked = check_fn(ctx, at, cooldown, include_skips=include_skips, exclude_task_id=exclude_task_id)
                else:
                    blocked = check_fn(ctx, at, cooldown, include_skips=include_skips)
            except TypeError:
                try:
                    blocked = check_fn(ctx, at, cooldown, include_skips=include_skips)
                except TypeError:
                    blocked = check_fn(ctx, at, cooldown)
            except Exception:
                blocked = False
            if blocked:
                return True
        return False


__all__ = ["LinkedGroupDecision", "LinkedProactiveCoordinator"]
