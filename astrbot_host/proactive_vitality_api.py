"""Resolve the private window used by the read-only vitality dashboard."""

from __future__ import annotations

import logging

from companion_v2.execution.models import TaskError, digest
from companion_v2.foundation.refs import ScopeKind
from companion_v2.storage.runtime import StorageOpenError


logger = logging.getLogger(__name__)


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
        return matched[0] if len(matched) == 1 else (None, "")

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
