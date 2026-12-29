"""Single host resolver freezing one pure-domain ``GroupCapabilityDecision`` per group turn.

Reads the installation-level ``group_access`` policy, probes AstrBot admin /
Companion CORE tier and explicit wake facts, constructs runtime-only
ephemeral ``GroupTarget`` instances for ``admin_bypass`` turns, and publishes
zero-coupling soft extras on ``event`` for optional downstream consumers such
as ``memory_companion``.
"""

from __future__ import annotations

import inspect
import logging
from typing import Any

from companion_v2.adapters.astrbot.group import group_event_route
from companion_v2.adapters.astrbot.native import (
    event_native_client,
    native_client_connected,
    native_user_subject_id,
    platform_client_matches,
)
from companion_v2.conversation.group_scope_policy import (
    GroupCapabilityDecision,
    GroupRouteOrigin,
    GroupScopeInput,
    NonWhitelistedAdminScope,
    NonWhitelistedGroupPolicy,
    NonWhitelistedMemoryMode,
    resolve_group_capability_decision,
)
from companion_v2.execution.models import TaskError, digest
from companion_v2.foundation.refs import SubjectKind
from companion_v2.identity_policy.models import AuthorizationTier

from .group_admission import group_trigger_facts
from .group_settings import GroupTarget
from .multi_settings import find_persona_mapping


logger = logging.getLogger(__name__)

GROUP_CAPABILITY_DECISION_EXTRA = "_companion_v2_group_capability_decision"
GROUP_CAPABILITY_TARGET_EXTRA = "_companion_v2_group_capability_target"
_GROUP_CAPABILITY_CANDIDATE_DECISION_EXTRA = "_companion_v2_group_capability_candidate_decision"
COMPANION_GROUP_ACCESS_ORIGIN_EXTRA = "companion_group_access_origin"
COMPANION_NON_WHITELISTED_MEMORY_MODE_EXTRA = "companion_non_whitelisted_memory_mode"


def get_frozen_group_decision(event: Any) -> GroupCapabilityDecision | None:
    """Return the frozen :class:`GroupCapabilityDecision` attached to *event*, if any."""
    if event is None:
        return None
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    value = getter(GROUP_CAPABILITY_DECISION_EXTRA)
    return value if isinstance(value, GroupCapabilityDecision) else None


def _get_candidate_group_decision(event: Any) -> GroupCapabilityDecision | None:
    if event is None:
        return None
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    value = getter(_GROUP_CAPABILITY_CANDIDATE_DECISION_EXTRA)
    return value if isinstance(value, GroupCapabilityDecision) else None


def get_frozen_group_target(event: Any) -> GroupTarget | None:
    if event is None:
        return None
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    value = getter(GROUP_CAPABILITY_TARGET_EXTRA)
    if isinstance(value, GroupTarget):
        return value
    if type(value).__name__ in ("GroupTarget", "EphemeralGroupTarget") and hasattr(value, "route_key"):
        return value
    return None


def publish_group_decision_extras(
    event: Any,
    decision: GroupCapabilityDecision,
    *,
    target: GroupTarget | None = None,
    effective_origin: GroupRouteOrigin | None = None,
    candidate_decision: GroupCapabilityDecision | None = None,
) -> None:
    """Freeze *decision* on *event* and publish zero-coupling soft extras for memory plugins."""
    setter = getattr(event, "set_extra", None)
    if not callable(setter):
        return
    setter(GROUP_CAPABILITY_DECISION_EXTRA, decision)
    setter(GROUP_CAPABILITY_TARGET_EXTRA, target)
    setter(
        _GROUP_CAPABILITY_CANDIDATE_DECISION_EXTRA,
        candidate_decision if candidate_decision is not None else decision,
    )
    origin = effective_origin if effective_origin is not None else decision.origin
    setter(COMPANION_GROUP_ACCESS_ORIGIN_EXTRA, origin.value)
    setter(
        COMPANION_NON_WHITELISTED_MEMORY_MODE_EXTRA,
        decision.non_whitelisted_memory_mode.value,
    )


