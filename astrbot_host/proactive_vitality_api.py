"""Standalone read-only Dashboard API for the Proactive Vitality Dashboard.

Mounted with a minimal hook in ``astrbot_host/page_api.py`` so all vitality
routing, context resolution, and read-only SQLite offload stays isolated from
sibling page API modules.
"""

from __future__ import annotations

import asyncio
import logging

from astrbot.api.web import json_response, request
from companion_v2.execution.models import TaskError, digest, require
from companion_v2.foundation.outcome import Outcome
from companion_v2.foundation.refs import ScopeKind, ScopeRef
from companion_v2.identity_policy.object_access import ObjectAccessPolicy
from companion_v2.proactive.vitality import (
    PROACTIVE_VITALITY_SCHEMA,
    RECENT_EVENTS_LIMIT,
    build_proactive_vitality_snapshot,
)
from companion_v2.storage.runtime import StorageOpenError

from .management_identity import current_request_username, dashboard_operator


_ALLOWED_QUERY_KEYS = frozenset({"role_id", "target_id", "limit"})
_PLUGIN_NAME = "astrbot_plugin_private_companion"
logger = logging.getLogger(__name__)


def _clean_query_token(raw, *, name: str, max_len: int = 160) -> str:
    value = str(raw or "").strip()
    if len(value) > max_len or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise TaskError("page_request_invalid", f"invalid {name} parameter")
    return value


def _empty_vitality(reason: str) -> dict:
    return {
        "schema": PROACTIVE_VITALITY_SCHEMA,
        "connected": False,
        "reason": reason,
        "budget_reservoir": None,
        "cooldown": None,
        "afterglow": None,
        "health_metrics": None,
        "recent_events": [],
    }


def _safe_context_role_id(ctx, settings=None) -> str:
    role_ref = getattr(getattr(ctx, "role_binding", None), "role", None)
    raw = str(getattr(role_ref, "subject_id", "") or "")
    if raw and settings is not None and callable(getattr(settings, "canonical_role_id", None)):
        try:
            return str(settings.canonical_role_id(raw) or raw)
        except StorageOpenError:
            raise
        except (AttributeError, TypeError, ValueError, LookupError):
            return raw
    return raw


def _canonical_role_id(role_id: str, settings=None) -> str:
    if not role_id:
        return ""
    if settings is not None and callable(getattr(settings, "canonical_role_id", None)):
        try:
            return str(settings.canonical_role_id(role_id) or role_id)
        except StorageOpenError:
            raise
        except (AttributeError, TypeError, ValueError, LookupError):
            return role_id
    return role_id


def _single_host_profile_id(controller, settings=None) -> str:
    if settings is not None and getattr(settings, "profile_id", None):
        return str(settings.profile_id)
    resolved_fn = getattr(controller, "resolved_settings", None)
    if callable(resolved_fn):
        try:
            resolved = resolved_fn()
            if getattr(resolved, "profile_id", None):
                return str(resolved.profile_id)
        except StorageOpenError:
            raise
        except (TaskError, AttributeError, TypeError, ValueError, LookupError) as err:
            logger.debug("Single-host profile_id lookup fallback: %s", type(err).__name__)
    return ""


def _private_target_id_for_scope(scope, settings=None) -> str:
    if scope is None:
        return ""
    platform = str(getattr(scope, "platform", "") or "")
    account_id = str(getattr(scope, "account_id", "") or "")
    native_scope_id = str(getattr(scope, "native_scope_id", "") or "")
    if settings is not None and callable(getattr(settings, "private_target", None)):
        try:
            target = settings.private_target(platform, account_id, native_scope_id)
            if target is not None and getattr(target, "target_id", None):
                return str(target.target_id)
        except StorageOpenError:
            raise
        except (TaskError, AttributeError, TypeError, ValueError, LookupError) as err:
            logger.debug("Private target lookup fallback: %s", type(err).__name__)
    if platform and account_id and native_scope_id:
        return "private-" + digest([platform, account_id, native_scope_id])[:24]
    return ""


def _context_matches_target(ctx, target_id: str, *, controller=None, settings=None, multi_host: bool = False) -> bool:
    if not target_id:
        return True
    scope = getattr(ctx, "scope", None)
    candidates = {
        str(getattr(ctx, "key", "") or ""),
        str(getattr(scope, "native_scope_id", "") or ""),
        str(getattr(scope, "conversation_id", "") or ""),
        str(getattr(scope, "session_id", "") or ""),
    }
    derived_private_id = _private_target_id_for_scope(scope, settings=settings)
    if derived_private_id:
        candidates.add(derived_private_id)
    if not multi_host:
        profile_id = _single_host_profile_id(controller, settings=settings)
        if profile_id:
            candidates.add(profile_id)
    return target_id in candidates