def read_group_access_policy(controller: Any) -> dict[str, Any]:
    """Read installation-layer ``group_access`` policy with safe backward-compatible defaults."""
    fallback = {
        "policy": NonWhitelistedGroupPolicy.OFF,
        "admin_scope": NonWhitelistedAdminScope.ASTRBOT_ADMIN_OR_CORE,
        "memory_mode": NonWhitelistedMemoryMode.READ_ONLY_ISOLATED,
        "non_whitelisted_policy": NonWhitelistedGroupPolicy.OFF.value,
        "non_whitelisted_admin_scope": NonWhitelistedAdminScope.ASTRBOT_ADMIN_OR_CORE.value,
        "non_whitelisted_memory_mode": NonWhitelistedMemoryMode.READ_ONLY_ISOLATED.value,
    }
    session = getattr(controller, "session", None)
    if session is None and hasattr(controller, "application"):
        session = controller
    application = getattr(session, "application", None) if session is not None else None
    reader = getattr(application, "group_access_settings", None) if application is not None else None
    runtime = getattr(controller, "runtime", None) or (
        getattr(session, "runtime", None) if session is not None else None
    )
    installation_id = getattr(runtime, "installation_id", None) if runtime is not None else None
    if reader is None or not installation_id:
        return fallback
    try:
        return reader.policy_for_installation(installation_id)
    except Exception as error:
        logger.debug("[CompanionV2] 非白名单群策略读取降级 error_type=%s", type(error).__name__)
        return fallback


def configured_group_origin(
    settings: Any,
    platform_id: str,
    account_id: str,
    group_id: str,
) -> tuple[GroupRouteOrigin, GroupTarget | None]:
    """Classify whether ``(platform_id, account_id, group_id)`` is EXPLICIT, WILDCARD, or UNMANAGED."""
    if settings is None:
        return GroupRouteOrigin.UNMANAGED, None
    group_targets = getattr(settings, "group_targets", ()) or ()
    exact = next(
        (item for item in group_targets if item.route_key == (platform_id, account_id, group_id)),
        None,
    )
    if exact is not None:
        return GroupRouteOrigin.EXPLICIT, exact
    wildcard_target = settings.group_target(platform_id, account_id, group_id)
    if wildcard_target is not None:
        return GroupRouteOrigin.WILDCARD, wildcard_target
    return GroupRouteOrigin.UNMANAGED, None


def is_event_astrbot_admin(event: Any) -> bool:
    if event is None:
        return False
    if getattr(event, "role", None) == "admin":
        return True
    checker = getattr(event, "is_admin", None)
    if callable(checker) and not inspect.iscoroutinefunction(checker):
        try:
            return checker() is True
        except Exception:
            return False
    return False


def is_sender_core_subject(controller: Any, route: Any) -> bool:
    """Read-only check whether the group sender holds ``AuthorizationTier.CORE``."""
    session = getattr(controller, "session", None)
    runtime = getattr(controller, "runtime", None) or (
        getattr(session, "runtime", None) if session is not None else None
    )
    if runtime is None:
        return False
    platform_name = str(getattr(route, "platform_name", "") or "").strip().casefold()
    candidates: list[str] = []
    try:
        candidates.append(native_user_subject_id(route.platform_name, route.sender_id))
    except Exception:
        pass
    # Gate legacy ``onebot-user:`` fallback strictly to OneBot platforms so a
    # non-OneBot sender (telegram/discord/lark/qq_official) or empty platform
    # whose numeric ID collides with an owner's QQ number can never escalate to CORE.
    if platform_name in ("aiocqhttp", "onebot"):
        fallback_id = f"onebot-user:{route.sender_id}"
        if fallback_id not in candidates:
            candidates.append(fallback_id)
    for subject_id in candidates:
        try:
            row = runtime.read_one(
                "SELECT tier FROM subject_access_tiers WHERE subject_kind = ? AND subject_id = ?",
                (SubjectKind.HUMAN.value, subject_id),
            )
            if row is not None and row["tier"] == AuthorizationTier.CORE.value:
                return True
        except Exception:
            return False
    return False


def is_group_event_explicitly_triggered(event: Any, account_id: str) -> bool:
    """True only on direct ``@Bot``, quoting a Bot message, or native wake prefix."""
    facts = group_trigger_facts(event, account_id)
    if facts["mentioned"] or facts["quoted_bot"] or facts["native_wakeup"]:
        return True
    reply_ids = facts.get("reply_ids") or ()
    if reply_ids:
        platform_name = str(
            getattr(getattr(event, "platform_meta", None), "name", "") or ""
        ).strip().lower()
        quoted_senders = tuple(facts.get("quoted_sender_ids") or ())
        explicit_onebot_other = (
            platform_name in ("aiocqhttp", "onebot")
            and bool(facts.get("quoted_other"))
            and any(s and s.lower() != "unknown" for s in quoted_senders)
        )
        if not explicit_onebot_other:
            try:
                from .core_reply import is_bot_self_sent_message_id
                for rid in reply_ids:
                    if is_bot_self_sent_message_id(event, rid, account_id=account_id):
                        return True
            except Exception:
                pass
    return False


def ephemeral_group_target_for(account: Any, route: Any) -> GroupTarget:
    """Build a deterministic runtime-only ephemeral ``GroupTarget`` (never persisted)."""
    target_id = "ephemeral-group-" + digest([route.platform_id, route.account_id, route.group_id])[:20]
    return GroupTarget(
        target_id,
        route.platform_id,
        route.account_id,
        account.bot_id,
        route.group_id,
        ephemeral=True,
    )


def _platform_client_ready(controller: Any, event: Any, route: Any, *, connected: bool) -> bool:
    platform = controller.context.get_platform_inst(route.platform_id)
    if platform is None:
        return False
    ev_client = event_native_client(platform, event)
    if not platform_client_matches(platform, ev_client):
        return False
    if connected and not native_client_connected(platform, route.account_id, ev_client):
        return False
    return True


def _evict_ephemeral_on_bridge(controller: Any, target: GroupTarget | None) -> None:
    """Clear bridge ephemeral state only when global non-whitelisted bypass is disabled.

    Single-turn revocations must never evict a route directly from
    ``_ephemeral_targets`` while another concurrent valid admin turn holds a
    refcount on that route; per-turn cleanup goes through
    ``release_ephemeral_turn_for_prepared``.
    """
    _ = target
    session = getattr(controller, "session", None)
    bridge = getattr(session, "bridge", None) if session is not None else None
    groups_bridge = getattr(bridge, "groups", None) if bridge is not None else None
    ephemeral_map = getattr(groups_bridge, "_ephemeral_targets", None)
    if not isinstance(ephemeral_map, dict):
        return
    authority = getattr(session, "authority", None) if session is not None else None
    full_check = (
        getattr(authority, "non_whitelisted_full_companion_enabled", None)
        or getattr(authority, "non_whitelisted_group_bypass_enabled", None)
    )
    if callable(full_check) and not full_check():
        ephemeral_map.clear()
        turn_tokens = getattr(groups_bridge, "_ephemeral_turn_tokens", None)
        if isinstance(turn_tokens, dict):
            turn_tokens.clear()