def _resolve_multi_host_authority_context(authority, settings, bindings_snapshot: dict, *, target_id: str, role_id: str):
    """Resolve any multi-host private target strictly read-only via ``authority.context(..., read_only=True)``."""
    if authority is None or settings is None or not target_id:
        return None, ""
    from .multi_settings import GroupTarget

    try:
        target = authority.target(target_id)
    except StorageOpenError:
        raise
    except (TaskError, KeyError, ValueError, LookupError):
        return None, ""
    if isinstance(target, GroupTarget):
        return None, ""
    role_candidates: list[str] = []
    if role_id:
        role_candidates.append(_canonical_role_id(role_id, settings))
    else:
        bot_ids = [getattr(target, "bot_id", None)]
        link_fn = getattr(settings, "window_link_for_target", None)
        target_fn = getattr(settings, "target", None)
        if callable(link_fn) and callable(target_fn):
            try:
                link = link_fn(target.target_id)
                if link is not None and getattr(link, "mode", None) == "role":
                    primary = target_fn(link.primary_target_id)
                    primary_bot = getattr(primary, "bot_id", None)
                    if primary_bot and primary_bot not in bot_ids:
                        bot_ids.append(primary_bot)
            except StorageOpenError:
                raise
            except (TaskError, AttributeError, TypeError, ValueError, LookupError) as err:
                logger.warning("Multi-host window_link lookup failed: %s", type(err).__name__)
        for cand_bot in bot_ids:
            for persona in getattr(settings, "personas", ()) or ():
                if getattr(persona, "bot_id", None) == cand_bot:
                    cid = _canonical_role_id(str(getattr(persona, "role_id", "") or ""), settings)
                    if cid and cid not in role_candidates:
                        role_candidates.append(cid)
    for cand_role in role_candidates:
        try:
            ctx = authority.context(target_id, cand_role, read_only=True)
        except StorageOpenError:
            raise
        except (TaskError, KeyError, ValueError, LookupError):
            continue
        if getattr(getattr(ctx, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            continue
        bound = bindings_snapshot.get(ctx.key)
        instruction = str(bound[1] or "") if bound and len(bound) > 1 else ""
        return ctx, instruction
    return None, ""


def _resolve_vitality_context(
    controller,
    session,
    bindings_snapshot: dict,
    *,
    role_id: str = "",
    target_id: str = "",
    settings=None,
    authority=None,
    multi_host: bool = False,
):
    """Resolve a confirmed private TaskContext strictly read-only aligned with ``/page/targets``.

    If caller explicitly specifies ``role_id`` or ``target_id`` and no private
    window matches, return ``(None, "")`` instead of silently falling back to a
    different session.
    """
    canonical_role = _canonical_role_id(role_id, settings)

    # Multi-host explicit target_id: align 100% with ``/page/targets`` using
    # ``authority.context(..., read_only=True)`` so non-core private windows work too.
    if multi_host and target_id and authority is not None and settings is not None:
        ctx, instruction = _resolve_multi_host_authority_context(
            authority, settings, bindings_snapshot, target_id=target_id, role_id=canonical_role,
        )
        if ctx is not None:
            return ctx, instruction

    matched = []
    for _key, binding in bindings_snapshot.items():
        if not binding or binding[0] is None:
            continue
        ctx = binding[0]
        if getattr(getattr(ctx, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
            continue
        if canonical_role and _safe_context_role_id(ctx, settings=settings) != canonical_role:
            continue
        if target_id and not _context_matches_target(
            ctx, target_id, controller=controller, settings=settings, multi_host=multi_host,
        ):
            continue
        matched.append((ctx, str(binding[1] or "")))
    if matched:
        return matched[0]

    from .setup_api import resolve_readonly_health_context

    binding_hint = {"role_id": canonical_role} if canonical_role else {}
    ctx = resolve_readonly_health_context(controller, session, binding_hint)
    if ctx is None:
        return None, ""
    if getattr(getattr(ctx, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
        return None, ""
    if canonical_role and _safe_context_role_id(ctx, settings=settings) != canonical_role:
        return None, ""
    if target_id and not _context_matches_target(
        ctx, target_id, controller=controller, settings=settings, multi_host=multi_host,
    ):
        return None, ""
    bound = bindings_snapshot.get(ctx.key)
    instruction = str(bound[1] or "") if bound and len(bound) > 1 else ""
    return ctx, instruction


class ProactiveVitalityAPI:
    """Read-only handler for ``GET /astrbot_plugin_private_companion/page/proactive-vitality``."""

    def __init__(self, controller):
        self.controller = controller

    async def proactive_vitality(self):
        from .web_api import outcome_response

        try:
            username = current_request_username(request)
            if (
                type(username) is not str
                or not username.strip()
                or username.startswith("api_key:")
            ):
                raise TaskError("dashboard_identity_required", "sign in to the AstrBot Dashboard")
            req_plugin = getattr(request, "plugin_name", None)
            if req_plugin is not None and req_plugin != _PLUGIN_NAME:
                raise TaskError("page_request_invalid", "proactive vitality is only available to this plugin")

            query = dict(request.query or {})
            if set(query) - _ALLOWED_QUERY_KEYS:
                raise TaskError(
                    "page_request_invalid",
                    "proactive vitality endpoint received unsupported query parameters",
                )
            role_id = _clean_query_token(query.get("role_id"), name="role_id")
            target_id = _clean_query_token(query.get("target_id"), name="target_id")
            recent_limit = RECENT_EVENTS_LIMIT
            if "limit" in query and str(query["limit"]).strip():
                raw_limit = str(query["limit"]).strip()
                try:
                    parsed_limit = int(raw_limit)
                except ValueError as err:
                    raise TaskError("page_request_invalid", "limit must be an integer between 1 and 30") from err
                if not (1 <= parsed_limit <= 30):
                    raise TaskError("page_request_invalid", "limit must be an integer between 1 and 30")
                recent_limit = parsed_limit

            controller = self.controller
            control_lock = getattr(controller, "_control_lock", None)

            def _capture_host_state():
                if getattr(controller, "_terminated", False):
                    raise TaskError("staging_host_terminated", "plugin is stopped")
                sess = getattr(controller, "session", None) or getattr(controller, "last_session", None)
                rt = getattr(controller, "runtime", None)
                obs_at = controller.now()
                multi_flag = bool(getattr(controller, "_multi_host", False))
                settings_snap = getattr(controller, "settings", None)
                if settings_snap is None and callable(getattr(controller, "resolved_settings", None)):
                    try:
                        settings_snap = controller.resolved_settings()
                    except StorageOpenError:
                        raise
                    except (TaskError, AttributeError, TypeError, ValueError, LookupError) as err:
                        logger.warning("Vitality resolved_settings lookup failed: %s", type(err).__name__)
                        settings_snap = None
                auth_snap = getattr(controller, "authority", None)
                app_obj = getattr(sess, "application", None) if sess is not None else None
                sched = getattr(app_obj, "contact_schedule", None) if app_obj is not None else None
                snap_bindings = {}
                if sched is not None and callable(getattr(sched, "role_bindings", None)):
                    try:
                        snap_bindings = dict(sched.role_bindings().copy())
                    except StorageOpenError:
                        raise
                    except (TaskError, AttributeError, TypeError, ValueError, LookupError) as err:
                        logger.warning("Vitality role_bindings snapshot failed: %s", type(err).__name__)
                        snap_bindings = {}
                return sess, rt, obs_at, snap_bindings, settings_snap, auth_snap, multi_flag

            if control_lock is not None:
                async with control_lock:
                    (session, runtime, observed_at, bindings_snapshot,
                     settings_snapshot, authority_snapshot, multi_host) = _capture_host_state()
            else:
                (session, runtime, observed_at, bindings_snapshot,
                 settings_snapshot, authority_snapshot, multi_host) = _capture_host_state()

            if session is None or runtime is None:
                return json_response(
                    outcome_response(Outcome.success(_empty_vitality("staging_not_initialized"))),
                    headers={"Cache-Control": "no-store"},
                )

            def _read_snapshot_sync():
                operator = dashboard_operator(runtime, username, at=observed_at)
                require(ObjectAccessPolicy(runtime).feature_access(
                    operator,
                    scope=ScopeRef(runtime.installation_id, "companion", ScopeKind.SYSTEM, "page.management"),
                    action="memory.manage",
                    observed_at=observed_at,
                ))
                context, role_instruction = _resolve_vitality_context(
                    controller,
                    session,
                    bindings_snapshot,
                    role_id=role_id,
                    target_id=target_id,
                    settings=settings_snapshot,
                    authority=authority_snapshot,
                    multi_host=multi_host,
                )
                if context is None:
                    reason = "target_not_found" if (role_id or target_id) else "no_active_private_context"
                    return _empty_vitality(reason)
                app = getattr(session, "application", None)
                proactive = getattr(app, "proactive", None)
                schedule = getattr(app, "contact_schedule", None)
                if proactive is None:
                    return _empty_vitality("proactive_service_unavailable")
                with runtime.read_snapshot():
                    pref_outcome = proactive.preferences.read(context, observed_at=observed_at)
                    if pref_outcome.failure is not None:
                        return _empty_vitality(pref_outcome.failure.code)
                    preferences = pref_outcome.value
                    return build_proactive_vitality_snapshot(
                        runtime,
                        context,
                        preferences,
                        at=observed_at,
                        budget=proactive.budget,
                        rhythm=getattr(schedule, "rhythm", None),
                        history=getattr(proactive, "history", None) or getattr(app, "background_history", None),
                        schedule=schedule,
                        role_instruction=role_instruction,
                        recent_limit=recent_limit,
                    )

            payload = await asyncio.to_thread(_read_snapshot_sync)
            return json_response(
                outcome_response(Outcome.success(payload)),
                headers={"Cache-Control": "no-store"},
            )
        except TaskError as error:
            return outcome_response(Outcome.failed(error.code, str(error)))
        except StorageOpenError:
            return outcome_response(Outcome.failed(
                "vitality_storage_unavailable",
                "the proactive vitality store is not available",
            ))