def live_admin_bypass_still_valid(
    controller: Any,
    route: Any,
    decision: GroupCapabilityDecision,
    *,
    event: Any = None,
) -> bool:
    """Re-verify live ``group_access`` policy, mode, and sender authority for a cached ``admin_bypass`` decision."""
    policy_info = read_group_access_policy(controller)
    live_policy = policy_info["policy"]
    if live_policy is NonWhitelistedGroupPolicy.OFF:
        return False
    session = getattr(controller, "session", None)
    if session is None and hasattr(controller, "authority"):
        session = controller
    authority = getattr(session, "authority", None) if session is not None else None
    bypass_check = getattr(authority, "non_whitelisted_group_bypass_enabled", None)
    if callable(bypass_check) and not bypass_check():
        return False
    expected_lightweight = live_policy is NonWhitelistedGroupPolicy.ADMIN_SPLIT_VOICE
    if decision.lightweight_presentation_only != expected_lightweight:
        return False
    admin_scope = policy_info["admin_scope"]
    if admin_scope is NonWhitelistedAdminScope.CORE_ONLY:
        if not is_sender_core_subject(controller, route):
            return False
    else:
        is_admin = is_event_astrbot_admin(event) if event is not None else False
        if not is_admin and not is_sender_core_subject(controller, route):
            return False
    return True


_live_admin_bypass_still_valid = live_admin_bypass_still_valid


def _is_group_message_event(event: Any) -> bool:
    message = getattr(event, "message_obj", None)
    return getattr(getattr(message, "type", None), "value", None) == "GroupMessage"


def _unmanaged_decision_with_policy(policy_info: dict[str, Any]) -> GroupCapabilityDecision:
    return resolve_group_capability_decision(
        GroupScopeInput(
            configured_origin=GroupRouteOrigin.UNMANAGED,
            account_registered=False,
            persona_mapped=False,
            is_astrbot_admin=False,
            is_core_subject=False,
            explicitly_triggered=False,
            policy=policy_info["policy"],
            admin_scope=policy_info["admin_scope"],
            memory_mode=policy_info["memory_mode"],
        )
    )


def freeze_unmanaged_group_decision(controller: Any, event: Any) -> GroupCapabilityDecision:
    """Fail-closed helper freezing an ``UNMANAGED`` decision on *event*."""
    decision = _unmanaged_decision_with_policy(read_group_access_policy(controller))
    publish_group_decision_extras(
        event,
        decision,
        target=None,
        effective_origin=GroupRouteOrigin.UNMANAGED,
    )
    return decision


def resolve_group_capability_sync(
    controller: Any,
    event: Any,
    *,
    connected: bool = True,
    freeze: bool = False,
    require_frozen_for_ephemeral: bool = False,
) -> tuple[GroupCapabilityDecision | None, GroupTarget | None]:
    """Synchronously resolve (or reuse frozen) ``(GroupCapabilityDecision, GroupTarget | None)``."""
    if not _is_group_message_event(event):
        return None, None
    settings = getattr(controller, "settings", None)
    if settings is None:
        return None, None

    frozen = get_frozen_group_decision(event)
    if frozen is not None:
        frozen_target = get_frozen_group_target(event)
        candidate = _get_candidate_group_decision(event) or frozen
        if frozen_target is None or not candidate.claim_turn:
            return frozen, None
        try:
            route = group_event_route(event)
        except (TaskError, ValueError, AttributeError, TypeError):
            if connected:
                return freeze_unmanaged_group_decision(controller, event), None
            return _unmanaged_decision_with_policy(read_group_access_policy(controller)), None
        if candidate.is_admin_bypass or getattr(frozen_target, "ephemeral", False):
            live_origin, live_configured = configured_group_origin(
                settings, route.platform_id, route.account_id, route.group_id
            )
            if live_configured is not None:
                from .core_reply import CORE_REPLY_CONTEXT_EXTRA
                getter = getattr(event, "get_extra", None)
                admitted_state = getter(CORE_REPLY_CONTEXT_EXTRA) if callable(getter) else None
                if admitted_state is None:
                    policy_info = read_group_access_policy(controller)
                    promoted_decision = resolve_group_capability_decision(
                        GroupScopeInput(
                            configured_origin=live_origin,
                            account_registered=True,
                            persona_mapped=True,
                            is_astrbot_admin=False,
                            is_core_subject=False,
                            explicitly_triggered=True,
                            policy=policy_info["policy"],
                            admin_scope=policy_info["admin_scope"],
                            memory_mode=policy_info["memory_mode"],
                        )
                    )
                    if not _platform_client_ready(controller, event, route, connected=connected):
                        unmanaged = _unmanaged_decision_with_policy(policy_info)
                        if connected:
                            publish_group_decision_extras(
                                event,
                                unmanaged,
                                target=live_configured,
                                effective_origin=GroupRouteOrigin.UNMANAGED,
                                candidate_decision=promoted_decision,
                            )
                        return unmanaged, None
                    if connected:
                        publish_group_decision_extras(
                            event,
                            promoted_decision,
                            target=live_configured,
                            effective_origin=live_origin,
                            candidate_decision=promoted_decision,
                        )
                    return promoted_decision, live_configured
            account_still_registered = any(
                (item.platform_id, item.self_id) == (route.platform_id, route.account_id)
                and item.bot_id == frozen_target.bot_id
                for item in (getattr(settings, "accounts", ()) or ())
            )
            if not account_still_registered or not _live_admin_bypass_still_valid(
                controller, route, candidate, event=event
            ):
                _evict_ephemeral_on_bridge(controller, frozen_target)
                return freeze_unmanaged_group_decision(controller, event), None
        else:
            _live_origin, live_target = configured_group_origin(
                settings, route.platform_id, route.account_id, route.group_id
            )
            if live_target is None or live_target.target_id != frozen_target.target_id:
                return freeze_unmanaged_group_decision(controller, event), None
        if not _platform_client_ready(controller, event, route, connected=connected):
            unmanaged = _unmanaged_decision_with_policy(read_group_access_policy(controller))
            if connected:
                publish_group_decision_extras(
                    event,
                    unmanaged,
                    target=frozen_target,
                    effective_origin=GroupRouteOrigin.UNMANAGED,
                    candidate_decision=candidate,
                )
            return unmanaged, None
        if connected:
            publish_group_decision_extras(
                event,
                candidate,
                target=frozen_target,
                effective_origin=candidate.origin,
                candidate_decision=candidate,
            )
        return candidate, frozen_target

    policy_info = read_group_access_policy(controller)
    try:
        route = group_event_route(event)
    except (TaskError, ValueError, AttributeError, TypeError):
        decision = _unmanaged_decision_with_policy(policy_info)
        if freeze:
            publish_group_decision_extras(event, decision, target=None)
        return decision, None

    configured_origin, configured_target = configured_group_origin(
        settings, route.platform_id, route.account_id, route.group_id
    )
    if require_frozen_for_ephemeral and configured_origin is GroupRouteOrigin.UNMANAGED:
        return _unmanaged_decision_with_policy(policy_info), None
    account = next(
        (item for item in (getattr(settings, "accounts", ()) or ())
         if (item.platform_id, item.self_id) == (route.platform_id, route.account_id)),
        None,
    )
    account_registered = account is not None
    # Match async ``resolve_group_capability_for_event``: whitelisted routes
    # are always considered mapped; for un-frozen unmanaged turns, synchronous
    # callers (e.g. claims() before receive_companion_message freezes the exact
    # async probe) fall back to checking whether the account has any mapped
    # persona, and once frozen the exact async probe result is reused above.
    if configured_origin in (GroupRouteOrigin.EXPLICIT, GroupRouteOrigin.WILDCARD):
        persona_mapped = True
    else:
        persona_mapped = bool(
            account_registered
            and any(p.bot_id == account.bot_id for p in (getattr(settings, "personas", ()) or ()))
        )
    probe_nonwl = (
        configured_origin is GroupRouteOrigin.UNMANAGED
        and policy_info["policy"] is not NonWhitelistedGroupPolicy.OFF
    )
    is_admin = is_event_astrbot_admin(event) if probe_nonwl else False
    is_core = is_sender_core_subject(controller, route) if probe_nonwl else False
    explicitly_triggered = (
        is_group_event_explicitly_triggered(event, route.account_id)
        if probe_nonwl
        else (configured_origin is not GroupRouteOrigin.UNMANAGED)
    )

    decision = resolve_group_capability_decision(
        GroupScopeInput(
            configured_origin=configured_origin,
            account_registered=account_registered,
            persona_mapped=persona_mapped,
            is_astrbot_admin=is_admin,
            is_core_subject=is_core,
            explicitly_triggered=explicitly_triggered,
            policy=policy_info["policy"],
            admin_scope=policy_info["admin_scope"],
            memory_mode=policy_info["memory_mode"],
        )
    )

    candidate_target: GroupTarget | None = None
    if decision.is_whitelisted:
        candidate_target = configured_target
    elif decision.is_admin_bypass and account is not None:
        candidate_target = ephemeral_group_target_for(account, route)

    ready = candidate_target is not None and _platform_client_ready(controller, event, route, connected=connected)
    target = candidate_target if ready else None

    effective_decision = decision if ready else _unmanaged_decision_with_policy(policy_info)
    if freeze:
        publish_group_decision_extras(
            event,
            effective_decision,
            target=candidate_target,
            effective_origin=effective_decision.origin,
            candidate_decision=decision,
        )
    return effective_decision, target


async def resolve_group_capability_for_event(
    controller: Any,
    event: Any,
    *,
    connected: bool = True,
) -> tuple[GroupCapabilityDecision | None, GroupTarget | None]:
    """Asynchronously resolve (verifying live selected persona mapping) and freeze decision on *event*."""
    if not _is_group_message_event(event):
        return None, None
    frozen = get_frozen_group_decision(event)
    if frozen is not None:
        return resolve_group_capability_sync(controller, event, connected=connected, freeze=False)

    settings = getattr(controller, "settings", None)
    policy_info = read_group_access_policy(controller)
    if settings is None:
        decision = _unmanaged_decision_with_policy(policy_info)
        publish_group_decision_extras(event, decision, target=None)
        return decision, None

    try:
        route = group_event_route(event)
    except (TaskError, ValueError, AttributeError, TypeError):
        decision = _unmanaged_decision_with_policy(policy_info)
        publish_group_decision_extras(event, decision, target=None, effective_origin=GroupRouteOrigin.UNMANAGED)
        return decision, None

    try:
        configured_origin, configured_target = configured_group_origin(
            settings, route.platform_id, route.account_id, route.group_id
        )
        account = next(
            (item for item in (getattr(settings, "accounts", ()) or ())
             if (item.platform_id, item.self_id) == (route.platform_id, route.account_id)),
            None,
        )
        account_registered = account is not None
        probe_nonwl = (
            configured_origin is GroupRouteOrigin.UNMANAGED
            and policy_info["policy"] is not NonWhitelistedGroupPolicy.OFF
        )
        is_admin = is_event_astrbot_admin(event) if probe_nonwl else False
        is_core = is_sender_core_subject(controller, route) if probe_nonwl else False
        explicitly_triggered = (
            is_group_event_explicitly_triggered(event, route.account_id)
            if probe_nonwl
            else (configured_origin is not GroupRouteOrigin.UNMANAGED)
        )

        # Probe exact selected persona mapping only when this is an eligible non-whitelisted bypass turn.
        persona_mapped = False
        if configured_origin in (GroupRouteOrigin.EXPLICIT, GroupRouteOrigin.WILDCARD):
            persona_mapped = True
        elif (
            policy_info["policy"] is not NonWhitelistedGroupPolicy.OFF
            and account_registered
            and explicitly_triggered
            and (
                is_core
                if policy_info["admin_scope"] is NonWhitelistedAdminScope.CORE_ONLY
                else (is_admin or is_core)
            )
        ):
            persona_mapped = await _probe_selected_persona_mapped(controller, account, route)

        decision = resolve_group_capability_decision(
            GroupScopeInput(
                configured_origin=configured_origin,
                account_registered=account_registered,
                persona_mapped=persona_mapped,
                is_astrbot_admin=is_admin,
                is_core_subject=is_core,
                explicitly_triggered=explicitly_triggered,
                policy=policy_info["policy"],
                admin_scope=policy_info["admin_scope"],
                memory_mode=policy_info["memory_mode"],
            )
        )

        candidate_target: GroupTarget | None = None
        if decision.is_whitelisted:
            candidate_target = configured_target
        elif decision.is_admin_bypass and account is not None:
            candidate_target = ephemeral_group_target_for(account, route)

        ready = candidate_target is not None and _platform_client_ready(controller, event, route, connected=connected)
        target = candidate_target if ready else None

        effective_decision = decision if ready else _unmanaged_decision_with_policy(policy_info)
        publish_group_decision_extras(
            event,
            effective_decision,
            target=candidate_target,
            effective_origin=effective_decision.origin,
            candidate_decision=decision,
        )
        return effective_decision, target
    except Exception as error:
        logger.debug(
            "[CompanionV2] 非白名单群策略解析异常，按 fail-closed 降级为 unmanaged error_type=%s code=%s",
            type(error).__name__,
            getattr(error, "code", ""),
        )
        return freeze_unmanaged_group_decision(controller, event), None


async def _probe_selected_persona_mapped(controller: Any, account: Any, route: Any) -> bool:
    session = getattr(controller, "session", None)
    settings = getattr(controller, "settings", None)
    bridge = getattr(getattr(session, "bridge", None), "groups", None) if session is not None else None
    if bridge is None or settings is None:
        return False
    bridge_account = bridge.accounts.get((route.platform_id, route.account_id))
    if bridge_account is None or bridge_account.bot_id != account.bot_id:
        return False
    umo = bridge._umo(route.platform_id, route.session_id)
    try:
        _, persona_id, _, special = await bridge._selected_persona(
            bridge_account, umo, fresh_selection=True
        )
    except Exception as error:
        logger.debug(
            "[CompanionV2] 非白名单群人格核验失败，按未映射降级为 unmanaged error_type=%s code=%s",
            type(error).__name__,
            getattr(error, "code", ""),
        )
        return False
    if special or type(persona_id) is not str:
        return False
    return find_persona_mapping(settings.personas, account.bot_id, persona_id) is not None


async def authorize_lightweight_group_presentation(
    controller: Any,
    event: Any,
    target: Any,
    prepared: Any,
    *,
    decision: Any = None,
):
    """Re-verify live host running state, bypass policy/scope/mode, and connection lease."""
    from companion_v2.foundation.outcome import Outcome

    session = getattr(controller, "session", None)
    if session is None or getattr(session.application, "state", None) != "running":
        return Outcome.failed("host_not_running", "shared host is not running")
    if getattr(target, "ephemeral", False) or getattr(decision, "is_admin_bypass", False):
        live_decision, live_target = resolve_group_capability_sync(
            controller, event, connected=True, freeze=False
        )
        if (
            live_decision is None
            or not live_decision.claim_turn
            or not live_decision.lightweight_presentation_only
            or live_target != target
        ):
            return Outcome.failed(
                "host_group_target_required",
                "non-whitelisted group bypass is disabled",
            )
    try:
        session.assert_connection_current(prepared)
    except Exception as error:
        return Outcome.failed(getattr(error, "code", "host_connection_changed"), str(error))
    return Outcome.success(True)


__all__ = [
    "COMPANION_GROUP_ACCESS_ORIGIN_EXTRA",
    "COMPANION_NON_WHITELISTED_MEMORY_MODE_EXTRA",
    "GROUP_CAPABILITY_DECISION_EXTRA",
    "GROUP_CAPABILITY_TARGET_EXTRA",
    "authorize_lightweight_group_presentation",
    "configured_group_origin",
    "ephemeral_group_target_for",
    "freeze_unmanaged_group_decision",
    "get_frozen_group_decision",
    "get_frozen_group_target",
    "is_event_astrbot_admin",
    "is_group_event_explicitly_triggered",
    "is_sender_core_subject",
    "live_admin_bypass_still_valid",
    "publish_group_decision_extras",
    "read_group_access_policy",
    "resolve_group_capability_for_event",
    "resolve_group_capability_sync",
]
